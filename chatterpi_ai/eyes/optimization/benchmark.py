"""
Performance benchmark module for ChatterPi Eyes.

Provides comprehensive performance testing and profiling capabilities
for optimization validation and regression detection.
"""

import asyncio
import time
import json
import logging
import statistics
import numpy as np
from dataclasses import dataclass, asdict
from typing import Optional, Dict, Any, List, Callable, Tuple
from pathlib import Path
from datetime import datetime
from enum import Enum, auto
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

from .performance import (
    PerformanceOptimizer,
    OptimizationConfig,
    PerformanceMode,
    PerformanceMetrics
)
from ..core.hal.platform import PlatformDetector, Platform

logger = logging.getLogger(__name__)


class BenchmarkType(Enum):
    """Types of benchmarks to run."""
    RENDERING = auto()          # Pure rendering performance
    ANIMATION = auto()          # Animation system performance
    MEMORY = auto()             # Memory allocation/pooling
    TEXTURE_TRANSFER = auto()   # Texture upload/download
    EVENT_PROCESSING = auto()   # Event bus throughput
    FULL_PIPELINE = auto()      # Complete eye rendering pipeline
    DMA_TRANSFER = auto()       # DMA transfer performance
    CPU_SIMD = auto()          # NEON/SIMD operations
    GPU_COMPUTE = auto()       # CUDA/GPU compute operations


@dataclass
class BenchmarkResult:
    """Results from a single benchmark run."""
    benchmark_type: BenchmarkType
    name: str
    platform: str
    timestamp: str

    # Timing results (in milliseconds)
    min_time_ms: float
    max_time_ms: float
    mean_time_ms: float
    median_time_ms: float
    std_dev_ms: float
    percentile_95_ms: float
    percentile_99_ms: float

    # Throughput metrics
    operations_per_second: float
    megabytes_per_second: float = 0.0

    # Resource usage
    avg_cpu_percent: float = 0.0
    peak_cpu_percent: float = 0.0
    avg_memory_mb: float = 0.0
    peak_memory_mb: float = 0.0
    avg_gpu_percent: float = 0.0
    peak_gpu_percent: float = 0.0

    # Frame metrics (if applicable)
    total_frames: int = 0
    dropped_frames: int = 0
    avg_fps: float = 0.0
    min_fps: float = 0.0
    max_fps: float = 0.0

    # Configuration used
    config: Dict[str, Any] = None
    notes: str = ""


@dataclass
class BenchmarkSuite:
    """Collection of benchmark results for comparison."""
    suite_name: str
    platform: Platform
    timestamp: str
    results: List[BenchmarkResult]
    system_info: Dict[str, Any]


