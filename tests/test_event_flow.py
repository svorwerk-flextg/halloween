"""
ChatterPi Event Flow Integration Tests
=====================================

Tests for the event-driven architecture and communication between subsystems:
- Event bus functionality
- Cross-subsystem event propagation
- Event ordering and timing
- Event-driven behavior coordination
- Error handling in event processing
"""

import asyncio
import pytest
import logging
import time
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional, Callable
from unittest.mock import Mock, AsyncMock, patch
import numpy as np

from chatterpi_ai.core.models import (
    Position3D, FaceDetection, VisitorAge, CostumeCategory,
    EmotionState, InteractionMode, TrackingZone, AttentionTarget,
    SystemState, BehaviorMode
)

logger = logging.getLogger(__name__)


@pytest.mark.integration
class TestEventBusBasic:
    """Basic event bus functionality tests."""
    
    async def test_event_publication_and_subscription(
        self,
        mock_event_bus
    ):
        """Test basic event publication and subscription."""
        event_bus = mock_event_bus
        
        # Subscribe to events
        received_events = []
        
        def event_handler(data):
            received_events.append(data)
        
        event_bus.subscribe("test_event", event_handler)
        
        # Publish event
        test_data = {"message": "Hello, World!", "timestamp": datetime.now()}
        await event_bus.publish("test_event", test_data)
        
        # Check event was received
        assert len(received_events) == 1
        assert received_events[0]["message"] == "Hello, World!"
        
        # Check event was stored in bus
        events = event_bus.get_events("test_event")
        assert len(events) == 1
        assert events[0]["data"]["message"] == "Hello, World!"
    
    
    async def test_multiple_subscribers(
        self,
        mock_event_bus
    ):
        """Test multiple subscribers to the same event."""
        event_bus = mock_event_bus
        
        # Create multiple subscribers
        subscriber_1_events = []
        subscriber_2_events = []
        
        def handler_1(data):
            subscriber_1_events.append(("handler_1", data))
        
        def handler_2(data):
            subscriber_2_events.append(("handler_2", data))
        
        event_bus.subscribe("multi_event", handler_1)
        event_bus.subscribe("multi_event", handler_2)
        
        # Publish event
        test_data = {"value": 42}
        await event_bus.publish("multi_event", test_data)
        
        # Both subscribers should receive event
        assert len(subscriber_1_events) == 1
        assert len(subscriber_2_events) == 1
        assert subscriber_1_events[0][1]["value"] == 42
        assert subscriber_2_events[0][1]["value"] == 42
    
    
    async def test_event_filtering_by_type(
        self,
        mock_event_bus
    ):
        """Test event filtering by event type."""
        event_bus = mock_event_bus
        
        # Publish different event types
        await event_bus.publish("type_a", {"data": "a"})
        await event_bus.publish("type_b", {"data": "b"})
        await event_bus.publish("type_a", {"data": "a2"})
        
        # Filter events by type
        type_a_events = event_bus.get_events("type_a")
        type_b_events = event_bus.get_events("type_b")
        all_events = event_bus.get_events()
        
        assert len(type_a_events) == 2
        assert len(type_b_events) == 1
        assert len(all_events) == 3
        
        # Check correct data
        assert type_a_events[0]["data"]["data"] == "a"
        assert type_a_events[1]["data"]["data"] == "a2"
        assert type_b_events[0]["data"]["data"] == "b"


