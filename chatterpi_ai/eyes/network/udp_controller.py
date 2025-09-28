"""
UDP Control System for ChatterPi Eyes

This module provides a production-ready UDP server for controlling the ChatterPi eyes
system. It maintains backward compatibility with the existing protocol while adding
new capabilities including extended packet formats, rate limiting, and security features.

Protocol Compatibility:
- Legacy binary protocol (command bytes)
- JSON protocol (backward compatible)
- MessagePack protocol (efficient binary)
- Extended command support
"""

from __future__ import annotations
import asyncio
import json
import logging
import socket
import struct
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum, IntEnum
from ipaddress import ip_address, ip_network
from typing import Any, Dict, List, Optional, Set, Tuple, Union

try:
    import msgpack
    HAS_MSGPACK = True
except ImportError:
    HAS_MSGPACK = False
    msgpack = None

# Import event system
from ..core.events.bus import get_event_bus, EventBus
from ..core.events.messages import (
    EventFactory,
    EventCategory,
    EventPriority,
    UDPCommandEvent
)

logger = logging.getLogger(__name__)


class PacketType(IntEnum):
    """UDP packet types for protocol detection."""
    BINARY_LEGACY = 0     # Legacy binary protocol
    JSON = 1              # JSON protocol
    MSGPACK = 2           # MessagePack protocol
    DISCOVERY = 3         # Discovery broadcast
    HEARTBEAT = 4         # Client heartbeat


class CommandLevel(IntEnum):
    """Command authorization levels."""
    BASIC = 0        # Basic eye control
    ANIMATION = 1    # Animation triggers
    EMOTION = 2      # Emotion commands
    CONFIG = 3       # Configuration updates
    ADMIN = 4        # Administrative commands


@dataclass
class ClientInfo:
    """Information about a connected UDP client."""
    address: Tuple[str, int]
    first_seen: datetime = field(default_factory=datetime.now)
    last_seen: datetime = field(default_factory=datetime.now)
    packet_count: int = 0
    error_count: int = 0
    auth_level: CommandLevel = CommandLevel.BASIC
    rate_limiter: Optional['RateLimiter'] = None
    protocol_type: Optional[PacketType] = None
    client_id: Optional[str] = None
    client_name: Optional[str] = None


@dataclass
class UDPServerConfig:
    """Configuration for the UDP server."""

    # Network settings
    host: str = "0.0.0.0"
    port: int = 5005
    buffer_size: int = 4096
    max_packet_size: int = 65536

    # Protocol settings
    enable_json: bool = True
    enable_msgpack: bool = True
    enable_legacy: bool = True
    enable_discovery: bool = True
    discovery_port: int = 5006

    # Security settings
    enable_whitelist: bool = False
    whitelist_networks: List[str] = field(default_factory=lambda: ["192.168.0.0/16", "10.0.0.0/8"])
    rate_limit_enabled: bool = True
    rate_limit_per_second: float = 100.0
    rate_limit_burst: int = 200
    max_clients: int = 100
    client_timeout: timedelta = timedelta(minutes=5)

    # Command authorization
    default_auth_level: CommandLevel = CommandLevel.ANIMATION
    require_auth: bool = False
    auth_token: Optional[str] = None

    # Statistics
    enable_stats: bool = True
    stats_interval: float = 60.0

    # Validation
    validate_ranges: bool = True
    sanitize_strings: bool = True
    max_string_length: int = 1024


@dataclass
class UDPStatistics:
    """Statistics for the UDP server."""

    # Packet counts
    packets_received: int = 0
    packets_processed: int = 0
    packets_dropped: int = 0
    packets_error: int = 0

    # Byte counts
    bytes_received: int = 0
    bytes_processed: int = 0

    # Protocol breakdown
    protocol_counts: Dict[PacketType, int] = field(default_factory=dict)
    command_counts: Dict[str, int] = field(default_factory=dict)

    # Performance metrics
    packets_per_second: float = 0.0
    bytes_per_second: float = 0.0
    average_latency_ms: float = 0.0
    min_latency_ms: float = float('inf')
    max_latency_ms: float = 0.0

    # Client metrics
    active_clients: int = 0
    total_clients: int = 0

    # Timing
    start_time: datetime = field(default_factory=datetime.now)
    last_reset: datetime = field(default_factory=datetime.now)

    def calculate_rates(self):
        """Calculate current rates."""
        elapsed = (datetime.now() - self.last_reset).total_seconds()
        if elapsed > 0:
            self.packets_per_second = self.packets_processed / elapsed
            self.bytes_per_second = self.bytes_processed / elapsed


