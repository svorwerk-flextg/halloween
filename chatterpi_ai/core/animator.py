"""
Procedural Animation System for ChatterPi

This module provides procedural animation generation for speech-driven jaw movement,
emotion-based head movements, and natural idle animations. All animations are
generated algorithmically in real-time or pre-computed for playback.

Features:
- Phoneme-to-jaw mapping with smoothing and timing
- Emotion modulation for all animations
- Procedural idle movements using Perlin noise
- Natural eye movements including saccades and blinks
- Head bobble and gesture generation
- Spring physics for reactive movements
- Animation priority and conflict resolution
"""

import asyncio
import json
import logging
import math
import random
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Callable, Any, Union

import numpy as np
from scipy import interpolate, signal
from scipy.interpolate import CubicSpline, UnivariateSpline

from chatterpi_ai.core.models import EmotionState, EasingType

logger = logging.getLogger(__name__)


# =====================================================================
# Enums and Constants
# =====================================================================

class PhonemeType(str, Enum):
    """Phoneme categories for jaw mapping."""
    SILENCE = "silence"
    BILABIAL = "bilabial"  # p, b, m - lips together
    LABIODENTAL = "labiodental"  # f, v - teeth on lips
    INTERDENTAL = "interdental"  # th - tongue between teeth
    ALVEOLAR = "alveolar"  # t, d, n, s, z - tongue to roof
    POSTALVEOLAR = "postalveolar"  # sh, ch, j - tongue back
    VELAR = "velar"  # k, g - back of tongue
    GLOTTAL = "glottal"  # h - throat
    VOWEL_OPEN = "vowel_open"  # a, ah - open mouth
    VOWEL_MID = "vowel_mid"  # e, eh, uh - medium open
    VOWEL_CLOSE = "vowel_close"  # i, ee, oo - nearly closed
    DIPHTHONG = "diphthong"  # ai, oi - changing vowel


class AnimationPriority(int, Enum):
    """Priority levels for animation layers."""
    IDLE = 0
    AMBIENT = 1
    EMOTION = 2
    GESTURE = 3
    SPEECH = 4
    REACTIVE = 5
    EMERGENCY = 9


class AnimationChannel(str, Enum):
    """Animation channels for different body parts."""
    JAW = "jaw"
    HEAD_PAN = "head_pan"
    HEAD_TILT = "head_tilt"
    LEFT_EYE_X = "left_eye_x"
    LEFT_EYE_Y = "left_eye_y"
    RIGHT_EYE_X = "right_eye_x"
    RIGHT_EYE_Y = "right_eye_y"
    LEFT_EYELID = "left_eyelid"
    RIGHT_EYELID = "right_eyelid"


# Phoneme to jaw position mapping (0.0 = closed, 1.0 = fully open)
PHONEME_JAW_MAP = {
    PhonemeType.SILENCE: 0.0,
    PhonemeType.BILABIAL: 0.05,
    PhonemeType.LABIODENTAL: 0.15,
    PhonemeType.INTERDENTAL: 0.2,
    PhonemeType.ALVEOLAR: 0.25,
    PhonemeType.POSTALVEOLAR: 0.3,
    PhonemeType.VELAR: 0.35,
    PhonemeType.GLOTTAL: 0.4,
    PhonemeType.VOWEL_CLOSE: 0.2,
    PhonemeType.VOWEL_MID: 0.5,
    PhonemeType.VOWEL_OPEN: 0.8,
    PhonemeType.DIPHTHONG: 0.6,
}

