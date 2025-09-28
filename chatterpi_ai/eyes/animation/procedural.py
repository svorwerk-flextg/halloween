"""
Procedural Animation System for ChatterPi Eyes.

This module provides realistic, emotion-driven procedural animations for
animatronic eyes using Perlin noise, saccadic movements, and emotional
expression states.
"""

import asyncio
import logging
import math
import random
import time
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Dict, List, Optional, Tuple, Any, Callable
import numpy as np
from collections import deque

from ..core.events.bus import get_event_bus
from ..core.events.messages import EventCategory, EventPriority, EventMessage
from .state_machine import StateMachine, SimpleState, StateContext

logger = logging.getLogger(__name__)


class EmotionState(Enum):
    """Emotional states for eye expressions."""
    NEUTRAL = auto()
    HAPPY = auto()
    SAD = auto()
    ANGRY = auto()
    SURPRISED = auto()
    SLEEPY = auto()
    CURIOUS = auto()
    CONFUSED = auto()
    LOVE = auto()
    FEAR = auto()


class GazeMode(Enum):
    """Eye gaze behavior modes."""
    IDLE = auto()
    TRACKING = auto()
    SACCADE = auto()
    SMOOTH_PURSUIT = auto()
    FIXATION = auto()
    SCANNING = auto()


@dataclass
class AnimationParameters:
    """Parameters for procedural eye animations."""

    # Eye position (-1 to 1 for both x and y)
    eye_position_x: float = 0.0
    eye_position_y: float = 0.0

    # Pupil parameters
    pupil_dilation: float = 0.5  # 0.2 to 0.8 ratio
    pupil_position_offset_x: float = 0.0  # Small offset for realism
    pupil_position_offset_y: float = 0.0

    # Eyelid parameters
    upper_lid_position: float = 1.0  # 0=closed, 1=fully open
    lower_lid_position: float = 1.0
    squint_factor: float = 0.0  # 0=no squint, 1=full squint

    # Iris parameters
    iris_color_r: float = 0.5
    iris_color_g: float = 0.3
    iris_color_b: float = 0.2
    iris_brightness: float = 1.0

    # Expression blend weights (sum to 1.0)
    expression_weights: Dict[EmotionState, float] = field(default_factory=lambda: {
        EmotionState.NEUTRAL: 1.0
    })

    # Micro-expression parameters
    micro_expression_intensity: float = 0.0
    micro_expression_duration: float = 0.0

    # Animation timing
    last_update_time: float = field(default_factory=time.perf_counter)
    delta_time: float = 0.0


@dataclass
class SaccadeParameters:
    """Parameters for saccadic eye movements."""
    velocity_peak: float = 500.0  # degrees per second
    duration: float = 0.05  # seconds
    amplitude: float = 0.0  # movement amplitude
    start_position: Tuple[float, float] = (0.0, 0.0)
    target_position: Tuple[float, float] = (0.0, 0.0)
    progress: float = 0.0
    start_time: float = 0.0


@dataclass
class BlinkParameters:
    """Parameters for eye blinking."""
    duration: float = 0.15  # seconds
    interval_min: float = 2.0  # seconds
    interval_max: float = 6.0  # seconds
    next_blink_time: float = 0.0
    is_blinking: bool = False
    blink_progress: float = 0.0
    blink_start_time: float = 0.0
    partial_blink_probability: float = 0.2


