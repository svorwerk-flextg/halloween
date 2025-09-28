"""
System Integration Architecture for ChatterPi

This module provides the central nervous system that unifies all ChatterPi subsystems
with intelligent coordination, event-driven communication, and sensor fusion.
"""

import asyncio
import time
import math
import numpy as np
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List, Tuple, Callable, Set
from enum import Enum, auto
from datetime import datetime, timedelta
import logging
from contextlib import asynccontextmanager
from collections import deque, defaultdict
import weakref

# Import subsystem components
from ..hardware.servo_controller import AsyncServoController, ServoType, MovementCommand
from ..eyes.core.events.bus import EventBus, EventBusConfig, EventMessage, get_event_bus
from ..eyes.core.events.messages import EventFactory, EventCategory, EventPriority
from ..config.settings import settings

logger = logging.getLogger(__name__)


# ==================== Enums and Constants ====================

class SystemPriority(Enum):
    """Priority levels for system operations."""
    CRITICAL = 0      # Emergency, safety
    HIGH = 1          # Children detection, close proximity
    NORMAL = 2        # Standard interactions
    LOW = 3           # Background tasks, maintenance
    IDLE = 4          # When system is idle


class AttentionTarget(Enum):
    """Types of attention targets."""
    CHILD = auto()
    COSTUME = auto()
    FACE = auto()
    MOTION = auto()
    SOUND = auto()
    NETWORK_COMMAND = auto()
    IDLE_SCAN = auto()


class InteractionZone(Enum):
    """Interaction zones based on distance."""
    INTIMATE = auto()    # 0-0.5m - Very close interaction
    PERSONAL = auto()    # 0.5-1.5m - Normal conversation
    SOCIAL = auto()       # 1.5-3m - Group interaction
    PUBLIC = auto()       # 3m+ - Performance mode
    FAR = auto()          # Beyond interaction range


class BehaviorMode(Enum):
    """System behavior modes."""
    INDIVIDUAL = auto()   # One-on-one interaction
    SMALL_GROUP = auto()  # 2-4 people
    CROWD = auto()        # 5+ people
    PERFORMANCE = auto()  # Theatrical mode
    SCANNING = auto()     # Looking for targets
    TRACKING = auto()     # Following specific target
    IDLE = auto()         # Default movements


# ==================== Data Classes ====================

@dataclass
class AttentionScore:
    """Score for attention priority calculation."""
    target_id: str
    target_type: AttentionTarget
    score: float
    position_3d: Optional[Tuple[float, float, float]] = None  # x, y, z in meters
    confidence: float = 1.0
    timestamp: float = field(default_factory=time.time)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SensorFusionData:
    """Fused data from multiple sensors."""
    # RealSense data
    depth_position: Optional[Tuple[float, float, float]] = None
    depth_confidence: float = 0.0
    face_bbox: Optional[Tuple[int, int, int, int]] = None  # x, y, w, h

    # ESP32-CAM data
    esp32_position: Optional[Tuple[float, float]] = None  # pan, tilt angles
    esp32_confidence: float = 0.0
    motion_vector: Optional[Tuple[float, float]] = None

    # Fused result
    fused_position: Optional[Tuple[float, float, float]] = None
    fused_confidence: float = 0.0
    velocity: Optional[Tuple[float, float, float]] = None

    # Metadata
    timestamp: float = field(default_factory=time.time)
    target_id: str = ""
    is_child: bool = False
    has_costume: bool = False
    costume_type: Optional[str] = None


@dataclass
class KalmanState:
    """State for Kalman filter tracking."""
    position: np.ndarray  # [x, y, z]
    velocity: np.ndarray  # [vx, vy, vz]
    covariance: np.ndarray  # 6x6 covariance matrix
    timestamp: float
    measurement_noise: float = 0.1
    process_noise: float = 0.01


@dataclass
class SystemHealth:
    """System health monitoring data."""
    cpu_usage: float = 0.0
    memory_usage: float = 0.0
    gpu_usage: float = 0.0
    fps_vision: float = 0.0
    fps_render: float = 0.0
    event_queue_size: int = 0
    active_trackers: int = 0
    servo_health: Dict[str, bool] = field(default_factory=dict)
    sensor_status: Dict[str, bool] = field(default_factory=dict)
    last_update: float = field(default_factory=time.time)


# ==================== Attention System ====================

