"""
ChatterPi Orchestrator V2 Tests
===============================

Comprehensive tests for the ChatterPi Orchestrator V2 including:
- System startup and shutdown
- Event-driven coordination
- Multi-subsystem integration
- Behavior management
- Error handling and recovery
- Performance monitoring
"""

import asyncio
import pytest
import logging
import time
import signal
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from unittest.mock import Mock, AsyncMock, patch
import numpy as np

from chatterpi_ai.core.models import (
    Position3D, FaceDetection, VisitorAge, CostumeCategory,
    EmotionState, InteractionMode, TrackingZone, AttentionTarget,
    SystemState, BehaviorMode
)
from chatterpi_ai.core.orchestrator_v2 import ChatterPiOrchestrator

logger = logging.getLogger(__name__)


@pytest.mark.integration
class TestOrchestratorBasic:
    """Basic orchestrator functionality tests."""
    
    async def test_orchestrator_initialization(
        self,
        test_config,
        mock_system_integrator
    ):
        """Test orchestrator initializes all subsystems correctly."""
        orchestrator = ChatterPiOrchestrator(
            config=test_config,
            system_integrator=mock_system_integrator
        )
        
        # Initialize orchestrator
        await orchestrator.initialize()
        
        try:
            # Check initialization
            assert orchestrator.is_initialized
            assert orchestrator.state == SystemState.READY
            assert orchestrator.system_integrator is not None
            
            # Check subsystems are accessible
            assert orchestrator.system_integrator.servo_controller is not None
            assert orchestrator.system_integrator.camera_system is not None
            assert orchestrator.system_integrator.eyes_display is not None
            assert orchestrator.system_integrator.audio_system is not None
            
            # Check default behavior mode
            assert orchestrator.current_behavior_mode == BehaviorMode.IDLE
            
        finally:
            await orchestrator.shutdown()
    
    
    async def test_orchestrator_shutdown_sequence(
        self,
        chatterpi_orchestrator
    ):
        """Test orchestrator shuts down gracefully."""
        orchestrator = chatterpi_orchestrator
        
        # Verify it's running
        assert orchestrator.is_initialized
        assert orchestrator.state == SystemState.READY
        
        # Shutdown
        await orchestrator.shutdown()
        
        # Check shutdown state
        assert not orchestrator.is_initialized
        assert orchestrator.state == SystemState.SHUTDOWN
        
        # Should not be able to operate after shutdown
        with pytest.raises(Exception):
            await orchestrator.process_vision_frame(np.zeros((480, 640, 3), dtype=np.uint8))
    
    
    async def test_behavior_mode_management(
        self,
        chatterpi_orchestrator,
        mock_event_bus
    ):
        """Test behavior mode transitions and effects."""
        orchestrator = chatterpi_orchestrator
        orchestrator.event_bus = mock_event_bus
        
        # Test all behavior modes
        modes_to_test = [
            BehaviorMode.WELCOMING,
            BehaviorMode.INTERACTIVE,
            BehaviorMode.SPOOKY,
            BehaviorMode.PLAYFUL,
            BehaviorMode.IDLE
        ]
        
        for mode in modes_to_test:
            await orchestrator.set_behavior_mode(mode)
            
            # Check mode was set
            assert orchestrator.current_behavior_mode == mode
            
            # Check event was published
            mode_events = mock_event_bus.get_events("behavior_mode_changed")
            assert len(mode_events) > 0
            
            latest_event = mode_events[-1]
            assert latest_event["data"]["mode"] == mode.value
            
            await asyncio.sleep(0.1)  # Allow mode to take effect
    
    
    async def test_emergency_stop_coordination(
        self,
        chatterpi_orchestrator,
        mock_event_bus,
        mock_servo_controller,
        mock_eyes_display
    ):
        """Test emergency stop coordination across all subsystems."""
        orchestrator = chatterpi_orchestrator
        orchestrator.event_bus = mock_event_bus
        
        # Trigger emergency stop
        await orchestrator.emergency_stop()
        
        # Check system state
        assert orchestrator.state == SystemState.EMERGENCY
        
        # Check emergency event was published
        emergency_events = mock_event_bus.get_events("emergency_stop")
        assert len(emergency_events) > 0
        
        # Check subsystems received emergency stop
        assert mock_servo_controller.emergency_stop
        assert mock_eyes_display.current_animation in ["emergency", "stop", "alert"]
        
        # System should not accept new commands in emergency state
        with pytest.raises(Exception):
            await orchestrator.set_behavior_mode(BehaviorMode.PLAYFUL)


