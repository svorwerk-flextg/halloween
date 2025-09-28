"""
ChatterPi System Integration Tests
==================================

Comprehensive tests for the complete ChatterPi system integration,
covering all subsystems and their interactions.
"""

import asyncio
import pytest
import logging
import time
from datetime import datetime, timedelta
from typing import Dict, Any, List
import numpy as np

from chatterpi_ai.core.models import (
    Position3D, FaceDetection, VisitorAge, CostumeCategory,
    EmotionState, InteractionMode, TrackingZone, AttentionTarget,
    SystemState, BehaviorMode
)

logger = logging.getLogger(__name__)


@pytest.mark.integration
class TestSystemIntegration:
    """Test complete system integration and data flow."""
    
    async def test_system_startup_shutdown(self, mock_system_integrator):
        """Test system can start up and shut down cleanly."""
        integrator = mock_system_integrator
        
        # System should be initialized
        assert integrator.is_initialized
        assert integrator.state == SystemState.READY
        
        # All subsystems should be available
        assert integrator.servo_controller is not None
        assert integrator.camera_system is not None
        assert integrator.eyes_display is not None
        assert integrator.audio_system is not None
        
        # Test shutdown
        await integrator.shutdown()
        assert integrator.state == SystemState.SHUTDOWN
    
    
    async def test_emergency_stop_propagation(
        self, 
        mock_system_integrator,
        mock_servo_controller,
        mock_eyes_display,
        wait_for_condition
    ):
        """Test emergency stop propagates through all systems."""
        integrator = mock_system_integrator
        
        # Trigger emergency stop
        await integrator.emergency_stop()
        
        # Wait for stop to propagate
        stopped = await wait_for_condition(
            lambda: mock_servo_controller.emergency_stop == True,
            timeout=1.0
        )
        assert stopped, "Emergency stop did not propagate to servos"
        
        # System should be in emergency state
        assert integrator.state == SystemState.EMERGENCY
        
        # All motion should be stopped
        assert mock_servo_controller.emergency_stop
        
        # Eyes should show emergency animation
        assert mock_eyes_display.current_animation in ["emergency", "stop", "alert"]
    
    
    async def test_full_detection_to_movement_pipeline(
        self,
        mock_system_integrator, 
        sample_face_detections,
        mock_servo_controller,
        mock_eyes_display,
        wait_for_condition
    ):
        """Test complete pipeline from face detection to servo movement."""
        integrator = mock_system_integrator
        
        # Process face detections
        await integrator.process_detections(sample_face_detections)
        
        # Wait for processing to complete
        await asyncio.sleep(0.2)
        
        # Check that attention targets were created
        targets = integrator.get_attention_targets()
        assert len(targets) > 0, "No attention targets created"
        
        # Check that primary target was selected
        primary_target = integrator.get_primary_target()
        assert primary_target is not None, "No primary target selected"
        
        # Verify servo movement occurred
        # Child with costume should get priority
        child_target = next((t for t in targets if t.age == VisitorAge.CHILD), None)
        if child_target:
            assert primary_target.target_id == child_target.target_id
        
        # Check servo positions changed from center
        pan_pos = mock_servo_controller.get_position(0)
        tilt_pos = mock_servo_controller.get_position(1)
        
        # Positions should have moved from center (1500)
        assert abs(pan_pos - 1500) > 50 or abs(tilt_pos - 1500) > 50, \
            "Servos did not move from center position"
    
    
    async def test_attention_priority_system(
        self,
        mock_system_integrator,
        sample_face_detections
    ):
        """Test attention priority scoring and target selection."""
        integrator = mock_system_integrator
        
        # Create additional test cases for priority
        adult_no_costume = FaceDetection(
            face_id=3,
            bbox=(400, 200, 450, 250),
            confidence=0.9,
            landmarks=[(420, 220), (430, 220), (425, 230), (415, 240), (435, 240)],
            age_estimate=VisitorAge.ADULT,
            costume=CostumeCategory.NONE,
            emotion=EmotionState.FRIENDLY,
            distance=3.0,
            tracking_zone=TrackingZone.OUTER,
            last_seen=datetime.now(),
            tracking_history=[]
        )
        
        child_with_costume = FaceDetection(
            face_id=4,
            bbox=(200, 100, 250, 150),
            confidence=0.92,
            landmarks=[(220, 120), (230, 120), (225, 130), (215, 140), (235, 140)],
            age_estimate=VisitorAge.CHILD,
            costume=CostumeCategory.SUPERHERO,
            emotion=EmotionState.EXCITED,
            distance=1.2,
            tracking_zone=TrackingZone.INNER,
            last_seen=datetime.now(),
            tracking_history=[]
        )
        
        all_detections = sample_face_detections + [adult_no_costume, child_with_costume]
        
        # Process all detections
        await integrator.process_detections(all_detections)
        
        # Get attention targets
        targets = integrator.get_attention_targets()
        primary_target = integrator.get_primary_target()
        
        # Child with costume and close proximity should have highest priority
        assert primary_target.target_id == 4, \
            f"Expected child with costume (id=4), got id={primary_target.target_id}"
        
        # Verify priority calculation
        child_target = next(t for t in targets if t.target_id == 4)
        adult_target = next(t for t in targets if t.target_id == 3)
        
        assert child_target.priority > adult_target.priority, \
            "Child with costume should have higher priority than adult without"
    
    
    async def test_coordinate_transformation_accuracy(
        self,
        mock_system_integrator,
        test_config
    ):
        """Test coordinate transformation from camera to servo space."""
        integrator = mock_system_integrator
        vision_config = test_config["vision"]
        
        # Test center of frame
        camera_x = vision_config["resolution"][0] // 2  # 320
        camera_y = vision_config["resolution"][1] // 2  # 240
        
        servo_coords = integrator.camera_to_servo_coords(camera_x, camera_y)
        
        # Center should map to servo center (1500)
        assert abs(servo_coords["pan"] - 1500) < 50, \
            f"Center pan should be ~1500, got {servo_coords['pan']}"
        assert abs(servo_coords["tilt"] - 1500) < 50, \
            f"Center tilt should be ~1500, got {servo_coords['tilt']}"
        
        # Test corners
        corners = [
            (0, 0),  # Top-left
            (vision_config["resolution"][0], 0),  # Top-right
            (0, vision_config["resolution"][1]),  # Bottom-left
            (vision_config["resolution"][0], vision_config["resolution"][1])  # Bottom-right
        ]
        
        for x, y in corners:
            coords = integrator.camera_to_servo_coords(x, y)
            
            # Should be within servo limits
            assert 500 <= coords["pan"] <= 2500, \
                f"Pan {coords['pan']} outside limits for corner ({x}, {y})"
            assert 500 <= coords["tilt"] <= 2500, \
                f"Tilt {coords['tilt']} outside limits for corner ({x}, {y})"
    
    
    async def test_behavior_mode_transitions(
        self,
        mock_system_integrator,
        mock_eyes_display
    ):
        """Test behavior mode transitions and their effects."""
        integrator = mock_system_integrator
        
        # Test different behavior modes
        modes_to_test = [
            BehaviorMode.WELCOMING,
            BehaviorMode.INTERACTIVE, 
            BehaviorMode.SPOOKY,
            BehaviorMode.PLAYFUL,
            BehaviorMode.IDLE
        ]
        
        for mode in modes_to_test:
            await integrator.set_behavior_mode(mode)
            
            # Allow mode to take effect
            await asyncio.sleep(0.1)
            
            # Verify mode was set
            assert integrator.current_behavior_mode == mode
            
            # Check that eyes animation changed appropriately
            expected_animations = {
                BehaviorMode.WELCOMING: ["welcome", "friendly", "happy"],
                BehaviorMode.INTERACTIVE: ["attentive", "engaged", "tracking"],
                BehaviorMode.SPOOKY: ["spooky", "scary", "mysterious"],
                BehaviorMode.PLAYFUL: ["playful", "excited", "bouncy"],
                BehaviorMode.IDLE: ["idle", "blink", "sleep"]
            }
            
            if mode in expected_animations:
                current_animation = mock_eyes_display.current_animation
                assert any(anim in str(current_animation).lower() 
                          for anim in expected_animations[mode]), \
                    f"Animation '{current_animation}' not appropriate for mode {mode}"
    
    
    async def test_graceful_degradation(
        self,
        mock_system_integrator,
        mock_servo_controller,
        mock_camera,
        mock_eyes_display
    ):
        """Test system handles subsystem failures gracefully."""
        integrator = mock_system_integrator
        
        # Test servo failure
        mock_servo_controller.is_connected = False
        
        # System should continue operating
        await integrator.update()
        assert integrator.state in [SystemState.DEGRADED, SystemState.READY]
        
        # Test camera failure
        mock_camera.is_connected = False
        
        await integrator.update()
        assert integrator.state in [SystemState.DEGRADED, SystemState.CRITICAL]
        
        # Test eyes failure
        mock_eyes_display.is_connected = False
        
        await integrator.update()
        # System should still function but be degraded
        assert integrator.state != SystemState.SHUTDOWN
        
        # Restore systems
        mock_servo_controller.is_connected = True
        mock_camera.is_connected = True
        mock_eyes_display.is_connected = True
        
        await integrator.update()
        # Should eventually recover to ready state
        for _ in range(5):  # Give time to recover
            await integrator.update()
            await asyncio.sleep(0.1)
        
        assert integrator.state == SystemState.READY
    
    
    async def test_concurrent_operations(
        self,
        mock_system_integrator,
        sample_face_detections,
        mock_audio_system
    ):
        """Test system handles concurrent operations correctly."""
        integrator = mock_system_integrator
        
        # Start multiple concurrent operations
        tasks = []
        
        # Vision processing
        tasks.append(
            asyncio.create_task(integrator.process_detections(sample_face_detections))
        )
        
        # Audio processing
        tasks.append(
            asyncio.create_task(mock_audio_system.start_recording())
        )
        
        # Behavior updates
        tasks.append(
            asyncio.create_task(integrator.set_behavior_mode(BehaviorMode.INTERACTIVE))
        )
        
        # System updates
        tasks.append(
            asyncio.create_task(integrator.update())
        )
        
        # Wait for all to complete
        await asyncio.gather(*tasks)
        
        # System should remain stable
        assert integrator.state in [SystemState.READY, SystemState.ACTIVE]
        
        # All operations should have completed successfully
        assert len(integrator.get_attention_targets()) > 0
        assert integrator.current_behavior_mode == BehaviorMode.INTERACTIVE