class AttentionSystem:
    """
    Manages attention priority and target selection.

    Implements a scoring system that considers:
    - Target type (children get highest priority)
    - Distance (closer targets score higher)
    - Motion (moving targets attract attention)
    - Time since last attention (fairness)
    - Costume detection
    """

    def __init__(self):
        self.current_target: Optional[AttentionScore] = None
        self.target_history: deque = deque(maxlen=100)
        self.attention_scores: Dict[str, AttentionScore] = {}
        self.last_attention_time: Dict[str, float] = {}
        self.priority_weights = {
            AttentionTarget.CHILD: 10.0,
            AttentionTarget.COSTUME: 7.0,
            AttentionTarget.FACE: 5.0,
            AttentionTarget.MOTION: 3.0,
            AttentionTarget.SOUND: 4.0,
            AttentionTarget.NETWORK_COMMAND: 8.0,
            AttentionTarget.IDLE_SCAN: 1.0
        }
        self.distance_decay = 0.5  # Exponential decay factor for distance
        self.recency_bonus = 2.0  # Bonus for new targets
        self.lock_duration = 2.0  # Seconds to lock onto target
        self.lock_timestamp = 0.0

    def update_scores(self, targets: List[SensorFusionData]) -> None:
        """Update attention scores for all targets."""
        current_time = time.time()

        # Decay old scores
        for target_id in list(self.attention_scores.keys()):
            if target_id not in [t.target_id for t in targets]:
                score = self.attention_scores[target_id]
                age = current_time - score.timestamp
                if age > 5.0:  # Remove old targets
                    del self.attention_scores[target_id]
                    if target_id in self.last_attention_time:
                        del self.last_attention_time[target_id]

        # Update scores for current targets
        for target in targets:
            score = self._calculate_score(target)
            self.attention_scores[target.target_id] = score

    def _calculate_score(self, target: SensorFusionData) -> AttentionScore:
        """Calculate attention score for a target."""
        score = 0.0
        current_time = time.time()

        # Determine target type
        if target.is_child:
            target_type = AttentionTarget.CHILD
        elif target.has_costume:
            target_type = AttentionTarget.COSTUME
        elif target.face_bbox is not None:
            target_type = AttentionTarget.FACE
        elif target.motion_vector is not None:
            target_type = AttentionTarget.MOTION
        else:
            target_type = AttentionTarget.IDLE_SCAN

        # Base score from target type
        score = self.priority_weights[target_type]

        # Distance modifier (closer is better)
        if target.fused_position:
            distance = math.sqrt(sum(x**2 for x in target.fused_position))
            distance_score = math.exp(-self.distance_decay * distance)
            score *= distance_score

        # Confidence modifier
        score *= target.fused_confidence

        # Recency bonus (new targets get attention)
        if target.target_id not in self.last_attention_time:
            score += self.recency_bonus
        else:
            # Fairness: reduce score if recently attended
            time_since_attention = current_time - self.last_attention_time[target.target_id]
            if time_since_attention < 10.0:
                score *= (time_since_attention / 10.0)

        # Motion bonus
        if target.velocity:
            motion_magnitude = math.sqrt(sum(v**2 for v in target.velocity))
            score += min(motion_magnitude * 2.0, 3.0)  # Cap motion bonus

        return AttentionScore(
            target_id=target.target_id,
            target_type=target_type,
            score=score,
            position_3d=target.fused_position,
            confidence=target.fused_confidence,
            timestamp=current_time,
            metadata={
                'is_child': target.is_child,
                'has_costume': target.has_costume,
                'costume_type': target.costume_type
            }
        )

    def select_target(self, force_new: bool = False) -> Optional[AttentionScore]:
        """
        Select the highest priority target for attention.

        Args:
            force_new: Force selection of a new target

        Returns:
            Selected attention target or None
        """
        current_time = time.time()

        # Check if current target is locked
        if (self.current_target and
            not force_new and
            current_time - self.lock_timestamp < self.lock_duration):
            # Verify target still exists
            if self.current_target.target_id in self.attention_scores:
                return self.current_target

        # Select new target
        if not self.attention_scores:
            self.current_target = None
            return None

        # Sort by score and select highest
        sorted_targets = sorted(
            self.attention_scores.values(),
            key=lambda x: x.score,
            reverse=True
        )

        new_target = sorted_targets[0]

        # Update tracking
        if new_target != self.current_target:
            if self.current_target:
                self.target_history.append(self.current_target)
                self.last_attention_time[self.current_target.target_id] = current_time

            self.current_target = new_target
            self.lock_timestamp = current_time

            logger.info(f"Attention switched to {new_target.target_type.name} "
                       f"(ID: {new_target.target_id}, Score: {new_target.score:.2f})")

        return self.current_target

    def get_zone(self, position: Optional[Tuple[float, float, float]]) -> InteractionZone:
        """Determine interaction zone based on distance."""
        if not position:
            return InteractionZone.FAR

        distance = math.sqrt(sum(x**2 for x in position))

        if distance < 0.5:
            return InteractionZone.INTIMATE
        elif distance < 1.5:
            return InteractionZone.PERSONAL
        elif distance < 3.0:
            return InteractionZone.SOCIAL
        elif distance < 5.0:
            return InteractionZone.PUBLIC
        else:
            return InteractionZone.FAR


