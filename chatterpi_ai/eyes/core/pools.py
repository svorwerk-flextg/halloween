"""
Resource management pools for ChatterPi eyes system.

This module provides zero-allocation resource pools for high-performance
animatronic eye control at 60+ FPS. It includes:
- Generic object pooling with acquire/release patterns
- Frame buffer pools for numpy arrays
- Command buffer pools for byte operations
- GPU texture pools for rendering
- Memory-mapped buffer support for DMA operations

All pools are thread-safe using asyncio locks and include comprehensive
monitoring and statistics.
"""

from __future__ import annotations
import asyncio
import logging
import mmap
import time
import weakref
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import (
    Any, Callable, Deque, Dict, Generic, List, Optional,
    Set, Tuple, Type, TypeVar, Union
)

import numpy as np

# Import event bus for monitoring
from .events.bus import get_event_bus, EventFactory
from .events.messages import EventCategory, EventPriority

logger = logging.getLogger(__name__)

T = TypeVar('T')


class PoolState(Enum):
    """Pool operational states."""
    IDLE = "idle"
    ACTIVE = "active"
    GROWING = "growing"
    SHRINKING = "shrinking"
    SHUTDOWN = "shutdown"


@dataclass
class PoolStatistics:
    """Statistics for pool monitoring."""

    # Resource counts
    total_resources: int = 0
    available_resources: int = 0
    acquired_resources: int = 0

    # Allocation statistics
    total_acquisitions: int = 0
    total_releases: int = 0
    failed_acquisitions: int = 0

    # Performance metrics
    total_wait_time_ms: float = 0.0
    average_wait_time_ms: float = 0.0
    max_wait_time_ms: float = 0.0
    min_wait_time_ms: float = float('inf')

    # Memory statistics
    estimated_memory_bytes: int = 0
    peak_memory_bytes: int = 0

    # Growth statistics
    growth_events: int = 0
    shrink_events: int = 0
    last_growth_time: Optional[float] = None
    last_shrink_time: Optional[float] = None

    # Timing
    created_at: float = field(default_factory=time.perf_counter)
    last_reset: float = field(default_factory=time.perf_counter)

    def update_wait_time(self, wait_ms: float):
        """Update wait time statistics."""
        self.total_wait_time_ms += wait_ms
        self.max_wait_time_ms = max(self.max_wait_time_ms, wait_ms)
        self.min_wait_time_ms = min(self.min_wait_time_ms, wait_ms)

        if self.total_acquisitions > 0:
            self.average_wait_time_ms = (
                self.total_wait_time_ms / self.total_acquisitions
            )

    def reset(self):
        """Reset statistics while preserving configuration."""
        self.total_acquisitions = 0
        self.total_releases = 0
        self.failed_acquisitions = 0
        self.total_wait_time_ms = 0.0
        self.average_wait_time_ms = 0.0
        self.max_wait_time_ms = 0.0
        self.min_wait_time_ms = float('inf')
        self.growth_events = 0
        self.shrink_events = 0
        self.last_reset = time.perf_counter()


@dataclass
class PoolConfig:
    """Configuration for resource pools."""

    # Size configuration
    initial_size: int = 10
    min_size: int = 5
    max_size: int = 100

    # Growth configuration
    growth_factor: float = 1.5
    shrink_threshold: float = 0.3  # Shrink if usage below 30%
    shrink_delay_seconds: float = 60.0

    # Performance configuration
    acquire_timeout_ms: float = 1000.0
    enable_statistics: bool = True
    enable_monitoring: bool = True

    # Memory configuration
    use_mmap: bool = False
    mmap_file_path: Optional[str] = None
    zero_on_acquire: bool = True
    zero_on_release: bool = False

    # Event configuration
    emit_events: bool = True
    event_threshold_ms: float = 100.0  # Emit event if wait > threshold


