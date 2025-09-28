"""
Vision-Servo Integration Bridge for ChatterPi

This module provides intelligent coordination between the vision system (RealSense D435i)
and servo control system, implementing:
- Real-time coordinate transformation from camera to servo space
- Smooth tracking with PD control and lead compensation
- Hierarchical eye-head coordination
- Multi-camera fusion (RealSense + ESP32-CAM)
- Adaptive tracking behaviors based on scene context
"""

import asyncio
import time
import math
import numpy as np
from typing import Optional, Dict, Any, List, Tuple, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum, auto
import structlog
from collections import deque

from ..vision.detector import VisionSystem, TrackingTarget, TrackingZone
from ..hardware.servo_controller import AsyncServoController, ServoType, InterpolationType
from ..core.system_integration import SystemPriority, AttentionTarget, InteractionZone
from ..eyes.integration import GazePoint, AttentionPriority, EmotionState
from ..core.models import Position3D, SceneContext, DetectedPerson
from ..config.settings import settings

logger = structlog.get_logger()


# ==================== Enums and Constants ====================

class TrackingMode(Enum):
    """Vision-servo tracking modes."""
    DIRECT = auto()          # Direct tracking of primary target
    PREDICTIVE = auto()      # Predictive tracking with lead compensation
    SMOOTH = auto()          # Smooth following with filtering
    SCANNING = auto()        # Scanning between multiple targets
    PATROL = auto()          # Patrol pattern when idle
    LOCKED = auto()          # Lock onto specific target
    MANUAL = auto()          # Manual control override


class CoordinateFrame(Enum):
    """Coordinate reference frames."""
    CAMERA = auto()          # Camera pixel coordinates
    NORMALIZED = auto()      # Normalized -1 to 1 coordinates
    WORLD = auto()           # World coordinates in meters
    SERVO = auto()           # Servo angle coordinates
    SPHERICAL = auto()       # Spherical coordinates (r, theta, phi)


# ==================== Configuration ====================

@dataclass
class VisionServoConfig:
    """Configuration for vision-servo coordination."""
    # Camera parameters
    camera_fov_h: float = 69.4      # RealSense D435i horizontal FOV in degrees
    camera_fov_v: float = 42.5      # Vertical FOV in degrees
    camera_offset_x: float = 0.0    # Camera offset from servo center (meters)
    camera_offset_y: float = 0.15   # Camera mounted above servos
    camera_offset_z: float = 0.05   # Camera forward offset

    # Servo limits and calibration
    pan_range: Tuple[float, float] = (-60, 60)      # Pan servo range in degrees
    tilt_range: Tuple[float, float] = (-30, 30)     # Tilt servo range
    pan_center: float = 90.0         # Pan center position
    tilt_center: float = 90.0        # Tilt center position

    # Control parameters
    pd_gain_p: float = 0.5          # Proportional gain
    pd_gain_d: float = 0.2          # Derivative gain
    lead_time: float = 0.3          # Lead compensation time (seconds)
    smoothing_alpha: float = 0.3    # Exponential smoothing factor

    # Tracking behavior
    deadband_pixels: int = 20       # Deadband to prevent oscillation
    max_velocity: float = 90.0      # Max servo velocity (deg/s)
    max_acceleration: float = 180.0 # Max servo acceleration (deg/s²)
    saccade_threshold: float = 15.0 # Angle threshold for saccade

    # Eye-head coordination
    eye_lead_time: float = 0.1      # Eyes lead head by this time
    eye_range: float = 30.0         # Eye movement range (degrees)
    head_follows_threshold: float = 20.0  # Head follows when eyes exceed this
    vestibulo_ocular_gain: float = -0.8   # VOR gain for stabilization

    # Multi-camera fusion
    esp32_weight: float = 0.3       # Weight for ESP32-CAM data
    fusion_timeout: float = 0.5     # Timeout for sensor fusion

    # Behavioral parameters
    idle_scan_period: float = 8.0   # Period of idle scanning
    attention_hold_time: float = 2.0 # Minimum time to hold attention
    child_priority_boost: float = 2.0 # Priority multiplier for children

    # Performance tuning
    update_rate: float = 30.0       # Vision-servo update rate (Hz)
    prediction_window: int = 5      # Frames for velocity estimation