# ==================== Sensor Fusion ====================

class SensorFusion:
    """
    Fuses data from multiple sensors using Kalman filtering.

    Combines:
    - RealSense depth and RGB data
    - ESP32-CAM visual tracking
    - Motion detection
    - Audio localization (if available)
    """

    def __init__(self):
        self.trackers: Dict[str, KalmanState] = {}
        self.max_trackers = 10
        self.max_prediction_time = 0.5  # Maximum time to predict ahead
        self.association_threshold = 1.0  # Meters for track association

    def fuse_sensors(
        self,
        realsense_data: Optional[Dict[str, Any]] = None,
        esp32_data: Optional[Dict[str, Any]] = None,
        audio_data: Optional[Dict[str, Any]] = None
    ) -> List[SensorFusionData]:
        """
        Fuse data from multiple sensors.

        Returns:
            List of fused sensor data for each detected target
        """
        fused_targets = []
        current_time = time.time()

        # Process RealSense data
        if realsense_data:
            for detection in realsense_data.get('detections', []):
                target_id = detection.get('id', f"rs_{time.time()}")

                # Get or create Kalman tracker
                if target_id not in self.trackers:
                    self._create_tracker(target_id, detection['position'])

                # Update tracker with measurement
                tracker = self.trackers[target_id]
                self._update_kalman(tracker, detection['position'], current_time)

                # Create fused data
                fused = SensorFusionData(
                    depth_position=tuple(tracker.position),
                    depth_confidence=detection.get('confidence', 0.8),
                    face_bbox=detection.get('bbox'),
                    fused_position=tuple(tracker.position),
                    fused_confidence=detection.get('confidence', 0.8),
                    velocity=tuple(tracker.velocity),
                    timestamp=current_time,
                    target_id=target_id,
                    is_child=detection.get('is_child', False),
                    has_costume=detection.get('has_costume', False),
                    costume_type=detection.get('costume_type')
                )
                fused_targets.append(fused)

        # Process ESP32-CAM data
        if esp32_data:
            for detection in esp32_data.get('detections', []):
                # Try to associate with existing target
                matched = False
                for target in fused_targets:
                    if self._can_associate(target, detection):
                        # Enhance existing target with ESP32 data
                        target.esp32_position = detection.get('angles')
                        target.esp32_confidence = detection.get('confidence', 0.6)
                        target.motion_vector = detection.get('motion')
                        # Weighted average for confidence
                        target.fused_confidence = (
                            target.depth_confidence * 0.7 +
                            target.esp32_confidence * 0.3
                        )
                        matched = True
                        break

                if not matched:
                    # Create new target from ESP32
                    target_id = f"esp_{time.time()}"
                    fused = SensorFusionData(
                        esp32_position=detection.get('angles'),
                        esp32_confidence=detection.get('confidence', 0.6),
                        motion_vector=detection.get('motion'),
                        fused_confidence=detection.get('confidence', 0.6),
                        timestamp=current_time,
                        target_id=target_id
                    )
                    fused_targets.append(fused)

        # Clean up old trackers
        self._cleanup_trackers(current_time)

        return fused_targets

    def _create_tracker(self, target_id: str, position: Tuple[float, float, float]):
        """Create a new Kalman tracker."""
        state = KalmanState(
            position=np.array(position),
            velocity=np.zeros(3),
            covariance=np.eye(6) * 0.1,
            timestamp=time.time()
        )
        self.trackers[target_id] = state

    def _update_kalman(
        self,
        tracker: KalmanState,
        measurement: Tuple[float, float, float],
        current_time: float
    ):
        """Update Kalman filter with new measurement."""
        dt = current_time - tracker.timestamp
        if dt <= 0:
            return

        # Predict step
        # State transition matrix
        F = np.eye(6)
        F[0:3, 3:6] = np.eye(3) * dt

        # Process noise
        Q = np.eye(6) * tracker.process_noise
        Q[3:6, 3:6] *= dt

        # Predict state
        x = np.concatenate([tracker.position, tracker.velocity])
        x_pred = F @ x
        P_pred = F @ tracker.covariance @ F.T + Q

        # Update step
        # Measurement matrix (we only measure position)
        H = np.zeros((3, 6))
        H[0:3, 0:3] = np.eye(3)

        # Measurement noise
        R = np.eye(3) * tracker.measurement_noise

        # Innovation
        z = np.array(measurement)
        y = z - H @ x_pred

        # Kalman gain
        S = H @ P_pred @ H.T + R
        K = P_pred @ H.T @ np.linalg.inv(S)

        # Update state
        x_new = x_pred + K @ y
        P_new = (np.eye(6) - K @ H) @ P_pred

        # Store updated state
        tracker.position = x_new[0:3]
        tracker.velocity = x_new[3:6]
        tracker.covariance = P_new
        tracker.timestamp = current_time

    def _can_associate(
        self,
        target: SensorFusionData,
        detection: Dict[str, Any]
    ) -> bool:
        """Check if detection can be associated with existing target."""
        # Simple distance-based association
        # In real implementation, would use more sophisticated matching
        if not target.fused_position or not detection.get('estimated_position'):
            return False

        distance = math.sqrt(
            sum((a - b)**2 for a, b in zip(
                target.fused_position,
                detection['estimated_position']
            ))
        )

        return distance < self.association_threshold

    def _cleanup_trackers(self, current_time: float):
        """Remove old trackers."""
        to_remove = []
        for target_id, tracker in self.trackers.items():
            if current_time - tracker.timestamp > 2.0:  # 2 seconds timeout
                to_remove.append(target_id)

        for target_id in to_remove:
            del self.trackers[target_id]

        # Limit number of trackers
        if len(self.trackers) > self.max_trackers:
            # Remove oldest
            sorted_trackers = sorted(
                self.trackers.items(),
                key=lambda x: x[1].timestamp
            )
            for target_id, _ in sorted_trackers[:-self.max_trackers]:
                del self.trackers[target_id]

    def predict_position(
        self,
        target_id: str,
        time_ahead: float
    ) -> Optional[Tuple[float, float, float]]:
        """Predict future position of a target."""
        if target_id not in self.trackers:
            return None

        tracker = self.trackers[target_id]
        time_ahead = min(time_ahead, self.max_prediction_time)

        predicted = tracker.position + tracker.velocity * time_ahead
        return tuple(predicted)


