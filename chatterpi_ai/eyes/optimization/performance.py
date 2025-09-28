"""
Performance optimization module for ChatterPi Eyes.

Provides platform-aware optimizations for achieving 60+ FPS on embedded hardware
including Jetson Orin Nano and Raspberry Pi 5.
"""

import os
import psutil
import threading
import multiprocessing
import time
import logging
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List, Tuple, Callable
from enum import Enum, auto
from collections import deque
import numpy as np

# Platform-specific imports
try:
    import cupy as cp  # For Jetson CUDA operations
    CUDA_AVAILABLE = True
except ImportError:
    CUDA_AVAILABLE = False
    cp = None

try:
    import pyarmnn as ann  # For ARM NN acceleration
    ARMNN_AVAILABLE = True
except ImportError:
    ARMNN_AVAILABLE = False

from ..core.hal.platform import PlatformDetector, Platform
from ..core.events.bus import get_event_bus
from ..core.events.messages import EventMessage, EventCategory, EventPriority

logger = logging.getLogger(__name__)


class PerformanceMode(Enum):
    """Performance optimization modes."""
    ULTRA_LOW_POWER = auto()  # Maximum battery life
    BALANCED = auto()         # Balance performance and power
    PERFORMANCE = auto()      # Prioritize performance
    MAX_PERFORMANCE = auto()  # Maximum performance, ignore thermals


class LoadLevel(Enum):
    """System load levels for adaptive optimization."""
    IDLE = auto()       # < 25% CPU
    LOW = auto()        # 25-50% CPU
    MODERATE = auto()   # 50-75% CPU
    HIGH = auto()       # 75-90% CPU
    CRITICAL = auto()   # > 90% CPU


@dataclass
class PerformanceMetrics:
    """Real-time performance metrics."""
    fps_current: float = 0.0
    fps_average: float = 0.0
    fps_min: float = float('inf')
    fps_max: float = 0.0

    frame_time_ms: float = 0.0
    frame_time_min_ms: float = float('inf')
    frame_time_max_ms: float = 0.0
    frame_time_avg_ms: float = 0.0

    cpu_usage_percent: float = 0.0
    memory_usage_mb: float = 0.0
    gpu_usage_percent: float = 0.0

    temperature_cpu: float = 0.0
    temperature_gpu: float = 0.0

    power_draw_watts: float = 0.0

    dropped_frames: int = 0
    total_frames: int = 0

    # Timing breakdown
    render_time_ms: float = 0.0
    animation_time_ms: float = 0.0
    event_processing_ms: float = 0.0
    display_update_ms: float = 0.0


@dataclass
class OptimizationConfig:
    """Configuration for performance optimizations."""
    # Target performance
    target_fps: int = 60
    min_acceptable_fps: int = 30
    max_frame_time_ms: float = 16.67  # For 60 FPS

    # CPU optimization
    enable_cpu_affinity: bool = True
    render_thread_cores: List[int] = field(default_factory=lambda: [0])
    animation_thread_cores: List[int] = field(default_factory=lambda: [1])
    io_thread_cores: List[int] = field(default_factory=lambda: [2])

    # Memory optimization
    enable_memory_pools: bool = True
    frame_buffer_pool_size: int = 4
    texture_cache_size_mb: int = 64

    # GPU optimization (platform-specific)
    enable_gpu_acceleration: bool = True
    enable_cuda: bool = CUDA_AVAILABLE
    enable_neon: bool = True  # ARM NEON SIMD

    # Adaptive optimization
    enable_adaptive_quality: bool = True
    enable_frame_skipping: bool = True
    max_skip_frames: int = 2

    # DMA and zero-copy
    enable_dma: bool = True
    enable_zero_copy: bool = True
    dma_alignment: int = 64

    # Power management
    performance_mode: PerformanceMode = PerformanceMode.BALANCED
    thermal_throttle_temp: float = 75.0  # Celsius
    critical_temp: float = 85.0

    # Monitoring
    enable_monitoring: bool = True
    metrics_window_size: int = 120  # frames
    metrics_update_interval: float = 1.0  # seconds


