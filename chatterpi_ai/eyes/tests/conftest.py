"""
Pytest fixtures and configuration for ChatterPi Eyes tests.

Provides common fixtures for mocking hardware, network interfaces,
and test data generation.
"""

import asyncio
import sys
from pathlib import Path
from typing import Dict, Any, Generator, AsyncGenerator
from unittest.mock import Mock, AsyncMock, MagicMock
import pytest
import pytest_asyncio
import numpy as np

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.events.bus import EventBus
from core.events.messages import EyeMessage, MessageType
from config.eyes_config import EyesConfig


# ============= Pytest Configuration =============

def pytest_configure(config):
    """Configure pytest with custom markers."""
    config.addinivalue_line(
        "markers", "unit: Unit tests that mock all external dependencies"
    )
    config.addinivalue_line(
        "markers", "integration: Integration tests using virtual hardware"
    )
    config.addinivalue_line(
        "markers", "performance: Performance and benchmark tests"
    )
    config.addinivalue_line(
        "markers", "slow: Tests that take more than 1 second"
    )
    config.addinivalue_line(
        "markers", "network: Tests requiring network functionality"
    )
    config.addinivalue_line(
        "markers", "gpu: Tests requiring GPU/OpenGL context"
    )


# ============= Event Loop Fixtures =============

@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


# ============= Configuration Fixtures =============

@pytest.fixture
def test_config() -> Dict[str, Any]:
    """Provide test configuration."""
    return {
        "display": {
            "resolution": (240, 240),
            "fps": 60,
            "vsync": False,
            "double_buffer": True
        },
        "animation": {
            "procedural": {
                "enabled": True,
                "saccade_frequency": 0.5,
                "blink_frequency": 0.3,
                "noise_scale": 0.1
            },
            "state_machine": {
                "enabled": True,
                "default_state": "idle"
            }
        },
        "network": {
            "udp": {
                "enabled": True,
                "port": 5005,
                "buffer_size": 4096
            },
            "mqtt": {
                "enabled": False,
                "broker": "localhost",
                "port": 1883,
                "topic": "chatterpi/eyes"
            },
            "websocket": {
                "enabled": False,
                "port": 8765
            }
        },
        "hardware": {
            "platform": "mock",
            "spi_device": "/dev/spidev0.0",
            "gpio_pins": {
                "reset": 24,
                "dc": 25,
                "backlight": 18
            }
        }
    }


@pytest.fixture
def eyes_config(test_config) -> EyesConfig:
    """Create EyesConfig instance for testing."""
    config = EyesConfig()
    config._config = test_config
    return config


# ============= Event Bus Fixtures =============

@pytest.fixture
def event_bus() -> EventBus:
    """Create an event bus instance for testing."""
    return EventBus()


@pytest_asyncio.fixture
async def async_event_bus() -> AsyncGenerator[EventBus, None]:
    """Create an async event bus instance."""
    bus = EventBus()
    await bus.start()
    yield bus
    await bus.stop()


# ============= Hardware Mock Fixtures =============

@pytest.fixture
def mock_spi_device() -> Mock:
    """Mock SPI device for hardware testing."""
    mock_spi = Mock()
    mock_spi.max_speed_hz = 32000000
    mock_spi.mode = 0
    mock_spi.bits_per_word = 8
    mock_spi.xfer2 = Mock(return_value=[0x00] * 100)
    mock_spi.writebytes = Mock()
    mock_spi.readbytes = Mock(return_value=[0x00] * 100)
    mock_spi.close = Mock()
    return mock_spi


@pytest.fixture
def mock_gpio() -> Mock:
    """Mock GPIO interface for hardware testing."""
    mock_gpio = Mock()
    mock_gpio.setup = Mock()
    mock_gpio.output = Mock()
    mock_gpio.input = Mock(return_value=0)
    mock_gpio.cleanup = Mock()
    mock_gpio.add_event_detect = Mock()
    mock_gpio.remove_event_detect = Mock()
    mock_gpio.wait_for_edge = Mock()
    return mock_gpio


@pytest.fixture
def mock_platform_detector() -> Mock:
    """Mock platform detector."""
    detector = Mock()
    detector.detect = Mock(return_value="mock")
    detector.get_capabilities = Mock(return_value={
        "spi_max_speed": 32000000,
        "gpio_max_frequency": 100000,
        "dma_available": False,
        "hardware_spi": True
    })
    return detector


# ============= Display/Renderer Mock Fixtures =============

@pytest.fixture
def mock_gl_context() -> Mock:
    """Mock OpenGL context for renderer testing."""
    mock_gl = Mock()
    mock_gl.glClear = Mock()
    mock_gl.glClearColor = Mock()
    mock_gl.glViewport = Mock()
    mock_gl.glUseProgram = Mock()
    mock_gl.glBindBuffer = Mock()
    mock_gl.glBindVertexArray = Mock()
    mock_gl.glDrawElements = Mock()
    mock_gl.glCreateShader = Mock(return_value=1)
    mock_gl.glCreateProgram = Mock(return_value=1)
    mock_gl.glCompileShader = Mock()
    mock_gl.glLinkProgram = Mock()
    mock_gl.glGetShaderiv = Mock(return_value=[1])
    mock_gl.glGetProgramiv = Mock(return_value=[1])
    return mock_gl


