"""
ChatterPi Test Configuration and Fixtures
==========================================

Shared test fixtures for comprehensive integration testing.
Provides mock hardware, test data, and system setup.
"""

import asyncio
import logging
import os
import tempfile
from pathlib import Path
from typing import Dict, Any, List, AsyncGenerator, Generator
from unittest.mock import Mock, AsyncMock, MagicMock, patch
import pytest
import numpy as np
from datetime import datetime, timedelta

# Import ChatterPi components
import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "chatterpi_ai"))

from chatterpi_ai.core.models import (
    Position3D, FaceDetection, VisitorAge, CostumeCategory, 
    EmotionState, InteractionMode, TrackingZone, EasingType,
    AttentionTarget, SystemState, BehaviorMode
)
from chatterpi_ai.core.orchestrator_v2 import ChatterPiOrchestrator
from chatterpi_ai.core.system_integration import SystemIntegrator

# Configure test logging
logging.getLogger().setLevel(logging.DEBUG)


# =====================================================================
# Test Configuration
# =====================================================================

@pytest.fixture(scope="session")
def test_config() -> Dict[str, Any]:
    """Test configuration with safe values for hardware testing."""
    return {
        "hardware": {
            "mock_mode": True,
            "safety_enabled": True,
            "emergency_stop_delay": 0.1,  # Quick for tests
            "servo_limits": {"min": 500, "max": 2500},
            "update_rate": 100,  # 100Hz for testing
        },
        "vision": {
            "mock_camera": True,
            "fps": 30,
            "resolution": (640, 480),
            "detection_threshold": 0.5,
            "max_faces": 10,
        },
        "eyes": {
            "fps": 60,
            "display_size": (128, 64),
            "animation_fps": 30,
            "mock_display": True,
        },
        "audio": {
            "mock_devices": True,
            "sample_rate": 16000,
            "channels": 1,
            "chunk_size": 1024,
        },
        "tracking": {
            "update_rate": 30,
            "smoothing_factor": 0.8,
            "attention_timeout": 5.0,
            "priority_boost": {
                "children": 2.0,
                "costumes": 1.5,
                "proximity": 1.2,
            }
        },
        "ai": {
            "mock_openai": True,
            "response_delay": 0.1,
            "emotion_detection": True,
        },
        "performance": {
            "max_memory_mb": 512,
            "max_cpu_percent": 80,
            "frame_drop_threshold": 0.1,
        }
    }


@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for the test session."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


# =====================================================================
# Mock Hardware Fixtures
# =====================================================================

@pytest.fixture
def mock_servo_controller():
    """Mock servo controller with position tracking."""
    mock = MagicMock()
    mock.positions = {"pan": 1500, "tilt": 1500}  # Center positions
    mock.is_connected = True
    mock.emergency_stop = False
    
    def set_position(channel: int, position: int):
        if not mock.emergency_stop:
            if channel == 0:  # Pan
                mock.positions["pan"] = position
            elif channel == 1:  # Tilt
                mock.positions["tilt"] = position
    
    mock.set_position = set_position
    mock.get_position = lambda ch: mock.positions.get("pan" if ch == 0 else "tilt", 1500)
    mock.emergency_stop_all = lambda: setattr(mock, "emergency_stop", True)
    mock.reset = lambda: setattr(mock, "emergency_stop", False)
    
    return mock


@pytest.fixture
def mock_camera():
    """Mock camera with synthetic frame generation."""
    mock = MagicMock()
    mock.is_connected = True
    mock.frame_count = 0
    mock.fps = 30
    
    def generate_frame(with_faces: bool = False, num_faces: int = 1) -> np.ndarray:
        """Generate synthetic test frame."""
        frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
        mock.frame_count += 1
        return frame
    
    mock.get_frame = generate_frame
    mock.release = Mock()
    mock.start = Mock()
    mock.stop = Mock()
    
    return mock


@pytest.fixture
def mock_eyes_display():
    """Mock eyes display with animation tracking."""
    mock = MagicMock()
    mock.is_connected = True
    mock.current_animation = None
    mock.frame_count = 0
    mock.fps = 60
    
    def show_animation(animation_name: str, **kwargs):
        mock.current_animation = animation_name
        mock.frame_count += 1
    
    mock.show_animation = show_animation
    mock.clear = Mock()
    mock.close = Mock()
    
    return mock


@pytest.fixture
def mock_audio_system():
    """Mock audio system with playback tracking."""
    mock = MagicMock()
    mock.is_recording = False
    mock.is_playing = False
    mock.volume = 0.8
    mock.recorded_audio = []
    
    async def start_recording():
        mock.is_recording = True
        return True
    
    async def stop_recording():
        mock.is_recording = False
        # Return mock audio data
        return np.random.random(16000).astype(np.float32)  # 1 second at 16kHz
    
    async def play_audio(audio_data: np.ndarray):
        mock.is_playing = True
        await asyncio.sleep(0.1)  # Simulate playback
        mock.is_playing = False
    
    mock.start_recording = start_recording
    mock.stop_recording = stop_recording
    mock.play_audio = play_audio
    
    return mock