class RateLimiter:
    """Token bucket rate limiter for packet flooding prevention."""

    def __init__(self, rate: float, burst: int):
        """
        Initialize rate limiter.

        Args:
            rate: Packets per second
            burst: Maximum burst size
        """
        self.rate = rate
        self.burst = burst
        self.tokens = burst
        self.last_update = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self, tokens: int = 1) -> bool:
        """
        Try to acquire tokens.

        Args:
            tokens: Number of tokens to acquire

        Returns:
            True if tokens acquired, False if rate limited
        """
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self.last_update

            # Add tokens based on elapsed time
            self.tokens = min(self.burst, self.tokens + elapsed * self.rate)
            self.last_update = now

            # Check if we have enough tokens
            if self.tokens >= tokens:
                self.tokens -= tokens
                return True
            return False

    def reset(self):
        """Reset rate limiter to full tokens."""
        self.tokens = self.burst
        self.last_update = time.monotonic()


class PacketValidator:
    """Validates and sanitizes incoming packets."""

    @staticmethod
    def validate_eye_position(x: float, y: float) -> Tuple[float, float]:
        """
        Validate eye position values.

        Args:
            x: X position (-1 to 1)
            y: Y position (-1 to 1)

        Returns:
            Clamped position values
        """
        x = max(-1.0, min(1.0, float(x)))
        y = max(-1.0, min(1.0, float(y)))
        return x, y

    @staticmethod
    def validate_lid_position(position: float) -> float:
        """
        Validate eyelid position.

        Args:
            position: Lid position (0 to 1)

        Returns:
            Clamped position value
        """
        return max(0.0, min(1.0, float(position)))

    @staticmethod
    def sanitize_string(value: str, max_length: int = 1024) -> str:
        """
        Sanitize string values.

        Args:
            value: String to sanitize
            max_length: Maximum allowed length

        Returns:
            Sanitized string
        """
        # Remove null bytes and control characters
        value = value.replace('\0', '').replace('\r', '').replace('\n', ' ')
        # Truncate to max length
        return value[:max_length]

    @staticmethod
    def validate_command(command: str, auth_level: CommandLevel) -> bool:
        """
        Validate command against authorization level.

        Args:
            command: Command to validate
            auth_level: Client's authorization level

        Returns:
            True if command is allowed
        """
        # Define command levels
        command_levels = {
            # Basic commands
            'eye_position': CommandLevel.BASIC,
            'lid_position': CommandLevel.BASIC,
            'blink': CommandLevel.BASIC,

            # Animation commands
            'play_animation': CommandLevel.ANIMATION,
            'stop_animation': CommandLevel.ANIMATION,
            'set_animation_speed': CommandLevel.ANIMATION,

            # Emotion commands
            'set_emotion': CommandLevel.EMOTION,
            'emotion_intensity': CommandLevel.EMOTION,

            # Config commands
            'set_config': CommandLevel.CONFIG,
            'reload_config': CommandLevel.CONFIG,

            # Admin commands
            'shutdown': CommandLevel.ADMIN,
            'restart': CommandLevel.ADMIN,
        }

        required_level = command_levels.get(command, CommandLevel.BASIC)
        return auth_level >= required_level