# ==================== Coordinate Transformations ====================

class CoordinateTransformer:
    """Handles coordinate transformations between camera and servo space."""

    def __init__(self, config: VisionServoConfig):
        self.config = config
        self._setup_transformation_matrices()

    def _setup_transformation_matrices(self):
        """Setup transformation matrices for coordinate conversion."""
        # Camera intrinsics (simplified pinhole model)
        self.fx = 640 / (2 * math.tan(math.radians(self.config.camera_fov_h / 2)))
        self.fy = 480 / (2 * math.tan(math.radians(self.config.camera_fov_v / 2)))
        self.cx = 320  # Principal point X
        self.cy = 240  # Principal point Y

        # Camera to robot transformation
        self.camera_to_robot = np.array([
            [1, 0, 0, self.config.camera_offset_x],
            [0, 1, 0, self.config.camera_offset_y],
            [0, 0, 1, self.config.camera_offset_z],
            [0, 0, 0, 1]
        ])

    def camera_to_normalized(self, x: float, y: float,
                           width: int = 640, height: int = 480) -> Tuple[float, float]:
        """Convert camera pixel coordinates to normalized coordinates.

        Args:
            x, y: Pixel coordinates
            width, height: Image dimensions

        Returns:
            Normalized coordinates (-1 to 1)
        """
        norm_x = (x - width / 2) / (width / 2)
        norm_y = (y - height / 2) / (height / 2)
        return norm_x, norm_y

    def normalized_to_angles(self, norm_x: float, norm_y: float,
                           distance: float = 1.0) -> Tuple[float, float]:
        """Convert normalized coordinates to pan/tilt angles.

        Args:
            norm_x, norm_y: Normalized coordinates (-1 to 1)
            distance: Distance to target (meters)

        Returns:
            Pan and tilt angles in degrees
        """
        # Convert normalized to angular displacement
        pan_angle = math.degrees(math.atan(norm_x * math.tan(
            math.radians(self.config.camera_fov_h / 2))))
        tilt_angle = math.degrees(math.atan(norm_y * math.tan(
            math.radians(self.config.camera_fov_v / 2))))

        # Apply distance compensation (closer objects need more movement)
        distance_factor = min(2.0, max(0.5, 1.0 / distance))
        pan_angle *= distance_factor
        tilt_angle *= distance_factor

        return pan_angle, tilt_angle

    def world_to_spherical(self, x: float, y: float, z: float) -> Tuple[float, float, float]:
        """Convert 3D world coordinates to spherical coordinates.

        Args:
            x, y, z: World coordinates in meters

        Returns:
            r (radius), theta (azimuth), phi (elevation) in meters and degrees
        """
        # Apply camera offset transformation
        world_point = np.array([x, y, z, 1])
        robot_point = self.camera_to_robot @ world_point
        x, y, z = robot_point[:3]

        # Convert to spherical
        r = math.sqrt(x**2 + y**2 + z**2)
        theta = math.degrees(math.atan2(x, z))  # Azimuth (pan)
        phi = math.degrees(math.atan2(y, math.sqrt(x**2 + z**2)))  # Elevation (tilt)

        return r, theta, phi

    def apply_servo_calibration(self, pan: float, tilt: float) -> Tuple[float, float]:
        """Apply servo calibration and limits.

        Args:
            pan, tilt: Raw angles in degrees

        Returns:
            Calibrated servo angles
        """
        # Apply limits
        pan = np.clip(pan, self.config.pan_range[0], self.config.pan_range[1])
        tilt = np.clip(tilt, self.config.tilt_range[0], self.config.tilt_range[1])

        # Convert to servo positions
        servo_pan = self.config.pan_center + pan
        servo_tilt = self.config.tilt_center + tilt

        return servo_pan, servo_tilt


# ==================== Tracking Controllers ====================