@pytest.mark.integration
@pytest.mark.performance
class TestPerformanceIntegration:
    """Test system performance under load."""
    
    async def test_frame_rate_performance(
        self,
        mock_system_integrator,
        sample_face_detections,
        performance_monitor,
        assert_performance
    ):
        """Test system maintains target frame rates."""
        integrator = mock_system_integrator
        performance_monitor.start()
        
        # Run detection processing for 2 seconds
        start_time = time.time()
        frame_count = 0
        
        while time.time() - start_time < 2.0:
            await integrator.process_detections(sample_face_detections)
            performance_monitor.record_frame()
            frame_count += 1
            
            # Simulate 30 FPS timing
            await asyncio.sleep(1.0 / 30)
        
        stats = performance_monitor.get_stats()
        
        # Assert performance requirements
        requirements = {
            "avg_fps": 25.0,  # Should maintain close to 30 FPS
            "memory_growth_mb": {"max": 50},  # No major memory leaks
            "max_frame_time_ms": {"max": 50}  # No frame drops > 50ms
        }
        
        assert_performance(stats, requirements)
        
        # Log performance stats
        logger.info(f"Performance stats: {stats}")
    
    
    async def test_memory_leak_detection(
        self,
        mock_system_integrator,
        sample_face_detections,
        performance_monitor
    ):
        """Test for memory leaks during extended operation."""
        integrator = mock_system_integrator
        performance_monitor.start()
        
        # Run for extended period with varying load
        for cycle in range(50):  # 50 cycles
            # Vary number of faces
            num_faces = (cycle % 5) + 1
            test_detections = sample_face_detections[:num_faces]
            
            await integrator.process_detections(test_detections)
            await integrator.update()
            
            # Record memory usage
            performance_monitor.record_frame()
            
            # Small delay
            await asyncio.sleep(0.02)
        
        stats = performance_monitor.get_stats()
        
        # Memory growth should be minimal
        assert stats["memory_growth_mb"] < 100, \
            f"Memory leak detected: {stats['memory_growth_mb']}MB growth"
        
        logger.info(f"Memory usage after 50 cycles: {stats['memory_growth_mb']}MB growth")
    
    
    async def test_high_load_stability(
        self,
        mock_system_integrator,
        sample_face_detections,
        performance_monitor
    ):
        """Test system stability under high processing load."""
        integrator = mock_system_integrator
        performance_monitor.start()
        
        # Create high load scenario
        many_faces = []
        for i in range(10):  # 10 simultaneous faces
            face = FaceDetection(
                face_id=i + 100,
                bbox=(i * 50, i * 30, (i * 50) + 100, (i * 30) + 100),
                confidence=0.8,
                landmarks=[(i * 50 + 50, i * 30 + 50)] * 5,
                age_estimate=VisitorAge.CHILD if i % 2 else VisitorAge.ADULT,
                costume=list(CostumeCategory)[i % len(CostumeCategory)],
                emotion=list(EmotionState)[i % len(EmotionState)],
                distance=1.0 + i * 0.5,
                tracking_zone=TrackingZone.INNER,
                last_seen=datetime.now(),
                tracking_history=[]
            )
            many_faces.append(face)
        
        # Process high load for 1 second
        start_time = time.time()
        error_count = 0
        
        while time.time() - start_time < 1.0:
            try:
                await integrator.process_detections(many_faces)
                await integrator.update()
                performance_monitor.record_frame()
            except Exception as e:
                error_count += 1
                logger.warning(f"Error during high load: {e}")
            
            await asyncio.sleep(0.01)  # 100 FPS attempt
        
        stats = performance_monitor.get_stats()
        
        # System should remain stable
        assert error_count < 5, f"Too many errors under high load: {error_count}"
        assert stats["avg_fps"] > 10, f"Frame rate too low: {stats['avg_fps']}"
        
        # System should still be responsive
        assert integrator.state in [SystemState.READY, SystemState.ACTIVE]
        
        logger.info(f"High load test: {error_count} errors, {stats['avg_fps']:.1f} FPS")