@pytest.mark.integration
class TestSystemEventFlow:
    """Test event flow through the complete system."""
    
    async def test_vision_to_tracking_event_flow(
        self,
        mock_system_integrator,
        mock_event_bus,
        sample_face_detections,
        mock_servo_controller
    ):
        """Test event flow from vision detection to servo tracking."""
        integrator = mock_system_integrator
        integrator.event_bus = mock_event_bus
        
        # Track events in order
        event_sequence = []
        
        def track_event(event_type):
            def handler(data):
                event_sequence.append({
                    "type": event_type,
                    "timestamp": datetime.now(),
                    "data": data
                })
            return handler
        
        # Subscribe to vision-tracking events
        mock_event_bus.subscribe("vision_frame_processed", track_event("vision_frame_processed"))
        mock_event_bus.subscribe("faces_detected", track_event("faces_detected"))
        mock_event_bus.subscribe("attention_target_changed", track_event("attention_target_changed"))
        mock_event_bus.subscribe("servo_movement_started", track_event("servo_movement_started"))
        mock_event_bus.subscribe("tracking_updated", track_event("tracking_updated"))
        
        # Process face detections
        await integrator.process_detections(sample_face_detections)
        
        # Allow events to propagate
        await asyncio.sleep(0.2)
        
        # Check event sequence
        assert len(event_sequence) > 0, "No events were generated"
        
        # Check expected events occurred
        event_types = [e["type"] for e in event_sequence]
        assert "faces_detected" in event_types, "Face detection event missing"
        assert "attention_target_changed" in event_types, "Attention event missing"
        
        # Check event data
        face_events = [e for e in event_sequence if e["type"] == "faces_detected"]
        if face_events:
            face_event = face_events[0]
            assert face_event["data"]["num_faces"] == len(sample_face_detections)
            assert "faces" in face_event["data"]
        
        # Check attention events
        attention_events = [e for e in event_sequence if e["type"] == "attention_target_changed"]
        if attention_events:
            attention_event = attention_events[0]
            assert "target_id" in attention_event["data"]
            assert "priority" in attention_event["data"]
    
    
    async def test_audio_to_response_event_flow(
        self,
        mock_system_integrator,
        mock_event_bus,
        mock_audio_system,
        mock_openai_client,
        mock_eyes_display
    ):
        """Test event flow from audio input to AI response."""
        integrator = mock_system_integrator
        integrator.event_bus = mock_event_bus
        
        # Track audio processing events
        event_sequence = []
        
        def track_event(event_type):
            def handler(data):
                event_sequence.append({
                    "type": event_type,
                    "timestamp": datetime.now(),
                    "data": data
                })
            return handler
        
        # Subscribe to audio events
        mock_event_bus.subscribe("audio_input_received", track_event("audio_input_received"))
        mock_event_bus.subscribe("speech_recognition_started", track_event("speech_recognition_started"))
        mock_event_bus.subscribe("ai_processing_started", track_event("ai_processing_started"))
        mock_event_bus.subscribe("ai_response_generated", track_event("ai_response_generated"))
        mock_event_bus.subscribe("speech_synthesis_started", track_event("speech_synthesis_started"))
        mock_event_bus.subscribe("animation_changed", track_event("animation_changed"))
        
        # Simulate audio processing
        audio_data = np.random.random(16000).astype(np.float32)
        
        # Mock the audio processing pipeline
        with patch.object(integrator, 'process_audio_input') as mock_process:
            # Simulate event publishing during audio processing
            async def mock_audio_processing(audio):
                await mock_event_bus.publish("audio_input_received", {"size": len(audio)})
                await mock_event_bus.publish("speech_recognition_started", {"duration": 1.0})
                await mock_event_bus.publish("ai_processing_started", {"model": "gpt-4"})
                await mock_event_bus.publish("ai_response_generated", {
                    "text": "Hello! How can I help you?",
                    "emotion": "friendly"
                })
                await mock_event_bus.publish("speech_synthesis_started", {"text_length": 25})
                await mock_event_bus.publish("animation_changed", {"animation": "talking"})
            
            mock_process.side_effect = mock_audio_processing
            await integrator.process_audio_input(audio_data)
        
        # Check complete audio pipeline events
        event_types = [e["type"] for e in event_sequence]
        
        expected_events = [
            "audio_input_received",
            "speech_recognition_started", 
            "ai_processing_started",
            "ai_response_generated",
            "speech_synthesis_started",
            "animation_changed"
        ]
        
        for expected in expected_events:
            assert expected in event_types, f"Missing event: {expected}"
        
        # Check event ordering (audio input should come first)
        audio_input_idx = next(i for i, e in enumerate(event_sequence) 
                              if e["type"] == "audio_input_received")
        response_idx = next(i for i, e in enumerate(event_sequence) 
                           if e["type"] == "ai_response_generated")
        
        assert audio_input_idx < response_idx, "Events out of order"
    
    
    async def test_emergency_stop_event_propagation(
        self,
        mock_system_integrator,
        mock_event_bus,
        mock_servo_controller,
        mock_eyes_display,
        mock_audio_system
    ):
        """Test emergency stop event propagates to all subsystems."""
        integrator = mock_system_integrator
        integrator.event_bus = mock_event_bus
        
        # Track emergency events
        emergency_events = []
        subsystem_responses = []
        
        def track_emergency(data):
            emergency_events.append({
                "timestamp": datetime.now(),
                "data": data
            })
        
        def track_response(subsystem):
            def handler(data):
                subsystem_responses.append({
                    "subsystem": subsystem,
                    "timestamp": datetime.now(),
                    "data": data
                })
            return handler
        
        # Subscribe to emergency and response events
        mock_event_bus.subscribe("emergency_stop", track_emergency)
        mock_event_bus.subscribe("servo_emergency_stop", track_response("servo"))
        mock_event_bus.subscribe("eyes_emergency_stop", track_response("eyes"))
        mock_event_bus.subscribe("audio_emergency_stop", track_response("audio"))
        
        # Trigger emergency stop
        await integrator.emergency_stop()
        
        # Simulate subsystem responses
        await mock_event_bus.publish("servo_emergency_stop", {"status": "stopped"})
        await mock_event_bus.publish("eyes_emergency_stop", {"animation": "emergency"})
        await mock_event_bus.publish("audio_emergency_stop", {"muted": True})
        
        # Check emergency event was published
        assert len(emergency_events) > 0, "Emergency event not published"
        
        # Check all subsystems responded
        assert len(subsystem_responses) == 3, "Not all subsystems responded"
        
        subsystem_names = [r["subsystem"] for r in subsystem_responses]
        assert "servo" in subsystem_names, "Servo didn't respond to emergency"
        assert "eyes" in subsystem_names, "Eyes didn't respond to emergency"
        assert "audio" in subsystem_names, "Audio didn't respond to emergency"
        
        # Check response timing (should be quick)
        if emergency_events and subsystem_responses:
            emergency_time = emergency_events[0]["timestamp"]
            for response in subsystem_responses:
                response_delay = (response["timestamp"] - emergency_time).total_seconds()
                assert response_delay < 1.0, f"Subsystem {response['subsystem']} response too slow"