class PDController:
    """Proportional-Derivative controller for smooth tracking."""

    def __init__(self, kp: float, kd: float, deadband: float = 0.0):
        self.kp = kp
        self.kd = kd
        self.deadband = deadband
        self.last_error = 0.0
        self.last_time = time.time()

    def update(self, error: float, dt: Optional[float] = None) -> float:
        """Update PD controller and return control output.

        Args:
            error: Current error signal
            dt: Time delta (auto-calculated if None)

        Returns:
            Control output
        """
        if dt is None:
            current_time = time.time()
            dt = current_time - self.last_time
            self.last_time = current_time

        # Apply deadband
        if abs(error) < self.deadband:
            error = 0.0

        # Calculate derivative
        if dt > 0:
            derivative = (error - self.last_error) / dt
        else:
            derivative = 0.0

        # PD control law
        output = self.kp * error + self.kd * derivative

        self.last_error = error
        return output


class KalmanFilter:
    """Kalman filter for target state estimation and prediction."""

    def __init__(self, dim_x: int = 4, dim_z: int = 2):
        """Initialize Kalman filter.

        Args:
            dim_x: State dimension (x, y, vx, vy)
            dim_z: Measurement dimension (x, y)
        """
        self.dim_x = dim_x
        self.dim_z = dim_z

        # State vector: [x, y, vx, vy]
        self.x = np.zeros(dim_x)

        # State covariance
        self.P = np.eye(dim_x) * 1000.0

        # State transition matrix
        self.F = np.eye(dim_x)
        self.F[0, 2] = 1.0  # x += vx * dt
        self.F[1, 3] = 1.0  # y += vy * dt

        # Measurement matrix
        self.H = np.zeros((dim_z, dim_x))
        self.H[0, 0] = 1.0  # Measure x
        self.H[1, 1] = 1.0  # Measure y

        # Process noise
        self.Q = np.eye(dim_x) * 0.1
        self.Q[2, 2] = 1.0  # Velocity noise
        self.Q[3, 3] = 1.0

        # Measurement noise
        self.R = np.eye(dim_z) * 1.0

    def predict(self, dt: float = 0.033) -> np.ndarray:
        """Predict next state.

        Args:
            dt: Time step

        Returns:
            Predicted state
        """
        # Update state transition with dt
        self.F[0, 2] = dt
        self.F[1, 3] = dt

        # Predict state
        self.x = self.F @ self.x

        # Predict covariance
        self.P = self.F @ self.P @ self.F.T + self.Q

        return self.x

    def update(self, z: np.ndarray):
        """Update state with measurement.

        Args:
            z: Measurement vector [x, y]
        """
        # Innovation
        y = z - self.H @ self.x

        # Innovation covariance
        S = self.H @ self.P @ self.H.T + self.R

        # Kalman gain
        K = self.P @ self.H.T @ np.linalg.inv(S)

        # Update state
        self.x = self.x + K @ y

        # Update covariance
        I = np.eye(self.dim_x)
        self.P = (I - K @ self.H) @ self.P

    def get_prediction(self, lead_time: float) -> Tuple[float, float]:
        """Get predicted position after lead time.

        Args:
            lead_time: Prediction time in seconds

        Returns:
            Predicted x, y position
        """
        # Linear prediction
        pred_x = self.x[0] + self.x[2] * lead_time
        pred_y = self.x[1] + self.x[3] * lead_time
        return pred_x, pred_y


# ==================== Eye-Head Coordination ====================

