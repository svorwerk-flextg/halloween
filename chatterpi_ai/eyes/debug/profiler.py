"""
Performance profiler for ChatterPi eyes system.

Provides detailed performance metrics including:
- Frame time analysis
- Memory usage tracking
- Event bus message rates
- SPI transfer timing
- CPU/GPU utilization
"""

import asyncio
import gc
import json
import logging
import os
import psutil
import sys
import threading
import time
from collections import deque, defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Callable
from functools import wraps

logger = logging.getLogger(__name__)


@dataclass
class PerformanceMetrics:
    """Container for performance metrics."""

    timestamp: float = field(default_factory=time.time)
    frame_time: float = 0.0  # milliseconds
    fps: float = 0.0

    # Memory metrics (MB)
    memory_rss: float = 0.0
    memory_vms: float = 0.0
    memory_percent: float = 0.0

    # CPU metrics (%)
    cpu_percent: float = 0.0
    cpu_per_core: List[float] = field(default_factory=list)

    # Event bus metrics
    events_per_second: float = 0.0
    event_queue_size: int = 0
    event_processing_time: float = 0.0  # milliseconds

    # SPI metrics
    spi_transfers_per_second: float = 0.0
    spi_bytes_per_second: float = 0.0
    spi_latency: float = 0.0  # milliseconds

    # System metrics
    thread_count: int = 0
    open_files: int = 0
    network_connections: int = 0

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return asdict(self)