class BenchmarkRunner:
    """Runs performance benchmarks and collects results."""

    def __init__(self, output_dir: Optional[Path] = None):
        """Initialize benchmark runner."""
        self.platform_detector = PlatformDetector()
        self.platform = self.platform_detector.detect()
        self.capabilities = self.platform_detector.get_capabilities()

        self.output_dir = output_dir or Path("benchmark_results")
        self.output_dir.mkdir(exist_ok=True)

        self.results: List[BenchmarkResult] = []

    def _measure_operation(self, operation: Callable, iterations: int = 100,
                          warmup: int = 10) -> Tuple[List[float], Dict[str, float]]:
        """Measure timing for an operation."""
        import psutil
        process = psutil.Process()

        # Warmup runs
        for _ in range(warmup):
            operation()

        # Actual measurements
        times = []
        cpu_samples = []
        memory_samples = []

        for _ in range(iterations):
            # Pre-measurement
            cpu_before = process.cpu_percent()
            mem_before = process.memory_info().rss / (1024 * 1024)

            # Measure operation
            start = time.perf_counter()
            operation()
            end = time.perf_counter()

            # Post-measurement
            cpu_after = process.cpu_percent()
            mem_after = process.memory_info().rss / (1024 * 1024)

            times.append((end - start) * 1000)  # Convert to ms
            cpu_samples.append((cpu_before + cpu_after) / 2)
            memory_samples.append((mem_before + mem_after) / 2)

        # Calculate statistics
        resources = {
            'avg_cpu_percent': statistics.mean(cpu_samples),
            'peak_cpu_percent': max(cpu_samples),
            'avg_memory_mb': statistics.mean(memory_samples),
            'peak_memory_mb': max(memory_samples),
        }

        return times, resources

    def benchmark_rendering(self, resolution: Tuple[int, int] = (128, 128),
                          frames: int = 1000) -> BenchmarkResult:
        """Benchmark pure rendering performance."""
        logger.info(f"Running rendering benchmark ({resolution[0]}x{resolution[1]}, {frames} frames)")

        # Create test framebuffer
        framebuffer = np.zeros((*resolution, 4), dtype=np.uint8)

        def render_operation():
            # Simulate rendering operations
            # Fill with gradient
            framebuffer[:, :, 0] = np.linspace(0, 255, resolution[0])[:, np.newaxis]
            framebuffer[:, :, 1] = np.linspace(0, 255, resolution[1])[np.newaxis, :]
            framebuffer[:, :, 2] = 128

            # Apply simple effect (blur simulation)
            kernel = np.ones((3, 3)) / 9
            # Simplified convolution (in real scenario, use scipy.ndimage)
            for c in range(3):
                framebuffer[1:-1, 1:-1, c] = (
                    framebuffer[:-2, :-2, c] / 9 +
                    framebuffer[:-2, 1:-1, c] / 9 +
                    framebuffer[:-2, 2:, c] / 9 +
                    framebuffer[1:-1, :-2, c] / 9 +
                    framebuffer[1:-1, 1:-1, c] / 9 +
                    framebuffer[1:-1, 2:, c] / 9 +
                    framebuffer[2:, :-2, c] / 9 +
                    framebuffer[2:, 1:-1, c] / 9 +
                    framebuffer[2:, 2:, c] / 9
                )

        times, resources = self._measure_operation(render_operation, iterations=frames)

        # Calculate frame metrics
        total_time_s = sum(times) / 1000
        avg_fps = frames / total_time_s if total_time_s > 0 else 0
        min_fps = 1000 / max(times) if times else 0
        max_fps = 1000 / min(times) if times else 0

        result = BenchmarkResult(
            benchmark_type=BenchmarkType.RENDERING,
            name=f"Rendering_{resolution[0]}x{resolution[1]}",
            platform=self.platform.name,
            timestamp=datetime.now().isoformat(),
            min_time_ms=min(times),
            max_time_ms=max(times),
            mean_time_ms=statistics.mean(times),
            median_time_ms=statistics.median(times),
            std_dev_ms=statistics.stdev(times) if len(times) > 1 else 0,
            percentile_95_ms=np.percentile(times, 95),
            percentile_99_ms=np.percentile(times, 99),
            operations_per_second=1000 / statistics.mean(times),
            total_frames=frames,
            avg_fps=avg_fps,
            min_fps=min_fps,
            max_fps=max_fps,
            **resources,
            config={'resolution': resolution, 'frames': frames}
        )

        self.results.append(result)
        return result

    def benchmark_memory_pools(self, pool_size: int = 10,
                              buffer_size: int = 128*128*4,
                              operations: int = 1000) -> BenchmarkResult:
        """Benchmark memory pool performance."""
        logger.info(f"Running memory pool benchmark (pool_size={pool_size}, operations={operations})")

        from .performance import MemoryPool

        pool = MemoryPool(
            element_size=buffer_size,
            pool_size=pool_size,
            use_cuda=False,
            alignment=64
        )

        acquired_buffers = []

        def memory_operation():
            # Acquire and release pattern
            if len(acquired_buffers) < pool_size // 2:
                # Acquire
                buffer_id, buffer = pool.acquire()
                acquired_buffers.append(buffer_id)
                # Write some data
                buffer[:100] = np.random.randint(0, 255, 100, dtype=np.uint8)
            elif acquired_buffers:
                # Release
                buffer_id = acquired_buffers.pop(0)
                pool.release(buffer_id)

        times, resources = self._measure_operation(memory_operation, iterations=operations)

        # Calculate throughput
        bytes_per_operation = buffer_size
        total_bytes = bytes_per_operation * operations
        total_time_s = sum(times) / 1000
        mb_per_second = (total_bytes / (1024 * 1024)) / total_time_s if total_time_s > 0 else 0

        result = BenchmarkResult(
            benchmark_type=BenchmarkType.MEMORY,
            name=f"MemoryPool_{pool_size}x{buffer_size}",
            platform=self.platform.name,
            timestamp=datetime.now().isoformat(),
            min_time_ms=min(times),
            max_time_ms=max(times),
            mean_time_ms=statistics.mean(times),
            median_time_ms=statistics.median(times),
            std_dev_ms=statistics.stdev(times) if len(times) > 1 else 0,
            percentile_95_ms=np.percentile(times, 95),
            percentile_99_ms=np.percentile(times, 99),
            operations_per_second=1000 / statistics.mean(times),
            megabytes_per_second=mb_per_second,
            **resources,
            config={'pool_size': pool_size, 'buffer_size': buffer_size, 'operations': operations}
        )

        # Cleanup
        pool.clear()

        self.results.append(result)
        return result

    def benchmark_texture_transfer(self, texture_size: Tuple[int, int] = (64, 64),
                                  textures: int = 100) -> BenchmarkResult:
        """Benchmark texture transfer performance."""
        logger.info(f"Running texture transfer benchmark ({texture_size[0]}x{texture_size[1]}, {textures} textures)")

        # Create test textures
        texture_data = np.random.randint(0, 255,
                                        (*texture_size, 4),
                                        dtype=np.uint8)

        # Initialize optimizer for texture processing
        optimizer = PerformanceOptimizer()

        def texture_operation():
            # Simulate texture upload/processing
            optimized = optimizer.optimize_texture(texture_data)
            # Simulate format conversion
            rgba_to_rgb565 = (
                ((optimized[:, :, 0] >> 3) << 11) |
                ((optimized[:, :, 1] >> 2) << 5) |
                (optimized[:, :, 2] >> 3)
            )
            return rgba_to_rgb565

        times, resources = self._measure_operation(texture_operation, iterations=textures)

        # Calculate throughput
        bytes_per_texture = texture_size[0] * texture_size[1] * 4
        total_bytes = bytes_per_texture * textures
        total_time_s = sum(times) / 1000
        mb_per_second = (total_bytes / (1024 * 1024)) / total_time_s if total_time_s > 0 else 0

        result = BenchmarkResult(
            benchmark_type=BenchmarkType.TEXTURE_TRANSFER,
            name=f"TextureTransfer_{texture_size[0]}x{texture_size[1]}",
            platform=self.platform.name,
            timestamp=datetime.now().isoformat(),
            min_time_ms=min(times),
            max_time_ms=max(times),
            mean_time_ms=statistics.mean(times),
            median_time_ms=statistics.median(times),
            std_dev_ms=statistics.stdev(times) if len(times) > 1 else 0,
            percentile_95_ms=np.percentile(times, 95),
            percentile_99_ms=np.percentile(times, 99),
            operations_per_second=1000 / statistics.mean(times),
            megabytes_per_second=mb_per_second,
            **resources,
            config={'texture_size': texture_size, 'textures': textures}
        )

        optimizer.cleanup()

        self.results.append(result)
        return result

    def benchmark_simd_operations(self, array_size: int = 1024*1024,
                                 operations: int = 100) -> BenchmarkResult:
        """Benchmark SIMD/NEON operations."""
        logger.info(f"Running SIMD benchmark (array_size={array_size}, operations={operations})")

        # Create test arrays
        array_a = np.random.randn(array_size).astype(np.float32)
        array_b = np.random.randn(array_size).astype(np.float32)
        result_array = np.zeros(array_size, dtype=np.float32)

        def simd_operation():
            # NumPy automatically uses SIMD when available
            # These operations will use NEON on ARM
            result_array[:] = array_a * array_b + 0.5
            result_array[:] = np.sqrt(np.abs(result_array))
            result_array[:] = np.clip(result_array, 0, 1)

        times, resources = self._measure_operation(simd_operation, iterations=operations)

        # Calculate throughput
        elements_per_op = array_size * 3  # 3 operations
        total_elements = elements_per_op * operations
        total_time_s = sum(times) / 1000
        mops = (total_elements / 1e6) / total_time_s if total_time_s > 0 else 0

        result = BenchmarkResult(
            benchmark_type=BenchmarkType.CPU_SIMD,
            name=f"SIMD_{array_size}",
            platform=self.platform.name,
            timestamp=datetime.now().isoformat(),
            min_time_ms=min(times),
            max_time_ms=max(times),
            mean_time_ms=statistics.mean(times),
            median_time_ms=statistics.median(times),
            std_dev_ms=statistics.stdev(times) if len(times) > 1 else 0,
            percentile_95_ms=np.percentile(times, 95),
            percentile_99_ms=np.percentile(times, 99),
            operations_per_second=mops * 1e6,  # Convert to ops/sec
            **resources,
            config={'array_size': array_size, 'operations': operations},
            notes=f"MFLOPS: {mops:.2f}"
        )

        self.results.append(result)
        return result

    def benchmark_full_pipeline(self, duration_seconds: int = 10,
                               target_fps: int = 60) -> BenchmarkResult:
        """Benchmark the complete eye rendering pipeline."""
        logger.info(f"Running full pipeline benchmark ({duration_seconds}s @ {target_fps} FPS)")

        # Initialize full optimizer with target settings
        config = OptimizationConfig(
            target_fps=target_fps,
            enable_adaptive_quality=True,
            enable_frame_skipping=True,
            performance_mode=PerformanceMode.PERFORMANCE
        )
        optimizer = PerformanceOptimizer(config)
        optimizer.setup_thread_affinity()

        # Tracking variables
        frame_times = []
        start_time = time.perf_counter()
        frame_count = 0
        target_frame_time = 1.0 / target_fps

        while time.perf_counter() - start_time < duration_seconds:
            frame_start = time.perf_counter()

            # Begin frame
            if optimizer.begin_frame():
                # Simulate full pipeline work
                buffer_id, buffer = optimizer.acquire_frame_buffer()

                # Rendering work
                buffer[:1000] = np.random.randint(0, 255, 1000, dtype=np.uint8)

                # Release buffer
                optimizer.release_frame_buffer(buffer_id)

                # End frame
                optimizer.end_frame()

                frame_count += 1

            frame_time = time.perf_counter() - frame_start
            frame_times.append(frame_time * 1000)

            # Sleep to maintain target FPS
            sleep_time = target_frame_time - frame_time
            if sleep_time > 0:
                time.sleep(sleep_time)

        # Get final metrics
        metrics = optimizer.get_metrics()

        result = BenchmarkResult(
            benchmark_type=BenchmarkType.FULL_PIPELINE,
            name=f"FullPipeline_{target_fps}FPS",
            platform=self.platform.name,
            timestamp=datetime.now().isoformat(),
            min_time_ms=min(frame_times),
            max_time_ms=max(frame_times),
            mean_time_ms=statistics.mean(frame_times),
            median_time_ms=statistics.median(frame_times),
            std_dev_ms=statistics.stdev(frame_times) if len(frame_times) > 1 else 0,
            percentile_95_ms=np.percentile(frame_times, 95),
            percentile_99_ms=np.percentile(frame_times, 99),
            operations_per_second=frame_count / duration_seconds,
            avg_cpu_percent=metrics.cpu_usage_percent,
            avg_memory_mb=metrics.memory_usage_mb,
            total_frames=frame_count,
            dropped_frames=metrics.dropped_frames,
            avg_fps=metrics.fps_average,
            min_fps=metrics.fps_min,
            max_fps=metrics.fps_max,
            config={'duration_seconds': duration_seconds, 'target_fps': target_fps},
            notes=optimizer.get_report()
        )

        optimizer.cleanup()

        self.results.append(result)
        return result

    def run_all_benchmarks(self) -> BenchmarkSuite:
        """Run all benchmark types and return a suite of results."""
        logger.info("Running complete benchmark suite")

        # Run individual benchmarks
        self.benchmark_rendering()
        self.benchmark_memory_pools()
        self.benchmark_texture_transfer()
        self.benchmark_simd_operations()
        self.benchmark_full_pipeline()

        # Create suite
        suite = BenchmarkSuite(
            suite_name="Complete Performance Benchmark",
            platform=self.platform,
            timestamp=datetime.now().isoformat(),
            results=self.results,
            system_info={
                'platform': self.platform.name,
                'cpu_cores': self.capabilities.cpu_cores,
                'gpu_available': self.capabilities.gpu_available,
                'spi_max_speed': self.capabilities.spi.max_speed_hz,
                'dma_supported': self.capabilities.spi.dma.supported,
            }
        )

        # Save results
        self.save_results(suite)

        return suite

    def save_results(self, suite: BenchmarkSuite):
        """Save benchmark results to file."""
        filename = f"benchmark_{self.platform.name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        filepath = self.output_dir / filename

        # Convert to dict for JSON serialization
        suite_dict = {
            'suite_name': suite.suite_name,
            'platform': suite.platform.name,
            'timestamp': suite.timestamp,
            'system_info': suite.system_info,
            'results': [asdict(r) for r in suite.results]
        }

        with open(filepath, 'w') as f:
            json.dump(suite_dict, f, indent=2)

        logger.info(f"Saved benchmark results to {filepath}")

    def generate_report(self, suite: BenchmarkSuite, save_plots: bool = True) -> str:
        """Generate a detailed performance report with visualizations."""
        report = []
        report.append(f"# Performance Benchmark Report")
        report.append(f"Platform: {suite.platform.name}")
        report.append(f"Timestamp: {suite.timestamp}")
        report.append("")

        # System Information
        report.append("## System Information")
        for key, value in suite.system_info.items():
            report.append(f"- {key}: {value}")
        report.append("")

        # Results Summary
        report.append("## Results Summary")
        for result in suite.results:
            report.append(f"\n### {result.name}")
            report.append(f"- Mean time: {result.mean_time_ms:.2f}ms")
            report.append(f"- Min/Max: {result.min_time_ms:.2f}ms / {result.max_time_ms:.2f}ms")
            report.append(f"- 95th percentile: {result.percentile_95_ms:.2f}ms")

            if result.avg_fps > 0:
                report.append(f"- Average FPS: {result.avg_fps:.1f}")
                report.append(f"- FPS range: {result.min_fps:.1f} - {result.max_fps:.1f}")

            if result.megabytes_per_second > 0:
                report.append(f"- Throughput: {result.megabytes_per_second:.2f} MB/s")

            if result.dropped_frames > 0:
                drop_rate = 100 * result.dropped_frames / max(1, result.total_frames)
                report.append(f"- Dropped frames: {result.dropped_frames} ({drop_rate:.1f}%)")

        # Generate plots
        if save_plots:
            self._generate_plots(suite)
            report.append("\n## Performance Visualizations")
            report.append("See generated plots in benchmark_results/")

        # Save text report
        report_text = "\n".join(report)
        report_file = self.output_dir / f"report_{suite.platform.name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
        with open(report_file, 'w') as f:
            f.write(report_text)

        logger.info(f"Generated report: {report_file}")
        return report_text

    def _generate_plots(self, suite: BenchmarkSuite):
        """Generate visualization plots for benchmark results."""
        # Performance comparison plot
        fig, axes = plt.subplots(2, 2, figsize=(12, 10))
        fig.suptitle(f'Performance Benchmark Results - {suite.platform.name}')

        # Plot 1: Frame times comparison
        ax = axes[0, 0]
        names = [r.name for r in suite.results if r.mean_time_ms > 0]
        means = [r.mean_time_ms for r in suite.results if r.mean_time_ms > 0]
        mins = [r.min_time_ms for r in suite.results if r.mean_time_ms > 0]
        maxs = [r.max_time_ms for r in suite.results if r.mean_time_ms > 0]

        x = np.arange(len(names))
        ax.bar(x, means, label='Mean')
        ax.errorbar(x, means, yerr=[np.array(means) - np.array(mins),
                                     np.array(maxs) - np.array(means)],
                   fmt='none', color='black', capsize=5)
        ax.set_xlabel('Benchmark')
        ax.set_ylabel('Time (ms)')
        ax.set_title('Frame Time Comparison')
        ax.set_xticks(x)
        ax.set_xticklabels(names, rotation=45, ha='right')
        ax.legend()

        # Plot 2: FPS results
        ax = axes[0, 1]
        fps_results = [(r.name, r.avg_fps, r.min_fps, r.max_fps)
                      for r in suite.results if r.avg_fps > 0]
        if fps_results:
            names, avgs, mins, maxs = zip(*fps_results)
            x = np.arange(len(names))
            ax.bar(x, avgs, label='Average FPS')
            ax.errorbar(x, avgs, yerr=[np.array(avgs) - np.array(mins),
                                       np.array(maxs) - np.array(avgs)],
                       fmt='none', color='black', capsize=5)
            ax.axhline(y=60, color='g', linestyle='--', label='60 FPS Target')
            ax.axhline(y=30, color='r', linestyle='--', label='30 FPS Minimum')
            ax.set_xlabel('Benchmark')
            ax.set_ylabel('FPS')
            ax.set_title('FPS Performance')
            ax.set_xticks(x)
            ax.set_xticklabels(names, rotation=45, ha='right')
            ax.legend()

        # Plot 3: CPU Usage
        ax = axes[1, 0]
        cpu_results = [(r.name, r.avg_cpu_percent, r.peak_cpu_percent)
                      for r in suite.results if r.avg_cpu_percent > 0]
        if cpu_results:
            names, avgs, peaks = zip(*cpu_results)
            x = np.arange(len(names))
            width = 0.35
            ax.bar(x - width/2, avgs, width, label='Average')
            ax.bar(x + width/2, peaks, width, label='Peak')
            ax.set_xlabel('Benchmark')
            ax.set_ylabel('CPU Usage (%)')
            ax.set_title('CPU Usage Comparison')
            ax.set_xticks(x)
            ax.set_xticklabels(names, rotation=45, ha='right')
            ax.legend()

        # Plot 4: Memory Usage
        ax = axes[1, 1]
        mem_results = [(r.name, r.avg_memory_mb, r.peak_memory_mb)
                      for r in suite.results if r.avg_memory_mb > 0]
        if mem_results:
            names, avgs, peaks = zip(*mem_results)
            x = np.arange(len(names))
            width = 0.35
            ax.bar(x - width/2, avgs, width, label='Average')
            ax.bar(x + width/2, peaks, width, label='Peak')
            ax.set_xlabel('Benchmark')
            ax.set_ylabel('Memory (MB)')
            ax.set_title('Memory Usage Comparison')
            ax.set_xticks(x)
            ax.set_xticklabels(names, rotation=45, ha='right')
            ax.legend()

        plt.tight_layout()
        plot_file = self.output_dir / f"benchmark_plot_{suite.platform.name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        plt.savefig(plot_file, dpi=150)
        plt.close()

        logger.info(f"Saved plot to {plot_file}")