# ==================== Movement Controller ====================

class MovementController:
    """
    Controls servo movements with smooth trajectories and natural behaviors.

    Features:
    - Smooth pursuit tracking
    - Saccade generation
    - Natural idle movements
    - Speech-synchronized jaw movements
    - Safety limits and emergency stop
    """

    def __init__(self, servo_controller: AsyncServoController):
        self.servo_controller = servo_controller
        self.current_mode = BehaviorMode.IDLE
        self.tracking_target: Optional[Tuple[float, float, float]] = None
        self.last_saccade_time = 0.0
        self.saccade_interval = 3.0  # Seconds between saccades
        self.smooth_pursuit_gain = 0.3
        self.max_velocity = 90.0  # degrees/second
        self.comfort_zone = 10.0  # degrees of acceptable error

        # Idle movement parameters
        self.idle_patterns = [
            self._pattern_scan,
            self._pattern_figure_eight,
            self._pattern_random_look
        ]
        self.current_idle_pattern = 0
        self.idle_phase = 0.0

    async def update(
        self,
        target_position: Optional[Tuple[float, float, float]] = None,
        behavior_mode: BehaviorMode = BehaviorMode.IDLE
    ):
        """Update servo movements based on target and behavior mode."""
        self.current_mode = behavior_mode
        current_time = time.time()

        if behavior_mode == BehaviorMode.TRACKING and target_position:
            await self._track_target(target_position)
        elif behavior_mode == BehaviorMode.SCANNING:
            await self._scanning_movement()
        elif behavior_mode in [BehaviorMode.IDLE, BehaviorMode.PERFORMANCE]:
            await self._idle_movement()

        # Generate occasional saccades for realism
        if current_time - self.last_saccade_time > self.saccade_interval:
            await self._generate_saccade()
            self.last_saccade_time = current_time

    async def _track_target(self, position: Tuple[float, float, float]):
        """Smooth pursuit tracking of target."""
        # Convert 3D position to pan/tilt angles
        x, y, z = position

        # Calculate angles (assuming camera at origin)
        pan_angle = math.degrees(math.atan2(x, z))
        tilt_angle = math.degrees(math.atan2(y, z))

        # Get current position
        pan_state = self.servo_controller.get_state(ServoType.PAN)
        tilt_state = self.servo_controller.get_state(ServoType.TILT)

        if pan_state and tilt_state:
            # Calculate error
            pan_error = pan_angle - pan_state.current_angle
            tilt_error = tilt_angle - tilt_state.current_angle

            # Only move if error exceeds comfort zone
            if abs(pan_error) > self.comfort_zone:
                # Smooth pursuit with velocity limit
                pan_velocity = min(
                    abs(pan_error) * self.smooth_pursuit_gain,
                    self.max_velocity
                )
                await self.servo_controller.pan_head(
                    pan_angle,
                    speed=pan_velocity / self.max_velocity
                )

            if abs(tilt_error) > self.comfort_zone:
                tilt_velocity = min(
                    abs(tilt_error) * self.smooth_pursuit_gain,
                    self.max_velocity
                )
                await self.servo_controller.tilt_head(
                    tilt_angle,
                    speed=tilt_velocity / self.max_velocity
                )

    async def _scanning_movement(self):
        """Scanning pattern for finding targets."""
        # Simple horizontal scan
        phase = (time.time() % 10.0) / 10.0  # 10 second cycle

        if phase < 0.25:
            pan = 45 + (135 - 45) * (phase / 0.25)
        elif phase < 0.5:
            pan = 135
        elif phase < 0.75:
            pan = 135 - (135 - 45) * ((phase - 0.5) / 0.25)
        else:
            pan = 45

        await self.servo_controller.pan_head(pan, speed=0.3)

    async def _idle_movement(self):
        """Natural idle movements."""
        pattern = self.idle_patterns[self.current_idle_pattern]
        await pattern()

        # Occasionally switch patterns
        if random.random() < 0.01:  # 1% chance per update
            self.current_idle_pattern = (self.current_idle_pattern + 1) % len(self.idle_patterns)
            self.idle_phase = 0.0

    async def _pattern_scan(self):
        """Slow scanning pattern."""
        self.idle_phase += 0.01
        pan = 90 + 30 * math.sin(self.idle_phase)
        tilt = 90 + 10 * math.sin(self.idle_phase * 0.7)

        await self.servo_controller.pan_head(pan, speed=0.2)
        await self.servo_controller.tilt_head(tilt, speed=0.2)

    async def _pattern_figure_eight(self):
        """Figure-eight pattern."""
        self.idle_phase += 0.02
        pan = 90 + 20 * math.sin(self.idle_phase)
        tilt = 90 + 15 * math.sin(2 * self.idle_phase)

        await self.servo_controller.pan_head(pan, speed=0.3)
        await self.servo_controller.tilt_head(tilt, speed=0.3)

    async def _pattern_random_look(self):
        """Random looking around."""
        if random.random() < 0.02:  # 2% chance to look somewhere new
            pan = random.uniform(60, 120)
            tilt = random.uniform(75, 105)

            await self.servo_controller.pan_head(pan, speed=0.4)
            await self.servo_controller.tilt_head(tilt, speed=0.4)

    async def _generate_saccade(self):
        """Generate quick saccadic eye movement."""
        # Small, quick movement to simulate micro-saccades
        pan_state = self.servo_controller.get_state(ServoType.PAN)
        if pan_state:
            offset = random.uniform(-5, 5)
            new_pan = pan_state.current_angle + offset
            new_pan = max(45, min(135, new_pan))  # Clamp to limits

            # Fast movement for saccade
            await self.servo_controller.pan_head(new_pan, speed=2.0)

    async def sync_jaw_to_speech(
        self,
        amplitude: float,
        phoneme: Optional[str] = None
    ):
        """
        Synchronize jaw movement with speech.

        Args:
            amplitude: Speech amplitude (0-1)
            phoneme: Optional phoneme for more accurate sync
        """
        # Map amplitude to jaw position
        # Could be enhanced with phoneme-specific positions
        jaw_position = amplitude * 0.7  # Don't open fully

        # Adjust based on phoneme if available
        if phoneme:
            # Vowels open more
            if phoneme in ['a', 'e', 'i', 'o', 'u']:
                jaw_position *= 1.2
            # Consonants less
            elif phoneme in ['m', 'b', 'p']:
                jaw_position *= 0.5

        jaw_position = min(1.0, jaw_position)

        await self.servo_controller.move_jaw(jaw_position, speed=3.0)


