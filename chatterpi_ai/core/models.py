"""
ChatterPi Domain Models

Comprehensive Pydantic v2 models for AI animatronic system with face tracking,
procedural animation, and adaptive conversation management.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum, auto
from typing import Optional, List, Dict, Any, Tuple, Union
from uuid import UUID, uuid4

import numpy as np
from pydantic import (
    BaseModel,
    Field,
    field_validator,
    model_validator,
    ConfigDict,
    conint,
    confloat,
    constr,
)


# =====================================================================
# Enums and Constants
# =====================================================================

class CostumeCategory(str, Enum):
    """Halloween costume categories for visitor classification."""
    SUPERHERO = "superhero"
    PRINCESS = "princess"
    MONSTER = "monster"
    ANIMAL = "animal"
    PIRATE = "pirate"
    WITCH_WIZARD = "witch_wizard"
    SKELETON = "skeleton"
    GHOST = "ghost"
    VAMPIRE = "vampire"
    ZOMBIE = "zombie"
    ROBOT = "robot"
    FAIRY = "fairy"
    NINJA = "ninja"
    COWBOY = "cowboy"
    OTHER = "other"
    NONE = "none"  # No costume detected


class VisitorAge(str, Enum):
    """Age categories for adaptive interaction."""
    TODDLER = "toddler"  # 2-4 years
    CHILD = "child"      # 5-10 years
    TEEN = "teen"        # 11-17 years
    ADULT = "adult"      # 18+ years
    UNKNOWN = "unknown"


class EmotionState(str, Enum):
    """Emotional states for conversation and animation."""
    FRIENDLY = "friendly"
    SPOOKY = "spooky"
    EXCITED = "excited"
    MYSTERIOUS = "mysterious"
    PLAYFUL = "playful"
    DRAMATIC = "dramatic"
    CALM = "calm"
    SURPRISED = "surprised"


class InteractionMode(str, Enum):
    """Interaction modes based on crowd dynamics."""
    INDIVIDUAL = "individual"      # One person
    SMALL_GROUP = "small_group"    # 2-4 people
    CROWD = "crowd"                # 5+ people
    IDLE = "idle"                   # No one present


class TrackingZone(str, Enum):
    """Spatial zones for tracking behavior."""
    INNER = "inner"          # Close range - eyes only
    OUTER = "outer"          # Medium range - trigger head movement
    PERIPHERAL = "peripheral"  # Edge of detection - awareness only
    OUT_OF_RANGE = "out_of_range"


class EasingType(str, Enum):
    """Animation easing functions."""
    LINEAR = "linear"
    EASE_IN = "ease_in"
    EASE_OUT = "ease_out"
    EASE_IN_OUT = "ease_in_out"
    CUBIC_IN = "cubic_in"
    CUBIC_OUT = "cubic_out"
    CUBIC_IN_OUT = "cubic_in_out"
    BOUNCE = "bounce"
    ELASTIC = "elastic"


class TrackingMode(str, Enum):
    """Head tracking behavior modes."""
    DIRECT = "direct"        # Direct tracking of target
    SMOOTH = "smooth"        # Smoothed tracking with lag
    PREDICTIVE = "predictive"  # Predict future position
    SCANNING = "scanning"    # Scan between multiple targets
    FIXED = "fixed"          # Hold current position


# =====================================================================
# Person/Visitor Models
# =====================================================================

class Position3D(BaseModel):
    """3D position from RealSense depth camera."""
    x: confloat(ge=-10.0, le=10.0) = Field(
        description="Horizontal position in meters (right is positive)"
    )
    y: confloat(ge=-10.0, le=10.0) = Field(
        description="Vertical position in meters (up is positive)"
    )
    z: confloat(ge=0.0, le=20.0) = Field(
        description="Depth/distance in meters from camera"
    )

    model_config = ConfigDict(frozen=True)

    def to_numpy(self) -> np.ndarray:
        """Convert to numpy array."""
        return np.array([self.x, self.y, self.z])

    def distance_to(self, other: Position3D) -> float:
        """Calculate Euclidean distance to another position."""
        return float(np.linalg.norm(self.to_numpy() - other.to_numpy()))

    def to_spherical(self) -> Tuple[float, float, float]:
        """Convert to spherical coordinates (r, theta, phi)."""
        r = float(np.linalg.norm(self.to_numpy()))
        theta = float(np.arctan2(self.y, self.x))  # Azimuth
        phi = float(np.arccos(self.z / r) if r > 0 else 0)  # Elevation
        return r, theta, phi


class FaceRect(BaseModel):
    """Bounding box for detected face."""
    x: conint(ge=0) = Field(description="Left edge pixel coordinate")
    y: conint(ge=0) = Field(description="Top edge pixel coordinate")
    width: conint(ge=1) = Field(description="Width in pixels")
    height: conint(ge=1) = Field(description="Height in pixels")

    model_config = ConfigDict(frozen=True)

    @property
    def center(self) -> Tuple[int, int]:
        """Get center point of bounding box."""
        return (self.x + self.width // 2, self.y + self.height // 2)

    @property
    def area(self) -> int:
        """Calculate area of bounding box."""
        return self.width * self.height

    def contains_point(self, x: int, y: int) -> bool:
        """Check if point is within bounding box."""
        return (self.x <= x <= self.x + self.width and
                self.y <= y <= self.y + self.height)

    def intersection_over_union(self, other: FaceRect) -> float:
        """Calculate IoU with another bounding box."""
        x1 = max(self.x, other.x)
        y1 = max(self.y, other.y)
        x2 = min(self.x + self.width, other.x + other.width)
        y2 = min(self.y + self.height, other.y + other.height)

        if x2 < x1 or y2 < y1:
            return 0.0

        intersection = (x2 - x1) * (y2 - y1)
        union = self.area + other.area - intersection
        return intersection / union if union > 0 else 0.0


class DetectedPerson(BaseModel):
    """Represents a detected person in the scene."""
    id: UUID = Field(default_factory=uuid4)
    position: Position3D
    face_rect: Optional[FaceRect] = None
    age_estimate: VisitorAge = VisitorAge.UNKNOWN
    costume_category: CostumeCategory = CostumeCategory.NONE
    tracking_confidence: confloat(ge=0.0, le=1.0) = Field(
        default=0.5,
        description="Confidence score for detection/tracking"
    )
    velocity: Optional[Position3D] = Field(
        default=None,
        description="Estimated velocity vector"
    )
    last_seen: datetime = Field(default_factory=datetime.now)
    tracking_zone: TrackingZone = TrackingZone.OUT_OF_RANGE

    model_config = ConfigDict(use_enum_values=False)

    @field_validator('tracking_zone', mode='before')
    @classmethod
    def calculate_tracking_zone(cls, v: Any, info) -> TrackingZone:
        """Auto-calculate tracking zone based on position if not provided."""
        if isinstance(v, TrackingZone):
            return v

        position = info.data.get('position')
        if not position:
            return TrackingZone.OUT_OF_RANGE

        distance = position.z
        if distance < 1.0:
            return TrackingZone.INNER
        elif distance < 3.0:
            return TrackingZone.OUTER
        elif distance < 5.0:
            return TrackingZone.PERIPHERAL
        else:
            return TrackingZone.OUT_OF_RANGE

    def is_child(self) -> bool:
        """Check if person is likely a child."""
        return self.age_estimate in (VisitorAge.TODDLER, VisitorAge.CHILD)

    def time_since_seen(self) -> float:
        """Get seconds since last seen."""
        return (datetime.now() - self.last_seen).total_seconds()


class SceneContext(BaseModel):
    """Overall scene understanding with multiple people."""
    detected_people: List[DetectedPerson] = Field(default_factory=list)
    primary_focus: Optional[UUID] = Field(
        default=None,
        description="ID of person currently being focused on"
    )
    crowd_size: conint(ge=0) = Field(default=0)
    interaction_mode: InteractionMode = InteractionMode.IDLE
    timestamp: datetime = Field(default_factory=datetime.now)

    model_config = ConfigDict(use_enum_values=False)

    @model_validator(mode='after')
    def validate_scene(self) -> SceneContext:
        """Validate scene consistency."""
        # Update crowd size
        self.crowd_size = len(self.detected_people)

        # Auto-set interaction mode based on crowd size
        if self.crowd_size == 0:
            self.interaction_mode = InteractionMode.IDLE
        elif self.crowd_size == 1:
            self.interaction_mode = InteractionMode.INDIVIDUAL
        elif self.crowd_size <= 4:
            self.interaction_mode = InteractionMode.SMALL_GROUP
        else:
            self.interaction_mode = InteractionMode.CROWD

        # Validate primary focus
        if self.primary_focus:
            person_ids = {p.id for p in self.detected_people}
            if self.primary_focus not in person_ids:
                self.primary_focus = None

        return self

    def get_primary_person(self) -> Optional[DetectedPerson]:
        """Get the person currently being focused on."""
        if not self.primary_focus:
            return None
        return next(
            (p for p in self.detected_people if p.id == self.primary_focus),
            None
        )

    def get_closest_person(self) -> Optional[DetectedPerson]:
        """Get the closest detected person."""
        if not self.detected_people:
            return None
        return min(self.detected_people, key=lambda p: p.position.z)

    def get_children(self) -> List[DetectedPerson]:
        """Get all detected children."""
        return [p for p in self.detected_people if p.is_child()]


# =====================================================================
# Animation Models
# =====================================================================

class ServoCommand(BaseModel):
    """Command for controlling a servo motor."""
    servo_id: conint(ge=0, le=31) = Field(description="Servo channel ID")
    target_angle: confloat(ge=-180.0, le=180.0) = Field(
        description="Target angle in degrees"
    )
    speed: confloat(ge=0.0, le=1.0) = Field(
        default=0.5,
        description="Movement speed (0=slowest, 1=fastest)"
    )
    acceleration: confloat(ge=0.0, le=1.0) = Field(
        default=0.3,
        description="Acceleration curve"
    )
    easing: EasingType = Field(
        default=EasingType.EASE_IN_OUT,
        description="Easing function for smooth motion"
    )
    duration_ms: Optional[conint(ge=0)] = Field(
        default=None,
        description="Optional fixed duration in milliseconds"
    )

    model_config = ConfigDict(use_enum_values=False)

    def to_pwm_value(self, min_pulse: int = 150, max_pulse: int = 600) -> int:
        """Convert angle to PWM pulse value."""
        # Map -180 to 180 degrees to min_pulse to max_pulse
        normalized = (self.target_angle + 180) / 360
        return int(min_pulse + normalized * (max_pulse - min_pulse))


class JawMovement(BaseModel):
    """Jaw movement for speech synchronization."""
    position: confloat(ge=0.0, le=1.0) = Field(
        description="Jaw opening (0=closed, 1=fully open)"
    )
    timestamp_ms: conint(ge=0) = Field(
        description="Timing in milliseconds from start"
    )
    phoneme: Optional[str] = Field(
        default=None,
        description="Associated phoneme for lip sync"
    )
    hold_duration_ms: conint(ge=0) = Field(
        default=50,
        description="Duration to hold position"
    )

    model_config = ConfigDict(frozen=True)

    def to_servo_angle(self, max_angle: float = 30.0) -> float:
        """Convert jaw position to servo angle."""
        return self.position * max_angle


class HeadMovement(BaseModel):
    """Head movement for tracking and expression."""
    pan_angle: confloat(ge=-90.0, le=90.0) = Field(
        description="Horizontal rotation in degrees"
    )
    tilt_angle: confloat(ge=-45.0, le=45.0) = Field(
        description="Vertical rotation in degrees"
    )
    tracking_mode: TrackingMode = TrackingMode.SMOOTH
    speed: confloat(ge=0.0, le=1.0) = Field(default=0.3)
    timestamp_ms: conint(ge=0) = Field(default=0)

    model_config = ConfigDict(use_enum_values=False)

    def to_servo_commands(
        self,
        pan_servo_id: int = 0,
        tilt_servo_id: int = 1
    ) -> List[ServoCommand]:
        """Convert to servo commands."""
        return [
            ServoCommand(
                servo_id=pan_servo_id,
                target_angle=self.pan_angle,
                speed=self.speed,
                easing=EasingType.EASE_IN_OUT if self.tracking_mode == TrackingMode.SMOOTH else EasingType.LINEAR
            ),
            ServoCommand(
                servo_id=tilt_servo_id,
                target_angle=self.tilt_angle,
                speed=self.speed,
                easing=EasingType.EASE_IN_OUT if self.tracking_mode == TrackingMode.SMOOTH else EasingType.LINEAR
            )
        ]


class AnimationFrame(BaseModel):
    """Single frame in an animation sequence."""
    timestamp_ms: conint(ge=0) = Field(description="Frame timing")
    servo_commands: List[ServoCommand] = Field(default_factory=list)
    jaw_movement: Optional[JawMovement] = None
    head_movement: Optional[HeadMovement] = None

    model_config = ConfigDict(frozen=True)


class AnimationSequence(BaseModel):
    """Complete animation sequence with timed movements."""
    name: str = Field(description="Animation name")
    frames: List[AnimationFrame] = Field(default_factory=list)
    duration_ms: conint(ge=0) = Field(
        default=0,
        description="Total duration (auto-calculated if 0)"
    )
    loop: bool = Field(default=False)
    emotion: Optional[EmotionState] = None

    @model_validator(mode='after')
    def calculate_duration(self) -> AnimationSequence:
        """Auto-calculate duration from frames."""
        if self.duration_ms == 0 and self.frames:
            self.duration_ms = max(f.timestamp_ms for f in self.frames)
        return self

    def get_frame_at_time(self, time_ms: int) -> Optional[AnimationFrame]:
        """Get frame at specific time."""
        if not self.frames:
            return None

        # Handle looping
        if self.loop and self.duration_ms > 0:
            time_ms = time_ms % self.duration_ms

        # Find closest frame
        return min(
            self.frames,
            key=lambda f: abs(f.timestamp_ms - time_ms)
        )


class ProceduralAnimation(BaseModel):
    """Parameters for procedurally generated animations."""
    emotion: EmotionState = EmotionState.FRIENDLY
    intensity: confloat(ge=0.0, le=1.0) = Field(
        default=0.5,
        description="Animation intensity/energy level"
    )
    randomness: confloat(ge=0.0, le=1.0) = Field(
        default=0.2,
        description="Amount of random variation"
    )
    base_frequency: confloat(ge=0.1, le=10.0) = Field(
        default=1.0,
        description="Base frequency for periodic motions (Hz)"
    )
    modulation_params: Dict[str, float] = Field(
        default_factory=dict,
        description="Additional modulation parameters"
    )

    model_config = ConfigDict(use_enum_values=False)

    def generate_idle_motion(self, time_s: float) -> HeadMovement:
        """Generate procedural idle head movement."""
        import math

        # Base sinusoidal motion
        pan = math.sin(time_s * self.base_frequency * 2 * math.pi) * 15 * self.intensity
        tilt = math.cos(time_s * self.base_frequency * 1.5 * 2 * math.pi) * 10 * self.intensity

        # Add randomness
        if self.randomness > 0:
            pan += np.random.normal(0, 5 * self.randomness)
            tilt += np.random.normal(0, 3 * self.randomness)

        # Clamp to valid ranges
        pan = max(-90, min(90, pan))
        tilt = max(-45, min(45, tilt))

        return HeadMovement(
            pan_angle=pan,
            tilt_angle=tilt,
            tracking_mode=TrackingMode.SMOOTH,
            speed=0.2 + 0.3 * self.intensity
        )


# =====================================================================
# Conversation Models
# =====================================================================

class Message(BaseModel):
    """Single message in a conversation."""
    id: UUID = Field(default_factory=uuid4)
    role: constr(pattern='^(user|assistant|system)$') = Field(
        description="Message role"
    )
    content: str = Field(min_length=1)
    timestamp: datetime = Field(default_factory=datetime.now)
    audio_data: Optional[bytes] = Field(
        default=None,
        description="Raw audio data if available"
    )
    emotion: Optional[EmotionState] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(frozen=True)

    def get_word_count(self) -> int:
        """Get word count of message."""
        return len(self.content.split())

    def estimate_duration_ms(self, words_per_minute: int = 150) -> int:
        """Estimate speaking duration."""
        words = self.get_word_count()
        minutes = words / words_per_minute
        return int(minutes * 60 * 1000)


class Conversation(BaseModel):
    """Complete conversation session."""
    id: UUID = Field(default_factory=uuid4)
    start_time: datetime = Field(default_factory=datetime.now)
    end_time: Optional[datetime] = None
    participants: List[UUID] = Field(
        default_factory=list,
        description="IDs of detected people in conversation"
    )
    messages: List[Message] = Field(default_factory=list)
    current_emotion: EmotionState = EmotionState.FRIENDLY
    interaction_mode: InteractionMode = InteractionMode.INDIVIDUAL
    context: Dict[str, Any] = Field(
        default_factory=dict,
        description="Additional conversation context"
    )

    model_config = ConfigDict(use_enum_values=False)

    def add_message(
        self,
        role: str,
        content: str,
        emotion: Optional[EmotionState] = None
    ) -> Message:
        """Add a new message to conversation."""
        message = Message(
            role=role,
            content=content,
            emotion=emotion or self.current_emotion
        )
        self.messages.append(message)

        # Update current emotion if specified
        if emotion:
            self.current_emotion = emotion

        return message

    def get_duration(self) -> Optional[float]:
        """Get conversation duration in seconds."""
        if not self.end_time:
            return (datetime.now() - self.start_time).total_seconds()
        return (self.end_time - self.start_time).total_seconds()

    def get_turn_count(self) -> Dict[str, int]:
        """Count turns by role."""
        counts = {"user": 0, "assistant": 0, "system": 0}
        for msg in self.messages:
            counts[msg.role] = counts.get(msg.role, 0) + 1
        return counts


# =====================================================================
# Tracking Models
# =====================================================================

class GazePoint(BaseModel):
    """Normalized gaze target point."""
    x: confloat(ge=-1.0, le=1.0) = Field(
        description="Horizontal position (-1=left, 1=right)"
    )
    y: confloat(ge=-1.0, le=1.0) = Field(
        description="Vertical position (-1=down, 1=up)"
    )
    confidence: confloat(ge=0.0, le=1.0) = Field(default=1.0)

    model_config = ConfigDict(frozen=True)

    def to_angles(self, fov_horizontal: float = 60.0, fov_vertical: float = 45.0) -> Tuple[float, float]:
        """Convert normalized coordinates to pan/tilt angles."""
        pan = self.x * fov_horizontal / 2
        tilt = self.y * fov_vertical / 2
        return pan, tilt

    def distance_to(self, other: GazePoint) -> float:
        """Calculate distance to another gaze point."""
        return float(np.sqrt((self.x - other.x)**2 + (self.y - other.y)**2))


class TrackingTarget(BaseModel):
    """Target for tracking system."""
    person_id: UUID
    current_position: Position3D
    predicted_position: Optional[Position3D] = None
    velocity: Optional[Position3D] = None
    last_update: datetime = Field(default_factory=datetime.now)
    tracking_priority: confloat(ge=0.0, le=1.0) = Field(
        default=0.5,
        description="Priority for multi-target tracking"
    )
    gaze_point: Optional[GazePoint] = None

    model_config = ConfigDict(frozen=True)

    def predict_position(self, delta_time_s: float) -> Position3D:
        """Predict future position based on velocity."""
        if not self.velocity:
            return self.current_position

        return Position3D(
            x=self.current_position.x + self.velocity.x * delta_time_s,
            y=self.current_position.y + self.velocity.y * delta_time_s,
            z=self.current_position.z + self.velocity.z * delta_time_s
        )

    def to_gaze_point(self, camera_fov_h: float = 60.0, camera_fov_v: float = 45.0) -> GazePoint:
        """Convert 3D position to normalized gaze point."""
        r, theta, phi = self.current_position.to_spherical()

        # Convert spherical angles to normalized coordinates
        x = np.clip(theta / (camera_fov_h * np.pi / 360), -1, 1)
        y = np.clip((phi - np.pi/2) / (camera_fov_v * np.pi / 360), -1, 1)

        return GazePoint(x=float(x), y=float(y))


# =====================================================================
# Audio Models
# =====================================================================

class AudioChunk(BaseModel):
    """Raw audio data chunk."""
    data: bytes = Field(description="Raw audio bytes")
    sample_rate: conint(ge=8000, le=48000) = Field(
        default=16000,
        description="Sample rate in Hz"
    )
    channels: conint(ge=1, le=2) = Field(
        default=1,
        description="Number of audio channels"
    )
    timestamp: datetime = Field(default_factory=datetime.now)
    duration_ms: Optional[conint(ge=0)] = None

    model_config = ConfigDict(frozen=True)

    @model_validator(mode='after')
    def calculate_duration(self) -> AudioChunk:
        """Calculate duration from data size."""
        if self.duration_ms is None:
            bytes_per_sample = 2  # Assuming 16-bit audio
            samples = len(self.data) / (bytes_per_sample * self.channels)
            self.duration_ms = int(samples / self.sample_rate * 1000)
        return self

    def to_numpy(self) -> np.ndarray:
        """Convert to numpy array."""
        return np.frombuffer(self.data, dtype=np.int16).reshape(-1, self.channels)


class Phoneme(BaseModel):
    """Individual phoneme for speech synthesis."""
    symbol: str = Field(
        min_length=1,
        max_length=5,
        description="Phoneme symbol (e.g., 'AH', 'EH')"
    )
    duration_ms: conint(ge=10, le=500) = Field(
        description="Duration in milliseconds"
    )
    intensity: confloat(ge=0.0, le=1.0) = Field(
        default=0.7,
        description="Speaking intensity"
    )
    pitch_modifier: confloat(ge=0.5, le=2.0) = Field(
        default=1.0,
        description="Pitch modification factor"
    )

    model_config = ConfigDict(frozen=True)

    def to_jaw_position(self) -> float:
        """Map phoneme to jaw opening position."""
        # Vowels = more open, consonants = more closed
        vowel_phonemes = {'AH', 'AA', 'AE', 'EH', 'IH', 'IY', 'OH', 'UH', 'UW'}
        open_consonants = {'M', 'N', 'NG', 'L', 'R', 'W', 'Y'}

        if self.symbol.upper() in vowel_phonemes:
            return 0.6 + 0.3 * self.intensity
        elif self.symbol.upper() in open_consonants:
            return 0.3 + 0.2 * self.intensity
        else:
            return 0.1 + 0.1 * self.intensity


class SpeechSegment(BaseModel):
    """Segment of speech with phoneme timing."""
    text: str = Field(min_length=1)
    phonemes: List[Phoneme] = Field(default_factory=list)
    start_time_ms: conint(ge=0) = Field(default=0)
    audio_chunk: Optional[AudioChunk] = None
    emotion: EmotionState = EmotionState.FRIENDLY

    @property
    def duration_ms(self) -> int:
        """Calculate total duration from phonemes."""
        if not self.phonemes:
            return 0
        return sum(p.duration_ms for p in self.phonemes)

    def generate_jaw_movements(self) -> List[JawMovement]:
        """Generate jaw movements from phonemes."""
        movements = []
        current_time = self.start_time_ms

        for phoneme in self.phonemes:
            movements.append(
                JawMovement(
                    position=phoneme.to_jaw_position(),
                    timestamp_ms=current_time,
                    phoneme=phoneme.symbol,
                    hold_duration_ms=phoneme.duration_ms
                )
            )
            current_time += phoneme.duration_ms

        return movements

    def to_animation_sequence(self) -> AnimationSequence:
        """Convert speech to animation sequence."""
        jaw_movements = self.generate_jaw_movements()
        frames = []

        for movement in jaw_movements:
            frames.append(
                AnimationFrame(
                    timestamp_ms=movement.timestamp_ms,
                    jaw_movement=movement,
                    servo_commands=[]
                )
            )

        return AnimationSequence(
            name=f"speech_{self.start_time_ms}",
            frames=frames,
            emotion=self.emotion
        )


# =====================================================================
# System State Models
# =====================================================================

class SystemState(BaseModel):
    """Overall system state."""
    scene_context: SceneContext
    active_conversation: Optional[Conversation] = None
    current_animation: Optional[AnimationSequence] = None
    tracking_targets: List[TrackingTarget] = Field(default_factory=list)
    emotion_state: EmotionState = EmotionState.FRIENDLY
    system_mode: constr(pattern='^(active|idle|sleep|error)$') = Field(
        default="idle"
    )
    last_interaction: datetime = Field(default_factory=datetime.now)

    model_config = ConfigDict(use_enum_values=False)

    def time_since_interaction(self) -> float:
        """Get seconds since last interaction."""
        return (datetime.now() - self.last_interaction).total_seconds()

    def should_sleep(self, idle_timeout_s: float = 300) -> bool:
        """Check if system should enter sleep mode."""
        return (
            self.system_mode == "idle" and
            self.time_since_interaction() > idle_timeout_s
        )

    def get_active_person(self) -> Optional[DetectedPerson]:
        """Get the person currently being interacted with."""
        if not self.scene_context.primary_focus:
            return self.scene_context.get_closest_person()
        return self.scene_context.get_primary_person()