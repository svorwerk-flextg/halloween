"""
ESP32-CAM Client for ChatterPi

This module provides integration with ESP32-CAM modules for:
- Secondary wide-angle vision coverage
- Peripheral motion detection
- Network streaming of video/detections
- Multi-camera sensor fusion
- Distributed vision processing
"""

import asyncio
import time
import json
import socket
import struct
import numpy as np
from typing import Optional, Dict, Any, List, Tuple, Callable
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from enum import Enum, auto
import structlog
import aiohttp
import cv2
from collections import deque
import threading

logger = structlog.get_logger()


# ==================== Configuration ====================

@dataclass
class ESP32Config:
    """Configuration for ESP32-CAM module."""
    device_id: str = "esp32_cam_01"
    ip_address: str = "192.168.1.100"
    http_port: int = 80
    stream_port: int = 81
    udp_port: int = 8888

    # Camera settings
    resolution: str = "VGA"  # QVGA, CIF, VGA, SVGA, XGA, SXGA, UXGA
    jpeg_quality: int = 10  # 0-63, lower is better quality
    brightness: int = 0     # -2 to 2
    contrast: int = 0       # -2 to 2
    saturation: int = 0    # -2 to 2

    # Detection settings
    enable_face_detection: bool = True
    enable_motion_detection: bool = True
    motion_threshold: float = 0.1
    detection_interval: float = 0.1  # seconds

    # Network settings
    reconnect_interval: float = 5.0
    heartbeat_interval: float = 10.0
    stream_buffer_size: int = 65536

    # Performance
    max_fps: float = 10.0
    enable_compression: bool = True


class ESP32State(Enum):
    """ESP32-CAM connection states."""
    DISCONNECTED = auto()
    CONNECTING = auto()
    CONNECTED = auto()
    STREAMING = auto()
    ERROR = auto()


class DetectionType(Enum):
    """Types of detections from ESP32-CAM."""
    FACE = "face"
    MOTION = "motion"
    PERSON = "person"
    OBJECT = "object"


# ==================== Data Structures ====================

@dataclass
class ESP32Detection:
    """Detection from ESP32-CAM."""
    detection_type: DetectionType
    confidence: float
    bbox: Tuple[int, int, int, int]  # x, y, width, height
    timestamp: float = field(default_factory=time.time)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_normalized(self, width: int, height: int) -> Tuple[float, float, float, float]:
        """Convert to normalized coordinates.

        Args:
            width, height: Image dimensions

        Returns:
            Normalized bbox (0-1 range)
        """
        x, y, w, h = self.bbox
        return (x/width, y/height, w/width, h/height)


@dataclass
class ESP32Frame:
    """Frame from ESP32-CAM."""
    image: np.ndarray
    timestamp: float
    frame_id: int
    detections: List[ESP32Detection] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ESP32Status:
    """Status of ESP32-CAM module."""
    device_id: str
    state: ESP32State
    connected: bool
    ip_address: str
    uptime: float
    fps: float
    temperature: Optional[float] = None
    wifi_rssi: Optional[int] = None
    free_heap: Optional[int] = None
    last_seen: float = field(default_factory=time.time)


# ==================== ESP32 Protocol ====================

class ESP32Protocol:
    """Communication protocol for ESP32-CAM."""

    # Command codes
    CMD_GET_STATUS = 0x01
    CMD_SET_CONFIG = 0x02
    CMD_START_STREAM = 0x03
    CMD_STOP_STREAM = 0x04
    CMD_CAPTURE_FRAME = 0x05
    CMD_ENABLE_DETECTION = 0x06
    CMD_DISABLE_DETECTION = 0x07
    CMD_REBOOT = 0x08
    CMD_HEARTBEAT = 0x09

    # Response codes
    RESP_OK = 0x00
    RESP_ERROR = 0x01
    RESP_STATUS = 0x02
    RESP_FRAME = 0x03
    RESP_DETECTION = 0x04

    @staticmethod
    def encode_command(cmd: int, data: Optional[Dict] = None) -> bytes:
        """Encode command for ESP32.

        Args:
            cmd: Command code
            data: Optional command data

        Returns:
            Encoded command bytes
        """
        payload = json.dumps(data) if data else ""
        header = struct.pack("!BH", cmd, len(payload))
        return header + payload.encode()

    @staticmethod
    def decode_response(data: bytes) -> Tuple[int, Any]:
        """Decode response from ESP32.

        Args:
            data: Response bytes

        Returns:
            Response code and parsed data
        """
        if len(data) < 3:
            return ESP32Protocol.RESP_ERROR, None

        resp_code = data[0]
        payload_len = struct.unpack("!H", data[1:3])[0]

        if len(data) < 3 + payload_len:
            return ESP32Protocol.RESP_ERROR, None

        if payload_len > 0:
            payload = json.loads(data[3:3+payload_len].decode())
        else:
            payload = None

        return resp_code, payload


