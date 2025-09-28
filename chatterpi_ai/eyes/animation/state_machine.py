"""
State Machine Framework for ChatterPi Eye Animations.

This module provides a flexible state machine system for managing complex
eye animations and transitions with support for hierarchical states,
guards, and event-driven transitions.
"""

import asyncio
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import (
    Dict, List, Optional, Any, Callable, Set, Union, Tuple,
    Awaitable, TypeVar
)
from datetime import datetime, timedelta
import inspect

from ..core.events.bus import get_event_bus
from ..core.events.messages import EventCategory, EventPriority

logger = logging.getLogger(__name__)

# Type definitions
StateType = TypeVar('StateType', bound='State')
TransitionCallable = Union[Callable[..., bool], Callable[..., Awaitable[bool]]]
ActionCallable = Union[Callable[..., None], Callable[..., Awaitable[None]]]


class StateType(Enum):
    """Types of states in the state machine."""
    NORMAL = auto()
    INITIAL = auto()
    FINAL = auto()
    COMPOSITE = auto()
    PARALLEL = auto()
    HISTORY = auto()


class TransitionType(Enum):
    """Types of state transitions."""
    IMMEDIATE = auto()
    DEFERRED = auto()
    INTERNAL = auto()
    EXTERNAL = auto()


@dataclass
class StateContext:
    """Context data passed between states."""
    data: Dict[str, Any] = field(default_factory=dict)
    history: List[str] = field(default_factory=list)
    timestamp: datetime = field(default_factory=datetime.now)
    event_data: Optional[Dict[str, Any]] = None

    def get(self, key: str, default: Any = None) -> Any:
        """Get a value from context."""
        return self.data.get(key, default)

    def set(self, key: str, value: Any):
        """Set a value in context."""
        self.data[key] = value

    def update(self, **kwargs):
        """Update context with multiple values."""
        self.data.update(kwargs)


@dataclass
class Transition:
    """Represents a state transition."""

    from_state: str
    to_state: str
    event: str
    guard: Optional[TransitionCallable] = None
    action: Optional[ActionCallable] = None
    transition_type: TransitionType = TransitionType.EXTERNAL
    priority: int = 0

    async def can_transition(self, context: StateContext) -> bool:
        """Check if transition is allowed."""
        if self.guard is None:
            return True

        if inspect.iscoroutinefunction(self.guard):
            return await self.guard(context)
        else:
            return self.guard(context)

    async def execute_action(self, context: StateContext):
        """Execute transition action."""
        if self.action is None:
            return

        if inspect.iscoroutinefunction(self.action):
            await self.action(context)
        else:
            self.action(context)


class State(ABC):
    """Abstract base class for states."""

    def __init__(self, name: str, state_type: StateType = StateType.NORMAL):
        """Initialize state.

        Args:
            name: State name
            state_type: Type of state
        """
        self.name = name
        self.state_type = state_type
        self.parent: Optional['CompositeState'] = None
        self.entry_actions: List[ActionCallable] = []
        self.exit_actions: List[ActionCallable] = []
        self.internal_transitions: List[Transition] = []
        self.active = False
        self.context: Optional[StateContext] = None

    async def enter(self, context: StateContext):
        """Enter the state."""
        self.active = True
        self.context = context
        context.history.append(self.name)

        # Execute entry actions
        for action in self.entry_actions:
            if inspect.iscoroutinefunction(action):
                await action(context)
            else:
                action(context)

        await self.on_enter(context)
        logger.debug(f"Entered state: {self.name}")

    async def exit(self, context: StateContext):
        """Exit the state."""
        await self.on_exit(context)

        # Execute exit actions
        for action in self.exit_actions:
            if inspect.iscoroutinefunction(action):
                await action(context)
            else:
                action(context)

        self.active = False
        logger.debug(f"Exited state: {self.name}")

    async def handle_event(self, event: str, context: StateContext) -> Optional[str]:
        """Handle an event in this state.

        Args:
            event: Event name
            context: State context

        Returns:
            Next state name if transition occurs, None otherwise
        """
        # Check internal transitions
        for transition in self.internal_transitions:
            if transition.event == event:
                if await transition.can_transition(context):
                    await transition.execute_action(context)
                    if transition.transition_type == TransitionType.EXTERNAL:
                        return transition.to_state

        return await self.on_event(event, context)

    @abstractmethod
    async def on_enter(self, context: StateContext):
        """Called when entering the state."""
        pass

    @abstractmethod
    async def on_exit(self, context: StateContext):
        """Called when exiting the state."""
        pass

    @abstractmethod
    async def on_event(self, event: str, context: StateContext) -> Optional[str]:
        """Handle an event in this state."""
        pass

    def add_entry_action(self, action: ActionCallable):
        """Add an entry action."""
        self.entry_actions.append(action)

    def add_exit_action(self, action: ActionCallable):
        """Add an exit action."""
        self.exit_actions.append(action)