class ResourceHandle(Generic[T]):
    """
    Handle for acquired resource with automatic release.

    This ensures resources are properly returned to the pool even
    if exceptions occur.
    """

    def __init__(
        self,
        resource: T,
        pool: 'ObjectPool[T]',
        acquired_at: float
    ):
        """Initialize resource handle."""
        self.resource = resource
        self._pool = weakref.ref(pool)
        self.acquired_at = acquired_at
        self.released = False
        self._lock = asyncio.Lock()

    async def release(self):
        """Explicitly release the resource."""
        async with self._lock:
            if not self.released:
                pool = self._pool()
                if pool:
                    await pool.release(self)
                self.released = True

    async def __aenter__(self) -> T:
        """Context manager entry."""
        return self.resource

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit with automatic release."""
        await self.release()

    def __del__(self):
        """Cleanup on garbage collection."""
        if not self.released:
            logger.warning(
                f"ResourceHandle deleted without release - resource may leak"
            )


class ObjectPool(ABC, Generic[T]):
    """
    Abstract base class for object pools with zero-allocation patterns.

    This provides a generic pooling mechanism with automatic growth,
    shrinking, and comprehensive monitoring.
    """

    def __init__(self, config: Optional[PoolConfig] = None):
        """Initialize object pool."""
        self.config = config or PoolConfig()
        self.state = PoolState.IDLE
        self.statistics = PoolStatistics() if self.config.enable_statistics else None

        # Resource tracking
        self._available: Deque[T] = deque()
        self._acquired: Set[ResourceHandle[T]] = set()
        self._all_resources: List[T] = []

        # Synchronization
        self._lock = asyncio.Lock()
        self._not_empty = asyncio.Condition(self._lock)
        self._shutdown = False

        # Monitoring
        self._last_shrink_check = time.perf_counter()
        self._shrink_task: Optional[asyncio.Task] = None
        self._monitor_task: Optional[asyncio.Task] = None

        # Event bus
        self._event_bus = get_event_bus() if self.config.emit_events else None

    @abstractmethod
    async def _create_resource(self) -> T:
        """Create a new resource instance."""
        pass

    @abstractmethod
    async def _destroy_resource(self, resource: T):
        """Destroy a resource instance."""
        pass

    @abstractmethod
    async def _reset_resource(self, resource: T):
        """Reset resource to clean state for reuse."""
        pass

    @abstractmethod
    def _estimate_resource_size(self, resource: T) -> int:
        """Estimate memory size of resource in bytes."""
        pass

    async def initialize(self):
        """Initialize the pool with initial resources."""
        async with self._lock:
            if self.state != PoolState.IDLE:
                return

            self.state = PoolState.GROWING
            logger.info(f"Initializing pool with {self.config.initial_size} resources")

            # Create initial resources
            for _ in range(self.config.initial_size):
                try:
                    resource = await self._create_resource()
                    self._available.append(resource)
                    self._all_resources.append(resource)

                    if self.statistics:
                        self.statistics.total_resources += 1
                        self.statistics.available_resources += 1
                        self.statistics.estimated_memory_bytes += (
                            self._estimate_resource_size(resource)
                        )
                except Exception as e:
                    logger.error(f"Failed to create resource: {e}")

            self.state = PoolState.ACTIVE

            # Start monitoring tasks
            if self.config.enable_monitoring:
                self._shrink_task = asyncio.create_task(self._shrink_loop())
                self._monitor_task = asyncio.create_task(self._monitor_loop())

            # Emit initialization event
            if self._event_bus:
                await self._event_bus.publish(
                    "pool.initialized",
                    {
                        "pool_type": self.__class__.__name__,
                        "initial_size": len(self._all_resources),
                        "config": {
                            "min_size": self.config.min_size,
                            "max_size": self.config.max_size
                        }
                    },
                    category=EventCategory.SYSTEM,
                    priority=EventPriority.LOW
                )

    async def acquire(
        self,
        timeout_ms: Optional[float] = None
    ) -> ResourceHandle[T]:
        """
        Acquire a resource from the pool.

        Args:
            timeout_ms: Optional timeout in milliseconds

        Returns:
            ResourceHandle that must be released after use

        Raises:
            TimeoutError: If acquisition times out
            RuntimeError: If pool is shutdown
        """
        if self._shutdown:
            raise RuntimeError("Pool is shutdown")

        start_time = time.perf_counter()
        timeout_ms = timeout_ms or self.config.acquire_timeout_ms
        timeout_seconds = timeout_ms / 1000.0

        async with self._not_empty:
            # Try to get available resource
            while not self._available:
                # Check if we can grow
                if len(self._all_resources) < self.config.max_size:
                    await self._grow()
                else:
                    # Wait for resource to become available
                    try:
                        await asyncio.wait_for(
                            self._not_empty.wait(),
                            timeout=timeout_seconds
                        )
                    except asyncio.TimeoutError:
                        wait_ms = (time.perf_counter() - start_time) * 1000

                        if self.statistics:
                            self.statistics.failed_acquisitions += 1

                        if self._event_bus and wait_ms > self.config.event_threshold_ms:
                            await self._event_bus.publish(
                                "pool.acquire_timeout",
                                {
                                    "pool_type": self.__class__.__name__,
                                    "wait_ms": wait_ms,
                                    "pool_size": len(self._all_resources)
                                },
                                category=EventCategory.PERFORMANCE,
                                priority=EventPriority.HIGH
                            )

                        raise TimeoutError(
                            f"Failed to acquire resource within {timeout_ms}ms"
                        )

            # Get resource
            resource = self._available.popleft()

            # Reset if configured
            if self.config.zero_on_acquire:
                await self._reset_resource(resource)

            # Create handle
            handle = ResourceHandle(resource, self, start_time)
            self._acquired.add(handle)

            # Update statistics
            wait_ms = (time.perf_counter() - start_time) * 1000
            if self.statistics:
                self.statistics.acquired_resources += 1
                self.statistics.available_resources -= 1
                self.statistics.total_acquisitions += 1
                self.statistics.update_wait_time(wait_ms)

            # Emit event if wait was long
            if self._event_bus and wait_ms > self.config.event_threshold_ms:
                await self._event_bus.publish(
                    "pool.slow_acquire",
                    {
                        "pool_type": self.__class__.__name__,
                        "wait_ms": wait_ms
                    },
                    category=EventCategory.PERFORMANCE,
                    priority=EventPriority.MEDIUM
                )

            return handle

    async def release(self, handle: ResourceHandle[T]):
        """
        Release a resource back to the pool.

        Args:
            handle: ResourceHandle to release
        """
        async with self._not_empty:
            if handle not in self._acquired:
                logger.warning("Attempting to release unknown handle")
                return

            # Remove from acquired
            self._acquired.discard(handle)

            # Reset if configured
            if self.config.zero_on_release:
                await self._reset_resource(handle.resource)

            # Return to available
            self._available.append(handle.resource)

            # Update statistics
            if self.statistics:
                self.statistics.acquired_resources -= 1
                self.statistics.available_resources += 1
                self.statistics.total_releases += 1

            # Notify waiters
            self._not_empty.notify()

    async def _grow(self):
        """Grow the pool by creating new resources."""
        if self.state == PoolState.GROWING:
            return  # Already growing

        old_state = self.state
        self.state = PoolState.GROWING

        try:
            current_size = len(self._all_resources)
            target_size = min(
                int(current_size * self.config.growth_factor),
                self.config.max_size
            )

            if target_size <= current_size:
                return

            growth = target_size - current_size
            logger.debug(f"Growing pool by {growth} resources")

            for _ in range(growth):
                try:
                    resource = await self._create_resource()
                    self._available.append(resource)
                    self._all_resources.append(resource)

                    if self.statistics:
                        self.statistics.total_resources += 1
                        self.statistics.available_resources += 1
                        self.statistics.estimated_memory_bytes += (
                            self._estimate_resource_size(resource)
                        )
                        self.statistics.growth_events += 1
                        self.statistics.last_growth_time = time.perf_counter()
                        self.statistics.peak_memory_bytes = max(
                            self.statistics.peak_memory_bytes,
                            self.statistics.estimated_memory_bytes
                        )
                except Exception as e:
                    logger.error(f"Failed to create resource during growth: {e}")
                    break

            # Emit growth event
            if self._event_bus:
                await self._event_bus.publish(
                    "pool.grown",
                    {
                        "pool_type": self.__class__.__name__,
                        "new_size": len(self._all_resources),
                        "growth": growth
                    },
                    category=EventCategory.SYSTEM,
                    priority=EventPriority.LOW
                )

        finally:
            self.state = old_state

    async def _shrink(self):
        """Shrink the pool by removing excess resources."""
        async with self._lock:
            if self.state == PoolState.SHRINKING:
                return

            current_size = len(self._all_resources)
            if current_size <= self.config.min_size:
                return

            # Check usage ratio
            usage_ratio = len(self._acquired) / current_size
            if usage_ratio > self.config.shrink_threshold:
                return

            old_state = self.state
            self.state = PoolState.SHRINKING

            try:
                # Calculate shrink amount
                target_size = max(
                    self.config.min_size,
                    int(len(self._acquired) / self.config.shrink_threshold)
                )
                shrink = current_size - target_size

                if shrink <= 0:
                    return

                logger.debug(f"Shrinking pool by {shrink} resources")

                # Remove resources
                removed = 0
                while removed < shrink and self._available:
                    resource = self._available.popleft()
                    await self._destroy_resource(resource)
                    self._all_resources.remove(resource)

                    if self.statistics:
                        self.statistics.total_resources -= 1
                        self.statistics.available_resources -= 1
                        self.statistics.estimated_memory_bytes -= (
                            self._estimate_resource_size(resource)
                        )
                        self.statistics.shrink_events += 1
                        self.statistics.last_shrink_time = time.perf_counter()

                    removed += 1

                # Emit shrink event
                if self._event_bus and removed > 0:
                    await self._event_bus.publish(
                        "pool.shrunk",
                        {
                            "pool_type": self.__class__.__name__,
                            "new_size": len(self._all_resources),
                            "removed": removed
                        },
                        category=EventCategory.SYSTEM,
                        priority=EventPriority.LOW
                    )

            finally:
                self.state = old_state

    async def _shrink_loop(self):
        """Background task to periodically check for shrinking."""
        while not self._shutdown:
            try:
                await asyncio.sleep(self.config.shrink_delay_seconds)
                await self._shrink()
            except Exception as e:
                logger.error(f"Error in shrink loop: {e}")

    async def _monitor_loop(self):
        """Background task to emit monitoring events."""
        while not self._shutdown:
            try:
                await asyncio.sleep(30.0)  # Report every 30 seconds

                if self.statistics and self._event_bus:
                    await self._event_bus.publish(
                        "pool.statistics",
                        {
                            "pool_type": self.__class__.__name__,
                            "total_resources": self.statistics.total_resources,
                            "available": self.statistics.available_resources,
                            "acquired": self.statistics.acquired_resources,
                            "acquisitions": self.statistics.total_acquisitions,
                            "avg_wait_ms": self.statistics.average_wait_time_ms,
                            "memory_bytes": self.statistics.estimated_memory_bytes
                        },
                        category=EventCategory.MONITORING,
                        priority=EventPriority.LOW
                    )
            except Exception as e:
                logger.error(f"Error in monitor loop: {e}")

    async def shutdown(self):
        """Shutdown the pool and clean up resources."""
        async with self._lock:
            if self._shutdown:
                return

            self._shutdown = True
            self.state = PoolState.SHUTDOWN

            # Cancel background tasks
            if self._shrink_task:
                self._shrink_task.cancel()
            if self._monitor_task:
                self._monitor_task.cancel()

            # Wait for all resources to be released
            timeout = 5.0
            start = time.perf_counter()
            while self._acquired and (time.perf_counter() - start) < timeout:
                await asyncio.sleep(0.1)

            if self._acquired:
                logger.warning(
                    f"Shutting down with {len(self._acquired)} unreleased resources"
                )

            # Destroy all resources
            for resource in self._all_resources:
                try:
                    await self._destroy_resource(resource)
                except Exception as e:
                    logger.error(f"Error destroying resource: {e}")

            self._available.clear()
            self._all_resources.clear()

            # Emit shutdown event
            if self._event_bus:
                await self._event_bus.publish(
                    "pool.shutdown",
                    {"pool_type": self.__class__.__name__},
                    category=EventCategory.SYSTEM,
                    priority=EventPriority.HIGH
                )

            logger.info(f"{self.__class__.__name__} shutdown complete")

    def get_statistics(self) -> Optional[PoolStatistics]:
        """Get current pool statistics."""
        return self.statistics

    def reset_statistics(self):
        """Reset pool statistics."""
        if self.statistics:
            self.statistics.reset()


class FrameBufferPool(ObjectPool[np.ndarray]):
    """
    Specialized pool for numpy array frame buffers.

    Provides zero-allocation frame buffers for rendering pipelines
    with support for multiple resolutions and formats.
    """

    def __init__(
        self,
        width: int,
        height: int,
        channels: int = 4,
        dtype: np.dtype = np.uint8,
        config: Optional[PoolConfig] = None
    ):
        """
        Initialize frame buffer pool.

        Args:
            width: Buffer width in pixels
            height: Buffer height in pixels
            channels: Number of channels (e.g., 4 for RGBA)
            dtype: Data type for buffer elements
            config: Pool configuration
        """
        super().__init__(config)
        self.width = width
        self.height = height
        self.channels = channels
        self.dtype = dtype
        self.buffer_shape = (height, width, channels)
        self.buffer_size = width * height * channels * np.dtype(dtype).itemsize

        # Memory mapping support
        self._mmap_file = None
        self._mmap = None
        if self.config.use_mmap and self.config.mmap_file_path:
            self._setup_mmap()

    def _setup_mmap(self):
        """Setup memory-mapped file for DMA operations."""
        try:
            import tempfile
            import os

            # Create or open mmap file
            if self.config.mmap_file_path:
                path = self.config.mmap_file_path
            else:
                fd, path = tempfile.mkstemp(prefix="framebuffer_", suffix=".mmap")
                os.close(fd)
                self.config.mmap_file_path = path

            # Calculate total size needed
            total_size = self.buffer_size * self.config.max_size

            # Create file of required size
            with open(path, "wb") as f:
                f.seek(total_size - 1)
                f.write(b'\0')

            # Open memory map
            self._mmap_file = open(path, "r+b")
            self._mmap = mmap.mmap(
                self._mmap_file.fileno(),
                total_size,
                access=mmap.ACCESS_WRITE
            )

            logger.info(f"Created memory-mapped buffer pool at {path}")

        except Exception as e:
            logger.error(f"Failed to setup mmap: {e}")
            self.config.use_mmap = False

    async def _create_resource(self) -> np.ndarray:
        """Create a new frame buffer."""
        if self.config.use_mmap and self._mmap:
            # Allocate from mmap
            offset = len(self._all_resources) * self.buffer_size
            buffer = np.frombuffer(
                self._mmap,
                dtype=self.dtype,
                count=self.width * self.height * self.channels,
                offset=offset
            ).reshape(self.buffer_shape)
        else:
            # Regular heap allocation
            buffer = np.zeros(self.buffer_shape, dtype=self.dtype)

        return buffer

    async def _destroy_resource(self, resource: np.ndarray):
        """Destroy a frame buffer."""
        # NumPy arrays are garbage collected
        pass

    async def _reset_resource(self, resource: np.ndarray):
        """Reset frame buffer to zero."""
        resource.fill(0)

    def _estimate_resource_size(self, resource: np.ndarray) -> int:
        """Estimate memory size of frame buffer."""
        return self.buffer_size

    async def shutdown(self):
        """Shutdown pool and cleanup mmap."""
        await super().shutdown()

        if self._mmap:
            self._mmap.close()
            self._mmap = None

        if self._mmap_file:
            self._mmap_file.close()
            self._mmap_file = None


class CommandBufferPool(ObjectPool[bytearray]):
    """
    Pool for command buffers used in SPI/I2C communication.

    Provides reusable byte buffers for hardware communication
    with configurable sizes.
    """

    def __init__(
        self,
        buffer_size: int = 4096,
        config: Optional[PoolConfig] = None
    ):
        """
        Initialize command buffer pool.

        Args:
            buffer_size: Size of each buffer in bytes
            config: Pool configuration
        """
        super().__init__(config)
        self.buffer_size = buffer_size

    async def _create_resource(self) -> bytearray:
        """Create a new command buffer."""
        return bytearray(self.buffer_size)

    async def _destroy_resource(self, resource: bytearray):
        """Destroy a command buffer."""
        # Bytearrays are garbage collected
        pass

    async def _reset_resource(self, resource: bytearray):
        """Reset command buffer to zero."""
        for i in range(len(resource)):
            resource[i] = 0

    def _estimate_resource_size(self, resource: bytearray) -> int:
        """Estimate memory size of command buffer."""
        return self.buffer_size


class TexturePool(ObjectPool[Dict[str, Any]]):
    """
    Pool for GPU texture resources.

    Manages texture objects for GPU rendering with support for
    different formats and sizes.
    """

    def __init__(
        self,
        width: int,
        height: int,
        format: str = "RGBA8",
        config: Optional[PoolConfig] = None
    ):
        """
        Initialize texture pool.

        Args:
            width: Texture width
            height: Texture height
            format: Texture format (e.g., RGBA8, RGB565)
            config: Pool configuration
        """
        super().__init__(config)
        self.width = width
        self.height = height
        self.format = format

        # Calculate bytes per pixel
        self.bytes_per_pixel = {
            "RGBA8": 4,
            "RGB8": 3,
            "RGB565": 2,
            "RGBA16F": 8,
            "RGBA32F": 16
        }.get(format, 4)

        self.texture_size = width * height * self.bytes_per_pixel
        self._texture_id_counter = 0

    async def _create_resource(self) -> Dict[str, Any]:
        """Create a new texture resource."""
        # In a real implementation, this would create actual GPU texture
        # For now, we simulate with a dictionary
        self._texture_id_counter += 1

        texture = {
            "id": self._texture_id_counter,
            "width": self.width,
            "height": self.height,
            "format": self.format,
            "data": bytearray(self.texture_size),
            "dirty": False,
            "bound": False,
            "last_used": time.perf_counter()
        }

        return texture

    async def _destroy_resource(self, resource: Dict[str, Any]):
        """Destroy a texture resource."""
        # In a real implementation, this would delete GPU texture
        resource["data"] = None
        resource["bound"] = False

    async def _reset_resource(self, resource: Dict[str, Any]):
        """Reset texture to clean state."""
        if resource["data"]:
            for i in range(len(resource["data"])):
                resource["data"][i] = 0
        resource["dirty"] = False
        resource["bound"] = False
        resource["last_used"] = time.perf_counter()

    def _estimate_resource_size(self, resource: Dict[str, Any]) -> int:
        """Estimate memory size of texture."""
        return self.texture_size


class PoolManager:
    """
    Manages multiple resource pools for the eye system.

    Provides centralized management and monitoring of all pools.
    """

    def __init__(self):
        """Initialize pool manager."""
        self._pools: Dict[str, ObjectPool] = {}
        self._lock = asyncio.Lock()
        self._event_bus = get_event_bus()
        self._monitor_task: Optional[asyncio.Task] = None
        self._running = False

    async def register_pool(self, name: str, pool: ObjectPool):
        """
        Register a pool with the manager.

        Args:
            name: Unique name for the pool
            pool: Pool instance to manage
        """
        async with self._lock:
            if name in self._pools:
                raise ValueError(f"Pool '{name}' already registered")

            self._pools[name] = pool
            await pool.initialize()

            logger.info(f"Registered pool: {name}")

    async def get_pool(self, name: str) -> Optional[ObjectPool]:
        """
        Get a pool by name.

        Args:
            name: Pool name

        Returns:
            Pool instance or None if not found
        """
        return self._pools.get(name)

    async def acquire_frame_buffer(
        self,
        width: int,
        height: int,
        timeout_ms: float = 1000.0
    ) -> ResourceHandle[np.ndarray]:
        """
        Acquire a frame buffer of specific size.

        Args:
            width: Buffer width
            height: Buffer height
            timeout_ms: Acquisition timeout

        Returns:
            ResourceHandle for the frame buffer
        """
        pool_name = f"frame_{width}x{height}"

        # Create pool if doesn't exist
        if pool_name not in self._pools:
            pool = FrameBufferPool(width, height)
            await self.register_pool(pool_name, pool)

        pool = self._pools[pool_name]
        return await pool.acquire(timeout_ms)

    async def acquire_command_buffer(
        self,
        size: int = 4096,
        timeout_ms: float = 1000.0
    ) -> ResourceHandle[bytearray]:
        """
        Acquire a command buffer of specific size.

        Args:
            size: Buffer size in bytes
            timeout_ms: Acquisition timeout

        Returns:
            ResourceHandle for the command buffer
        """
        # Round to nearest power of 2
        size = 2 ** (size - 1).bit_length()
        pool_name = f"cmd_{size}"

        # Create pool if doesn't exist
        if pool_name not in self._pools:
            pool = CommandBufferPool(size)
            await self.register_pool(pool_name, pool)

        pool = self._pools[pool_name]
        return await pool.acquire(timeout_ms)

    async def start(self):
        """Start the pool manager monitoring."""
        async with self._lock:
            if self._running:
                return

            self._running = True
            self._monitor_task = asyncio.create_task(self._monitor_pools())

            logger.info("Pool manager started")

    async def stop(self):
        """Stop the pool manager."""
        async with self._lock:
            if not self._running:
                return

            self._running = False

            if self._monitor_task:
                self._monitor_task.cancel()
                try:
                    await self._monitor_task
                except asyncio.CancelledError:
                    pass

            logger.info("Pool manager stopped")

    async def shutdown(self):
        """Shutdown all pools."""
        await self.stop()

        # Shutdown all pools
        for name, pool in self._pools.items():
            logger.info(f"Shutting down pool: {name}")
            await pool.shutdown()

        self._pools.clear()
        logger.info("All pools shutdown complete")

    async def _monitor_pools(self):
        """Monitor all pools and emit aggregate statistics."""
        while self._running:
            try:
                await asyncio.sleep(60.0)  # Report every minute

                total_resources = 0
                total_acquired = 0
                total_memory = 0

                pool_stats = {}

                for name, pool in self._pools.items():
                    stats = pool.get_statistics()
                    if stats:
                        total_resources += stats.total_resources
                        total_acquired += stats.acquired_resources
                        total_memory += stats.estimated_memory_bytes

                        pool_stats[name] = {
                            "resources": stats.total_resources,
                            "acquired": stats.acquired_resources,
                            "acquisitions": stats.total_acquisitions,
                            "avg_wait_ms": stats.average_wait_time_ms
                        }

                # Emit aggregate statistics
                await self._event_bus.publish(
                    "pools.statistics",
                    {
                        "total_resources": total_resources,
                        "total_acquired": total_acquired,
                        "total_memory_mb": total_memory / (1024 * 1024),
                        "pools": pool_stats
                    },
                    category=EventCategory.MONITORING,
                    priority=EventPriority.LOW
                )

            except Exception as e:
                logger.error(f"Error in pool monitoring: {e}")

    def get_statistics(self) -> Dict[str, Any]:
        """Get statistics for all pools."""
        stats = {}

        for name, pool in self._pools.items():
            pool_stats = pool.get_statistics()
            if pool_stats:
                stats[name] = {
                    "total_resources": pool_stats.total_resources,
                    "available": pool_stats.available_resources,
                    "acquired": pool_stats.acquired_resources,
                    "total_acquisitions": pool_stats.total_acquisitions,
                    "avg_wait_ms": pool_stats.average_wait_time_ms,
                    "memory_bytes": pool_stats.estimated_memory_bytes
                }

        return stats


# Global pool manager instance
_pool_manager: Optional[PoolManager] = None


def get_pool_manager() -> PoolManager:
    """Get the global pool manager instance."""
    global _pool_manager
    if _pool_manager is None:
        _pool_manager = PoolManager()
    return _pool_manager


async def initialize_default_pools():
    """Initialize default pools for the eye system."""
    manager = get_pool_manager()

    # Create default frame buffer pools
    await manager.register_pool(
        "frame_128x128",
        FrameBufferPool(128, 128, 4, np.uint8)
    )

    await manager.register_pool(
        "frame_240x240",
        FrameBufferPool(240, 240, 4, np.uint8)
    )

    # Create default command buffer pools
    await manager.register_pool(
        "cmd_1k",
        CommandBufferPool(1024)
    )

    await manager.register_pool(
        "cmd_4k",
        CommandBufferPool(4096)
    )

    await manager.register_pool(
        "cmd_8k",
        CommandBufferPool(8192)
    )

    # Create default texture pools
    await manager.register_pool(
        "texture_128x128",
        TexturePool(128, 128, "RGBA8")
    )

    await manager.register_pool(
        "texture_240x240",
        TexturePool(240, 240, "RGBA8")
    )

    # Start manager
    await manager.start()

    logger.info("Default pools initialized")


# Export main classes and functions
__all__ = [
    "PoolState",
    "PoolStatistics",
    "PoolConfig",
    "ResourceHandle",
    "ObjectPool",
    "FrameBufferPool",
    "CommandBufferPool",
    "TexturePool",
    "PoolManager",
    "get_pool_manager",
    "initialize_default_pools"
]