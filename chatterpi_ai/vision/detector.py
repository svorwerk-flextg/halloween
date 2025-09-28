"""Computer vision system with Intel RealSense integration for depth sensing and tracking."""

import asyncio
import cv2
import numpy as np
import time
import threading
from typing import Optional, List, Dict, Any, Tuple, Union
from datetime import datetime
from collections import defaultdict, deque
from dataclasses import dataclass
from enum import Enum
import torch
import structlog
from contextlib import contextmanager

# RealSense imports
try:
    import pyrealsense2 as rs
    REALSENSE_AVAILABLE = True
except ImportError:
    REALSENSE_AVAILABLE = False
    rs = None

# YOLO for person detection
try:
    from ultralytics import YOLO
    YOLO_AVAILABLE = True
except ImportError:
    YOLO_AVAILABLE = False
    YOLO = None

# MediaPipe for face detection (lightweight alternative)
try:
    import mediapipe as mp
    MEDIAPIPE_AVAILABLE = True
except ImportError:
    MEDIAPIPE_AVAILABLE = False
    mp = None

from ..config.settings import settings
from ..core.models import (
    DetectedPerson, SceneContext, VisitorAge,
    CostumeCategory, InteractionMode, TrackingZone
)

logger = structlog.get_logger()


class CameraMode(Enum):
    """Camera input modes."""
    REALSENSE = "realsense"
    WEBCAM = "webcam"
    MOCK = "mock"


@dataclass
class DepthInfo:
    """Depth information for a point."""
    distance: float  # meters
    position_3d: Tuple[float, float, float]  # x, y, z in meters
    confidence: float  # 0-1


@dataclass
class TrackingTarget:
    """Target for servo tracking."""
    x: float  # Normalized -1 to 1
    y: float  # Normalized -1 to 1
    distance: float  # meters
    zone: TrackingZone
    priority: float  # 0-1


