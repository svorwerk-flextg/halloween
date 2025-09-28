"""
Unit tests for animation system.

Tests procedural animation, state machine, emotion states,
and animation transitions.
"""

import pytest
import numpy as np
from unittest.mock import Mock, patch, MagicMock, call
import asyncio
from typing import Dict, Any, List

from animation import (
    ProceduralAnimator,
    AnimationParameters,
    EmotionState,
    GazeMode,
    SaccadeParameters,
    BlinkParameters,
    PerlinNoise,
    StateMachine,
    State,
    SimpleState,
    CompositeState,
    ParallelState,
    StateContext,
    Transition,
    StateType,
    TransitionType
)


# ============= Procedural Animation Tests =============

class TestProceduralAnimator:
    """Test procedural animation system."""

    @pytest.mark.unit
    def test_animator_initialization(self, animation_params):
        """Test procedural animator initialization."""
        animator = ProceduralAnimator(animation_params)

        assert animator.current_emotion == EmotionState.NEUTRAL
        assert animator.gaze_mode == GazeMode.FORWARD
        assert animator.is_active()

    @pytest.mark.unit
    def test_saccade_generation(self):
        """Test saccadic eye movement generation."""
        params = SaccadeParameters(
            frequency=2.0,  # 2 Hz
            amplitude=0.1,
            duration=0.05,
            noise_factor=0.02
        )

        animator = ProceduralAnimator()
        animator.set_saccade_params(params)

        # Generate saccade movement
        movement = animator.generate_saccade(time=1.0)

        assert "x" in movement
        assert "y" in movement
        assert abs(movement["x"]) <= params.amplitude
        assert abs(movement["y"]) <= params.amplitude

    @pytest.mark.unit
    def test_blink_animation(self):
        """Test blink animation generation."""
        params = BlinkParameters(
            frequency=0.3,  # Blink every ~3 seconds
            duration=0.2,
            partial_probability=0.1
        )

        animator = ProceduralAnimator()
        animator.set_blink_params(params)

        # Test blink trigger
        blink_state = animator.update_blink(time=3.5, delta=0.016)
        assert blink_state["is_blinking"] == True or blink_state["eyelid_position"] == 1.0

        # Test blink interpolation
        if blink_state["is_blinking"]:
            assert 0.0 <= blink_state["eyelid_position"] <= 1.0

    @pytest.mark.unit
    def test_emotion_transitions(self):
        """Test emotion state transitions."""
        animator = ProceduralAnimator()

        # Test emotion change
        animator.set_emotion(EmotionState.HAPPY, transition_time=0.5)
        assert animator.target_emotion == EmotionState.HAPPY

        # Update with time step
        for _ in range(30):  # 0.5 seconds at 60 FPS
            animator.update(0.016)

        assert animator.current_emotion == EmotionState.HAPPY

        # Verify emotion affects animation
        params = animator.get_emotion_parameters()
        assert params["pupil_dilation"] != 0.5  # Should differ from neutral

    @pytest.mark.unit
    def test_gaze_tracking(self):
        """Test gaze target tracking."""
        animator = ProceduralAnimator()

        # Set gaze target
        target = {"x": 0.5, "y": 0.3, "z": 1.0}
        animator.set_gaze_target(target, mode=GazeMode.TRACKING)

        # Update gaze
        animator.update(0.016)
        position = animator.get_eye_position()

        # Eye should move toward target
        assert position["left"]["x"] != 0.0 or position["left"]["y"] != 0.0

    @pytest.mark.unit
    def test_perlin_noise(self):
        """Test Perlin noise for natural movement."""
        noise = PerlinNoise(octaves=3, seed=42)

        # Generate noise values
        values = [noise.noise(t * 0.1) for t in range(100)]

        # Check noise properties
        assert all(-1.0 <= v <= 1.0 for v in values)  # Bounded
        assert len(set(values)) > 50  # Sufficient variation

        # Check smoothness
        differences = [abs(values[i+1] - values[i]) for i in range(99)]
        assert max(differences) < 0.5  # No huge jumps

    @pytest.mark.unit
    def test_combined_animation(self):
        """Test combined animation effects."""
        animator = ProceduralAnimator()
        animator.set_emotion(EmotionState.SURPRISED)
        animator.set_gaze_target({"x": 0.2, "y": 0.1, "z": 1.0})

        # Run animation for 1 second
        positions = []
        for _ in range(60):
            animator.update(0.016)
            positions.append(animator.get_eye_position())

        # Verify animation has movement
        x_positions = [p["left"]["x"] for p in positions]
        assert max(x_positions) != min(x_positions)  # Has variation


