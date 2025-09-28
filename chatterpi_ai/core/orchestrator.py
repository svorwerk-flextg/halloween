"""Main application orchestrator for ChatterPi AI system."""

import asyncio
import time
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
import structlog
from enum import Enum
import random

from ..config.settings import settings, InteractionMode, PersonalityMode
from ..core.models import (
    SystemState, SceneContext, DetectedPerson,
    Conversation, ConversationTurn, InteractionMetrics,
    VisitorAge, CostumeCategory
)
from ..hardware.servo_controller import AsyncServoController, ServoType
from ..vision.detector import VisionSystem
from ..api.openai_client import OpenAIRealtimeClient
from ..audio.manager import AudioManager


logger = structlog.get_logger()


class SystemMode(str, Enum):
    """System operation modes."""
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    ANIMATING = "animating"
    ERROR = "error"


class InteractionManager:
    """Manages interaction logic based on crowd size and context."""

    def __init__(self):
        self.personality_mode = PersonalityMode.ADAPTIVE
        self.last_interaction_time = 0.0
        self.interaction_cooldown = 2.0  # Seconds between interactions
        self.conversation_history: List[str] = []

    def should_interact(self, scene: SceneContext) -> bool:
        """Determine if we should start an interaction."""
        current_time = time.time()

        # Check cooldown
        if current_time - self.last_interaction_time < self.interaction_cooldown:
            return False

        # No people, no interaction
        if scene.total_people == 0:
            return False

        # Always interact with new arrivals
        if self._has_new_arrivals(scene):
            return True

        # Random chance for crowd entertainment
        if scene.interaction_mode == InteractionMode.CROWD:
            return random.random() < 0.3  # 30% chance

        # Motion or proximity triggers
        if scene.motion_detected:
            return True

        # Check if someone is close enough
        if scene.people:
            closest = min(scene.people,
                         key=lambda p: p.distance_meters or float('inf'))
            if closest.distance_meters and closest.distance_meters < 2.0:
                return True

        return False

    def get_interaction_prompt(self, scene: SceneContext) -> str:
        """Generate interaction prompt based on scene context."""
        mode = scene.interaction_mode

        if mode == InteractionMode.INDIVIDUAL:
            return self._get_individual_prompt(scene)
        elif mode == InteractionMode.SMALL_GROUP:
            return self._get_small_group_prompt(scene)
        else:
            return self._get_crowd_prompt(scene)

    def adjust_personality(self, scene: SceneContext) -> PersonalityMode:
        """Adjust personality based on audience."""
        if self.personality_mode != PersonalityMode.ADAPTIVE:
            return self.personality_mode

        # Check for young children
        has_young_children = any(
            p.age_group in [VisitorAge.TODDLER, VisitorAge.CHILD]
            for p in scene.people
        )

        if has_young_children:
            return PersonalityMode.FUNNY
        elif scene.interaction_mode == InteractionMode.CROWD:
            return PersonalityMode.FUNNY
        else:
            # Mix of scary and funny for teens/adults
            return random.choice([PersonalityMode.SCARY, PersonalityMode.FUNNY])

    def _has_new_arrivals(self, scene: SceneContext) -> bool:
        """Check if there are new people in the scene."""
        for person in scene.people:
            time_visible = (datetime.now() - person.first_seen).total_seconds()
            if time_visible < 3.0:  # New arrival within 3 seconds
                return True
        return False

    def _get_individual_prompt(self, scene: SceneContext) -> str:
        """Generate prompt for individual interaction."""
        if not scene.people:
            return "Greet the visitor."

        person = scene.people[0]
        prompt_parts = []

        # Mention costume
        if person.costume_details:
            prompt_parts.append(
                f"Comment on their {person.costume_details} costume."
            )

        # Age-appropriate interaction
        if person.age_group == VisitorAge.TODDLER:
            prompt_parts.append("Be very gentle and friendly.")
        elif person.age_group == VisitorAge.CHILD:
            prompt_parts.append("Be playful and not too scary.")
        elif person.age_group == VisitorAge.TEEN:
            prompt_parts.append("Be cool and slightly spooky.")
        else:
            prompt_parts.append("Be mysteriously spooky.")

        # Add personality
        prompt_parts.append("Make it personal and memorable.")

        return " ".join(prompt_parts)

    def _get_small_group_prompt(self, scene: SceneContext) -> str:
        """Generate prompt for small group interaction."""
        prompt_parts = ["Address the small group."]

        # Mention variety of costumes
        costume_types = set()
        for person in scene.people[:3]:
            if person.costume_category:
                costume_types.add(person.costume_category)

        if costume_types:
            prompt_parts.append(
                f"Notice the variety: {', '.join(c.value for c in costume_types)}."
            )

        prompt_parts.append("Make inclusive jokes that everyone can enjoy.")

        return " ".join(prompt_parts)

    def _get_crowd_prompt(self, scene: SceneContext) -> str:
        """Generate prompt for crowd interaction."""
        prompts = [
            "Tell a spooky joke to entertain the crowd.",
            "Make a general Halloween observation.",
            "Comment on the busy night and all the great costumes.",
            "Share a brief spooky story or fun fact.",
            "Do a theatrical performance for the crowd."
        ]
        return random.choice(prompts)