@pytest.fixture
def mock_framebuffer() -> np.ndarray:
    """Create mock framebuffer for testing."""
    return np.zeros((240, 240, 3), dtype=np.uint8)


# ============= Animation Fixtures =============

@pytest.fixture
def animation_params() -> Dict[str, Any]:
    """Provide animation parameters for testing."""
    return {
        "position": {"x": 0.0, "y": 0.0},
        "scale": 1.0,
        "rotation": 0.0,
        "pupil_size": 0.5,
        "eyelid_position": 1.0,
        "emotion": "neutral",
        "gaze_target": {"x": 0.0, "y": 0.0, "z": 1.0}
    }


@pytest.fixture
def mock_state_machine() -> Mock:
    """Mock state machine for animation testing."""
    mock_sm = Mock()
    mock_sm.current_state = "idle"
    mock_sm.transition = Mock(return_value=True)
    mock_sm.update = Mock()
    mock_sm.get_state = Mock(return_value="idle")
    mock_sm.add_state = Mock()
    mock_sm.add_transition = Mock()
    return mock_sm


# ============= Network Mock Fixtures =============

@pytest.fixture
def mock_udp_socket() -> Mock:
    """Mock UDP socket for network testing."""
    mock_socket = Mock()
    mock_socket.bind = Mock()
    mock_socket.sendto = Mock()
    mock_socket.recvfrom = Mock(return_value=(b'{"type": "test"}', ("127.0.0.1", 5005)))
    mock_socket.close = Mock()
    mock_socket.settimeout = Mock()
    mock_socket.setblocking = Mock()
    return mock_socket


@pytest.fixture
def mock_mqtt_client() -> Mock:
    """Mock MQTT client for network testing."""
    mock_client = Mock()
    mock_client.connect = Mock()
    mock_client.disconnect = Mock()
    mock_client.publish = Mock()
    mock_client.subscribe = Mock()
    mock_client.on_connect = None
    mock_client.on_message = None
    mock_client.loop_start = Mock()
    mock_client.loop_stop = Mock()
    return mock_client


@pytest_asyncio.fixture
async def mock_websocket() -> AsyncMock:
    """Mock WebSocket for network testing."""
    mock_ws = AsyncMock()
    mock_ws.send = AsyncMock()
    mock_ws.recv = AsyncMock(return_value='{"type": "test"}')
    mock_ws.close = AsyncMock()
    mock_ws.wait_closed = AsyncMock()
    return mock_ws


# ============= Test Data Fixtures =============

@pytest.fixture
def sample_eye_message() -> EyeMessage:
    """Create sample eye message for testing."""
    return EyeMessage(
        type=MessageType.ANIMATION,
        data={
            "animation": "blink",
            "duration": 0.2,
            "target": "both"
        }
    )


@pytest.fixture
def sample_render_data() -> Dict[str, Any]:
    """Provide sample render data."""
    return {
        "left_eye": {
            "position": (0, 0),
            "rotation": 0,
            "scale": 1.0,
            "texture": "default"
        },
        "right_eye": {
            "position": (0, 0),
            "rotation": 0,
            "scale": 1.0,
            "texture": "default"
        },
        "effects": {
            "glow": False,
            "particles": []
        }
    }


# ============= Virtual Hardware Fixture =============

@pytest.fixture
def virtual_hardware():
    """Create virtual hardware simulator for integration tests."""
    from simulator.virtual_hardware import VirtualHardware

    hw = VirtualHardware()
    hw.initialize()
    yield hw
    hw.shutdown()


# ============= Performance Testing Fixtures =============

@pytest.fixture
def benchmark_timer():
    """Simple timer for performance benchmarking."""
    import time

    class Timer:
        def __init__(self):
            self.times = []

        def start(self):
            self.start_time = time.perf_counter()

        def stop(self):
            elapsed = time.perf_counter() - self.start_time
            self.times.append(elapsed)
            return elapsed

        def average(self):
            return sum(self.times) / len(self.times) if self.times else 0

        def reset(self):
            self.times = []

    return Timer()


# ============= Memory Testing Fixtures =============

@pytest.fixture
def memory_tracker():
    """Track memory usage for leak detection."""
    import tracemalloc
    import gc

    class MemoryTracker:
        def __init__(self):
            self.snapshots = []

        def start(self):
            gc.collect()
            tracemalloc.start()
            self.snapshots.append(tracemalloc.take_snapshot())

        def checkpoint(self):
            gc.collect()
            self.snapshots.append(tracemalloc.take_snapshot())

        def get_diff(self):
            if len(self.snapshots) < 2:
                return None
            return self.snapshots[-1].compare_to(
                self.snapshots[-2],
                'lineno'
            )

        def stop(self):
            tracemalloc.stop()
            self.snapshots = []

    return MemoryTracker()