# IPA to phoneme type mapping
IPA_TO_PHONEME_TYPE = {
    # Silence
    "_": PhonemeType.SILENCE,
    "#": PhonemeType.SILENCE,

    # Bilabial
    "p": PhonemeType.BILABIAL,
    "b": PhonemeType.BILABIAL,
    "m": PhonemeType.BILABIAL,

    # Labiodental
    "f": PhonemeType.LABIODENTAL,
    "v": PhonemeType.LABIODENTAL,

    # Interdental
    "θ": PhonemeType.INTERDENTAL,  # thin
    "ð": PhonemeType.INTERDENTAL,  # this

    # Alveolar
    "t": PhonemeType.ALVEOLAR,
    "d": PhonemeType.ALVEOLAR,
    "n": PhonemeType.ALVEOLAR,
    "s": PhonemeType.ALVEOLAR,
    "z": PhonemeType.ALVEOLAR,
    "l": PhonemeType.ALVEOLAR,
    "r": PhonemeType.ALVEOLAR,

    # Postalveolar
    "ʃ": PhonemeType.POSTALVEOLAR,  # sh
    "ʒ": PhonemeType.POSTALVEOLAR,  # measure
    "tʃ": PhonemeType.POSTALVEOLAR,  # ch
    "dʒ": PhonemeType.POSTALVEOLAR,  # j

    # Velar
    "k": PhonemeType.VELAR,
    "g": PhonemeType.VELAR,
    "ŋ": PhonemeType.VELAR,  # ng

    # Glottal
    "h": PhonemeType.GLOTTAL,
    "ʔ": PhonemeType.GLOTTAL,  # glottal stop

    # Vowels - open
    "ɑ": PhonemeType.VOWEL_OPEN,  # father
    "æ": PhonemeType.VOWEL_OPEN,  # cat
    "a": PhonemeType.VOWEL_OPEN,

    # Vowels - mid
    "ɛ": PhonemeType.VOWEL_MID,  # bed
    "ə": PhonemeType.VOWEL_MID,  # about
    "ʌ": PhonemeType.VOWEL_MID,  # cup
    "ɔ": PhonemeType.VOWEL_MID,  # thought
    "e": PhonemeType.VOWEL_MID,
    "o": PhonemeType.VOWEL_MID,

    # Vowels - close
    "i": PhonemeType.VOWEL_CLOSE,  # see
    "ɪ": PhonemeType.VOWEL_CLOSE,  # sit
    "u": PhonemeType.VOWEL_CLOSE,  # too
    "ʊ": PhonemeType.VOWEL_CLOSE,  # put

    # Diphthongs
    "aɪ": PhonemeType.DIPHTHONG,  # my
    "aʊ": PhonemeType.DIPHTHONG,  # now
    "eɪ": PhonemeType.DIPHTHONG,  # say
    "oʊ": PhonemeType.DIPHTHONG,  # go
    "ɔɪ": PhonemeType.DIPHTHONG,  # boy
}


# =====================================================================
# Data Classes
# =====================================================================

@dataclass
class Phoneme:
    """Represents a single phoneme with timing."""
    symbol: str
    start_time: float
    duration: float
    phoneme_type: Optional[PhonemeType] = None
    jaw_target: float = 0.0

    def __post_init__(self):
        """Map symbol to type and jaw position."""
        if self.phoneme_type is None:
            self.phoneme_type = IPA_TO_PHONEME_TYPE.get(
                self.symbol, PhonemeType.SILENCE
            )
        self.jaw_target = PHONEME_JAW_MAP.get(self.phoneme_type, 0.0)


@dataclass
class AnimationKeyframe:
    """Single keyframe in an animation sequence."""
    time: float
    channel: AnimationChannel
    value: float
    easing: EasingType = EasingType.LINEAR
    priority: AnimationPriority = AnimationPriority.IDLE


@dataclass
class AnimationSequence:
    """Complete animation sequence with multiple channels."""
    keyframes: Dict[AnimationChannel, List[AnimationKeyframe]] = field(
        default_factory=dict
    )
    duration: float = 0.0
    loop: bool = False
    priority: AnimationPriority = AnimationPriority.IDLE

    def add_keyframe(self, keyframe: AnimationKeyframe):
        """Add a keyframe to the sequence."""
        if keyframe.channel not in self.keyframes:
            self.keyframes[keyframe.channel] = []
        self.keyframes[keyframe.channel].append(keyframe)
        self.keyframes[keyframe.channel].sort(key=lambda k: k.time)
        self.duration = max(self.duration, keyframe.time)

    def get_value(self, channel: AnimationChannel, time: float) -> Optional[float]:
        """Get interpolated value for channel at time."""
        if channel not in self.keyframes:
            return None

        frames = self.keyframes[channel]
        if not frames:
            return None

        if time <= frames[0].time:
            return frames[0].value
        if time >= frames[-1].time:
            return frames[-1].value

        # Find surrounding keyframes
        for i in range(len(frames) - 1):
            if frames[i].time <= time <= frames[i + 1].time:
                return self._interpolate(
                    frames[i], frames[i + 1], time
                )

        return frames[-1].value

    def _interpolate(
        self,
        frame1: AnimationKeyframe,
        frame2: AnimationKeyframe,
        time: float
    ) -> float:
        """Interpolate between two keyframes."""
        t = (time - frame1.time) / (frame2.time - frame1.time)
        t = apply_easing(t, frame2.easing)
        return frame1.value + (frame2.value - frame1.value) * t