# ============= State Machine Tests =============

class TestStateMachine:
    """Test animation state machine."""

    @pytest.mark.unit
    def test_state_machine_creation(self):
        """Test state machine initialization."""
        sm = StateMachine("eye_animation")

        # Add states
        idle_state = SimpleState("idle", StateType.SIMPLE)
        looking_state = SimpleState("looking", StateType.SIMPLE)
        blinking_state = SimpleState("blinking", StateType.SIMPLE)

        sm.add_state(idle_state)
        sm.add_state(looking_state)
        sm.add_state(blinking_state)

        assert sm.get_state("idle") == idle_state
        assert len(sm.states) == 3

    @pytest.mark.unit
    def test_state_transitions(self):
        """Test state machine transitions."""
        sm = StateMachine("test")

        idle = SimpleState("idle")
        active = SimpleState("active")

        sm.add_state(idle)
        sm.add_state(active)
        sm.set_initial_state("idle")

        # Add transition
        transition = Transition(
            from_state="idle",
            to_state="active",
            condition=lambda ctx: ctx.get("trigger") == True
        )
        sm.add_transition(transition)

        # Test transition
        context = StateContext()
        context.set("trigger", True)

        sm.update(context)
        assert sm.current_state.name == "active"

    @pytest.mark.unit
    def test_composite_states(self):
        """Test hierarchical composite states."""
        sm = StateMachine("root")

        # Create composite state with sub-states
        composite = CompositeState("looking_around")
        composite.add_child(SimpleState("look_left"))
        composite.add_child(SimpleState("look_right"))
        composite.add_child(SimpleState("look_center"))

        sm.add_state(composite)
        sm.set_initial_state("looking_around")

        assert composite.active_child is not None
        assert len(composite.children) == 3

    @pytest.mark.unit
    def test_parallel_states(self):
        """Test parallel state execution."""
        sm = StateMachine("test")

        # Create parallel state
        parallel = ParallelState("multi_animation")
        parallel.add_region("eyes", SimpleState("eye_movement"))
        parallel.add_region("eyelids", SimpleState("blink_control"))

        sm.add_state(parallel)
        sm.set_initial_state("multi_animation")

        # Update parallel state
        context = StateContext()
        sm.update(context)

        # All regions should be active
        assert len(parallel.active_regions) == 2

    @pytest.mark.unit
    def test_state_entry_exit_actions(self):
        """Test state entry and exit actions."""
        entry_called = Mock()
        exit_called = Mock()
        update_called = Mock()

        state = SimpleState(
            name="test_state",
            on_enter=entry_called,
            on_exit=exit_called,
            on_update=update_called
        )

        context = StateContext()

        # Test lifecycle
        state.enter(context)
        entry_called.assert_called_once_with(context)

        state.update(context, 0.016)
        update_called.assert_called_once_with(context, 0.016)

        state.exit(context)
        exit_called.assert_called_once_with(context)

    @pytest.mark.unit
    def test_transition_guards(self):
        """Test transition guard conditions."""
        sm = StateMachine("test")

        state_a = SimpleState("a")
        state_b = SimpleState("b")

        sm.add_state(state_a)
        sm.add_state(state_b)
        sm.set_initial_state("a")

        # Transition with guard
        transition = Transition(
            from_state="a",
            to_state="b",
            condition=lambda ctx: ctx.get("health") > 50,
            priority=1
        )
        sm.add_transition(transition)

        # Should not transition
        context = StateContext()
        context.set("health", 30)
        sm.update(context)
        assert sm.current_state.name == "a"

        # Should transition
        context.set("health", 75)
        sm.update(context)
        assert sm.current_state.name == "b"

    @pytest.mark.unit
    def test_state_history(self):
        """Test state history tracking."""
        sm = StateMachine("test", track_history=True)

        states = ["idle", "active", "finished"]
        for state in states:
            sm.add_state(SimpleState(state))

        sm.set_initial_state("idle")

        # Perform transitions
        sm.transition_to("active")
        sm.transition_to("finished")
        sm.transition_to("idle")

        history = sm.get_history()
        assert len(history) == 4  # Initial + 3 transitions
        assert history[-1] == "idle"