class MemoryPool:
    """Efficient memory pool for frame buffers and textures."""

    def __init__(self, element_size: int, pool_size: int = 10,
                 use_cuda: bool = False, alignment: int = 64):
        """Initialize memory pool with pre-allocated buffers."""
        self.element_size = element_size
        self.pool_size = pool_size
        self.use_cuda = use_cuda and CUDA_AVAILABLE
        self.alignment = alignment

        self._pool: deque = deque()
        self._in_use: Dict[int, np.ndarray] = {}
        self._next_id = 0
        self._lock = threading.Lock()

        # Pre-allocate buffers
        self._initialize_pool()

    def _initialize_pool(self):
        """Pre-allocate aligned memory buffers."""
        for _ in range(self.pool_size):
            if self.use_cuda:
                buffer = cp.zeros(self.element_size, dtype=np.uint8)
            else:
                # Allocate aligned memory for DMA
                buffer = np.zeros(self.element_size, dtype=np.uint8)
                if self.alignment > 1:
                    # Ensure alignment for DMA transfers
                    addr = buffer.__array_interface__['data'][0]
                    if addr % self.alignment != 0:
                        padding = self.alignment - (addr % self.alignment)
                        buffer = np.zeros(self.element_size + padding, dtype=np.uint8)[padding:]

            self._pool.append(buffer)

    def acquire(self) -> Tuple[int, np.ndarray]:
        """Acquire a buffer from the pool."""
        with self._lock:
            if not self._pool:
                # Pool exhausted, allocate new buffer
                logger.warning("Memory pool exhausted, allocating new buffer")
                if self.use_cuda:
                    buffer = cp.zeros(self.element_size, dtype=np.uint8)
                else:
                    buffer = np.zeros(self.element_size, dtype=np.uint8)
            else:
                buffer = self._pool.popleft()

            buffer_id = self._next_id
            self._next_id += 1
            self._in_use[buffer_id] = buffer

            return buffer_id, buffer

    def release(self, buffer_id: int):
        """Release a buffer back to the pool."""
        with self._lock:
            if buffer_id in self._in_use:
                buffer = self._in_use.pop(buffer_id)
                if len(self._pool) < self.pool_size:
                    self._pool.append(buffer)
                # Otherwise let it be garbage collected

    def clear(self):
        """Clear all buffers."""
        with self._lock:
            self._pool.clear()
            self._in_use.clear()


class CPUOptimizer:
    """CPU-specific optimizations including affinity and SIMD."""

    def __init__(self, platform: Platform, config: OptimizationConfig):
        self.platform = platform
        self.config = config
        self._cpu_count = psutil.cpu_count(logical=True)
        self._physical_cores = psutil.cpu_count(logical=False)

    def setup_thread_affinity(self, thread_name: str, core_list: List[int]):
        """Set CPU affinity for a thread to specific cores."""
        if not self.config.enable_cpu_affinity:
            return

        try:
            # Get current thread ID
            thread_id = threading.get_ident()

            # Platform-specific affinity setting
            if self.platform in [Platform.RASPBERRY_PI_5, Platform.RASPBERRY_PI_4]:
                self._set_affinity_linux(thread_id, core_list)
            elif self.platform == Platform.JETSON_ORIN_NANO:
                self._set_affinity_jetson(thread_id, core_list)

            logger.info(f"Set {thread_name} thread affinity to cores {core_list}")

        except Exception as e:
            logger.warning(f"Failed to set thread affinity: {e}")

    def _set_affinity_linux(self, thread_id: int, core_list: List[int]):
        """Set CPU affinity on Linux systems."""
        try:
            import os

            # Convert to CPU mask
            mask = 0
            for core in core_list:
                if core < self._cpu_count:
                    mask |= (1 << core)

            # Use taskset via os.system (more portable)
            pid = os.getpid()
            cores_str = ','.join(str(c) for c in core_list)
            os.system(f"taskset -cp {cores_str} {pid} 2>/dev/null")

        except Exception as e:
            logger.debug(f"Linux affinity setting failed: {e}")

    def _set_affinity_jetson(self, thread_id: int, core_list: List[int]):
        """Set CPU affinity on Jetson, considering Denver vs Carmel cores."""
        # Jetson Orin Nano has 6 cores: 4x Cortex-A78 + 2x Cortex-A78AE
        # Cores 0-3 are efficiency, 4-5 are performance
        try:
            # Prefer performance cores for critical threads
            if "render" in threading.current_thread().name.lower():
                # Use performance cores for rendering
                core_list = [4, 5] if self._cpu_count >= 6 else core_list

            self._set_affinity_linux(thread_id, core_list)

        except Exception as e:
            logger.debug(f"Jetson affinity setting failed: {e}")

    def optimize_neon(self, data: np.ndarray) -> np.ndarray:
        """Apply ARM NEON SIMD optimizations to array operations."""
        if not self.config.enable_neon:
            return data

        # NumPy automatically uses NEON on ARM when available
        # Ensure operations are vectorized
        if data.flags['C_CONTIGUOUS']:
            # Data is already optimal for SIMD
            return data
        else:
            # Make contiguous for better SIMD performance
            return np.ascontiguousarray(data)


