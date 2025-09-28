"""
Integration tests for ChatterPi Eyes system.

Tests complete system integration using virtual hardware simulator,
including end-to-end scenarios, system performance, and stress testing.
"""

import pytest
import asyncio
import time
import numpy as np
from unittest.mock import Mock, patch, AsyncMock
from typing import Dict, Any, List
import json
import threading

from simulator.virtual_hardware import VirtualHardware
from core.events.bus import EventBus
from core.events.messages import EyeMessage, MessageType
from config.eyes_config import EyesConfig
from animation import ProceduralAnimator, StateMachine, EmotionState
from display import EyeRenderer, RenderConfig
from network import UDPController, WebSocketServer


# ============= End-to-End System Tests =============

class TestSystemIntegration:
    """Test complete system integration."""

    @pytest.mark.integration
    @pytest.mark.slow
    def test_full_system_startup(self, virtual_hardware, eyes_config):
        """Test full system startup sequence."""
        # Initialize virtual hardware
        virtual_hardware.initialize()

        # Create system components
        event_bus = EventBus()
        animator = ProceduralAnimator()
        renderer = EyeRenderer(RenderConfig.from_config(eyes_config))

        # Start components
        event_bus.start()
        animator.start()
        renderer.initialize()

        # Verify all components are running
        assert virtual_hardware.is_initialized()
        assert event_bus.is_running()
        assert animator.is_active()
        assert renderer.is_initialized()

        # Shutdown sequence
        renderer.shutdown()
        animator.stop()
        event_bus.stop()
        virtual_hardware.shutdown()

    @pytest.mark.integration
    def test_animation_to_display_pipeline(self, virtual_hardware, event_bus):
        """Test animation to display rendering pipeline."""
        virtual_hardware.initialize()

        animator = ProceduralAnimator()
        renderer = EyeRenderer(RenderConfig(width=240, height=240))

        # Set animation state
        animator.set_emotion(EmotionState.HAPPY)
        animator.set_gaze_target({"x": 0.5, "y": 0.0, "z": 1.0})

        # Run animation frame
        animator.update(0.016)
        animation_data = animator.get_frame_data()

        # Render frame
        renderer.initialize()
        framebuffer = renderer.render_frame(animation_data)

        # Send to virtual display
        virtual_hardware.display_frame(framebuffer)

        # Verify display received data
        assert virtual_hardware.get_display_buffer() is not None
        assert virtual_hardware.get_frame_count() > 0

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_network_to_animation_control(self, virtual_hardware, async_event_bus):
        """Test network control of animation system."""
        virtual_hardware.initialize()

        # Create network controller
        udp = UDPController(port=5005, event_bus=async_event_bus)
        animator = ProceduralAnimator()

        # Connect animator to event bus
        async def handle_message(message: EyeMessage):
            if message.type == MessageType.ANIMATION:
                if message.data.get("emotion"):
                    animator.set_emotion(EmotionState[message.data["emotion"].upper()])

        async_event_bus.subscribe(MessageType.ANIMATION, handle_message)

        # Send network command
        udp.start()
        test_message = json.dumps({
            "type": "animation",
            "data": {"emotion": "surprised"}
        })

        # Simulate network message
        with patch('socket.socket') as mock_socket:
            mock_socket.return_value.recvfrom.return_value = (
                test_message.encode(),
                ("192.168.1.100", 5005)
            )
            udp.process_incoming()

        # Wait for processing
        await asyncio.sleep(0.1)

        # Verify animation state changed
        assert animator.target_emotion == EmotionState.SURPRISED

    @pytest.mark.integration
    def test_state_machine_integration(self, virtual_hardware, event_bus):
        """Test state machine controlling animation system."""
        virtual_hardware.initialize()

        # Create state machine
        sm = StateMachine("eye_control")
        animator = ProceduralAnimator()

        # Define states
        idle_state = SimpleState(
            "idle",
            on_enter=lambda ctx: animator.set_emotion(EmotionState.NEUTRAL)
        )
        alert_state = SimpleState(
            "alert",
            on_enter=lambda ctx: animator.set_emotion(EmotionState.ALERT)
        )
        happy_state = SimpleState(
            "happy",
            on_enter=lambda ctx: animator.set_emotion(EmotionState.HAPPY)
        )

        sm.add_state(idle_state)
        sm.add_state(alert_state)
        sm.add_state(happy_state)
        sm.set_initial_state("idle")

        # Add transitions
        sm.add_transition(Transition("idle", "alert", lambda ctx: ctx.get("alert_trigger")))
        sm.add_transition(Transition("alert", "happy", lambda ctx: ctx.get("happy_trigger")))
        sm.add_transition(Transition("happy", "idle", lambda ctx: ctx.get("reset")))

        # Test state transitions
        context = StateContext()

        # Trigger alert
        context.set("alert_trigger", True)
        sm.update(context)
        assert animator.target_emotion == EmotionState.ALERT

        # Trigger happy
        context.set("happy_trigger", True)
        sm.update(context)
        assert animator.target_emotion == EmotionState.HAPPY

    @pytest.mark.integration
    def test_multi_eye_synchronization(self, virtual_hardware):
        """Test synchronization between left and right eyes."""
        virtual_hardware.initialize()

        # Create dual eye system
        left_animator = ProceduralAnimator(eye_id="left")
        right_animator = ProceduralAnimator(eye_id="right")
        renderer = EyeRenderer(RenderConfig(dual_display=True))

        # Synchronized blink
        blink_time = time.time()
        left_animator.trigger_blink(blink_time)
        right_animator.trigger_blink(blink_time)

        # Update both eyes
        left_animator.update(0.016)
        right_animator.update(0.016)

        left_data = left_animator.get_eyelid_position()
        right_data = right_animator.get_eyelid_position()

        # Eyes should blink in sync
        assert abs(left_data - right_data) < 0.01


