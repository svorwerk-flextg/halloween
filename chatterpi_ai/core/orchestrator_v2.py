"""
ChatterPi Orchestrator V2 - Modernized System Integration
==========================================================

This is the main orchestrator that coordinates all ChatterPi subsystems:
- System Integration (core nervous system)
- Eyes Integration (OLED display animations)
- Hardware Control (servos, sensors)
- OpenAI Realtime API (speech, emotion)
- Vision Systems (face detection, tracking)
- Event Bus (unified communication)

Features:
- Event-driven architecture with unified bus
- Multi-sensor fusion for tracking
- Prioritized attention system
- Natural behavior generation
- Smooth speech-synchronized movements
- System health monitoring
- Graceful error handling and recovery
"""

import asyncio
import time
import signal
import sys
import os
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple, Callable
from datetime import datetime, timedelta
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from enum import Enum, auto
import logging
import json
import numpy as np

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Import subsystems
from .system_integration import (
    SystemIntegrator,
    create_system_integrator,
    BehaviorMode,
    AttentionTarget,
    InteractionZone,
    SystemHealth,
    SystemPriority
)

from ..eyes.integration import (
    EyesIntegration,
    GazeMode,
    EmotionMapper,
    AttentionTarget as EyesAttentionTarget
)

from ..eyes.core.events.bus import (
    EventBus,
    EventBusConfig,
    EventMessage,
    get_event_bus
)

from ..eyes.core.events.messages import (
    EventFactory,
    EventCategory,
    EventPriority
)

from ..hardware.servo_controller import (
    AsyncServoController,
    ServoType,
    MovementCommand
)

from ..vision.detector import VisionSystem
from ..api.openai_client import OpenAIRealtimeClient
from ..audio.manager import AudioManager

from ..config.settings import (
    settings,
    InteractionMode,
    PersonalityMode
)

from ..core.models import (
    SystemState,
    SceneContext,
    DetectedPerson,
    Conversation,
    ConversationTurn,
    InteractionMetrics,
    VisitorAge,
    CostumeCategory,
    EmotionState,
    Position3D,
    TrackingZone
)


# ==================== System States ====================

class OrchestratorState(Enum):
    """High-level orchestrator states."""
    INITIALIZING = auto()
    READY = auto()
    ACTIVE = auto()
    INTERACTING = auto()
    ERROR = auto()
    SHUTTING_DOWN = auto()
    EMERGENCY_STOP = auto()


class ConversationState(Enum):
    """Conversation states."""
    IDLE = auto()
    LISTENING = auto()
    THINKING = auto()
    SPEAKING = auto()
    WAITING = auto()


@dataclass
class OrchestratorMetrics:
    """Metrics for system performance and usage."""
    startup_time: float = 0.0
    uptime: float = 0.0
    total_interactions: int = 0
    successful_interactions: int = 0
    failed_interactions: int = 0
    total_visitors: int = 0
    unique_visitors: int = 0
    children_detected: int = 0
    costumes_detected: int = 0
    api_calls: int = 0
    api_cost: float = 0.0
    avg_response_time: float = 0.0
    avg_fps: float = 0.0
    memory_usage_mb: float = 0.0
    cpu_usage_percent: float = 0.0
    last_update: datetime = field(default_factory=datetime.now)


# ==================== Main Orchestrator ====================

