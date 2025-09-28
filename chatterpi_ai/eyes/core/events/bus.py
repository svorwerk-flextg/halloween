"""
Main event bus implementation for ChatterPi eyes.

This module provides a high-performance, async event bus with priority queues,
event filtering, and comprehensive metrics tracking.
"""

from __future__ import annotations
import asyncio
import heapq
import logging
import time
import weakref
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Set, Tuple, Union

from .messages import (
    EventMessage,
    EventCategory,
    EventPriority,
    EventFactory
)
from .handlers import EventHandler, FunctionEventHandler


logger = logging.getLogger(__name__)


@dataclass
class EventBusConfig:
    """Configuration for the event bus."""

    # Queue settings
    max_queue_size: int = 10000
    enable_priority_queue: bool = True

    # History settings
    enable_history: bool = True
    max_history_size: int = 1000
    history_ttl: timedelta = timedelta(minutes=30)

    # Performance settings
    enable_metrics: bool = True
    metrics_interval: float = 60.0  # seconds
    max_concurrent_handlers: int = 100
    handler_timeout: float = 5.0  # seconds

    # Processing settings
    batch_size: int = 10
    batch_timeout: float = 0.01  # seconds
    enable_throttling: bool = True
    max_events_per_second: float = 1000.0

    # Debugging
    enable_debug: bool = False
    enable_trace: bool = False


@dataclass
class EventBusMetrics:
    """Performance metrics for the event bus."""

    # Event counts
    events_published: int = 0
    events_processed: int = 0
    events_dropped: int = 0
    events_expired: int = 0

    # Queue metrics
    current_queue_size: int = 0
    max_queue_size_reached: int = 0
    total_queue_time: float = 0.0

    # Handler metrics
    handlers_registered: int = 0
    handler_invocations: int = 0
    handler_failures: int = 0
    total_handler_time: float = 0.0

    # Performance metrics
    events_per_second: float = 0.0
    average_latency_ms: float = 0.0
    min_latency_ms: float = float('inf')
    max_latency_ms: float = 0.0

    # Timing
    start_time: float = field(default_factory=time.perf_counter)
    last_reset_time: float = field(default_factory=time.perf_counter)

    def calculate_rates(self):
        """Calculate current rates."""
        elapsed = time.perf_counter() - self.last_reset_time
        if elapsed > 0:
            self.events_per_second = self.events_processed / elapsed

        if self.events_processed > 0:
            self.average_latency_ms = (self.total_queue_time / self.events_processed) * 1000

    def reset(self):
        """Reset metrics."""
        self.events_published = 0
        self.events_processed = 0
        self.events_dropped = 0
        self.events_expired = 0
        self.current_queue_size = 0
        self.handler_invocations = 0
        self.handler_failures = 0
        self.total_handler_time = 0.0
        self.total_queue_time = 0.0
        self.events_per_second = 0.0
        self.average_latency_ms = 0.0
        self.min_latency_ms = float('inf')
        self.max_latency_ms = 0.0
        self.last_reset_time = time.perf_counter()


class EventHistory:
    """Event history for replay and debugging."""

    def __init__(self, max_size: int = 1000, ttl: timedelta = timedelta(minutes=30)):
        """Initialize event history."""
        self.max_size = max_size
        self.ttl = ttl
        self._events: deque = deque(maxlen=max_size)
        self._lock = asyncio.Lock()

    async def add(self, event: EventMessage):
        """Add event to history."""
        async with self._lock:
            self._events.append((datetime.now(), event))
            await self._cleanup()

    async def _cleanup(self):
        """Remove expired events."""
        cutoff = datetime.now() - self.ttl
        while self._events and self._events[0][0] < cutoff:
            self._events.popleft()

    async def get_all(self) -> List[EventMessage]:
        """Get all events in history."""
        async with self._lock:
            await self._cleanup()
            return [event for _, event in self._events]

    async def get_by_category(self, category: EventCategory) -> List[EventMessage]:
        """Get events by category."""
        async with self._lock:
            await self._cleanup()
            return [event for _, event in self._events if event.category == category]

    async def get_by_type(self, event_type: str) -> List[EventMessage]:
        """Get events by type."""
        async with self._lock:
            await self._cleanup()
            return [event for _, event in self._events if event.event_type == event_type]

    async def get_since(self, since: datetime) -> List[EventMessage]:
        """Get events since a specific time."""
        async with self._lock:
            await self._cleanup()
            return [event for ts, event in self._events if ts >= since]

    async def replay(self, handler: EventHandler, filter_func: Optional[Callable] = None):
        """Replay history through a handler."""
        events = await self.get_all()
        for event in events:
            if filter_func is None or filter_func(event):
                await handler.handle(event)

    async def clear(self):
        """Clear history."""
        async with self._lock:
            self._events.clear()


