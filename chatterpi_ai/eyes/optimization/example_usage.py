#!/usr/bin/env python3
"""
Example usage of the ChatterPi Eyes performance optimization module.

This demonstrates how to integrate the performance optimizer with
the existing eye rendering system for maximum performance.
"""

import asyncio
import logging
import time
import signal
import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from optimization import (
    PerformanceOptimizer,
    OptimizationConfig,
    PerformanceMode,
    BenchmarkRunner,
    get_optimizer
)

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class OptimizedEyeRenderer:
    """Example eye renderer with performance optimization."""

    def __init__(self):
        """Initialize the optimized renderer."""
        # Configure optimization settings
        config = OptimizationConfig(
            target_fps=60,
            min_acceptable_fps=30,
            enable_cpu_affinity=True,
            enable_memory_pools=True,
            enable_adaptive_quality=True,
            enable_frame_skipping=True,
            performance_mode=PerformanceMode.PERFORMANCE,
            enable_monitoring=True
        )

        # Initialize optimizer
        self.optimizer = PerformanceOptimizer(config)
        self.running = False
        self.frame_count = 0

        logger.info(f"Initialized renderer on {self.optimizer.platform.name}")
        logger.info(f"CPU cores: {self.optimizer.capabilities.cpu_cores}, "
                   f"GPU: {self.optimizer.capabilities.gpu_available}")

    def setup(self):
        """Setup the renderer and configure thread affinity."""
        # Configure thread affinity for optimal performance
        self.optimizer.setup_thread_affinity()

        # Get recommended settings based on platform
        settings = self.optimizer.get_recommended_settings()
        logger.info(f"Recommended settings: {settings}")

        # Apply settings to renderer
        self.apply_settings(settings)

    def apply_settings(self, settings: dict):
        """Apply optimization settings to the renderer."""
        self.resolution_scale = settings.get('resolution_scale', 1.0)
        self.enable_effects = settings.get('enable_effects', True)
        self.batch_size = settings.get('batch_size', 2)
        self.prefetch_frames = settings.get('prefetch_frames', 2)
        self.use_dma = settings.get('enable_dma', False)

        logger.info(f"Applied settings - Resolution: {self.resolution_scale:.0%}, "
                   f"Effects: {self.enable_effects}, DMA: {self.use_dma}")

    async def render_frame(self):
        """Render a single frame with optimization."""
        # Check if frame should be rendered
        if not self.optimizer.begin_frame():
            # Frame skipped for performance
            return

        try:
            # Acquire frame buffer from pool
            buffer_id, buffer = self.optimizer.acquire_frame_buffer()

            # Simulate rendering work
            await self.simulate_rendering(buffer)

            # Apply post-processing if enabled
            if self.enable_effects:
                await self.apply_effects(buffer)

            # Send to display (simulated)
            await self.send_to_display(buffer)

            # Release buffer back to pool
            self.optimizer.release_frame_buffer(buffer_id)

            self.frame_count += 1

        finally:
            # End frame timing and check for quality adjustments
            self.optimizer.end_frame()

    async def simulate_rendering(self, buffer):
        """Simulate rendering work."""
        # Simulate some CPU work
        import numpy as np
        buffer[:1000] = np.random.randint(0, 255, 1000, dtype=np.uint8)

        # Simulate rendering time
        await asyncio.sleep(0.008)  # 8ms render time

    async def apply_effects(self, buffer):
        """Apply visual effects."""
        # Simulate effect processing
        await asyncio.sleep(0.002)  # 2ms for effects

    async def send_to_display(self, buffer):
        """Send frame to display."""
        # Simulate display update
        await asyncio.sleep(0.003)  # 3ms for display update

    async def render_loop(self):
        """Main rendering loop."""
        self.running = True
        logger.info("Starting render loop")

        while self.running:
            await self.render_frame()

            # Check performance periodically
            if self.frame_count % 60 == 0:
                metrics = self.optimizer.get_metrics()
                logger.info(f"Performance: {metrics.fps_current:.1f} FPS, "
                           f"CPU: {metrics.cpu_usage_percent:.1f}%, "
                           f"Memory: {metrics.memory_usage_mb:.1f}MB")

                # Check for thermal throttling
                if metrics.temperature_cpu > 75:
                    logger.warning(f"High CPU temperature: {metrics.temperature_cpu:.1f}°C")

    def stop(self):
        """Stop the renderer."""
        self.running = False
        logger.info(f"Stopping renderer after {self.frame_count} frames")

        # Get final performance report
        report = self.optimizer.get_report()
        logger.info(f"Final performance report:\n{report}")

        # Cleanup
        self.optimizer.cleanup()


async def performance_demo():
    """Demonstrate performance optimization features."""
    logger.info("Starting performance optimization demo")

    # Create optimized renderer
    renderer = OptimizedEyeRenderer()
    renderer.setup()

    # Setup signal handler for clean shutdown
    def signal_handler(signum, frame):
        logger.info("Received shutdown signal")
        renderer.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    # Run for 10 seconds
    render_task = asyncio.create_task(renderer.render_loop())
    await asyncio.sleep(10)

    # Stop renderer
    renderer.stop()
    render_task.cancel()

    try:
        await render_task
    except asyncio.CancelledError:
        pass

    logger.info("Demo completed")