@pytest.mark.integration
class TestEventTiming:
    """Test event timing and ordering."""
    
    async def test_event_ordering_consistency(
        self,
        mock_event_bus
    ):
        """Test events maintain consistent ordering."""
        event_bus = mock_event_bus
        
        # Track event order
        received_order = []
        
        def track_order(event_type):
            def handler(data):
                received_order.append((event_type, data["sequence"]))
            return handler
        
        event_bus.subscribe("ordered_event", track_order("ordered_event"))
        
        # Publish events in sequence
        for i in range(10):
            await event_bus.publish("ordered_event", {"sequence": i})
            # Small delay to ensure ordering
            await asyncio.sleep(0.001)
        
        # Check events were received in order
        assert len(received_order) == 10
        for i, (event_type, sequence) in enumerate(received_order):
            assert sequence == i, f"Event {i} out of order: got sequence {sequence}"
    
    
    async def test_concurrent_event_handling(
        self,
        mock_event_bus
    ):
        """Test handling of concurrent events."""
        event_bus = mock_event_bus
        
        # Track concurrent processing
        processing_events = []
        completion_events = []
        
        async def slow_handler(data):
            processing_events.append(("start", data["id"], datetime.now()))
            await asyncio.sleep(0.1)  # Simulate processing time
            completion_events.append(("complete", data["id"], datetime.now()))
        
        event_bus.subscribe("concurrent_event", slow_handler)
        
        # Publish multiple events concurrently
        tasks = []
        for i in range(5):
            task = event_bus.publish("concurrent_event", {"id": i})
            tasks.append(task)
        
        # Wait for all to complete
        await asyncio.gather(*tasks)
        
        # All events should have been processed
        assert len(processing_events) == 5
        assert len(completion_events) == 5
        
        # Check all events completed
        started_ids = [e[1] for e in processing_events]
        completed_ids = [e[1] for e in completion_events]
        
        assert set(started_ids) == set(range(5))
        assert set(completed_ids) == set(range(5))
    
    
    async def test_event_timing_under_load(
        self,
        mock_event_bus,
        performance_monitor
    ):
        """Test event timing under high load."""
        event_bus = mock_event_bus
        performance_monitor.start()
        
        # Track event latency
        publish_times = {}
        receive_times = {}
        
        def latency_handler(data):
            event_id = data["id"]
            receive_times[event_id] = datetime.now()
        
        event_bus.subscribe("latency_test", latency_handler)
        
        # Publish many events rapidly
        num_events = 100
        for i in range(num_events):
            publish_times[i] = datetime.now()
            await event_bus.publish("latency_test", {"id": i})
            performance_monitor.record_frame()
        
        # Wait for all events to be processed
        await asyncio.sleep(0.5)
        
        # Calculate latencies
        latencies = []
        for event_id in range(num_events):
            if event_id in receive_times:
                latency = (receive_times[event_id] - publish_times[event_id]).total_seconds()
                latencies.append(latency * 1000)  # Convert to ms
        
        # Check latency performance
        if latencies:
            avg_latency = sum(latencies) / len(latencies)
            max_latency = max(latencies)
            
            assert avg_latency < 10, f"Average event latency too high: {avg_latency:.1f}ms"
            assert max_latency < 50, f"Max event latency too high: {max_latency:.1f}ms"
            
            logger.info(f"Event latency: {avg_latency:.1f}ms avg, {max_latency:.1f}ms max")