class PerlinNoise:
    """Simple Perlin noise generator for smooth random movements."""

    def __init__(self, seed: int = None):
        """Initialize Perlin noise generator."""
        self.seed = seed or random.randint(0, 1000000)
        random.seed(self.seed)
        np.random.seed(self.seed)

        # Create permutation table
        self.perm = list(range(256))
        random.shuffle(self.perm)
        self.perm += self.perm  # Duplicate for wrapping

        # Gradient vectors
        self.grad3 = [
            (1,1,0), (-1,1,0), (1,-1,0), (-1,-1,0),
            (1,0,1), (-1,0,1), (1,0,-1), (-1,0,-1),
            (0,1,1), (0,-1,1), (0,1,-1), (0,-1,-1)
        ]

    def fade(self, t: float) -> float:
        """Fade function for smooth interpolation."""
        return t * t * t * (t * (t * 6 - 15) + 10)

    def lerp(self, t: float, a: float, b: float) -> float:
        """Linear interpolation."""
        return a + t * (b - a)

    def grad(self, hash: int, x: float, y: float, z: float) -> float:
        """Calculate gradient dot product."""
        g = self.grad3[hash % 12]
        return g[0] * x + g[1] * y + g[2] * z

    def noise(self, x: float, y: float = 0, z: float = 0) -> float:
        """Generate Perlin noise value."""
        # Find unit cube containing point
        X = int(math.floor(x)) & 255
        Y = int(math.floor(y)) & 255
        Z = int(math.floor(z)) & 255

        # Find relative x, y, z in cube
        x -= math.floor(x)
        y -= math.floor(y)
        z -= math.floor(z)

        # Compute fade curves
        u = self.fade(x)
        v = self.fade(y)
        w = self.fade(z)

        # Hash coordinates of cube corners
        A = self.perm[X] + Y
        AA = self.perm[A] + Z
        AB = self.perm[A + 1] + Z
        B = self.perm[X + 1] + Y
        BA = self.perm[B] + Z
        BB = self.perm[B + 1] + Z

        # Blend results from cube corners
        res = self.lerp(w,
                       self.lerp(v,
                                self.lerp(u, self.grad(self.perm[AA], x, y, z),
                                           self.grad(self.perm[BA], x - 1, y, z)),
                                self.lerp(u, self.grad(self.perm[AB], x, y - 1, z),
                                           self.grad(self.perm[BB], x - 1, y - 1, z))),
                       self.lerp(v,
                                self.lerp(u, self.grad(self.perm[AA + 1], x, y, z - 1),
                                           self.grad(self.perm[BA + 1], x - 1, y, z - 1)),
                                self.lerp(u, self.grad(self.perm[AB + 1], x, y - 1, z - 1),
                                           self.grad(self.perm[BB + 1], x - 1, y - 1, z - 1))))

        return res