# ============= Animation Blending Tests =============

class TestAnimationBlending:
    """Test animation blending and interpolation."""

    @pytest.mark.unit
    def test_linear_interpolation(self):
        """Test linear interpolation between animation states."""
        animator = ProceduralAnimator()

        start = {"x": 0.0, "y": 0.0, "rotation": 0.0}
        end = {"x": 1.0, "y": 0.5, "rotation": 90.0}

        # Test interpolation at different points
        result_25 = animator.interpolate(start, end, 0.25)
        assert result_25["x"] == 0.25
        assert result_25["y"] == 0.125
        assert result_25["rotation"] == 22.5

        result_75 = animator.interpolate(start, end, 0.75)
        assert result_75["x"] == 0.75

    @pytest.mark.unit
    def test_smooth_step_interpolation(self):
        """Test smooth step interpolation."""
        animator = ProceduralAnimator()

        # Smooth step should ease in/out
        values = [animator.smooth_step(t) for t in [0.0, 0.25, 0.5, 0.75, 1.0]]

        assert values[0] == 0.0
        assert values[-1] == 1.0
        assert 0.4 < values[2] < 0.6  # Middle should be near 0.5

    @pytest.mark.unit
    def test_animation_layering(self):
        """Test layered animation composition."""
        base_animation = {
            "position": {"x": 0.0, "y": 0.0},
            "scale": 1.0
        }

        overlay_animation = {
            "position": {"x": 0.1, "y": 0.05},
            "rotation": 10.0
        }

        animator = ProceduralAnimator()
        result = animator.blend_animations(
            base_animation,
            overlay_animation,
            blend_mode="additive",
            weight=0.5
        )

        assert result["position"]["x"] == 0.05  # 0.0 + 0.1 * 0.5
        assert result["scale"] == 1.0  # Unchanged
        assert result["rotation"] == 5.0  # 10.0 * 0.5


# ============= Animation Performance Tests =============

class TestAnimationPerformance:
    """Test animation system performance."""

    @pytest.mark.performance
    def test_procedural_update_speed(self, benchmark_timer):
        """Benchmark procedural animation update speed."""
        animator = ProceduralAnimator()
        animator.set_emotion(EmotionState.EXCITED)

        benchmark_timer.start()
        for _ in range(1000):
            animator.update(0.016)  # 60 FPS
        elapsed = benchmark_timer.stop()

        updates_per_second = 1000 / elapsed
        assert updates_per_second > 1000  # Should handle 1000+ updates/sec

    @pytest.mark.performance
    def test_state_machine_performance(self, benchmark_timer):
        """Benchmark state machine with complex hierarchy."""
        sm = StateMachine("complex")

        # Create complex state hierarchy
        for i in range(10):
            composite = CompositeState(f"composite_{i}")
            for j in range(5):
                composite.add_child(SimpleState(f"state_{i}_{j}"))
            sm.add_state(composite)

        context = StateContext()

        benchmark_timer.start()
        for _ in range(1000):
            sm.update(context)
        elapsed = benchmark_timer.stop()

        updates_per_second = 1000 / elapsed
        assert updates_per_second > 500  # Should handle complex hierarchies

    @pytest.mark.performance
    def test_noise_generation_speed(self, benchmark_timer):
        """Benchmark Perlin noise generation."""
        noise = PerlinNoise(octaves=4)

        benchmark_timer.start()
        for i in range(10000):
            value = noise.noise(i * 0.01)
        elapsed = benchmark_timer.stop()

        samples_per_second = 10000 / elapsed
        assert samples_per_second > 100000  # Should be very fast