@pytest.fixture
def mock_openai_client():
    """Mock OpenAI client with realistic responses."""
    mock = AsyncMock()
    
    async def create_completion(messages: List[Dict], **kwargs):
        # Simulate API delay
        await asyncio.sleep(0.1)
        
        return {
            "choices": [{
                "message": {
                    "content": "Hello! I'm excited to meet you! What's your favorite Halloween candy?",
                    "role": "assistant"
                }
            }],
            "usage": {"total_tokens": 25}
        }
    
    async def detect_emotion(audio_data: np.ndarray):
        await asyncio.sleep(0.05)
        return {
            "emotion": "excited",
            "confidence": 0.8,
            "valence": 0.7,
            "arousal": 0.6
        }
    
    mock.chat.completions.create = create_completion
    mock.detect_emotion = detect_emotion
    
    return mock


# =====================================================================
# Test Data Fixtures
# =====================================================================

@pytest.fixture
def sample_face_detections() -> List[FaceDetection]:
    """Generate sample face detection data."""
    return [
        FaceDetection(
            face_id=1,
            bbox=(100, 100, 150, 150),
            confidence=0.95,
            landmarks=[(120, 120), (130, 120), (125, 130), (115, 140), (135, 140)],
            age_estimate=VisitorAge.CHILD,
            costume=CostumeCategory.SUPERHERO,
            emotion=EmotionState.EXCITED,
            distance=1.5,
            tracking_zone=TrackingZone.INNER,
            last_seen=datetime.now(),
            tracking_history=[]
        ),
        FaceDetection(
            face_id=2,
            bbox=(300, 150, 350, 200),
            confidence=0.87,
            landmarks=[(320, 170), (330, 170), (325, 180), (315, 190), (335, 190)],
            age_estimate=VisitorAge.ADULT,
            costume=CostumeCategory.NONE,
            emotion=EmotionState.FRIENDLY,
            distance=2.2,
            tracking_zone=TrackingZone.OUTER,
            last_seen=datetime.now(),
            tracking_history=[]
        )
    ]


@pytest.fixture
def sample_attention_targets(sample_face_detections) -> List[AttentionTarget]:
    """Generate sample attention targets with priority scoring."""
    targets = []
    for detection in sample_face_detections:
        priority = 1.0
        # Children get priority boost
        if detection.age_estimate == VisitorAge.CHILD:
            priority *= 2.0
        # Costumes get boost
        if detection.costume != CostumeCategory.NONE:
            priority *= 1.5
        # Proximity boost
        if detection.distance < 2.0:
            priority *= 1.2
            
        targets.append(AttentionTarget(
            target_id=detection.face_id,
            position=Position3D(
                x=detection.bbox[0] + detection.bbox[2] // 2,
                y=detection.bbox[1] + detection.bbox[3] // 2,
                z=detection.distance
            ),
            priority=priority,
            age=detection.age_estimate,
            costume=detection.costume,
            emotion=detection.emotion,
            interaction_mode=InteractionMode.INDIVIDUAL,
            tracking_zone=detection.tracking_zone
        ))
    
    return targets


@pytest.fixture
def mock_event_bus():
    """Mock event bus for testing event flow."""
    mock = MagicMock()
    mock.events = []
    mock.subscribers = {}
    
    async def publish(event_type: str, data: Dict[str, Any]):
        event = {"type": event_type, "data": data, "timestamp": datetime.now()}
        mock.events.append(event)
        
        # Notify subscribers
        if event_type in mock.subscribers:
            for callback in mock.subscribers[event_type]:
                try:
                    if asyncio.iscoroutinefunction(callback):
                        await callback(data)
                    else:
                        callback(data)
                except Exception as e:
                    logging.error(f"Event callback error: {e}")
    
    def subscribe(event_type: str, callback):
        if event_type not in mock.subscribers:
            mock.subscribers[event_type] = []
        mock.subscribers[event_type].append(callback)
    
    def get_events(event_type: str = None) -> List[Dict]:
        if event_type:
            return [e for e in mock.events if e["type"] == event_type]
        return mock.events.copy()
    
    mock.publish = publish
    mock.subscribe = subscribe
    mock.get_events = get_events
    mock.clear_events = lambda: mock.events.clear()
    
    return mock


# =====================================================================
# System Integration Fixtures
# =====================================================================

@pytest.fixture
async def mock_system_integrator(
    test_config,
    mock_servo_controller,
    mock_camera,
    mock_eyes_display,
    mock_audio_system,
    mock_openai_client,
    mock_event_bus
) -> AsyncGenerator[SystemIntegrator, None]:
    """Create mock system integrator with all subsystems."""
    
    with patch.multiple(
        'chatterpi_ai.core.system_integration',
        ServoController=lambda: mock_servo_controller,
        CameraSystem=lambda: mock_camera,
        EyesDisplay=lambda: mock_eyes_display,
        AudioSystem=lambda: mock_audio_system,
        OpenAIClient=lambda: mock_openai_client,
    ):
        integrator = SystemIntegrator(config=test_config)
        integrator.event_bus = mock_event_bus
        
        # Initialize systems
        await integrator.initialize()
        
        yield integrator
        
        # Cleanup
        await integrator.shutdown()