@pytest.mark.integration
class TestOrchestratorVisionIntegration:
    """Test orchestrator vision processing integration."""
    
    async def test_vision_frame_processing(
        self,
        chatterpi_orchestrator,
        mock_event_bus,
        sample_face_detections
    ):
        """Test complete vision frame processing pipeline."""
        orchestrator = chatterpi_orchestrator
        orchestrator.event_bus = mock_event_bus
        
        # Create synthetic frame
        frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
        
        # Mock vision detection results
        with patch.object(orchestrator.system_integrator, 'detect_faces', 
                         return_value=sample_face_detections):
            
            await orchestrator.process_vision_frame(frame)
        
        # Check events were published
        frame_events = mock_event_bus.get_events("vision_frame_processed")
        detection_events = mock_event_bus.get_events("faces_detected")
        
        assert len(frame_events) > 0
        assert len(detection_events) > 0
        
        # Check detection data
        latest_detection = detection_events[-1]
        assert latest_detection["data"]["num_faces"] == len(sample_face_detections)
        assert "faces" in latest_detection["data"]
    
    
    async def test_attention_target_management(
        self,
        chatterpi_orchestrator,
        sample_face_detections,
        mock_event_bus
    ):
        """Test attention target creation and management."""
        orchestrator = chatterpi_orchestrator
        orchestrator.event_bus = mock_event_bus
        
        # Process detections
        with patch.object(orchestrator.system_integrator, 'detect_faces',
                         return_value=sample_face_detections):
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            await orchestrator.process_vision_frame(frame)
        
        # Check attention targets were created
        targets = orchestrator.get_attention_targets()
        assert len(targets) > 0
        
        # Check primary target selection
        primary_target = orchestrator.get_primary_target()
        assert primary_target is not None
        
        # Check attention events
        attention_events = mock_event_bus.get_events("attention_target_changed")
        assert len(attention_events) > 0
        
        # Child with costume should have highest priority
        child_with_costume = next(
            (t for t in targets if t.age == VisitorAge.CHILD and t.costume != CostumeCategory.NONE),
            None
        )
        if child_with_costume:
            assert primary_target.target_id == child_with_costume.target_id
    
    
    async def test_tracking_coordinate_transformation(
        self,
        chatterpi_orchestrator,
        mock_servo_controller
    ):
        """Test vision-to-servo coordinate transformation."""
        orchestrator = chatterpi_orchestrator
        
        # Test coordinate transformation for known positions
        test_positions = [
            (320, 240, "center"),
            (160, 120, "top_left"),
            (480, 360, "bottom_right"),
        ]
        
        for cam_x, cam_y, description in test_positions:
            # Create face at position
            face = FaceDetection(
                face_id=1,
                bbox=(cam_x - 25, cam_y - 25, cam_x + 25, cam_y + 25),
                confidence=0.9,
                landmarks=[(cam_x, cam_y)] * 5,
                age_estimate=VisitorAge.CHILD,
                costume=CostumeCategory.SUPERHERO,
                emotion=EmotionState.EXCITED,
                distance=1.5,
                tracking_zone=TrackingZone.INNER,
                last_seen=datetime.now(),
                tracking_history=[]
            )
            
            # Process through orchestrator
            with patch.object(orchestrator.system_integrator, 'detect_faces',
                             return_value=[face]):
                frame = np.zeros((480, 640, 3), dtype=np.uint8)
                await orchestrator.process_vision_frame(frame)
            
            # Check servo positions
            pan_pos = mock_servo_controller.get_position(0)
            tilt_pos = mock_servo_controller.get_position(1)
            
            # Verify positions are in valid range
            assert 500 <= pan_pos <= 2500, f"Pan out of range for {description}"
            assert 500 <= tilt_pos <= 2500, f"Tilt out of range for {description}"
            
            # For center position, should be near servo center
            if description == "center":
                assert abs(pan_pos - 1500) < 100, "Center tracking pan error"
                assert abs(tilt_pos - 1500) < 100, "Center tracking tilt error"