class RealSenseCamera:
    """Intel RealSense D435i camera interface with depth sensing."""

    def __init__(self,
                 width: int = 640,
                 height: int = 480,
                 fps: int = 30,
                 enable_imu: bool = False):
        """Initialize RealSense camera.

        Args:
            width: Frame width
            height: Frame height
            fps: Frames per second
            enable_imu: Enable IMU data from D435i
        """
        if not REALSENSE_AVAILABLE:
            raise RuntimeError("pyrealsense2 not installed. Install with: pip install pyrealsense2")

        self.width = width
        self.height = height
        self.fps = fps
        self.enable_imu = enable_imu

        self.pipeline = rs.pipeline()
        self.config = rs.config()
        self.align = None
        self.depth_scale = None
        self.intrinsics = None
        self._running = False
        self._lock = threading.Lock()

    def start(self) -> bool:
        """Start the RealSense pipeline."""
        try:
            # Configure streams
            self.config.enable_stream(rs.stream.depth, self.width, self.height,
                                     rs.format.z16, self.fps)
            self.config.enable_stream(rs.stream.color, self.width, self.height,
                                     rs.format.bgr8, self.fps)

            # Enable IMU if D435i
            if self.enable_imu:
                self.config.enable_stream(rs.stream.accel)
                self.config.enable_stream(rs.stream.gyro)

            # Start pipeline
            profile = self.pipeline.start(self.config)

            # Get device info
            device = profile.get_device()
            device_name = device.get_info(rs.camera_info.name)
            logger.info("realsense_started", device=device_name)

            # Get depth scale
            depth_sensor = device.first_depth_sensor()
            self.depth_scale = depth_sensor.get_depth_scale()

            # Create align object
            self.align = rs.align(rs.stream.color)

            # Get camera intrinsics
            color_profile = profile.get_stream(rs.stream.color)
            self.intrinsics = color_profile.as_video_stream_profile().get_intrinsics()

            # Set recommended filters
            depth_sensor.set_option(rs.option.visual_preset,
                                   rs.l500_visual_preset.low_ambient_light)

            self._running = True

            # Warm up camera
            for _ in range(30):
                self.pipeline.wait_for_frames()

            return True

        except Exception as e:
            logger.error("realsense_start_failed", error=str(e))
            return False

    def stop(self):
        """Stop the RealSense pipeline."""
        if self._running:
            self._running = False
            try:
                self.pipeline.stop()
                logger.info("realsense_stopped")
            except:
                pass

    def get_frames(self) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        """Get aligned color and depth frames.

        Returns:
            Tuple of (color_frame, depth_frame) or None if unavailable
        """
        if not self._running:
            return None

        try:
            # Wait for frames with timeout
            frames = self.pipeline.wait_for_frames(timeout_ms=100)

            # Align depth to color
            aligned_frames = self.align.process(frames)

            # Get aligned frames
            color_frame = aligned_frames.get_color_frame()
            depth_frame = aligned_frames.get_depth_frame()

            if not color_frame or not depth_frame:
                return None

            # Convert to numpy arrays
            color_image = np.asanyarray(color_frame.get_data())
            depth_image = np.asanyarray(depth_frame.get_data())

            return color_image, depth_image

        except Exception as e:
            logger.debug("realsense_frame_error", error=str(e))
            return None

    def get_depth_at_point(self, x: int, y: int,
                          depth_frame: np.ndarray) -> Optional[DepthInfo]:
        """Get depth information at a specific pixel.

        Args:
            x: Pixel x coordinate
            y: Pixel y coordinate
            depth_frame: Depth frame array

        Returns:
            DepthInfo with distance and 3D position
        """
        if not self._running or self.intrinsics is None:
            return None

        try:
            # Get depth value
            depth = depth_frame[y, x] * self.depth_scale

            if depth <= 0:
                return None

            # Deproject to 3D point
            point_3d = rs.rs2_deproject_pixel_to_point(
                self.intrinsics, [x, y], depth
            )

            # Calculate confidence based on depth value stability
            confidence = min(1.0, depth / 5.0) if depth > 0.1 else 0.0

            return DepthInfo(
                distance=depth,
                position_3d=tuple(point_3d),
                confidence=confidence
            )

        except Exception as e:
            logger.debug("depth_calculation_error", error=str(e))
            return None

    def get_3d_position(self, bbox: Tuple[int, int, int, int],
                       depth_frame: np.ndarray) -> Optional[DepthInfo]:
        """Get 3D position for a bounding box.

        Args:
            bbox: Bounding box (x, y, width, height)
            depth_frame: Depth frame array

        Returns:
            DepthInfo for the center of the box
        """
        x, y, w, h = bbox
        center_x = int(x + w / 2)
        center_y = int(y + h / 2)

        # Sample multiple points for robustness
        sample_points = [
            (center_x, center_y),
            (center_x - w//4, center_y),
            (center_x + w//4, center_y),
            (center_x, center_y - h//4),
            (center_x, center_y + h//4),
        ]

        valid_depths = []
        for px, py in sample_points:
            # Ensure point is within frame
            px = max(0, min(px, self.width - 1))
            py = max(0, min(py, self.height - 1))

            depth_info = self.get_depth_at_point(px, py, depth_frame)
            if depth_info and depth_info.distance > 0:
                valid_depths.append(depth_info)

        if not valid_depths:
            return None

        # Use median depth for robustness
        median_distance = np.median([d.distance for d in valid_depths])
        avg_position = np.mean([d.position_3d for d in valid_depths], axis=0)
        avg_confidence = np.mean([d.confidence for d in valid_depths])

        return DepthInfo(
            distance=median_distance,
            position_3d=tuple(avg_position),
            confidence=avg_confidence
        )


class PersonDetector:
    """Person detection using YOLO with GPU acceleration support."""

    def __init__(self,
                 model_size: str = "n",  # n, s, m, l, x
                 confidence_threshold: float = 0.5,
                 iou_threshold: float = 0.45,
                 use_gpu: bool = True):
        """Initialize person detector.

        Args:
            model_size: YOLO model size (n=nano, s=small, m=medium, l=large, x=xlarge)
            confidence_threshold: Minimum confidence for detection
            iou_threshold: IoU threshold for NMS
            use_gpu: Use GPU if available
        """
        if not YOLO_AVAILABLE:
            raise RuntimeError("ultralytics not installed. Install with: pip install ultralytics")

        self.confidence_threshold = confidence_threshold
        self.iou_threshold = iou_threshold
        self.use_gpu = use_gpu and torch.cuda.is_available()

        # Load model
        model_name = f"yolov8{model_size}.pt"
        self.model = YOLO(model_name)

        # Move to GPU if available
        if self.use_gpu:
            self.model.to('cuda')
            logger.info("person_detector_using_gpu")

        # Track performance
        self.inference_times = deque(maxlen=30)

    def detect(self, frame: np.ndarray) -> List[Tuple[np.ndarray, float]]:
        """Detect people in frame.

        Args:
            frame: BGR image

        Returns:
            List of (bbox, confidence) tuples where bbox is [x, y, w, h]
        """
        start_time = time.time()

        # Run inference
        results = self.model(
            frame,
            conf=self.confidence_threshold,
            iou=self.iou_threshold,
            classes=[0],  # Person class only
            verbose=False,
            device='cuda' if self.use_gpu else 'cpu'
        )

        detections = []
        if len(results) > 0 and results[0].boxes is not None:
            boxes = results[0].boxes

            for box in boxes:
                # Convert xyxy to xywh
                x1, y1, x2, y2 = box.xyxy[0].cpu().numpy()
                bbox = np.array([x1, y1, x2-x1, y2-y1])
                confidence = float(box.conf[0])
                detections.append((bbox, confidence))

        # Track performance
        self.inference_times.append(time.time() - start_time)

        return detections

    def get_avg_inference_time(self) -> float:
        """Get average inference time in ms."""
        if self.inference_times:
            return np.mean(self.inference_times) * 1000
        return 0


class FaceTracker:
    """Advanced face tracking with age estimation and focus management."""

    def __init__(self,
                 max_tracks: int = 10,
                 track_timeout: float = 2.0,
                 use_mediapipe: bool = True):
        """Initialize face tracker.

        Args:
            max_tracks: Maximum number of simultaneous tracks
            track_timeout: Time before removing lost tracks
            use_mediapipe: Use MediaPipe for face detection
        """
        self.max_tracks = max_tracks
        self.track_timeout = track_timeout
        self.use_mediapipe = use_mediapipe and MEDIAPIPE_AVAILABLE

        # Tracking state
        self.tracks: Dict[str, Dict[str, Any]] = {}
        self.next_id = 1
        self._lock = threading.Lock()

        # MediaPipe face detector
        if self.use_mediapipe:
            self.mp_face = mp.solutions.face_detection
            self.face_detector = self.mp_face.FaceDetection(
                model_selection=1,  # Long range model
                min_detection_confidence=0.5
            )
        else:
            self.face_detector = None

        # Kalman filters for smooth tracking
        self.kalman_filters: Dict[str, cv2.KalmanFilter] = {}

    def detect_faces(self, frame: np.ndarray,
                    person_bbox: Optional[np.ndarray] = None) -> List[Dict[str, Any]]:
        """Detect faces in frame or within person bbox.

        Args:
            frame: BGR image
            person_bbox: Optional person bounding box to search within

        Returns:
            List of face detections with bbox and landmarks
        """
        # Crop to person bbox if provided
        if person_bbox is not None:
            x, y, w, h = person_bbox.astype(int)
            roi = frame[y:y+h, x:x+w]
            offset = (x, y)
        else:
            roi = frame
            offset = (0, 0)

        faces = []

        if self.face_detector:
            # MediaPipe detection
            rgb = cv2.cvtColor(roi, cv2.COLOR_BGR2RGB)
            results = self.face_detector.process(rgb)

            if results.detections:
                h, w = roi.shape[:2]
                for detection in results.detections:
                    bbox_mp = detection.location_data.relative_bounding_box

                    # Convert relative to absolute coordinates
                    x = int(bbox_mp.xmin * w) + offset[0]
                    y = int(bbox_mp.ymin * h) + offset[1]
                    width = int(bbox_mp.width * w)
                    height = int(bbox_mp.height * h)

                    # Get landmarks
                    landmarks = []
                    for landmark in detection.location_data.relative_keypoints:
                        lx = int(landmark.x * w) + offset[0]
                        ly = int(landmark.y * h) + offset[1]
                        landmarks.append((lx, ly))

                    faces.append({
                        'bbox': np.array([x, y, width, height]),
                        'confidence': detection.score[0] if detection.score else 0.5,
                        'landmarks': landmarks
                    })
        else:
            # Fallback to Haar Cascade
            gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
            face_cascade = cv2.CascadeClassifier(
                cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
            )
            detected = face_cascade.detectMultiScale(gray, 1.1, 4)

            for (x, y, w, h) in detected:
                faces.append({
                    'bbox': np.array([x + offset[0], y + offset[1], w, h]),
                    'confidence': 0.5,
                    'landmarks': []
                })

        return faces

    def update_tracks(self, faces: List[Dict[str, Any]],
                     frame_shape: Tuple[int, int]) -> List[Dict[str, Any]]:
        """Update face tracks with new detections.

        Args:
            faces: List of face detections
            frame_shape: (height, width) of frame

        Returns:
            List of tracked faces with IDs and smooth positions
        """
        with self._lock:
            current_time = time.time()
            tracked_faces = []

            # Match detections to existing tracks
            unmatched_faces = list(faces)
            matched_tracks = set()

            for track_id, track in list(self.tracks.items()):
                if not unmatched_faces:
                    break

                # Find best matching face
                best_match = None
                best_distance = float('inf')

                for i, face in enumerate(unmatched_faces):
                    # Calculate distance between centers
                    face_center = face['bbox'][:2] + face['bbox'][2:] / 2
                    track_center = track['smooth_position']

                    distance = np.linalg.norm(face_center - track_center)

                    if distance < best_distance and distance < 100:  # Max distance threshold
                        best_distance = distance
                        best_match = i

                if best_match is not None:
                    # Update track
                    face = unmatched_faces.pop(best_match)
                    self._update_track(track_id, face, current_time)
                    matched_tracks.add(track_id)

                    tracked_faces.append({
                        'id': track_id,
                        'bbox': face['bbox'],
                        'smooth_bbox': self._get_smooth_bbox(track_id),
                        'confidence': face['confidence'],
                        'age_group': track['age_group'],
                        'tracking_duration': current_time - track['first_seen'],
                        'landmarks': face.get('landmarks', [])
                    })

            # Create new tracks for unmatched faces
            for face in unmatched_faces:
                if len(self.tracks) < self.max_tracks:
                    track_id = self._create_track(face, current_time, frame_shape)
                    tracked_faces.append({
                        'id': track_id,
                        'bbox': face['bbox'],
                        'smooth_bbox': face['bbox'],  # No smoothing yet
                        'confidence': face['confidence'],
                        'age_group': VisitorAge.UNKNOWN,
                        'tracking_duration': 0.0,
                        'landmarks': face.get('landmarks', [])
                    })

            # Remove old tracks
            for track_id, track in list(self.tracks.items()):
                if track_id not in matched_tracks:
                    if current_time - track['last_seen'] > self.track_timeout:
                        del self.tracks[track_id]
                        if track_id in self.kalman_filters:
                            del self.kalman_filters[track_id]

            return tracked_faces

    def _create_track(self, face: Dict[str, Any],
                     current_time: float,
                     frame_shape: Tuple[int, int]) -> str:
        """Create new face track."""
        track_id = f"face_{self.next_id}"
        self.next_id += 1

        center = face['bbox'][:2] + face['bbox'][2:] / 2

        # Initialize Kalman filter for smooth tracking
        kf = cv2.KalmanFilter(4, 2)
        kf.measurementMatrix = np.array([[1, 0, 0, 0],
                                        [0, 1, 0, 0]], np.float32)
        kf.transitionMatrix = np.array([[1, 0, 1, 0],
                                       [0, 1, 0, 1],
                                       [0, 0, 1, 0],
                                       [0, 0, 0, 1]], np.float32)
        kf.processNoiseCov = 0.03 * np.eye(4, dtype=np.float32)
        kf.measurementNoiseCov = 0.1 * np.eye(2, dtype=np.float32)

        # Set initial state
        kf.statePre = np.array([center[0], center[1], 0, 0], np.float32)
        kf.statePost = kf.statePre.copy()

        self.kalman_filters[track_id] = kf

        # Estimate age from face size
        age_group = self._estimate_age(face['bbox'], frame_shape)

        self.tracks[track_id] = {
            'first_seen': current_time,
            'last_seen': current_time,
            'bbox': face['bbox'],
            'smooth_position': center,
            'velocity': np.array([0.0, 0.0]),
            'age_group': age_group,
            'confidence_history': deque([face['confidence']], maxlen=10)
        }

        return track_id

    def _update_track(self, track_id: str, face: Dict[str, Any],
                     current_time: float):
        """Update existing track with new detection."""
        track = self.tracks[track_id]

        # Update Kalman filter
        if track_id in self.kalman_filters:
            kf = self.kalman_filters[track_id]
            center = face['bbox'][:2] + face['bbox'][2:] / 2

            # Predict
            prediction = kf.predict()

            # Update with measurement
            measurement = np.array([[center[0]], [center[1]]], np.float32)
            kf.correct(measurement)

            # Get smoothed position
            smooth_x, smooth_y = kf.statePost[:2].flatten()
            track['smooth_position'] = np.array([smooth_x, smooth_y])
            track['velocity'] = kf.statePost[2:].flatten()

        # Update track data
        track['last_seen'] = current_time
        track['bbox'] = face['bbox']
        track['confidence_history'].append(face['confidence'])

    def _get_smooth_bbox(self, track_id: str) -> np.ndarray:
        """Get smoothed bounding box for track."""
        if track_id not in self.tracks:
            return np.array([0, 0, 0, 0])

        track = self.tracks[track_id]
        center = track['smooth_position']
        w, h = track['bbox'][2:]

        return np.array([
            center[0] - w/2,
            center[1] - h/2,
            w, h
        ])

    def _estimate_age(self, bbox: np.ndarray,
                     frame_shape: Tuple[int, int]) -> VisitorAge:
        """Estimate age group from face size."""
        _, _, w, h = bbox
        frame_height = frame_shape[0]

        # Relative face height
        relative_height = h / frame_height

        if relative_height < 0.08:
            return VisitorAge.TODDLER
        elif relative_height < 0.12:
            return VisitorAge.CHILD
        elif relative_height < 0.15:
            return VisitorAge.TEEN
        else:
            return VisitorAge.ADULT

    def get_primary_target(self, tracked_faces: List[Dict[str, Any]],
                          frame_center: Tuple[int, int]) -> Optional[str]:
        """Select primary face for eye contact.

        Args:
            tracked_faces: List of tracked faces
            frame_center: (x, y) center of frame

        Returns:
            ID of primary target face
        """
        if not tracked_faces:
            return None

        # Score each face
        scores = []
        for face in tracked_faces:
            score = 0.0

            # Prefer faces near center
            center = face['smooth_bbox'][:2] + face['smooth_bbox'][2:] / 2
            distance_to_center = np.linalg.norm(center - np.array(frame_center))
            score += max(0, 1.0 - distance_to_center / 500)

            # Prefer stable tracks
            score += min(1.0, face['tracking_duration'] / 5.0)

            # Prefer higher confidence
            score += face['confidence']

            # Prefer children for Halloween
            if face['age_group'] in [VisitorAge.CHILD, VisitorAge.TODDLER]:
                score += 0.5

            scores.append((face['id'], score))

        # Return highest scoring face
        best_face = max(scores, key=lambda x: x[1])
        return best_face[0]


class CostumeClassifier:
    """Enhanced costume classification with caching and multiple detection methods."""

    def __init__(self,
                 cache_size: int = 100,
                 use_color_analysis: bool = True,
                 use_pattern_matching: bool = True):
        """Initialize costume classifier.

        Args:
            cache_size: Number of classifications to cache
            use_color_analysis: Enable color-based classification
            use_pattern_matching: Enable pattern-based classification
        """
        self.cache_size = cache_size
        self.use_color_analysis = use_color_analysis
        self.use_pattern_matching = use_pattern_matching

        # Classification cache (hash -> result)
        self.cache: Dict[str, Tuple[CostumeCategory, str]] = {}
        self.cache_order = deque(maxlen=cache_size)

        # Enhanced color ranges (HSV)
        self.color_signatures = {
            CostumeCategory.SUPERHERO: {
                'colors': ['red', 'blue', 'yellow'],
                'patterns': ['cape', 'mask', 'logo']
            },
            CostumeCategory.PRINCESS: {
                'colors': ['pink', 'purple', 'gold'],
                'patterns': ['dress', 'crown', 'sparkles']
            },
            CostumeCategory.WITCH_WIZARD: {
                'colors': ['black', 'purple', 'green'],
                'patterns': ['hat', 'robe', 'staff']
            },
            CostumeCategory.PUMPKIN: {
                'colors': ['orange', 'green'],
                'patterns': ['round', 'stem']
            },
            CostumeCategory.SKELETON: {
                'colors': ['white', 'black'],
                'patterns': ['bones', 'ribs', 'skull']
            },
            CostumeCategory.GHOST: {
                'colors': ['white'],
                'patterns': ['flowing', 'sheet']
            },
            CostumeCategory.VAMPIRE: {
                'colors': ['black', 'red', 'white'],
                'patterns': ['cape', 'fangs', 'collar']
            },
            CostumeCategory.ZOMBIE: {
                'colors': ['gray', 'green', 'brown'],
                'patterns': ['torn', 'dirty']
            },
            CostumeCategory.PIRATE: {
                'colors': ['black', 'white', 'red'],
                'patterns': ['stripes', 'hat', 'sword']
            },
            CostumeCategory.NINJA: {
                'colors': ['black', 'red'],
                'patterns': ['mask', 'uniform']
            },
            CostumeCategory.ROBOT: {
                'colors': ['silver', 'gray', 'blue'],
                'patterns': ['metallic', 'boxy']
            }
        }

        # Detailed color ranges for HSV analysis
        self.hsv_ranges = {
            'red': [(0, 100, 100), (10, 255, 255), (160, 100, 100), (180, 255, 255)],
            'orange': [(10, 100, 100), (25, 255, 255)],
            'yellow': [(25, 100, 100), (35, 255, 255)],
            'green': [(35, 100, 100), (85, 255, 255)],
            'blue': [(85, 100, 100), (125, 255, 255)],
            'purple': [(125, 100, 100), (145, 255, 255)],
            'pink': [(145, 50, 100), (160, 255, 255)],
            'black': [(0, 0, 0), (180, 255, 30)],
            'white': [(0, 0, 200), (180, 30, 255)],
            'gray': [(0, 0, 50), (180, 30, 200)],
            'brown': [(10, 50, 50), (20, 255, 150)],
            'gold': [(20, 100, 100), (30, 255, 255)],
            'silver': [(0, 0, 150), (180, 20, 220)]
        }

    def classify(self, image: np.ndarray,
                bbox: np.ndarray,
                depth_info: Optional[DepthInfo] = None,
                use_cache: bool = True) -> Tuple[CostumeCategory, str]:
        """Classify costume in image region.

        Args:
            image: BGR image
            bbox: Bounding box [x, y, w, h]
            depth_info: Optional depth information
            use_cache: Use cached results if available

        Returns:
            Tuple of (category, description)
        """
        # Check cache
        if use_cache:
            cache_key = self._compute_hash(image, bbox)
            if cache_key in self.cache:
                return self.cache[cache_key]
        else:
            cache_key = None

        # Extract ROI
        x, y, w, h = bbox.astype(int)
        x = max(0, x)
        y = max(0, y)
        roi = image[y:y+h, x:x+w]

        if roi.size == 0:
            result = (CostumeCategory.NONE, "visitor")
            if cache_key:
                self._update_cache(cache_key, result)
            return result

        # Analyze costume
        scores = {}

        # Color analysis
        if self.use_color_analysis:
            color_scores = self._analyze_colors(roi)
            for category, score in color_scores.items():
                scores[category] = scores.get(category, 0) + score * 0.5

        # Pattern analysis
        if self.use_pattern_matching:
            pattern_scores = self._analyze_patterns(roi)
            for category, score in pattern_scores.items():
                scores[category] = scores.get(category, 0) + score * 0.3

        # Edge/texture analysis
        texture_scores = self._analyze_texture(roi)
        for category, score in texture_scores.items():
            scores[category] = scores.get(category, 0) + score * 0.2

        # Select best category
        if scores:
            best_category = max(scores, key=scores.get)
            if scores[best_category] > 0.3:  # Confidence threshold
                description = self._generate_description(best_category, roi)
            else:
                best_category = CostumeCategory.OTHER
                description = "creative costume"
        else:
            best_category = CostumeCategory.NONE
            description = "visitor"

        result = (best_category, description)

        # Update cache
        if cache_key:
            self._update_cache(cache_key, result)

        return result

    def _compute_hash(self, image: np.ndarray, bbox: np.ndarray) -> str:
        """Compute hash for caching."""
        x, y, w, h = bbox.astype(int)
        roi = image[y:y+h:10, x:x+w:10]  # Downsample for hashing
        return str(hash(roi.tobytes()))

    def _update_cache(self, key: str, result: Tuple[CostumeCategory, str]):
        """Update classification cache."""
        if len(self.cache) >= self.cache_size:
            # Remove oldest
            if self.cache_order:
                old_key = self.cache_order[0]
                if old_key in self.cache:
                    del self.cache[old_key]

        self.cache[key] = result
        self.cache_order.append(key)

    def _analyze_colors(self, roi: np.ndarray) -> Dict[CostumeCategory, float]:
        """Analyze color distribution in ROI."""
        scores = defaultdict(float)

        # Convert to HSV
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)

        # Check each color
        color_percentages = {}
        for color_name, ranges in self.hsv_ranges.items():
            total_pixels = 0

            for i in range(0, len(ranges), 2):
                if i + 1 < len(ranges):
                    lower = np.array(ranges[i])
                    upper = np.array(ranges[i + 1])
                    mask = cv2.inRange(hsv, lower, upper)
                    total_pixels += np.sum(mask > 0)

            percentage = total_pixels / (roi.shape[0] * roi.shape[1])
            color_percentages[color_name] = percentage

        # Match colors to costumes
        for category, signature in self.color_signatures.items():
            for color in signature['colors']:
                if color in color_percentages:
                    scores[category] += color_percentages[color]

        # Normalize scores
        max_score = max(scores.values()) if scores else 1.0
        if max_score > 0:
            for category in scores:
                scores[category] /= max_score

        return dict(scores)

    def _analyze_patterns(self, roi: np.ndarray) -> Dict[CostumeCategory, float]:
        """Analyze visual patterns in ROI."""
        scores = defaultdict(float)

        # Edge detection for pattern analysis
        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 50, 150)

        # Check for specific patterns
        # Stripes (horizontal lines)
        horizontal_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 1))
        horizontal_lines = cv2.morphologyEx(edges, cv2.MORPH_OPEN, horizontal_kernel)
        has_stripes = np.sum(horizontal_lines) > edges.size * 0.01

        if has_stripes:
            scores[CostumeCategory.PIRATE] += 0.5

        # Circular patterns (for pumpkin)
        circles = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT, 1, 20,
                                  param1=50, param2=30, minRadius=10, maxRadius=100)
        if circles is not None and len(circles[0]) > 0:
            scores[CostumeCategory.PUMPKIN] += 0.5

        # Check for high contrast (skeleton)
        contrast = np.std(gray)
        if contrast > 60:
            scores[CostumeCategory.SKELETON] += 0.3

        return dict(scores)

    def _analyze_texture(self, roi: np.ndarray) -> Dict[CostumeCategory, float]:
        """Analyze texture features in ROI."""
        scores = defaultdict(float)

        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)

        # Compute texture features
        # Smooth texture (ghost, princess)
        blur = cv2.GaussianBlur(gray, (5, 5), 0)
        smoothness = 1.0 - (np.std(gray - blur) / 255.0)

        if smoothness > 0.7:
            scores[CostumeCategory.GHOST] += 0.3
            scores[CostumeCategory.PRINCESS] += 0.2

        # Rough texture (zombie, monster)
        laplacian = cv2.Laplacian(gray, cv2.CV_64F)
        roughness = np.std(laplacian) / 255.0

        if roughness > 0.3:
            scores[CostumeCategory.ZOMBIE] += 0.3
            scores[CostumeCategory.MONSTER] += 0.2

        return dict(scores)

    def _generate_description(self, category: CostumeCategory,
                            roi: np.ndarray) -> str:
        """Generate natural language description."""
        base_descriptions = {
            CostumeCategory.SUPERHERO: "a mighty superhero",
            CostumeCategory.PRINCESS: "a royal princess",
            CostumeCategory.MONSTER: "a scary monster",
            CostumeCategory.WITCH_WIZARD: "a magical witch",
            CostumeCategory.VAMPIRE: "a mysterious vampire",
            CostumeCategory.GHOST: "a spooky ghost",
            CostumeCategory.SKELETON: "a dancing skeleton",
            CostumeCategory.ZOMBIE: "a lurching zombie",
            CostumeCategory.PUMPKIN: "a jolly jack-o'-lantern",
            CostumeCategory.PIRATE: "a swashbuckling pirate",
            CostumeCategory.NINJA: "a stealthy ninja",
            CostumeCategory.ROBOT: "a futuristic robot",
            CostumeCategory.ANIMAL: "a cute animal",
            CostumeCategory.OTHER: "an amazing costume",
            CostumeCategory.NONE: "a trick-or-treater"
        }

        return base_descriptions.get(category, "a creative costume")


