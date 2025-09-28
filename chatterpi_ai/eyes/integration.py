"""
ChatterPi AI Eyes Integration Module

This module provides the bridge between the main ChatterPi AI system
and the eyes subsystem, handling:
- OpenAI Realtime API responses and emotion mapping
- Vision system integration (face detection, person tracking)
- Speech/audio level synchronization
- Emotional context management
- Event-driven coordination between systems
"""

import asyncio
import time
from typing import Optional, Dict, Any, List, Tuple, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
import numpy as np
import structlog

from ..core.models import (
    EmotionState,
    SceneContext,
    DetectedPerson,
    VisitorAge,
    TrackingZone,
    Position3D,
    GazePoint,
    InteractionMode
)

from .core.events.bus import EventBus
from .core.events.messages import (
    EventMessage,
    EventPriority,
    EventCategory,
    EmotionChangeEvent,
    GazeUpdateEvent,
    BlinkEvent,
    AnimationStateChangeEvent,
    EventFactory
)

from .config import get_config, update_config

logger = structlog.get_logger()


class AttentionPriority(Enum):
    """Priority levels for attention targets."""
    CHILD = 5          # Highest priority for children
    COSTUME = 4        # People in costumes
    SPEAKER = 3        # Person currently speaking
    CLOSEST = 2        # Closest person
    MOTION = 1         # Motion detected
    IDLE = 0           # No specific target


class GazeMode(Enum):
    """Eye gaze behavior modes."""
    TRACKING = "tracking"        # Track specific person
    SCANNING = "scanning"        # Scan between multiple people
    IDLE = "idle"                # Idle animation
    SLEEPING = "sleeping"        # Sleep mode
    ATTENTION = "attention"      # Focus on high-priority target
    CROWD = "crowd"              # Crowd scanning mode


@dataclass
class AttentionTarget:
    """Represents a target for attention/gaze."""
    person_id: str
    position: Position3D
    priority: AttentionPriority
    confidence: float = 1.0
    last_seen: datetime = field(default_factory=datetime.now)
    is_child: bool = False
    has_costume: bool = False
    is_speaking: bool = False

    def to_gaze_point(self) -> GazePoint:
        """Convert to normalized gaze point."""
        # Convert 3D position to normalized 2D gaze coordinates
        # Assuming camera FOV of 60 degrees horizontal, 45 vertical
        x = np.clip(self.position.x / 3.0, -1.0, 1.0)  # Normalize X within ±3m
        y = np.clip(self.position.y / 2.0, -1.0, 1.0)  # Normalize Y within ±2m
        return GazePoint(x=float(x), y=float(y), confidence=self.confidence)


class EmotionMapper:
    """Maps AI emotions to eye expressions."""

    # Emotion to eye animation mapping
    EMOTION_MAPPINGS = {
        EmotionState.FRIENDLY: {
            "animation": "friendly_idle",
            "blink_rate": 3.0,  # Blinks per minute
            "pupil_size": 0.6,
            "movement_speed": 0.5,
            "saccade_frequency": 0.2
        },
        EmotionState.SPOOKY: {
            "animation": "spooky_stare",
            "blink_rate": 1.0,  # Less blinking for creepier effect
            "pupil_size": 0.8,  # Dilated pupils
            "movement_speed": 0.3,  # Slower, deliberate movements
            "saccade_frequency": 0.1
        },
        EmotionState.EXCITED: {
            "animation": "excited_wide",
            "blink_rate": 4.0,
            "pupil_size": 0.7,
            "movement_speed": 0.8,  # Quick movements
            "saccade_frequency": 0.4
        },
        EmotionState.MYSTERIOUS: {
            "animation": "mysterious_narrow",
            "blink_rate": 2.0,
            "pupil_size": 0.5,  # Smaller pupils
            "movement_speed": 0.4,
            "saccade_frequency": 0.15
        },
        EmotionState.PLAYFUL: {
            "animation": "playful_bounce",
            "blink_rate": 3.5,
            "pupil_size": 0.65,
            "movement_speed": 0.7,
            "saccade_frequency": 0.35
        },
        EmotionState.DRAMATIC: {
            "animation": "dramatic_intense",
            "blink_rate": 2.5,
            "pupil_size": 0.75,
            "movement_speed": 0.6,
            "saccade_frequency": 0.25
        },
        EmotionState.CALM: {
            "animation": "calm_relaxed",
            "blink_rate": 2.0,
            "pupil_size": 0.55,
            "movement_speed": 0.3,
            "saccade_frequency": 0.1
        },
        EmotionState.SURPRISED: {
            "animation": "surprised_wide",
            "blink_rate": 0.5,  # Eyes stay open in surprise
            "pupil_size": 0.8,
            "movement_speed": 0.9,
            "saccade_frequency": 0.5
        }
    }

    @classmethod
    def get_eye_config(cls, emotion: EmotionState) -> Dict[str, Any]:
        """Get eye configuration for given emotion."""
        return cls.EMOTION_MAPPINGS.get(
            emotion,
            cls.EMOTION_MAPPINGS[EmotionState.FRIENDLY]
        )