# ============= Animation Validation Tests =============

class TestAnimationValidation:
    """Test animation parameter validation and constraints."""

    @pytest.mark.unit
    def test_position_constraints(self):
        """Test eye position constraints."""
        animator = ProceduralAnimator()

        # Set extreme position
        animator.set_eye_position({"x": 10.0, "y": 10.0})

        position = animator.get_eye_position()
        # Should be clamped to valid range
        assert -1.0 <= position["left"]["x"] <= 1.0
        assert -1.0 <= position["left"]["y"] <= 1.0

    @pytest.mark.unit
    def test_pupil_size_constraints(self):
        """Test pupil size constraints."""
        animator = ProceduralAnimator()

        # Test min/max constraints
        animator.set_pupil_size(-0.5)
        assert animator.get_pupil_size() >= 0.1  # Min size

        animator.set_pupil_size(2.0)
        assert animator.get_pupil_size() <= 0.9  # Max size

    @pytest.mark.unit
    def test_eyelid_position_validation(self):
        """Test eyelid position validation."""
        animator = ProceduralAnimator()

        # Test eyelid range
        animator.set_eyelid_position(1.5)
        assert animator.get_eyelid_position() == 1.0  # Fully open

        animator.set_eyelid_position(-0.5)
        assert animator.get_eyelid_position() == 0.0  # Fully closed


# ============= Async Animation Tests =============

class TestAsyncAnimation:
    """Test asynchronous animation operations."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_async_animation_loop(self):
        """Test async animation update loop."""
        animator = ProceduralAnimator()
        updates_count = 0

        async def animation_loop():
            nonlocal updates_count
            for _ in range(60):  # 1 second at 60 FPS
                animator.update(0.016)
                updates_count += 1
                await asyncio.sleep(0.016)

        await asyncio.wait_for(animation_loop(), timeout=2.0)
        assert updates_count == 60

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_async_state_transitions(self):
        """Test async state machine transitions."""
        sm = StateMachine("async_test")

        async_state = SimpleState(
            "async_state",
            on_update=lambda ctx, dt: asyncio.sleep(0.001)
        )

        sm.add_state(async_state)
        sm.set_initial_state("async_state")

        context = StateContext()
        await sm.async_update(context, 0.016)

        assert sm.current_state.name == "async_state"


# ============= Memory Tests =============

class TestAnimationMemory:
    """Test for memory leaks in animation system."""

    @pytest.mark.unit
    @pytest.mark.slow
    def test_animator_memory_leak(self, memory_tracker):
        """Test for memory leaks in animator."""
        memory_tracker.start()

        for _ in range(1000):
            animator = ProceduralAnimator()
            animator.set_emotion(EmotionState.HAPPY)
            animator.update(0.016)
            del animator

        memory_tracker.checkpoint()
        diff = memory_tracker.get_diff()

        if diff:
            top_stats = diff[:5]
            for stat in top_stats:
                assert stat.size_diff < 1024 * 1024  # Less than 1MB growth

    @pytest.mark.unit
    @pytest.mark.slow
    def test_state_machine_memory(self, memory_tracker):
        """Test state machine memory management."""
        memory_tracker.start()

        for _ in range(100):
            sm = StateMachine("test")
            for i in range(50):
                sm.add_state(SimpleState(f"state_{i}"))
            sm.update(StateContext())
            del sm

        memory_tracker.checkpoint()
        diff = memory_tracker.get_diff()

        if diff:
            top_stats = diff[:5]
            for stat in top_stats:
                assert stat.size_diff < 5 * 1024 * 1024  # Less than 5MB growth