# ==================== Motion Detector ====================

class MotionDetector:
    """Simple motion detection for ESP32-CAM."""

    def __init__(self, threshold: float = 0.1, min_area: int = 500):
        """Initialize motion detector.

        Args:
            threshold: Motion threshold (0-1)
            min_area: Minimum contour area for detection
        """
        self.threshold = threshold
        self.min_area = min_area
        self.prev_frame: Optional[np.ndarray] = None
        self.motion_mask: Optional[np.ndarray] = None

    def detect(self, frame: np.ndarray) -> List[Tuple[int, int, int, int]]:
        """Detect motion in frame.

        Args:
            frame: Current frame

        Returns:
            List of motion bounding boxes
        """
        # Convert to grayscale
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (21, 21), 0)

        if self.prev_frame is None:
            self.prev_frame = gray
            return []

        # Compute difference
        frame_diff = cv2.absdiff(self.prev_frame, gray)
        _, thresh = cv2.threshold(frame_diff, int(255 * self.threshold), 255, cv2.THRESH_BINARY)

        # Dilate to fill gaps
        thresh = cv2.dilate(thresh, None, iterations=2)

        # Find contours
        contours, _ = cv2.findContours(thresh.copy(), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        motion_boxes = []
        for contour in contours:
            area = cv2.contourArea(contour)
            if area > self.min_area:
                x, y, w, h = cv2.boundingRect(contour)
                motion_boxes.append((x, y, w, h))

        # Update previous frame with weighted average
        self.prev_frame = cv2.addWeighted(gray, 0.7, self.prev_frame, 0.3, 0)
        self.motion_mask = thresh

        return motion_boxes


# ==================== ESP32-CAM Client ====================

class ESP32CamClient:
    """Client for ESP32-CAM module."""

    def __init__(self, config: Optional[ESP32Config] = None):
        """Initialize ESP32-CAM client.

        Args:
            config: ESP32 configuration
        """
        self.config = config or ESP32Config()
        self.state = ESP32State.DISCONNECTED
        self.status = ESP32Status(
            device_id=self.config.device_id,
            state=self.state,
            connected=False,
            ip_address=self.config.ip_address,
            uptime=0.0,
            fps=0.0
        )

        # Network components
        self.session: Optional[aiohttp.ClientSession] = None
        self.udp_socket: Optional[socket.socket] = None
        self.stream_reader: Optional[asyncio.StreamReader] = None

        # Detection components
        self.motion_detector = MotionDetector(self.config.motion_threshold)

        # Frame buffer
        self.frame_buffer = deque(maxlen=10)
        self.last_frame: Optional[ESP32Frame] = None
        self.frame_count = 0

        # Statistics
        self.fps_tracker = deque(maxlen=30)
        self.last_fps_time = time.time()
        self.stats = {
            'frames_received': 0,
            'detections_made': 0,
            'connection_attempts': 0,
            'errors': 0
        }

        # Tasks
        self._tasks: List[asyncio.Task] = []
        self._running = False

        # Callbacks
        self.on_frame: Optional[Callable[[ESP32Frame], None]] = None
        self.on_detection: Optional[Callable[[ESP32Detection], None]] = None
        self.on_status_change: Optional[Callable[[ESP32Status], None]] = None

        logger.info("ESP32-CAM client initialized",
                   device_id=self.config.device_id,
                   ip=self.config.ip_address)

    async def connect(self) -> bool:
        """Connect to ESP32-CAM module.

        Returns:
            True if connected successfully
        """
        if self.state == ESP32State.CONNECTED:
            return True

        self.state = ESP32State.CONNECTING
        self.stats['connection_attempts'] += 1

        try:
            # Create HTTP session
            if not self.session:
                self.session = aiohttp.ClientSession()

            # Test connection with status request
            url = f"http://{self.config.ip_address}:{self.config.http_port}/status"
            async with self.session.get(url, timeout=5) as resp:
                if resp.status == 200:
                    status_data = await resp.json()
                    self._update_status(status_data)

            # Setup UDP socket for commands
            self.udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp_socket.setblocking(False)

            # Configure camera settings
            await self._configure_camera()

            self.state = ESP32State.CONNECTED
            self.status.connected = True
            logger.info("Connected to ESP32-CAM", device_id=self.config.device_id)

            if self.on_status_change:
                self.on_status_change(self.status)

            return True

        except Exception as e:
            logger.error("Failed to connect to ESP32-CAM",
                        device_id=self.config.device_id, error=str(e))
            self.state = ESP32State.ERROR
            self.stats['errors'] += 1
            return False

    async def disconnect(self):
        """Disconnect from ESP32-CAM."""
        self._running = False

        # Cancel tasks
        for task in self._tasks:
            task.cancel()

        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

        # Close connections
        if self.session:
            await self.session.close()
            self.session = None

        if self.udp_socket:
            self.udp_socket.close()
            self.udp_socket = None

        self.state = ESP32State.DISCONNECTED
        self.status.connected = False

        logger.info("Disconnected from ESP32-CAM", device_id=self.config.device_id)

    async def start_streaming(self) -> bool:
        """Start video streaming from ESP32-CAM.

        Returns:
            True if streaming started
        """
        if self.state != ESP32State.CONNECTED:
            if not await self.connect():
                return False

        self._running = True

        # Start streaming task
        self._tasks.append(asyncio.create_task(self._stream_loop()))

        # Start heartbeat task
        self._tasks.append(asyncio.create_task(self._heartbeat_loop()))

        # Start detection task if enabled
        if self.config.enable_face_detection or self.config.enable_motion_detection:
            self._tasks.append(asyncio.create_task(self._detection_loop()))

        self.state = ESP32State.STREAMING
        logger.info("Started streaming from ESP32-CAM", device_id=self.config.device_id)

        return True

    async def stop_streaming(self):
        """Stop video streaming."""
        self._running = False

        # Send stop command
        if self.udp_socket:
            cmd = ESP32Protocol.encode_command(ESP32Protocol.CMD_STOP_STREAM)
            try:
                self.udp_socket.sendto(cmd, (self.config.ip_address, self.config.udp_port))
            except:
                pass

        self.state = ESP32State.CONNECTED
        logger.info("Stopped streaming from ESP32-CAM", device_id=self.config.device_id)

    async def capture_frame(self) -> Optional[ESP32Frame]:
        """Capture single frame from ESP32-CAM.

        Returns:
            Captured frame or None
        """
        if self.state not in [ESP32State.CONNECTED, ESP32State.STREAMING]:
            return None

        try:
            url = f"http://{self.config.ip_address}:{self.config.http_port}/capture"
            async with self.session.get(url, timeout=5) as resp:
                if resp.status == 200:
                    image_data = await resp.read()

                    # Decode JPEG
                    nparr = np.frombuffer(image_data, np.uint8)
                    image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

                    if image is not None:
                        frame = ESP32Frame(
                            image=image,
                            timestamp=time.time(),
                            frame_id=self.frame_count
                        )
                        self.frame_count += 1

                        # Run detection if enabled
                        if self.config.enable_motion_detection:
                            motion_boxes = self.motion_detector.detect(image)
                            for bbox in motion_boxes:
                                detection = ESP32Detection(
                                    detection_type=DetectionType.MOTION,
                                    confidence=1.0,
                                    bbox=bbox
                                )
                                frame.detections.append(detection)

                        return frame

        except Exception as e:
            logger.error("Failed to capture frame", error=str(e))
            self.stats['errors'] += 1

        return None

    async def _configure_camera(self):
        """Configure ESP32-CAM settings."""
        settings = {
            "resolution": self.config.resolution,
            "quality": self.config.jpeg_quality,
            "brightness": self.config.brightness,
            "contrast": self.config.contrast,
            "saturation": self.config.saturation
        }

        try:
            url = f"http://{self.config.ip_address}:{self.config.http_port}/control"
            async with self.session.post(url, json=settings, timeout=5) as resp:
                if resp.status == 200:
                    logger.debug("ESP32-CAM configured", settings=settings)
                else:
                    logger.warning("Failed to configure ESP32-CAM", status=resp.status)
        except Exception as e:
            logger.error("Camera configuration error", error=str(e))

    async def _stream_loop(self):
        """Main streaming loop."""
        stream_url = f"http://{self.config.ip_address}:{self.config.stream_port}/stream"

        while self._running:
            try:
                async with self.session.get(stream_url) as resp:
                    if resp.status != 200:
                        logger.error("Stream connection failed", status=resp.status)
                        await asyncio.sleep(self.config.reconnect_interval)
                        continue

                    # Read MJPEG stream
                    boundary = None
                    async for data in resp.content.iter_any():
                        if not self._running:
                            break

                        # Parse MJPEG boundary
                        if boundary is None:
                            # Look for boundary in headers
                            content_type = resp.headers.get('Content-Type', '')
                            if 'boundary=' in content_type:
                                boundary = content_type.split('boundary=')[-1].encode()

                        # Process frame data
                        await self._process_stream_data(data, boundary)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("Stream error", error=str(e))
                self.stats['errors'] += 1
                await asyncio.sleep(self.config.reconnect_interval)

    async def _process_stream_data(self, data: bytes, boundary: Optional[bytes]):
        """Process streaming data.

        Args:
            data: Stream data chunk
            boundary: MJPEG boundary marker
        """
        # Simple MJPEG parsing (would need more robust implementation)
        if b'\xff\xd8' in data and b'\xff\xd9' in data:  # JPEG markers
            # Extract JPEG image
            start = data.find(b'\xff\xd8')
            end = data.find(b'\xff\xd9') + 2

            if start >= 0 and end > start:
                jpeg_data = data[start:end]

                # Decode image
                nparr = np.frombuffer(jpeg_data, np.uint8)
                image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

                if image is not None:
                    # Create frame
                    frame = ESP32Frame(
                        image=image,
                        timestamp=time.time(),
                        frame_id=self.frame_count
                    )
                    self.frame_count += 1
                    self.stats['frames_received'] += 1

                    # Update FPS
                    self.fps_tracker.append(time.time())
                    if len(self.fps_tracker) > 1:
                        time_span = self.fps_tracker[-1] - self.fps_tracker[0]
                        if time_span > 0:
                            self.status.fps = len(self.fps_tracker) / time_span

                    # Store frame
                    self.last_frame = frame
                    self.frame_buffer.append(frame)

                    # Trigger callback
                    if self.on_frame:
                        asyncio.create_task(self._handle_frame_callback(frame))

    async def _handle_frame_callback(self, frame: ESP32Frame):
        """Handle frame callback safely.

        Args:
            frame: Received frame
        """
        try:
            if self.on_frame:
                if asyncio.iscoroutinefunction(self.on_frame):
                    await self.on_frame(frame)
                else:
                    self.on_frame(frame)
        except Exception as e:
            logger.error("Frame callback error", error=str(e))

    async def _detection_loop(self):
        """Detection processing loop."""
        while self._running:
            try:
                if self.last_frame and self.config.enable_motion_detection:
                    # Run motion detection
                    motion_boxes = self.motion_detector.detect(self.last_frame.image)

                    for bbox in motion_boxes:
                        detection = ESP32Detection(
                            detection_type=DetectionType.MOTION,
                            confidence=1.0,
                            bbox=bbox
                        )

                        self.stats['detections_made'] += 1

                        # Trigger callback
                        if self.on_detection:
                            if asyncio.iscoroutinefunction(self.on_detection):
                                await self.on_detection(detection)
                            else:
                                self.on_detection(detection)

                await asyncio.sleep(self.config.detection_interval)

            except Exception as e:
                logger.error("Detection error", error=str(e))
                await asyncio.sleep(1.0)

    async def _heartbeat_loop(self):
        """Send heartbeat to ESP32-CAM."""
        while self._running:
            try:
                # Send heartbeat command
                if self.udp_socket:
                    cmd = ESP32Protocol.encode_command(ESP32Protocol.CMD_HEARTBEAT)
                    self.udp_socket.sendto(cmd, (self.config.ip_address, self.config.udp_port))

                # Request status
                url = f"http://{self.config.ip_address}:{self.config.http_port}/status"
                async with self.session.get(url, timeout=5) as resp:
                    if resp.status == 200:
                        status_data = await resp.json()
                        self._update_status(status_data)

                await asyncio.sleep(self.config.heartbeat_interval)

            except Exception as e:
                logger.debug("Heartbeat error", error=str(e))
                await asyncio.sleep(self.config.heartbeat_interval)

    def _update_status(self, data: Dict[str, Any]):
        """Update status from ESP32-CAM data.

        Args:
            data: Status data from ESP32
        """
        self.status.uptime = data.get('uptime', 0)
        self.status.temperature = data.get('temperature')
        self.status.wifi_rssi = data.get('wifi_rssi')
        self.status.free_heap = data.get('free_heap')
        self.status.last_seen = time.time()

    def get_latest_frame(self) -> Optional[ESP32Frame]:
        """Get most recent frame.

        Returns:
            Latest frame or None
        """
        return self.last_frame

    def get_status(self) -> ESP32Status:
        """Get current ESP32-CAM status.

        Returns:
            Current status
        """
        self.status.state = self.state
        self.status.connected = self.state in [ESP32State.CONNECTED, ESP32State.STREAMING]
        return self.status

    def get_stats(self) -> Dict[str, Any]:
        """Get client statistics.

        Returns:
            Statistics dictionary
        """
        return {
            **self.stats,
            'fps': self.status.fps,
            'buffer_size': len(self.frame_buffer),
            'state': self.state.name
        }


# ==================== Multi-Camera Manager ====================

class ESP32CamNetwork:
    """Manages multiple ESP32-CAM modules."""

    def __init__(self):
        """Initialize ESP32-CAM network manager."""
        self.cameras: Dict[str, ESP32CamClient] = {}
        self._running = False

        logger.info("ESP32-CAM network manager initialized")

    async def add_camera(self, config: ESP32Config) -> bool:
        """Add ESP32-CAM to network.

        Args:
            config: Camera configuration

        Returns:
            True if added successfully
        """
        if config.device_id in self.cameras:
            logger.warning("Camera already exists", device_id=config.device_id)
            return False

        client = ESP32CamClient(config)

        if await client.connect():
            self.cameras[config.device_id] = client
            logger.info("Added ESP32-CAM to network", device_id=config.device_id)
            return True

        return False

    async def remove_camera(self, device_id: str):
        """Remove ESP32-CAM from network.

        Args:
            device_id: Device ID to remove
        """
        if device_id in self.cameras:
            await self.cameras[device_id].disconnect()
            del self.cameras[device_id]
            logger.info("Removed ESP32-CAM from network", device_id=device_id)

    async def start_all(self):
        """Start streaming from all cameras."""
        tasks = []
        for camera in self.cameras.values():
            tasks.append(camera.start_streaming())

        results = await asyncio.gather(*tasks, return_exceptions=True)

        success = sum(1 for r in results if r is True)
        logger.info(f"Started {success}/{len(self.cameras)} cameras")

    async def stop_all(self):
        """Stop all cameras."""
        tasks = []
        for camera in self.cameras.values():
            tasks.append(camera.stop_streaming())

        await asyncio.gather(*tasks, return_exceptions=True)
        logger.info("Stopped all cameras")

    def get_all_frames(self) -> Dict[str, ESP32Frame]:
        """Get latest frames from all cameras.

        Returns:
            Dictionary of device_id -> frame
        """
        frames = {}
        for device_id, camera in self.cameras.items():
            frame = camera.get_latest_frame()
            if frame:
                frames[device_id] = frame
        return frames

    def get_network_status(self) -> Dict[str, ESP32Status]:
        """Get status of all cameras.

        Returns:
            Dictionary of device_id -> status
        """
        return {
            device_id: camera.get_status()
            for device_id, camera in self.cameras.items()
        }


# ==================== Example Usage ====================

async def example_usage():
    """Example of using ESP32-CAM client."""

    # Configure ESP32-CAM
    config = ESP32Config(
        device_id="esp32_01",
        ip_address="192.168.1.100",
        enable_motion_detection=True
    )

    # Create client
    client = ESP32CamClient(config)

    # Setup callbacks
    def on_frame(frame: ESP32Frame):
        print(f"Received frame {frame.frame_id}")
        if frame.detections:
            print(f"  Detections: {len(frame.detections)}")

    def on_detection(detection: ESP32Detection):
        print(f"Detection: {detection.detection_type.value} at {detection.bbox}")

    client.on_frame = on_frame
    client.on_detection = on_detection

    try:
        # Connect and start streaming
        if await client.connect():
            await client.start_streaming()

            # Run for 30 seconds
            await asyncio.sleep(30)

            # Get stats
            print("Statistics:", client.get_stats())

    finally:
        # Cleanup
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(example_usage())