class GPUOptimizer:
    """GPU-specific optimizations for Jetson and RPi platforms."""

    def __init__(self, platform: Platform, config: OptimizationConfig):
        self.platform = platform
        self.config = config
        self.cuda_available = CUDA_AVAILABLE and platform == Platform.JETSON_ORIN_NANO

        if self.cuda_available:
            self._setup_cuda()

    def _setup_cuda(self):
        """Initialize CUDA settings for Jetson."""
        if not self.cuda_available:
            return

        try:
            # Set CUDA device
            cp.cuda.Device(0).use()

            # Enable memory pooling for better performance
            mempool = cp.get_default_memory_pool()
            mempool.set_limit(size=256 * 1024 * 1024)  # 256MB limit

            # Pin memory for faster transfers
            cp.cuda.set_allocator(cp.cuda.MemoryPool().malloc)

            logger.info("CUDA initialized for Jetson GPU acceleration")

        except Exception as e:
            logger.warning(f"CUDA setup failed: {e}")
            self.cuda_available = False

    def optimize_texture_transfer(self, texture_data: np.ndarray) -> np.ndarray:
        """Optimize texture transfer to GPU."""
        if self.cuda_available and self.config.enable_cuda:
            # Transfer to GPU memory
            gpu_data = cp.asarray(texture_data)
            # Process on GPU (example: format conversion)
            if len(gpu_data.shape) == 3 and gpu_data.shape[2] == 4:
                # RGBA processing on GPU
                gpu_data = self._process_rgba_gpu(gpu_data)
            return cp.asnumpy(gpu_data)

        return texture_data

    def _process_rgba_gpu(self, gpu_data):
        """Process RGBA data on GPU."""
        # Example: premultiply alpha
        if gpu_data.shape[2] == 4:
            alpha = gpu_data[:, :, 3:4] / 255.0
            gpu_data[:, :, :3] = (gpu_data[:, :, :3] * alpha).astype(cp.uint8)
        return gpu_data


class AdaptiveQualityManager:
    """Manages dynamic quality adjustments based on performance."""

    def __init__(self, config: OptimizationConfig):
        self.config = config
        self._current_quality = 1.0  # 1.0 = full quality
        self._frame_skip_counter = 0
        self._last_adjustment_time = time.time()
        self._adjustment_cooldown = 0.5  # seconds

        # Quality levels
        self.quality_levels = {
            LoadLevel.IDLE: 1.0,
            LoadLevel.LOW: 1.0,
            LoadLevel.MODERATE: 0.9,
            LoadLevel.HIGH: 0.75,
            LoadLevel.CRITICAL: 0.5
        }

    def should_skip_frame(self, current_fps: float) -> bool:
        """Determine if current frame should be skipped."""
        if not self.config.enable_frame_skipping:
            return False

        if current_fps >= self.config.target_fps * 0.95:
            self._frame_skip_counter = 0
            return False

        # Calculate skip probability based on FPS deficit
        fps_ratio = current_fps / self.config.target_fps
        skip_probability = max(0, 1.0 - fps_ratio) * 0.5

        # Don't skip too many consecutive frames
        if self._frame_skip_counter >= self.config.max_skip_frames:
            self._frame_skip_counter = 0
            return False

        should_skip = np.random.random() < skip_probability
        if should_skip:
            self._frame_skip_counter += 1

        return should_skip

    def adjust_quality(self, metrics: PerformanceMetrics) -> Dict[str, Any]:
        """Adjust rendering quality based on performance metrics."""
        if not self.config.enable_adaptive_quality:
            return {}

        current_time = time.time()
        if current_time - self._last_adjustment_time < self._adjustment_cooldown:
            return {}

        # Determine load level
        load_level = self._get_load_level(metrics)
        target_quality = self.quality_levels[load_level]

        adjustments = {}

        if abs(target_quality - self._current_quality) > 0.05:
            self._current_quality = target_quality
            self._last_adjustment_time = current_time

            # Calculate specific adjustments
            adjustments = {
                'resolution_scale': max(0.5, target_quality),
                'effect_quality': target_quality,
                'animation_complexity': target_quality,
                'texture_quality': max(0.7, target_quality),
                'update_rate': max(30, int(60 * target_quality)),
                'enable_shadows': target_quality > 0.7,
                'enable_bloom': target_quality > 0.8,
                'antialiasing_samples': max(1, int(4 * target_quality))
            }

            logger.info(f"Adjusted quality to {target_quality:.0%} (load: {load_level.name})")

        return adjustments

    def _get_load_level(self, metrics: PerformanceMetrics) -> LoadLevel:
        """Determine current system load level."""
        cpu_usage = metrics.cpu_usage_percent

        # Also consider FPS in load calculation
        fps_ratio = metrics.fps_current / self.config.target_fps
        if fps_ratio < 0.5:
            return LoadLevel.CRITICAL

        if cpu_usage > 90 or metrics.temperature_cpu > self.config.critical_temp:
            return LoadLevel.CRITICAL
        elif cpu_usage > 75:
            return LoadLevel.HIGH
        elif cpu_usage > 50:
            return LoadLevel.MODERATE
        elif cpu_usage > 25:
            return LoadLevel.LOW
        else:
            return LoadLevel.IDLE