class EventBus:
    """
    High-performance async event bus with priority queues and filtering.

    The event bus provides:
    - Async publish/subscribe with priority queues
    - Event filtering and routing
    - Performance metrics and monitoring
    - Event history for replay and debugging
    - Thread-safe operations
    """

    _instance: Optional['EventBus'] = None

    def __new__(cls, config: Optional[EventBusConfig] = None):
        """Singleton pattern for global event bus."""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, config: Optional[EventBusConfig] = None):
        """Initialize the event bus."""
        if hasattr(self, '_initialized'):
            return

        self.config = config or EventBusConfig()
        self.metrics = EventBusMetrics() if self.config.enable_metrics else None
        self.history = EventHistory(
            self.config.max_history_size,
            self.config.history_ttl
        ) if self.config.enable_history else None

        # Event queue (priority or FIFO)
        self._queue: Union[List[Tuple[int, EventMessage]], asyncio.Queue]
        if self.config.enable_priority_queue:
            self._queue = []  # Priority queue using heapq
            self._queue_lock = asyncio.Lock()
            self._queue_event = asyncio.Event()
        else:
            self._queue = asyncio.Queue(maxsize=self.config.max_queue_size)

        # Handler registry
        self._handlers: Dict[str, Set[EventHandler]] = defaultdict(set)
        self._category_handlers: Dict[EventCategory, Set[EventHandler]] = defaultdict(set)
        self._global_handlers: Set[EventHandler] = set()
        self._handler_refs: weakref.WeakValueDictionary = weakref.WeakValueDictionary()

        # Processing state
        self._running = False
        self._processing_task: Optional[asyncio.Task] = None
        self._metrics_task: Optional[asyncio.Task] = None
        self._semaphore = asyncio.Semaphore(self.config.max_concurrent_handlers)

        # Throttling
        self._last_event_time = 0.0
        self._min_interval = 1.0 / self.config.max_events_per_second if self.config.enable_throttling else 0.0

        self._initialized = True

    async def start(self):
        """Start the event bus processing."""
        if self._running:
            return

        self._running = True
        self._processing_task = asyncio.create_task(self._process_events())

        if self.config.enable_metrics:
            self._metrics_task = asyncio.create_task(self._report_metrics())

        logger.info("Event bus started")

    async def stop(self):
        """Stop the event bus processing."""
        if not self._running:
            return

        self._running = False

        # Cancel processing tasks
        if self._processing_task:
            self._processing_task.cancel()
            try:
                await self._processing_task
            except asyncio.CancelledError:
                pass

        if self._metrics_task:
            self._metrics_task.cancel()
            try:
                await self._metrics_task
            except asyncio.CancelledError:
                pass

        logger.info("Event bus stopped")

    async def publish(
        self,
        event: Union[EventMessage, str],
        data: Optional[Dict[str, Any]] = None,
        **kwargs
    ) -> bool:
        """
        Publish an event to the bus.

        Args:
            event: EventMessage or event type string
            data: Optional event data (if event is string)
            **kwargs: Additional event parameters

        Returns:
            True if event was queued, False if dropped
        """
        # Create event if string provided
        if isinstance(event, str):
            event = EventFactory.create(event, data, **kwargs)

        # Check if expired
        if event.is_expired():
            if self.metrics:
                self.metrics.events_expired += 1
            return False

        # Throttling
        if self.config.enable_throttling:
            now = time.perf_counter()
            if now - self._last_event_time < self._min_interval:
                if self.metrics:
                    self.metrics.events_dropped += 1
                return False
            self._last_event_time = now

        # Add to queue
        try:
            if self.config.enable_priority_queue:
                async with self._queue_lock:
                    if len(self._queue) >= self.config.max_queue_size:
                        if self.metrics:
                            self.metrics.events_dropped += 1
                        return False

                    # Use negative timestamp for heap (min heap)
                    heapq.heappush(self._queue, (event.priority, -time.time(), event))
                    self._queue_event.set()

                    if self.metrics:
                        self.metrics.current_queue_size = len(self._queue)
                        self.metrics.max_queue_size_reached = max(
                            self.metrics.max_queue_size_reached,
                            len(self._queue)
                        )
            else:
                self._queue.put_nowait(event)

            if self.metrics:
                self.metrics.events_published += 1

            # Add to history
            if self.history:
                await self.history.add(event)

            if self.config.enable_trace:
                logger.debug(f"Published: {event.event_type} [{event.priority.name}]")

            return True

        except asyncio.QueueFull:
            if self.metrics:
                self.metrics.events_dropped += 1
            return False

    async def _process_events(self):
        """Main event processing loop."""
        batch = []
        batch_deadline = 0.0

        while self._running:
            try:
                # Get events from queue
                if self.config.enable_priority_queue:
                    # Priority queue processing
                    async with self._queue_lock:
                        while self._queue and len(batch) < self.config.batch_size:
                            _, _, event = heapq.heappop(self._queue)
                            batch.append(event)

                        if not batch and not self._queue:
                            self._queue_event.clear()

                    if not batch:
                        # Wait for new events
                        try:
                            await asyncio.wait_for(
                                self._queue_event.wait(),
                                timeout=self.config.batch_timeout
                            )
                        except asyncio.TimeoutError:
                            pass
                        continue
                else:
                    # FIFO queue processing
                    while len(batch) < self.config.batch_size:
                        try:
                            timeout = max(0, batch_deadline - time.perf_counter()) if batch else self.config.batch_timeout
                            event = await asyncio.wait_for(
                                self._queue.get(),
                                timeout=timeout
                            )
                            batch.append(event)
                            if len(batch) == 1:
                                batch_deadline = time.perf_counter() + self.config.batch_timeout
                        except asyncio.TimeoutError:
                            break

                # Process batch
                if batch:
                    await self._process_batch(batch)
                    batch.clear()

            except Exception as e:
                logger.error(f"Error in event processing loop: {e}")
                await asyncio.sleep(0.1)  # Prevent tight loop on error

    async def _process_batch(self, events: List[EventMessage]):
        """Process a batch of events."""
        tasks = []

        for event in events:
            # Check expiration
            if event.is_expired():
                if self.metrics:
                    self.metrics.events_expired += 1
                continue

            # Record metrics
            if self.metrics:
                queue_time = time.perf_counter() - event.timestamp.timestamp()
                self.metrics.total_queue_time += queue_time
                latency_ms = queue_time * 1000
                self.metrics.min_latency_ms = min(self.metrics.min_latency_ms, latency_ms)
                self.metrics.max_latency_ms = max(self.metrics.max_latency_ms, latency_ms)

            # Create handler tasks
            handlers = self._get_handlers_for_event(event)
            for handler in handlers:
                task = asyncio.create_task(self._invoke_handler(handler, event))
                tasks.append(task)

            if self.metrics:
                self.metrics.events_processed += 1

        # Wait for all handlers
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def _get_handlers_for_event(self, event: EventMessage) -> Set[EventHandler]:
        """Get all handlers that should process this event."""
        handlers = set()

        # Global handlers
        handlers.update(self._global_handlers)

        # Category handlers
        if event.category in self._category_handlers:
            handlers.update(self._category_handlers[event.category])

        # Event type handlers
        if event.event_type in self._handlers:
            handlers.update(self._handlers[event.event_type])

        # Filter by can_handle
        return {h for h in handlers if h.can_handle(event)}

    async def _invoke_handler(self, handler: EventHandler, event: EventMessage):
        """Invoke a handler with timeout and error handling."""
        async with self._semaphore:
            try:
                if self.metrics:
                    self.metrics.handler_invocations += 1
                    start_time = time.perf_counter()

                # Invoke with timeout
                await asyncio.wait_for(
                    handler.handle(event),
                    timeout=self.config.handler_timeout
                )

                if self.metrics:
                    self.metrics.total_handler_time += time.perf_counter() - start_time

            except asyncio.TimeoutError:
                logger.error(f"Handler {handler.name} timed out")
                if self.metrics:
                    self.metrics.handler_failures += 1

            except Exception as e:
                logger.error(f"Handler {handler.name} failed: {e}")
                if self.metrics:
                    self.metrics.handler_failures += 1

    async def _report_metrics(self):
        """Periodically report metrics."""
        while self._running:
            await asyncio.sleep(self.config.metrics_interval)

            if self.metrics:
                self.metrics.calculate_rates()
                self.metrics.handlers_registered = (
                    len(self._global_handlers) +
                    sum(len(h) for h in self._handlers.values()) +
                    sum(len(h) for h in self._category_handlers.values())
                )

                logger.info(
                    f"Event Bus Metrics - "
                    f"Published: {self.metrics.events_published}, "
                    f"Processed: {self.metrics.events_processed}, "
                    f"Dropped: {self.metrics.events_dropped}, "
                    f"Rate: {self.metrics.events_per_second:.1f}/s, "
                    f"Latency: {self.metrics.average_latency_ms:.1f}ms"
                )

    def subscribe(
        self,
        handler: Union[EventHandler, Callable],
        event_type: Optional[str] = None,
        category: Optional[EventCategory] = None
    ) -> EventHandler:
        """
        Subscribe a handler to events.

        Args:
            handler: EventHandler or callable
            event_type: Optional specific event type to subscribe to
            category: Optional category to subscribe to

        Returns:
            The registered handler
        """
        # Wrap callable in handler
        if not isinstance(handler, EventHandler):
            handler = FunctionEventHandler(handler)

        # Register handler
        if event_type:
            self._handlers[event_type].add(handler)
        elif category:
            self._category_handlers[category].add(handler)
        else:
            self._global_handlers.add(handler)

        # Track reference
        self._handler_refs[id(handler)] = handler

        logger.debug(f"Subscribed handler {handler.name}")
        return handler

    def unsubscribe(
        self,
        handler: EventHandler,
        event_type: Optional[str] = None,
        category: Optional[EventCategory] = None
    ):
        """Unsubscribe a handler from events."""
        if event_type and event_type in self._handlers:
            self._handlers[event_type].discard(handler)
        elif category and category in self._category_handlers:
            self._category_handlers[category].discard(handler)
        else:
            self._global_handlers.discard(handler)

        logger.debug(f"Unsubscribed handler {handler.name}")

    def unsubscribe_all(self, handler: EventHandler):
        """Unsubscribe handler from all events."""
        # Remove from all registries
        self._global_handlers.discard(handler)

        for handlers in self._handlers.values():
            handlers.discard(handler)

        for handlers in self._category_handlers.values():
            handlers.discard(handler)

        logger.debug(f"Unsubscribed handler {handler.name} from all events")

    @asynccontextmanager
    async def temporary_subscription(
        self,
        handler: Union[EventHandler, Callable],
        event_type: Optional[str] = None,
        category: Optional[EventCategory] = None
    ):
        """Context manager for temporary subscription."""
        registered = self.subscribe(handler, event_type, category)
        try:
            yield registered
        finally:
            self.unsubscribe(registered, event_type, category)

    async def emit(self, event_type: str, **data) -> bool:
        """
        Convenience method to emit an event.

        Args:
            event_type: Type of event to emit
            **data: Event data

        Returns:
            True if event was published
        """
        return await self.publish(event_type, data)

    async def wait_for(
        self,
        event_type: str,
        timeout: Optional[float] = None,
        filter_func: Optional[Callable] = None
    ) -> Optional[EventMessage]:
        """
        Wait for a specific event type.

        Args:
            event_type: Event type to wait for
            timeout: Optional timeout in seconds
            filter_func: Optional filter function

        Returns:
            The event if received, None on timeout
        """
        future = asyncio.Future()

        async def handler(event: EventMessage):
            if filter_func is None or filter_func(event):
                if not future.done():
                    future.set_result(event)

        # Subscribe handler
        wrapped = FunctionEventHandler(
            handler,
            event_types={event_type}
        )
        self.subscribe(wrapped, event_type)

        try:
            return await asyncio.wait_for(future, timeout)
        except asyncio.TimeoutError:
            return None
        finally:
            self.unsubscribe(wrapped, event_type)

    def get_metrics(self) -> Optional[EventBusMetrics]:
        """Get current metrics."""
        if self.metrics:
            self.metrics.calculate_rates()
        return self.metrics

    def reset_metrics(self):
        """Reset performance metrics."""
        if self.metrics:
            self.metrics.reset()

    async def get_history(self) -> Optional[List[EventMessage]]:
        """Get event history."""
        if self.history:
            return await self.history.get_all()
        return None

    async def replay_history(
        self,
        handler: EventHandler,
        filter_func: Optional[Callable] = None
    ):
        """Replay event history through a handler."""
        if self.history:
            await self.history.replay(handler, filter_func)

    async def clear_history(self):
        """Clear event history."""
        if self.history:
            await self.history.clear()

    @classmethod
    def get_instance(cls, config: Optional[EventBusConfig] = None) -> 'EventBus':
        """Get the singleton event bus instance."""
        return cls(config)

    @classmethod
    def reset_instance(cls):
        """Reset the singleton instance (mainly for testing)."""
        cls._instance = None


# Global event bus instance
_global_bus: Optional[EventBus] = None


def get_event_bus(config: Optional[EventBusConfig] = None) -> EventBus:
    """Get the global event bus instance."""
    global _global_bus
    if _global_bus is None:
        _global_bus = EventBus(config)
    return _global_bus


async def publish(event: Union[EventMessage, str], **kwargs) -> bool:
    """Publish to the global event bus."""
    bus = get_event_bus()
    return await bus.publish(event, **kwargs)


def subscribe(handler: Union[EventHandler, Callable], **kwargs) -> EventHandler:
    """Subscribe to the global event bus."""
    bus = get_event_bus()
    return bus.subscribe(handler, **kwargs)