@dataclass
class PersonalityTraits:
    """Personality configuration for animation behavior."""
    energy_level: float = 0.5  # 0.0-1.0: affects speed and amplitude
    expressiveness: float = 0.5  # 0.0-1.0: affects range of motion
    reactivity: float = 0.5  # 0.0-1.0: affects response speed
    stability: float = 0.5  # 0.0-1.0: affects smoothness
    playfulness: float = 0.5  # 0.0-1.0: affects gesture frequency


@dataclass
class AnimationConfig:
    """Configuration for animation system."""
    sample_rate: int = 60  # Hz
    jaw_smoothing: float = 0.8  # Exponential smoothing factor
    head_smoothing: float = 0.9
    eye_smoothing: float = 0.7
    blink_frequency: float = 0.25  # Blinks per second
    blink_duration: float = 0.15  # Seconds
    saccade_frequency: float = 2.0  # Eye movements per second
    idle_noise_scale: float = 0.5  # Perlin noise scale
    max_head_pan: float = 30.0  # Degrees
    max_head_tilt: float = 20.0  # Degrees
    max_eye_movement: float = 15.0  # Degrees
    personality: PersonalityTraits = field(default_factory=PersonalityTraits)


# =====================================================================
# Utility Functions
# =====================================================================

def apply_easing(t: float, easing: EasingType) -> float:
    """Apply easing function to normalized time value."""
    t = np.clip(t, 0.0, 1.0)

    if easing == EasingType.LINEAR:
        return t
    elif easing == EasingType.EASE_IN:
        return t * t
    elif easing == EasingType.EASE_OUT:
        return t * (2 - t)
    elif easing == EasingType.EASE_IN_OUT:
        return t * t * (3.0 - 2.0 * t)
    elif easing == EasingType.CUBIC_IN:
        return t * t * t
    elif easing == EasingType.CUBIC_OUT:
        return 1 - pow(1 - t, 3)
    elif easing == EasingType.CUBIC_IN_OUT:
        return 4 * t * t * t if t < 0.5 else 1 - pow(-2 * t + 2, 3) / 2
    elif easing == EasingType.BOUNCE:
        if t < 1 / 2.75:
            return 7.5625 * t * t
        elif t < 2 / 2.75:
            t -= 1.5 / 2.75
            return 7.5625 * t * t + 0.75
        elif t < 2.5 / 2.75:
            t -= 2.25 / 2.75
            return 7.5625 * t * t + 0.9375
        else:
            t -= 2.625 / 2.75
            return 7.5625 * t * t + 0.984375
    elif easing == EasingType.ELASTIC:
        if t == 0 or t == 1:
            return t
        p = 0.3
        return pow(2, -10 * t) * np.sin((t - p / 4) * (2 * np.pi) / p) + 1

    return t


def perlin_noise_1d(x: float, octaves: int = 4, persistence: float = 0.5) -> float:
    """Generate 1D Perlin noise."""
    total = 0.0
    amplitude = 1.0
    max_value = 0.0

    for _ in range(octaves):
        total += amplitude * (np.sin(x) * 0.5 + 0.5)
        max_value += amplitude
        amplitude *= persistence
        x *= 2

    return total / max_value


def generate_bezier_curve(
    points: List[Tuple[float, float]],
    num_samples: int = 100
) -> np.ndarray:
    """Generate bezier curve from control points."""
    n = len(points) - 1
    t = np.linspace(0, 1, num_samples)
    curve = np.zeros((num_samples, 2))

    for i, point in enumerate(points):
        # Binomial coefficient
        coef = math.factorial(n) / (math.factorial(i) * math.factorial(n - i))
        # Bernstein polynomial
        poly = coef * (t ** i) * ((1 - t) ** (n - i))
        curve[:, 0] += poly * point[0]
        curve[:, 1] += poly * point[1]

    return curve


class SpringDynamics:
    """Spring physics for reactive animations."""

    def __init__(
        self,
        stiffness: float = 300.0,
        damping: float = 20.0,
        mass: float = 1.0
    ):
        self.stiffness = stiffness
        self.damping = damping
        self.mass = mass
        self.position = 0.0
        self.velocity = 0.0

    def update(self, target: float, dt: float) -> float:
        """Update spring dynamics towards target."""
        # Spring force: F = -kx - bv
        displacement = self.position - target
        spring_force = -self.stiffness * displacement
        damping_force = -self.damping * self.velocity

        # F = ma
        acceleration = (spring_force + damping_force) / self.mass

        # Integrate
        self.velocity += acceleration * dt
        self.position += self.velocity * dt

        return self.position


# =====================================================================
# Phoneme to Jaw Mapper
# =====================================================================

