#!/usr/bin/env python3
"""
Test script for the ProceduralAnimator system.

Demonstrates various animation features including emotions, saccades,
smooth pursuit, microexpressions, and speech synchronization.
"""

import asyncio
import logging
import math
import random
import time
from typing import Optional

from procedural import (
    ProceduralAnimator,
    EmotionState,
    GazeMode,
    AnimationParameters
)
from state_machine import (
    StateMachine,
    SimpleState,
    StateContext,
    Transition
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class EmotionTestState(SimpleState):
    """Test state for emotion transitions."""

    def __init__(self, name: str, emotion: EmotionState):
        super().__init__(name)
        self.emotion = emotion

    async def on_enter(self, context: StateContext):
        """Set emotion when entering state."""
        animator = context.get('animator')
        if animator:
            animator.set_emotion(self.emotion)
            logger.info(f"Entered {self.name} state - emotion: {self.emotion.name}")


async def test_basic_animations():
    """Test basic animation features."""
    logger.info("=== Testing Basic Animations ===")

    # Create animator
    animator = ProceduralAnimator(name="test_animator", target_fps=60)
    await animator.start()

    # Test idle movement
    logger.info("Testing idle movement...")
    await asyncio.sleep(3)

    # Test emotions
    emotions = [
        EmotionState.HAPPY,
        EmotionState.SAD,
        EmotionState.ANGRY,
        EmotionState.SURPRISED,
        EmotionState.SLEEPY,
        EmotionState.CURIOUS,
        EmotionState.LOVE,
        EmotionState.FEAR,
        EmotionState.NEUTRAL
    ]

    for emotion in emotions:
        logger.info(f"Testing emotion: {emotion.name}")
        animator.set_emotion(emotion)
        await asyncio.sleep(2)

    await animator.stop()
    logger.info("Basic animation test complete")


async def test_saccades():
    """Test saccadic eye movements."""
    logger.info("=== Testing Saccadic Movements ===")

    animator = ProceduralAnimator(name="saccade_test", target_fps=60)
    await animator.start()

    # Test saccades to different positions
    targets = [
        (0.5, 0.5),    # Upper right
        (-0.5, 0.5),   # Upper left
        (-0.5, -0.5),  # Lower left
        (0.5, -0.5),   # Lower right
        (0, 0),        # Center
        (0.8, 0),      # Far right
        (-0.8, 0),     # Far left
    ]

    for target in targets:
        logger.info(f"Saccade to position: {target}")
        animator.set_gaze_target(target[0], target[1])
        await asyncio.sleep(1)

    # Rapid saccades (reading simulation)
    logger.info("Simulating reading pattern...")
    for _ in range(10):
        x = -0.7 + random.random() * 1.4
        y = 0.2 - random.random() * 0.1
        animator.set_gaze_target(x, y)
        await asyncio.sleep(0.3)

    await animator.stop()
    logger.info("Saccade test complete")


async def test_smooth_pursuit():
    """Test smooth pursuit tracking."""
    logger.info("=== Testing Smooth Pursuit ===")

    animator = ProceduralAnimator(name="pursuit_test", target_fps=60)
    await animator.start()

    # Circular pursuit pattern
    logger.info("Testing circular tracking...")
    radius = 0.5
    for i in range(100):
        angle = (i / 100.0) * 2 * math.pi * 2  # Two full circles
        x = radius * math.cos(angle)
        y = radius * math.sin(angle)
        animator.set_pursuit_target(x, y)
        await asyncio.sleep(0.05)

    # Horizontal tracking
    logger.info("Testing horizontal tracking...")
    for i in range(50):
        x = -0.8 + (i / 50.0) * 1.6
        animator.set_pursuit_target(x, 0)
        await asyncio.sleep(0.02)

    for i in range(50):
        x = 0.8 - (i / 50.0) * 1.6
        animator.set_pursuit_target(x, 0)
        await asyncio.sleep(0.02)

    await animator.stop()
    logger.info("Smooth pursuit test complete")


async def test_microexpressions():
    """Test microexpression system."""
    logger.info("=== Testing Microexpressions ===")

    animator = ProceduralAnimator(
        name="micro_test",
        target_fps=60,
        enable_microexpressions=True
    )
    await animator.start()

    # Set base emotion
    animator.set_emotion(EmotionState.NEUTRAL)

    # Add various microexpressions
    logger.info("Adding microexpressions...")

    for _ in range(10):
        # Random microexpression
        emotions = [
            EmotionState.HAPPY,
            EmotionState.SURPRISED,
            EmotionState.CONFUSED,
            EmotionState.CURIOUS
        ]
        emotion = random.choice(emotions)
        duration = random.uniform(0.1, 0.3)
        intensity = random.uniform(0.2, 0.5)

        logger.info(f"Microexpression: {emotion.name} (duration={duration:.2f}, intensity={intensity:.2f})")
        animator.add_microexpression(emotion, duration, intensity)
        await asyncio.sleep(1)

    await animator.stop()
    logger.info("Microexpression test complete")


async def test_blinking():
    """Test blinking behavior."""
    logger.info("=== Testing Blinking ===")

    animator = ProceduralAnimator(name="blink_test", target_fps=60)
    await animator.start()

    # Normal blinking
    logger.info("Testing normal blinking pattern...")
    await asyncio.sleep(10)

    # Rapid blinking (nervous)
    logger.info("Testing rapid blinking (nervous)...")
    animator.set_emotion(EmotionState.FEAR)
    await asyncio.sleep(5)

    # Slow blinking (sleepy)
    logger.info("Testing slow blinking (sleepy)...")
    animator.set_emotion(EmotionState.SLEEPY)
    await asyncio.sleep(5)

    # Triggered blinks
    logger.info("Testing triggered blinks...")
    for _ in range(5):
        animator.trigger_blink()
        await asyncio.sleep(0.5)

    await animator.stop()
    logger.info("Blinking test complete")


async def test_speech_sync():
    """Test speech synchronization."""
    logger.info("=== Testing Speech Synchronization ===")

    animator = ProceduralAnimator(name="speech_test", target_fps=60)
    await animator.start()

    # Simulate speaking with varying amplitude
    logger.info("Simulating speech...")
    animator.set_emotion(EmotionState.NEUTRAL)

    # Start speaking
    animator.set_speech_state(True, amplitude=0.5)

    # Vary amplitude to simulate speech rhythm
    for i in range(100):
        amplitude = abs(math.sin(i * 0.1)) * 0.8 + 0.2
        animator.set_speech_state(True, amplitude=amplitude)

        # Add emphasis (microexpression) on peaks
        if amplitude > 0.8:
            animator.add_microexpression(
                EmotionState.SURPRISED,
                duration=0.15,
                intensity=0.3
            )

        await asyncio.sleep(0.05)

    # Stop speaking
    animator.set_speech_state(False)
    logger.info("Speech ended")

    await asyncio.sleep(2)
    await animator.stop()
    logger.info("Speech synchronization test complete")


async def test_state_machine_integration():
    """Test integration with state machine."""
    logger.info("=== Testing State Machine Integration ===")

    # Create animator
    animator = ProceduralAnimator(name="state_test", target_fps=60)
    await animator.start()

    # Create state machine
    state_machine = StateMachine("emotion_state_machine")

    # Create states
    idle_state = EmotionTestState("idle", EmotionState.NEUTRAL)
    happy_state = EmotionTestState("happy", EmotionState.HAPPY)
    sad_state = EmotionTestState("sad", EmotionState.SAD)
    attentive_state = EmotionTestState("attentive", EmotionState.CURIOUS)

    # Add states
    state_machine.add_state(idle_state, initial=True)
    state_machine.add_state(happy_state)
    state_machine.add_state(sad_state)
    state_machine.add_state(attentive_state)

    # Add transitions
    state_machine.add_transition(Transition("idle", "happy", "be_happy"))
    state_machine.add_transition(Transition("idle", "sad", "be_sad"))
    state_machine.add_transition(Transition("idle", "attentive", "pay_attention"))
    state_machine.add_transition(Transition("happy", "idle", "reset"))
    state_machine.add_transition(Transition("sad", "idle", "reset"))
    state_machine.add_transition(Transition("attentive", "idle", "reset"))

    # Set animator in context
    state_machine.context.set('animator', animator)

    # Connect animator to state machine
    animator.set_state_machine(state_machine)

    # Start state machine
    await state_machine.start()

    # Test state transitions
    logger.info("Testing state transitions...")

    await state_machine.send_event("be_happy")
    await asyncio.sleep(2)

    await state_machine.send_event("reset")
    await asyncio.sleep(1)

    await state_machine.send_event("be_sad")
    await asyncio.sleep(2)

    await state_machine.send_event("reset")
    await asyncio.sleep(1)

    await state_machine.send_event("pay_attention")
    # Add gaze tracking
    animator.set_gaze_target(0.3, 0.3)
    await asyncio.sleep(2)

    await state_machine.send_event("reset")
    await asyncio.sleep(1)

    # Stop
    await state_machine.stop()
    await animator.stop()
    logger.info("State machine integration test complete")


async def test_complex_scenario():
    """Test a complex scenario combining multiple features."""
    logger.info("=== Testing Complex Scenario ===")

    animator = ProceduralAnimator(
        name="complex_test",
        target_fps=60,
        enable_microexpressions=True
    )
    await animator.start()

    # Scenario: Robot wakes up, looks around, notices something interesting,
    # gets happy, then sleepy

    # Wake up (sleepy -> neutral)
    logger.info("Waking up...")
    animator.set_emotion(EmotionState.SLEEPY)
    await asyncio.sleep(2)

    # Gradual wake up with blinks
    for i in range(5):
        animator.trigger_blink()
        intensity = 1.0 - (i / 5.0)
        animator.set_emotion(EmotionState.SLEEPY, intensity)
        await asyncio.sleep(0.5)

    animator.set_emotion(EmotionState.NEUTRAL)

    # Look around (scanning)
    logger.info("Looking around...")
    scan_positions = [
        (0.5, 0.2),
        (0.3, -0.3),
        (-0.4, 0.1),
        (-0.6, -0.2),
        (0, 0)
    ]

    for pos in scan_positions:
        animator.set_gaze_target(pos[0], pos[1])
        await asyncio.sleep(0.8)

    # Notice something interesting
    logger.info("Noticing something interesting...")
    animator.set_emotion(EmotionState.SURPRISED, 0.8)
    animator.add_microexpression(EmotionState.CURIOUS, 0.3, 0.5)
    animator.set_gaze_target(0.6, 0.3)
    await asyncio.sleep(1)

    # Track the interesting object
    logger.info("Tracking object...")
    animator.set_emotion(EmotionState.CURIOUS)
    for i in range(30):
        angle = i * 0.1
        x = 0.3 * math.cos(angle) + 0.3
        y = 0.2 * math.sin(angle)
        animator.set_pursuit_target(x, y)
        await asyncio.sleep(0.1)

    # Get happy
    logger.info("Getting happy...")
    animator.set_emotion(EmotionState.HAPPY)
    # Add some happy microexpressions
    for _ in range(3):
        animator.add_microexpression(EmotionState.LOVE, 0.2, 0.3)
        await asyncio.sleep(0.5)
    await asyncio.sleep(2)

    # Start getting sleepy again
    logger.info("Getting sleepy...")
    animator.set_emotion(EmotionState.SLEEPY, 0.3)
    await asyncio.sleep(1)
    animator.set_emotion(EmotionState.SLEEPY, 0.6)
    await asyncio.sleep(1)
    animator.set_emotion(EmotionState.SLEEPY, 1.0)

    # Slow blinks
    for _ in range(3):
        animator.trigger_blink()
        await asyncio.sleep(1.5)

    await animator.stop()
    logger.info("Complex scenario test complete")


async def test_performance():
    """Test performance metrics."""
    logger.info("=== Testing Performance ===")

    animator = ProceduralAnimator(name="perf_test", target_fps=60)
    await animator.start()

    # Run for a while and monitor FPS
    logger.info("Running performance test...")
    start_time = time.perf_counter()
    frame_count = 0

    while time.perf_counter() - start_time < 5:
        # Update with various activities
        if random.random() < 0.1:
            animator.set_gaze_target(
                random.uniform(-1, 1),
                random.uniform(-1, 1)
            )

        if random.random() < 0.05:
            animator.add_microexpression(
                random.choice(list(EmotionState)),
                0.2,
                0.3
            )

        # Get current parameters to simulate renderer
        left, right = animator.get_current_parameters()
        frame_count += 1

        await asyncio.sleep(1/60)  # Simulate 60 FPS

    elapsed = time.perf_counter() - start_time
    actual_fps = frame_count / elapsed

    logger.info(f"Performance test results:")
    logger.info(f"  Target FPS: {animator.target_fps}")
    logger.info(f"  Actual FPS: {actual_fps:.2f}")
    logger.info(f"  Frame count: {frame_count}")
    logger.info(f"  Test duration: {elapsed:.2f}s")

    await animator.stop()
    logger.info("Performance test complete")


async def main():
    """Run all tests."""
    logger.info("Starting ProceduralAnimator test suite")
    logger.info("=" * 50)

    tests = [
        ("Basic Animations", test_basic_animations),
        ("Saccadic Movements", test_saccades),
        ("Smooth Pursuit", test_smooth_pursuit),
        ("Microexpressions", test_microexpressions),
        ("Blinking", test_blinking),
        ("Speech Synchronization", test_speech_sync),
        ("State Machine Integration", test_state_machine_integration),
        ("Complex Scenario", test_complex_scenario),
        ("Performance", test_performance),
    ]

    for name, test_func in tests:
        logger.info("")
        logger.info(f"Running: {name}")
        logger.info("-" * 40)
        try:
            await test_func()
            logger.info(f"✓ {name} passed")
        except Exception as e:
            logger.error(f"✗ {name} failed: {e}")
            import traceback
            traceback.print_exc()
        logger.info("")
        await asyncio.sleep(1)

    logger.info("=" * 50)
    logger.info("Test suite complete")


if __name__ == "__main__":
    asyncio.run(main())