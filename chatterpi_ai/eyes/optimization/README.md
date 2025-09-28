# ChatterPi Eyes Performance Optimization Module

This module provides comprehensive performance optimization for the ChatterPi animatronic eyes system, targeting 60+ FPS on embedded platforms including Jetson Orin Nano and Raspberry Pi 5.

## Features

### Platform Detection & Optimization
- **Auto-detection** of hardware capabilities (CPU cores, GPU, memory)
- **Platform-specific optimizations**:
  - Jetson Orin Nano: CUDA acceleration, 6-core optimization
  - Raspberry Pi 5: ARM NEON SIMD, 4-core optimization
  - Raspberry Pi 4: Compatible with reduced capabilities

### CPU Optimization
- **Thread affinity binding** for critical paths
- **Core assignment**:
  - Render thread → Performance cores
  - Animation thread → Efficiency cores
  - I/O thread → Dedicated core
- **ARM NEON/SIMD** acceleration for array operations
- **Zero-copy paths** for framebuffers

### Memory Management
- **Pre-allocated memory pools** for frame buffers
- **Aligned memory** for DMA transfers (64-byte alignment)
- **Texture cache** with configurable size
- **CUDA memory pooling** on Jetson platforms

### Adaptive Quality Management
- **Dynamic LOD** (Level of Detail) for animations
- **Resolution scaling** under load (50%-100%)
- **Effect quality adjustment** based on performance
- **Frame skipping** when necessary (max 2 consecutive)
- **Automatic quality levels**:
  - IDLE: 100% quality
  - LOW: 100% quality
  - MODERATE: 90% quality
  - HIGH: 75% quality
  - CRITICAL: 50% quality

### Performance Monitoring
- **Real-time metrics**:
  - FPS (current, average, min, max)
  - Frame time analysis (ms)
  - CPU/GPU usage (%)
  - Memory usage (MB)
  - Temperature monitoring
  - Dropped frame tracking
- **Performance reports** with detailed statistics

### Benchmarking Suite
- **Comprehensive benchmarks**:
  - Rendering performance
  - Memory pool efficiency
  - Texture transfer speeds
  - SIMD/NEON operations
  - Full pipeline testing
  - DMA transfer performance
- **Automated testing** with result visualization
- **Performance regression detection**

## Installation

```bash
# Install required dependencies
pip install psutil numpy

# Optional: For CUDA support on Jetson
pip install cupy

# Optional: For benchmarking with plots
pip install matplotlib
```

## Quick Start

### Basic Usage

```python
from chatterpi_ai.eyes.optimization import PerformanceOptimizer, OptimizationConfig

# Create optimizer with custom config
config = OptimizationConfig(
    target_fps=60,
    enable_adaptive_quality=True,
    performance_mode=PerformanceMode.PERFORMANCE
)

optimizer = PerformanceOptimizer(config)

# Setup thread affinity for optimal performance
optimizer.setup_thread_affinity()

# In your render loop
while running:
    # Check if frame should be rendered
    if optimizer.begin_frame():
        # Get buffer from pool
        buffer_id, buffer = optimizer.acquire_frame_buffer()

        # Do your rendering...
        render_eyes(buffer)

        # Release buffer
        optimizer.release_frame_buffer(buffer_id)

    # End frame and check for quality adjustments
    optimizer.end_frame()

    # Get performance metrics
    if frame_count % 60 == 0:
        metrics = optimizer.get_metrics()
        print(f"FPS: {metrics.fps_current:.1f}")
```

### Running the Demo

```bash
# Run performance demo
python example_usage.py --mode demo

# Run adaptive quality demo
python example_usage.py --mode adaptive

# Run benchmarks
python example_usage.py --mode benchmark

# Run everything
python example_usage.py --mode all
```

## Performance Modes

### ULTRA_LOW_POWER
- Target: Maximum battery life
- FPS: 30
- Quality: 50%
- Best for: Battery-powered operation

### BALANCED (Default)
- Target: Balance performance and power
- FPS: 60
- Quality: Adaptive (50-100%)
- Best for: Normal operation

### PERFORMANCE
- Target: Prioritize performance
- FPS: 60+
- Quality: 90-100%
- Best for: Demos and shows

### MAX_PERFORMANCE
- Target: Maximum performance, ignore thermals
- FPS: 60+
- Quality: 100%
- Best for: Short bursts, benchmarking

## Configuration Options

