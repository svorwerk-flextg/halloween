#!/usr/bin/env python3
"""
Example usage of the ProceduralAnimator in a real application context.

This demonstrates how to integrate the animation system with:
- Event bus for communication
- State machine for behavior control
- External inputs (sensors, audio, etc.)
- Rendering pipeline
"""

import asyncio
import logging
import math
import random
from typing import Optional, Dict, Any

from procedural import (
    ProceduralAnimator,
    EmotionState,
    GazeMode,
    AnimationParameters
)
from state_machine import (
    StateMachine,
    SimpleState,
    CompositeState,
    StateContext,
    Transition,
    StateType
)

# Import from parent modules
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.events.bus import get_event_bus, EventBusConfig
from core.events.messages import EventCategory, EventPriority, EventMessage
from core.events.handlers import FunctionEventHandler

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class RobotEyeController:
    """
    Main controller for the robot eye animation system.

    Integrates procedural animation with state management,
    event handling, and external inputs.
    """

    def __init__(self):
        """Initialize the robot eye controller."""
        self.animator = ProceduralAnimator(
            name="robot_eyes",
            target_fps=60,
            enable_microexpressions=True
        )

        self.state_machine = self._create_state_machine()
        self.event_bus = get_event_bus(EventBusConfig(enable_metrics=True))

        # External state
        self.face_detected = False
        self.face_position = (0, 0)
        self.audio_level = 0.0
        self.is_listening = False
        self.ambient_light = 0.5

        # Register event handlers
        self._register_event_handlers()

        logger.info("RobotEyeController initialized")

    def _create_state_machine(self) -> StateMachine:
        """Create the behavior state machine."""
        sm = StateMachine("robot_behavior")

        # Create composite state for main behavior
        main_state = CompositeState("main", StateType.COMPOSITE)

        # Idle behaviors
        idle_state = IdleState("idle")
        scanning_state = ScanningState("scanning")
        sleeping_state = SleepingState("sleeping")

        # Interactive behaviors
        attentive_state = AttentiveState("attentive")
        speaking_state = SpeakingState("speaking")
        listening_state = ListeningState("listening")
        thinking_state = ThinkingState("thinking")

        # Emotional states
        happy_state = EmotionalState("happy", EmotionState.HAPPY)
        sad_state = EmotionalState("sad", EmotionState.SAD)
        surprised_state = EmotionalState("surprised", EmotionState.SURPRISED)

        # Add states to composite
        main_state.add_state(idle_state, initial=True)
        main_state.add_state(scanning_state)
        main_state.add_state(sleeping_state)
        main_state.add_state(attentive_state)
        main_state.add_state(speaking_state)
        main_state.add_state(listening_state)
        main_state.add_state(thinking_state)
        main_state.add_state(happy_state)
        main_state.add_state(sad_state)
        main_state.add_state(surprised_state)

        # Define transitions
        # From idle
        main_state.add_transition(Transition("idle", "scanning", "start_scan"))
        main_state.add_transition(Transition("idle", "attentive", "face_detected"))
        main_state.add_transition(Transition("idle", "sleeping", "go_sleep"))
        main_state.add_transition(Transition("idle", "listening", "start_listening"))

        # From scanning
        main_state.add_transition(Transition("scanning", "idle", "stop_scan"))
        main_state.add_transition(Transition("scanning", "attentive", "face_detected"))

        # From attentive
        main_state.add_transition(Transition("attentive", "idle", "face_lost"))
        main_state.add_transition(Transition("attentive", "speaking", "start_speaking"))
        main_state.add_transition(Transition("attentive", "listening", "start_listening"))
        main_state.add_transition(Transition("attentive", "happy", "express_happy"))
        main_state.add_transition(Transition("attentive", "sad", "express_sad"))
        main_state.add_transition(Transition("attentive", "surprised", "express_surprised"))

        # From speaking
        main_state.add_transition(Transition("speaking", "attentive", "stop_speaking"))
        main_state.add_transition(Transition("speaking", "thinking", "pause_to_think"))

        # From listening
        main_state.add_transition(Transition("listening", "attentive", "stop_listening"))
        main_state.add_transition(Transition("listening", "thinking", "process_input"))

        # From thinking
        main_state.add_transition(Transition("thinking", "speaking", "start_speaking"))
        main_state.add_transition(Transition("thinking", "attentive", "done_thinking"))

        # From emotional states back to attentive
        main_state.add_transition(Transition("happy", "attentive", "reset_emotion"))
        main_state.add_transition(Transition("sad", "attentive", "reset_emotion"))
        main_state.add_transition(Transition("surprised", "attentive", "reset_emotion"))

        # From sleeping
        main_state.add_transition(Transition("sleeping", "idle", "wake_up"))

        # Add main state to state machine
        sm.add_state(main_state, initial=True)

        return sm

    def _register_event_handlers(self):
        """Register event handlers for external inputs."""

        # Face detection handler
        async def handle_face_detection(event: EventMessage):
            data = event.data
            if data.get('detected'):
                self.face_detected = True
                self.face_position = (
                    data.get('x', 0),
                    data.get('y', 0)
                )
                await self.state_machine.send_event("face_detected")

                # Update gaze to look at face
                self.animator.set_gaze_target(
                    self.face_position[0],
                    self.face_position[1]
                )
            else:
                self.face_detected = False
                await self.state_machine.send_event("face_lost")

        # Audio level handler
        async def handle_audio_level(event: EventMessage):
            self.audio_level = event.data.get('level', 0)

            if self.state_machine.get_current_state() == "main.speaking":
                self.animator.set_speech_state(
                    True,
                    amplitude=self.audio_level,
                    phoneme=event.data.get('phoneme')
                )

        # Command handler
        async def handle_command(event: EventMessage):
            command = event.data.get('command')

            if command == 'sleep':
                await self.state_machine.send_event("go_sleep")
            elif command == 'wake':
                await self.state_machine.send_event("wake_up")
            elif command == 'scan':
                await self.state_machine.send_event("start_scan")
            elif command == 'listen':
                await self.state_machine.send_event("start_listening")
            elif command == 'speak':
                await self.state_machine.send_event("start_speaking")
            elif command.startswith('emotion_'):
                emotion = command.replace('emotion_', '')
                await self.state_machine.send_event(f"express_{emotion}")

        # Ambient light handler
        async def handle_light_sensor(event: EventMessage):
            self.ambient_light = event.data.get('level', 0.5)

            # Adjust pupil dilation based on light
            left, right = self.animator.get_current_parameters()

            # Inverse relationship: bright light = small pupils
            target_dilation = 0.8 - (self.ambient_light * 0.5)
            target_dilation = max(0.2, min(0.8, target_dilation))

            left.pupil_dilation = target_dilation
            right.pupil_dilation = target_dilation

        # Register handlers
        self.event_bus.subscribe(
            FunctionEventHandler(handle_face_detection),
            event_type="sensor.face_detection"
        )
        self.event_bus.subscribe(
            FunctionEventHandler(handle_audio_level),
            event_type="audio.level"
        )
        self.event_bus.subscribe(
            FunctionEventHandler(handle_command),
            event_type="control.command"
        )
        self.event_bus.subscribe(
            FunctionEventHandler(handle_light_sensor),
            event_type="sensor.ambient_light"
        )

    async def start(self):
        """Start the eye controller."""
        # Start event bus
        await self.event_bus.start()

        # Start animator
        await self.animator.start()

        # Connect animator to state machine
        self.animator.set_state_machine(self.state_machine)
        self.state_machine.context.set('animator', self.animator)
        self.state_machine.context.set('controller', self)

        # Start state machine
        await self.state_machine.start()

        logger.info("RobotEyeController started")

    async def stop(self):
        """Stop the eye controller."""
        await self.state_machine.stop()
        await self.animator.stop()
        await self.event_bus.stop()

        logger.info("RobotEyeController stopped")

    async def update(self):
        """Update loop for continuous behaviors."""
        while True:
            try:
                # Get current state
                current_state = self.state_machine.get_current_state()

                # State-specific continuous updates
                if current_state == "main.scanning":
                    # Generate scanning pattern
                    t = asyncio.get_event_loop().time()
                    x = math.sin(t * 0.5) * 0.7
                    y = math.cos(t * 0.3) * 0.3
                    self.animator.set_pursuit_target(x, y)

                elif current_state == "main.thinking":
                    # Look up while thinking
                    self.animator.set_gaze_target(
                        random.gauss(0, 0.1),
                        0.5 + random.gauss(0, 0.05)
                    )

                # Add random microexpressions based on state
                if random.random() < 0.005:  # 0.5% chance per update
                    if current_state == "main.attentive":
                        self.animator.add_microexpression(
                            EmotionState.CURIOUS,
                            duration=0.2,
                            intensity=0.3
                        )
                    elif current_state == "main.listening":
                        self.animator.add_microexpression(
                            EmotionState.CONFUSED,
                            duration=0.15,
                            intensity=0.2
                        )

                await asyncio.sleep(0.1)  # Update at 10Hz

            except Exception as e:
                logger.error(f"Error in update loop: {e}")
                await asyncio.sleep(0.1)