@pytest.mark.integration
class TestOrchestratorAudioIntegration:
    """Test orchestrator audio processing integration."""
    
    async def test_audio_conversation_flow(
        self,
        chatterpi_orchestrator,
        mock_audio_system,
        mock_openai_client,
        mock_event_bus
    ):
        """Test complete audio conversation flow."""
        orchestrator = chatterpi_orchestrator
        orchestrator.event_bus = mock_event_bus
        
        # Mock audio input
        audio_data = np.random.random(16000).astype(np.float32)  # 1 second
        
        # Start conversation
        await orchestrator.start_conversation()
        
        # Process audio input
        await orchestrator.process_audio_input(audio_data)
        
        # Check audio events
        audio_events = mock_event_bus.get_events("audio_processed")
        conversation_events = mock_event_bus.get_events("conversation_started")
        
        assert len(conversation_events) > 0
        assert len(audio_events) > 0
        
        # Check OpenAI was called
        assert mock_openai_client.chat.completions.create.called
        
        # Check response was processed
        response_events = mock_event_bus.get_events("ai_response_generated")
        assert len(response_events) > 0
    
    
    async def test_emotion_detection_integration(
        self,
        chatterpi_orchestrator,
        mock_openai_client,
        mock_event_bus,
        mock_eyes_display
    ):
        """Test emotion detection and animation response."""
        orchestrator = chatterpi_orchestrator
        orchestrator.event_bus = mock_event_bus
        
        # Mock emotion detection response
        mock_emotion_response = {
            "emotion": "excited",
            "confidence": 0.9,
            "valence": 0.8,
            "arousal": 0.7
        }
        mock_openai_client.detect_emotion.return_value = mock_emotion_response
        
        # Process audio with emotion
        audio_data = np.random.random(16000).astype(np.float32)
        await orchestrator.process_audio_input(audio_data)
        
        # Check emotion events
        emotion_events = mock_event_bus.get_events("emotion_detected")
        assert len(emotion_events) > 0
        
        latest_emotion = emotion_events[-1]
        assert latest_emotion["data"]["emotion"] == "excited"
        assert latest_emotion["data"]["confidence"] == 0.9
        
        # Check eyes animation updated for emotion
        animation_events = mock_event_bus.get_events("animation_changed")
        assert len(animation_events) > 0
    
    
    async def test_speech_synthesis_coordination(
        self,
        chatterpi_orchestrator,
        mock_audio_system,
        mock_eyes_display,
        mock_event_bus
    ):
        """Test speech synthesis with synchronized animations."""
        orchestrator = chatterpi_orchestrator
        orchestrator.event_bus = mock_event_bus
        
        # Mock speech synthesis
        speech_text = "Hello! Welcome to our spooky Halloween display!"
        speech_audio = np.random.random(32000).astype(np.float32)  # 2 seconds
        
        # Start speech synthesis
        await orchestrator.synthesize_speech(speech_text)
        
        # Check speech events
        speech_events = mock_event_bus.get_events("speech_synthesis_started")
        assert len(speech_events) > 0
        
        # Check audio system was called
        assert mock_audio_system.play_audio.called
        
        # Check eyes animation synchronized
        animation_events = mock_event_bus.get_events("animation_changed")
        assert len(animation_events) > 0
        
        # Should have talking animation
        talking_animations = ["talking", "speaking", "mouth", "speech"]
        current_animation = str(mock_eyes_display.current_animation).lower()
        assert any(anim in current_animation for anim in talking_animations)