class PhonemeToJawMapper:
    """Maps phonemes to jaw positions with timing and smoothing."""

    def __init__(self, config: AnimationConfig):
        self.config = config
        self.smoothing_buffer = deque(maxlen=5)

    def map_phonemes(
        self,
        phonemes: List[Phoneme],
        speech_speed: float = 1.0
    ) -> AnimationSequence:
        """Convert phonemes to jaw animation sequence."""
        sequence = AnimationSequence(priority=AnimationPriority.SPEECH)

        if not phonemes:
            return sequence

        # Adjust for speech speed
        speed_factor = 1.0 / speech_speed

        # Create keyframes from phonemes
        jaw_positions = []
        times = []

        for phoneme in phonemes:
            # Start of phoneme
            time = phoneme.start_time * speed_factor

            # Add anticipation keyframe (10ms before)
            if time > 0.01:
                anticipation_pos = self._get_anticipation_position(
                    phoneme, phonemes
                )
                times.append(time - 0.01)
                jaw_positions.append(anticipation_pos)

            # Main phoneme position
            times.append(time + phoneme.duration * 0.3 * speed_factor)
            jaw_positions.append(phoneme.jaw_target)

            # Hold position
            times.append(time + phoneme.duration * 0.7 * speed_factor)
            jaw_positions.append(phoneme.jaw_target * 0.9)

        # Smooth the jaw positions
        if len(times) > 3:
            # Use cubic spline for smooth interpolation
            cs = CubicSpline(times, jaw_positions, bc_type='natural')

            # Resample at animation rate
            duration = times[-1]
            sample_times = np.linspace(0, duration,
                                      int(duration * self.config.sample_rate))
            smooth_positions = cs(sample_times)

            # Apply additional smoothing
            smooth_positions = self._apply_smoothing(smooth_positions)

            # Create keyframes
            for t, pos in zip(sample_times[::2], smooth_positions[::2]):  # Reduce keyframes
                keyframe = AnimationKeyframe(
                    time=t,
                    channel=AnimationChannel.JAW,
                    value=float(np.clip(pos, 0.0, 1.0)),
                    easing=EasingType.CUBIC_IN_OUT
                )
                sequence.add_keyframe(keyframe)

        return sequence

    def _get_anticipation_position(
        self,
        current: Phoneme,
        all_phonemes: List[Phoneme]
    ) -> float:
        """Calculate anticipatory position for coarticulation."""
        # Find next phoneme
        idx = all_phonemes.index(current)
        if idx < len(all_phonemes) - 1:
            next_phoneme = all_phonemes[idx + 1]
            # Blend towards next position
            return current.jaw_target * 0.7 + next_phoneme.jaw_target * 0.3
        return current.jaw_target * 0.8

    def _apply_smoothing(self, positions: np.ndarray) -> np.ndarray:
        """Apply exponential smoothing to positions."""
        smoothed = np.zeros_like(positions)
        smoothed[0] = positions[0]

        for i in range(1, len(positions)):
            smoothed[i] = (self.config.jaw_smoothing * smoothed[i-1] +
                          (1 - self.config.jaw_smoothing) * positions[i])

        return smoothed


# =====================================================================
# Emotion Modulator
# =====================================================================