class EyesIntegration:
    """
    Main integration class that bridges ChatterPi AI with the eyes subsystem.

    This class:
    - Subscribes to ChatterPi AI events
    - Maps AI states to eye animations
    - Manages attention and gaze tracking
    - Synchronizes with speech and audio
    - Handles mode transitions (idle, active, sleep)
    """

    def __init__(self):
        """Initialize the eyes integration."""
        # Core components
        self.event_bus = EventBus()
        self.emotion_mapper = EmotionMapper()

        # State tracking
        self.current_emotion = EmotionState.FRIENDLY
        self.current_mode = GazeMode.IDLE
        self.attention_targets: List[AttentionTarget] = []
        self.primary_target: Optional[AttentionTarget] = None

        # Audio sync
        self.is_speaking = False
        self.audio_amplitude = 0.0
        self.last_phoneme: Optional[str] = None

        # Timing
        self.last_blink_time = time.time()
        self.last_saccade_time = time.time()
        self.last_activity_time = time.time()
        self.sleep_timeout = 300.0  # 5 minutes to sleep mode

        # Configuration
        self.config = get_config()
        self.crowd_threshold = 5  # Number of people for crowd mode
        self.child_detection_enabled = True
        self.costume_priority_enabled = True

        # Callbacks for AI system events
        self.ai_callbacks: Dict[str, List[Callable]] = {
            "emotion_changed": [],
            "scene_updated": [],
            "speech_started": [],
            "speech_stopped": [],
            "audio_level": [],
            "wake_word_detected": [],
            "conversation_started": [],
            "conversation_ended": []
        }

        # Background tasks
        self._running = False
        self._animation_task: Optional[asyncio.Task] = None
        self._attention_task: Optional[asyncio.Task] = None
        self._blink_task: Optional[asyncio.Task] = None

    async def initialize(self) -> None:
        """Initialize the eyes integration system."""
        logger.info("initializing_eyes_integration")

        try:
            # Start event bus
            await self.event_bus.start()

            # Send startup sequence
            await self._play_startup_sequence()

            # Start background tasks
            self._running = True
            self._animation_task = asyncio.create_task(self._animation_loop())
            self._attention_task = asyncio.create_task(self._attention_loop())
            self._blink_task = asyncio.create_task(self._blink_loop())

            logger.info("eyes_integration_initialized")

        except Exception as e:
            logger.error("eyes_integration_init_failed", error=str(e))
            raise

    async def shutdown(self) -> None:
        """Shutdown the eyes integration system."""
        logger.info("shutting_down_eyes_integration")

        self._running = False

        # Cancel background tasks
        for task in [self._animation_task, self._attention_task, self._blink_task]:
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        # Send shutdown sequence
        await self._play_shutdown_sequence()

        # Stop event bus
        await self.event_bus.stop()

        logger.info("eyes_integration_shutdown_complete")

    # ==================== Event Handlers ====================

    async def handle_emotion_change(self, emotion: EmotionState) -> None:
        """Handle emotion change from AI system."""
        if emotion == self.current_emotion:
            return

        logger.info("emotion_changed", from_emotion=self.current_emotion, to_emotion=emotion)

        # Get eye configuration for new emotion
        eye_config = self.emotion_mapper.get_eye_config(emotion)

        # Send emotion change event to eyes
        event = EmotionChangeEvent(
            data={
                "from_emotion": self.current_emotion.value,
                "to_emotion": emotion.value,
                "intensity": 0.8,
                "animation": eye_config["animation"],
                "blink_rate": eye_config["blink_rate"],
                "pupil_size": eye_config["pupil_size"]
            }
        )
        await self.event_bus.publish(event)

        # Update configuration
        await self._update_eye_parameters(eye_config)

        self.current_emotion = emotion
        self.last_activity_time = time.time()

    async def handle_scene_update(self, scene: SceneContext) -> None:
        """Handle scene update from vision system."""
        self.last_activity_time = time.time()

        # Update attention targets
        new_targets = []
        for person in scene.detected_people:
            # Calculate priority
            priority = self._calculate_attention_priority(person)

            target = AttentionTarget(
                person_id=str(person.id),
                position=person.position,
                priority=priority,
                confidence=person.tracking_confidence,
                is_child=person.is_child(),
                has_costume=(person.costume_category is not None and
                           person.costume_category.value != "none"),
                is_speaking=False  # Will be updated by audio events
            )
            new_targets.append(target)

        self.attention_targets = new_targets

        # Update gaze mode based on scene
        await self._update_gaze_mode(scene)

        # Select primary target
        if self.attention_targets:
            self.primary_target = max(
                self.attention_targets,
                key=lambda t: (t.priority.value, t.confidence)
            )
            await self._update_gaze_target(self.primary_target)
        else:
            self.primary_target = None
            await self._enter_idle_mode()

    async def handle_speech_started(self) -> None:
        """Handle speech started event from audio system."""
        logger.debug("speech_started")
        self.is_speaking = True
        self.last_activity_time = time.time()

        # Slightly open eyes more when speaking
        await self._send_animation_event("speaking_start")

    async def handle_speech_stopped(self) -> None:
        """Handle speech stopped event from audio system."""
        logger.debug("speech_stopped")
        self.is_speaking = False

        # Return to normal eye position
        await self._send_animation_event("speaking_stop")

    async def handle_audio_level(self, amplitude: float, phoneme: Optional[str] = None) -> None:
        """Handle audio level update for speech synchronization."""
        self.audio_amplitude = amplitude
        self.last_phoneme = phoneme

        if self.is_speaking and amplitude > 0.1:
            # Subtle eye movements synchronized with speech
            # Eyes slightly widen on emphasized words (high amplitude)
            eye_openness = 0.7 + (amplitude * 0.3)
            eye_openness = min(1.0, eye_openness)

            # Send subtle eye movement
            await self._send_gaze_update(
                vertical_offset=amplitude * 0.1,  # Slight upward movement on emphasis
                eyelid_position=eye_openness
            )

    async def handle_wake_word_detected(self) -> None:
        """Handle wake word detection."""
        logger.info("wake_word_detected")
        self.last_activity_time = time.time()

        # Wake up if sleeping
        if self.current_mode == GazeMode.SLEEPING:
            await self._wake_up()

        # Alert attention animation
        await self._play_attention_animation()

    async def handle_conversation_started(self, participants: List[str]) -> None:
        """Handle conversation started event."""
        logger.info("conversation_started", participants=participants)
        self.last_activity_time = time.time()

        # Focus on conversation participants
        if participants and self.attention_targets:
            for target in self.attention_targets:
                if target.person_id in participants:
                    target.is_speaking = True
                    target.priority = AttentionPriority.SPEAKER

        # Enter active tracking mode
        self.current_mode = GazeMode.TRACKING

    async def handle_conversation_ended(self) -> None:
        """Handle conversation ended event."""
        logger.info("conversation_ended")

        # Clear speaking flags
        for target in self.attention_targets:
            target.is_speaking = False

        # Return to appropriate mode based on scene
        if len(self.attention_targets) > self.crowd_threshold:
            self.current_mode = GazeMode.CROWD
        elif self.attention_targets:
            self.current_mode = GazeMode.SCANNING
        else:
            self.current_mode = GazeMode.IDLE

    # ==================== Internal Methods ====================

    def _calculate_attention_priority(self, person: DetectedPerson) -> AttentionPriority:
        """Calculate attention priority for a detected person."""
        # Children get highest priority
        if self.child_detection_enabled and person.is_child():
            return AttentionPriority.CHILD

        # Costumes get high priority
        if (self.costume_priority_enabled and
            person.costume_category and
            person.costume_category.value != "none"):
            return AttentionPriority.COSTUME

        # Closest person in inner zone
        if person.tracking_zone == TrackingZone.INNER:
            return AttentionPriority.CLOSEST

        # Motion detection
        if person.velocity and np.linalg.norm(person.velocity.to_numpy()) > 0.5:
            return AttentionPriority.MOTION

        return AttentionPriority.IDLE

    async def _update_gaze_mode(self, scene: SceneContext) -> None:
        """Update gaze mode based on scene context."""
        previous_mode = self.current_mode

        # Sleep mode check
        if time.time() - self.last_activity_time > self.sleep_timeout:
            self.current_mode = GazeMode.SLEEPING
        # Crowd mode
        elif scene.crowd_size >= self.crowd_threshold:
            self.current_mode = GazeMode.CROWD
        # Multiple people - scanning
        elif scene.crowd_size > 1:
            self.current_mode = GazeMode.SCANNING
        # Single person - tracking
        elif scene.crowd_size == 1:
            self.current_mode = GazeMode.TRACKING
        # No one - idle
        else:
            self.current_mode = GazeMode.IDLE

        if previous_mode != self.current_mode:
            logger.debug("gaze_mode_changed", from_mode=previous_mode, to_mode=self.current_mode)
            await self._send_animation_event(f"mode_{self.current_mode.value}")

    async def _update_gaze_target(self, target: AttentionTarget) -> None:
        """Update gaze to look at target."""
        gaze_point = target.to_gaze_point()

        # Add micro-saccades for realism
        if time.time() - self.last_saccade_time > 2.0:
            gaze_point.x += np.random.normal(0, 0.02)
            gaze_point.y += np.random.normal(0, 0.02)
            self.last_saccade_time = time.time()

        # Send gaze update event
        event = GazeUpdateEvent(
            data={
                "left_eye_x": gaze_point.x,
                "left_eye_y": gaze_point.y,
                "right_eye_x": gaze_point.x,
                "right_eye_y": gaze_point.y,
                "convergence": 1.0 / max(0.5, target.position.z),  # Convergence based on distance
                "target_id": target.person_id,
                "confidence": target.confidence
            }
        )
        await self.event_bus.publish(event)

    async def _send_gaze_update(self, vertical_offset: float = 0.0,
                               eyelid_position: float = 0.7) -> None:
        """Send a gaze update with offsets."""
        if self.primary_target:
            gaze_point = self.primary_target.to_gaze_point()
            gaze_point.y += vertical_offset
        else:
            gaze_point = GazePoint(x=0.0, y=vertical_offset)

        event = GazeUpdateEvent(
            data={
                "left_eye_x": gaze_point.x,
                "left_eye_y": gaze_point.y,
                "right_eye_x": gaze_point.x,
                "right_eye_y": gaze_point.y,
                "eyelid_position": eyelid_position
            }
        )
        await self.event_bus.publish(event)

    async def _enter_idle_mode(self) -> None:
        """Enter idle animation mode."""
        self.current_mode = GazeMode.IDLE
        await self._send_animation_event("idle_start")

    async def _wake_up(self) -> None:
        """Wake up from sleep mode."""
        logger.info("waking_up_from_sleep")
        self.current_mode = GazeMode.IDLE

        # Play wake-up animation
        await self._play_wake_animation()

    async def _send_animation_event(self, animation_name: str) -> None:
        """Send animation state change event."""
        event = AnimationStateChangeEvent(
            data={
                "from_state": self.current_mode.value,
                "to_state": animation_name,
                "animation_name": animation_name
            }
        )
        await self.event_bus.publish(event)

    async def _update_eye_parameters(self, config: Dict[str, Any]) -> None:
        """Update eye display parameters."""
        updates = {}

        if "movement_speed" in config:
            updates["animation.movement_speed"] = config["movement_speed"]
        if "saccade_frequency" in config:
            updates["animation.saccade_frequency"] = config["saccade_frequency"]
        if "pupil_size" in config:
            updates["left_eye.pupil_scale"] = config["pupil_size"]
            updates["right_eye.pupil_scale"] = config["pupil_size"]

        if updates:
            update_config(updates)

    # ==================== Animation Sequences ====================

    async def _play_startup_sequence(self) -> None:
        """Play startup animation sequence."""
        logger.info("playing_startup_sequence")

        # Eyes closed
        await self._send_animation_event("eyes_closed")
        await asyncio.sleep(0.5)

        # Slow open
        for i in range(10):
            await self._send_gaze_update(eyelid_position=i/10)
            await asyncio.sleep(0.05)

        # Look around
        for x, y in [(0.5, 0), (0, 0.5), (-0.5, 0), (0, -0.5), (0, 0)]:
            event = GazeUpdateEvent(
                data={"left_eye_x": x, "left_eye_y": y,
                      "right_eye_x": x, "right_eye_y": y}
            )
            await self.event_bus.publish(event)
            await asyncio.sleep(0.3)

        # Ready
        await self._send_animation_event("ready")

    async def _play_shutdown_sequence(self) -> None:
        """Play shutdown animation sequence."""
        logger.info("playing_shutdown_sequence")

        # Look down
        await self._send_gaze_update(vertical_offset=-0.5)
        await asyncio.sleep(0.5)

        # Slow close
        for i in range(10, -1, -1):
            await self._send_gaze_update(eyelid_position=i/10)
            await asyncio.sleep(0.05)

        # Eyes closed
        await self._send_animation_event("eyes_closed")

    async def _play_attention_animation(self) -> None:
        """Play attention/alert animation."""
        # Quick eye widening
        await self._send_gaze_update(eyelid_position=1.0)
        await asyncio.sleep(0.2)

        # Quick look around
        for _ in range(2):
            await self._send_gaze_update(vertical_offset=0.2)
            await asyncio.sleep(0.1)
            await self._send_gaze_update(vertical_offset=-0.2)
            await asyncio.sleep(0.1)

        # Return to normal
        await self._send_gaze_update(eyelid_position=0.7)

    async def _play_wake_animation(self) -> None:
        """Play wake-up animation."""
        # Slow eye opening
        for i in range(0, 8):
            await self._send_gaze_update(eyelid_position=i/10)
            await asyncio.sleep(0.1)

        # Blink to clear
        await self._trigger_blink()
        await asyncio.sleep(0.5)
        await self._trigger_blink()

    # ==================== Background Tasks ====================

    async def _animation_loop(self) -> None:
        """Main animation loop for continuous eye movements."""
        while self._running:
            try:
                if self.current_mode == GazeMode.IDLE:
                    # Idle animation - slow random movements
                    x = np.sin(time.time() * 0.2) * 0.3
                    y = np.cos(time.time() * 0.15) * 0.2

                    event = GazeUpdateEvent(
                        data={
                            "left_eye_x": x, "left_eye_y": y,
                            "right_eye_x": x, "right_eye_y": y
                        }
                    )
                    await self.event_bus.publish(event)

                elif self.current_mode == GazeMode.SCANNING:
                    # Scan between targets
                    if len(self.attention_targets) > 1:
                        # Switch target every 2-3 seconds
                        target_index = int(time.time() / 2.5) % len(self.attention_targets)
                        target = self.attention_targets[target_index]
                        await self._update_gaze_target(target)

                elif self.current_mode == GazeMode.CROWD:
                    # Wider scanning pattern for crowds
                    t = time.time()
                    x = np.sin(t * 0.3) * 0.8
                    y = np.sin(t * 0.2) * 0.3

                    event = GazeUpdateEvent(
                        data={
                            "left_eye_x": x, "left_eye_y": y,
                            "right_eye_x": x, "right_eye_y": y
                        }
                    )
                    await self.event_bus.publish(event)

                # Small delay between updates
                await asyncio.sleep(0.05)

            except Exception as e:
                logger.error("animation_loop_error", error=str(e))
                await asyncio.sleep(1.0)

    async def _attention_loop(self) -> None:
        """Monitor and update attention targets."""
        while self._running:
            try:
                # Check for sleep mode
                if time.time() - self.last_activity_time > self.sleep_timeout:
                    if self.current_mode != GazeMode.SLEEPING:
                        self.current_mode = GazeMode.SLEEPING
                        await self._send_animation_event("sleep_mode")

                # Update primary target if in tracking mode
                if self.current_mode == GazeMode.TRACKING and self.primary_target:
                    # Check if target is still valid
                    target_age = (datetime.now() - self.primary_target.last_seen).total_seconds()
                    if target_age > 2.0:  # Lost target after 2 seconds
                        logger.debug("lost_tracking_target", target_id=self.primary_target.person_id)
                        self.primary_target = None
                        await self._enter_idle_mode()

                await asyncio.sleep(0.5)

            except Exception as e:
                logger.error("attention_loop_error", error=str(e))
                await asyncio.sleep(1.0)

    async def _blink_loop(self) -> None:
        """Handle periodic blinking based on emotion and state."""
        while self._running:
            try:
                # Get blink rate for current emotion
                eye_config = self.emotion_mapper.get_eye_config(self.current_emotion)
                blink_rate = eye_config.get("blink_rate", 3.0)  # Blinks per minute

                # Calculate time until next blink (with some randomness)
                avg_interval = 60.0 / blink_rate
                interval = np.random.exponential(avg_interval)
                interval = np.clip(interval, avg_interval * 0.5, avg_interval * 2.0)

                await asyncio.sleep(interval)

                # Don't blink if surprised or in sleep mode
                if (self.current_emotion != EmotionState.SURPRISED and
                    self.current_mode != GazeMode.SLEEPING):
                    await self._trigger_blink()

            except Exception as e:
                logger.error("blink_loop_error", error=str(e))
                await asyncio.sleep(5.0)

    async def _trigger_blink(self, duration_ms: int = 150) -> None:
        """Trigger a blink animation."""
        # Random choice between single eye or both
        eye = "both" if np.random.random() > 0.1 else ("left" if np.random.random() > 0.5 else "right")

        event = BlinkEvent(
            data={
                "eye": eye,
                "duration_ms": duration_ms
            }
        )
        await self.event_bus.publish(event)
        self.last_blink_time = time.time()

    # ==================== Public API ====================

    def register_ai_callback(self, event_type: str, callback: Callable) -> None:
        """Register a callback for AI system events."""
        if event_type in self.ai_callbacks:
            self.ai_callbacks[event_type].append(callback)
        else:
            logger.warning("unknown_ai_event_type", event_type=event_type)

    def unregister_ai_callback(self, event_type: str, callback: Callable) -> None:
        """Unregister a callback for AI system events."""
        if event_type in self.ai_callbacks and callback in self.ai_callbacks[event_type]:
            self.ai_callbacks[event_type].remove(callback)

    async def set_emotion(self, emotion: EmotionState) -> None:
        """Manually set emotion state."""
        await self.handle_emotion_change(emotion)

    async def set_gaze_mode(self, mode: GazeMode) -> None:
        """Manually set gaze mode."""
        self.current_mode = mode
        await self._send_animation_event(f"mode_{mode.value}")

    async def trigger_expression(self, expression: str) -> None:
        """Trigger a specific eye expression."""
        await self._send_animation_event(expression)

    def get_status(self) -> Dict[str, Any]:
        """Get current integration status."""
        return {
            "current_emotion": self.current_emotion.value,
            "current_mode": self.current_mode.value,
            "is_speaking": self.is_speaking,
            "attention_targets": len(self.attention_targets),
            "primary_target": self.primary_target.person_id if self.primary_target else None,
            "last_activity": datetime.fromtimestamp(self.last_activity_time).isoformat(),
            "sleep_timeout": self.sleep_timeout
        }


