"""
ChatterPi Vision to Servo Pipeline Tests
========================================

Tests for the complete vision-to-servo pipeline including:
- Face detection and tracking
- Coordinate transformation
- Servo control and movement
- Smoothing and interpolation
- Priority-based attention system
"""

import asyncio
import pytest
import logging
import time
import math
from datetime import datetime, timedelta
from typing import Dict, Any, List, Tuple
import numpy as np

from chatterpi_ai.core.models import (
    Position3D, FaceDetection, VisitorAge, CostumeCategory,
    EmotionState, InteractionMode, TrackingZone, AttentionTarget,
    SystemState, BehaviorMode
)

logger = logging.getLogger(__name__)


@pytest.mark.integration
class TestVisionServoBasic:
    """Basic vision to servo pipeline tests."""
    
    async def test_single_face_tracking(
        self,
        mock_system_integrator,
        mock_servo_controller
    ):
        """Test tracking a single face through the pipeline."""
        integrator = mock_system_integrator
        
        # Create face detection in different positions
        positions = [
            (320, 240),  # Center
            (160, 120),  # Top-left quadrant
            (480, 360),  # Bottom-right quadrant
            (320, 120),  # Top center
            (320, 360),  # Bottom center
        ]
        
        for i, (x, y) in enumerate(positions):
            face = FaceDetection(
                face_id=1,
                bbox=(x - 50, y - 50, x + 50, y + 50),
                confidence=0.9,
                landmarks=[(x, y)] * 5,
                age_estimate=VisitorAge.CHILD,
                costume=CostumeCategory.SUPERHERO,
                emotion=EmotionState.EXCITED,
                distance=1.5,
                tracking_zone=TrackingZone.INNER,
                last_seen=datetime.now(),
                tracking_history=[]
            )
            
            # Process detection
            await integrator.process_detections([face])
            
            # Allow movement to complete
            await asyncio.sleep(0.1)
            
            # Check servo positions
            pan_pos = mock_servo_controller.get_position(0)
            tilt_pos = mock_servo_controller.get_position(1)
            
            # Verify positions are within valid range
            assert 500 <= pan_pos <= 2500, f"Pan {pan_pos} out of range for position {i}"
            assert 500 <= tilt_pos <= 2500, f"Tilt {tilt_pos} out of range for position {i}"
            
            # For center position, should be near center servo position
            if x == 320 and y == 240:
                assert abs(pan_pos - 1500) < 100, \
                    f"Center tracking pan error: {abs(pan_pos - 1500)}"
                assert abs(tilt_pos - 1500) < 100, \
                    f"Center tracking tilt error: {abs(tilt_pos - 1500)}"
    
    
    async def test_coordinate_transformation_accuracy(
        self,
        mock_system_integrator,
        test_config
    ):
        """Test camera to servo coordinate transformation accuracy."""
        integrator = mock_system_integrator
        vision_config = test_config["vision"]
        width, height = vision_config["resolution"]
        
        # Test known coordinate mappings
        test_cases = [
            # (camera_x, camera_y, expected_behavior)
            (0, 0, "left_up"),           # Top-left
            (width, 0, "right_up"),      # Top-right  
            (0, height, "left_down"),    # Bottom-left
            (width, height, "right_down"), # Bottom-right
            (width // 2, height // 2, "center"),  # Center
        ]
        
        center_pan, center_tilt = 1500, 1500
        
        for cam_x, cam_y, expected in test_cases:
            servo_coords = integrator.camera_to_servo_coords(cam_x, cam_y)
            pan, tilt = servo_coords["pan"], servo_coords["tilt"]
            
            # Check bounds
            assert 500 <= pan <= 2500, f"Pan {pan} out of bounds for {expected}"
            assert 500 <= tilt <= 2500, f"Tilt {tilt} out of bounds for {expected}"
            
            # Check directional correctness
            if expected == "center":
                assert abs(pan - center_pan) < 100, f"Center pan error: {pan}"
                assert abs(tilt - center_tilt) < 100, f"Center tilt error: {tilt}"
            elif expected == "left_up":
                assert pan < center_pan, f"Left should be < center pan: {pan}"
                assert tilt < center_tilt, f"Up should be < center tilt: {tilt}"
            elif expected == "right_up":
                assert pan > center_pan, f"Right should be > center pan: {pan}"
                assert tilt < center_tilt, f"Up should be < center tilt: {tilt}"
            elif expected == "left_down":
                assert pan < center_pan, f"Left should be < center pan: {pan}"
                assert tilt > center_tilt, f"Down should be > center tilt: {tilt}"
            elif expected == "right_down":
                assert pan > center_pan, f"Right should be > center pan: {pan}"
                assert tilt > center_tilt, f"Down should be > center tilt: {tilt}"
    
    
    async def test_distance_based_tracking_zones(
        self,
        mock_system_integrator
    ):
        """Test tracking behavior based on distance zones."""
        integrator = mock_system_integrator
        
        # Test faces at different distances
        distance_tests = [
            (0.5, TrackingZone.INNER, "should_track_eyes_and_head"),
            (1.5, TrackingZone.INNER, "should_track_eyes_and_head"),
            (3.0, TrackingZone.OUTER, "should_track_head_only"),
            (5.0, TrackingZone.PERIPHERAL, "should_not_track"),
            (10.0, TrackingZone.OUT_OF_RANGE, "should_ignore"),
        ]
        
        for distance, expected_zone, behavior in distance_tests:
            face = FaceDetection(
                face_id=1,
                bbox=(300, 200, 350, 250),
                confidence=0.9,
                landmarks=[(325, 225)] * 5,
                age_estimate=VisitorAge.ADULT,
                costume=CostumeCategory.NONE,
                emotion=EmotionState.FRIENDLY,
                distance=distance,
                tracking_zone=expected_zone,
                last_seen=datetime.now(),
                tracking_history=[]
            )
            
            # Process detection
            await integrator.process_detections([face])
            
            # Check tracking zone assignment
            targets = integrator.get_attention_targets()
            if targets:
                target = targets[0]
                assert target.tracking_zone == expected_zone, \
                    f"Distance {distance}m should be in zone {expected_zone}, got {target.tracking_zone}"
                
                # Check tracking behavior based on zone
                if expected_zone == TrackingZone.OUT_OF_RANGE:
                    assert len(targets) == 0 or target.priority == 0, \
                        "Out of range faces should not be tracked"
                elif expected_zone == TrackingZone.PERIPHERAL:
                    assert target.priority < 0.5, \
                        "Peripheral faces should have low priority"
                elif expected_zone == TrackingZone.INNER:
                    assert target.priority >= 1.0, \
                        "Inner zone faces should have high priority"


@pytest.mark.integration
class TestVisionServoAdvanced:
    """Advanced vision to servo pipeline tests."""
    
    async def test_multiple_face_priority_tracking(
        self,
        mock_system_integrator,
        mock_servo_controller
    ):
        """Test priority-based tracking with multiple faces."""
        integrator = mock_system_integrator
        
        # Create faces with different priorities
        faces = [
            # Adult, no costume, far (low priority)
            FaceDetection(
                face_id=1,
                bbox=(100, 100, 150, 150),
                confidence=0.8,
                landmarks=[(125, 125)] * 5,
                age_estimate=VisitorAge.ADULT,
                costume=CostumeCategory.NONE,
                emotion=EmotionState.FRIENDLY,
                distance=4.0,
                tracking_zone=TrackingZone.OUTER,
                last_seen=datetime.now(),
                tracking_history=[]
            ),
            # Child, costume, close (high priority)
            FaceDetection(
                face_id=2,
                bbox=(300, 200, 350, 250),
                confidence=0.95,
                landmarks=[(325, 225)] * 5,
                age_estimate=VisitorAge.CHILD,
                costume=CostumeCategory.SUPERHERO,
                emotion=EmotionState.EXCITED,
                distance=1.2,
                tracking_zone=TrackingZone.INNER,
                last_seen=datetime.now(),
                tracking_history=[]
            ),
            # Teen, costume, medium distance (medium priority)
            FaceDetection(
                face_id=3,
                bbox=(500, 300, 550, 350),
                confidence=0.9,
                landmarks=[(525, 325)] * 5,
                age_estimate=VisitorAge.TEEN,
                costume=CostumeCategory.PIRATE,
                emotion=EmotionState.PLAYFUL,
                distance=2.5,
                tracking_zone=TrackingZone.OUTER,
                last_seen=datetime.now(),
                tracking_history=[]
            ),
        ]
        
        # Process all faces
        await integrator.process_detections(faces)
        
        # Check that child with costume gets priority
        primary_target = integrator.get_primary_target()
        assert primary_target is not None, "No primary target selected"
        assert primary_target.target_id == 2, \
            f"Child with costume should be primary target, got {primary_target.target_id}"
        
        # Check servo position moved toward high-priority target
        pan_pos = mock_servo_controller.get_position(0)
        tilt_pos = mock_servo_controller.get_position(1)
        
        # Should be tracking toward the child (face_id=2, position around 325, 225)
        expected_servo = integrator.camera_to_servo_coords(325, 225)
        
        pan_error = abs(pan_pos - expected_servo["pan"])
        tilt_error = abs(tilt_pos - expected_servo["tilt"])
        
        assert pan_error < 200, f"Pan tracking error too large: {pan_error}"
        assert tilt_error < 200, f"Tilt tracking error too large: {tilt_error}"
    
    
    async def test_smooth_tracking_movement(
        self,
        mock_system_integrator,
        mock_servo_controller,
        performance_monitor
    ):
        """Test smooth servo movement during tracking."""
        integrator = mock_system_integrator
        performance_monitor.start()
        
        # Create a sequence of face positions (simulating movement)
        positions = []
        steps = 20
        start_x, start_y = 200, 200
        end_x, end_y = 400, 300
        
        for i in range(steps):
            t = i / (steps - 1)  # 0 to 1
            # Use smooth interpolation
            smooth_t = 0.5 * (1 - math.cos(math.pi * t))  # Smooth curve
            x = start_x + (end_x - start_x) * smooth_t
            y = start_y + (end_y - start_y) * smooth_t
            positions.append((x, y))
        
        servo_positions = []
        
        for i, (x, y) in enumerate(positions):
            face = FaceDetection(
                face_id=1,
                bbox=(int(x - 25), int(y - 25), int(x + 25), int(y + 25)),
                confidence=0.9,
                landmarks=[(int(x), int(y))] * 5,
                age_estimate=VisitorAge.CHILD,
                costume=CostumeCategory.SUPERHERO,
                emotion=EmotionState.EXCITED,
                distance=1.5,
                tracking_zone=TrackingZone.INNER,
                last_seen=datetime.now(),
                tracking_history=[]
            )
            
            await integrator.process_detections([face])
            
            # Record servo positions
            pan = mock_servo_controller.get_position(0)
            tilt = mock_servo_controller.get_position(1)
            servo_positions.append((pan, tilt))
            
            performance_monitor.record_frame()
            await asyncio.sleep(0.05)  # 20 FPS
        
        # Analyze movement smoothness
        pan_changes = []
        tilt_changes = []
        
        for i in range(1, len(servo_positions)):
            prev_pan, prev_tilt = servo_positions[i - 1]
            curr_pan, curr_tilt = servo_positions[i]
            
            pan_changes.append(abs(curr_pan - prev_pan))
            tilt_changes.append(abs(curr_tilt - prev_tilt))
        
        # Movement should be smooth (no large jumps)
        max_pan_change = max(pan_changes) if pan_changes else 0
        max_tilt_change = max(tilt_changes) if tilt_changes else 0
        
        assert max_pan_change < 300, f"Pan movement too jerky: {max_pan_change}"
        assert max_tilt_change < 300, f"Tilt movement too jerky: {max_tilt_change}"
        
        # Average change should be reasonable
        avg_pan_change = sum(pan_changes) / len(pan_changes) if pan_changes else 0
        avg_tilt_change = sum(tilt_changes) / len(tilt_changes) if tilt_changes else 0
        
        assert avg_pan_change > 10, "Pan movement too small (not tracking)"
        assert avg_tilt_change > 5, "Tilt movement too small (not tracking)"
        
        logger.info(f"Smooth tracking: Pan Δ={avg_pan_change:.1f}±{max_pan_change}, "
                   f"Tilt Δ={avg_tilt_change:.1f}±{max_tilt_change}")
    
    
    async def test_tracking_prediction_and_interpolation(
        self,
        mock_system_integrator,
        mock_servo_controller
    ):
        """Test tracking prediction for fast-moving targets."""
        integrator = mock_system_integrator
        
        # Simulate fast horizontal movement
        movement_speed = 50  # pixels per frame
        start_time = time.time()
        
        for frame in range(10):
            # Fast moving target
            x = 100 + frame * movement_speed
            y = 240  # Constant y
            
            if x > 640:  # Off screen
                break
            
            face = FaceDetection(
                face_id=1,
                bbox=(int(x - 25), int(y - 25), int(x + 25), int(y + 25)),
                confidence=0.9,
                landmarks=[(int(x), int(y))] * 5,
                age_estimate=VisitorAge.CHILD,
                costume=CostumeCategory.SUPERHERO,
                emotion=EmotionState.EXCITED,
                distance=1.5,
                tracking_zone=TrackingZone.INNER,
                last_seen=datetime.now(),
                tracking_history=[],
                velocity=(movement_speed, 0) if hasattr(FaceDetection, 'velocity') else None
            )
            
            await integrator.process_detections([face])
            
            # Check servo follows movement
            pan_pos = mock_servo_controller.get_position(0)
            expected_servo = integrator.camera_to_servo_coords(x, y)
            
            # Should be tracking in correct direction
            if frame > 2:  # After initial frames
                pan_error = abs(pan_pos - expected_servo["pan"])
                assert pan_error < 500, f"Tracking error too large for fast movement: {pan_error}"
            
            await asyncio.sleep(0.033)  # 30 FPS
        
        # Final position should be reasonably close to last known position
        final_pan = mock_servo_controller.get_position(0)
        last_x = 100 + (frame - 1) * movement_speed
        expected_final = integrator.camera_to_servo_coords(last_x, y)
        
        final_error = abs(final_pan - expected_final["pan"])
        assert final_error < 300, f"Final tracking position error: {final_error}"
    
    
    async def test_lost_target_behavior(
        self,
        mock_system_integrator,
        mock_servo_controller
    ):
        """Test behavior when tracking target is lost."""
        integrator = mock_system_integrator
        
        # Start tracking a face
        face = FaceDetection(
            face_id=1,
            bbox=(300, 200, 350, 250),
            confidence=0.9,
            landmarks=[(325, 225)] * 5,
            age_estimate=VisitorAge.CHILD,
            costume=CostumeCategory.SUPERHERO,
            emotion=EmotionState.EXCITED,
            distance=1.5,
            tracking_zone=TrackingZone.INNER,
            last_seen=datetime.now(),
            tracking_history=[]
        )
        
        await integrator.process_detections([face])
        
        # Record initial servo position
        initial_pan = mock_servo_controller.get_position(0)
        initial_tilt = mock_servo_controller.get_position(1)
        
        # Simulate target loss (no detections)
        for _ in range(10):
            await integrator.process_detections([])  # Empty detections
            await asyncio.sleep(0.1)
        
        # Check behavior after target loss
        targets = integrator.get_attention_targets()
        
        # Should have no active targets or expired targets
        active_targets = [t for t in targets if t.priority > 0]
        assert len(active_targets) == 0, "Should have no active targets after loss"
        
        # Servo should either stay in last position or return to center
        final_pan = mock_servo_controller.get_position(0)
        final_tilt = mock_servo_controller.get_position(1)
        
        # Should be either at last position or moving toward center
        pan_moved_to_center = abs(final_pan - 1500) < abs(initial_pan - 1500)
        tilt_moved_to_center = abs(final_tilt - 1500) < abs(initial_tilt - 1500)
        
        # At least one axis should be moving toward center or staying stable
        position_stable = (abs(final_pan - initial_pan) < 50 and 
                          abs(final_tilt - initial_tilt) < 50)
        moving_to_center = pan_moved_to_center or tilt_moved_to_center
        
        assert position_stable or moving_to_center, \
            "Servo should stay stable or move toward center after target loss"


@pytest.mark.integration
@pytest.mark.performance
class TestVisionServoPerformance:
    """Performance tests for vision-servo pipeline."""
    
    async def test_tracking_latency(
        self,
        mock_system_integrator,
        mock_servo_controller,
        performance_monitor
    ):
        """Test latency from detection to servo movement."""
        integrator = mock_system_integrator
        
        latencies = []
        
        for i in range(20):
            # Create face detection
            face = FaceDetection(
                face_id=1,
                bbox=(200 + i * 10, 200, 250 + i * 10, 250),
                confidence=0.9,
                landmarks=[(225 + i * 10, 225)] * 5,
                age_estimate=VisitorAge.CHILD,
                costume=CostumeCategory.SUPERHERO,
                emotion=EmotionState.EXCITED,
                distance=1.5,
                tracking_zone=TrackingZone.INNER,
                last_seen=datetime.now(),
                tracking_history=[]
            )
            
            # Measure processing time
            start_time = time.time()
            await integrator.process_detections([face])
            end_time = time.time()
            
            latency = (end_time - start_time) * 1000  # Convert to ms
            latencies.append(latency)
            
            await asyncio.sleep(0.01)
        
        # Analyze latency
        avg_latency = sum(latencies) / len(latencies)
        max_latency = max(latencies)
        
        # Latency requirements
        assert avg_latency < 50, f"Average latency too high: {avg_latency:.1f}ms"
        assert max_latency < 100, f"Max latency too high: {max_latency:.1f}ms"
        
        logger.info(f"Tracking latency: {avg_latency:.1f}ms avg, {max_latency:.1f}ms max")
    
    
    async def test_multi_face_processing_performance(
        self,
        mock_system_integrator,
        performance_monitor
    ):
        """Test performance with multiple simultaneous faces."""
        integrator = mock_system_integrator
        performance_monitor.start()
        
        # Test with increasing numbers of faces
        face_counts = [1, 3, 5, 8, 10]
        processing_times = {}
        
        for face_count in face_counts:
            # Create multiple faces
            faces = []
            for i in range(face_count):
                face = FaceDetection(
                    face_id=i + 1,
                    bbox=(50 + i * 60, 100 + i * 30, 100 + i * 60, 150 + i * 30),
                    confidence=0.9 - i * 0.05,  # Slightly decreasing confidence
                    landmarks=[(75 + i * 60, 125 + i * 30)] * 5,
                    age_estimate=VisitorAge.CHILD if i % 2 else VisitorAge.ADULT,
                    costume=list(CostumeCategory)[i % len(CostumeCategory)],
                    emotion=list(EmotionState)[i % len(EmotionState)],
                    distance=1.0 + i * 0.5,
                    tracking_zone=TrackingZone.INNER,
                    last_seen=datetime.now(),
                    tracking_history=[]
                )
                faces.append(face)
            
            # Measure processing time
            times = []
            for _ in range(5):  # Multiple runs for average
                start_time = time.time()
                await integrator.process_detections(faces)
                end_time = time.time()
                times.append((end_time - start_time) * 1000)
                
                await asyncio.sleep(0.01)
            
            avg_time = sum(times) / len(times)
            processing_times[face_count] = avg_time
            
            performance_monitor.record_frame()
        
        # Check performance scaling
        for face_count, proc_time in processing_times.items():
            # Processing time should be reasonable even with many faces
            max_allowed = 50 + face_count * 5  # 50ms base + 5ms per face
            assert proc_time < max_allowed, \
                f"Processing {face_count} faces took {proc_time:.1f}ms (max {max_allowed}ms)"
        
        logger.info(f"Multi-face performance: {processing_times}")
    
    
    async def test_tracking_under_load(
        self,
        mock_system_integrator,
        mock_servo_controller,
        performance_monitor
    ):
        """Test tracking accuracy under system load."""
        integrator = mock_system_integrator
        performance_monitor.start()
        
        # Create background load
        async def background_load():
            """Simulate background processing load."""
            for _ in range(1000):
                # Simulate CPU intensive work
                _ = sum(i * i for i in range(1000))
                await asyncio.sleep(0.001)
        
        # Start background load
        load_task = asyncio.create_task(background_load())
        
        # Test tracking accuracy under load
        tracking_errors = []
        
        try:
            for i in range(20):
                # Create moving target
                x = 200 + i * 10
                y = 200 + math.sin(i * 0.5) * 50
                
                face = FaceDetection(
                    face_id=1,
                    bbox=(int(x - 25), int(y - 25), int(x + 25), int(y + 25)),
                    confidence=0.9,
                    landmarks=[(int(x), int(y))] * 5,
                    age_estimate=VisitorAge.CHILD,
                    costume=CostumeCategory.SUPERHERO,
                    emotion=EmotionState.EXCITED,
                    distance=1.5,
                    tracking_zone=TrackingZone.INNER,
                    last_seen=datetime.now(),
                    tracking_history=[]
                )
                
                await integrator.process_detections([face])
                
                # Check tracking accuracy
                expected_servo = integrator.camera_to_servo_coords(x, y)
                actual_pan = mock_servo_controller.get_position(0)
                actual_tilt = mock_servo_controller.get_position(1)
                
                pan_error = abs(actual_pan - expected_servo["pan"])
                tilt_error = abs(actual_tilt - expected_servo["tilt"])
                
                tracking_errors.append({"pan": pan_error, "tilt": tilt_error})
                
                performance_monitor.record_frame()
                await asyncio.sleep(0.05)  # 20 FPS
        
        finally:
            # Cancel background load
            load_task.cancel()
            try:
                await load_task
            except asyncio.CancelledError:
                pass
        
        # Analyze tracking accuracy under load
        avg_pan_error = sum(e["pan"] for e in tracking_errors) / len(tracking_errors)
        avg_tilt_error = sum(e["tilt"] for e in tracking_errors) / len(tracking_errors)
        max_pan_error = max(e["pan"] for e in tracking_errors)
        max_tilt_error = max(e["tilt"] for e in tracking_errors)
        
        # Accuracy should still be reasonable under load
        assert avg_pan_error < 150, f"Pan accuracy degraded under load: {avg_pan_error:.1f}"
        assert avg_tilt_error < 150, f"Tilt accuracy degraded under load: {avg_tilt_error:.1f}"
        assert max_pan_error < 300, f"Pan max error too high under load: {max_pan_error}"
        assert max_tilt_error < 300, f"Tilt max error too high under load: {max_tilt_error}"
        
        stats = performance_monitor.get_stats()
        logger.info(f"Tracking under load: Pan ±{avg_pan_error:.1f}, Tilt ±{avg_tilt_error:.1f}, "
                   f"FPS: {stats['avg_fps']:.1f}")


@pytest.mark.integration
class TestVisionServoEdgeCases:
    """Test edge cases and error conditions."""
    
    async def test_no_faces_detected(
        self,
        mock_system_integrator,
        mock_servo_controller
    ):
        """Test behavior when no faces are detected."""
        integrator = mock_system_integrator
        
        # Record initial positions
        initial_pan = mock_servo_controller.get_position(0)
        initial_tilt = mock_servo_controller.get_position(1)
        
        # Process empty detections multiple times
        for _ in range(10):
            await integrator.process_detections([])
            await asyncio.sleep(0.1)
        
        # Check system state
        targets = integrator.get_attention_targets()
        assert len(targets) == 0, "Should have no targets when no faces detected"
        
        # Servo positions should be stable or moving to idle position
        final_pan = mock_servo_controller.get_position(0)
        final_tilt = mock_servo_controller.get_position(1)
        
        # Should not have moved dramatically
        pan_change = abs(final_pan - initial_pan)
        tilt_change = abs(final_tilt - initial_tilt)
        
        assert pan_change < 500, f"Pan moved too much with no faces: {pan_change}"
        assert tilt_change < 500, f"Tilt moved too much with no faces: {tilt_change}"
    
    
    async def test_face_at_image_boundaries(
        self,
        mock_system_integrator,
        mock_servo_controller,
        test_config
    ):
        """Test faces detected at image boundaries."""
        integrator = mock_system_integrator
        width, height = test_config["vision"]["resolution"]
        
        # Test faces at boundaries
        boundary_positions = [
            (0, 0, "top_left_corner"),
            (width - 1, 0, "top_right_corner"),
            (0, height - 1, "bottom_left_corner"),
            (width - 1, height - 1, "bottom_right_corner"),
            (width // 2, 0, "top_edge"),
            (width // 2, height - 1, "bottom_edge"),
            (0, height // 2, "left_edge"),
            (width - 1, height // 2, "right_edge"),
        ]
        
        for x, y, description in boundary_positions:
            face = FaceDetection(
                face_id=1,
                bbox=(max(0, x - 25), max(0, y - 25), 
                      min(width, x + 25), min(height, y + 25)),
                confidence=0.8,
                landmarks=[(x, y)] * 5,
                age_estimate=VisitorAge.ADULT,
                costume=CostumeCategory.NONE,
                emotion=EmotionState.FRIENDLY,
                distance=2.0,
                tracking_zone=TrackingZone.OUTER,
                last_seen=datetime.now(),
                tracking_history=[]
            )
            
            await integrator.process_detections([face])
            
            # Check servo positions are valid
            pan_pos = mock_servo_controller.get_position(0)
            tilt_pos = mock_servo_controller.get_position(1)
            
            assert 500 <= pan_pos <= 2500, \
                f"Pan out of range for {description}: {pan_pos}"
            assert 500 <= tilt_pos <= 2500, \
                f"Tilt out of range for {description}: {tilt_pos}"
            
            await asyncio.sleep(0.05)
    
    
    async def test_invalid_detection_data(
        self,
        mock_system_integrator
    ):
        """Test handling of invalid or corrupted detection data."""
        integrator = mock_system_integrator
        
        # Test various invalid detection scenarios
        invalid_cases = [
            # Empty bbox
            FaceDetection(
                face_id=1,
                bbox=(0, 0, 0, 0),
                confidence=0.9,
                landmarks=[],
                age_estimate=VisitorAge.UNKNOWN,
                costume=CostumeCategory.NONE,
                emotion=EmotionState.FRIENDLY,
                distance=1.0,
                tracking_zone=TrackingZone.INNER,
                last_seen=datetime.now(),
                tracking_history=[]
            ),
            # Negative coordinates
            FaceDetection(
                face_id=2,
                bbox=(-100, -100, -50, -50),
                confidence=0.8,
                landmarks=[(-75, -75)] * 5,
                age_estimate=VisitorAge.ADULT,
                costume=CostumeCategory.NONE,
                emotion=EmotionState.FRIENDLY,
                distance=2.0,
                tracking_zone=TrackingZone.OUTER,
                last_seen=datetime.now(),
                tracking_history=[]
            ),
            # Very low confidence
            FaceDetection(
                face_id=3,
                bbox=(100, 100, 150, 150),
                confidence=0.1,
                landmarks=[(125, 125)] * 5,
                age_estimate=VisitorAge.ADULT,
                costume=CostumeCategory.NONE,
                emotion=EmotionState.FRIENDLY,
                distance=1.5,
                tracking_zone=TrackingZone.INNER,
                last_seen=datetime.now(),
                tracking_history=[]
            ),
        ]
        
        for invalid_face in invalid_cases:
            try:
                await integrator.process_detections([invalid_face])
                
                # System should handle gracefully
                targets = integrator.get_attention_targets()
                
                # Invalid detections should be filtered out
                valid_targets = [t for t in targets if t.priority > 0]
                
                # Should have either no targets or valid ones only
                for target in valid_targets:
                    assert target.position.x >= 0, "Target position should be valid"
                    assert target.position.y >= 0, "Target position should be valid"
                    assert target.priority > 0, "Target priority should be positive"
                
            except Exception as e:
                # Should not crash, but may raise validation errors
                logger.warning(f"Invalid detection handling: {e}")
                assert "validation" in str(e).lower() or "invalid" in str(e).lower()
    
    
    async def test_rapid_face_changes(
        self,
        mock_system_integrator,
        mock_servo_controller
    ):
        """Test system stability with rapidly changing faces."""
        integrator = mock_system_integrator
        
        # Simulate rapid changes in detected faces
        for cycle in range(50):
            faces = []
            
            # Randomly add/remove faces
            num_faces = (cycle % 4) + 1  # 1-4 faces
            
            for i in range(num_faces):
                face_id = (cycle * 10) + i  # Unique IDs
                x = 100 + (i * 100) + (cycle % 50)
                y = 100 + (i * 50) + (cycle % 30)
                
                face = FaceDetection(
                    face_id=face_id,
                    bbox=(x, y, x + 50, y + 50),
                    confidence=0.7 + (i * 0.1),
                    landmarks=[(x + 25, y + 25)] * 5,
                    age_estimate=list(VisitorAge)[i % len(VisitorAge)],
                    costume=list(CostumeCategory)[i % len(CostumeCategory)],
                    emotion=list(EmotionState)[i % len(EmotionState)],
                    distance=1.0 + i * 0.5,
                    tracking_zone=TrackingZone.INNER,
                    last_seen=datetime.now(),
                    tracking_history=[]
                )
                faces.append(face)
            
            try:
                await integrator.process_detections(faces)
                
                # Check system remains stable
                assert integrator.state in [SystemState.READY, SystemState.ACTIVE]
                
                # Servo positions should be valid
                pan_pos = mock_servo_controller.get_position(0)
                tilt_pos = mock_servo_controller.get_position(1)
                
                assert 500 <= pan_pos <= 2500, f"Pan out of range in cycle {cycle}"
                assert 500 <= tilt_pos <= 2500, f"Tilt out of range in cycle {cycle}"
                
            except Exception as e:
                pytest.fail(f"System failed during rapid changes at cycle {cycle}: {e}")
            
            await asyncio.sleep(0.02)  # 50 Hz updates
        
        # System should still be stable after rapid changes
        assert integrator.state in [SystemState.READY, SystemState.ACTIVE]