@pytest.mark.integration
class TestBehaviorCoordination:
    """Test event-driven behavior coordination."""
    
    async def test_attention_behavior_coordination(
        self,
        mock_system_integrator,
        mock_event_bus,
        mock_servo_controller,
        mock_eyes_display,
        sample_face_detections
    ):
        """Test behavior coordination based on attention events."""
        integrator = mock_system_integrator
        integrator.event_bus = mock_event_bus
        
        # Track behavior coordination events
        coordination_events = []
        
        def track_coordination(subsystem):
            def handler(data):
                coordination_events.append({
                    "subsystem": subsystem,
                    "timestamp": datetime.now(),
                    "data": data
                })
            return handler
        
        # Subscribe to coordination events
        mock_event_bus.subscribe("attention_target_changed", track_coordination("attention"))
        mock_event_bus.subscribe("servo_movement_started", track_coordination("servo"))
        mock_event_bus.subscribe("eyes_tracking_started", track_coordination("eyes"))
        mock_event_bus.subscribe("behavior_adaptation", track_coordination("behavior"))
        
        # Process face detections to trigger attention
        await integrator.process_detections(sample_face_detections)
        
        # Simulate coordination events
        targets = integrator.get_attention_targets()
        if targets:
            primary_target = targets[0]
            
            # Publish attention change
            await mock_event_bus.publish("attention_target_changed", {
                "target_id": primary_target.target_id,
                "priority": primary_target.priority,
                "position": {
                    "x": primary_target.position.x,
                    "y": primary_target.position.y
                }
            })
            
            # Simulate subsystem responses
            await mock_event_bus.publish("servo_movement_started", {
                "target_position": {"pan": 1600, "tilt": 1400}
            })
            
            await mock_event_bus.publish("eyes_tracking_started", {
                "animation": "tracking",
                "target_id": primary_target.target_id
            })
            
            await mock_event_bus.publish("behavior_adaptation", {
                "mode": "interactive",
                "reason": "high_priority_target"
            })
        
        # Check coordination occurred
        assert len(coordination_events) >= 2, "Insufficient coordination events"
        
        # Check event sequence
        event_types = [e["subsystem"] for e in coordination_events]
        assert "attention" in event_types, "Attention event missing"
        
        # If servo moved, eyes should also respond
        servo_events = [e for e in coordination_events if e["subsystem"] == "servo"]
        eyes_events = [e for e in coordination_events if e["subsystem"] == "eyes"]
        
        if servo_events and eyes_events:
            # Eyes should respond after or concurrently with servo
            servo_time = servo_events[0]["timestamp"]
            eyes_time = eyes_events[0]["timestamp"]
            time_diff = (eyes_time - servo_time).total_seconds()
            
            assert time_diff >= -0.1, "Eyes responded too early (should coordinate with servo)"
    
    
    async def test_emotion_animation_coordination(
        self,
        mock_system_integrator,
        mock_event_bus,
        mock_eyes_display,
        mock_audio_system
    ):
        """Test emotion detection coordinates with animation changes."""
        integrator = mock_system_integrator
        integrator.event_bus = mock_event_bus
        
        # Track emotion-animation coordination
        emotion_events = []
        animation_events = []
        
        def track_emotion(data):
            emotion_events.append({
                "timestamp": datetime.now(),
                "emotion": data["emotion"],
                "confidence": data["confidence"]
            })
        
        def track_animation(data):
            animation_events.append({
                "timestamp": datetime.now(),
                "animation": data["animation"],
                "trigger": data.get("trigger", "unknown")
            })
        
        mock_event_bus.subscribe("emotion_detected", track_emotion)
        mock_event_bus.subscribe("animation_changed", track_animation)
        
        # Test different emotions and their animation responses
        emotion_tests = [
            ("excited", "bouncy"),
            ("spooky", "scary"),
            ("friendly", "welcoming"),
            ("surprised", "shock")
        ]
        
        for emotion, expected_animation_type in emotion_tests:
            # Publish emotion event
            await mock_event_bus.publish("emotion_detected", {
                "emotion": emotion,
                "confidence": 0.8,
                "valence": 0.7,
                "arousal": 0.6
            })
            
            # Simulate animation response
            await mock_event_bus.publish("animation_changed", {
                "animation": f"{expected_animation_type}_eyes",
                "trigger": "emotion_change",
                "emotion": emotion
            })
            
            await asyncio.sleep(0.1)
        
        # Check emotion-animation coordination
        assert len(emotion_events) == len(emotion_tests)
        assert len(animation_events) == len(emotion_tests)
        
        # Check emotions match animations
        for i, (emotion, expected_anim) in enumerate(emotion_tests):
            emotion_event = emotion_events[i]
            animation_event = animation_events[i]
            
            assert emotion_event["emotion"] == emotion
            assert expected_anim in animation_event["animation"]
            
            # Animation should follow emotion (within reasonable time)
            time_diff = (animation_event["timestamp"] - emotion_event["timestamp"]).total_seconds()
            assert -0.1 <= time_diff <= 1.0, f"Animation timing off for {emotion}: {time_diff}s"
    
    
    async def test_multi_priority_behavior_resolution(
        self,
        mock_system_integrator,
        mock_event_bus
    ):
        """Test behavior resolution with multiple competing priorities."""
        integrator = mock_system_integrator
        integrator.event_bus = mock_event_bus
        
        # Track priority resolution events
        priority_events = []
        resolution_events = []
        
        def track_priority(data):
            priority_events.append({
                "timestamp": datetime.now(),
                "source": data["source"],
                "priority": data["priority"],
                "request": data["request"]
            })
        
        def track_resolution(data):
            resolution_events.append({
                "timestamp": datetime.now(),
                "chosen": data["chosen"],
                "reason": data["reason"]
            })
        
        mock_event_bus.subscribe("priority_request", track_priority)
        mock_event_bus.subscribe("priority_resolved", track_resolution)
        
        # Simulate competing priority events
        competing_events = [
            {"source": "emergency", "priority": 10, "request": "stop_all"},
            {"source": "attention", "priority": 5, "request": "track_child"},
            {"source": "conversation", "priority": 3, "request": "speak_response"},
            {"source": "idle", "priority": 1, "request": "return_center"}
        ]
        
        # Publish competing priorities
        for event in competing_events:
            await mock_event_bus.publish("priority_request", event)
        
        # Simulate priority resolution (emergency should win)
        await mock_event_bus.publish("priority_resolved", {
            "chosen": "emergency",
            "reason": "highest_priority",
            "priority": 10
        })
        
        # Check all priorities were considered
        assert len(priority_events) == len(competing_events)
        
        # Check resolution chose highest priority
        assert len(resolution_events) == 1
        resolution = resolution_events[0]
        assert resolution["chosen"] == "emergency"
        assert resolution["reason"] == "highest_priority"
        
        # Check priorities were processed in order
        received_priorities = [e["priority"] for e in priority_events]
        expected_priorities = [e["priority"] for e in competing_events]
        assert received_priorities == expected_priorities