class PerformanceProfiler:
    """
    Performance profiler for monitoring system performance.

    Features:
    - Real-time metric collection
    - Historical data with configurable retention
    - Export to CSV/JSON
    - Minimal overhead design
    - Thread-safe operations
    """

    def __init__(
        self,
        enable: bool = True,
        sample_interval: float = 1.0,  # seconds
        history_size: int = 3600,  # 1 hour at 1 sample/sec
        export_dir: Optional[Path] = None
    ):
        """
        Initialize the performance profiler.

        Args:
            enable: Whether profiling is enabled
            sample_interval: Time between samples in seconds
            history_size: Number of samples to retain
            export_dir: Directory for exporting data
        """
        self.enabled = enable
        self.sample_interval = sample_interval
        self.history_size = history_size
        self.export_dir = export_dir or Path("/tmp/chatterpi_profiler")

        # Create export directory
        self.export_dir.mkdir(parents=True, exist_ok=True)

        # Metrics storage
        self._lock = threading.RLock()
        self._metrics_history: deque = deque(maxlen=history_size)
        self._current_metrics = PerformanceMetrics()

        # Frame timing
        self._frame_times: deque = deque(maxlen=100)
        self._last_frame_time = time.perf_counter()

        # Event tracking
        self._event_counts: defaultdict = defaultdict(int)
        self._event_timings: deque = deque(maxlen=1000)
        self._spi_stats = {
            'transfers': 0,
            'bytes': 0,
            'timings': deque(maxlen=100)
        }

        # Process info
        self._process = psutil.Process()
        self._sampling_task: Optional[asyncio.Task] = None

        # Profiling hooks
        self._profiling_hooks: Dict[str, Callable] = {}

    def start(self) -> None:
        """Start the profiler."""
        if not self.enabled:
            return

        logger.info("Starting performance profiler")

        # Start sampling in background
        if asyncio.get_event_loop().is_running():
            self._sampling_task = asyncio.create_task(self._sampling_loop())
        else:
            # Fallback to thread-based sampling
            thread = threading.Thread(target=self._thread_sampling_loop, daemon=True)
            thread.start()

    def stop(self) -> None:
        """Stop the profiler."""
        logger.info("Stopping performance profiler")

        if self._sampling_task:
            self._sampling_task.cancel()

        # Export final metrics
        self.export_metrics()

    @contextmanager
    def measure_frame(self):
        """Context manager for measuring frame time."""
        if not self.enabled:
            yield
            return

        start = time.perf_counter()
        try:
            yield
        finally:
            elapsed = (time.perf_counter() - start) * 1000  # Convert to ms
            with self._lock:
                self._frame_times.append(elapsed)
                self._last_frame_time = time.perf_counter()

    def record_event(self, event_type: str, processing_time: float = 0.0) -> None:
        """
        Record an event occurrence.

        Args:
            event_type: Type of event
            processing_time: Time taken to process (ms)
        """
        if not self.enabled:
            return

        with self._lock:
            self._event_counts[event_type] += 1
            if processing_time > 0:
                self._event_timings.append(processing_time)

    def record_spi_transfer(self, bytes_transferred: int, latency: float) -> None:
        """
        Record an SPI transfer.

        Args:
            bytes_transferred: Number of bytes transferred
            latency: Transfer latency in milliseconds
        """
        if not self.enabled:
            return

        with self._lock:
            self._spi_stats['transfers'] += 1
            self._spi_stats['bytes'] += bytes_transferred
            self._spi_stats['timings'].append(latency)

    def add_profiling_hook(self, name: str, callback: Callable[[], Dict[str, Any]]) -> None:
        """
        Add a custom profiling hook.

        Args:
            name: Hook name
            callback: Function returning metrics dict
        """
        self._profiling_hooks[name] = callback

    async def _sampling_loop(self) -> None:
        """Async sampling loop."""
        while True:
            try:
                await asyncio.sleep(self.sample_interval)
                self._collect_metrics()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in sampling loop: {e}")

    def _thread_sampling_loop(self) -> None:
        """Thread-based sampling loop."""
        while True:
            try:
                time.sleep(self.sample_interval)
                self._collect_metrics()
            except Exception as e:
                logger.error(f"Error in sampling loop: {e}")

    def _collect_metrics(self) -> None:
        """Collect current performance metrics."""
        try:
            metrics = PerformanceMetrics()

            # Frame timing
            with self._lock:
                if self._frame_times:
                    metrics.frame_time = sum(self._frame_times) / len(self._frame_times)
                    metrics.fps = 1000.0 / metrics.frame_time if metrics.frame_time > 0 else 0

            # Memory metrics
            mem_info = self._process.memory_info()
            metrics.memory_rss = mem_info.rss / 1024 / 1024  # Convert to MB
            metrics.memory_vms = mem_info.vms / 1024 / 1024
            metrics.memory_percent = self._process.memory_percent()

            # CPU metrics
            metrics.cpu_percent = self._process.cpu_percent(interval=0.1)
            metrics.cpu_per_core = psutil.cpu_percent(interval=0.1, percpu=True)

            # Event bus metrics
            with self._lock:
                total_events = sum(self._event_counts.values())
                metrics.events_per_second = total_events / self.sample_interval

                if self._event_timings:
                    metrics.event_processing_time = sum(self._event_timings) / len(self._event_timings)

                # Reset counters
                self._event_counts.clear()

            # SPI metrics
            with self._lock:
                metrics.spi_transfers_per_second = self._spi_stats['transfers'] / self.sample_interval
                metrics.spi_bytes_per_second = self._spi_stats['bytes'] / self.sample_interval

                if self._spi_stats['timings']:
                    metrics.spi_latency = sum(self._spi_stats['timings']) / len(self._spi_stats['timings'])

                # Reset SPI stats
                self._spi_stats['transfers'] = 0
                self._spi_stats['bytes'] = 0

            # System metrics
            metrics.thread_count = self._process.num_threads()
            metrics.open_files = len(self._process.open_files())
            metrics.network_connections = len(self._process.connections())

            # Custom hooks
            for name, hook in self._profiling_hooks.items():
                try:
                    custom_metrics = hook()
                    for key, value in custom_metrics.items():
                        setattr(metrics, f"custom_{name}_{key}", value)
                except Exception as e:
                    logger.error(f"Error in profiling hook {name}: {e}")

            # Store metrics
            with self._lock:
                self._current_metrics = metrics
                self._metrics_history.append(metrics)

        except Exception as e:
            logger.error(f"Error collecting metrics: {e}")

    def get_current_metrics(self) -> PerformanceMetrics:
        """Get the most recent metrics."""
        with self._lock:
            return self._current_metrics

    def get_metrics_history(self, duration: Optional[timedelta] = None) -> List[PerformanceMetrics]:
        """
        Get metrics history.

        Args:
            duration: How far back to retrieve (None for all)

        Returns:
            List of metrics
        """
        with self._lock:
            if duration is None:
                return list(self._metrics_history)

            cutoff = time.time() - duration.total_seconds()
            return [m for m in self._metrics_history if m.timestamp >= cutoff]

    def export_metrics(self, format: str = 'json') -> Path:
        """
        Export metrics to file.

        Args:
            format: Export format ('json' or 'csv')

        Returns:
            Path to exported file
        """
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')

        if format == 'json':
            filepath = self.export_dir / f"profiler_{timestamp}.json"
            with open(filepath, 'w') as f:
                data = {
                    'timestamp': timestamp,
                    'metrics': [m.to_dict() for m in self.get_metrics_history()]
                }
                json.dump(data, f, indent=2)

        elif format == 'csv':
            filepath = self.export_dir / f"profiler_{timestamp}.csv"
            import csv

            with open(filepath, 'w', newline='') as f:
                if self._metrics_history:
                    fieldnames = self._metrics_history[0].to_dict().keys()
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    writer.writeheader()

                    for metrics in self._metrics_history:
                        writer.writerow(metrics.to_dict())
        else:
            raise ValueError(f"Unsupported format: {format}")

        logger.info(f"Exported metrics to {filepath}")
        return filepath

    def get_summary(self) -> Dict[str, Any]:
        """Get a summary of performance metrics."""
        history = self.get_metrics_history(timedelta(minutes=5))

        if not history:
            return {}

        # Calculate averages
        avg_fps = sum(m.fps for m in history) / len(history)
        avg_frame_time = sum(m.frame_time for m in history) / len(history)
        avg_cpu = sum(m.cpu_percent for m in history) / len(history)
        avg_memory = sum(m.memory_percent for m in history) / len(history)

        # Find peaks
        peak_frame_time = max(m.frame_time for m in history)
        peak_cpu = max(m.cpu_percent for m in history)
        peak_memory = max(m.memory_rss for m in history)

        return {
            'duration_minutes': len(history) * self.sample_interval / 60,
            'average': {
                'fps': round(avg_fps, 2),
                'frame_time_ms': round(avg_frame_time, 2),
                'cpu_percent': round(avg_cpu, 2),
                'memory_percent': round(avg_memory, 2)
            },
            'peak': {
                'frame_time_ms': round(peak_frame_time, 2),
                'cpu_percent': round(peak_cpu, 2),
                'memory_mb': round(peak_memory, 2)
            },
            'current': self._current_metrics.to_dict()
        }