async def adaptive_quality_demo():
    """Demonstrate adaptive quality management."""
    logger.info("Starting adaptive quality demo")

    # Create optimizer with aggressive adaptive quality
    config = OptimizationConfig(
        target_fps=60,
        enable_adaptive_quality=True,
        enable_frame_skipping=True,
        performance_mode=PerformanceMode.BALANCED
    )

    optimizer = PerformanceOptimizer(config)

    # Simulate varying load conditions
    for load_level in ['low', 'moderate', 'high', 'critical', 'moderate', 'low']:
        logger.info(f"\n--- Simulating {load_level} load ---")

        # Simulate different CPU loads
        if load_level == 'low':
            cpu_usage = 25
            frame_time = 0.010  # 10ms (100 FPS potential)
        elif load_level == 'moderate':
            cpu_usage = 50
            frame_time = 0.014  # 14ms (71 FPS potential)
        elif load_level == 'high':
            cpu_usage = 75
            frame_time = 0.020  # 20ms (50 FPS potential)
        else:  # critical
            cpu_usage = 90
            frame_time = 0.030  # 30ms (33 FPS potential)

        # Run several frames
        for frame in range(30):
            optimizer.begin_frame()

            # Simulate work
            await asyncio.sleep(frame_time)

            # Manually set metrics for demo
            optimizer.monitor.metrics.cpu_usage_percent = cpu_usage
            optimizer.monitor.metrics.fps_current = 1.0 / frame_time if frame_time > 0 else 60

            optimizer.end_frame()

        # Get quality adjustments
        metrics = optimizer.get_metrics()
        quality = optimizer.quality_manager._current_quality

        logger.info(f"FPS: {metrics.fps_current:.1f}, "
                   f"Quality: {quality:.0%}, "
                   f"CPU: {cpu_usage}%")

    optimizer.cleanup()
    logger.info("Adaptive quality demo completed")


def run_benchmarks():
    """Run performance benchmarks."""
    logger.info("Starting performance benchmarks")

    # Create benchmark runner
    runner = BenchmarkRunner(output_dir=Path("benchmark_results"))

    # Run individual benchmarks
    logger.info("\n--- Rendering Benchmark ---")
    rendering_result = runner.benchmark_rendering(resolution=(128, 128), frames=500)
    logger.info(f"Rendering: {rendering_result.mean_time_ms:.2f}ms average, "
               f"{rendering_result.avg_fps:.1f} FPS")

    logger.info("\n--- Memory Pool Benchmark ---")
    memory_result = runner.benchmark_memory_pools(pool_size=10, operations=1000)
    logger.info(f"Memory: {memory_result.mean_time_ms:.4f}ms per operation, "
               f"{memory_result.megabytes_per_second:.2f} MB/s")

    logger.info("\n--- Texture Transfer Benchmark ---")
    texture_result = runner.benchmark_texture_transfer(texture_size=(64, 64), textures=200)
    logger.info(f"Texture: {texture_result.mean_time_ms:.2f}ms per texture, "
               f"{texture_result.megabytes_per_second:.2f} MB/s")

    logger.info("\n--- SIMD Operations Benchmark ---")
    simd_result = runner.benchmark_simd_operations(array_size=1024*1024, operations=50)
    logger.info(f"SIMD: {simd_result.mean_time_ms:.2f}ms per operation, "
               f"{simd_result.notes}")

    logger.info("\n--- Full Pipeline Benchmark ---")
    pipeline_result = runner.benchmark_full_pipeline(duration_seconds=5, target_fps=60)
    logger.info(f"Pipeline: {pipeline_result.avg_fps:.1f} FPS average, "
               f"{pipeline_result.dropped_frames} dropped frames")

    # Generate report
    suite = runner.run_all_benchmarks()
    report = runner.generate_report(suite, save_plots=True)

    logger.info(f"\nBenchmark complete. Results saved to {runner.output_dir}")


def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(description='ChatterPi Eyes Performance Optimization Demo')
    parser.add_argument('--mode', choices=['demo', 'adaptive', 'benchmark', 'all'],
                       default='demo', help='Demo mode to run')
    parser.add_argument('--performance', choices=['low', 'balanced', 'performance', 'max'],
                       default='performance', help='Performance mode')
    parser.add_argument('--duration', type=int, default=10,
                       help='Demo duration in seconds')

    args = parser.parse_args()

    # Set performance mode
    mode_map = {
        'low': PerformanceMode.ULTRA_LOW_POWER,
        'balanced': PerformanceMode.BALANCED,
        'performance': PerformanceMode.PERFORMANCE,
        'max': PerformanceMode.MAX_PERFORMANCE
    }

    if args.mode == 'demo' or args.mode == 'all':
        asyncio.run(performance_demo())

    if args.mode == 'adaptive' or args.mode == 'all':
        asyncio.run(adaptive_quality_demo())

    if args.mode == 'benchmark' or args.mode == 'all':
        run_benchmarks()


if __name__ == "__main__":
    main()