class ChatterPiOrchestratorV2:
    """
    Modernized ChatterPi Orchestrator with unified system integration.

    This orchestrator coordinates all subsystems through an event-driven
    architecture, providing smooth real-time interaction with visitors.
    """

    def __init__(self):
        """Initialize the orchestrator."""
        # Core components
        self.system_integrator: Optional[SystemIntegrator] = None
        self.eyes_integration: Optional[EyesIntegration] = None
        self.vision_system: Optional[VisionSystem] = None
        self.openai_client: Optional[OpenAIRealtimeClient] = None
        self.audio_manager: Optional[AudioManager] = None
        self.servo_controller: Optional[AsyncServoController] = None
        self.event_bus: Optional[EventBus] = None

        # State management
        self.state = OrchestratorState.INITIALIZING
        self.conversation_state = ConversationState.IDLE
        self.current_emotion = EmotionState.FRIENDLY
        self.current_personality = PersonalityMode.ADAPTIVE

        # Conversation tracking
        self.current_conversation: Optional[Conversation] = None
        self.conversation_participants: List[str] = []
        self.last_interaction_time = 0.0
        self.interaction_cooldown = 2.0  # seconds

        # Scene tracking
        self.current_scene: Optional[SceneContext] = None
        self.tracked_visitors: Dict[str, DetectedPerson] = {}

        # Metrics
        self.metrics = OrchestratorMetrics()
        self.metrics.startup_time = time.time()

        # Control flags
        self._running = False
        self._emergency_stop = False

        # Background tasks
        self._tasks: Dict[str, asyncio.Task] = {}

        # Configuration
        self.config = self._load_configuration()

        logger.info("ChatterPi Orchestrator V2 initialized")

    def _load_configuration(self) -> Dict[str, Any]:
        """Load orchestrator configuration."""
        config = {
            'enable_eyes': True,
            'enable_vision': True,
            'enable_audio': True,
            'enable_openai': True,
            'enable_servos': True,
            'child_safety_mode': True,
            'crowd_mode_threshold': 5,
            'sleep_timeout': 300.0,  # 5 minutes
            'interaction_timeout': 60.0,  # 1 minute max interaction
            'debug_mode': settings.debug,
            'log_metrics': True,
            'metrics_interval': 60.0  # 1 minute
        }

        # Load from file if exists
        config_file = Path(__file__).parent.parent / 'config' / 'orchestrator.json'
        if config_file.exists():
            try:
                with open(config_file) as f:
                    config.update(json.load(f))
            except Exception as e:
                logger.warning(f"Could not load config file: {e}")

        return config

    # ==================== Initialization ====================

    async def initialize(self) -> None:
        """Initialize all subsystems and start the orchestrator."""
        logger.info("Starting ChatterPi Orchestrator V2 initialization...")

        try:
            # Initialize event bus first
            await self._initialize_event_bus()

            # Initialize hardware
            await self._initialize_hardware()

            # Initialize vision system
            await self._initialize_vision()

            # Initialize eyes integration
            await self._initialize_eyes()

            # Initialize audio
            await self._initialize_audio()

            # Initialize OpenAI client
            await self._initialize_openai()

            # Initialize system integrator (ties everything together)
            await self._initialize_system_integrator()

            # Register event handlers
            await self._register_event_handlers()

            # Start background tasks
            await self._start_background_tasks()

            # Play startup sequence
            await self._play_startup_sequence()

            # Update state
            self.state = OrchestratorState.READY
            self._running = True

            logger.info("ChatterPi Orchestrator V2 initialization complete!")

        except Exception as e:
            logger.error(f"Failed to initialize orchestrator: {e}")
            self.state = OrchestratorState.ERROR
            raise

    async def _initialize_event_bus(self) -> None:
        """Initialize the unified event bus."""
        logger.info("Initializing event bus...")

        config = EventBusConfig(
            queue_size=1000,
            enable_persistence=False,
            enable_metrics=True
        )

        self.event_bus = get_event_bus(config)
        await self.event_bus.start()

        logger.info("Event bus initialized")

    async def _initialize_hardware(self) -> None:
        """Initialize hardware interfaces."""
        if not self.config['enable_servos']:
            logger.info("Servo control disabled")
            return

        logger.info("Initializing hardware...")

        self.servo_controller = AsyncServoController()
        await self.servo_controller.initialize()

        # Test servos
        await self.servo_controller.center_all()

        logger.info("Hardware initialized")

    async def _initialize_vision(self) -> None:
        """Initialize vision system."""
        if not self.config['enable_vision']:
            logger.info("Vision system disabled")
            return

        logger.info("Initializing vision system...")

        self.vision_system = VisionSystem()
        await self.vision_system.initialize()

        logger.info("Vision system initialized")

    async def _initialize_eyes(self) -> None:
        """Initialize eyes integration."""
        if not self.config['enable_eyes']:
            logger.info("Eyes integration disabled")
            return

        logger.info("Initializing eyes integration...")

        self.eyes_integration = EyesIntegration()
        await self.eyes_integration.initialize()

        # Set initial emotion
        await self.eyes_integration.set_emotion(self.current_emotion)

        logger.info("Eyes integration initialized")

    async def _initialize_audio(self) -> None:
        """Initialize audio system."""
        if not self.config['enable_audio']:
            logger.info("Audio system disabled")
            return

        logger.info("Initializing audio system...")

        # Audio manager would be initialized here
        # self.audio_manager = AudioManager()
        # await self.audio_manager.initialize()

        logger.info("Audio system initialized (placeholder)")

    async def _initialize_openai(self) -> None:
        """Initialize OpenAI Realtime API client."""
        if not self.config['enable_openai'] or not settings.openai.api_key:
            logger.info("OpenAI client disabled or no API key")
            return

        logger.info("Initializing OpenAI client...")

        self.openai_client = OpenAIRealtimeClient(
            on_audio_received=self._on_audio_received,
            on_text_received=self._on_text_received,
            on_speech_started=self._on_speech_started,
            on_speech_stopped=self._on_speech_stopped
        )

        await self.openai_client.connect()

        logger.info("OpenAI client initialized")

    async def _initialize_system_integrator(self) -> None:
        """Initialize the system integrator."""
        logger.info("Initializing system integrator...")

        self.system_integrator = SystemIntegrator()

        # Pass in already initialized components
        await self.system_integrator.initialize(
            servo_controller=self.servo_controller,
            event_bus_config=None  # Use existing bus
        )

        logger.info("System integrator initialized")

    # ==================== Event Handlers ====================

    async def _register_event_handlers(self) -> None:
        """Register handlers for system events."""
        logger.info("Registering event handlers...")

        # Vision events
        self.event_bus.subscribe(
            self._handle_face_detected,
            event_type="face_detected"
        )
        self.event_bus.subscribe(
            self._handle_motion_detected,
            event_type="motion_detected"
        )
        self.event_bus.subscribe(
            self._handle_child_detected,
            event_type="child_detected"
        )
        self.event_bus.subscribe(
            self._handle_costume_detected,
            event_type="costume_detected"
        )

        # System events
        self.event_bus.subscribe(
            self._handle_emergency_stop,
            event_type="emergency_stop"
        )
        self.event_bus.subscribe(
            self._handle_system_health,
            event_type="system_health"
        )

        # AI events
        self.event_bus.subscribe(
            self._handle_emotion_change,
            event_type="emotion_change"
        )

        logger.info("Event handlers registered")

    async def _handle_face_detected(self, event: EventMessage) -> None:
        """Handle face detection event."""
        data = event.data
        person_id = data.get('person_id')
        position = data.get('position')

        logger.debug(f"Face detected: {person_id} at {position}")

        # Update tracked visitors
        if person_id not in self.tracked_visitors:
            self.metrics.total_visitors += 1
            self.metrics.unique_visitors = len(self.tracked_visitors) + 1

        # Update scene context
        await self._update_scene_context()

    async def _handle_motion_detected(self, event: EventMessage) -> None:
        """Handle motion detection event."""
        logger.debug("Motion detected")

        # Wake up if sleeping
        if self.eyes_integration and self.eyes_integration.current_mode == GazeMode.SLEEPING:
            await self.eyes_integration.handle_wake_word_detected()

    async def _handle_child_detected(self, event: EventMessage) -> None:
        """Handle child detection event (high priority)."""
        logger.info("Child detected - activating child-safe mode")

        self.metrics.children_detected += 1

        # Switch to friendly personality
        self.current_personality = PersonalityMode.FUNNY
        self.current_emotion = EmotionState.FRIENDLY

        if self.eyes_integration:
            await self.eyes_integration.set_emotion(EmotionState.FRIENDLY)

        # Adjust interaction style
        if self.config['child_safety_mode']:
            # Ensure gentle movements
            if self.servo_controller:
                await self.servo_controller.set_speed_limit(0.5)  # Slower movements

    async def _handle_costume_detected(self, event: EventMessage) -> None:
        """Handle costume detection event."""
        data = event.data
        costume_type = data.get('costume_type')

        logger.info(f"Costume detected: {costume_type}")
        self.metrics.costumes_detected += 1

        # Could trigger costume-specific interactions

    async def _handle_emergency_stop(self, event: EventMessage) -> None:
        """Handle emergency stop event."""
        logger.warning("EMERGENCY STOP TRIGGERED")

        self._emergency_stop = True
        self.state = OrchestratorState.EMERGENCY_STOP

        # Stop all operations
        await self._execute_emergency_stop()

    async def _handle_system_health(self, event: EventMessage) -> None:
        """Handle system health update."""
        health = event.data.get('health', {})

        # Update metrics
        self.metrics.cpu_usage_percent = health.get('cpu_usage', 0.0)
        self.metrics.memory_usage_mb = health.get('memory_usage', 0.0)
        self.metrics.avg_fps = health.get('fps_vision', 0.0)

    async def _handle_emotion_change(self, event: EventMessage) -> None:
        """Handle emotion change event."""
        new_emotion = EmotionState(event.data.get('emotion'))

        if new_emotion != self.current_emotion:
            self.current_emotion = new_emotion

            # Update eyes
            if self.eyes_integration:
                await self.eyes_integration.handle_emotion_change(new_emotion)

    # ==================== OpenAI Event Handlers ====================

    async def _on_audio_received(self, audio_bytes: bytes) -> None:
        """Handle audio received from OpenAI."""
        self.conversation_state = ConversationState.SPEAKING

        # Play audio through speakers
        if self.audio_manager:
            await self.audio_manager.play_audio(audio_bytes)

        # Get jaw movements from OpenAI client
        if self.openai_client and self.servo_controller:
            while not self.openai_client.phoneme_queue.empty():
                try:
                    movement = await asyncio.wait_for(
                        self.openai_client.phoneme_queue.get(),
                        timeout=0.01
                    )
                    await self.servo_controller.set_jaw_position(
                        movement.position,
                        speed=2.0
                    )

                    # Also update eyes for speech sync
                    if self.eyes_integration:
                        await self.eyes_integration.handle_audio_level(
                            movement.position,
                            movement.phoneme if hasattr(movement, 'phoneme') else None
                        )
                except asyncio.TimeoutError:
                    break

    async def _on_text_received(self, text: str) -> None:
        """Handle text received from OpenAI."""
        logger.info(f"AI response: {text[:100]}...")

        # Could analyze text for emotion/intent
        # and adjust personality accordingly

    async def _on_speech_started(self) -> None:
        """Handle visitor speech started."""
        self.conversation_state = ConversationState.LISTENING
        logger.debug("Visitor speaking")

        if self.eyes_integration:
            await self.eyes_integration.handle_speech_started()

    async def _on_speech_stopped(self) -> None:
        """Handle visitor speech stopped."""
        self.conversation_state = ConversationState.THINKING
        logger.debug("Visitor stopped speaking")

        if self.eyes_integration:
            await self.eyes_integration.handle_speech_stopped()

    # ==================== Main Control Loop ====================

    async def _start_background_tasks(self) -> None:
        """Start all background tasks."""
        self._tasks['main_loop'] = asyncio.create_task(self._main_control_loop())
        self._tasks['scene_update'] = asyncio.create_task(self._scene_update_loop())
        self._tasks['interaction'] = asyncio.create_task(self._interaction_loop())
        self._tasks['metrics'] = asyncio.create_task(self._metrics_loop())
        self._tasks['health_monitor'] = asyncio.create_task(self._health_monitor_loop())

    async def _main_control_loop(self) -> None:
        """Main control loop coordinating all systems."""
        logger.info("Main control loop started")

        while self._running:
            try:
                # Check emergency stop
                if self._emergency_stop:
                    await asyncio.sleep(0.1)
                    continue

                # Update system state
                if self.state == OrchestratorState.READY:
                    # Check for interaction opportunities
                    if await self._should_interact():
                        self.state = OrchestratorState.INTERACTING
                        asyncio.create_task(self._handle_interaction())

                # Small delay to prevent CPU spinning
                await asyncio.sleep(0.05)

            except Exception as e:
                logger.error(f"Error in main control loop: {e}")
                await asyncio.sleep(1.0)

    async def _scene_update_loop(self) -> None:
        """Update scene context from vision system."""
        while self._running:
            try:
                if self.vision_system:
                    # Get scene update
                    scene = await self.vision_system.update_scene_context()
                    self.current_scene = scene

                    # Update eyes with scene
                    if self.eyes_integration:
                        await self.eyes_integration.handle_scene_update(scene)

                    # Publish scene event
                    await self.event_bus.publish(
                        "scene_updated",
                        data={'scene': scene.__dict__ if scene else None}
                    )

                await asyncio.sleep(0.1)  # 10Hz update rate

            except Exception as e:
                logger.error(f"Error in scene update loop: {e}")
                await asyncio.sleep(1.0)

    async def _interaction_loop(self) -> None:
        """Monitor and manage interactions."""
        while self._running:
            try:
                # Check interaction timeout
                if (self.current_conversation and
                    time.time() - self.last_interaction_time > self.config['interaction_timeout']):
                    logger.info("Interaction timeout - ending conversation")
                    await self._end_conversation()

                await asyncio.sleep(1.0)

            except Exception as e:
                logger.error(f"Error in interaction loop: {e}")
                await asyncio.sleep(1.0)

    async def _metrics_loop(self) -> None:
        """Update and log metrics."""
        while self._running:
            try:
                await asyncio.sleep(self.config['metrics_interval'])

                # Update metrics
                self.metrics.uptime = time.time() - self.metrics.startup_time
                self.metrics.last_update = datetime.now()

                if self.openai_client:
                    self.metrics.api_calls = self.openai_client.total_calls
                    self.metrics.api_cost = self.openai_client.total_tokens * 0.00001

                # Log metrics if enabled
                if self.config['log_metrics']:
                    logger.info(f"Metrics: {self.metrics}")

                # Publish metrics event
                await self.event_bus.publish(
                    "metrics_updated",
                    data={'metrics': self.metrics.__dict__}
                )

            except Exception as e:
                logger.error(f"Error in metrics loop: {e}")

    async def _health_monitor_loop(self) -> None:
        """Monitor system health."""
        while self._running:
            try:
                await asyncio.sleep(5.0)  # Check every 5 seconds

                # Get health from system integrator
                if self.system_integrator:
                    health = self.system_integrator.get_system_health()

                    # Check for issues
                    if health.cpu_usage > 90:
                        logger.warning(f"High CPU usage: {health.cpu_usage}%")

                    if health.memory_usage > 90:
                        logger.warning(f"High memory usage: {health.memory_usage}%")

                    if health.fps_vision < 10:
                        logger.warning(f"Low vision FPS: {health.fps_vision}")

            except Exception as e:
                logger.error(f"Error in health monitor: {e}")

    # ==================== Interaction Management ====================

    async def _should_interact(self) -> bool:
        """Determine if we should start an interaction."""
        # Check cooldown
        if time.time() - self.last_interaction_time < self.interaction_cooldown:
            return False

        # Check if already interacting
        if self.state == OrchestratorState.INTERACTING:
            return False

        # Check scene
        if not self.current_scene or self.current_scene.crowd_size == 0:
            return False

        # Check for new arrivals or close proximity
        for person in self.current_scene.detected_people:
            if person.tracking_zone == TrackingZone.INNER:
                return True

            # New arrival
            if person.id not in self.tracked_visitors:
                return True

        # Random chance for crowd entertainment
        if self.current_scene.crowd_size >= self.config['crowd_mode_threshold']:
            if np.random.random() < 0.3:  # 30% chance
                return True

        return False

    async def _handle_interaction(self) -> None:
        """Handle an interaction with visitors."""
        try:
            logger.info(f"Starting interaction with {self.current_scene.crowd_size} people")

            self.last_interaction_time = time.time()
            self.metrics.total_interactions += 1

            # Start conversation
            if self.openai_client and self.current_scene:
                self.current_conversation = await self.openai_client.start_conversation(
                    scene_context=self.current_scene
                )

                # Get interaction prompt based on scene
                prompt = self._generate_interaction_prompt()

                # Send to OpenAI
                await self.openai_client.send_text(prompt, self.current_scene)
                await self.openai_client.request_response()

                # Notify eyes of conversation
                if self.eyes_integration:
                    participants = [p.id for p in self.current_scene.detected_people]
                    await self.eyes_integration.handle_conversation_started(participants)

                # Update behavior mode
                if self.system_integrator:
                    if self.current_scene.crowd_size == 1:
                        await self.system_integrator.trigger_behavior(BehaviorMode.INDIVIDUAL)
                    elif self.current_scene.crowd_size <= 4:
                        await self.system_integrator.trigger_behavior(BehaviorMode.SMALL_GROUP)
                    else:
                        await self.system_integrator.trigger_behavior(BehaviorMode.CROWD)

                # Wait for interaction to complete
                await self._wait_for_interaction_end()

                self.metrics.successful_interactions += 1

            else:
                # Fallback to simple animation
                await self._play_simple_interaction()

        except Exception as e:
            logger.error(f"Error handling interaction: {e}")
            self.metrics.failed_interactions += 1

        finally:
            await self._end_conversation()
            self.state = OrchestratorState.READY

    async def _wait_for_interaction_end(self) -> None:
        """Wait for interaction to naturally end."""
        start_time = time.time()
        max_duration = self.config['interaction_timeout']

        while time.time() - start_time < max_duration:
            # Check if conversation ended
            if self.conversation_state == ConversationState.IDLE:
                await asyncio.sleep(2.0)  # Brief pause
                break

            # Check if scene changed significantly
            if self._scene_changed_significantly():
                logger.info("Scene changed significantly - ending interaction")
                break

            await asyncio.sleep(0.5)

    def _scene_changed_significantly(self) -> bool:
        """Check if scene has changed significantly."""
        # Would implement logic to detect significant scene changes
        return False

    async def _end_conversation(self) -> None:
        """End current conversation."""
        if self.current_conversation:
            logger.info("Ending conversation")

            # Cancel OpenAI response if active
            if self.openai_client:
                await self.openai_client.cancel_response()

            # Notify eyes
            if self.eyes_integration:
                await self.eyes_integration.handle_conversation_ended()

            # Return to idle behavior
            if self.system_integrator:
                await self.system_integrator.trigger_behavior(BehaviorMode.IDLE)

            self.current_conversation = None
            self.conversation_state = ConversationState.IDLE

    def _generate_interaction_prompt(self) -> str:
        """Generate interaction prompt based on scene."""
        if not self.current_scene:
            return "Greet the visitors."

        prompts = []

        # Check for children
        has_children = any(p.is_child() for p in self.current_scene.detected_people)
        if has_children:
            prompts.append("Be very friendly and not scary. ")

        # Check for costumes
        costumes = [p.costume_category for p in self.current_scene.detected_people
                   if p.costume_category]
        if costumes:
            prompts.append(f"Comment on the {', '.join(c.value for c in costumes[:2])} costumes. ")

        # Crowd size
        if self.current_scene.crowd_size == 1:
            prompts.append("Have a personal conversation. ")
        elif self.current_scene.crowd_size <= 4:
            prompts.append("Address the small group. ")
        else:
            prompts.append("Entertain the crowd. ")

        # Personality
        if self.current_personality == PersonalityMode.FUNNY:
            prompts.append("Be funny and playful. ")
        elif self.current_personality == PersonalityMode.SCARY:
            prompts.append("Be mysteriously spooky. ")

        return "".join(prompts) if prompts else "Greet the visitors."

    async def _play_simple_interaction(self) -> None:
        """Play simple interaction without OpenAI."""
        # Simple head movements and eye animations
        if self.servo_controller:
            await self.servo_controller.nod_yes()
            await asyncio.sleep(1.0)
            await self.servo_controller.look_left()
            await asyncio.sleep(0.5)
            await self.servo_controller.look_right()
            await asyncio.sleep(0.5)
            await self.servo_controller.center_all()

        if self.eyes_integration:
            await self.eyes_integration.trigger_expression("playful_bounce")

    # ==================== System Control ====================

    async def _update_scene_context(self) -> None:
        """Update scene context from tracked visitors."""
        # This would be called when visitors are detected/updated
        pass

    async def _play_startup_sequence(self) -> None:
        """Play startup animation sequence."""
        logger.info("Playing startup sequence")

        # Test servos
        if self.servo_controller:
            # Jaw test
            for _ in range(2):
                await self.servo_controller.set_jaw_position(1.0, speed=0.5)
                await asyncio.sleep(0.5)
                await self.servo_controller.set_jaw_position(0.0, speed=0.5)
                await asyncio.sleep(0.5)

            # Head movement test
            await self.servo_controller.look_left()
            await asyncio.sleep(0.5)
            await self.servo_controller.look_right()
            await asyncio.sleep(0.5)
            await self.servo_controller.center_all()

        # Eyes animation is handled by eyes integration startup

        logger.info("Startup sequence complete")

    async def _execute_emergency_stop(self) -> None:
        """Execute emergency stop procedure."""
        logger.warning("Executing emergency stop")

        try:
            # Stop all movements
            if self.servo_controller:
                await self.servo_controller.emergency_stop()

            # Cancel conversations
            if self.openai_client:
                await self.openai_client.cancel_response()

            # Stop system integrator
            if self.system_integrator:
                await self.system_integrator._execute_emergency_stop()

            # Set eyes to closed
            if self.eyes_integration:
                await self.eyes_integration._send_animation_event("eyes_closed")

            # Clear state
            self.current_conversation = None
            self.conversation_state = ConversationState.IDLE

            logger.info("Emergency stop complete")

        except Exception as e:
            logger.error(f"Error during emergency stop: {e}")

    # ==================== Shutdown ====================

    async def shutdown(self) -> None:
        """Gracefully shutdown the orchestrator."""
        logger.info("Starting orchestrator shutdown...")

        self.state = OrchestratorState.SHUTTING_DOWN
        self._running = False

        # Cancel all tasks
        for name, task in self._tasks.items():
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                logger.debug(f"Task {name} cancelled")

        # Shutdown subsystems in reverse order
        if self.system_integrator:
            await self.system_integrator.shutdown()

        if self.openai_client:
            await self.openai_client.disconnect()

        if self.audio_manager:
            pass  # await self.audio_manager.cleanup()

        if self.eyes_integration:
            await self.eyes_integration.shutdown()

        if self.vision_system:
            await self.vision_system.cleanup()

        if self.servo_controller:
            await self.servo_controller.cleanup()

        if self.event_bus:
            await self.event_bus.stop()

        # Log final metrics
        logger.info(f"Final metrics: {self.metrics}")

        logger.info("Orchestrator shutdown complete")

    # ==================== Public Interface ====================

    def get_status(self) -> Dict[str, Any]:
        """Get current orchestrator status."""
        status = {
            'state': self.state.name,
            'conversation_state': self.conversation_state.name,
            'emotion': self.current_emotion.value,
            'personality': self.current_personality.value,
            'uptime': time.time() - self.metrics.startup_time,
            'visitors': self.metrics.total_visitors,
            'interactions': self.metrics.total_interactions,
            'current_scene': {
                'crowd_size': self.current_scene.crowd_size if self.current_scene else 0,
                'has_children': any(p.is_child() for p in self.current_scene.detected_people)
                                if self.current_scene else False
            },
            'subsystems': {
                'vision': self.vision_system is not None,
                'eyes': self.eyes_integration is not None,
                'openai': self.openai_client is not None,
                'servos': self.servo_controller is not None,
                'audio': self.audio_manager is not None
            }
        }

        # Add system integrator status
        if self.system_integrator:
            status['attention'] = self.system_integrator.get_attention_state()
            status['health'] = self.system_integrator.get_system_health().__dict__

        # Add eyes status
        if self.eyes_integration:
            status['eyes'] = self.eyes_integration.get_status()

        return status

    async def trigger_interaction(self, prompt: Optional[str] = None) -> None:
        """Manually trigger an interaction."""
        if prompt and self.openai_client:
            await self.openai_client.send_text(prompt, self.current_scene)
            await self.openai_client.request_response()
        else:
            await self._handle_interaction()

    async def set_emotion(self, emotion: EmotionState) -> None:
        """Set the current emotion."""
        self.current_emotion = emotion

        if self.eyes_integration:
            await self.eyes_integration.set_emotion(emotion)

        await self.event_bus.publish(
            "emotion_changed",
            data={'emotion': emotion.value}
        )

    async def set_personality(self, personality: PersonalityMode) -> None:
        """Set the current personality mode."""
        self.current_personality = personality

        # Map personality to emotion
        emotion_map = {
            PersonalityMode.FUNNY: EmotionState.PLAYFUL,
            PersonalityMode.SCARY: EmotionState.SPOOKY,
            PersonalityMode.ADAPTIVE: EmotionState.FRIENDLY
        }

        await self.set_emotion(emotion_map.get(personality, EmotionState.FRIENDLY))