```python
OptimizationConfig(
    # Target performance
    target_fps=60,
    min_acceptable_fps=30,

    # CPU optimization
    enable_cpu_affinity=True,
    render_thread_cores=[0],    # Specify cores

    # Memory optimization
    enable_memory_pools=True,
    frame_buffer_pool_size=4,
    texture_cache_size_mb=64,

    # GPU optimization
    enable_gpu_acceleration=True,
    enable_cuda=True,            # Jetson only
    enable_neon=True,            # ARM SIMD

    # Adaptive optimization
    enable_adaptive_quality=True,
    enable_frame_skipping=True,
    max_skip_frames=2,

    # DMA and zero-copy
    enable_dma=True,
    enable_zero_copy=True,
    dma_alignment=64,

    # Power management
    performance_mode=PerformanceMode.BALANCED,
    thermal_throttle_temp=75.0,
    critical_temp=85.0,

    # Monitoring
    enable_monitoring=True,
    metrics_window_size=120,
)
```

## Benchmarking

### Running Benchmarks

```python
from chatterpi_ai.eyes.optimization import BenchmarkRunner

runner = BenchmarkRunner()

# Run all benchmarks
suite = runner.run_all_benchmarks()

# Generate report with plots
report = runner.generate_report(suite, save_plots=True)
```

### Benchmark Types

- **Rendering**: Pure rendering performance test
- **Memory Pools**: Buffer allocation efficiency
- **Texture Transfer**: GPU texture upload/download
- **SIMD Operations**: ARM NEON performance
- **Full Pipeline**: Complete eye rendering system
- **DMA Transfer**: Direct memory access speed

### Performance Targets

| Platform | Target FPS | CPU Usage | Memory |
|----------|-----------|-----------|---------|
| Jetson Orin Nano | 60+ | <40% | <200MB |
| Raspberry Pi 5 | 60 | <60% | <150MB |
| Raspberry Pi 4 | 30-45 | <80% | <100MB |

## Platform-Specific Notes

### Jetson Orin Nano
- 6-core ARM Cortex-A78AE CPU
- NVIDIA Ampere GPU with CUDA support
- Uses performance cores (4-5) for critical threads
- Supports zero-copy DMA transfers
- Max SPI speed: 50 MHz

### Raspberry Pi 5
- 4-core ARM Cortex-A76 CPU
- VideoCore VII GPU
- ARM NEON SIMD acceleration
- Hardware PWM on pins 12, 13, 18, 19
- Max SPI speed: 125 MHz

### Raspberry Pi 4
- 4-core ARM Cortex-A72 CPU
- VideoCore VI GPU
- Limited zero-copy support
- Max SPI speed: 50 MHz (practical)

## Troubleshooting

### Low FPS
1. Check CPU temperature: `optimizer.get_metrics().temperature_cpu`
2. Enable adaptive quality: `enable_adaptive_quality=True`
3. Reduce target FPS: `target_fps=30`
4. Enable frame skipping: `enable_frame_skipping=True`

### High CPU Usage
1. Enable CPU affinity: `enable_cpu_affinity=True`
2. Use memory pools: `enable_memory_pools=True`
3. Enable GPU acceleration if available
4. Reduce quality settings

### Memory Issues
1. Reduce pool sizes: `frame_buffer_pool_size=2`
2. Disable texture cache: `texture_cache_size_mb=0`
3. Use smaller resolutions
4. Enable adaptive quality

## API Reference

### PerformanceOptimizer

Main optimization orchestrator.

**Methods:**
- `setup_thread_affinity()`: Configure CPU affinity
- `begin_frame() -> bool`: Start frame, returns if should render
- `end_frame()`: End frame and adjust quality
- `acquire_frame_buffer() -> (id, buffer)`: Get buffer from pool
- `release_frame_buffer(id)`: Return buffer to pool
- `get_metrics() -> PerformanceMetrics`: Get current metrics
- `get_report() -> str`: Get formatted report
- `set_performance_mode(mode)`: Change performance mode

### PerformanceMetrics

Performance measurement data.

**Fields:**
- `fps_current`, `fps_average`, `fps_min`, `fps_max`
- `frame_time_ms`, `frame_time_min_ms`, `frame_time_max_ms`
- `cpu_usage_percent`, `memory_usage_mb`, `gpu_usage_percent`
- `temperature_cpu`, `temperature_gpu`
- `dropped_frames`, `total_frames`

### BenchmarkRunner

Performance testing suite.

**Methods:**
- `benchmark_rendering()`: Test rendering performance
- `benchmark_memory_pools()`: Test memory allocation
- `benchmark_texture_transfer()`: Test GPU transfers
- `benchmark_simd_operations()`: Test SIMD/NEON
- `benchmark_full_pipeline()`: Test complete system
- `run_all_benchmarks()`: Run complete suite
- `generate_report()`: Create report with plots

## Contributing

When adding new optimizations:
1. Add platform detection in `performance.py`
2. Implement optimization in appropriate class
3. Add benchmark in `benchmark.py`
4. Update this README with new features

## License

Part of the ChatterPi project. See main project license.