class UDPServer:
    """
    Production-ready UDP server for ChatterPi eyes control.

    Features:
    - Multi-protocol support (JSON, MessagePack, legacy binary)
    - Backward compatibility with existing packet format
    - Rate limiting and security features
    - Event bus integration
    - Statistics tracking
    - Discovery protocol
    """

    def __init__(self, config: Optional[UDPServerConfig] = None):
        """Initialize UDP server."""
        self.config = config or UDPServerConfig()
        self.stats = UDPStatistics() if self.config.enable_stats else None

        # Network setup
        self.socket: Optional[socket.socket] = None
        self.discovery_socket: Optional[socket.socket] = None
        self.transport: Optional[asyncio.DatagramTransport] = None
        self.discovery_transport: Optional[asyncio.DatagramTransport] = None

        # Client management
        self.clients: Dict[Tuple[str, int], ClientInfo] = {}
        self.rate_limiters: Dict[Tuple[str, int], RateLimiter] = {}

        # IP whitelist
        self.whitelist_networks: List[ip_network] = []
        if self.config.enable_whitelist:
            for network in self.config.whitelist_networks:
                self.whitelist_networks.append(ip_network(network))

        # Event bus
        self.event_bus: Optional[EventBus] = None

        # State
        self.running = False
        self._stats_task: Optional[asyncio.Task] = None
        self._cleanup_task: Optional[asyncio.Task] = None

        # Packet handlers
        self.packet_handlers = {
            PacketType.BINARY_LEGACY: self._handle_legacy_packet,
            PacketType.JSON: self._handle_json_packet,
            PacketType.MSGPACK: self._handle_msgpack_packet,
            PacketType.DISCOVERY: self._handle_discovery_packet,
            PacketType.HEARTBEAT: self._handle_heartbeat_packet,
        }

        logger.info(f"UDP Server initialized on {self.config.host}:{self.config.port}")

    async def start(self):
        """Start the UDP server."""
        if self.running:
            return

        try:
            # Get event bus
            self.event_bus = get_event_bus()
            if not self.event_bus._running:
                await self.event_bus.start()

            # Create main UDP socket
            loop = asyncio.get_event_loop()
            self.transport, _ = await loop.create_datagram_endpoint(
                lambda: UDPProtocol(self),
                local_addr=(self.config.host, self.config.port),
                reuse_port=True
            )

            # Create discovery socket if enabled
            if self.config.enable_discovery:
                self.discovery_transport, _ = await loop.create_datagram_endpoint(
                    lambda: DiscoveryProtocol(self),
                    local_addr=(self.config.host, self.config.discovery_port),
                    reuse_port=True,
                    allow_broadcast=True
                )

            # Start background tasks
            if self.config.enable_stats:
                self._stats_task = asyncio.create_task(self._report_statistics())

            self._cleanup_task = asyncio.create_task(self._cleanup_clients())

            self.running = True
            logger.info(f"UDP Server started on {self.config.host}:{self.config.port}")

            # Publish server started event
            await self.event_bus.publish(
                "udp_server_started",
                data={
                    "host": self.config.host,
                    "port": self.config.port,
                    "protocols": {
                        "json": self.config.enable_json,
                        "msgpack": self.config.enable_msgpack,
                        "legacy": self.config.enable_legacy
                    }
                },
                category=EventCategory.SYSTEM,
                priority=EventPriority.HIGH
            )

        except Exception as e:
            logger.error(f"Failed to start UDP server: {e}")
            raise

    async def stop(self):
        """Stop the UDP server."""
        if not self.running:
            return

        self.running = False

        # Cancel background tasks
        if self._stats_task:
            self._stats_task.cancel()
            try:
                await self._stats_task
            except asyncio.CancelledError:
                pass

        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass

        # Close transports
        if self.transport:
            self.transport.close()

        if self.discovery_transport:
            self.discovery_transport.close()

        logger.info("UDP Server stopped")

        # Publish server stopped event
        if self.event_bus:
            await self.event_bus.publish(
                "udp_server_stopped",
                category=EventCategory.SYSTEM
            )

    async def handle_packet(self, data: bytes, addr: Tuple[str, int]):
        """
        Handle incoming UDP packet.

        Args:
            data: Raw packet data
            addr: Client address (ip, port)
        """
        start_time = time.perf_counter()

        # Update statistics
        if self.stats:
            self.stats.packets_received += 1
            self.stats.bytes_received += len(data)

        # Check packet size
        if len(data) > self.config.max_packet_size:
            logger.warning(f"Packet too large from {addr}: {len(data)} bytes")
            if self.stats:
                self.stats.packets_dropped += 1
            return

        # Check whitelist
        if self.config.enable_whitelist:
            if not self._is_whitelisted(addr[0]):
                logger.debug(f"Rejected packet from non-whitelisted address: {addr}")
                if self.stats:
                    self.stats.packets_dropped += 1
                return

        # Get or create client info
        client = await self._get_or_create_client(addr)

        # Rate limiting
        if self.config.rate_limit_enabled:
            if not await client.rate_limiter.acquire():
                logger.debug(f"Rate limited client: {addr}")
                if self.stats:
                    self.stats.packets_dropped += 1
                return

        # Update client info
        client.last_seen = datetime.now()
        client.packet_count += 1

        try:
            # Detect packet type
            packet_type = self._detect_packet_type(data)

            # Update protocol statistics
            if self.stats:
                self.stats.protocol_counts[packet_type] = \
                    self.stats.protocol_counts.get(packet_type, 0) + 1

            # Handle packet based on type
            if packet_type in self.packet_handlers:
                await self.packet_handlers[packet_type](data, client)

                if self.stats:
                    self.stats.packets_processed += 1
                    self.stats.bytes_processed += len(data)
            else:
                logger.warning(f"Unknown packet type from {addr}")
                client.error_count += 1
                if self.stats:
                    self.stats.packets_error += 1

        except Exception as e:
            logger.error(f"Error processing packet from {addr}: {e}")
            client.error_count += 1
            if self.stats:
                self.stats.packets_error += 1

        finally:
            # Update latency statistics
            if self.stats:
                latency_ms = (time.perf_counter() - start_time) * 1000
                self.stats.min_latency_ms = min(self.stats.min_latency_ms, latency_ms)
                self.stats.max_latency_ms = max(self.stats.max_latency_ms, latency_ms)

                # Update average (simple moving average)
                alpha = 0.1  # Smoothing factor
                if self.stats.average_latency_ms == 0:
                    self.stats.average_latency_ms = latency_ms
                else:
                    self.stats.average_latency_ms = \
                        alpha * latency_ms + (1 - alpha) * self.stats.average_latency_ms

    def _detect_packet_type(self, data: bytes) -> PacketType:
        """
        Detect packet type from data.

        Args:
            data: Raw packet data

        Returns:
            Detected packet type
        """
        if not data:
            return PacketType.BINARY_LEGACY

        # Check for JSON
        if data[0] in (ord('{'), ord('[')):
            return PacketType.JSON

        # Check for MessagePack
        if HAS_MSGPACK and len(data) > 2:
            try:
                # MessagePack typically starts with specific bytes
                if data[0] in (0x80, 0x81, 0x82, 0x83, 0x90, 0x91, 0x92, 0x93, 0xdc, 0xdd, 0xde, 0xdf):
                    return PacketType.MSGPACK
            except:
                pass

        # Check for discovery packet
        if len(data) >= 8 and data[:8] == b'CHTRDISC':
            return PacketType.DISCOVERY

        # Check for heartbeat
        if len(data) == 5 and data[0] == 0xFF:
            return PacketType.HEARTBEAT

        # Default to legacy binary
        return PacketType.BINARY_LEGACY

    async def _handle_legacy_packet(self, data: bytes, client: ClientInfo):
        """Handle legacy binary protocol packet."""
        if not self.config.enable_legacy:
            return

        if len(data) < 1:
            return

        command_type = data[0]
        command_data = {}

        # Parse legacy commands
        if command_type == 0x20 and len(data) >= 3:
            # Joystick position
            x, y = struct.unpack('BB', data[1:3])
            command_data = {
                'command': 'eye_position',
                'x': (x / 255.0) * 2 - 1,  # Convert to -1 to 1
                'y': (y / 255.0) * 2 - 1
            }
        elif command_type == 0x30 and len(data) >= 2:
            # Left eyelid
            position = struct.unpack('B', data[1:2])[0]
            command_data = {
                'command': 'lid_position',
                'lid_upper': position / 255.0,
                'eye': 'left'
            }
        elif command_type == 0x31 and len(data) >= 2:
            # Right eyelid
            position = struct.unpack('B', data[1:2])[0]
            command_data = {
                'command': 'lid_position',
                'lid_upper': position / 255.0,
                'eye': 'right'
            }
        elif command_type in (0x40, 0x41, 0x42, 0x43, 0x44, 0x45):
            # Blink commands
            blink_commands = {
                0x40: ('blink', {'eye': 'left', 'action': 'start'}),
                0x41: ('blink', {'eye': 'left', 'action': 'end'}),
                0x42: ('blink', {'eye': 'right', 'action': 'start'}),
                0x43: ('blink', {'eye': 'right', 'action': 'end'}),
                0x44: ('blink', {'eye': 'both', 'action': 'start'}),
                0x45: ('blink', {'eye': 'both', 'action': 'end'}),
            }
            if command_type in blink_commands:
                cmd, params = blink_commands[command_type]
                command_data = {'command': cmd, **params}

        if command_data:
            await self._process_command(command_data, client)

    async def _handle_json_packet(self, data: bytes, client: ClientInfo):
        """Handle JSON protocol packet."""
        if not self.config.enable_json:
            return

        try:
            # Decode JSON
            json_data = json.loads(data.decode('utf-8'))

            # Handle batch commands
            if isinstance(json_data, list):
                for command in json_data:
                    await self._process_command(command, client)
            else:
                await self._process_command(json_data, client)

        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON from {client.address}: {e}")
            client.error_count += 1
        except Exception as e:
            logger.error(f"Error processing JSON packet: {e}")
            client.error_count += 1

    async def _handle_msgpack_packet(self, data: bytes, client: ClientInfo):
        """Handle MessagePack protocol packet."""
        if not self.config.enable_msgpack or not HAS_MSGPACK:
            return

        try:
            # Decode MessagePack
            msgpack_data = msgpack.unpackb(data, raw=False)

            # Handle batch commands
            if isinstance(msgpack_data, list):
                for command in msgpack_data:
                    await self._process_command(command, client)
            else:
                await self._process_command(msgpack_data, client)

        except Exception as e:
            logger.error(f"Error processing MessagePack packet: {e}")
            client.error_count += 1

    async def _handle_discovery_packet(self, data: bytes, client: ClientInfo):
        """Handle discovery broadcast packet."""
        if not self.config.enable_discovery:
            return

        # Parse discovery request
        if len(data) >= 8 and data[:8] == b'CHTRDISC':
            # Send discovery response
            response = {
                'type': 'discovery_response',
                'server': 'ChatterPi Eyes',
                'version': '2.0',
                'host': self.config.host,
                'port': self.config.port,
                'protocols': ['json', 'msgpack', 'legacy'],
                'features': ['animations', 'emotions', 'batch_commands'],
                'timestamp': datetime.now().isoformat()
            }

            # Send response back to client
            if self.transport:
                response_data = json.dumps(response).encode('utf-8')
                self.transport.sendto(response_data, client.address)

    async def _handle_heartbeat_packet(self, data: bytes, client: ClientInfo):
        """Handle heartbeat packet."""
        if len(data) == 5 and data[0] == 0xFF:
            # Update client last seen
            client.last_seen = datetime.now()

            # Send heartbeat response
            if self.transport:
                response = b'\xFF\x00\x00\x00\x00'  # Heartbeat ACK
                self.transport.sendto(response, client.address)

    async def _process_command(self, command_data: Dict[str, Any], client: ClientInfo):
        """
        Process a command from a client.

        Args:
            command_data: Command data dictionary
            client: Client information
        """
        # Extract command type
        command = command_data.get('command', command_data.get('type', 'unknown'))

        # Update command statistics
        if self.stats:
            self.stats.command_counts[command] = \
                self.stats.command_counts.get(command, 0) + 1

        # Validate command authorization
        if not PacketValidator.validate_command(command, client.auth_level):
            logger.warning(f"Unauthorized command '{command}' from {client.address}")
            return

        # Validate and sanitize data
        if self.config.validate_ranges:
            command_data = self._validate_command_data(command_data)

        # Handle backward compatibility
        if command == 'eye_position' or 'x' in command_data or 'y' in command_data:
            # Convert to standard format
            x = command_data.get('x', 0.0)
            y = command_data.get('y', 0.0)
            x, y = PacketValidator.validate_eye_position(x, y)

            # Publish eye position event
            await self._publish_eye_position(x, y, client)

        if 'lid_upper' in command_data or 'lid_lower' in command_data:
            # Handle eyelid position
            lid_upper = command_data.get('lid_upper', 0.0)
            lid_lower = command_data.get('lid_lower', 0.0)
            lid_upper = PacketValidator.validate_lid_position(lid_upper)
            lid_lower = PacketValidator.validate_lid_position(lid_lower)

            await self._publish_lid_position(lid_upper, lid_lower, client)

        # Handle extended commands
        if command == 'set_emotion':
            await self._handle_emotion_command(command_data, client)
        elif command == 'play_animation':
            await self._handle_animation_command(command_data, client)
        elif command == 'blink':
            await self._handle_blink_command(command_data, client)
        elif command == 'set_config':
            await self._handle_config_command(command_data, client)

        # Publish generic UDP command event
        event = UDPCommandEvent(
            data={
                'command': command,
                'data': command_data,
                'client_address': client.address,
                'client_id': client.client_id,
                'protocol': client.protocol_type.name if client.protocol_type else 'unknown'
            },
            source=f"udp:{client.address[0]}:{client.address[1]}"
        )
        await self.event_bus.publish(event)

    async def _publish_eye_position(self, x: float, y: float, client: ClientInfo):
        """Publish eye position event."""
        await self.event_bus.publish(
            "gaze_update",
            data={
                'left_eye_x': x,
                'left_eye_y': y,
                'right_eye_x': x,
                'right_eye_y': y,
                'source': 'udp',
                'client': client.address
            },
            category=EventCategory.TRACKING,
            priority=EventPriority.HIGH
        )

    async def _publish_lid_position(self, upper: float, lower: float, client: ClientInfo):
        """Publish eyelid position event."""
        await self.event_bus.publish(
            "lid_update",
            data={
                'lid_upper': upper,
                'lid_lower': lower,
                'source': 'udp',
                'client': client.address
            },
            category=EventCategory.TRACKING,
            priority=EventPriority.HIGH
        )

    async def _handle_emotion_command(self, data: Dict[str, Any], client: ClientInfo):
        """Handle emotion command."""
        emotion = data.get('emotion', 'neutral')
        intensity = data.get('intensity', 1.0)

        await self.event_bus.publish(
            "emotion_change",
            data={
                'to_emotion': emotion,
                'intensity': intensity,
                'source': 'udp',
                'client': client.address
            },
            category=EventCategory.EMOTION,
            priority=EventPriority.HIGH
        )

    async def _handle_animation_command(self, data: Dict[str, Any], client: ClientInfo):
        """Handle animation command."""
        animation_name = data.get('animation', '')
        action = data.get('action', 'play')

        await self.event_bus.publish(
            "animation_control",
            data={
                'animation': animation_name,
                'action': action,
                'source': 'udp',
                'client': client.address
            },
            category=EventCategory.ANIMATION,
            priority=EventPriority.HIGH
        )

    async def _handle_blink_command(self, data: Dict[str, Any], client: ClientInfo):
        """Handle blink command."""
        eye = data.get('eye', 'both')
        action = data.get('action', 'blink')
        duration_ms = data.get('duration_ms', 100)

        await self.event_bus.publish(
            "blink",
            data={
                'eye': eye,
                'action': action,
                'duration_ms': duration_ms,
                'source': 'udp',
                'client': client.address
            },
            category=EventCategory.TRACKING,
            priority=EventPriority.HIGH
        )

    async def _handle_config_command(self, data: Dict[str, Any], client: ClientInfo):
        """Handle configuration command."""
        config_key = data.get('key', '')
        config_value = data.get('value')

        if client.auth_level >= CommandLevel.CONFIG:
            await self.event_bus.publish(
                "config_update",
                data={
                    'key': config_key,
                    'value': config_value,
                    'source': 'udp',
                    'client': client.address
                },
                category=EventCategory.SYSTEM
            )

    def _validate_command_data(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Validate and sanitize command data."""
        validated = {}

        for key, value in data.items():
            # Sanitize strings
            if isinstance(value, str) and self.config.sanitize_strings:
                validated[key] = PacketValidator.sanitize_string(
                    value, self.config.max_string_length
                )
            # Validate numeric ranges
            elif key in ('x', 'y'):
                validated[key] = max(-1.0, min(1.0, float(value)))
            elif key in ('lid_upper', 'lid_lower'):
                validated[key] = max(0.0, min(1.0, float(value)))
            elif key == 'intensity':
                validated[key] = max(0.0, min(1.0, float(value)))
            else:
                validated[key] = value

        return validated

    async def _get_or_create_client(self, addr: Tuple[str, int]) -> ClientInfo:
        """Get or create client information."""
        if addr not in self.clients:
            # Check max clients
            if len(self.clients) >= self.config.max_clients:
                # Remove oldest inactive client
                oldest = min(self.clients.values(), key=lambda c: c.last_seen)
                del self.clients[oldest.address]
                logger.info(f"Removed inactive client: {oldest.address}")

            # Create new client
            client = ClientInfo(
                address=addr,
                auth_level=self.config.default_auth_level
            )

            # Create rate limiter
            if self.config.rate_limit_enabled:
                client.rate_limiter = RateLimiter(
                    self.config.rate_limit_per_second,
                    self.config.rate_limit_burst
                )

            self.clients[addr] = client

            if self.stats:
                self.stats.total_clients += 1

            logger.info(f"New UDP client connected: {addr}")

            # Publish client connected event
            await self.event_bus.publish(
                "udp_client_connected",
                data={'address': addr},
                category=EventCategory.SYSTEM
            )

        return self.clients[addr]

    def _is_whitelisted(self, ip: str) -> bool:
        """Check if IP is whitelisted."""
        if not self.config.enable_whitelist:
            return True

        try:
            addr = ip_address(ip)
            for network in self.whitelist_networks:
                if addr in network:
                    return True
        except ValueError:
            pass

        return False

    async def _cleanup_clients(self):
        """Periodically cleanup inactive clients."""
        while self.running:
            try:
                await asyncio.sleep(60)  # Check every minute

                now = datetime.now()
                to_remove = []

                for addr, client in self.clients.items():
                    if now - client.last_seen > self.config.client_timeout:
                        to_remove.append(addr)

                for addr in to_remove:
                    del self.clients[addr]
                    logger.info(f"Removed inactive client: {addr}")

                    # Publish client disconnected event
                    await self.event_bus.publish(
                        "udp_client_disconnected",
                        data={'address': addr},
                        category=EventCategory.SYSTEM
                    )

                # Update active client count
                if self.stats:
                    self.stats.active_clients = len(self.clients)

            except Exception as e:
                logger.error(f"Error in client cleanup: {e}")

    async def _report_statistics(self):
        """Periodically report server statistics."""
        while self.running:
            await asyncio.sleep(self.config.stats_interval)

            if self.stats:
                self.stats.calculate_rates()
                self.stats.active_clients = len(self.clients)

                logger.info(
                    f"UDP Server Stats - "
                    f"Packets: {self.stats.packets_processed} "
                    f"({self.stats.packets_per_second:.1f}/s), "
                    f"Clients: {self.stats.active_clients}, "
                    f"Latency: {self.stats.average_latency_ms:.1f}ms, "
                    f"Errors: {self.stats.packets_error}"
                )

                # Log protocol breakdown
                if self.stats.protocol_counts:
                    protocol_str = ", ".join(
                        f"{PacketType(k).name}: {v}"
                        for k, v in self.stats.protocol_counts.items()
                    )
                    logger.debug(f"Protocol breakdown: {protocol_str}")

                # Log top commands
                if self.stats.command_counts:
                    top_commands = sorted(
                        self.stats.command_counts.items(),
                        key=lambda x: x[1],
                        reverse=True
                    )[:5]
                    cmd_str = ", ".join(f"{k}: {v}" for k, v in top_commands)
                    logger.debug(f"Top commands: {cmd_str}")

    def get_statistics(self) -> Optional[UDPStatistics]:
        """Get current server statistics."""
        if self.stats:
            self.stats.calculate_rates()
            self.stats.active_clients = len(self.clients)
        return self.stats

    def reset_statistics(self):
        """Reset server statistics."""
        if self.stats:
            self.stats = UDPStatistics()

    async def send_to_client(self, addr: Tuple[str, int], data: Dict[str, Any],
                            protocol: Optional[PacketType] = None):
        """
        Send data to a specific client.

        Args:
            addr: Client address
            data: Data to send
            protocol: Protocol to use (auto-detect if None)
        """
        if not self.transport:
            return

        # Get client info to determine protocol
        client = self.clients.get(addr)
        if protocol is None and client and client.protocol_type:
            protocol = client.protocol_type
        elif protocol is None:
            protocol = PacketType.JSON  # Default to JSON

        # Encode based on protocol
        if protocol == PacketType.JSON:
            packet = json.dumps(data).encode('utf-8')
        elif protocol == PacketType.MSGPACK and HAS_MSGPACK:
            packet = msgpack.packb(data)
        else:
            # Fallback to JSON
            packet = json.dumps(data).encode('utf-8')

        self.transport.sendto(packet, addr)

    async def broadcast(self, data: Dict[str, Any]):
        """
        Broadcast data to all connected clients.

        Args:
            data: Data to broadcast
        """
        for addr, client in self.clients.items():
            await self.send_to_client(addr, data, client.protocol_type)


class UDPProtocol(asyncio.DatagramProtocol):
    """Asyncio protocol for UDP server."""

    def __init__(self, server: UDPServer):
        """Initialize protocol."""
        self.server = server

    def connection_made(self, transport):
        """Called when connection is made."""
        self.server.transport = transport

    def datagram_received(self, data, addr):
        """Called when datagram is received."""
        asyncio.create_task(self.server.handle_packet(data, addr))

    def error_received(self, exc):
        """Called when error is received."""
        logger.error(f"UDP error received: {exc}")


class DiscoveryProtocol(asyncio.DatagramProtocol):
    """Asyncio protocol for discovery broadcasts."""

    def __init__(self, server: UDPServer):
        """Initialize protocol."""
        self.server = server

    def connection_made(self, transport):
        """Called when connection is made."""
        self.server.discovery_transport = transport

    def datagram_received(self, data, addr):
        """Called when datagram is received."""
        # Create temporary client info for discovery
        client = ClientInfo(address=addr)
        asyncio.create_task(self.server._handle_discovery_packet(data, client))


# Convenience functions for global server instance
_global_server: Optional[UDPServer] = None


def get_udp_server(config: Optional[UDPServerConfig] = None) -> UDPServer:
    """Get the global UDP server instance."""
    global _global_server
    if _global_server is None:
        _global_server = UDPServer(config)
    return _global_server


async def start_udp_server(config: Optional[UDPServerConfig] = None):
    """Start the global UDP server."""
    server = get_udp_server(config)
    await server.start()
    return server


async def stop_udp_server():
    """Stop the global UDP server."""
    global _global_server
    if _global_server:
        await _global_server.stop()
        _global_server = None