# ==================== Context Manager ====================

@asynccontextmanager
async def create_orchestrator():
    """Context manager for orchestrator lifecycle."""
    orchestrator = ChatterPiOrchestratorV2()

    try:
        await orchestrator.initialize()
        yield orchestrator
    finally:
        await orchestrator.shutdown()


# ==================== Main Entry Point ====================

async def main():
    """Main entry point for the orchestrator."""
    # Setup signal handlers
    def signal_handler(sig, frame):
        logger.info("Interrupt received, shutting down...")
        asyncio.create_task(shutdown_handler())

    async def shutdown_handler():
        if orchestrator:
            await orchestrator.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    # Run orchestrator
    orchestrator = None
    try:
        async with create_orchestrator() as orchestrator:
            logger.info("=" * 60)
            logger.info("ChatterPi Orchestrator V2 Running")
            logger.info("Press Ctrl+C to shutdown")
            logger.info("=" * 60)

            # Keep running
            while True:
                # Get and log status periodically
                status = orchestrator.get_status()
                logger.info(f"Status: State={status['state']}, "
                          f"Visitors={status['visitors']}, "
                          f"Interactions={status['interactions']}")

                await asyncio.sleep(30)  # Status every 30 seconds

    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received")
    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=True)
    finally:
        if orchestrator:
            await orchestrator.shutdown()


if __name__ == "__main__":
    # Run the orchestrator
    asyncio.run(main())