class EyeHeadCoordinator:
    """Coordinates eye and head movements for natural gaze behavior."""

    def __init__(self, config: VisionServoConfig):
        self.config = config
        self.eye_position = np.array([0.0, 0.0])  # Current eye position
        self.head_position = np.array([0.0, 0.0])  # Current head position
        self.gaze_target = np.array([0.0, 0.0])   # Target gaze point
        self.saccade_active = False
        self.saccade_start_time = 0.0

    def update_gaze(self, target_x: float, target_y: float,
                    dt: float = 0.033) -> Tuple[GazePoint, Tuple[float, float]]:
        """Update eye and head positions for gaze tracking.

        Args:
            target_x, target_y: Target position in normalized coordinates
            dt: Time step

        Returns:
            Eye gaze point and head (pan, tilt) angles
        """
        target = np.array([target_x, target_y])

        # Calculate gaze error
        gaze_error = target - (self.eye_position + self.head_position)
        gaze_distance = np.linalg.norm(gaze_error)

        # Determine if saccade is needed
        if gaze_distance > math.radians(self.config.saccade_threshold):
            if not self.saccade_active:
                self.saccade_active = True
                self.saccade_start_time = time.time()

        # Update eye position
        if self.saccade_active:
            # Fast saccadic movement
            saccade_duration = 0.1  # 100ms saccade
            saccade_progress = min(1.0, (time.time() - self.saccade_start_time) / saccade_duration)

            # S-curve interpolation for natural saccade
            t = 0.5 * (1 + math.sin(math.pi * (saccade_progress - 0.5)))
            eye_target = gaze_error * 0.7  # Eyes handle 70% of movement
            self.eye_position = self.eye_position * (1 - t) + eye_target * t

            if saccade_progress >= 1.0:
                self.saccade_active = False
        else:
            # Smooth pursuit
            eye_error = gaze_error * 0.7 - self.eye_position
            self.eye_position += eye_error * self.config.smoothing_alpha

        # Clamp eye position to range
        eye_range_rad = math.radians(self.config.eye_range)
        self.eye_position = np.clip(self.eye_position, -eye_range_rad, eye_range_rad)

        # Update head position if eyes exceed threshold
        eye_eccentricity = np.linalg.norm(self.eye_position)
        head_threshold = math.radians(self.config.head_follows_threshold)

        if eye_eccentricity > head_threshold:
            # Head follows eyes with delay
            head_error = gaze_error * 0.3  # Head handles remaining 30%
            self.head_position += head_error * self.config.smoothing_alpha * 0.5
        else:
            # Slowly return head to center
            self.head_position *= 0.98

        # Apply VOR (vestibulo-ocular reflex) for stabilization
        head_velocity = (self.head_position - self.head_position) / dt if dt > 0 else 0
        vor_compensation = head_velocity * self.config.vestibulo_ocular_gain
        self.eye_position += vor_compensation * dt

        # Convert to output formats
        gaze_point = GazePoint(
            x=float(self.eye_position[0] / eye_range_rad),
            y=float(self.eye_position[1] / eye_range_rad),
            confidence=1.0
        )

        head_angles = (
            math.degrees(self.head_position[0]),
            math.degrees(self.head_position[1])
        )

        return gaze_point, head_angles


# ==================== Main Vision-Servo Coordinator ====================