class ProceduralAnimator:
    """
    Procedural animation system for realistic eye movements.

    Provides Perlin noise-based idle movements, saccadic eye movements,
    blinking, smooth pursuit, and emotional expressions.
    """

    def __init__(self,
                 name: str = "eye_animator",
                 target_fps: float = 60.0,
                 enable_microexpressions: bool = True):
        """
        Initialize the procedural animator.

        Args:
            name: Unique name for this animator instance
            target_fps: Target frame rate for animations
            enable_microexpressions: Enable subtle micro-expressions
        """
        self.name = name
        self.target_fps = target_fps
        self.frame_time = 1.0 / target_fps
        self.enable_microexpressions = enable_microexpressions

        # Animation parameters
        self.left_eye = AnimationParameters()
        self.right_eye = AnimationParameters()

        # Noise generators for smooth random movement
        self.noise_x = PerlinNoise()
        self.noise_y = PerlinNoise(seed=random.randint(0, 1000000))
        self.noise_pupil = PerlinNoise(seed=random.randint(0, 1000000))
        self.noise_time = 0.0
        self.noise_speed = 0.3  # Speed of noise evolution

        # Current states
        self.emotion_state = EmotionState.NEUTRAL
        self.gaze_mode = GazeMode.IDLE
        self.attention_target: Optional[Tuple[float, float]] = None

        # Saccade parameters
        self.left_saccade = SaccadeParameters()
        self.right_saccade = SaccadeParameters()
        self.saccade_delay = 0.01  # Small delay between eyes for realism

        # Blink parameters
        self.blink_params = BlinkParameters()
        self.blink_params.next_blink_time = time.perf_counter() + random.uniform(
            self.blink_params.interval_min,
            self.blink_params.interval_max
        )

        # Smooth pursuit parameters
        self.pursuit_target: Optional[Tuple[float, float]] = None
        self.pursuit_velocity: Tuple[float, float] = (0.0, 0.0)
        self.pursuit_gain = 0.9  # How closely eyes track target

        # Expression transition
        self.target_expression_weights: Dict[EmotionState, float] = {
            EmotionState.NEUTRAL: 1.0
        }
        self.expression_transition_speed = 2.0  # blend per second

        # Microexpression system
        self.microexpression_queue: deque = deque(maxlen=10)
        self.current_microexpression: Optional[Dict[str, Any]] = None

        # Speech synchronization
        self.is_speaking = False
        self.speech_amplitude = 0.0
        self.speech_phoneme: Optional[str] = None

        # Performance tracking
        self.frame_count = 0
        self.last_fps_time = time.perf_counter()
        self.actual_fps = 0.0
        self.total_allocations = 0

        # Event bus
        self.event_bus = get_event_bus()

        # Animation state machine integration
        self.state_machine: Optional[StateMachine] = None

        # Animation task
        self.animation_task: Optional[asyncio.Task] = None
        self.is_running = False

        logger.info(f"ProceduralAnimator '{name}' initialized at {target_fps} FPS")

    def set_emotion(self, emotion: EmotionState, intensity: float = 1.0):
        """
        Set the target emotional state.

        Args:
            emotion: Target emotion state
            intensity: Emotion intensity (0.0 to 1.0)
        """
        self.emotion_state = emotion

        # Calculate new expression weights
        self.target_expression_weights = {}

        # Base emotion gets primary weight
        self.target_expression_weights[emotion] = intensity

        # Add some neutral for blending
        if emotion != EmotionState.NEUTRAL:
            self.target_expression_weights[EmotionState.NEUTRAL] = 1.0 - intensity

        # Normalize weights
        total = sum(self.target_expression_weights.values())
        if total > 0:
            for key in self.target_expression_weights:
                self.target_expression_weights[key] /= total

        logger.debug(f"Set emotion to {emotion.name} with intensity {intensity}")

    def add_microexpression(self,
                           expression: EmotionState,
                           duration: float = 0.2,
                           intensity: float = 0.3):
        """
        Add a microexpression to the queue.

        Args:
            expression: Expression type
            duration: Duration in seconds
            intensity: Expression intensity
        """
        if self.enable_microexpressions:
            self.microexpression_queue.append({
                'expression': expression,
                'duration': duration,
                'intensity': intensity,
                'start_time': None
            })

    def set_gaze_target(self, x: float, y: float):
        """
        Set a target for the eyes to look at.

        Args:
            x: Target X position (-1 to 1)
            y: Target Y position (-1 to 1)
        """
        # Clamp to valid range
        x = max(-1.0, min(1.0, x))
        y = max(-1.0, min(1.0, y))

        self.attention_target = (x, y)
        self.gaze_mode = GazeMode.TRACKING

        # Trigger saccade if target is far enough
        current_pos = (self.left_eye.eye_position_x, self.left_eye.eye_position_y)
        distance = math.sqrt((x - current_pos[0])**2 + (y - current_pos[1])**2)

        if distance > 0.1:  # Threshold for saccade
            self._initiate_saccade(self.left_saccade, current_pos, (x, y))
            # Right eye with slight delay
            asyncio.create_task(self._delayed_saccade(
                self.right_saccade,
                (self.right_eye.eye_position_x, self.right_eye.eye_position_y),
                (x, y),
                self.saccade_delay
            ))

    async def _delayed_saccade(self,
                               saccade: SaccadeParameters,
                               start: Tuple[float, float],
                               target: Tuple[float, float],
                               delay: float):
        """Initiate a saccade after a delay."""
        await asyncio.sleep(delay)
        self._initiate_saccade(saccade, start, target)

    def _initiate_saccade(self,
                         saccade: SaccadeParameters,
                         start: Tuple[float, float],
                         target: Tuple[float, float]):
        """
        Initialize saccadic movement parameters.

        Args:
            saccade: Saccade parameters to update
            start: Starting position
            target: Target position
        """
        saccade.start_position = start
        saccade.target_position = target
        saccade.amplitude = math.sqrt(
            (target[0] - start[0])**2 +
            (target[1] - start[1])**2
        )

        # Saccade duration based on amplitude (main sequence)
        saccade.duration = 0.02 + 0.002 * saccade.amplitude
        saccade.duration = min(saccade.duration, 0.1)  # Cap at 100ms

        saccade.progress = 0.0
        saccade.start_time = time.perf_counter()

        self.gaze_mode = GazeMode.SACCADE

    def _update_saccade(self, saccade: SaccadeParameters, dt: float) -> Tuple[float, float]:
        """
        Update saccadic movement.

        Args:
            saccade: Saccade parameters
            dt: Delta time

        Returns:
            Updated eye position
        """
        if saccade.progress >= 1.0:
            return saccade.target_position

        # Update progress
        elapsed = time.perf_counter() - saccade.start_time
        saccade.progress = min(1.0, elapsed / saccade.duration)

        # Velocity profile (bell-shaped)
        # Using a simplified main sequence relationship
        t = saccade.progress

        # Smooth S-curve for position (cumulative of bell curve)
        position_t = t * t * (3.0 - 2.0 * t)  # Smoothstep function

        # Calculate position
        x = saccade.start_position[0] + (
            saccade.target_position[0] - saccade.start_position[0]
        ) * position_t
        y = saccade.start_position[1] + (
            saccade.target_position[1] - saccade.start_position[1]
        ) * position_t

        return (x, y)

    def _update_smooth_pursuit(self,
                              current: Tuple[float, float],
                              target: Tuple[float, float],
                              dt: float) -> Tuple[float, float]:
        """
        Update smooth pursuit eye movement.

        Args:
            current: Current eye position
            target: Target position
            dt: Delta time

        Returns:
            Updated eye position
        """
        # Calculate error
        error_x = target[0] - current[0]
        error_y = target[1] - current[1]

        # Apply gain with some lag for realism
        velocity_x = error_x * self.pursuit_gain * 10.0
        velocity_y = error_y * self.pursuit_gain * 10.0

        # Update position
        new_x = current[0] + velocity_x * dt
        new_y = current[1] + velocity_y * dt

        # Clamp to valid range
        new_x = max(-1.0, min(1.0, new_x))
        new_y = max(-1.0, min(1.0, new_y))

        return (new_x, new_y)

    def _update_idle_movement(self, dt: float) -> Tuple[float, float]:
        """
        Generate idle eye movement using Perlin noise.

        Args:
            dt: Delta time

        Returns:
            Eye position offset
        """
        # Update noise time
        self.noise_time += dt * self.noise_speed

        # Generate smooth random movement
        x_offset = self.noise_x.noise(self.noise_time) * 0.15
        y_offset = self.noise_y.noise(self.noise_time) * 0.1

        # Add occasional micro-saccades
        if random.random() < 0.01 * dt:  # Small chance per frame
            x_offset += random.gauss(0, 0.02)
            y_offset += random.gauss(0, 0.02)

        return (x_offset, y_offset)

    def _update_blink(self, dt: float) -> float:
        """
        Update blink state.

        Args:
            dt: Delta time

        Returns:
            Eyelid position (0=closed, 1=open)
        """
        current_time = time.perf_counter()

        # Check if it's time to blink
        if not self.blink_params.is_blinking:
            if current_time >= self.blink_params.next_blink_time:
                self.blink_params.is_blinking = True
                self.blink_params.blink_start_time = current_time
                self.blink_params.blink_progress = 0.0

                # Schedule next blink
                interval = random.uniform(
                    self.blink_params.interval_min,
                    self.blink_params.interval_max
                )

                # Adjust for emotion (nervous = more blinking, sleepy = less)
                if self.emotion_state == EmotionState.FEAR:
                    interval *= 0.5
                elif self.emotion_state == EmotionState.SLEEPY:
                    interval *= 2.0

                self.blink_params.next_blink_time = current_time + interval

        # Update blink progress
        if self.blink_params.is_blinking:
            elapsed = current_time - self.blink_params.blink_start_time
            self.blink_params.blink_progress = elapsed / self.blink_params.duration

            if self.blink_params.blink_progress >= 1.0:
                self.blink_params.is_blinking = False
                return 1.0

            # Blink curve (fast close, slower open)
            t = self.blink_params.blink_progress
            if t < 0.4:  # Closing phase
                position = 1.0 - (t / 0.4)
            else:  # Opening phase
                position = (t - 0.4) / 0.6

            # Partial blink chance
            if random.random() < self.blink_params.partial_blink_probability:
                position = max(position, 0.3)  # Don't close fully

            return position

        return 1.0

    def _apply_emotion_modifiers(self, eye: AnimationParameters):
        """
        Apply emotion-specific modifications to eye parameters.

        Args:
            eye: Eye parameters to modify
        """
        # Get dominant emotion
        dominant_emotion = max(
            eye.expression_weights.items(),
            key=lambda x: x[1],
            default=(EmotionState.NEUTRAL, 1.0)
        )[0]

        # Apply emotion-specific modifications
        if dominant_emotion == EmotionState.HAPPY:
            # Slightly squinted, raised lower lid
            eye.squint_factor = 0.2
            eye.lower_lid_position = min(1.0, eye.lower_lid_position + 0.1)
            eye.pupil_dilation = 0.6

        elif dominant_emotion == EmotionState.SAD:
            # Droopy upper lid, dilated pupils
            eye.upper_lid_position *= 0.8
            eye.pupil_dilation = 0.65

        elif dominant_emotion == EmotionState.ANGRY:
            # Narrowed eyes, constricted pupils
            eye.upper_lid_position *= 0.7
            eye.squint_factor = 0.4
            eye.pupil_dilation = 0.35

        elif dominant_emotion == EmotionState.SURPRISED:
            # Wide open eyes, dilated pupils
            eye.upper_lid_position = 1.0
            eye.lower_lid_position = 1.0
            eye.pupil_dilation = 0.7

        elif dominant_emotion == EmotionState.SLEEPY:
            # Heavy lids, slower movements
            eye.upper_lid_position *= 0.4
            eye.lower_lid_position *= 0.9
            eye.pupil_dilation = 0.4

        elif dominant_emotion == EmotionState.CURIOUS:
            # Slightly widened, focused
            eye.upper_lid_position = min(1.0, eye.upper_lid_position * 1.1)
            eye.pupil_dilation = 0.55

        elif dominant_emotion == EmotionState.LOVE:
            # Dilated pupils, soft expression
            eye.pupil_dilation = 0.75
            eye.squint_factor = 0.1

        elif dominant_emotion == EmotionState.FEAR:
            # Wide eyes, dilated pupils, slight tremor
            eye.upper_lid_position = 1.0
            eye.pupil_dilation = 0.8
            # Add tremor
            eye.eye_position_x += random.gauss(0, 0.005)
            eye.eye_position_y += random.gauss(0, 0.005)

    def _update_expression_weights(self, eye: AnimationParameters, dt: float):
        """
        Smoothly transition expression weights.

        Args:
            eye: Eye parameters
            dt: Delta time
        """
        # Initialize if empty
        if not eye.expression_weights:
            eye.expression_weights = {EmotionState.NEUTRAL: 1.0}

        # Blend towards target
        for emotion, target_weight in self.target_expression_weights.items():
            current = eye.expression_weights.get(emotion, 0.0)
            diff = target_weight - current
            change = diff * self.expression_transition_speed * dt
            eye.expression_weights[emotion] = current + change

        # Remove near-zero weights
        eye.expression_weights = {
            k: v for k, v in eye.expression_weights.items() if v > 0.001
        }

        # Normalize
        total = sum(eye.expression_weights.values())
        if total > 0:
            for key in eye.expression_weights:
                eye.expression_weights[key] /= total

    def _update_microexpressions(self, eye: AnimationParameters, dt: float):
        """
        Process microexpression queue.

        Args:
            eye: Eye parameters
            dt: Delta time
        """
        if not self.enable_microexpressions:
            return

        current_time = time.perf_counter()

        # Start new microexpression if none active
        if self.current_microexpression is None and self.microexpression_queue:
            self.current_microexpression = self.microexpression_queue.popleft()
            self.current_microexpression['start_time'] = current_time

        # Update current microexpression
        if self.current_microexpression:
            elapsed = current_time - self.current_microexpression['start_time']
            duration = self.current_microexpression['duration']

            if elapsed < duration:
                # Calculate intensity curve (quick rise, quick fall)
                t = elapsed / duration
                intensity_curve = math.sin(math.pi * t)

                eye.micro_expression_intensity = (
                    self.current_microexpression['intensity'] * intensity_curve
                )

                # Blend microexpression
                micro_emotion = self.current_microexpression['expression']
                if micro_emotion in eye.expression_weights:
                    eye.expression_weights[micro_emotion] += eye.micro_expression_intensity
                else:
                    eye.expression_weights[micro_emotion] = eye.micro_expression_intensity
            else:
                # Microexpression finished
                self.current_microexpression = None
                eye.micro_expression_intensity = 0.0

    def _synchronize_eyes(self):
        """Synchronize movements between left and right eyes."""
        # Add slight vergence for depth
        vergence = 0.02  # Small inward angle

        # Right eye follows left with slight offset
        self.right_eye.eye_position_x = self.left_eye.eye_position_x - vergence
        self.right_eye.eye_position_y = self.left_eye.eye_position_y

        # Synchronize blinks
        self.right_eye.upper_lid_position = self.left_eye.upper_lid_position
        self.right_eye.lower_lid_position = self.left_eye.lower_lid_position

        # Copy expression weights
        self.right_eye.expression_weights = self.left_eye.expression_weights.copy()

        # Slight pupil size variation for realism
        self.right_eye.pupil_dilation = self.left_eye.pupil_dilation + random.gauss(0, 0.02)
        self.right_eye.pupil_dilation = max(0.2, min(0.8, self.right_eye.pupil_dilation))

    def _update_speech_sync(self, dt: float):
        """
        Update eye movements synchronized with speech.

        Args:
            dt: Delta time
        """
        if not self.is_speaking:
            return

        # Add subtle eye movements during speech
        # Eyes tend to move more when speaking
        speech_movement = self.speech_amplitude * 0.05

        self.left_eye.eye_position_x += random.gauss(0, speech_movement)
        self.left_eye.eye_position_y += random.gauss(0, speech_movement * 0.5)

        # Slightly more blinking during speech
        if self.speech_amplitude > 0.5:
            self.blink_params.interval_max = 4.0
        else:
            self.blink_params.interval_max = 6.0

    async def update(self) -> Tuple[AnimationParameters, AnimationParameters]:
        """
        Main update function for procedural animations.

        Returns:
            Tuple of (left_eye, right_eye) animation parameters
        """
        current_time = time.perf_counter()
        dt = current_time - self.left_eye.last_update_time
        self.left_eye.last_update_time = current_time
        self.left_eye.delta_time = dt

        # Update expression weights
        self._update_expression_weights(self.left_eye, dt)

        # Update microexpressions
        self._update_microexpressions(self.left_eye, dt)

        # Update eye position based on gaze mode
        if self.gaze_mode == GazeMode.IDLE:
            # Idle movement with Perlin noise
            offset = self._update_idle_movement(dt)
            self.left_eye.eye_position_x += offset[0]
            self.left_eye.eye_position_y += offset[1]

        elif self.gaze_mode == GazeMode.SACCADE:
            # Saccadic movement
            new_pos = self._update_saccade(self.left_saccade, dt)
            self.left_eye.eye_position_x = new_pos[0]
            self.left_eye.eye_position_y = new_pos[1]

            # Check if saccade complete
            if self.left_saccade.progress >= 1.0:
                self.gaze_mode = GazeMode.FIXATION if self.attention_target else GazeMode.IDLE

        elif self.gaze_mode == GazeMode.SMOOTH_PURSUIT:
            # Smooth pursuit of moving target
            if self.pursuit_target:
                new_pos = self._update_smooth_pursuit(
                    (self.left_eye.eye_position_x, self.left_eye.eye_position_y),
                    self.pursuit_target,
                    dt
                )
                self.left_eye.eye_position_x = new_pos[0]
                self.left_eye.eye_position_y = new_pos[1]

        elif self.gaze_mode == GazeMode.FIXATION:
            # Fixed on target with micro-movements
            if self.attention_target:
                # Add small drift
                drift = self._update_idle_movement(dt)
                self.left_eye.eye_position_x = self.attention_target[0] + drift[0] * 0.1
                self.left_eye.eye_position_y = self.attention_target[1] + drift[1] * 0.1

        # Clamp eye position
        self.left_eye.eye_position_x = max(-1.0, min(1.0, self.left_eye.eye_position_x))
        self.left_eye.eye_position_y = max(-1.0, min(1.0, self.left_eye.eye_position_y))

        # Update pupil
        # Pupil reacts to emotion and lighting
        noise_val = self.noise_pupil.noise(self.noise_time * 0.5) * 0.05
        self.left_eye.pupil_dilation += noise_val

        # Small pupil position offset for realism
        self.left_eye.pupil_position_offset_x = self.left_eye.eye_position_x * 0.05
        self.left_eye.pupil_position_offset_y = self.left_eye.eye_position_y * 0.05

        # Update blink
        lid_position = self._update_blink(dt)
        self.left_eye.upper_lid_position = lid_position
        self.left_eye.lower_lid_position = lid_position

        # Apply emotion modifiers
        self._apply_emotion_modifiers(self.left_eye)

        # Update speech synchronization
        self._update_speech_sync(dt)

        # Synchronize eyes
        self._synchronize_eyes()

        # Update performance metrics
        self.frame_count += 1
        if current_time - self.last_fps_time >= 1.0:
            self.actual_fps = self.frame_count / (current_time - self.last_fps_time)
            self.frame_count = 0
            self.last_fps_time = current_time

            # Publish performance event
            await self.event_bus.publish(
                "animation.performance",
                data={
                    "fps": self.actual_fps,
                    "target_fps": self.target_fps,
                    "frame_time": dt * 1000,  # ms
                    "allocations": self.total_allocations
                },
                category=EventCategory.ANIMATION,
                priority=EventPriority.LOW
            )

        return self.left_eye, self.right_eye

    async def start(self):
        """Start the animation system."""
        if self.is_running:
            return

        self.is_running = True
        self.animation_task = asyncio.create_task(self._animation_loop())

        # Publish start event
        await self.event_bus.publish(
            f"animator.{self.name}.started",
            category=EventCategory.ANIMATION,
            priority=EventPriority.LOW
        )

        logger.info(f"ProceduralAnimator '{self.name}' started")

    async def stop(self):
        """Stop the animation system."""
        if not self.is_running:
            return

        self.is_running = False

        if self.animation_task:
            self.animation_task.cancel()
            try:
                await self.animation_task
            except asyncio.CancelledError:
                pass

        # Publish stop event
        await self.event_bus.publish(
            f"animator.{self.name}.stopped",
            category=EventCategory.ANIMATION,
            priority=EventPriority.LOW
        )

        logger.info(f"ProceduralAnimator '{self.name}' stopped")

    async def _animation_loop(self):
        """Main animation loop."""
        while self.is_running:
            try:
                frame_start = time.perf_counter()

                # Update animations
                left, right = await self.update()

                # Publish animation frame
                await self.event_bus.publish(
                    "animation.frame",
                    data={
                        "left_eye": {
                            "position": (left.eye_position_x, left.eye_position_y),
                            "pupil_dilation": left.pupil_dilation,
                            "upper_lid": left.upper_lid_position,
                            "lower_lid": left.lower_lid_position,
                            "expression_weights": left.expression_weights
                        },
                        "right_eye": {
                            "position": (right.eye_position_x, right.eye_position_y),
                            "pupil_dilation": right.pupil_dilation,
                            "upper_lid": right.upper_lid_position,
                            "lower_lid": right.lower_lid_position,
                            "expression_weights": right.expression_weights
                        },
                        "emotion": self.emotion_state.name,
                        "gaze_mode": self.gaze_mode.name
                    },
                    category=EventCategory.ANIMATION,
                    priority=EventPriority.NORMAL
                )

                # Sleep to maintain target FPS
                frame_time = time.perf_counter() - frame_start
                sleep_time = max(0, self.frame_time - frame_time)
                if sleep_time > 0:
                    await asyncio.sleep(sleep_time)

            except Exception as e:
                logger.error(f"Error in animation loop: {e}")
                await asyncio.sleep(self.frame_time)

    def set_state_machine(self, state_machine: StateMachine):
        """
        Connect to a state machine for coordinated animations.

        Args:
            state_machine: State machine instance
        """
        self.state_machine = state_machine
        logger.info(f"Connected to state machine: {state_machine.name}")

    async def handle_state_transition(self,
                                     from_state: str,
                                     to_state: str,
                                     context: StateContext):
        """
        Handle state machine transitions.

        Args:
            from_state: Previous state name
            to_state: New state name
            context: State context data
        """
        # Map states to emotions/behaviors
        state_emotion_map = {
            "idle": EmotionState.NEUTRAL,
            "happy": EmotionState.HAPPY,
            "sad": EmotionState.SAD,
            "angry": EmotionState.ANGRY,
            "surprised": EmotionState.SURPRISED,
            "sleepy": EmotionState.SLEEPY,
            "attentive": EmotionState.CURIOUS,
            "speaking": EmotionState.NEUTRAL,
            "listening": EmotionState.CURIOUS
        }

        # Update emotion based on state
        if to_state.lower() in state_emotion_map:
            self.set_emotion(state_emotion_map[to_state.lower()])

        # Handle specific state behaviors
        if to_state.lower() == "speaking":
            self.is_speaking = True
        elif from_state and from_state.lower() == "speaking":
            self.is_speaking = False

        logger.debug(f"Handled state transition: {from_state} -> {to_state}")

    def set_speech_state(self, is_speaking: bool, amplitude: float = 0.0, phoneme: Optional[str] = None):
        """
        Set speech synchronization state.

        Args:
            is_speaking: Whether currently speaking
            amplitude: Speech amplitude (0.0 to 1.0)
            phoneme: Current phoneme being spoken
        """
        self.is_speaking = is_speaking
        self.speech_amplitude = amplitude
        self.speech_phoneme = phoneme

        # Add microexpressions during emphasis
        if is_speaking and amplitude > 0.7:
            self.add_microexpression(EmotionState.SURPRISED, duration=0.1, intensity=0.2)

    def trigger_blink(self):
        """Trigger an immediate blink."""
        self.blink_params.next_blink_time = time.perf_counter()

    def set_pursuit_target(self, x: float, y: float):
        """
        Set a target for smooth pursuit tracking.

        Args:
            x: Target X position
            y: Target Y position
        """
        self.pursuit_target = (
            max(-1.0, min(1.0, x)),
            max(-1.0, min(1.0, y))
        )
        self.gaze_mode = GazeMode.SMOOTH_PURSUIT

    def get_current_parameters(self) -> Tuple[AnimationParameters, AnimationParameters]:
        """
        Get current animation parameters.

        Returns:
            Tuple of (left_eye, right_eye) parameters
        """
        return self.left_eye, self.right_eye

    def reset(self):
        """Reset animator to default state."""
        self.left_eye = AnimationParameters()
        self.right_eye = AnimationParameters()
        self.emotion_state = EmotionState.NEUTRAL
        self.gaze_mode = GazeMode.IDLE
        self.attention_target = None
        self.pursuit_target = None
        self.is_speaking = False
        self.microexpression_queue.clear()
        self.current_microexpression = None

        logger.info(f"ProceduralAnimator '{self.name}' reset")