class PerformanceMonitor:
    """Monitors and tracks performance metrics."""

    def __init__(self, config: OptimizationConfig):
        self.config = config
        self.metrics = PerformanceMetrics()
        self._frame_times = deque(maxlen=config.metrics_window_size)
        self._last_frame_time = time.perf_counter()
        self._last_metrics_update = time.time()
        self._process = psutil.Process()

    def frame_start(self):
        """Mark the start of a frame."""
        self._frame_start_time = time.perf_counter()

    def frame_end(self):
        """Mark the end of a frame and update metrics."""
        current_time = time.perf_counter()
        frame_time = current_time - self._frame_start_time
        self._frame_times.append(frame_time)

        self.metrics.total_frames += 1
        self.metrics.frame_time_ms = frame_time * 1000

        # Update min/max
        self.metrics.frame_time_min_ms = min(self.metrics.frame_time_min_ms,
                                             self.metrics.frame_time_ms)
        self.metrics.frame_time_max_ms = max(self.metrics.frame_time_max_ms,
                                             self.metrics.frame_time_ms)

        # Calculate FPS
        if frame_time > 0:
            self.metrics.fps_current = 1.0 / frame_time
            self.metrics.fps_min = min(self.metrics.fps_min, self.metrics.fps_current)
            self.metrics.fps_max = max(self.metrics.fps_max, self.metrics.fps_current)

        # Update averages
        if len(self._frame_times) > 0:
            avg_frame_time = sum(self._frame_times) / len(self._frame_times)
            self.metrics.frame_time_avg_ms = avg_frame_time * 1000
            self.metrics.fps_average = 1.0 / avg_frame_time if avg_frame_time > 0 else 0

        # Check for dropped frames
        if self.metrics.frame_time_ms > self.config.max_frame_time_ms * 1.5:
            self.metrics.dropped_frames += 1

        # Update system metrics periodically
        if current_time - self._last_metrics_update > self.config.metrics_update_interval:
            self._update_system_metrics()
            self._last_metrics_update = current_time

        self._last_frame_time = current_time

    def _update_system_metrics(self):
        """Update system-level performance metrics."""
        try:
            # CPU usage
            self.metrics.cpu_usage_percent = self._process.cpu_percent()

            # Memory usage
            mem_info = self._process.memory_info()
            self.metrics.memory_usage_mb = mem_info.rss / (1024 * 1024)

            # Temperature (platform-specific)
            self.metrics.temperature_cpu = self._get_cpu_temperature()

            # GPU metrics if available
            if CUDA_AVAILABLE:
                self.metrics.gpu_usage_percent = self._get_gpu_usage()
                self.metrics.temperature_gpu = self._get_gpu_temperature()

        except Exception as e:
            logger.debug(f"Failed to update system metrics: {e}")

    def _get_cpu_temperature(self) -> float:
        """Get CPU temperature (platform-specific)."""
        try:
            # Try thermal zone (works on most Linux systems)
            thermal_file = "/sys/class/thermal/thermal_zone0/temp"
            if os.path.exists(thermal_file):
                with open(thermal_file, 'r') as f:
                    temp = float(f.read().strip()) / 1000.0
                    return temp
        except:
            pass

        return 0.0

    def _get_gpu_usage(self) -> float:
        """Get GPU usage percentage (Jetson-specific)."""
        if not CUDA_AVAILABLE:
            return 0.0

        try:
            # Use tegrastats on Jetson
            # This is a simplified version - real implementation would parse tegrastats
            return 0.0
        except:
            return 0.0

    def _get_gpu_temperature(self) -> float:
        """Get GPU temperature (Jetson-specific)."""
        try:
            thermal_file = "/sys/class/thermal/thermal_zone1/temp"  # GPU thermal zone
            if os.path.exists(thermal_file):
                with open(thermal_file, 'r') as f:
                    temp = float(f.read().strip()) / 1000.0
                    return temp
        except:
            pass

        return 0.0

    def get_report(self) -> str:
        """Generate a performance report string."""
        return (
            f"FPS: {self.metrics.fps_current:.1f} "
            f"(avg: {self.metrics.fps_average:.1f}, "
            f"min: {self.metrics.fps_min:.1f}, "
            f"max: {self.metrics.fps_max:.1f})\n"
            f"Frame Time: {self.metrics.frame_time_ms:.2f}ms "
            f"(avg: {self.metrics.frame_time_avg_ms:.2f}ms)\n"
            f"CPU: {self.metrics.cpu_usage_percent:.1f}% @ {self.metrics.temperature_cpu:.1f}°C\n"
            f"Memory: {self.metrics.memory_usage_mb:.1f}MB\n"
            f"Dropped Frames: {self.metrics.dropped_frames}/{self.metrics.total_frames} "
            f"({100*self.metrics.dropped_frames/max(1,self.metrics.total_frames):.1f}%)"
        )