# ============= Performance Integration Tests =============

class TestSystemPerformance:
    """Test system-wide performance."""

    @pytest.mark.integration
    @pytest.mark.performance
    def test_render_pipeline_fps(self, virtual_hardware, benchmark_timer):
        """Test complete render pipeline FPS."""
        virtual_hardware.initialize()

        animator = ProceduralAnimator()
        renderer = EyeRenderer(RenderConfig(width=240, height=240))
        renderer.initialize()

        frames = 0
        benchmark_timer.start()

        # Run for 1 second
        start_time = time.time()
        while time.time() - start_time < 1.0:
            animator.update(0.016)
            animation_data = animator.get_frame_data()
            framebuffer = renderer.render_frame(animation_data)
            virtual_hardware.display_frame(framebuffer)
            frames += 1

        elapsed = benchmark_timer.stop()
        fps = frames / elapsed

        assert fps >= 60  # Should achieve 60+ FPS

    @pytest.mark.integration
    @pytest.mark.performance
    def test_event_bus_throughput(self, virtual_hardware, event_bus, benchmark_timer):
        """Test event bus message throughput."""
        virtual_hardware.initialize()

        messages_processed = 0

        def handler(msg):
            nonlocal messages_processed
            messages_processed += 1

        event_bus.subscribe(MessageType.ANIMATION, handler)
        event_bus.start()

        # Send many messages
        benchmark_timer.start()
        for i in range(10000):
            msg = EyeMessage(
                type=MessageType.ANIMATION,
                data={"frame": i}
            )
            event_bus.post(msg)

        # Wait for processing
        time.sleep(0.5)
        elapsed = benchmark_timer.stop()

        throughput = messages_processed / elapsed
        assert throughput > 10000  # Should handle 10k+ messages/sec

    @pytest.mark.integration
    @pytest.mark.performance
    def test_system_latency(self, virtual_hardware, benchmark_timer):
        """Test end-to-end system latency."""
        virtual_hardware.initialize()

        event_bus = EventBus()
        animator = ProceduralAnimator()
        renderer = EyeRenderer(RenderConfig())

        event_bus.start()
        renderer.initialize()

        # Measure command to display latency
        latencies = []

        for _ in range(100):
            benchmark_timer.start()

            # Send command
            msg = EyeMessage(
                type=MessageType.ANIMATION,
                data={"emotion": "happy"}
            )
            event_bus.post(msg)

            # Process through pipeline
            animator.update(0.016)
            animation_data = animator.get_frame_data()
            renderer.render_frame(animation_data)

            latency = benchmark_timer.stop()
            latencies.append(latency)
            benchmark_timer.reset()

        average_latency = sum(latencies) / len(latencies)
        assert average_latency < 0.05  # Less than 50ms latency


# ============= Stress Testing =============

