"""
Performance optimization module for ChatterPi Eyes.

This module provides comprehensive performance optimization capabilities
for achieving 60+ FPS on embedded hardware platforms.
"""

from .performance import (
    # Main optimizer
    PerformanceOptimizer,
    get_optimizer,

    # Configuration
    OptimizationConfig,
    PerformanceMode,
    LoadLevel,

    # Metrics
    PerformanceMetrics,

    # Components
    MemoryPool,
    CPUOptimizer,
    GPUOptimizer,
    AdaptiveQualityManager,
    PerformanceMonitor,
)

from .benchmark import (
    # Benchmarking
    BenchmarkRunner,
    BenchmarkType,
    BenchmarkResult,
    BenchmarkSuite,
    compare_benchmarks,
)

__all__ = [
    # Performance module
    'PerformanceOptimizer',
    'get_optimizer',
    'OptimizationConfig',
    'PerformanceMode',
    'LoadLevel',
    'PerformanceMetrics',
    'MemoryPool',
    'CPUOptimizer',
    'GPUOptimizer',
    'AdaptiveQualityManager',
    'PerformanceMonitor',

    # Benchmark module
    'BenchmarkRunner',
    'BenchmarkType',
    'BenchmarkResult',
    'BenchmarkSuite',
    'compare_benchmarks',
]

__version__ = '1.0.0'