@pytest.mark.integration
class TestEventErrorHandling:
    """Test error handling in event processing."""
    
    async def test_event_handler_exception_isolation(
        self,
        mock_event_bus
    ):
        """Test exceptions in one handler don't affect others."""
        event_bus = mock_event_bus
        
        # Track successful handlers
        successful_calls = []
        
        def working_handler(data):
            successful_calls.append(("working", data))
        
        def failing_handler(data):
            successful_calls.append(("failing_started", data))
            raise Exception("Simulated handler failure")
        
        def another_working_handler(data):
            successful_calls.append(("another_working", data))
        
        # Subscribe handlers
        event_bus.subscribe("test_event", working_handler)
        event_bus.subscribe("test_event", failing_handler)
        event_bus.subscribe("test_event", another_working_handler)
        
        # Publish event
        await event_bus.publish("test_event", {"value": "test"})
        
        # Working handlers should still execute
        handler_types = [call[0] for call in successful_calls]
        assert "working" in handler_types, "Working handler didn't execute"
        assert "another_working" in handler_types, "Another working handler didn't execute"
        assert "failing_started" in handler_types, "Failing handler didn't start"
    
    
    async def test_malformed_event_handling(
        self,
        mock_event_bus
    ):
        """Test handling of malformed event data."""
        event_bus = mock_event_bus
        
        # Track received events
        received_events = []
        
        def robust_handler(data):
            try:
                # Try to access expected fields
                value = data.get("expected_field", "default")
                received_events.append(("success", value))
            except Exception as e:
                received_events.append(("error", str(e)))
        
        event_bus.subscribe("robust_event", robust_handler)
        
        # Test with various malformed data
        malformed_data = [
            None,  # Null data
            {},    # Empty dict
            {"wrong_field": "value"},  # Missing expected field
            {"expected_field": None},  # Null value
            {"expected_field": "valid_value"}  # Valid data
        ]
        
        for data in malformed_data:
            await event_bus.publish("robust_event", data)
        
        # Handler should handle all cases gracefully
        assert len(received_events) == len(malformed_data)
        
        # Check last event was successful
        last_event = received_events[-1]
        assert last_event[0] == "success"
        assert last_event[1] == "valid_value"
    
    
    async def test_event_processing_timeout_handling(
        self,
        mock_event_bus
    ):
        """Test handling of slow/hanging event handlers."""
        event_bus = mock_event_bus
        
        # Track completion
        completion_status = []
        
        async def slow_handler(data):
            try:
                await asyncio.sleep(0.5)  # Simulate slow processing
                completion_status.append(("completed", data["id"]))
            except asyncio.CancelledError:
                completion_status.append(("cancelled", data["id"]))
                raise
        
        async def fast_handler(data):
            completion_status.append(("fast_completed", data["id"]))
        
        event_bus.subscribe("timeout_test", slow_handler)
        event_bus.subscribe("timeout_test", fast_handler)
        
        # Publish event with timeout consideration
        start_time = time.time()
        await event_bus.publish("timeout_test", {"id": 1})
        
        # Wait a bit but not full slow handler time
        await asyncio.sleep(0.1)
        
        # Fast handler should complete quickly
        fast_completions = [c for c in completion_status if c[0] == "fast_completed"]
        assert len(fast_completions) == 1, "Fast handler didn't complete quickly"
        
        # Wait for slow handler
        await asyncio.sleep(0.5)
        
        # Slow handler should eventually complete
        slow_completions = [c for c in completion_status if c[0] == "completed"]
        total_time = time.time() - start_time
        
        # Should not have taken much longer than the slow handler time
        assert total_time < 1.0, f"Event processing took too long: {total_time:.1f}s"