class TestSystemStress:
    """Stress test the system under heavy load."""

    @pytest.mark.integration
    @pytest.mark.slow
    def test_continuous_operation(self, virtual_hardware):
        """Test system stability during continuous operation."""
        virtual_hardware.initialize()

        animator = ProceduralAnimator()
        renderer = EyeRenderer(RenderConfig())
        renderer.initialize()

        # Run for extended period
        start_time = time.time()
        frame_count = 0
        errors = 0

        while time.time() - start_time < 10.0:  # 10 seconds
            try:
                animator.update(0.016)
                animation_data = animator.get_frame_data()
                framebuffer = renderer.render_frame(animation_data)
                virtual_hardware.display_frame(framebuffer)
                frame_count += 1
            except Exception as e:
                errors += 1

        assert errors == 0  # No errors during operation
        assert frame_count > 500  # Should process many frames

    @pytest.mark.integration
    @pytest.mark.slow
    def test_rapid_state_changes(self, virtual_hardware):
        """Test rapid animation state changes."""
        virtual_hardware.initialize()

        animator = ProceduralAnimator()
        emotions = list(EmotionState)

        # Rapidly change emotions
        for _ in range(1000):
            emotion = np.random.choice(emotions)
            animator.set_emotion(emotion, transition_time=0.01)
            animator.update(0.001)

        # System should remain stable
        assert animator.is_active()

    @pytest.mark.integration
    @pytest.mark.slow
    @pytest.mark.asyncio
    async def test_network_flood(self, virtual_hardware, async_event_bus):
        """Test system under network message flood."""
        virtual_hardware.initialize()

        ws_server = WebSocketServer(port=8765, event_bus=async_event_bus)
        messages_received = 0

        async def handler(msg):
            nonlocal messages_received
            messages_received += 1

        async_event_bus.subscribe(MessageType.ANIMATION, handler)

        # Flood with messages
        mock_client = AsyncMock()
        ws_server.clients.add(mock_client)

        for i in range(1000):
            msg = json.dumps({
                "type": "animation",
                "data": {"frame": i}
            })
            await ws_server.process_message(mock_client, msg)

        await asyncio.sleep(0.5)

        # Should handle all messages without crash
        assert messages_received > 0
        assert ws_server.is_running()


# ============= Hardware Simulation Tests =============

class TestVirtualHardware:
    """Test virtual hardware simulator."""

    @pytest.mark.integration
    def test_virtual_spi_communication(self, virtual_hardware):
        """Test virtual SPI communication."""
        virtual_hardware.initialize()

        # Get virtual SPI device
        spi = virtual_hardware.get_spi_device(0, 0)

        # Send data
        tx_data = bytes([0xAA, 0xBB, 0xCC, 0xDD])
        rx_data = spi.transfer(tx_data)

        assert len(rx_data) == len(tx_data)
        assert virtual_hardware.get_spi_stats()["transfers"] > 0

    @pytest.mark.integration
    def test_virtual_gpio_operations(self, virtual_hardware):
        """Test virtual GPIO operations."""
        virtual_hardware.initialize()

        # Setup GPIO pins
        virtual_hardware.setup_gpio(24, "output")
        virtual_hardware.setup_gpio(25, "input")

        # Write and read
        virtual_hardware.write_gpio(24, 1)
        value = virtual_hardware.read_gpio(25)

        assert value in [0, 1]
        assert virtual_hardware.get_gpio_stats()["operations"] > 0

    @pytest.mark.integration
    def test_virtual_display_rendering(self, virtual_hardware):
        """Test virtual display rendering."""
        virtual_hardware.initialize()

        # Create test pattern
        test_pattern = np.full((240, 240, 3), [255, 0, 0], dtype=np.uint8)

        # Display frame
        virtual_hardware.display_frame(test_pattern)

        # Verify display
        buffer = virtual_hardware.get_display_buffer()
        assert buffer.shape == (240, 240, 3)
        assert np.array_equal(buffer, test_pattern)


# ============= Fault Tolerance Tests =============