class PerformanceOptimizer:
    """Main performance optimization orchestrator for ChatterPi Eyes."""

    def __init__(self, config: Optional[OptimizationConfig] = None):
        """Initialize the performance optimizer."""
        self.config = config or OptimizationConfig()

        # Detect platform
        self.platform_detector = PlatformDetector()
        self.platform = self.platform_detector.detect()
        self.capabilities = self.platform_detector.get_capabilities()

        # Initialize components
        self.cpu_optimizer = CPUOptimizer(self.platform, self.config)
        self.gpu_optimizer = GPUOptimizer(self.platform, self.config)
        self.quality_manager = AdaptiveQualityManager(self.config)
        self.monitor = PerformanceMonitor(self.config)

        # Memory pools
        self.memory_pools: Dict[str, MemoryPool] = {}
        self._initialize_memory_pools()

        # Event bus for quality adjustments
        self.event_bus = get_event_bus()

        logger.info(f"Performance optimizer initialized for {self.platform.name}")
        logger.info(f"CPU cores: {self.capabilities.cpu_cores}, "
                   f"GPU: {self.capabilities.gpu_available}")

    def _initialize_memory_pools(self):
        """Initialize memory pools for common buffer sizes."""
        if not self.config.enable_memory_pools:
            return

        # Calculate buffer sizes based on display resolution
        display_size = 128 * 128 * 4  # RGBA for 128x128

        # Frame buffer pool
        self.memory_pools['frame_buffer'] = MemoryPool(
            element_size=display_size,
            pool_size=self.config.frame_buffer_pool_size,
            use_cuda=self.config.enable_cuda and self.platform == Platform.JETSON_ORIN_NANO,
            alignment=self.config.dma_alignment
        )

        # Texture cache pool (smaller textures)
        texture_size = 64 * 64 * 4  # Common texture size
        self.memory_pools['texture'] = MemoryPool(
            element_size=texture_size,
            pool_size=10,
            use_cuda=False,  # Textures usually processed on CPU
            alignment=32
        )

        logger.info(f"Initialized {len(self.memory_pools)} memory pools")

    def setup_thread_affinity(self):
        """Configure CPU affinity for all threads."""
        # Set affinity for render thread
        self.cpu_optimizer.setup_thread_affinity(
            "render",
            self.config.render_thread_cores
        )

        # Set affinity for animation thread
        self.cpu_optimizer.setup_thread_affinity(
            "animation",
            self.config.animation_thread_cores
        )

        # Set affinity for I/O thread
        self.cpu_optimizer.setup_thread_affinity(
            "io",
            self.config.io_thread_cores
        )

    def acquire_frame_buffer(self) -> Tuple[int, np.ndarray]:
        """Acquire a frame buffer from the pool."""
        if 'frame_buffer' in self.memory_pools:
            return self.memory_pools['frame_buffer'].acquire()
        else:
            # Fallback to regular allocation
            buffer = np.zeros(128 * 128 * 4, dtype=np.uint8)
            return -1, buffer

    def release_frame_buffer(self, buffer_id: int):
        """Release a frame buffer back to the pool."""
        if 'frame_buffer' in self.memory_pools and buffer_id >= 0:
            self.memory_pools['frame_buffer'].release(buffer_id)

    def optimize_texture(self, texture_data: np.ndarray) -> np.ndarray:
        """Apply platform-specific texture optimizations."""
        # Ensure optimal memory layout
        texture_data = self.cpu_optimizer.optimize_neon(texture_data)

        # GPU optimization if available
        if self.config.enable_gpu_acceleration:
            texture_data = self.gpu_optimizer.optimize_texture_transfer(texture_data)

        return texture_data

    def begin_frame(self):
        """Start frame timing and check if frame should be rendered."""
        self.monitor.frame_start()

        # Check if we should skip this frame
        if self.quality_manager.should_skip_frame(self.monitor.metrics.fps_current):
            return False

        return True

    def end_frame(self):
        """End frame timing and adjust quality if needed."""
        self.monitor.frame_end()

        # Check for quality adjustments
        adjustments = self.quality_manager.adjust_quality(self.monitor.metrics)

        if adjustments:
            # Broadcast quality adjustments via event bus
            self.event_bus.publish(EventMessage(
                category=EventCategory.SYSTEM,
                priority=EventPriority.NORMAL,
                data={
                    'type': 'quality_adjustment',
                    'adjustments': adjustments
                }
            ))

    def get_recommended_settings(self) -> Dict[str, Any]:
        """Get recommended settings based on platform and current performance."""
        settings = {
            'max_fps': self.config.target_fps,
            'resolution_scale': self.quality_manager._current_quality,
            'enable_effects': self.monitor.metrics.fps_average > self.config.min_acceptable_fps,
            'texture_compression': self.platform != Platform.JETSON_ORIN_NANO,
            'use_gpu': self.capabilities.gpu_available and self.config.enable_gpu_acceleration,
            'batch_size': 4 if self.capabilities.gpu_available else 2,
            'prefetch_frames': 2,
            'enable_dma': self.capabilities.spi.dma.supported and self.config.enable_dma,
            'dma_chunk_size': min(self.capabilities.spi.dma.max_transfer_size, 32768)
        }

        return settings

    def set_performance_mode(self, mode: PerformanceMode):
        """Change the performance mode."""
        self.config.performance_mode = mode

        # Adjust settings based on mode
        if mode == PerformanceMode.ULTRA_LOW_POWER:
            self.config.target_fps = 30
            self.config.enable_adaptive_quality = True
            self.quality_manager._current_quality = 0.5
        elif mode == PerformanceMode.MAX_PERFORMANCE:
            self.config.target_fps = 60
            self.config.enable_adaptive_quality = False
            self.quality_manager._current_quality = 1.0

        logger.info(f"Performance mode set to {mode.name}")

    def get_metrics(self) -> PerformanceMetrics:
        """Get current performance metrics."""
        return self.monitor.metrics

    def get_report(self) -> str:
        """Get a formatted performance report."""
        return self.monitor.get_report()

    def cleanup(self):
        """Clean up resources."""
        # Clear memory pools
        for pool in self.memory_pools.values():
            pool.clear()

        logger.info("Performance optimizer cleaned up")


# Singleton instance
_optimizer_instance: Optional[PerformanceOptimizer] = None


def get_optimizer(config: Optional[OptimizationConfig] = None) -> PerformanceOptimizer:
    """Get or create the singleton performance optimizer instance."""
    global _optimizer_instance

    if _optimizer_instance is None:
        _optimizer_instance = PerformanceOptimizer(config)

    return _optimizer_instance