class EmotionModulator:
    """Modifies animations based on emotional state."""

    def __init__(self, config: AnimationConfig):
        self.config = config
        self.emotion_profiles = self._create_emotion_profiles()

    def _create_emotion_profiles(self) -> Dict[EmotionState, Dict[str, float]]:
        """Create animation modification profiles for each emotion."""
        return {
            EmotionState.FRIENDLY: {
                "amplitude": 1.0,
                "speed": 1.0,
                "smoothness": 0.9,
                "head_movement": 0.3,
                "blink_rate": 1.0,
                "tremor": 0.0,
            },
            EmotionState.SPOOKY: {
                "amplitude": 0.7,
                "speed": 0.8,
                "smoothness": 0.6,
                "head_movement": 0.2,
                "blink_rate": 0.5,
                "tremor": 0.15,  # Add tremor effect
            },
            EmotionState.EXCITED: {
                "amplitude": 1.3,
                "speed": 1.4,
                "smoothness": 0.7,
                "head_movement": 0.5,
                "blink_rate": 1.3,
                "tremor": 0.05,
            },
            EmotionState.MYSTERIOUS: {
                "amplitude": 0.6,
                "speed": 0.7,
                "smoothness": 0.95,
                "head_movement": 0.15,
                "blink_rate": 0.7,
                "tremor": 0.0,
            },
            EmotionState.PLAYFUL: {
                "amplitude": 1.2,
                "speed": 1.2,
                "smoothness": 0.8,
                "head_movement": 0.4,
                "blink_rate": 1.1,
                "tremor": 0.03,
            },
            EmotionState.DRAMATIC: {
                "amplitude": 1.4,
                "speed": 0.9,
                "smoothness": 0.85,
                "head_movement": 0.35,
                "blink_rate": 0.8,
                "tremor": 0.0,
            },
            EmotionState.CALM: {
                "amplitude": 0.5,
                "speed": 0.6,
                "smoothness": 0.95,
                "head_movement": 0.1,
                "blink_rate": 0.8,
                "tremor": 0.0,
            },
            EmotionState.SURPRISED: {
                "amplitude": 1.5,
                "speed": 1.5,
                "smoothness": 0.5,
                "head_movement": 0.6,
                "blink_rate": 0.3,
                "tremor": 0.08,
            },
        }

    def modulate_sequence(
        self,
        sequence: AnimationSequence,
        emotion: EmotionState
    ) -> AnimationSequence:
        """Apply emotion modulation to animation sequence."""
        profile = self.emotion_profiles.get(
            emotion, self.emotion_profiles[EmotionState.CALM]
        )

        modulated = AnimationSequence(
            duration=sequence.duration / profile["speed"],
            loop=sequence.loop,
            priority=sequence.priority
        )

        for channel, keyframes in sequence.keyframes.items():
            for kf in keyframes:
                # Adjust timing
                new_time = kf.time / profile["speed"]

                # Adjust amplitude
                new_value = kf.value
                if channel in [AnimationChannel.JAW, AnimationChannel.HEAD_PAN,
                              AnimationChannel.HEAD_TILT]:
                    # Scale around center point
                    center = 0.5 if channel == AnimationChannel.JAW else 0.0
                    new_value = center + (kf.value - center) * profile["amplitude"]

                # Add tremor for spooky effect
                if profile["tremor"] > 0:
                    tremor = np.sin(new_time * 20) * profile["tremor"] * 0.1
                    new_value += tremor

                new_kf = AnimationKeyframe(
                    time=new_time,
                    channel=channel,
                    value=float(np.clip(new_value, -1.0, 1.0)),
                    easing=kf.easing,
                    priority=kf.priority
                )
                modulated.add_keyframe(new_kf)

        return modulated

    def get_emotion_multipliers(self, emotion: EmotionState) -> Dict[str, float]:
        """Get multipliers for real-time modulation."""
        return self.emotion_profiles.get(
            emotion, self.emotion_profiles[EmotionState.CALM]
        )


# =====================================================================
# Procedural Animator
# =====================================================================