# ==================== System Integrator ====================

class SystemIntegrator:
    """
    Central nervous system that unifies all ChatterPi subsystems.

    Responsibilities:
    - Unified event bus management
    - Sensory data flow coordination
    - Attention and priority management
    - Face tracking to servo control pipeline
    - Speech synchronization
    - System health monitoring
    - Emergency safety systems
    """

    def __init__(self):
        # Core systems
        self.event_bus: Optional[EventBus] = None
        self.attention_system = AttentionSystem()
        self.sensor_fusion = SensorFusion()
        self.servo_controller: Optional[AsyncServoController] = None
        self.movement_controller: Optional[MovementController] = None

        # System state
        self.system_health = SystemHealth()
        self.current_behavior = BehaviorMode.IDLE
        self.emergency_stop_flag = False
        self._running = False

        # Task management
        self._tasks: Dict[str, asyncio.Task] = {}
        self._update_rate = 30.0  # Hz
        self._health_check_interval = 5.0  # seconds

        # Event handlers
        self._event_handlers: Dict[str, Callable] = {}

        logger.info("System Integrator initialized")

    async def initialize(
        self,
        servo_controller: Optional[AsyncServoController] = None,
        event_bus_config: Optional[EventBusConfig] = None
    ):
        """Initialize all subsystems."""
        logger.info("Initializing System Integrator...")

        # Initialize event bus
        self.event_bus = get_event_bus(event_bus_config)
        await self.event_bus.start()

        # Initialize servo controller
        if servo_controller:
            self.servo_controller = servo_controller
        else:
            self.servo_controller = AsyncServoController()
            await self.servo_controller.initialize()

        self.movement_controller = MovementController(self.servo_controller)

        # Register event handlers
        await self._register_event_handlers()

        # Start background tasks
        self._running = True
        self._tasks['main_loop'] = asyncio.create_task(self._main_update_loop())
        self._tasks['health_monitor'] = asyncio.create_task(self._health_monitor_loop())
        self._tasks['event_processor'] = asyncio.create_task(self._event_processor_loop())

        logger.info("System Integrator initialized successfully")

    async def shutdown(self):
        """Shutdown all subsystems gracefully."""
        logger.info("Shutting down System Integrator...")

        self._running = False

        # Cancel all tasks
        for task_name, task in self._tasks.items():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            logger.debug(f"Task {task_name} cancelled")

        # Shutdown subsystems
        if self.event_bus:
            await self.event_bus.stop()

        if self.servo_controller:
            await self.servo_controller.cleanup()

        logger.info("System Integrator shutdown complete")

    async def _register_event_handlers(self):
        """Register handlers for different event types."""
        # Vision events
        self.event_bus.subscribe(
            self._handle_face_detection,
            event_type="face_detected"
        )
        self.event_bus.subscribe(
            self._handle_motion_detection,
            event_type="motion_detected"
        )
        self.event_bus.subscribe(
            self._handle_child_detection,
            event_type="child_detected"
        )
        self.event_bus.subscribe(
            self._handle_costume_detection,
            event_type="costume_detected"
        )

        # Audio events
        self.event_bus.subscribe(
            self._handle_speech_event,
            event_type="speech_detected"
        )
        self.event_bus.subscribe(
            self._handle_audio_amplitude,
            event_type="audio_amplitude"
        )

        # Network events
        self.event_bus.subscribe(
            self._handle_network_command,
            event_type="network_command"
        )

        # System events
        self.event_bus.subscribe(
            self._handle_emergency_stop,
            event_type="emergency_stop"
        )

    async def _main_update_loop(self):
        """Main update loop for system coordination."""
        update_interval = 1.0 / self._update_rate

        while self._running:
            try:
                loop_start = time.time()

                # Check emergency stop
                if self.emergency_stop_flag:
                    await self._execute_emergency_stop()
                    continue

                # Get sensor fusion data
                # In real implementation, would get actual sensor data
                sensor_data = await self._get_sensor_data()
                fused_targets = self.sensor_fusion.fuse_sensors(**sensor_data)

                # Update attention system
                self.attention_system.update_scores(fused_targets)
                current_target = self.attention_system.select_target()

                # Determine behavior mode
                self._update_behavior_mode(fused_targets, current_target)

                # Update movement controller
                target_position = None
                if current_target and current_target.position_3d:
                    target_position = current_target.position_3d

                    # Predict ahead for smoother tracking
                    predicted = self.sensor_fusion.predict_position(
                        current_target.target_id,
                        0.1  # 100ms ahead
                    )
                    if predicted:
                        target_position = predicted

                await self.movement_controller.update(
                    target_position,
                    self.current_behavior
                )

                # Publish system state event
                await self._publish_system_state()

                # Maintain update rate
                elapsed = time.time() - loop_start
                if elapsed < update_interval:
                    await asyncio.sleep(update_interval - elapsed)

            except Exception as e:
                logger.error(f"Error in main update loop: {e}")
                await asyncio.sleep(0.1)

    async def _event_processor_loop(self):
        """Process high-priority events."""
        while self._running:
            try:
                # Wait for critical events
                event = await self.event_bus.wait_for(
                    "critical_event",
                    timeout=0.1
                )

                if event:
                    await self._handle_critical_event(event)

            except Exception as e:
                logger.error(f"Error in event processor: {e}")
                await asyncio.sleep(0.01)

    async def _health_monitor_loop(self):
        """Monitor system health."""
        while self._running:
            try:
                await asyncio.sleep(self._health_check_interval)

                # Update health metrics
                self.system_health.last_update = time.time()

                # Check servo health
                if self.servo_controller:
                    for servo_type in [ServoType.JAW, ServoType.PAN, ServoType.TILT]:
                        state = self.servo_controller.get_state(servo_type)
                        self.system_health.servo_health[servo_type.value] = (
                            state is not None and not state.is_moving
                        )

                # Check event bus health
                if self.event_bus:
                    metrics = self.event_bus.get_metrics()
                    if metrics:
                        self.system_health.event_queue_size = metrics.current_queue_size

                # Check tracker count
                self.system_health.active_trackers = len(self.sensor_fusion.trackers)

                # Publish health event
                await self.event_bus.publish(
                    "system_health",
                    data={'health': self.system_health.__dict__}
                )

            except Exception as e:
                logger.error(f"Error in health monitor: {e}")

    def _update_behavior_mode(
        self,
        targets: List[SensorFusionData],
        current_target: Optional[AttentionScore]
    ):
        """Update system behavior mode based on context."""
        num_targets = len(targets)

        if num_targets == 0:
            self.current_behavior = BehaviorMode.SCANNING
        elif num_targets == 1:
            self.current_behavior = BehaviorMode.INDIVIDUAL
        elif num_targets <= 4:
            self.current_behavior = BehaviorMode.SMALL_GROUP
        else:
            self.current_behavior = BehaviorMode.CROWD

        # Override for tracking
        if current_target and current_target.score > 5.0:
            self.current_behavior = BehaviorMode.TRACKING

    async def _get_sensor_data(self) -> Dict[str, Any]:
        """Get data from all sensors (placeholder)."""
        # In real implementation, would interface with actual sensors
        return {
            'realsense_data': None,
            'esp32_data': None,
            'audio_data': None
        }

    async def _publish_system_state(self):
        """Publish current system state."""
        state = {
            'behavior_mode': self.current_behavior.name,
            'current_target': self.attention_system.current_target.target_id
                if self.attention_system.current_target else None,
            'num_targets': len(self.attention_system.attention_scores),
            'health': self.system_health.__dict__
        }

        await self.event_bus.publish(
            "system_state",
            data=state,
            priority=EventPriority.LOW
        )

    # ==================== Event Handlers ====================

    async def _handle_face_detection(self, event: EventMessage):
        """Handle face detection event."""
        data = event.data

        # Create sensor fusion data
        fusion_data = SensorFusionData(
            depth_position=data.get('position'),
            depth_confidence=data.get('confidence', 0.8),
            face_bbox=data.get('bbox'),
            target_id=data.get('face_id', f"face_{time.time()}"),
            timestamp=time.time()
        )

        # Update attention system
        self.attention_system.update_scores([fusion_data])

    async def _handle_motion_detection(self, event: EventMessage):
        """Handle motion detection event."""
        data = event.data

        fusion_data = SensorFusionData(
            motion_vector=data.get('motion_vector'),
            esp32_confidence=data.get('confidence', 0.6),
            target_id=f"motion_{time.time()}",
            timestamp=time.time()
        )

        self.attention_system.update_scores([fusion_data])

    async def _handle_child_detection(self, event: EventMessage):
        """Handle child detection event (high priority)."""
        data = event.data

        fusion_data = SensorFusionData(
            depth_position=data.get('position'),
            depth_confidence=data.get('confidence', 0.9),
            face_bbox=data.get('bbox'),
            target_id=data.get('child_id', f"child_{time.time()}"),
            is_child=True,
            timestamp=time.time()
        )

        self.attention_system.update_scores([fusion_data])

        # Force attention switch for children
        self.attention_system.select_target(force_new=True)

    async def _handle_costume_detection(self, event: EventMessage):
        """Handle costume detection event."""
        data = event.data

        fusion_data = SensorFusionData(
            depth_position=data.get('position'),
            depth_confidence=data.get('confidence', 0.85),
            target_id=data.get('person_id', f"costume_{time.time()}"),
            has_costume=True,
            costume_type=data.get('costume_type'),
            timestamp=time.time()
        )

        self.attention_system.update_scores([fusion_data])

    async def _handle_speech_event(self, event: EventMessage):
        """Handle speech detection for jaw sync."""
        data = event.data

        amplitude = data.get('amplitude', 0.0)
        phoneme = data.get('phoneme')

        if self.movement_controller:
            await self.movement_controller.sync_jaw_to_speech(amplitude, phoneme)

    async def _handle_audio_amplitude(self, event: EventMessage):
        """Handle audio amplitude for jaw movement."""
        data = event.data
        amplitude = data.get('amplitude', 0.0)

        if self.movement_controller:
            await self.movement_controller.sync_jaw_to_speech(amplitude)

    async def _handle_network_command(self, event: EventMessage):
        """Handle network control commands."""
        data = event.data
        command = data.get('command')

        if command == 'look_at':
            position = data.get('position')
            if position and self.movement_controller:
                await self.movement_controller._track_target(position)

        elif command == 'set_behavior':
            mode_name = data.get('mode')
            if mode_name:
                try:
                    self.current_behavior = BehaviorMode[mode_name.upper()]
                except KeyError:
                    logger.warning(f"Unknown behavior mode: {mode_name}")

        elif command == 'emergency_stop':
            await self._handle_emergency_stop(event)

    async def _handle_emergency_stop(self, event: EventMessage):
        """Handle emergency stop event."""
        logger.warning("EMERGENCY STOP TRIGGERED")
        self.emergency_stop_flag = True

    async def _handle_critical_event(self, event: EventMessage):
        """Handle critical system events."""
        logger.critical(f"Critical event: {event.event_type}")

        # Take appropriate action based on event type
        if event.event_type == "system_failure":
            await self._execute_emergency_stop()

    async def _execute_emergency_stop(self):
        """Execute emergency stop procedure."""
        try:
            # Stop all servos
            if self.servo_controller:
                await self.servo_controller.emergency_stop()

            # Clear attention system
            self.attention_system.attention_scores.clear()
            self.attention_system.current_target = None

            # Set idle behavior
            self.current_behavior = BehaviorMode.IDLE

            # Publish emergency stop event
            await self.event_bus.publish(
                "emergency_stop_executed",
                priority=EventPriority.CRITICAL
            )

            # Reset flag after brief delay
            await asyncio.sleep(1.0)
            self.emergency_stop_flag = False

        except Exception as e:
            logger.error(f"Error during emergency stop: {e}")

    # ==================== Public Interface ====================

    async def set_attention_target(
        self,
        position: Tuple[float, float, float],
        target_type: AttentionTarget = AttentionTarget.FACE,
        priority: float = 5.0
    ):
        """Manually set attention target."""
        target_id = f"manual_{time.time()}"

        score = AttentionScore(
            target_id=target_id,
            target_type=target_type,
            score=priority,
            position_3d=position,
            confidence=1.0
        )

        self.attention_system.attention_scores[target_id] = score
        self.attention_system.select_target(force_new=True)

    async def trigger_behavior(self, behavior: BehaviorMode):
        """Trigger specific behavior mode."""
        self.current_behavior = behavior

        await self.event_bus.publish(
            "behavior_changed",
            data={'behavior': behavior.name}
        )

    def get_system_health(self) -> SystemHealth:
        """Get current system health."""
        return self.system_health

    def get_attention_state(self) -> Dict[str, Any]:
        """Get current attention system state."""
        return {
            'current_target': self.attention_system.current_target.__dict__
                if self.attention_system.current_target else None,
            'num_targets': len(self.attention_system.attention_scores),
            'targets': [
                {'id': k, 'score': v.score, 'type': v.target_type.name}
                for k, v in self.attention_system.attention_scores.items()
            ]
        }