class TestFaultTolerance:
    """Test system fault tolerance and recovery."""

    @pytest.mark.integration
    def test_component_failure_recovery(self, virtual_hardware):
        """Test recovery from component failures."""
        virtual_hardware.initialize()

        event_bus = EventBus()
        event_bus.start()

        # Simulate animator failure
        animator = ProceduralAnimator()
        with patch.object(animator, 'update', side_effect=Exception("Animator failed")):
            try:
                animator.update(0.016)
            except:
                pass

        # System should continue with fallback
        renderer = EyeRenderer(RenderConfig())
        renderer.initialize()

        # Render with default data
        default_data = renderer.get_default_frame_data()
        framebuffer = renderer.render_frame(default_data)

        assert framebuffer is not None

    @pytest.mark.integration
    def test_network_disconnection_handling(self, virtual_hardware, event_bus):
        """Test handling of network disconnections."""
        virtual_hardware.initialize()

        udp = UDPController(port=5005, event_bus=event_bus)

        # Simulate network failure
        with patch('socket.socket') as mock_socket:
            mock_socket.return_value.recvfrom.side_effect = OSError("Network down")
            udp.start()
            udp.process_incoming()

        # Should continue operating offline
        assert udp.is_running() or udp.is_reconnecting()

    @pytest.mark.integration
    def test_memory_pressure_handling(self, virtual_hardware, memory_tracker):
        """Test system behavior under memory pressure."""
        virtual_hardware.initialize()
        memory_tracker.start()

        animator = ProceduralAnimator()
        renderer = EyeRenderer(RenderConfig())
        renderer.initialize()

        # Simulate memory pressure
        large_buffers = []
        try:
            for _ in range(100):
                # Allocate large buffers
                buffer = np.zeros((1024, 1024, 3), dtype=np.uint8)
                large_buffers.append(buffer)

                # Continue operating
                animator.update(0.016)
                renderer.render_frame(animator.get_frame_data())
        except MemoryError:
            # Should handle gracefully
            pass

        memory_tracker.checkpoint()

        # System should still be operational
        assert animator.is_active()


# ============= Configuration Tests =============

class TestSystemConfiguration:
    """Test system configuration handling."""

    @pytest.mark.integration
    def test_config_hot_reload(self, virtual_hardware, test_config):
        """Test configuration hot reloading."""
        virtual_hardware.initialize()

        config = EyesConfig()
        config._config = test_config

        animator = ProceduralAnimator()
        animator.load_config(config)

        # Modify config
        test_config["animation"]["procedural"]["blink_frequency"] = 0.5
        config.reload()

        # Animator should use new config
        assert animator.blink_params.frequency == 0.5

    @pytest.mark.integration
    def test_multi_platform_config(self, virtual_hardware):
        """Test configuration across different platforms."""
        configs = {
            "jetson": {"hardware": {"platform": "jetson"}},
            "raspberry_pi": {"hardware": {"platform": "raspberry_pi"}},
            "mock": {"hardware": {"platform": "mock"}}
        }

        for platform, config in configs.items():
            virtual_hardware.set_platform(platform)
            virtual_hardware.initialize()

            eyes_config = EyesConfig()
            eyes_config._config = config

            # System should adapt to platform
            renderer = EyeRenderer(RenderConfig.from_config(eyes_config))
            assert renderer.config.platform == platform

            virtual_hardware.shutdown()


# ============= Data Flow Tests =============

class TestDataFlow:
    """Test data flow through the system."""

    @pytest.mark.integration
    def test_command_to_display_flow(self, virtual_hardware):
        """Test complete data flow from command to display."""
        virtual_hardware.initialize()

        # Track data flow
        flow_trace = []

        # Input command
        command = {"emotion": "happy", "gaze": {"x": 0.5, "y": 0.0}}
        flow_trace.append(("input", command))

        # Process through animator
        animator = ProceduralAnimator()
        animator.set_emotion(EmotionState.HAPPY)
        animator.set_gaze_target(command["gaze"])
        animator.update(0.016)
        animation_data = animator.get_frame_data()
        flow_trace.append(("animation", animation_data))

        # Render
        renderer = EyeRenderer(RenderConfig())
        renderer.initialize()
        framebuffer = renderer.render_frame(animation_data)
        flow_trace.append(("render", framebuffer.shape))

        # Display
        virtual_hardware.display_frame(framebuffer)
        display_buffer = virtual_hardware.get_display_buffer()
        flow_trace.append(("display", display_buffer.shape))

        # Verify complete flow
        assert len(flow_trace) == 4
        assert all(stage[1] is not None for stage in flow_trace)

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_bidirectional_communication(self, virtual_hardware, async_event_bus):
        """Test bidirectional communication flow."""
        virtual_hardware.initialize()

        ws_server = WebSocketServer(port=8765, event_bus=async_event_bus)
        responses = []

        # Setup response handler
        async def handle_status(msg):
            if msg.type == MessageType.STATUS:
                response = {"status": "received", "data": msg.data}
                responses.append(response)

        async_event_bus.subscribe(MessageType.STATUS, handle_status)

        # Send command and expect response
        mock_client = AsyncMock()
        ws_server.clients.add(mock_client)

        command = json.dumps({"type": "status", "data": {"query": "health"}})
        await ws_server.process_message(mock_client, command)

        await asyncio.sleep(0.1)

        # Should have bidirectional flow
        assert len(responses) > 0
        assert responses[0]["status"] == "received"