@pytest.mark.integration
class TestOrchestratorBehaviorIntegration:
    """Test orchestrator behavior system integration."""
    
    async def test_adaptive_behavior_selection(
        self,
        chatterpi_orchestrator,
        sample_face_detections,
        mock_event_bus
    ):
        """Test adaptive behavior based on detected audience."""
        orchestrator = chatterpi_orchestrator
        orchestrator.event_bus = mock_event_bus
        
        # Test different audience scenarios
        scenarios = [
            # Children present - should be welcoming/playful
            ([det for det in sample_face_detections if det.age_estimate == VisitorAge.CHILD],
             [BehaviorMode.WELCOMING, BehaviorMode.PLAYFUL]),
            
            # Adults only - can be spookier
            ([det for det in sample_face_detections if det.age_estimate == VisitorAge.ADULT],
             [BehaviorMode.SPOOKY, BehaviorMode.MYSTERIOUS]),
            
            # Mixed audience - balanced approach
            (sample_face_detections,
             [BehaviorMode.WELCOMING, BehaviorMode.INTERACTIVE]),
        ]
        
        for detections, expected_modes in scenarios:
            if not detections:
                continue
                
            # Process detections
            with patch.object(orchestrator.system_integrator, 'detect_faces',
                             return_value=detections):
                frame = np.zeros((480, 640, 3), dtype=np.uint8)
                await orchestrator.process_vision_frame(frame)
            
            # Allow behavior adaptation
            await orchestrator.update_behavior()
            
            # Check behavior mode is appropriate
            current_mode = orchestrator.current_behavior_mode
            assert current_mode in expected_modes or current_mode == BehaviorMode.INTERACTIVE, \
                f"Inappropriate behavior {current_mode} for audience"
            
            await asyncio.sleep(0.1)
    
    
    async def test_contextual_response_generation(
        self,
        chatterpi_orchestrator,
        mock_openai_client,
        sample_face_detections
    ):
        """Test contextual AI response generation."""
        orchestrator = chatterpi_orchestrator
        
        # Mock different audience contexts
        child_detections = [det for det in sample_face_detections 
                           if det.age_estimate == VisitorAge.CHILD]
        
        # Process child audience
        if child_detections:
            with patch.object(orchestrator.system_integrator, 'detect_faces',
                             return_value=child_detections):
                frame = np.zeros((480, 640, 3), dtype=np.uint8)
                await orchestrator.process_vision_frame(frame)
            
            # Generate contextual response
            audio_data = np.random.random(16000).astype(np.float32)
            await orchestrator.process_audio_input(audio_data)
            
            # Check OpenAI context includes audience information
            call_args = mock_openai_client.chat.completions.create.call_args
            if call_args:
                messages = call_args[1]["messages"] if len(call_args) > 1 else call_args[0]["messages"]
                
                # Should include context about children being present
                context_message = next(
                    (msg for msg in messages if "child" in msg.get("content", "").lower()),
                    None
                )
                assert context_message is not None, "Context should mention children"
    
    
    async def test_attention_priority_behavior(
        self,
        chatterpi_orchestrator,
        mock_servo_controller,
        mock_event_bus
    ):
        """Test behavior changes based on attention priorities."""
        orchestrator = chatterpi_orchestrator
        orchestrator.event_bus = mock_event_bus
        
        # Create high-priority target (child with costume)
        high_priority_face = FaceDetection(
            face_id=1,
            bbox=(300, 200, 350, 250),
            confidence=0.95,
            landmarks=[(325, 225)] * 5,
            age_estimate=VisitorAge.CHILD,
            costume=CostumeCategory.SUPERHERO,
            emotion=EmotionState.EXCITED,
            distance=1.0,
            tracking_zone=TrackingZone.INNER,
            last_seen=datetime.now(),
            tracking_history=[]
        )
        
        # Process high-priority target
        with patch.object(orchestrator.system_integrator, 'detect_faces',
                         return_value=[high_priority_face]):
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            await orchestrator.process_vision_frame(frame)
        
        # Check attention focused on high-priority target
        primary_target = orchestrator.get_primary_target()
        assert primary_target is not None
        assert primary_target.target_id == 1
        
        # Check servo moved toward target
        pan_pos = mock_servo_controller.get_position(0)
        tilt_pos = mock_servo_controller.get_position(1)
        
        # Should have moved from center toward target
        expected_servo = orchestrator.system_integrator.camera_to_servo_coords(325, 225)
        pan_error = abs(pan_pos - expected_servo["pan"])
        tilt_error = abs(tilt_pos - expected_servo["tilt"])
        
        assert pan_error < 200, f"Pan tracking error: {pan_error}"
        assert tilt_error < 200, f"Tilt tracking error: {tilt_error}"
        
        # Check attention events
        attention_events = mock_event_bus.get_events("attention_target_changed")
        assert len(attention_events) > 0