# State implementations
class IdleState(SimpleState):
    """Idle state with subtle movements."""

    async def on_enter(self, context: StateContext):
        animator = context.get('animator')
        if animator:
            animator.set_emotion(EmotionState.NEUTRAL)
            animator.gaze_mode = GazeMode.IDLE


class ScanningState(SimpleState):
    """Scanning state for looking around."""

    async def on_enter(self, context: StateContext):
        animator = context.get('animator')
        if animator:
            animator.set_emotion(EmotionState.CURIOUS, 0.5)
            animator.gaze_mode = GazeMode.SCANNING


class SleepingState(SimpleState):
    """Sleeping state with closed eyes."""

    async def on_enter(self, context: StateContext):
        animator = context.get('animator')
        if animator:
            animator.set_emotion(EmotionState.SLEEPY, 1.0)
            # Force eyes closed
            animator.blink_params.is_blinking = True
            animator.blink_params.duration = float('inf')


class AttentiveState(SimpleState):
    """Attentive state for face tracking."""

    async def on_enter(self, context: StateContext):
        animator = context.get('animator')
        controller = context.get('controller')
        if animator and controller:
            animator.set_emotion(EmotionState.CURIOUS)
            if controller.face_detected:
                animator.set_gaze_target(
                    controller.face_position[0],
                    controller.face_position[1]
                )


