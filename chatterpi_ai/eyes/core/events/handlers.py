"""
Event handler base classes for ChatterPi eyes event bus system.

This module provides base classes and interfaces for implementing
event handlers with async support.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Union, TypeVar, Generic
import asyncio
import inspect
import logging
from functools import wraps
import time

from .messages import EventMessage, EventCategory, EventPriority


logger = logging.getLogger(__name__)

T = TypeVar('T', bound=EventMessage)


class EventHandler(ABC):
    """Abstract base class for event handlers."""

    def __init__(self, name: Optional[str] = None):
        """Initialize event handler."""
        self.name = name or self.__class__.__name__
        self._active = True
        self._metrics = HandlerMetrics()

    @abstractmethod
    async def handle(self, event: EventMessage) -> Optional[Any]:
        """Handle an event asynchronously."""
        pass

    def can_handle(self, event: EventMessage) -> bool:
        """Check if this handler can process the given event."""
        return self._active

    def activate(self):
        """Activate the handler."""
        self._active = True

    def deactivate(self):
        """Deactivate the handler."""
        self._active = False

    @property
    def metrics(self) -> 'HandlerMetrics':
        """Get handler performance metrics."""
        return self._metrics


class FilteredEventHandler(EventHandler):
    """Event handler with filtering capabilities."""

    def __init__(
        self,
        name: Optional[str] = None,
        categories: Optional[Set[EventCategory]] = None,
        event_types: Optional[Set[str]] = None,
        priorities: Optional[Set[EventPriority]] = None,
        source_filter: Optional[str] = None,
        target_filter: Optional[str] = None
    ):
        """Initialize filtered event handler."""
        super().__init__(name)
        self.categories = categories or set()
        self.event_types = event_types or set()
        self.priorities = priorities or set()
        self.source_filter = source_filter
        self.target_filter = target_filter

    def can_handle(self, event: EventMessage) -> bool:
        """Check if event passes filters."""
        if not super().can_handle(event):
            return False

        # Category filter
        if self.categories and event.category not in self.categories:
            return False

        # Event type filter
        if self.event_types and event.event_type not in self.event_types:
            return False

        # Priority filter
        if self.priorities and event.priority not in self.priorities:
            return False

        # Source filter
        if self.source_filter and event.source != self.source_filter:
            return False

        # Target filter
        if self.target_filter and event.target != self.target_filter:
            return False

        return True


class TypedEventHandler(Generic[T], EventHandler):
    """Type-safe event handler for specific event types."""

    def __init__(self, event_type: type[T], name: Optional[str] = None):
        """Initialize typed event handler."""
        super().__init__(name)
        self.event_type = event_type

    def can_handle(self, event: EventMessage) -> bool:
        """Check if event is of the correct type."""
        if not super().can_handle(event):
            return False
        return isinstance(event, self.event_type)

    @abstractmethod
    async def handle_typed(self, event: T) -> Optional[Any]:
        """Handle the typed event."""
        pass

    async def handle(self, event: EventMessage) -> Optional[Any]:
        """Handle event with type checking."""
        if isinstance(event, self.event_type):
            return await self.handle_typed(event)
        return None


class FunctionEventHandler(FilteredEventHandler):
    """Event handler that wraps a function."""

    def __init__(
        self,
        func: Callable,
        name: Optional[str] = None,
        **filter_kwargs
    ):
        """Initialize function event handler."""
        name = name or func.__name__
        super().__init__(name, **filter_kwargs)
        self.func = func
        self.is_async = asyncio.iscoroutinefunction(func)

    async def handle(self, event: EventMessage) -> Optional[Any]:
        """Handle event by calling the function."""
        start_time = time.perf_counter()
        try:
            if self.is_async:
                result = await self.func(event)
            else:
                result = self.func(event)

            self._metrics.record_success(time.perf_counter() - start_time)
            return result

        except Exception as e:
            self._metrics.record_failure(time.perf_counter() - start_time)
            logger.error(f"Handler {self.name} failed: {e}")
            raise


class ChainedEventHandler(EventHandler):
    """Event handler that chains multiple handlers."""

    def __init__(
        self,
        handlers: List[EventHandler],
        name: Optional[str] = None,
        stop_on_handled: bool = False
    ):
        """
        Initialize chained event handler.

        Args:
            handlers: List of handlers to chain
            name: Optional handler name
            stop_on_handled: If True, stop chain when handler returns non-None
        """
        super().__init__(name)
        self.handlers = handlers
        self.stop_on_handled = stop_on_handled

    async def handle(self, event: EventMessage) -> Optional[List[Any]]:
        """Handle event through the chain."""
        results = []

        for handler in self.handlers:
            if handler.can_handle(event):
                try:
                    result = await handler.handle(event)
                    results.append(result)

                    if self.stop_on_handled and result is not None:
                        break

                except Exception as e:
                    logger.error(f"Handler {handler.name} in chain failed: {e}")
                    if not self.stop_on_handled:
                        continue
                    raise

        return results if results else None


class BatchEventHandler(EventHandler):
    """Event handler that batches events for processing."""

    def __init__(
        self,
        batch_size: int = 10,
        batch_timeout: float = 0.1,
        name: Optional[str] = None
    ):
        """Initialize batch event handler."""
        super().__init__(name)
        self.batch_size = batch_size
        self.batch_timeout = batch_timeout
        self._batch: List[EventMessage] = []
        self._batch_lock = asyncio.Lock()
        self._batch_event = asyncio.Event()

    async def handle(self, event: EventMessage) -> Optional[Any]:
        """Add event to batch."""
        async with self._batch_lock:
            self._batch.append(event)

            if len(self._batch) >= self.batch_size:
                batch = self._batch[:]
                self._batch.clear()
                return await self.process_batch(batch)

        self._batch_event.set()
        return None

    @abstractmethod
    async def process_batch(self, events: List[EventMessage]) -> Optional[Any]:
        """Process a batch of events."""
        pass

    async def flush(self) -> Optional[Any]:
        """Flush any pending events in the batch."""
        async with self._batch_lock:
            if self._batch:
                batch = self._batch[:]
                self._batch.clear()
                return await self.process_batch(batch)
        return None


class ThrottledEventHandler(FilteredEventHandler):
    """Event handler with rate limiting."""

    def __init__(
        self,
        max_events_per_second: float = 10.0,
        name: Optional[str] = None,
        **filter_kwargs
    ):
        """Initialize throttled event handler."""
        super().__init__(name, **filter_kwargs)
        self.max_events_per_second = max_events_per_second
        self.min_interval = 1.0 / max_events_per_second
        self._last_handled = 0.0
        self._lock = asyncio.Lock()

    async def handle(self, event: EventMessage) -> Optional[Any]:
        """Handle event with rate limiting."""
        async with self._lock:
            now = time.perf_counter()
            time_since_last = now - self._last_handled

            if time_since_last < self.min_interval:
                # Drop or delay event
                self._metrics.record_dropped()
                return None

            self._last_handled = now

        return await self._handle_throttled(event)

    @abstractmethod
    async def _handle_throttled(self, event: EventMessage) -> Optional[Any]:
        """Handle the throttled event."""
        pass


class RetryEventHandler(EventHandler):
    """Event handler with retry logic."""

    def __init__(
        self,
        max_retries: int = 3,
        retry_delay: float = 0.1,
        exponential_backoff: bool = True,
        name: Optional[str] = None
    ):
        """Initialize retry event handler."""
        super().__init__(name)
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.exponential_backoff = exponential_backoff

    async def handle(self, event: EventMessage) -> Optional[Any]:
        """Handle event with retry logic."""
        last_exception = None
        delay = self.retry_delay

        for attempt in range(self.max_retries + 1):
            try:
                return await self._handle_with_retry(event)

            except Exception as e:
                last_exception = e
                logger.warning(
                    f"Handler {self.name} attempt {attempt + 1} failed: {e}"
                )

                if attempt < self.max_retries:
                    await asyncio.sleep(delay)
                    if self.exponential_backoff:
                        delay *= 2

        logger.error(
            f"Handler {self.name} failed after {self.max_retries + 1} attempts"
        )
        raise last_exception

    @abstractmethod
    async def _handle_with_retry(self, event: EventMessage) -> Optional[Any]:
        """Handle the event (may be retried)."""
        pass


@dataclass
class HandlerMetrics:
    """Performance metrics for event handlers."""

    total_events: int = 0
    successful_events: int = 0
    failed_events: int = 0
    dropped_events: int = 0
    total_time: float = 0.0
    min_time: float = float('inf')
    max_time: float = 0.0
    last_event_time: float = 0.0

    def record_success(self, duration: float):
        """Record successful event handling."""
        self.total_events += 1
        self.successful_events += 1
        self.total_time += duration
        self.min_time = min(self.min_time, duration)
        self.max_time = max(self.max_time, duration)
        self.last_event_time = time.perf_counter()

    def record_failure(self, duration: float):
        """Record failed event handling."""
        self.total_events += 1
        self.failed_events += 1
        self.total_time += duration
        self.last_event_time = time.perf_counter()

    def record_dropped(self):
        """Record dropped event."""
        self.dropped_events += 1

    @property
    def average_time(self) -> float:
        """Calculate average handling time."""
        if self.total_events == 0:
            return 0.0
        return self.total_time / self.total_events

    @property
    def success_rate(self) -> float:
        """Calculate success rate."""
        if self.total_events == 0:
            return 0.0
        return self.successful_events / self.total_events

    def reset(self):
        """Reset all metrics."""
        self.total_events = 0
        self.successful_events = 0
        self.failed_events = 0
        self.dropped_events = 0
        self.total_time = 0.0
        self.min_time = float('inf')
        self.max_time = 0.0
        self.last_event_time = 0.0


# Decorator for creating event handlers
def event_handler(
    categories: Optional[Union[EventCategory, List[EventCategory]]] = None,
    event_types: Optional[Union[str, List[str]]] = None,
    priorities: Optional[Union[EventPriority, List[EventPriority]]] = None,
    name: Optional[str] = None
):
    """
    Decorator for creating event handlers from functions.

    Args:
        categories: Event categories to handle
        event_types: Event types to handle
        priorities: Event priorities to handle
        name: Optional handler name
    """
    def decorator(func: Callable) -> FunctionEventHandler:
        # Convert single values to sets
        cat_set = None
        if categories:
            if isinstance(categories, EventCategory):
                cat_set = {categories}
            else:
                cat_set = set(categories)

        type_set = None
        if event_types:
            if isinstance(event_types, str):
                type_set = {event_types}
            else:
                type_set = set(event_types)

        prio_set = None
        if priorities:
            if isinstance(priorities, EventPriority):
                prio_set = {priorities}
            else:
                prio_set = set(priorities)

        return FunctionEventHandler(
            func=func,
            name=name or func.__name__,
            categories=cat_set,
            event_types=type_set,
            priorities=prio_set
        )

    return decorator