@pytest.mark.integration
@pytest.mark.performance
class TestOrchestratorPerformance:
    """Test orchestrator performance and resource management."""
    
    async def test_realtime_performance(
        self,
        chatterpi_orchestrator,
        sample_face_detections,
        performance_monitor,
        assert_performance
    ):
        """Test orchestrator maintains realtime performance."""
        orchestrator = chatterpi_orchestrator
        performance_monitor.start()
        
        # Run realtime simulation for 3 seconds
        start_time = time.time()
        frame_count = 0
        
        while time.time() - start_time < 3.0:
            # Generate synthetic frame
            frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
            
            # Mock face detection
            with patch.object(orchestrator.system_integrator, 'detect_faces',
                             return_value=sample_face_detections):
                await orchestrator.process_vision_frame(frame)
            
            # Update behavior
            await orchestrator.update_behavior()
            
            performance_monitor.record_frame()
            frame_count += 1
            
            # Target 30 FPS
            await asyncio.sleep(1.0 / 30)
        
        stats = performance_monitor.get_stats()
        
        # Performance requirements
        requirements = {
            "avg_fps": 25.0,  # Should maintain near 30 FPS
            "memory_growth_mb": {"max": 100},  # Limited memory growth
            "max_frame_time_ms": {"max": 100}  # No major frame drops
        }
        
        assert_performance(stats, requirements)
        logger.info(f"Realtime performance: {stats['avg_fps']:.1f} FPS, "
                   f"{stats['memory_growth_mb']:.1f}MB growth")
    
    
    async def test_concurrent_subsystem_performance(
        self,
        chatterpi_orchestrator,
        mock_audio_system,
        mock_eyes_display,
        sample_face_detections,
        performance_monitor
    ):
        """Test performance with concurrent subsystem operations."""
        orchestrator = chatterpi_orchestrator
        performance_monitor.start()
        
        # Start concurrent operations
        async def vision_processing():
            for _ in range(30):  # 1 second at 30 FPS
                frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
                with patch.object(orchestrator.system_integrator, 'detect_faces',
                                 return_value=sample_face_detections):
                    await orchestrator.process_vision_frame(frame)
                await asyncio.sleep(1.0 / 30)
        
        async def audio_processing():
            for _ in range(10):  # 10 audio chunks
                audio_data = np.random.random(1600).astype(np.float32)  # 0.1s chunks
                await orchestrator.process_audio_input(audio_data)
                await asyncio.sleep(0.1)
        
        async def behavior_updates():
            for _ in range(10):  # 10 Hz behavior updates
                await orchestrator.update_behavior()
                await asyncio.sleep(0.1)
        
        # Run all concurrently
        start_time = time.time()
        await asyncio.gather(
            vision_processing(),
            audio_processing(),
            behavior_updates()
        )
        end_time = time.time()
        
        total_time = end_time - start_time
        
        # Should complete in reasonable time (allowing some overhead)
        assert total_time < 2.0, f"Concurrent operations too slow: {total_time:.1f}s"
        
        # System should remain stable
        assert orchestrator.state in [SystemState.READY, SystemState.ACTIVE]
        
        logger.info(f"Concurrent operations completed in {total_time:.1f}s")
    
    
    async def test_memory_management_under_load(
        self,
        chatterpi_orchestrator,
        sample_face_detections,
        performance_monitor
    ):
        """Test memory management during extended operation."""
        orchestrator = chatterpi_orchestrator
        performance_monitor.start()
        
        # Run extended operation with varying load
        for cycle in range(100):
            # Vary the number of faces
            num_faces = (cycle % 5) + 1
            test_detections = sample_face_detections[:num_faces]
            
            # Process vision frame
            frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
            with patch.object(orchestrator.system_integrator, 'detect_faces',
                             return_value=test_detections):
                await orchestrator.process_vision_frame(frame)
            
            # Update behavior occasionally
            if cycle % 10 == 0:
                await orchestrator.update_behavior()
            
            # Process audio occasionally
            if cycle % 20 == 0:
                audio_data = np.random.random(1600).astype(np.float32)
                await orchestrator.process_audio_input(audio_data)
            
            performance_monitor.record_frame()
            await asyncio.sleep(0.01)  # 100 Hz
        
        stats = performance_monitor.get_stats()
        
        # Memory growth should be minimal
        assert stats["memory_growth_mb"] < 150, \
            f"Memory leak detected: {stats['memory_growth_mb']}MB growth"
        
        logger.info(f"Memory usage after 100 cycles: {stats['memory_growth_mb']}MB growth")