class SpeakingState(SimpleState):
    """Speaking state with speech sync."""

    async def on_enter(self, context: StateContext):
        animator = context.get('animator')
        if animator:
            animator.set_emotion(EmotionState.NEUTRAL)
            animator.set_speech_state(True, amplitude=0.5)

    async def on_exit(self, context: StateContext):
        animator = context.get('animator')
        if animator:
            animator.set_speech_state(False)


class ListeningState(SimpleState):
    """Listening state with attentive expression."""

    async def on_enter(self, context: StateContext):
        animator = context.get('animator')
        if animator:
            animator.set_emotion(EmotionState.CURIOUS, 0.8)
            # Slight head tilt simulation
            animator.left_eye.eye_position_y += 0.05


class ThinkingState(SimpleState):
    """Thinking state with upward gaze."""

    async def on_enter(self, context: StateContext):
        animator = context.get('animator')
        if animator:
            animator.set_emotion(EmotionState.CONFUSED, 0.3)
            animator.set_gaze_target(0, 0.5)


class EmotionalState(SimpleState):
    """Generic emotional state."""

    def __init__(self, name: str, emotion: EmotionState):
        super().__init__(name)
        self.emotion = emotion

    async def on_enter(self, context: StateContext):
        animator = context.get('animator')
        if animator:
            animator.set_emotion(self.emotion, 1.0)
            # Add some microexpressions for realism
            for _ in range(2):
                animator.add_microexpression(
                    self.emotion,
                    duration=0.15,
                    intensity=0.2
                )


async def simulate_inputs(controller: RobotEyeController):
    """Simulate external inputs for testing."""
    event_bus = controller.event_bus

    await asyncio.sleep(2)

    # Simulate face detection
    logger.info("Simulating face detection...")
    await event_bus.publish(
        "sensor.face_detection",
        data={"detected": True, "x": 0.3, "y": 0.1},
        category=EventCategory.SENSOR
    )

    await asyncio.sleep(3)

    # Simulate speaking
    logger.info("Simulating speech...")
    await event_bus.publish(
        "control.command",
        data={"command": "speak"},
        category=EventCategory.CONTROL
    )

    # Simulate audio levels during speech
    for i in range(50):
        level = abs(math.sin(i * 0.2)) * 0.8 + 0.2
        await event_bus.publish(
            "audio.level",
            data={"level": level, "phoneme": "ah"},
            category=EventCategory.AUDIO
        )
        await asyncio.sleep(0.1)

    await event_bus.publish(
        "control.command",
        data={"command": "stop_speaking"},
        category=EventCategory.CONTROL
    )

    await asyncio.sleep(2)

    # Simulate emotions
    emotions = ["happy", "surprised", "sad"]
    for emotion in emotions:
        logger.info(f"Simulating emotion: {emotion}")
        await event_bus.publish(
            "control.command",
            data={"command": f"emotion_{emotion}"},
            category=EventCategory.CONTROL
        )
        await asyncio.sleep(3)

        await event_bus.publish(
            "control.command",
            data={"command": "reset_emotion"},
            category=EventCategory.CONTROL
        )
        await asyncio.sleep(1)

    # Simulate light changes
    logger.info("Simulating light changes...")
    for level in [0.1, 0.5, 0.9, 0.5]:
        await event_bus.publish(
            "sensor.ambient_light",
            data={"level": level},
            category=EventCategory.SENSOR
        )
        await asyncio.sleep(2)

    # Simulate face lost
    logger.info("Simulating face lost...")
    await event_bus.publish(
        "sensor.face_detection",
        data={"detected": False},
        category=EventCategory.SENSOR
    )

    await asyncio.sleep(2)

    # Simulate sleep
    logger.info("Simulating sleep command...")
    await event_bus.publish(
        "control.command",
        data={"command": "sleep"},
        category=EventCategory.CONTROL
    )

    await asyncio.sleep(3)

    # Wake up
    logger.info("Simulating wake command...")
    await event_bus.publish(
        "control.command",
        data={"command": "wake"},
        category=EventCategory.CONTROL
    )


async def main():
    """Main entry point."""
    logger.info("Starting Robot Eye Animation System")
    logger.info("=" * 50)

    # Create controller
    controller = RobotEyeController()

    # Start controller
    await controller.start()

    # Start update loop
    update_task = asyncio.create_task(controller.update())

    # Run simulation
    await simulate_inputs(controller)

    # Let it run for a bit more
    await asyncio.sleep(5)

    # Stop
    update_task.cancel()
    await controller.stop()

    logger.info("=" * 50)
    logger.info("Robot Eye Animation System stopped")


if __name__ == "__main__":
    asyncio.run(main())