@pytest.mark.integration
class TestSafetyIntegration:
    """Test safety systems and emergency procedures."""
    
    async def test_safety_limits_enforcement(
        self,
        mock_system_integrator,
        mock_servo_controller
    ):
        """Test servo safety limits are enforced."""
        integrator = mock_system_integrator
        
        # Try to move servos beyond safe limits
        extreme_positions = [
            {"pan": 0, "tilt": 1500},     # Pan too low
            {"pan": 3000, "tilt": 1500},  # Pan too high
            {"pan": 1500, "tilt": 0},     # Tilt too low
            {"pan": 1500, "tilt": 3000},  # Tilt too high
        ]
        
        for pos in extreme_positions:
            await integrator.move_to_position(pos["pan"], pos["tilt"])
            
            # Check positions are clamped to safe limits
            actual_pan = mock_servo_controller.get_position(0)
            actual_tilt = mock_servo_controller.get_position(1)
            
            assert 500 <= actual_pan <= 2500, \
                f"Pan position {actual_pan} outside safety limits"
            assert 500 <= actual_tilt <= 2500, \
                f"Tilt position {actual_tilt} outside safety limits"
    
    
    async def test_emergency_stop_responsiveness(
        self,
        mock_system_integrator,
        mock_servo_controller
    ):
        """Test emergency stop responds quickly."""
        integrator = mock_system_integrator
        
        # Start movement
        await integrator.move_to_position(2000, 2000)
        
        # Trigger emergency stop and measure response time
        start_time = time.time()
        await integrator.emergency_stop()
        stop_time = time.time()
        
        response_time = stop_time - start_time
        
        # Should stop within 100ms
        assert response_time < 0.1, \
            f"Emergency stop too slow: {response_time:.3f}s"
        
        # Servos should be stopped
        assert mock_servo_controller.emergency_stop
        assert integrator.state == SystemState.EMERGENCY
    
    
    async def test_automatic_safety_recovery(
        self,
        mock_system_integrator,
        mock_servo_controller
    ):
        """Test system can recover from emergency state safely."""
        integrator = mock_system_integrator
        
        # Trigger emergency stop
        await integrator.emergency_stop()
        assert integrator.state == SystemState.EMERGENCY
        
        # Reset emergency
        await integrator.reset_emergency()
        
        # System should return to safe state
        assert integrator.state == SystemState.READY
        assert not mock_servo_controller.emergency_stop
        
        # Should be able to move again (to center position only initially)
        await integrator.move_to_position(1500, 1500)
        
        # Verify movement worked
        assert mock_servo_controller.get_position(0) == 1500
        assert mock_servo_controller.get_position(1) == 1500