class SimpleState(State):
    """A simple state with no substates."""

    def __init__(self, name: str, state_type: StateType = StateType.NORMAL):
        super().__init__(name, state_type)
        self.do_activity: Optional[ActionCallable] = None
        self.activity_task: Optional[asyncio.Task] = None

    async def on_enter(self, context: StateContext):
        """Start do activity if defined."""
        if self.do_activity:
            if inspect.iscoroutinefunction(self.do_activity):
                self.activity_task = asyncio.create_task(self.do_activity(context))
            else:
                self.do_activity(context)

    async def on_exit(self, context: StateContext):
        """Stop do activity if running."""
        if self.activity_task and not self.activity_task.done():
            self.activity_task.cancel()
            try:
                await self.activity_task
            except asyncio.CancelledError:
                pass

    async def on_event(self, event: str, context: StateContext) -> Optional[str]:
        """Simple states don't handle events by default."""
        return None


class CompositeState(State):
    """A state that contains substates."""

    def __init__(self, name: str, state_type: StateType = StateType.COMPOSITE):
        super().__init__(name, state_type)
        self.states: Dict[str, State] = {}
        self.initial_state: Optional[str] = None
        self.current_state: Optional[State] = None
        self.transitions: List[Transition] = []
        self.history_state: Optional[str] = None

    def add_state(self, state: State, initial: bool = False):
        """Add a substate.

        Args:
            state: State to add
            initial: Whether this is the initial state
        """
        self.states[state.name] = state
        state.parent = self
        if initial:
            self.initial_state = state.name

    def add_transition(self, transition: Transition):
        """Add a transition between substates."""
        self.transitions.append(transition)

    async def on_enter(self, context: StateContext):
        """Enter the composite state."""
        # Restore history or enter initial state
        if self.state_type == StateType.HISTORY and self.history_state:
            initial = self.history_state
        else:
            initial = self.initial_state

        if initial and initial in self.states:
            self.current_state = self.states[initial]
            await self.current_state.enter(context)

    async def on_exit(self, context: StateContext):
        """Exit the composite state."""
        # Save history
        if self.current_state:
            self.history_state = self.current_state.name
            await self.current_state.exit(context)
            self.current_state = None

    async def on_event(self, event: str, context: StateContext) -> Optional[str]:
        """Handle event in composite state."""
        if not self.current_state:
            return None

        # Let current substate handle the event
        next_state = await self.current_state.handle_event(event, context)

        # If substate wants to transition
        if next_state:
            # Check if it's a transition to another substate
            if next_state in self.states:
                await self.transition_to(next_state, context)
                return None  # Handled internally
            else:
                # Transition to external state
                return next_state

        # Check transitions at this level
        for transition in self.transitions:
            if (transition.event == event and
                transition.from_state == self.current_state.name):
                if await transition.can_transition(context):
                    await transition.execute_action(context)

                    if transition.to_state in self.states:
                        # Internal transition
                        await self.transition_to(transition.to_state, context)
                        return None
                    else:
                        # External transition
                        return transition.to_state

        return None

    async def transition_to(self, state_name: str, context: StateContext):
        """Transition to a substate."""
        if state_name not in self.states:
            logger.error(f"State {state_name} not found in {self.name}")
            return

        # Exit current state
        if self.current_state:
            await self.current_state.exit(context)

        # Enter new state
        self.current_state = self.states[state_name]
        await self.current_state.enter(context)


class ParallelState(CompositeState):
    """A state where all substates are active simultaneously."""

    def __init__(self, name: str):
        super().__init__(name, StateType.PARALLEL)
        self.active_states: Set[State] = set()

    async def on_enter(self, context: StateContext):
        """Enter all substates."""
        tasks = []
        for state in self.states.values():
            self.active_states.add(state)
            tasks.append(state.enter(context))

        await asyncio.gather(*tasks)

    async def on_exit(self, context: StateContext):
        """Exit all substates."""
        tasks = []
        for state in self.active_states:
            tasks.append(state.exit(context))

        await asyncio.gather(*tasks)
        self.active_states.clear()

    async def on_event(self, event: str, context: StateContext) -> Optional[str]:
        """Broadcast event to all active substates."""
        results = []

        for state in self.active_states:
            result = await state.handle_event(event, context)
            if result:
                results.append(result)

        # If any substate wants to leave this parallel state
        if results:
            return results[0]  # Return first external transition

        return None