def compare_benchmarks(suite1: BenchmarkSuite, suite2: BenchmarkSuite) -> str:
    """Compare two benchmark suites and generate a comparison report."""
    report = []
    report.append("# Benchmark Comparison Report")
    report.append(f"Suite 1: {suite1.suite_name} ({suite1.platform.name})")
    report.append(f"Suite 2: {suite2.suite_name} ({suite2.platform.name})")
    report.append("")

    # Match results by name
    suite1_by_name = {r.name: r for r in suite1.results}
    suite2_by_name = {r.name: r for r in suite2.results}

    common_benchmarks = set(suite1_by_name.keys()) & set(suite2_by_name.keys())

    for name in sorted(common_benchmarks):
        r1 = suite1_by_name[name]
        r2 = suite2_by_name[name]

        report.append(f"\n## {name}")

        # Time comparison
        time_diff = ((r2.mean_time_ms - r1.mean_time_ms) / r1.mean_time_ms) * 100
        report.append(f"- Mean time: {r1.mean_time_ms:.2f}ms → {r2.mean_time_ms:.2f}ms "
                     f"({'↑' if time_diff > 0 else '↓'}{abs(time_diff):.1f}%)")

        # FPS comparison
        if r1.avg_fps > 0 and r2.avg_fps > 0:
            fps_diff = ((r2.avg_fps - r1.avg_fps) / r1.avg_fps) * 100
            report.append(f"- Average FPS: {r1.avg_fps:.1f} → {r2.avg_fps:.1f} "
                         f"({'↑' if fps_diff > 0 else '↓'}{abs(fps_diff):.1f}%)")

        # CPU comparison
        if r1.avg_cpu_percent > 0 and r2.avg_cpu_percent > 0:
            cpu_diff = ((r2.avg_cpu_percent - r1.avg_cpu_percent) / r1.avg_cpu_percent) * 100
            report.append(f"- CPU usage: {r1.avg_cpu_percent:.1f}% → {r2.avg_cpu_percent:.1f}% "
                         f"({'↑' if cpu_diff > 0 else '↓'}{abs(cpu_diff):.1f}%)")

    return "\n".join(report)


if __name__ == "__main__":
    # Example usage
    runner = BenchmarkRunner()

    # Run complete benchmark suite
    suite = runner.run_all_benchmarks()

    # Generate report
    report = runner.generate_report(suite)
    print(report)