@pytest.mark.integration  
@pytest.mark.slow
class TestLongRunningIntegration:
    """Test system behavior during extended operation."""
    
    async def test_extended_operation_stability(
        self,
        mock_system_integrator,
        sample_face_detections
    ):
        """Test system stability during extended operation."""
        integrator = mock_system_integrator
        
        # Run for 30 seconds with varying conditions
        start_time = time.time()
        cycle_count = 0
        error_count = 0
        
        while time.time() - start_time < 30.0:
            try:
                # Vary the test conditions
                if cycle_count % 10 == 0:
                    # Change behavior mode
                    modes = list(BehaviorMode)
                    await integrator.set_behavior_mode(modes[cycle_count % len(modes)])
                
                if cycle_count % 5 == 0:
                    # Process face detections
                    await integrator.process_detections(sample_face_detections)
                
                # Regular update
                await integrator.update()
                
                cycle_count += 1
                
            except Exception as e:
                error_count += 1
                logger.warning(f"Error in extended operation cycle {cycle_count}: {e}")
            
            await asyncio.sleep(0.1)  # 10 Hz update rate
        
        # System should remain stable
        assert error_count < 10, f"Too many errors in extended run: {error_count}"
        assert integrator.state in [SystemState.READY, SystemState.ACTIVE]
        
        logger.info(f"Extended operation: {cycle_count} cycles, {error_count} errors")
    
    
    async def test_continuous_tracking_accuracy(
        self,
        mock_system_integrator,
        mock_servo_controller
    ):
        """Test tracking accuracy over continuous operation."""
        integrator = mock_system_integrator
        
        # Create moving target simulation
        start_time = time.time()
        position_errors = []
        
        while time.time() - start_time < 5.0:  # 5 second test
            # Simulate moving target (circular motion)
            t = time.time() - start_time
            center_x, center_y = 320, 240  # Camera center
            radius = 100
            
            target_x = center_x + radius * np.cos(t)  # Circular motion
            target_y = center_y + radius * np.sin(t)
            
            # Create detection for this position
            moving_face = FaceDetection(
                face_id=999,
                bbox=(int(target_x - 25), int(target_y - 25), 
                      int(target_x + 25), int(target_y + 25)),
                confidence=0.9,
                landmarks=[(int(target_x), int(target_y))] * 5,
                age_estimate=VisitorAge.CHILD,
                costume=CostumeCategory.SUPERHERO,
                emotion=EmotionState.EXCITED,
                distance=1.5,
                tracking_zone=TrackingZone.INNER,
                last_seen=datetime.now(),
                tracking_history=[]
            )
            
            # Process detection
            await integrator.process_detections([moving_face])
            
            # Check servo positions match target
            expected_servo = integrator.camera_to_servo_coords(target_x, target_y)
            actual_pan = mock_servo_controller.get_position(0)
            actual_tilt = mock_servo_controller.get_position(1)
            
            pan_error = abs(actual_pan - expected_servo["pan"])
            tilt_error = abs(actual_tilt - expected_servo["tilt"])
            
            position_errors.append({"pan": pan_error, "tilt": tilt_error})
            
            await asyncio.sleep(0.033)  # ~30 FPS
        
        # Calculate tracking accuracy
        avg_pan_error = sum(e["pan"] for e in position_errors) / len(position_errors)
        avg_tilt_error = sum(e["tilt"] for e in position_errors) / len(position_errors)
        
        # Tracking should be reasonably accurate
        assert avg_pan_error < 100, f"Pan tracking error too high: {avg_pan_error}"
        assert avg_tilt_error < 100, f"Tilt tracking error too high: {avg_tilt_error}"
        
        logger.info(f"Tracking accuracy: Pan ±{avg_pan_error:.1f}, Tilt ±{avg_tilt_error:.1f}")