class ProceduralAnimator:
    """Main procedural animation system."""

    def __init__(self, config: Optional[AnimationConfig] = None):
        self.config = config or AnimationConfig()
        self.phoneme_mapper = PhonemeToJawMapper(self.config)
        self.emotion_modulator = EmotionModulator(self.config)

        # Animation state
        self.active_sequences: Dict[str, AnimationSequence] = {}
        self.current_emotion = EmotionState.FRIENDLY
        self.last_blink_time = 0.0
        self.last_saccade_time = 0.0
        self.time_offset = time.time()

        # Spring dynamics for smooth transitions
        self.springs = {
            channel: SpringDynamics() for channel in AnimationChannel
        }

        # Perlin noise generators for idle movement
        self.noise_offsets = {
            channel: random.random() * 1000 for channel in AnimationChannel
        }

    def process_audio_phonemes(
        self,
        phonemes: List[Dict[str, Any]],
        speech_speed: float = 1.0
    ) -> AnimationSequence:
        """Convert audio phonemes to jaw animation."""
        # Convert dicts to Phoneme objects
        phoneme_objects = []
        for p in phonemes:
            phoneme = Phoneme(
                symbol=p.get("symbol", "_"),
                start_time=p.get("start", 0.0),
                duration=p.get("duration", 0.1)
            )
            phoneme_objects.append(phoneme)

        # Map to jaw positions
        jaw_sequence = self.phoneme_mapper.map_phonemes(
            phoneme_objects, speech_speed
        )

        # Apply emotion modulation
        jaw_sequence = self.emotion_modulator.modulate_sequence(
            jaw_sequence, self.current_emotion
        )

        return jaw_sequence

    def generate_idle_animation(
        self,
        duration: float,
        include_blinks: bool = True
    ) -> AnimationSequence:
        """Generate natural idle movements."""
        sequence = AnimationSequence(
            duration=duration,
            loop=True,
            priority=AnimationPriority.IDLE
        )

        emotion_mods = self.emotion_modulator.get_emotion_multipliers(
            self.current_emotion
        )

        # Sample rate for idle animation
        sample_times = np.linspace(0, duration, int(duration * 10))  # 10Hz

        for t in sample_times:
            # Head movements using Perlin noise
            head_pan = perlin_noise_1d(
                t * 0.3 + self.noise_offsets[AnimationChannel.HEAD_PAN]
            ) - 0.5
            head_pan *= self.config.max_head_pan * emotion_mods["head_movement"]

            head_tilt = perlin_noise_1d(
                t * 0.4 + self.noise_offsets[AnimationChannel.HEAD_TILT]
            ) - 0.5
            head_tilt *= self.config.max_head_tilt * emotion_mods["head_movement"]

            sequence.add_keyframe(AnimationKeyframe(
                time=t,
                channel=AnimationChannel.HEAD_PAN,
                value=head_pan,
                easing=EasingType.CUBIC_IN_OUT
            ))

            sequence.add_keyframe(AnimationKeyframe(
                time=t,
                channel=AnimationChannel.HEAD_TILT,
                value=head_tilt,
                easing=EasingType.CUBIC_IN_OUT
            ))

            # Subtle jaw movement (breathing effect)
            jaw_idle = 0.05 * np.sin(t * 0.5) * emotion_mods["amplitude"]
            sequence.add_keyframe(AnimationKeyframe(
                time=t,
                channel=AnimationChannel.JAW,
                value=jaw_idle,
                easing=EasingType.SINE_WAVE
            ))

        # Add blinks
        if include_blinks:
            blink_seq = self._generate_blinks(duration, emotion_mods["blink_rate"])
            for channel, keyframes in blink_seq.keyframes.items():
                for kf in keyframes:
                    sequence.add_keyframe(kf)

        # Add eye movements
        eye_seq = self._generate_eye_movements(duration)
        for channel, keyframes in eye_seq.keyframes.items():
            for kf in keyframes:
                sequence.add_keyframe(kf)

        return sequence

    def add_emotion_layer(
        self,
        base_sequence: AnimationSequence,
        emotion: EmotionState
    ) -> AnimationSequence:
        """Add emotion-specific modulation to animation."""
        self.current_emotion = emotion
        return self.emotion_modulator.modulate_sequence(base_sequence, emotion)

    def add_head_bobble(
        self,
        speech_sequence: AnimationSequence,
        intensity: float = 1.0
    ) -> AnimationSequence:
        """Add natural head movements during speech."""
        combined = AnimationSequence(
            duration=speech_sequence.duration,
            priority=speech_sequence.priority
        )

        # Copy speech keyframes
        for channel, keyframes in speech_sequence.keyframes.items():
            for kf in keyframes:
                combined.add_keyframe(kf)

        # Analyze speech rhythm from jaw movement
        if AnimationChannel.JAW in speech_sequence.keyframes:
            jaw_frames = speech_sequence.keyframes[AnimationChannel.JAW]

            # Detect emphasis points (peaks in jaw movement)
            emphasis_times = []
            for i in range(1, len(jaw_frames) - 1):
                if (jaw_frames[i].value > jaw_frames[i-1].value and
                    jaw_frames[i].value > jaw_frames[i+1].value and
                    jaw_frames[i].value > 0.4):  # Threshold for emphasis
                    emphasis_times.append(jaw_frames[i].time)

            # Add head nods on emphasis
            for emp_time in emphasis_times:
                # Small anticipation
                combined.add_keyframe(AnimationKeyframe(
                    time=max(0, emp_time - 0.1),
                    channel=AnimationChannel.HEAD_TILT,
                    value=-2.0 * intensity,
                    easing=EasingType.EASE_IN
                ))

                # Nod down
                combined.add_keyframe(AnimationKeyframe(
                    time=emp_time,
                    channel=AnimationChannel.HEAD_TILT,
                    value=5.0 * intensity,
                    easing=EasingType.EASE_OUT
                ))

                # Return
                combined.add_keyframe(AnimationKeyframe(
                    time=emp_time + 0.2,
                    channel=AnimationChannel.HEAD_TILT,
                    value=0.0,
                    easing=EasingType.EASE_IN_OUT
                ))

        return combined

    def add_eye_movements(
        self,
        base_sequence: AnimationSequence
    ) -> AnimationSequence:
        """Add saccades and micro-movements to eyes."""
        combined = AnimationSequence(
            duration=base_sequence.duration,
            priority=base_sequence.priority
        )

        # Copy base keyframes
        for channel, keyframes in base_sequence.keyframes.items():
            for kf in keyframes:
                combined.add_keyframe(kf)

        # Generate eye movements
        eye_seq = self._generate_eye_movements(base_sequence.duration)
        for channel, keyframes in eye_seq.keyframes.items():
            for kf in keyframes:
                combined.add_keyframe(kf)

        return combined

    def generate_blink(self, start_time: float = 0.0) -> AnimationSequence:
        """Generate a natural eye blink."""
        sequence = AnimationSequence(priority=AnimationPriority.GESTURE)

        duration = self.config.blink_duration

        # Close eyelids
        for channel in [AnimationChannel.LEFT_EYELID, AnimationChannel.RIGHT_EYELID]:
            # Start position
            sequence.add_keyframe(AnimationKeyframe(
                time=start_time,
                channel=channel,
                value=1.0,  # Open
                easing=EasingType.CUBIC_IN
            ))

            # Closed position
            sequence.add_keyframe(AnimationKeyframe(
                time=start_time + duration * 0.4,
                channel=channel,
                value=0.0,  # Closed
                easing=EasingType.CUBIC_OUT
            ))

            # Reopen
            sequence.add_keyframe(AnimationKeyframe(
                time=start_time + duration,
                channel=channel,
                value=1.0,  # Open
                easing=EasingType.CUBIC_IN_OUT
            ))

        return sequence

    def _generate_blinks(
        self,
        duration: float,
        rate_multiplier: float = 1.0
    ) -> AnimationSequence:
        """Generate blink sequence for duration."""
        sequence = AnimationSequence()

        # Poisson distribution for natural blink timing
        avg_interval = 1.0 / (self.config.blink_frequency * rate_multiplier)
        current_time = 0.0

        while current_time < duration:
            # Random interval with some variation
            interval = np.random.exponential(avg_interval)
            current_time += interval

            if current_time < duration:
                blink = self.generate_blink(current_time)
                for channel, keyframes in blink.keyframes.items():
                    for kf in keyframes:
                        sequence.add_keyframe(kf)

        return sequence

    def _generate_eye_movements(self, duration: float) -> AnimationSequence:
        """Generate saccadic eye movements."""
        sequence = AnimationSequence()

        # Generate saccade times
        avg_interval = 1.0 / self.config.saccade_frequency
        current_time = 0.0

        while current_time < duration:
            interval = np.random.exponential(avg_interval)
            current_time += interval

            if current_time < duration:
                # Random target position
                target_x = (random.random() - 0.5) * self.config.max_eye_movement
                target_y = (random.random() - 0.5) * self.config.max_eye_movement * 0.7

                # Fast saccade (20-40ms)
                saccade_duration = random.uniform(0.02, 0.04)

                for eye_x, eye_y in [
                    (AnimationChannel.LEFT_EYE_X, AnimationChannel.LEFT_EYE_Y),
                    (AnimationChannel.RIGHT_EYE_X, AnimationChannel.RIGHT_EYE_Y)
                ]:
                    # Small offset for vergence
                    vergence = random.uniform(-1, 1)

                    sequence.add_keyframe(AnimationKeyframe(
                        time=current_time,
                        channel=eye_x,
                        value=target_x + vergence,
                        easing=EasingType.CUBIC_OUT
                    ))

                    sequence.add_keyframe(AnimationKeyframe(
                        time=current_time,
                        channel=eye_y,
                        value=target_y,
                        easing=EasingType.CUBIC_OUT
                    ))

                    # Hold position
                    hold_time = random.uniform(0.2, 0.8)
                    sequence.add_keyframe(AnimationKeyframe(
                        time=current_time + saccade_duration + hold_time,
                        channel=eye_x,
                        value=target_x + vergence,
                        easing=EasingType.LINEAR
                    ))

        return sequence

    def update(self, dt: float) -> Dict[AnimationChannel, float]:
        """Update animation state and return current values."""
        current_time = time.time() - self.time_offset
        values = {}

        # Blend all active sequences by priority
        for seq_name, sequence in sorted(
            self.active_sequences.items(),
            key=lambda x: x[1].priority.value
        ):
            # Get values from sequence
            for channel in AnimationChannel:
                seq_value = sequence.get_value(channel, current_time)
                if seq_value is not None:
                    if channel not in values:
                        values[channel] = seq_value
                    else:
                        # Blend based on priority
                        alpha = 0.5  # Could be priority-based
                        values[channel] = values[channel] * (1 - alpha) + seq_value * alpha

        # Apply spring dynamics for smooth transitions
        smooth_values = {}
        for channel in AnimationChannel:
            target = values.get(channel, 0.0)
            smooth_values[channel] = self.springs[channel].update(target, dt)

        return smooth_values

    def add_sequence(self, name: str, sequence: AnimationSequence):
        """Add an animation sequence to active animations."""
        self.active_sequences[name] = sequence

    def remove_sequence(self, name: str):
        """Remove an animation sequence."""
        if name in self.active_sequences:
            del self.active_sequences[name]

    def clear_sequences(self):
        """Clear all active sequences."""
        self.active_sequences.clear()

    def export_sequence(
        self,
        sequence: AnimationSequence,
        filepath: Path
    ):
        """Export animation sequence to JSON file."""
        data = {
            "duration": sequence.duration,
            "loop": sequence.loop,
            "priority": sequence.priority.value,
            "channels": {}
        }

        for channel, keyframes in sequence.keyframes.items():
            data["channels"][channel.value] = [
                {
                    "time": kf.time,
                    "value": kf.value,
                    "easing": kf.easing.value
                }
                for kf in keyframes
            ]

        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2)

    def import_sequence(self, filepath: Path) -> AnimationSequence:
        """Import animation sequence from JSON file."""
        with open(filepath, 'r') as f:
            data = json.load(f)

        sequence = AnimationSequence(
            duration=data["duration"],
            loop=data["loop"],
            priority=AnimationPriority(data["priority"])
        )

        for channel_name, keyframes in data["channels"].items():
            channel = AnimationChannel(channel_name)
            for kf_data in keyframes:
                keyframe = AnimationKeyframe(
                    time=kf_data["time"],
                    channel=channel,
                    value=kf_data["value"],
                    easing=EasingType(kf_data["easing"])
                )
                sequence.add_keyframe(keyframe)

        return sequence

    def precompute_animation(
        self,
        sequence: AnimationSequence,
        sample_rate: Optional[int] = None
    ) -> Dict[AnimationChannel, np.ndarray]:
        """Pre-compute animation values for playback."""
        rate = sample_rate or self.config.sample_rate
        num_samples = int(sequence.duration * rate)
        times = np.linspace(0, sequence.duration, num_samples)

        result = {}
        for channel in AnimationChannel:
            values = np.zeros(num_samples)
            for i, t in enumerate(times):
                val = sequence.get_value(channel, t)
                if val is not None:
                    values[i] = val
            result[channel] = values

        return result