@pytest.mark.integration
class TestOrchestratorErrorHandling:
    """Test orchestrator error handling and recovery."""
    
    async def test_subsystem_failure_recovery(
        self,
        chatterpi_orchestrator,
        mock_servo_controller,
        mock_camera_system,
        mock_eyes_display
    ):
        """Test recovery from subsystem failures."""
        orchestrator = chatterpi_orchestrator
        
        # Test servo failure
        mock_servo_controller.is_connected = False
        await orchestrator.update_behavior()
        
        # Should detect failure and adapt
        assert orchestrator.state in [SystemState.DEGRADED, SystemState.CRITICAL]
        
        # Restore servo
        mock_servo_controller.is_connected = True
        
        # Should recover
        for _ in range(5):  # Give time to recover
            await orchestrator.update_behavior()
            await asyncio.sleep(0.1)
        
        assert orchestrator.state == SystemState.READY
    
    
    async def test_exception_handling_during_processing(
        self,
        chatterpi_orchestrator
    ):
        """Test exception handling doesn't crash system."""
        orchestrator = chatterpi_orchestrator
        
        # Cause exception in vision processing
        with patch.object(orchestrator.system_integrator, 'detect_faces',
                         side_effect=Exception("Simulated detection failure")):
            
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            
            # Should handle exception gracefully
            try:
                await orchestrator.process_vision_frame(frame)
            except Exception:
                pass  # Exception may be re-raised but shouldn't crash
            
            # System should remain operational
            assert orchestrator.state != SystemState.SHUTDOWN
            
            # Should be able to process normally after exception
            with patch.object(orchestrator.system_integrator, 'detect_faces',
                             return_value=[]):
                await orchestrator.process_vision_frame(frame)
    
    
    async def test_signal_handling(
        self,
        chatterpi_orchestrator
    ):
        """Test graceful shutdown on signals."""
        orchestrator = chatterpi_orchestrator
        
        # Setup signal handlers
        orchestrator.setup_signal_handlers()
        
        # Simulate SIGTERM
        original_handler = signal.signal(signal.SIGTERM, signal.SIG_DFL)
        
        try:
            # Trigger shutdown signal handling
            await orchestrator.handle_shutdown_signal(signal.SIGTERM, None)
            
            # Should initiate graceful shutdown
            assert orchestrator.state == SystemState.SHUTDOWN
            
        finally:
            # Restore original handler
            signal.signal(signal.SIGTERM, original_handler)


