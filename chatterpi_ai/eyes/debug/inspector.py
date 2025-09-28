"""
Live system inspector for ChatterPi eyes.

Provides real-time inspection of:
- Current animation state
- Eye positions and parameters
- Network connections
- Configuration dump
- Event history viewer
"""

import asyncio
import json
import logging
import socket
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

logger = logging.getLogger(__name__)


@dataclass
class AnimationState:
    """Current animation state."""

    animation_name: str = "idle"
    is_playing: bool = False
    frame_number: int = 0
    total_frames: int = 0
    duration: float = 0.0
    elapsed: float = 0.0
    parameters: Dict[str, Any] = field(default_factory=dict)


@dataclass
class EyeState:
    """Current eye position and parameters."""

    eye_id: str = "unknown"

    # Position (normalized 0-1)
    x: float = 0.5
    y: float = 0.5

    # Eye parameters
    pupil_size: float = 0.5
    eyelid_top: float = 1.0
    eyelid_bottom: float = 0.0
    iris_size: float = 0.7

    # Animation modifiers
    blink_amount: float = 0.0
    squint_amount: float = 0.0
    look_direction: Tuple[float, float] = (0.0, 0.0)

    # Display info
    screen_x: int = 0
    screen_y: int = 0
    screen_width: int = 128
    screen_height: int = 128

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        data = asdict(self)
        # Handle tuple conversion
        data['look_direction'] = list(self.look_direction)
        return data


@dataclass
class NetworkConnection:
    """Network connection information."""

    protocol: str = ""  # 'udp', 'mqtt', 'websocket'
    local_address: str = ""
    remote_address: str = ""
    port: int = 0
    status: str = "disconnected"  # 'connected', 'disconnected', 'error'
    bytes_sent: int = 0
    bytes_received: int = 0
    last_activity: float = 0.0


@dataclass
class SystemSnapshot:
    """Complete system state snapshot."""

    timestamp: float = field(default_factory=time.time)
    animation: AnimationState = field(default_factory=AnimationState)
    left_eye: EyeState = field(default_factory=lambda: EyeState(eye_id="left"))
    right_eye: EyeState = field(default_factory=lambda: EyeState(eye_id="right"))
    connections: List[NetworkConnection] = field(default_factory=list)
    config: Dict[str, Any] = field(default_factory=dict)
    event_count: int = 0
    uptime: float = 0.0
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            'timestamp': self.timestamp,
            'timestamp_str': datetime.fromtimestamp(self.timestamp).isoformat(),
            'animation': asdict(self.animation),
            'left_eye': self.left_eye.to_dict(),
            'right_eye': self.right_eye.to_dict(),
            'connections': [asdict(c) for c in self.connections],
            'config': self.config,
            'event_count': self.event_count,
            'uptime': self.uptime,
            'errors': self.errors
        }