# =====================================================================
# Animation Manager (High-level interface)
# =====================================================================

class AnimationManager:
    """High-level animation management and coordination."""

    def __init__(self, config: Optional[AnimationConfig] = None):
        self.animator = ProceduralAnimator(config)
        self.is_running = False
        self.update_task = None

    async def start(self):
        """Start animation update loop."""
        self.is_running = True
        self.update_task = asyncio.create_task(self._update_loop())

    async def stop(self):
        """Stop animation update loop."""
        self.is_running = False
        if self.update_task:
            await self.update_task

    async def _update_loop(self):
        """Main animation update loop."""
        last_time = time.time()

        while self.is_running:
            current_time = time.time()
            dt = current_time - last_time
            last_time = current_time

            # Update animations
            values = self.animator.update(dt)

            # Here you would send values to servo controller
            # await self.send_to_servos(values)

            # Run at target framerate
            await asyncio.sleep(1.0 / self.animator.config.sample_rate)

    def speak(
        self,
        phonemes: List[Dict[str, Any]],
        emotion: EmotionState = EmotionState.FRIENDLY
    ):
        """Animate speech with emotion."""
        # Process phonemes to jaw animation
        speech_seq = self.animator.process_audio_phonemes(phonemes)

        # Add emotion
        speech_seq = self.animator.add_emotion_layer(speech_seq, emotion)

        # Add head bobble
        speech_seq = self.animator.add_head_bobble(speech_seq)

        # Add to active sequences
        self.animator.add_sequence("speech", speech_seq)

    def set_idle_mode(self, emotion: EmotionState = EmotionState.CALM):
        """Set idle animation with emotion."""
        idle_seq = self.animator.generate_idle_animation(duration=10.0)
        idle_seq = self.animator.add_emotion_layer(idle_seq, emotion)
        self.animator.add_sequence("idle", idle_seq)

    def trigger_gesture(self, gesture_type: str):
        """Trigger a specific gesture animation."""
        # Implementation depends on gesture library
        pass