@pytest.mark.integration
@pytest.mark.slow
class TestOrchestratorLongRunning:
    """Test orchestrator during extended operation."""
    
    async def test_extended_operation_stability(
        self,
        chatterpi_orchestrator,
        sample_face_detections
    ):
        """Test stability during extended operation."""
        orchestrator = chatterpi_orchestrator
        
        start_time = time.time()
        cycle_count = 0
        error_count = 0
        
        # Run for 60 seconds
        while time.time() - start_time < 60.0:
            try:
                # Vary operations
                if cycle_count % 30 == 0:  # Every 3 seconds
                    # Change behavior mode
                    modes = list(BehaviorMode)
                    await orchestrator.set_behavior_mode(modes[cycle_count % len(modes)])
                
                if cycle_count % 10 == 0:  # Every 1 second
                    # Process vision
                    frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
                    with patch.object(orchestrator.system_integrator, 'detect_faces',
                                     return_value=sample_face_detections):
                        await orchestrator.process_vision_frame(frame)
                
                if cycle_count % 50 == 0:  # Every 5 seconds
                    # Process audio
                    audio_data = np.random.random(1600).astype(np.float32)
                    await orchestrator.process_audio_input(audio_data)
                
                # Regular behavior update
                await orchestrator.update_behavior()
                
                cycle_count += 1
                
            except Exception as e:
                error_count += 1
                logger.warning(f"Error in extended operation cycle {cycle_count}: {e}")
            
            await asyncio.sleep(0.1)  # 10 Hz
        
        # System should remain stable
        assert error_count < 20, f"Too many errors in extended run: {error_count}"
        assert orchestrator.state in [SystemState.READY, SystemState.ACTIVE]
        
        logger.info(f"Extended operation: {cycle_count} cycles, {error_count} errors")
    
    
    async def test_attention_target_persistence(
        self,
        chatterpi_orchestrator,
        sample_face_detections
    ):
        """Test attention target tracking over time."""
        orchestrator = chatterpi_orchestrator
        
        # Track same face over time
        persistent_face = sample_face_detections[0]
        target_positions = []
        
        for i in range(50):  # 5 seconds at 10 Hz
            # Slightly modify face position (simulating natural movement)
            x_offset = int(10 * np.sin(i * 0.2))
            y_offset = int(5 * np.cos(i * 0.3))
            
            modified_face = FaceDetection(
                face_id=persistent_face.face_id,
                bbox=(
                    persistent_face.bbox[0] + x_offset,
                    persistent_face.bbox[1] + y_offset,
                    persistent_face.bbox[2] + x_offset,
                    persistent_face.bbox[3] + y_offset
                ),
                confidence=persistent_face.confidence,
                landmarks=[(
                    persistent_face.landmarks[0][0] + x_offset,
                    persistent_face.landmarks[0][1] + y_offset
                )] * 5,
                age_estimate=persistent_face.age_estimate,
                costume=persistent_face.costume,
                emotion=persistent_face.emotion,
                distance=persistent_face.distance,
                tracking_zone=persistent_face.tracking_zone,
                last_seen=datetime.now(),
                tracking_history=[]
            )
            
            # Process detection
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            with patch.object(orchestrator.system_integrator, 'detect_faces',
                             return_value=[modified_face]):
                await orchestrator.process_vision_frame(frame)
            
            # Record target position
            primary_target = orchestrator.get_primary_target()
            if primary_target:
                target_positions.append({
                    "cycle": i,
                    "target_id": primary_target.target_id,
                    "position": (primary_target.position.x, primary_target.position.y)
                })
            
            await asyncio.sleep(0.1)
        
        # Should maintain consistent tracking of same target
        consistent_tracking = all(
            pos["target_id"] == persistent_face.face_id 
            for pos in target_positions
        )
        
        assert consistent_tracking, "Failed to maintain consistent target tracking"
        assert len(target_positions) > 40, "Lost tracking too many times"
        
        logger.info(f"Maintained tracking for {len(target_positions)}/50 cycles")