# ==================== Integration with Orchestrator ====================

class OrchestratorIntegration:
    """
    Helper class to integrate EyesIntegration with ChatterPiOrchestrator.

    Usage in orchestrator.py:
        from ..eyes.integration import OrchestratorIntegration

        # In ChatterPiOrchestrator.__init__:
        self.eyes_integration = OrchestratorIntegration(self)

        # In ChatterPiOrchestrator.initialize:
        await self.eyes_integration.start()

        # In ChatterPiOrchestrator.shutdown:
        await self.eyes_integration.stop()
    """

    def __init__(self, orchestrator):
        """Initialize orchestrator integration."""
        self.orchestrator = orchestrator
        self.eyes = EyesIntegration()
        self._connected = False

    async def start(self) -> None:
        """Start eyes integration and connect to orchestrator."""
        # Initialize eyes system
        await self.eyes.initialize()

        # Connect to orchestrator events
        self._connect_events()
        self._connected = True

        logger.info("eyes_orchestrator_integration_started")

    async def stop(self) -> None:
        """Stop eyes integration and disconnect from orchestrator."""
        if self._connected:
            self._disconnect_events()
            self._connected = False

        await self.eyes.shutdown()
        logger.info("eyes_orchestrator_integration_stopped")

    def _connect_events(self) -> None:
        """Connect eyes integration to orchestrator events."""
        # This would be called in the orchestrator's event handling methods
        # For now, we'll document the integration points:

        # In orchestrator._handle_interaction():
        #   await self.eyes_integration.eyes.handle_conversation_started(participants)

        # In orchestrator._on_audio_received():
        #   await self.eyes_integration.eyes.handle_audio_level(amplitude, phoneme)

        # In orchestrator._on_speech_started():
        #   await self.eyes_integration.eyes.handle_speech_started()

        # In orchestrator._on_speech_stopped():
        #   await self.eyes_integration.eyes.handle_speech_stopped()

        # In orchestrator._update_system_state():
        #   await self.eyes_integration.eyes.handle_scene_update(scene)

        # In orchestrator.interaction_manager.adjust_personality():
        #   emotion = self._personality_to_emotion(personality)
        #   await self.eyes_integration.eyes.handle_emotion_change(emotion)

        pass

    def _disconnect_events(self) -> None:
        """Disconnect eyes integration from orchestrator events."""
        # Clean up event connections
        pass

    def _personality_to_emotion(self, personality_mode) -> EmotionState:
        """Convert personality mode to emotion state."""
        from ..config.settings import PersonalityMode

        mapping = {
            PersonalityMode.FUNNY: EmotionState.PLAYFUL,
            PersonalityMode.SCARY: EmotionState.SPOOKY,
            PersonalityMode.ADAPTIVE: EmotionState.FRIENDLY
        }
        return mapping.get(personality_mode, EmotionState.FRIENDLY)


# ==================== Example Usage ====================

async def example_usage():
    """Example of using the eyes integration."""
    # Create integration
    eyes = EyesIntegration()

    try:
        # Initialize
        await eyes.initialize()

        # Set emotion
        await eyes.set_emotion(EmotionState.EXCITED)

        # Simulate scene update
        scene = SceneContext(
            detected_people=[
                DetectedPerson(
                    position=Position3D(x=0.5, y=0.0, z=2.0),
                    age_estimate=VisitorAge.CHILD,
                    tracking_confidence=0.9
                )
            ]
        )
        await eyes.handle_scene_update(scene)

        # Simulate speech
        await eyes.handle_speech_started()
        for i in range(10):
            amplitude = np.sin(i * 0.5) * 0.5 + 0.5
            await eyes.handle_audio_level(amplitude)
            await asyncio.sleep(0.1)
        await eyes.handle_speech_stopped()

        # Get status
        status = eyes.get_status()
        print(f"Eyes Status: {status}")

        # Let it run for a bit
        await asyncio.sleep(5)

    finally:
        # Shutdown
        await eyes.shutdown()


if __name__ == "__main__":
    # Run example
    asyncio.run(example_usage())