class ChatterPiOrchestrator:
    """Main orchestrator for the ChatterPi AI system."""

    def __init__(self):
        # Core components
        self.servo_controller = AsyncServoController()
        self.vision_system = VisionSystem()
        self.audio_manager = None  # AudioManager()
        self.openai_client: Optional[OpenAIRealtimeClient] = None
        self.interaction_manager = InteractionManager()

        # System state
        self.system_state = SystemState()
        self.current_mode = SystemMode.IDLE
        self.current_conversation: Optional[Conversation] = None
        self.metrics = InteractionMetrics()

        # Control flags
        self._running = False
        self._main_task: Optional[asyncio.Task] = None
        self._interaction_task: Optional[asyncio.Task] = None

    async def initialize(self) -> None:
        """Initialize all system components."""
        logger.info("initializing_orchestrator")

        try:
            # Initialize hardware
            await self.servo_controller.initialize()
            await self.vision_system.initialize()

            # Initialize audio
            # await self.audio_manager.initialize()

            # Initialize OpenAI client
            self.openai_client = OpenAIRealtimeClient(
                on_audio_received=self._on_audio_received,
                on_text_received=self._on_text_received,
                on_speech_started=self._on_speech_started,
                on_speech_stopped=self._on_speech_stopped
            )

            # Connect to OpenAI
            if settings.openai.api_key:
                await self.openai_client.connect()

            # Start main loop
            self._running = True
            self._main_task = asyncio.create_task(self._main_loop())

            # Initial greeting
            await self._play_startup_animation()

            logger.info("orchestrator_initialized")

        except Exception as e:
            logger.error("orchestrator_init_failed", error=str(e))
            self.current_mode = SystemMode.ERROR
            raise

    async def shutdown(self) -> None:
        """Shutdown all system components."""
        logger.info("shutting_down_orchestrator")

        self._running = False

        # Cancel tasks
        if self._main_task:
            self._main_task.cancel()
            try:
                await self._main_task
            except asyncio.CancelledError:
                pass

        if self._interaction_task:
            self._interaction_task.cancel()
            try:
                await self._interaction_task
            except asyncio.CancelledError:
                pass

        # Cleanup components
        if self.openai_client:
            await self.openai_client.disconnect()

        await self.vision_system.cleanup()
        await self.servo_controller.cleanup()
        # await self.audio_manager.cleanup()

        logger.info("orchestrator_shutdown_complete")

    async def _main_loop(self) -> None:
        """Main control loop."""
        last_metrics_update = time.time()

        while self._running:
            try:
                # Update scene context
                scene = await self.vision_system.update_scene_context()

                # Update system state
                self._update_system_state(scene)

                # Check for interactions
                if self.current_mode == SystemMode.IDLE:
                    if self.interaction_manager.should_interact(scene):
                        # Start interaction in background
                        if not self._interaction_task or self._interaction_task.done():
                            self._interaction_task = asyncio.create_task(
                                self._handle_interaction(scene)
                            )

                # Update metrics periodically
                if time.time() - last_metrics_update > 60:
                    self._update_metrics(scene)
                    last_metrics_update = time.time()

                # Small delay to prevent CPU spinning
                await asyncio.sleep(0.1)

            except Exception as e:
                logger.error("main_loop_error", error=str(e))
                self.current_mode = SystemMode.ERROR
                await asyncio.sleep(1.0)

    async def _handle_interaction(self, scene: SceneContext) -> None:
        """Handle an interaction with visitors."""
        try:
            logger.info("starting_interaction",
                       people_count=scene.total_people,
                       mode=scene.interaction_mode)

            self.current_mode = SystemMode.LISTENING
            self.interaction_manager.last_interaction_time = time.time()

            # Adjust personality
            personality = self.interaction_manager.adjust_personality(scene)
            logger.debug("personality_adjusted", mode=personality)

            # Start conversation
            if self.openai_client:
                self.current_conversation = await self.openai_client.start_conversation(
                    scene_context=scene
                )

                # Get interaction prompt
                prompt = self.interaction_manager.get_interaction_prompt(scene)

                # Send prompt to trigger response
                await self.openai_client.send_text(prompt, scene)
                await self.openai_client.request_response()

                # Wait for response or timeout
                self.current_mode = SystemMode.THINKING
                await asyncio.sleep(1.0)  # Give time for response

                # Handle conversation flow
                conversation_start = time.time()
                max_duration = settings.openai.max_conversation_duration

                while (time.time() - conversation_start < max_duration and
                       self._running):
                    # Check if scene has changed significantly
                    new_scene = self.vision_system.get_current_scene()
                    if new_scene and self._scene_changed_significantly(scene, new_scene):
                        logger.info("scene_changed_during_interaction")
                        break

                    # Continue conversation if needed
                    await asyncio.sleep(0.5)

                    # Check for silence to end conversation
                    if self.current_mode == SystemMode.IDLE:
                        await asyncio.sleep(2.0)  # Brief pause
                        break

            # Update metrics
            self.metrics.total_conversations += 1
            self.metrics.total_visitors += scene.total_people

            # Record costume statistics
            for person in scene.people:
                if person.costume_category:
                    self.metrics.costume_counts[person.costume_category] = \
                        self.metrics.costume_counts.get(person.costume_category, 0) + 1
                if person.age_group:
                    self.metrics.age_group_counts[person.age_group] = \
                        self.metrics.age_group_counts.get(person.age_group, 0) + 1

        except Exception as e:
            logger.error("interaction_error", error=str(e))
            self.metrics.failed_interactions += 1

        finally:
            self.current_mode = SystemMode.IDLE
            self.current_conversation = None

    async def _on_audio_received(self, audio_bytes: bytes) -> None:
        """Handle audio received from OpenAI."""
        self.current_mode = SystemMode.SPEAKING

        # Play audio through speakers
        # if self.audio_manager:
        #     await self.audio_manager.play_audio(audio_bytes)

        # Get jaw movements from OpenAI client
        if self.openai_client:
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
                except asyncio.TimeoutError:
                    break

    async def _on_text_received(self, text: str) -> None:
        """Handle text received from OpenAI."""
        logger.info("ai_response", text=text[:100])

    async def _on_speech_started(self) -> None:
        """Handle speech started event."""
        self.current_mode = SystemMode.LISTENING
        logger.debug("visitor_speech_started")

    async def _on_speech_stopped(self) -> None:
        """Handle speech stopped event."""
        logger.debug("visitor_speech_stopped")
        self.current_mode = SystemMode.THINKING

    def _update_system_state(self, scene: SceneContext) -> None:
        """Update system state with current information."""
        self.system_state.timestamp = datetime.now()
        self.system_state.current_mode = self.current_mode.value
        self.system_state.scene_context = scene
        self.system_state.fps = self.vision_system.get_fps()

        # Update servo positions
        for servo_type in [ServoType.JAW, ServoType.HEAD]:
            state = self.servo_controller.get_state(servo_type)
            if state:
                self.system_state.servo_positions[servo_type.value] = \
                    state.current_angle

        # Update conversation ID
        if self.current_conversation:
            self.system_state.active_conversation = self.current_conversation.id

    def _update_metrics(self, scene: SceneContext) -> None:
        """Update interaction metrics."""
        self.metrics.date = datetime.now()
        self.metrics.avg_fps = self.vision_system.get_fps()

        if self.openai_client:
            self.metrics.total_api_cost = self.openai_client.total_tokens * 0.00001

        # Calculate averages
        if self.metrics.total_conversations > 0:
            self.metrics.avg_conversation_duration = \
                self.metrics.total_duration_seconds / self.metrics.total_conversations

        logger.info("metrics_updated",
                   visitors=self.metrics.total_visitors,
                   conversations=self.metrics.total_conversations,
                   api_cost=self.metrics.total_api_cost)

    def _scene_changed_significantly(
        self,
        old_scene: SceneContext,
        new_scene: SceneContext
    ) -> bool:
        """Check if scene has changed significantly."""
        # Different interaction mode
        if old_scene.interaction_mode != new_scene.interaction_mode:
            return True

        # Significant change in people count
        if abs(old_scene.total_people - new_scene.total_people) > 3:
            return True

        return False

    async def _play_startup_animation(self) -> None:
        """Play startup animation."""
        logger.info("playing_startup_animation")

        # Jaw test
        for _ in range(2):
            await self.servo_controller.set_jaw_position(1.0, speed=0.5)
            await asyncio.sleep(0.5)
            await self.servo_controller.set_jaw_position(0.0, speed=0.5)
            await asyncio.sleep(0.5)

        # Eyes flash if configured
        # Would control eye LEDs here

    async def handle_emergency_stop(self) -> None:
        """Handle emergency stop button press."""
        logger.warning("emergency_stop_activated")

        # Stop all operations
        self._running = False
        self.current_mode = SystemMode.IDLE

        # Stop servos
        await self.servo_controller.emergency_stop()

        # Cancel ongoing conversation
        if self.openai_client:
            await self.openai_client.cancel_response()

        # Turn off outputs
        # Would control GPIO outputs here

    def get_system_state(self) -> SystemState:
        """Get current system state."""
        return self.system_state

    def get_metrics(self) -> InteractionMetrics:
        """Get interaction metrics."""
        return self.metrics