class VisionSystem:
    """Main vision system coordinating all components."""

    def __init__(self,
                 camera_mode: CameraMode = CameraMode.REALSENSE,
                 enable_visualization: bool = False):
        """Initialize vision system.

        Args:
            camera_mode: Camera input mode
            enable_visualization: Enable debug visualization
        """
        self.camera_mode = camera_mode
        self.enable_visualization = enable_visualization
        self.config = settings.vision

        # Components
        self.camera: Optional[Union[RealSenseCamera, cv2.VideoCapture]] = None
        self.person_detector: Optional[PersonDetector] = None
        self.face_tracker: Optional[FaceTracker] = None
        self.costume_classifier: Optional[CostumeClassifier] = None

        # State
        self.current_scene: Optional[SceneContext] = None
        self.tracking_targets: Dict[str, TrackingTarget] = {}
        self._running = False
        self._process_task: Optional[asyncio.Task] = None

        # Performance monitoring
        self.fps = 0.0
        self.frame_times = deque(maxlen=30)
        self.last_frame_time = time.time()

        # Mock mode data
        self.mock_frame_count = 0

    async def initialize(self) -> bool:
        """Initialize all vision components.

        Returns:
            True if successful
        """
        try:
            # Initialize camera
            if self.camera_mode == CameraMode.REALSENSE and REALSENSE_AVAILABLE:
                self.camera = RealSenseCamera(
                    width=self.config.resolution_width,
                    height=self.config.resolution_height,
                    fps=self.config.fps,
                    enable_imu=True
                )
                if not self.camera.start():
                    logger.warning("realsense_failed_fallback_to_webcam")
                    self.camera_mode = CameraMode.WEBCAM

            if self.camera_mode == CameraMode.WEBCAM:
                self.camera = cv2.VideoCapture(self.config.camera_index)
                self.camera.set(cv2.CAP_PROP_FRAME_WIDTH, self.config.resolution_width)
                self.camera.set(cv2.CAP_PROP_FRAME_HEIGHT, self.config.resolution_height)
                self.camera.set(cv2.CAP_PROP_FPS, self.config.fps)

                if not self.camera.isOpened():
                    logger.warning("webcam_failed_using_mock")
                    self.camera_mode = CameraMode.MOCK

            # Initialize detectors
            self.person_detector = PersonDetector(
                model_size="n",  # Use nano for speed
                confidence_threshold=self.config.detection_confidence,
                use_gpu=settings.hardware.enable_cuda
            )

            self.face_tracker = FaceTracker(
                max_tracks=10,
                track_timeout=2.0,
                use_mediapipe=True
            )

            self.costume_classifier = CostumeClassifier(
                cache_size=100,
                use_color_analysis=True,
                use_pattern_matching=True
            )

            # Start processing
            self._running = True
            self._process_task = asyncio.create_task(self._process_loop())

            logger.info("vision_system_initialized",
                       mode=self.camera_mode.value,
                       resolution=f"{self.config.resolution_width}x{self.config.resolution_height}")

            return True

        except Exception as e:
            logger.error("vision_init_failed", error=str(e))
            return False

    async def cleanup(self):
        """Cleanup all vision resources."""
        self._running = False

        if self._process_task:
            await self._process_task

        if isinstance(self.camera, RealSenseCamera):
            self.camera.stop()
        elif isinstance(self.camera, cv2.VideoCapture):
            self.camera.release()

        if self.enable_visualization:
            cv2.destroyAllWindows()

        logger.info("vision_system_cleanup")

    async def _process_loop(self):
        """Main processing loop."""
        while self._running:
            try:
                start_time = time.time()

                # Get frames
                frames = await self._get_frames()
                if frames is None:
                    await asyncio.sleep(0.1)
                    continue

                color_frame, depth_frame = frames

                # Process frame
                scene = await self._process_frame(color_frame, depth_frame)
                self.current_scene = scene

                # Update tracking targets
                self._update_tracking_targets(scene)

                # Visualization
                if self.enable_visualization:
                    self._visualize(color_frame, scene)

                # Update FPS
                elapsed = time.time() - start_time
                self.frame_times.append(elapsed)
                if self.frame_times:
                    self.fps = 1.0 / np.mean(self.frame_times)

                # Maintain target FPS
                target_time = 1.0 / self.config.fps
                if elapsed < target_time:
                    await asyncio.sleep(target_time - elapsed)

            except Exception as e:
                logger.error("vision_process_error", error=str(e))
                await asyncio.sleep(0.1)

    async def _get_frames(self) -> Optional[Tuple[np.ndarray, Optional[np.ndarray]]]:
        """Get color and depth frames from camera.

        Returns:
            Tuple of (color_frame, depth_frame) or None
        """
        if self.camera_mode == CameraMode.MOCK:
            # Generate mock frames
            color_frame = np.zeros((self.config.resolution_height,
                                   self.config.resolution_width, 3), dtype=np.uint8)

            # Add some mock people
            self.mock_frame_count += 1
            if self.mock_frame_count % 30 < 15:
                # Draw a mock person
                cv2.rectangle(color_frame, (100, 100), (200, 300), (255, 255, 255), -1)
                cv2.circle(color_frame, (150, 150), 30, (200, 150, 100), -1)

            depth_frame = np.ones((self.config.resolution_height,
                                  self.config.resolution_width), dtype=np.uint16) * 1000

            return color_frame, depth_frame

        elif isinstance(self.camera, RealSenseCamera):
            frames = self.camera.get_frames()
            if frames:
                return frames
            return None

        elif isinstance(self.camera, cv2.VideoCapture):
            ret, frame = self.camera.read()
            if ret:
                # No depth for regular webcam
                return frame, None
            return None

        return None

    async def _process_frame(self, color_frame: np.ndarray,
                           depth_frame: Optional[np.ndarray]) -> SceneContext:
        """Process single frame to extract scene context.

        Args:
            color_frame: BGR image
            depth_frame: Optional depth image

        Returns:
            SceneContext with detected people and metadata
        """
        # Detect people
        person_detections = self.person_detector.detect(color_frame)

        people = []
        for person_bbox, person_conf in person_detections:
            # Get depth info if available
            depth_info = None
            if depth_frame is not None and isinstance(self.camera, RealSenseCamera):
                depth_info = self.camera.get_3d_position(person_bbox, depth_frame)

            # Detect faces within person
            faces = self.face_tracker.detect_faces(color_frame, person_bbox)
            tracked_faces = self.face_tracker.update_tracks(
                faces, color_frame.shape[:2]
            )

            # Estimate age from largest face
            age_group = VisitorAge.UNKNOWN
            if tracked_faces:
                age_group = tracked_faces[0]['age_group']

            # Classify costume
            costume_cat, costume_desc = self.costume_classifier.classify(
                color_frame, person_bbox, depth_info
            )

            # Estimate distance
            if depth_info:
                distance = depth_info.distance
            else:
                # Fallback to bbox height estimation
                distance = self._estimate_distance_from_height(person_bbox[3])

            # Create person object
            person = DetectedPerson(
                id=f"person_{len(people)}",
                bbox=tuple(person_bbox),
                confidence=person_conf,
                age_group=age_group,
                costume_category=costume_cat,
                costume_details=costume_desc,
                distance_meters=distance
            )
            people.append(person)

        # Determine interaction mode
        num_people = len(people)
        if num_people == 0:
            interaction_mode = InteractionMode.IDLE
        elif num_people <= self.config.individual_threshold:
            interaction_mode = InteractionMode.INDIVIDUAL
        elif num_people <= self.config.small_group_threshold:
            interaction_mode = InteractionMode.SMALL_GROUP
        else:
            interaction_mode = InteractionMode.CROWD

        # Select primary focus
        primary_focus = None
        if people:
            # Choose closest person
            closest = min(people, key=lambda p: p.distance_meters or float('inf'))
            primary_focus = closest.id

        # Measure ambient light
        ambient_light = np.mean(color_frame) / 255.0

        # Generate scene description
        scene_desc = self._generate_scene_description(people)

        return SceneContext(
            timestamp=datetime.now(),
            people=people,
            total_people=num_people,
            interaction_mode=interaction_mode,
            primary_focus=primary_focus,
            ambient_light_level=ambient_light,
            scene_description=scene_desc
        )

    def _estimate_distance_from_height(self, height_pixels: float) -> float:
        """Estimate distance from person height in pixels."""
        # Calibrated for typical person height
        reference_height_pixels = 200  # at 1 meter
        reference_distance = 1.0

        if height_pixels > 0:
            distance = (reference_height_pixels * reference_distance) / height_pixels
            return min(10.0, max(0.5, distance))  # Clamp to reasonable range

        return 3.0  # Default

    def _update_tracking_targets(self, scene: SceneContext):
        """Update tracking targets for servo control."""
        self.tracking_targets.clear()

        if not scene.people:
            return

        frame_center = (self.config.resolution_width / 2,
                       self.config.resolution_height / 2)

        for person in scene.people:
            # Calculate normalized position (-1 to 1)
            x, y, w, h = person.bbox
            person_center_x = x + w / 2
            person_center_y = y + h / 2

            norm_x = (person_center_x - frame_center[0]) / frame_center[0]
            norm_y = (person_center_y - frame_center[1]) / frame_center[1]

            # Determine tracking zone
            distance_from_center = np.sqrt(norm_x**2 + norm_y**2)

            if distance_from_center < 0.2:
                zone = TrackingZone.INNER
                priority = 1.0
            elif distance_from_center < 0.5:
                zone = TrackingZone.OUTER
                priority = 0.7
            elif distance_from_center < 0.8:
                zone = TrackingZone.PERIPHERAL
                priority = 0.3
            else:
                zone = TrackingZone.OUT_OF_RANGE
                priority = 0.1

            # Boost priority for primary focus
            if person.id == scene.primary_focus:
                priority = min(1.0, priority + 0.3)

            # Create tracking target
            target = TrackingTarget(
                x=norm_x,
                y=norm_y,
                distance=person.distance_meters or 3.0,
                zone=zone,
                priority=priority
            )

            self.tracking_targets[person.id] = target

    def _generate_scene_description(self, people: List[DetectedPerson]) -> str:
        """Generate natural language scene description."""
        if not people:
            return "The path is clear, waiting for visitors..."

        descriptions = []

        # Describe up to 3 people in detail
        for person in people[:3]:
            parts = []

            # Age
            if person.age_group and person.age_group != VisitorAge.UNKNOWN:
                parts.append(f"a {person.age_group.value}")
            else:
                parts.append("someone")

            # Costume
            if person.costume_details and person.costume_category != CostumeCategory.NONE:
                parts.append(f"dressed as {person.costume_details}")

            # Distance
            if person.distance_meters:
                if person.distance_meters < 1.5:
                    parts.append("approaching close")
                elif person.distance_meters < 3:
                    parts.append("nearby")
                else:
                    parts.append("in the distance")

            descriptions.append(" ".join(parts))

        # Add count for additional people
        if len(people) > 3:
            descriptions.append(f"and {len(people) - 3} more visitors")

        return "I see " + ", ".join(descriptions)

    def _visualize(self, frame: np.ndarray, scene: SceneContext):
        """Visualize detection results for debugging."""
        vis_frame = frame.copy()

        # Draw people
        for person in scene.people:
            x, y, w, h = [int(v) for v in person.bbox]

            # Color based on age
            color_map = {
                VisitorAge.TODDLER: (255, 255, 0),   # Yellow
                VisitorAge.CHILD: (0, 255, 0),       # Green
                VisitorAge.TEEN: (0, 255, 255),      # Cyan
                VisitorAge.ADULT: (0, 0, 255),       # Red
                VisitorAge.UNKNOWN: (128, 128, 128)  # Gray
            }
            color = color_map.get(person.age_group, (255, 255, 255))

            # Draw box
            cv2.rectangle(vis_frame, (x, y), (x+w, y+h), color, 2)

            # Add labels
            label = f"{person.costume_details or 'Person'}"
            if person.distance_meters:
                label += f" ({person.distance_meters:.1f}m)"

            cv2.putText(vis_frame, label, (x, y-10),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

            # Highlight primary focus
            if person.id == scene.primary_focus:
                cv2.circle(vis_frame, (x + w//2, y + h//2),
                          max(w, h)//2, (255, 0, 255), 3)

        # Add info overlay
        info_text = [
            f"FPS: {self.fps:.1f}",
            f"People: {scene.total_people}",
            f"Mode: {scene.interaction_mode.value}",
            f"Light: {scene.ambient_light_level:.2f}"
        ]

        y_pos = 30
        for text in info_text:
            cv2.putText(vis_frame, text, (10, y_pos),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            y_pos += 30

        # Show frame
        cv2.imshow("ChatterPi Vision", vis_frame)
        cv2.waitKey(1)

    def get_tracking_target(self) -> Optional[TrackingTarget]:
        """Get the primary tracking target for servo control.

        Returns:
            Primary TrackingTarget or None
        """
        if not self.tracking_targets:
            return None

        # Return highest priority target
        best_target = max(self.tracking_targets.values(),
                         key=lambda t: t.priority)

        return best_target if best_target.priority > 0 else None

    def get_current_scene(self) -> Optional[SceneContext]:
        """Get current scene context.

        Returns:
            Current SceneContext or None
        """
        return self.current_scene

    async def process_frame(self) -> Optional[SceneContext]:
        """Process single frame on demand.

        Returns:
            SceneContext from processed frame
        """
        frames = await self._get_frames()
        if frames is None:
            return None

        color_frame, depth_frame = frames
        return await self._process_frame(color_frame, depth_frame)


# Factory function for creating vision system
def create_vision_system(camera_mode: Optional[CameraMode] = None,
                        enable_visualization: bool = False) -> VisionSystem:
    """Create vision system with appropriate configuration.

    Args:
        camera_mode: Override camera mode or auto-detect
        enable_visualization: Enable debug visualization

    Returns:
        Configured VisionSystem instance
    """
    if camera_mode is None:
        # Auto-detect best available mode
        if REALSENSE_AVAILABLE:
            camera_mode = CameraMode.REALSENSE
        else:
            camera_mode = CameraMode.WEBCAM

    return VisionSystem(
        camera_mode=camera_mode,
        enable_visualization=enable_visualization
    )