# ==================== Context Manager Support ====================

@asynccontextmanager
async def create_system_integrator(**kwargs):
    """
    Context manager for System Integrator.

    Example:
        async with create_system_integrator() as integrator:
            await integrator.trigger_behavior(BehaviorMode.SCANNING)
    """
    integrator = SystemIntegrator()
    await integrator.initialize(**kwargs)
    try:
        yield integrator
    finally:
        await integrator.shutdown()


# ==================== Main Entry Point (for testing) ====================

async def main():
    """Test the system integrator."""
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    async with create_system_integrator() as integrator:
        logger.info("System Integrator running...")

        # Test attention system
        await integrator.set_attention_target(
            position=(1.0, 0.5, 2.0),
            target_type=AttentionTarget.CHILD,
            priority=10.0
        )

        # Test behavior modes
        for behavior in [BehaviorMode.SCANNING, BehaviorMode.TRACKING, BehaviorMode.IDLE]:
            await integrator.trigger_behavior(behavior)
            await asyncio.sleep(3)

        # Get system state
        health = integrator.get_system_health()
        attention = integrator.get_attention_state()

        logger.info(f"System Health: {health}")
        logger.info(f"Attention State: {attention}")

        # Run for a while
        await asyncio.sleep(10)


if __name__ == "__main__":
    import random
    asyncio.run(main())