class StateMachine:
    """Main state machine controller."""

    def __init__(self, name: str):
        """Initialize state machine.

        Args:
            name: Name of the state machine
        """
        self.name = name
        self.states: Dict[str, State] = {}
        self.transitions: List[Transition] = []
        self.current_state: Optional[State] = None
        self.initial_state: Optional[str] = None
        self.context = StateContext()
        self.event_bus = get_event_bus()
        self.is_running = False
        self.event_queue: asyncio.Queue = asyncio.Queue()
        self.process_task: Optional[asyncio.Task] = None

        logger.info(f"State machine '{name}' created")

    def add_state(self, state: State, initial: bool = False):
        """Add a state to the machine.

        Args:
            state: State to add
            initial: Whether this is the initial state
        """
        self.states[state.name] = state
        if initial:
            self.initial_state = state.name

    def add_transition(self, transition: Transition):
        """Add a transition between states."""
        self.transitions.append(transition)

    async def start(self):
        """Start the state machine."""
        if self.is_running:
            return

        if not self.initial_state or self.initial_state not in self.states:
            raise RuntimeError("No initial state defined")

        self.is_running = True

        # Enter initial state
        self.current_state = self.states[self.initial_state]
        await self.current_state.enter(self.context)

        # Start event processing
        self.process_task = asyncio.create_task(self._process_events())

        # Publish started event
        await self.event_bus.publish(
            f"state_machine.{self.name}.started",
            data={"initial_state": self.initial_state},
            category=EventCategory.ANIMATION,
            priority=EventPriority.LOW
        )

        logger.info(f"State machine '{self.name}' started in state '{self.initial_state}'")

    async def stop(self):
        """Stop the state machine."""
        if not self.is_running:
            return

        self.is_running = False

        # Stop event processing
        if self.process_task:
            self.process_task.cancel()
            try:
                await self.process_task
            except asyncio.CancelledError:
                pass

        # Exit current state
        if self.current_state:
            await self.current_state.exit(self.context)
            self.current_state = None

        # Publish stopped event
        await self.event_bus.publish(
            f"state_machine.{self.name}.stopped",
            category=EventCategory.ANIMATION,
            priority=EventPriority.LOW
        )

        logger.info(f"State machine '{self.name}' stopped")

    async def send_event(self, event: str, data: Optional[Dict[str, Any]] = None):
        """Send an event to the state machine.

        Args:
            event: Event name
            data: Optional event data
        """
        if not self.is_running:
            logger.warning(f"Event '{event}' sent to stopped state machine '{self.name}'")
            return

        await self.event_queue.put((event, data))

    async def _process_events(self):
        """Process events from the queue."""
        while self.is_running:
            try:
                # Wait for event with timeout
                event, data = await asyncio.wait_for(
                    self.event_queue.get(),
                    timeout=0.1
                )

                # Update context with event data
                self.context.event_data = data

                # Handle the event
                await self._handle_event(event)

            except asyncio.TimeoutError:
                continue
            except Exception as e:
                logger.error(f"Error processing event: {e}")

    async def _handle_event(self, event: str):
        """Handle an event in the current state."""
        if not self.current_state:
            return

        old_state_name = self.current_state.name

        # Let current state handle the event
        next_state_name = await self.current_state.handle_event(event, self.context)

        if next_state_name:
            # Perform transition
            await self._transition_to(next_state_name)
        else:
            # Check global transitions
            for transition in self.transitions:
                if (transition.event == event and
                    transition.from_state == self.current_state.name):
                    if await transition.can_transition(self.context):
                        await transition.execute_action(self.context)
                        await self._transition_to(transition.to_state)
                        break

    async def _transition_to(self, state_name: str):
        """Transition to a new state."""
        if state_name not in self.states:
            logger.error(f"State '{state_name}' not found in machine '{self.name}'")
            return

        old_state = self.current_state
        new_state = self.states[state_name]

        # Exit old state
        if old_state:
            await old_state.exit(self.context)

        # Enter new state
        self.current_state = new_state
        await new_state.enter(self.context)

        # Publish transition event
        await self.event_bus.publish(
            f"state_machine.{self.name}.transition",
            data={
                "from_state": old_state.name if old_state else None,
                "to_state": new_state.name
            },
            category=EventCategory.ANIMATION,
            priority=EventPriority.MEDIUM
        )

        logger.info(f"State machine '{self.name}': {old_state.name if old_state else 'None'} -> {new_state.name}")

    def get_current_state(self) -> Optional[str]:
        """Get the current state name."""
        return self.current_state.name if self.current_state else None

    def get_state_history(self) -> List[str]:
        """Get the state transition history."""
        return self.context.history.copy()