def profile_function(profiler: Optional[PerformanceProfiler] = None):
    """
    Decorator to profile function execution.

    Args:
        profiler: Profiler instance to use
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if profiler and profiler.enabled:
                start = time.perf_counter()
                try:
                    result = func(*args, **kwargs)
                    elapsed = (time.perf_counter() - start) * 1000
                    profiler.record_event(f"function_{func.__name__}", elapsed)
                    return result
                except Exception as e:
                    elapsed = (time.perf_counter() - start) * 1000
                    profiler.record_event(f"function_{func.__name__}_error", elapsed)
                    raise
            else:
                return func(*args, **kwargs)

        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            if profiler and profiler.enabled:
                start = time.perf_counter()
                try:
                    result = await func(*args, **kwargs)
                    elapsed = (time.perf_counter() - start) * 1000
                    profiler.record_event(f"function_{func.__name__}", elapsed)
                    return result
                except Exception as e:
                    elapsed = (time.perf_counter() - start) * 1000
                    profiler.record_event(f"function_{func.__name__}_error", elapsed)
                    raise
            else:
                return await func(*args, **kwargs)

        return async_wrapper if asyncio.iscoroutinefunction(func) else wrapper
    return decorator


# Global profiler instance
_global_profiler: Optional[PerformanceProfiler] = None


def get_profiler() -> Optional[PerformanceProfiler]:
    """Get the global profiler instance."""
    return _global_profiler


def set_profiler(profiler: PerformanceProfiler) -> None:
    """Set the global profiler instance."""
    global _global_profiler
    _global_profiler = profiler


def init_profiler(**kwargs) -> PerformanceProfiler:
    """Initialize and return the global profiler."""
    profiler = PerformanceProfiler(**kwargs)
    set_profiler(profiler)
    profiler.start()
    return profiler