class SystemInspector:
    """
    Live system inspector for monitoring and debugging.

    Features:
    - Real-time state inspection
    - Event history tracking
    - Network connection monitoring
    - Configuration dumping
    - State snapshots
    """

    def __init__(
        self,
        event_bus=None,
        config_manager=None,
        history_size: int = 10000,
        snapshot_interval: float = 1.0
    ):
        """
        Initialize the system inspector.

        Args:
            event_bus: Event bus instance to monitor
            config_manager: Configuration manager instance
            history_size: Number of events to retain
            snapshot_interval: Time between snapshots (seconds)
        """
        self.event_bus = event_bus
        self.config_manager = config_manager
        self.history_size = history_size
        self.snapshot_interval = snapshot_interval

        # State tracking
        self._lock = threading.RLock()
        self._current_snapshot = SystemSnapshot()
        self._snapshot_history: deque = deque(maxlen=100)

        # Event history
        self._event_history: deque = deque(maxlen=history_size)
        self._event_counts: Dict[str, int] = {}

        # Animation tracking
        self._animation_state = AnimationState()
        self._eye_states = {
            'left': EyeState(eye_id='left'),
            'right': EyeState(eye_id='right')
        }

        # Network tracking
        self._connections: Dict[str, NetworkConnection] = {}

        # Start time
        self._start_time = time.time()

        # Inspection hooks
        self._inspection_hooks: Dict[str, Any] = {}

        # Snapshot task
        self._snapshot_task: Optional[asyncio.Task] = None

    def start(self) -> None:
        """Start the inspector."""
        logger.info("Starting system inspector")

        # Register event handlers if event bus is available
        if self.event_bus:
            self._register_event_handlers()

        # Start snapshot collection
        if asyncio.get_event_loop().is_running():
            self._snapshot_task = asyncio.create_task(self._snapshot_loop())

    def stop(self) -> None:
        """Stop the inspector."""
        logger.info("Stopping system inspector")

        if self._snapshot_task:
            self._snapshot_task.cancel()

    def _register_event_handlers(self) -> None:
        """Register handlers for event tracking."""
        # This would connect to the actual event bus
        # For now, it's a placeholder
        pass

    async def _snapshot_loop(self) -> None:
        """Collect periodic snapshots."""
        while True:
            try:
                await asyncio.sleep(self.snapshot_interval)
                self.capture_snapshot()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in snapshot loop: {e}")

    def capture_snapshot(self) -> SystemSnapshot:
        """Capture current system state."""
        with self._lock:
            snapshot = SystemSnapshot(
                timestamp=time.time(),
                animation=self._animation_state,
                left_eye=self._eye_states['left'],
                right_eye=self._eye_states['right'],
                connections=list(self._connections.values()),
                config=self._get_current_config(),
                event_count=sum(self._event_counts.values()),
                uptime=time.time() - self._start_time,
                errors=self._get_recent_errors()
            )

            self._current_snapshot = snapshot
            self._snapshot_history.append(snapshot)

            return snapshot

    def _get_current_config(self) -> Dict[str, Any]:
        """Get current configuration."""
        if self.config_manager:
            try:
                # Attempt to get config as dict
                if hasattr(self.config_manager, 'to_dict'):
                    return self.config_manager.to_dict()
                elif hasattr(self.config_manager, 'dict'):
                    return self.config_manager.dict()
                else:
                    return {'error': 'Config manager has no dict method'}
            except Exception as e:
                return {'error': str(e)}
        return {}

    def _get_recent_errors(self, limit: int = 10) -> List[str]:
        """Get recent error messages from event history."""
        errors = []
        with self._lock:
            for event in reversed(self._event_history):
                if isinstance(event, dict) and event.get('level') == 'error':
                    errors.append(event.get('message', 'Unknown error'))
                    if len(errors) >= limit:
                        break
        return errors

    def update_animation_state(
        self,
        animation_name: str,
        is_playing: bool = True,
        frame: int = 0,
        **kwargs
    ) -> None:
        """Update animation state."""
        with self._lock:
            self._animation_state.animation_name = animation_name
            self._animation_state.is_playing = is_playing
            self._animation_state.frame_number = frame
            self._animation_state.parameters.update(kwargs)

    def update_eye_state(
        self,
        eye_id: str,
        x: Optional[float] = None,
        y: Optional[float] = None,
        **kwargs
    ) -> None:
        """Update eye state."""
        with self._lock:
            if eye_id not in self._eye_states:
                self._eye_states[eye_id] = EyeState(eye_id=eye_id)

            eye = self._eye_states[eye_id]

            if x is not None:
                eye.x = x
            if y is not None:
                eye.y = y

            # Update other parameters
            for key, value in kwargs.items():
                if hasattr(eye, key):
                    setattr(eye, key, value)

    def update_connection(
        self,
        connection_id: str,
        protocol: str,
        status: str,
        **kwargs
    ) -> None:
        """Update network connection info."""
        with self._lock:
            if connection_id not in self._connections:
                self._connections[connection_id] = NetworkConnection()

            conn = self._connections[connection_id]
            conn.protocol = protocol
            conn.status = status
            conn.last_activity = time.time()

            for key, value in kwargs.items():
                if hasattr(conn, key):
                    setattr(conn, key, value)

    def record_event(self, event: Dict[str, Any]) -> None:
        """Record an event in history."""
        with self._lock:
            # Add timestamp if not present
            if 'timestamp' not in event:
                event['timestamp'] = time.time()

            self._event_history.append(event)

            # Update counts
            event_type = event.get('type', 'unknown')
            self._event_counts[event_type] = self._event_counts.get(event_type, 0) + 1

    def get_event_history(
        self,
        event_type: Optional[str] = None,
        limit: Optional[int] = None,
        since: Optional[float] = None
    ) -> List[Dict[str, Any]]:
        """
        Get event history.

        Args:
            event_type: Filter by event type
            limit: Maximum number of events to return
            since: Only return events after this timestamp

        Returns:
            List of events
        """
        with self._lock:
            events = list(self._event_history)

            # Filter by type
            if event_type:
                events = [e for e in events if e.get('type') == event_type]

            # Filter by time
            if since:
                events = [e for e in events if e.get('timestamp', 0) >= since]

            # Limit
            if limit:
                events = events[-limit:]

            return events

    def get_current_state(self) -> SystemSnapshot:
        """Get current system state."""
        with self._lock:
            return self._current_snapshot

    def get_snapshot_history(
        self,
        duration: Optional[timedelta] = None
    ) -> List[SystemSnapshot]:
        """
        Get snapshot history.

        Args:
            duration: How far back to retrieve

        Returns:
            List of snapshots
        """
        with self._lock:
            if duration is None:
                return list(self._snapshot_history)

            cutoff = time.time() - duration.total_seconds()
            return [s for s in self._snapshot_history if s.timestamp >= cutoff]

    def export_state(self, filepath: Optional[Path] = None) -> Path:
        """
        Export current state to JSON file.

        Args:
            filepath: Output file path

        Returns:
            Path to exported file
        """
        if filepath is None:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filepath = Path(f"/tmp/chatterpi_state_{timestamp}.json")

        state = self.get_current_state()

        with open(filepath, 'w') as f:
            json.dump(state.to_dict(), f, indent=2)

        logger.info(f"Exported state to {filepath}")
        return filepath

    def get_statistics(self) -> Dict[str, Any]:
        """Get inspection statistics."""
        with self._lock:
            return {
                'uptime': time.time() - self._start_time,
                'total_events': sum(self._event_counts.values()),
                'event_types': dict(self._event_counts),
                'snapshot_count': len(self._snapshot_history),
                'connection_count': len(self._connections),
                'active_connections': sum(
                    1 for c in self._connections.values()
                    if c.status == 'connected'
                ),
                'error_count': len(self._get_recent_errors(1000))
            }

    def add_inspection_hook(self, name: str, target: Any) -> None:
        """
        Add an inspection hook for custom components.

        Args:
            name: Hook name
            target: Object to inspect
        """
        self._inspection_hooks[name] = target

    def inspect_hook(self, name: str) -> Any:
        """
        Inspect a custom hook.

        Args:
            name: Hook name

        Returns:
            Inspection result
        """
        if name not in self._inspection_hooks:
            return {'error': f'Hook {name} not found'}

        target = self._inspection_hooks[name]

        try:
            # Try various inspection methods
            if hasattr(target, '__dict__'):
                return {k: str(v) for k, v in target.__dict__.items() if not k.startswith('_')}
            elif hasattr(target, 'to_dict'):
                return target.to_dict()
            elif hasattr(target, 'dict'):
                return target.dict()
            else:
                return {'value': str(target)}
        except Exception as e:
            return {'error': str(e)}

    def get_summary(self) -> Dict[str, Any]:
        """Get a summary of system state."""
        state = self.get_current_state()
        stats = self.get_statistics()

        return {
            'timestamp': state.timestamp,
            'uptime_hours': stats['uptime'] / 3600,
            'animation': {
                'current': state.animation.animation_name,
                'playing': state.animation.is_playing
            },
            'eyes': {
                'left': {
                    'position': (state.left_eye.x, state.left_eye.y),
                    'pupil_size': state.left_eye.pupil_size
                },
                'right': {
                    'position': (state.right_eye.x, state.right_eye.y),
                    'pupil_size': state.right_eye.pupil_size
                }
            },
            'network': {
                'total_connections': stats['connection_count'],
                'active_connections': stats['active_connections']
            },
            'events': {
                'total': stats['total_events'],
                'types': len(stats['event_types'])
            },
            'errors': stats['error_count']
        }


# Global inspector instance
_global_inspector: Optional[SystemInspector] = None


def get_inspector() -> Optional[SystemInspector]:
    """Get the global inspector instance."""
    return _global_inspector


def set_inspector(inspector: SystemInspector) -> None:
    """Set the global inspector instance."""
    global _global_inspector
    _global_inspector = inspector


def init_inspector(**kwargs) -> SystemInspector:
    """Initialize and return the global inspector."""
    inspector = SystemInspector(**kwargs)
    set_inspector(inspector)
    inspector.start()
    return inspector