@pytest.fixture
async def chatterpi_orchestrator(
    test_config,
    mock_system_integrator
) -> AsyncGenerator[ChatterPiOrchestrator, None]:
    """Create fully configured ChatterPi orchestrator."""
    
    orchestrator = ChatterPiOrchestrator(
        config=test_config,
        system_integrator=mock_system_integrator
    )
    
    await orchestrator.initialize()
    
    yield orchestrator
    
    await orchestrator.shutdown()


# =====================================================================
# Performance Testing Fixtures
# =====================================================================

@pytest.fixture
def performance_monitor():
    """Monitor system performance during tests."""
    import psutil
    
    class PerformanceMonitor:
        def __init__(self):
            self.process = psutil.Process()
            self.start_time = None
            self.start_memory = None
            self.peak_memory = 0
            self.frame_times = []
        
        def start(self):
            self.start_time = datetime.now()
            self.start_memory = self.process.memory_info().rss / 1024 / 1024  # MB
            self.peak_memory = self.start_memory
        
        def record_frame(self):
            current_time = datetime.now()
            if hasattr(self, 'last_frame_time'):
                frame_time = (current_time - self.last_frame_time).total_seconds()
                self.frame_times.append(frame_time)
            self.last_frame_time = current_time
            
            # Update peak memory
            current_memory = self.process.memory_info().rss / 1024 / 1024
            self.peak_memory = max(self.peak_memory, current_memory)
        
        def get_stats(self) -> Dict[str, Any]:
            if not self.frame_times:
                return {"error": "No frames recorded"}
                
            avg_frame_time = sum(self.frame_times) / len(self.frame_times)
            avg_fps = 1.0 / avg_frame_time if avg_frame_time > 0 else 0
            
            return {
                "duration_s": (datetime.now() - self.start_time).total_seconds(),
                "memory_start_mb": self.start_memory,
                "memory_peak_mb": self.peak_memory,
                "memory_growth_mb": self.peak_memory - self.start_memory,
                "avg_frame_time_ms": avg_frame_time * 1000,
                "avg_fps": avg_fps,
                "frame_count": len(self.frame_times),
                "min_frame_time_ms": min(self.frame_times) * 1000,
                "max_frame_time_ms": max(self.frame_times) * 1000,
            }
    
    return PerformanceMonitor()


# =====================================================================
# Test Utilities
# =====================================================================

@pytest.fixture
def assert_performance():
    """Performance assertion helper."""
    def _assert_performance(stats: Dict[str, Any], requirements: Dict[str, Any]):
        """Assert performance meets requirements."""
        for metric, expected in requirements.items():
            actual = stats.get(metric)
            if actual is None:
                pytest.fail(f"Performance metric '{metric}' not found in stats")
            
            if isinstance(expected, dict):
                if "min" in expected and actual < expected["min"]:
                    pytest.fail(f"{metric}: {actual} < {expected['min']} (minimum)")
                if "max" in expected and actual > expected["max"]:
                    pytest.fail(f"{metric}: {actual} > {expected['max']} (maximum)")
            else:
                if actual < expected:
                    pytest.fail(f"{metric}: {actual} < {expected}")
    
    return _assert_performance


@pytest.fixture
def wait_for_condition():
    """Wait for a condition to become true."""
    async def _wait_for_condition(
        condition_func, 
        timeout: float = 5.0, 
        check_interval: float = 0.1
    ) -> bool:
        """Wait for condition with timeout."""
        start_time = datetime.now()
        while (datetime.now() - start_time).total_seconds() < timeout:
            if condition_func():
                return True
            await asyncio.sleep(check_interval)
        return False
    
    return _wait_for_condition


# =====================================================================
# Cleanup
# =====================================================================

@pytest.fixture(autouse=True)
def cleanup_temp_files():
    """Automatically cleanup temp files after each test."""
    temp_files = []
    
    yield temp_files
    
    # Cleanup
    for file_path in temp_files:
        try:
            if os.path.exists(file_path):
                os.remove(file_path)
        except Exception as e:
            logging.warning(f"Failed to cleanup temp file {file_path}: {e}")


# =====================================================================
# Test Markers
# =====================================================================

def pytest_configure(config):
    """Configure custom pytest markers."""
    config.addinivalue_line(
        "markers", "integration: marks tests as integration tests"
    )
    config.addinivalue_line(
        "markers", "performance: marks tests as performance tests"  
    )
    config.addinivalue_line(
        "markers", "hardware: marks tests requiring hardware"
    )
    config.addinivalue_line(
        "markers", "slow: marks tests as slow running"
    )


# Enable asyncio mode for all tests
pytest_plugins = ('pytest_asyncio',)