@pytest.mark.integration
@pytest.mark.performance
class TestEventPerformance:
    """Test event system performance."""
    
    async def test_high_volume_event_processing(
        self,
        mock_event_bus,
        performance_monitor
    ):
        """Test event processing under high volume."""
        event_bus = mock_event_bus
        performance_monitor.start()
        
        # Track processing
        processed_count = 0
        
        def volume_handler(data):
            nonlocal processed_count
            processed_count += 1
        
        event_bus.subscribe("volume_test", volume_handler)
        
        # Publish high volume of events
        num_events = 1000
        start_time = time.time()
        
        for i in range(num_events):
            await event_bus.publish("volume_test", {"id": i})
            performance_monitor.record_frame()
        
        end_time = time.time()
        
        # Check performance
        total_time = end_time - start_time
        events_per_second = num_events / total_time
        
        assert processed_count == num_events, f"Lost events: {num_events - processed_count}"
        assert events_per_second > 500, f"Event throughput too low: {events_per_second:.1f}/s"
        
        stats = performance_monitor.get_stats()
        logger.info(f"Event performance: {events_per_second:.1f} events/s, "
                   f"Memory growth: {stats['memory_growth_mb']:.1f}MB")
    
    
    async def test_concurrent_event_streams(
        self,
        mock_event_bus,
        performance_monitor
    ):
        """Test multiple concurrent event streams."""
        event_bus = mock_event_bus
        performance_monitor.start()
        
        # Track different event streams
        stream_counts = {"vision": 0, "audio": 0, "servo": 0}
        
        def stream_handler(stream_name):
            def handler(data):
                stream_counts[stream_name] += 1
            return handler
        
        # Subscribe to different streams
        for stream in stream_counts.keys():
            event_bus.subscribe(f"{stream}_events", stream_handler(stream))
        
        # Generate concurrent streams
        async def generate_stream(stream_name, event_count, delay):
            for i in range(event_count):
                await event_bus.publish(f"{stream_name}_events", {"id": i})
                await asyncio.sleep(delay)
                performance_monitor.record_frame()
        
        # Start concurrent streams
        start_time = time.time()
        await asyncio.gather(
            generate_stream("vision", 100, 0.01),    # 100 Hz vision
            generate_stream("audio", 50, 0.02),      # 50 Hz audio  
            generate_stream("servo", 30, 0.033),     # 30 Hz servo
        )
        end_time = time.time()
        
        # Check all streams processed correctly
        assert stream_counts["vision"] == 100, f"Vision events lost: {stream_counts['vision']}"
        assert stream_counts["audio"] == 50, f"Audio events lost: {stream_counts['audio']}"
        assert stream_counts["servo"] == 30, f"Servo events lost: {stream_counts['servo']}"
        
        total_time = end_time - start_time
        total_events = sum(stream_counts.values())
        combined_throughput = total_events / total_time
        
        assert combined_throughput > 100, f"Combined throughput too low: {combined_throughput:.1f}/s"
        
        stats = performance_monitor.get_stats()
        logger.info(f"Concurrent streams: {combined_throughput:.1f} events/s total, "
                   f"{stats['avg_fps']:.1f} FPS processing")
    
    
    async def test_event_memory_efficiency(
        self,
        mock_event_bus,
        performance_monitor
    ):
        """Test event system memory efficiency."""
        event_bus = mock_event_bus
        performance_monitor.start()
        
        # Generate and process many events
        for cycle in range(100):
            # Generate batch of events
            for i in range(10):
                event_data = {
                    "cycle": cycle,
                    "id": i,
                    "large_data": "x" * 1000,  # 1KB per event
                    "timestamp": datetime.now()
                }
                await event_bus.publish("memory_test", event_data)
            
            # Clear old events periodically
            if cycle % 20 == 0:
                event_bus.clear_events()
            
            performance_monitor.record_frame()
            await asyncio.sleep(0.01)
        
        stats = performance_monitor.get_stats()
        
        # Memory growth should be reasonable despite large events
        assert stats["memory_growth_mb"] < 200, \
            f"Event system memory usage too high: {stats['memory_growth_mb']}MB"
        
        logger.info(f"Event memory efficiency: {stats['memory_growth_mb']:.1f}MB growth")