class VisionServoCoordinator:
    """Main coordinator for vision-servo integration."""

    def __init__(self,
                 vision_system: VisionSystem,
                 servo_controller: AsyncServoController,
                 config: Optional[VisionServoConfig] = None):
        """Initialize vision-servo coordinator.

        Args:
            vision_system: Vision system instance
            servo_controller: Servo controller instance
            config: Configuration (uses defaults if None)
        """
        self.vision = vision_system
        self.servos = servo_controller
        self.config = config or VisionServoConfig()

        # Components
        self.transformer = CoordinateTransformer(self.config)
        self.eye_head = EyeHeadCoordinator(self.config)
        self.pd_pan = PDController(
            self.config.pd_gain_p,
            self.config.pd_gain_d,
            self.config.deadband_pixels / 320  # Normalize deadband
        )
        self.pd_tilt = PDController(
            self.config.pd_gain_p,
            self.config.pd_gain_d,
            self.config.deadband_pixels / 240
        )
        self.kalman = KalmanFilter()

        # State
        self.tracking_mode = TrackingMode.SMOOTH
        self.current_target: Optional[TrackingTarget] = None
        self.target_history = deque(maxlen=self.config.prediction_window)
        self.last_update_time = time.time()
        self.idle_phase = 0.0

        # ESP32-CAM integration
        self.esp32_data: Optional[Dict[str, Any]] = None
        self.esp32_last_update = 0.0

        # Statistics
        self.stats = {
            'frames_processed': 0,
            'targets_tracked': 0,
            'saccades': 0,
            'mode_changes': 0
        }

        self._running = False
        self._update_task: Optional[asyncio.Task] = None

        logger.info("Vision-servo coordinator initialized",
                   tracking_mode=self.tracking_mode,
                   config=self.config)

    async def start(self):
        """Start vision-servo coordination loop."""
        if self._running:
            return

        self._running = True
        self._update_task = asyncio.create_task(self._update_loop())
        logger.info("Vision-servo coordinator started")

    async def stop(self):
        """Stop vision-servo coordination."""
        self._running = False

        if self._update_task:
            self._update_task.cancel()
            try:
                await self._update_task
            except asyncio.CancelledError:
                pass

        # Center servos
        await self.servos.center_all(speed=0.5)

        logger.info("Vision-servo coordinator stopped", stats=self.stats)

    def set_tracking_mode(self, mode: TrackingMode):
        """Change tracking mode.

        Args:
            mode: New tracking mode
        """
        if mode != self.tracking_mode:
            self.tracking_mode = mode
            self.stats['mode_changes'] += 1
            logger.info("Tracking mode changed", mode=mode)

    def update_esp32_data(self, data: Dict[str, Any]):
        """Update ESP32-CAM data for fusion.

        Args:
            data: ESP32-CAM detection data
        """
        self.esp32_data = data
        self.esp32_last_update = time.time()

    async def _update_loop(self):
        """Main update loop for vision-servo coordination."""
        update_interval = 1.0 / self.config.update_rate

        while self._running:
            try:
                start_time = time.time()

                # Get current scene from vision
                scene = self.vision.get_current_scene()

                if scene:
                    # Process scene and update tracking
                    await self._process_scene(scene)
                else:
                    # No scene data, run idle behavior
                    await self._idle_behavior()

                # Update statistics
                self.stats['frames_processed'] += 1

                # Maintain update rate
                elapsed = time.time() - start_time
                if elapsed < update_interval:
                    await asyncio.sleep(update_interval - elapsed)

            except Exception as e:
                logger.error("Vision-servo update error", error=str(e))
                await asyncio.sleep(0.1)

    async def _process_scene(self, scene: SceneContext):
        """Process scene and update servo positions.

        Args:
            scene: Current scene context
        """
        # Select tracking target
        target = self._select_target(scene)

        if target:
            self.current_target = target
            self.target_history.append((time.time(), target))
            self.stats['targets_tracked'] += 1

            # Update tracking based on mode
            if self.tracking_mode == TrackingMode.DIRECT:
                await self._direct_tracking(target)
            elif self.tracking_mode == TrackingMode.PREDICTIVE:
                await self._predictive_tracking(target)
            elif self.tracking_mode == TrackingMode.SMOOTH:
                await self._smooth_tracking(target)
            elif self.tracking_mode == TrackingMode.SCANNING:
                await self._scanning_behavior(scene)
            elif self.tracking_mode == TrackingMode.LOCKED:
                await self._locked_tracking(target)
        else:
            # No target, switch to idle/patrol
            if self.tracking_mode not in [TrackingMode.PATROL, TrackingMode.MANUAL]:
                await self._idle_behavior()

    def _select_target(self, scene: SceneContext) -> Optional[TrackingTarget]:
        """Select best tracking target from scene.

        Args:
            scene: Current scene context

        Returns:
            Selected tracking target or None
        """
        if not scene.people:
            return None

        # Get tracking targets from vision
        targets = self.vision.tracking_targets

        if not targets:
            return None

        # Score each target
        best_target = None
        best_score = -1.0

        for person_id, target in targets.items():
            score = target.priority

            # Find corresponding person
            person = next((p for p in scene.people if p.id == person_id), None)
            if person:
                # Boost score for children
                if person.age_group in ['child', 'toddler']:
                    score *= self.config.child_priority_boost

                # Boost score for costumes
                if person.costume_category != 'none':
                    score *= 1.5

                # Factor in distance (closer is better)
                if person.distance_meters:
                    score *= (5.0 / max(0.5, person.distance_meters))

            # Apply ESP32-CAM fusion if available
            if self.esp32_data and time.time() - self.esp32_last_update < self.config.fusion_timeout:
                # Fuse with ESP32 detection confidence
                if person_id in self.esp32_data.get('detections', {}):
                    esp32_conf = self.esp32_data['detections'][person_id].get('confidence', 0)
                    score = score * (1 - self.config.esp32_weight) + esp32_conf * self.config.esp32_weight

            if score > best_score:
                best_score = score
                best_target = target

        return best_target

    async def _direct_tracking(self, target: TrackingTarget):
        """Direct tracking without prediction.

        Args:
            target: Tracking target
        """
        # Convert target position to servo angles
        pan_angle, tilt_angle = self.transformer.normalized_to_angles(
            target.x, target.y, target.distance
        )

        # Apply servo calibration
        servo_pan, servo_tilt = self.transformer.apply_servo_calibration(
            pan_angle, tilt_angle
        )

        # Move servos
        await asyncio.gather(
            self.servos.move_to(ServoType.PAN, servo_pan, speed=1.0),
            self.servos.move_to(ServoType.TILT, servo_tilt, speed=1.0)
        )

        # Update eyes to match
        gaze_point = GazePoint(x=target.x, y=target.y, confidence=target.priority)
        # Eye update would be handled by eyes system

    async def _predictive_tracking(self, target: TrackingTarget):
        """Predictive tracking with lead compensation.

        Args:
            target: Tracking target
        """
        # Update Kalman filter
        measurement = np.array([target.x, target.y])
        self.kalman.update(measurement)

        # Predict future position
        pred_x, pred_y = self.kalman.get_prediction(self.config.lead_time)

        # Clamp predictions to valid range
        pred_x = np.clip(pred_x, -1.0, 1.0)
        pred_y = np.clip(pred_y, -1.0, 1.0)

        # Convert to servo angles
        pan_angle, tilt_angle = self.transformer.normalized_to_angles(
            pred_x, pred_y, target.distance
        )

        # Apply servo calibration
        servo_pan, servo_tilt = self.transformer.apply_servo_calibration(
            pan_angle, tilt_angle
        )

        # Move servos with predictive position
        await asyncio.gather(
            self.servos.move_to(ServoType.PAN, servo_pan, speed=1.2,
                              interpolation=InterpolationType.BEZIER_CUBIC),
            self.servos.move_to(ServoType.TILT, servo_tilt, speed=1.2,
                              interpolation=InterpolationType.BEZIER_CUBIC)
        )

    async def _smooth_tracking(self, target: TrackingTarget):
        """Smooth tracking with PD control and eye-head coordination.

        Args:
            target: Tracking target
        """
        # Update eye-head coordination
        gaze_point, (head_pan, head_tilt) = self.eye_head.update_gaze(
            target.x, target.y,
            time.time() - self.last_update_time
        )

        # Get current servo positions
        current_pan = self.servos.get_position(ServoType.PAN) or self.config.pan_center
        current_tilt = self.servos.get_position(ServoType.TILT) or self.config.tilt_center

        # Calculate PD control outputs
        pan_error = head_pan - (current_pan - self.config.pan_center)
        tilt_error = head_tilt - (current_tilt - self.config.tilt_center)

        pan_control = self.pd_pan.update(pan_error)
        tilt_control = self.pd_tilt.update(tilt_error)

        # Apply velocity limits
        pan_control = np.clip(pan_control, -self.config.max_velocity, self.config.max_velocity)
        tilt_control = np.clip(tilt_control, -self.config.max_velocity, self.config.max_velocity)

        # Calculate new positions
        new_pan = current_pan + pan_control * (1.0 / self.config.update_rate)
        new_tilt = current_tilt + tilt_control * (1.0 / self.config.update_rate)

        # Apply servo calibration and limits
        servo_pan, servo_tilt = self.transformer.apply_servo_calibration(
            new_pan - self.config.pan_center,
            new_tilt - self.config.tilt_center
        )

        # Move servos smoothly
        await asyncio.gather(
            self.servos.move_to(ServoType.PAN, servo_pan, speed=0.8,
                              interpolation=InterpolationType.EXPONENTIAL),
            self.servos.move_to(ServoType.TILT, servo_tilt, speed=0.8,
                              interpolation=InterpolationType.EXPONENTIAL)
        )

        # Track saccades
        if self.eye_head.saccade_active:
            self.stats['saccades'] += 1

        self.last_update_time = time.time()

    async def _scanning_behavior(self, scene: SceneContext):
        """Scan between multiple targets.

        Args:
            scene: Current scene context
        """
        if not scene.people or len(scene.people) < 2:
            await self._idle_behavior()
            return

        # Create scanning pattern between people
        scan_time = time.time() % (len(scene.people) * 2)  # 2 seconds per person
        target_index = int(scan_time / 2)

        if target_index < len(scene.people):
            person = scene.people[target_index]

            # Get tracking target for this person
            target = self.vision.tracking_targets.get(person.id)
            if target:
                # Smooth look at each person
                await self._smooth_tracking(target)

    async def _locked_tracking(self, target: TrackingTarget):
        """Locked tracking maintains focus on single target.

        Args:
            target: Tracking target
        """
        # Use predictive tracking for locked mode
        await self._predictive_tracking(target)

        # Hold gaze steady
        if target.zone == TrackingZone.INNER:
            # Target is centered, reduce movement
            await asyncio.sleep(self.config.attention_hold_time)

    async def _idle_behavior(self):
        """Idle behavior when no targets are present."""
        # Sinusoidal scanning pattern
        self.idle_phase += (1.0 / self.config.update_rate) / self.config.idle_scan_period

        # Figure-8 pattern
        pan_offset = math.sin(2 * math.pi * self.idle_phase) * 30
        tilt_offset = math.sin(4 * math.pi * self.idle_phase) * 15

        servo_pan = self.config.pan_center + pan_offset
        servo_tilt = self.config.tilt_center + tilt_offset

        # Slow idle movement
        await asyncio.gather(
            self.servos.move_to(ServoType.PAN, servo_pan, speed=0.3,
                              interpolation=InterpolationType.SINE_WAVE),
            self.servos.move_to(ServoType.TILT, servo_tilt, speed=0.3,
                              interpolation=InterpolationType.SINE_WAVE)
        )

    async def look_at_position(self, x: float, y: float, z: float,
                              duration: float = 1.0):
        """Look at specific 3D position.

        Args:
            x, y, z: World coordinates in meters
            duration: Movement duration
        """
        # Convert to spherical coordinates
        r, theta, phi = self.transformer.world_to_spherical(x, y, z)

        # Apply calibration
        servo_pan, servo_tilt = self.transformer.apply_servo_calibration(theta, phi)

        # Move to position
        await asyncio.gather(
            self.servos.move_to(ServoType.PAN, servo_pan, duration=duration,
                              interpolation=InterpolationType.BEZIER_CUBIC),
            self.servos.move_to(ServoType.TILT, servo_tilt, duration=duration,
                              interpolation=InterpolationType.BEZIER_CUBIC)
        )

    def get_current_gaze(self) -> GazePoint:
        """Get current gaze point.

        Returns:
            Current eye gaze point
        """
        return GazePoint(
            x=float(self.eye_head.eye_position[0] / math.radians(self.config.eye_range)),
            y=float(self.eye_head.eye_position[1] / math.radians(self.config.eye_range)),
            confidence=1.0 if self.current_target else 0.0
        )

    def get_tracking_stats(self) -> Dict[str, Any]:
        """Get tracking statistics.

        Returns:
            Dictionary of statistics
        """
        return {
            **self.stats,
            'mode': self.tracking_mode.name,
            'has_target': self.current_target is not None,
            'target_zone': self.current_target.zone.name if self.current_target else None,
            'esp32_active': time.time() - self.esp32_last_update < self.config.fusion_timeout
        }


# ==================== Factory Function ====================

async def create_vision_servo_bridge(
    vision_system: VisionSystem,
    servo_controller: AsyncServoController,
    config: Optional[VisionServoConfig] = None
) -> VisionServoCoordinator:
    """Create and initialize vision-servo bridge.

    Args:
        vision_system: Vision system instance
        servo_controller: Servo controller instance
        config: Optional configuration

    Returns:
        Initialized VisionServoCoordinator
    """
    coordinator = VisionServoCoordinator(vision_system, servo_controller, config)
    await coordinator.start()
    return coordinator