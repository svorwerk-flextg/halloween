"""
MQTT controller for ChatterPi Eyes system.

Provides production-ready MQTT client with:
- Auto-reconnection with exponential backoff
- QoS level support (0, 1, 2)
- Topic subscription management
- Message publishing with retry
- Last will and testament
- TLS/SSL support
- Event bus integration
- Compression support
- Telemetry and metrics
"""

from __future__ import annotations
import asyncio
import json
import logging
import ssl
import time
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple, Union
from weakref import WeakSet

import asyncio_mqtt as aiomqtt
from asyncio_mqtt import Client, MqttError, Will

from ..core.events import EventBus, EventMessage, EventFactory, EventPriority
from ..config.eyes_config import NetworkConfig, EyesConfig


logger = logging.getLogger(__name__)


# ==================== Constants ====================

# Default topic structure
DEFAULT_TOPICS = {
    'control': 'chatterpi/eyes/control',      # Eye position/movement commands
    'emotion': 'chatterpi/eyes/emotion',      # Emotion state changes
    'animation': 'chatterpi/eyes/animation',  # Animation triggers
    'status': 'chatterpi/eyes/status',        # System status
    'telemetry': 'chatterpi/eyes/telemetry',  # Performance metrics
    'config': 'chatterpi/eyes/config',        # Configuration updates

    # Legacy compatibility topics
    'play': 'chatterpi/play',                 # Trigger animations
    'mouth': 'chatterpi/mouth',               # Jaw control (adapt for eyes)
    'system_status': 'chatterpi/status',      # System-wide status
}

# Message compression threshold (bytes)
COMPRESSION_THRESHOLD = 1024

# Reconnection parameters
MIN_RECONNECT_DELAY = 1.0  # seconds
MAX_RECONNECT_DELAY = 60.0  # seconds
RECONNECT_FACTOR = 2.0


# ==================== Enums ====================

class ConnectionState(Enum):
    """MQTT connection states."""
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    RECONNECTING = "reconnecting"
    ERROR = "error"


class MessageType(Enum):
    """MQTT message types."""
    CONTROL = "control"
    EMOTION = "emotion"
    ANIMATION = "animation"
    STATUS = "status"
    TELEMETRY = "telemetry"
    CONFIG = "config"
    CUSTOM = "custom"


# ==================== Data Classes ====================

@dataclass
class MQTTConfig:
    """MQTT client configuration."""

    # Connection settings
    broker_host: str = "localhost"
    broker_port: int = 1883
    client_id: Optional[str] = None
    clean_session: bool = True
    protocol: int = aiomqtt.ProtocolVersion.V5

    # Authentication
    username: Optional[str] = None
    password: Optional[str] = None

    # TLS/SSL settings
    use_tls: bool = False
    tls_ca_certs: Optional[str] = None
    tls_certfile: Optional[str] = None
    tls_keyfile: Optional[str] = None
    tls_insecure: bool = False
    tls_version: Optional[ssl.TLSVersion] = None

    # QoS and reliability
    default_qos: int = 1
    max_inflight_messages: int = 20
    message_retry_set: bool = True

    # Topic configuration
    topic_prefix: str = "chatterpi/eyes"
    subscribe_topics: List[str] = field(default_factory=lambda: [
        "chatterpi/eyes/+",
        "chatterpi/play",
        "chatterpi/mouth",
        "chatterpi/status"
    ])

    # Last Will and Testament
    enable_lwt: bool = True
    lwt_topic: Optional[str] = None
    lwt_message: str = '{"status": "offline", "reason": "disconnected"}'
    lwt_qos: int = 1
    lwt_retain: bool = True

    # Performance settings
    enable_compression: bool = True
    compression_level: int = 6  # zlib compression level (1-9)
    keepalive: int = 60
    reconnect_on_failure: bool = True
    max_reconnect_attempts: int = -1  # -1 for unlimited

    # Metrics and debugging
    enable_metrics: bool = True
    metrics_interval: float = 60.0
    debug_mode: bool = False

    @classmethod
    def from_network_config(cls, config: NetworkConfig) -> MQTTConfig:
        """Create MQTT config from network configuration."""
        return cls(
            broker_host=config.mqtt_broker,
            broker_port=config.mqtt_port,
            username=config.mqtt_username,
            password=config.mqtt_password,
            default_qos=config.mqtt_qos,
            topic_prefix=config.mqtt_topic_prefix,
            keepalive=60,
            reconnect_on_failure=True
        )


@dataclass
class MQTTStatistics:
    """MQTT client statistics."""

    # Connection metrics
    connect_count: int = 0
    disconnect_count: int = 0
    reconnect_count: int = 0
    current_state: ConnectionState = ConnectionState.DISCONNECTED
    last_connect_time: Optional[datetime] = None
    last_disconnect_time: Optional[datetime] = None
    total_uptime: timedelta = timedelta()

    # Message metrics
    messages_sent: int = 0
    messages_received: int = 0
    bytes_sent: int = 0
    bytes_received: int = 0
    messages_compressed: int = 0
    compression_ratio: float = 0.0

    # Error metrics
    send_errors: int = 0
    receive_errors: int = 0
    connection_errors: int = 0

    # Performance metrics
    average_latency_ms: float = 0.0
    min_latency_ms: float = float('inf')
    max_latency_ms: float = 0.0
    messages_per_second: float = 0.0

    # Timing
    start_time: float = field(default_factory=time.perf_counter)
    last_reset_time: float = field(default_factory=time.perf_counter)

    def calculate_rates(self):
        """Calculate current rates."""
        elapsed = time.perf_counter() - self.last_reset_time
        if elapsed > 0:
            self.messages_per_second = self.messages_received / elapsed

        if self.bytes_sent > 0 and self.messages_compressed > 0:
            self.compression_ratio = 1.0 - (self.bytes_sent / self.messages_sent)


@dataclass
class MQTTMessage:
    """Wrapper for MQTT messages."""

    topic: str
    payload: Union[str, bytes, Dict[str, Any]]
    qos: int = 1
    retain: bool = False
    message_type: MessageType = MessageType.CUSTOM
    timestamp: datetime = field(default_factory=datetime.now)
    compressed: bool = False

    def to_bytes(self) -> bytes:
        """Convert payload to bytes."""
        if isinstance(self.payload, bytes):
            return self.payload
        elif isinstance(self.payload, str):
            return self.payload.encode('utf-8')
        else:
            # Assume dict/list - convert to JSON
            return json.dumps(self.payload).encode('utf-8')

    def to_json(self) -> Dict[str, Any]:
        """Convert to JSON representation."""
        if isinstance(self.payload, dict):
            return self.payload
        elif isinstance(self.payload, str):
            try:
                return json.loads(self.payload)
            except json.JSONDecodeError:
                return {"data": self.payload}
        else:
            return {"data": str(self.payload)}


# ==================== MQTT Controller ====================

class MQTTController:
    """
    Production-ready MQTT controller with event bus integration.

    Features:
    - Automatic reconnection with exponential backoff
    - Message compression for large payloads
    - QoS level support
    - Topic pattern matching and discovery
    - Bidirectional event bus bridge
    - Comprehensive metrics and telemetry
    """

    def __init__(
        self,
        config: Optional[MQTTConfig] = None,
        event_bus: Optional[EventBus] = None
    ):
        """
        Initialize MQTT controller.

        Args:
            config: MQTT configuration
            event_bus: Event bus for integration
        """
        self.config = config or MQTTConfig()
        self.event_bus = event_bus

        # State management
        self._client: Optional[Client] = None
        self._state = ConnectionState.DISCONNECTED
        self._running = False
        self._reconnect_task: Optional[asyncio.Task] = None
        self._message_task: Optional[asyncio.Task] = None
        self._metrics_task: Optional[asyncio.Task] = None

        # Subscriptions and handlers
        self._subscriptions: Set[str] = set()
        self._topic_handlers: Dict[str, List[Callable]] = {}
        self._message_queue: asyncio.Queue = asyncio.Queue()

        # Statistics
        self.stats = MQTTStatistics()

        # Connection tracking
        self._reconnect_delay = MIN_RECONNECT_DELAY
        self._reconnect_attempts = 0

        # Setup logging
        self._setup_logging()

    def _setup_logging(self):
        """Configure logging for MQTT operations."""
        if self.config.debug_mode:
            logger.setLevel(logging.DEBUG)
        else:
            logger.setLevel(logging.INFO)

    # ==================== Connection Management ====================

    async def connect(self) -> bool:
        """
        Connect to MQTT broker.

        Returns:
            True if connection successful
        """
        if self._state == ConnectionState.CONNECTED:
            logger.warning("Already connected to MQTT broker")
            return True

        try:
            self._state = ConnectionState.CONNECTING
            logger.info(f"Connecting to MQTT broker at {self.config.broker_host}:{self.config.broker_port}")

            # Create client with configuration
            self._client = await self._create_client()

            # Connect to broker
            await self._client.__aenter__()

            # Update state
            self._state = ConnectionState.CONNECTED
            self.stats.connect_count += 1
            self.stats.last_connect_time = datetime.now()
            self.stats.current_state = ConnectionState.CONNECTED

            # Reset reconnection parameters
            self._reconnect_delay = MIN_RECONNECT_DELAY
            self._reconnect_attempts = 0

            # Subscribe to configured topics
            await self._subscribe_to_topics()

            # Publish online status
            await self._publish_status("online")

            # Start message processing
            self._running = True
            self._message_task = asyncio.create_task(self._process_messages())

            # Start metrics if enabled
            if self.config.enable_metrics:
                self._metrics_task = asyncio.create_task(self._publish_metrics())

            logger.info("Successfully connected to MQTT broker")

            # Emit connection event
            if self.event_bus:
                await self.event_bus.publish(
                    EventFactory.network_event(
                        event_type="mqtt_connected",
                        data={"broker": self.config.broker_host}
                    )
                )

            return True

        except Exception as e:
            logger.error(f"Failed to connect to MQTT broker: {e}")
            self._state = ConnectionState.ERROR
            self.stats.connection_errors += 1

            # Trigger reconnection if enabled
            if self.config.reconnect_on_failure:
                asyncio.create_task(self._reconnect())

            return False

    async def disconnect(self):
        """Disconnect from MQTT broker."""
        if self._state != ConnectionState.CONNECTED:
            logger.warning("Not connected to MQTT broker")
            return

        try:
            self._running = False
            self._state = ConnectionState.DISCONNECTED

            # Cancel tasks
            if self._message_task:
                self._message_task.cancel()
            if self._metrics_task:
                self._metrics_task.cancel()
            if self._reconnect_task:
                self._reconnect_task.cancel()

            # Publish offline status
            await self._publish_status("offline")

            # Disconnect client
            if self._client:
                await self._client.__aexit__(None, None, None)
                self._client = None

            # Update statistics
            self.stats.disconnect_count += 1
            self.stats.last_disconnect_time = datetime.now()
            self.stats.current_state = ConnectionState.DISCONNECTED

            logger.info("Disconnected from MQTT broker")

            # Emit disconnection event
            if self.event_bus:
                await self.event_bus.publish(
                    EventFactory.network_event(
                        event_type="mqtt_disconnected",
                        data={"broker": self.config.broker_host}
                    )
                )

        except Exception as e:
            logger.error(f"Error during disconnection: {e}")

    async def _create_client(self) -> Client:
        """
        Create MQTT client with configuration.

        Returns:
            Configured MQTT client
        """
        # Setup TLS if enabled
        tls_context = None
        if self.config.use_tls:
            tls_context = self._create_tls_context()

        # Setup Last Will and Testament
        will = None
        if self.config.enable_lwt:
            will = Will(
                topic=self.config.lwt_topic or f"{self.config.topic_prefix}/status",
                payload=self.config.lwt_message.encode('utf-8'),
                qos=self.config.lwt_qos,
                retain=self.config.lwt_retain
            )

        # Create client
        client = Client(
            hostname=self.config.broker_host,
            port=self.config.broker_port,
            client_id=self.config.client_id,
            username=self.config.username,
            password=self.config.password,
            keepalive=self.config.keepalive,
            tls_context=tls_context,
            will=will,
            clean_start=self.config.clean_session,
            protocol=self.config.protocol,
            max_concurrent_outgoing_calls=self.config.max_inflight_messages
        )

        return client

    def _create_tls_context(self) -> ssl.SSLContext:
        """
        Create TLS/SSL context for secure connection.

        Returns:
            Configured SSL context
        """
        # Create SSL context
        if self.config.tls_version:
            context = ssl.SSLContext(self.config.tls_version)
        else:
            context = ssl.create_default_context()

        # Configure certificate verification
        if self.config.tls_insecure:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE

        # Load CA certificates
        if self.config.tls_ca_certs:
            context.load_verify_locations(cafile=self.config.tls_ca_certs)

        # Load client certificates
        if self.config.tls_certfile and self.config.tls_keyfile:
            context.load_cert_chain(
                certfile=self.config.tls_certfile,
                keyfile=self.config.tls_keyfile
            )

        return context

    async def _reconnect(self):
        """Handle automatic reconnection with exponential backoff."""
        if self._reconnect_task:
            return  # Already reconnecting

        self._state = ConnectionState.RECONNECTING
        self._reconnect_task = asyncio.current_task()

        while self._running and self._state != ConnectionState.CONNECTED:
            if self.config.max_reconnect_attempts > 0:
                if self._reconnect_attempts >= self.config.max_reconnect_attempts:
                    logger.error("Max reconnection attempts reached")
                    self._state = ConnectionState.ERROR
                    break

            self._reconnect_attempts += 1
            self.stats.reconnect_count += 1

            logger.info(f"Reconnection attempt {self._reconnect_attempts} in {self._reconnect_delay}s")
            await asyncio.sleep(self._reconnect_delay)

            # Try to reconnect
            if await self.connect():
                logger.info("Reconnection successful")
                break

            # Exponential backoff
            self._reconnect_delay = min(
                self._reconnect_delay * RECONNECT_FACTOR,
                MAX_RECONNECT_DELAY
            )

        self._reconnect_task = None

    # ==================== Message Handling ====================

    async def publish(
        self,
        topic: str,
        payload: Union[str, bytes, Dict[str, Any]],
        qos: Optional[int] = None,
        retain: bool = False,
        compress: Optional[bool] = None
    ) -> bool:
        """
        Publish message to MQTT broker.

        Args:
            topic: Topic to publish to
            payload: Message payload
            qos: Quality of Service level (0, 1, 2)
            retain: Retain message on broker
            compress: Enable compression (auto if None)

        Returns:
            True if published successfully
        """
        if self._state != ConnectionState.CONNECTED:
            logger.warning("Cannot publish - not connected to broker")
            return False

        try:
            # Create message wrapper
            message = MQTTMessage(
                topic=topic,
                payload=payload,
                qos=qos or self.config.default_qos,
                retain=retain,
                message_type=self._determine_message_type(topic)
            )

            # Convert payload to bytes
            data = message.to_bytes()

            # Compress if needed
            if compress is None:
                compress = self.config.enable_compression and len(data) > COMPRESSION_THRESHOLD

            if compress:
                compressed_data = zlib.compress(data, self.config.compression_level)
                if len(compressed_data) < len(data):
                    data = compressed_data
                    message.compressed = True
                    self.stats.messages_compressed += 1

                    # Add compression header
                    topic = f"{topic}/compressed"

            # Publish message
            await self._client.publish(
                topic=topic,
                payload=data,
                qos=message.qos,
                retain=message.retain
            )

            # Update statistics
            self.stats.messages_sent += 1
            self.stats.bytes_sent += len(data)

            logger.debug(f"Published message to {topic} (QoS={message.qos}, size={len(data)})")

            return True

        except Exception as e:
            logger.error(f"Failed to publish message: {e}")
            self.stats.send_errors += 1
            return False

    async def subscribe(
        self,
        topic: str,
        handler: Optional[Callable] = None,
        qos: Optional[int] = None
    ):
        """
        Subscribe to MQTT topic.

        Args:
            topic: Topic pattern to subscribe to
            handler: Optional message handler
            qos: Quality of Service level
        """
        if topic not in self._subscriptions:
            self._subscriptions.add(topic)

            if handler:
                if topic not in self._topic_handlers:
                    self._topic_handlers[topic] = []
                self._topic_handlers[topic].append(handler)

            if self._state == ConnectionState.CONNECTED:
                await self._client.subscribe(
                    topic=topic,
                    qos=qos or self.config.default_qos
                )
                logger.info(f"Subscribed to topic: {topic}")

    async def unsubscribe(self, topic: str):
        """
        Unsubscribe from MQTT topic.

        Args:
            topic: Topic to unsubscribe from
        """
        if topic in self._subscriptions:
            self._subscriptions.remove(topic)

            if topic in self._topic_handlers:
                del self._topic_handlers[topic]

            if self._state == ConnectionState.CONNECTED:
                await self._client.unsubscribe(topic)
                logger.info(f"Unsubscribed from topic: {topic}")

    async def _subscribe_to_topics(self):
        """Subscribe to all configured topics."""
        for topic in self.config.subscribe_topics:
            await self.subscribe(topic)

    async def _process_messages(self):
        """Process incoming MQTT messages."""
        try:
            async with self._client.messages() as messages:
                async for message in messages:
                    asyncio.create_task(self._handle_message(message))

        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Error processing messages: {e}")
            if self.config.reconnect_on_failure:
                asyncio.create_task(self._reconnect())

    async def _handle_message(self, message):
        """
        Handle incoming MQTT message.

        Args:
            message: MQTT message
        """
        try:
            # Update statistics
            self.stats.messages_received += 1
            self.stats.bytes_received += len(message.payload)

            # Decompress if needed
            topic = str(message.topic)
            payload = message.payload

            if topic.endswith("/compressed"):
                topic = topic[:-11]  # Remove "/compressed"
                payload = zlib.decompress(payload)

            # Parse payload
            try:
                data = json.loads(payload.decode('utf-8'))
            except (json.JSONDecodeError, UnicodeDecodeError):
                data = payload

            # Create message wrapper
            mqtt_message = MQTTMessage(
                topic=topic,
                payload=data,
                qos=message.qos,
                retain=message.retain,
                message_type=self._determine_message_type(topic)
            )

            logger.debug(f"Received message on {topic}")

            # Call topic handlers
            for pattern, handlers in self._topic_handlers.items():
                if self._topic_matches(topic, pattern):
                    for handler in handlers:
                        asyncio.create_task(handler(mqtt_message))

            # Bridge to event bus
            if self.event_bus:
                await self._bridge_to_event_bus(mqtt_message)

        except Exception as e:
            logger.error(f"Error handling message: {e}")
            self.stats.receive_errors += 1

    def _topic_matches(self, topic: str, pattern: str) -> bool:
        """
        Check if topic matches pattern with wildcards.

        Args:
            topic: Actual topic
            pattern: Pattern with wildcards (+, #)

        Returns:
            True if matches
        """
        # Split topics into parts
        topic_parts = topic.split('/')
        pattern_parts = pattern.split('/')

        # Check each part
        for i, pattern_part in enumerate(pattern_parts):
            if pattern_part == '#':
                return True  # Multi-level wildcard matches everything after

            if i >= len(topic_parts):
                return False  # Pattern is longer than topic

            if pattern_part != '+' and pattern_part != topic_parts[i]:
                return False  # Not a wildcard and doesn't match

        # Check if all parts matched
        return len(topic_parts) == len(pattern_parts)

    def _determine_message_type(self, topic: str) -> MessageType:
        """
        Determine message type from topic.

        Args:
            topic: MQTT topic

        Returns:
            Message type
        """
        if '/control' in topic:
            return MessageType.CONTROL
        elif '/emotion' in topic:
            return MessageType.EMOTION
        elif '/animation' in topic:
            return MessageType.ANIMATION
        elif '/status' in topic:
            return MessageType.STATUS
        elif '/telemetry' in topic:
            return MessageType.TELEMETRY
        elif '/config' in topic:
            return MessageType.CONFIG
        else:
            return MessageType.CUSTOM

    # ==================== Event Bus Integration ====================

    async def _bridge_to_event_bus(self, message: MQTTMessage):
        """
        Bridge MQTT message to event bus.

        Args:
            message: MQTT message to bridge
        """
        if not self.event_bus:
            return

        # Map message type to event
        event_type = f"mqtt_{message.message_type.value}"

        # Create event
        event = EventFactory.network_event(
            event_type=event_type,
            data={
                "topic": message.topic,
                "payload": message.to_json(),
                "qos": message.qos,
                "retain": message.retain,
                "timestamp": message.timestamp.isoformat()
            },
            priority=EventPriority.NORMAL
        )

        # Publish to event bus
        await self.event_bus.publish(event)

    async def bridge_from_event_bus(self, event: EventMessage):
        """
        Bridge event bus message to MQTT.

        Args:
            event: Event to bridge to MQTT
        """
        # Determine topic based on event type
        topic = self._event_to_topic(event)
        if not topic:
            return

        # Publish to MQTT
        await self.publish(
            topic=topic,
            payload=event.data,
            qos=self.config.default_qos
        )

    def _event_to_topic(self, event: EventMessage) -> Optional[str]:
        """
        Map event to MQTT topic.

        Args:
            event: Event message

        Returns:
            MQTT topic or None
        """
        event_type = event.data.get("event_type", "")

        # Map event types to topics
        mapping = {
            "eye_position": f"{self.config.topic_prefix}/control",
            "emotion_change": f"{self.config.topic_prefix}/emotion",
            "animation_trigger": f"{self.config.topic_prefix}/animation",
            "system_status": f"{self.config.topic_prefix}/status",
            "performance_metrics": f"{self.config.topic_prefix}/telemetry",
            "config_update": f"{self.config.topic_prefix}/config"
        }

        return mapping.get(event_type)

    # ==================== Status and Metrics ====================

    async def _publish_status(self, status: str):
        """
        Publish system status.

        Args:
            status: Status string (online, offline, etc.)
        """
        status_data = {
            "status": status,
            "timestamp": datetime.now().isoformat(),
            "client_id": self.config.client_id,
            "version": "1.0.0"
        }

        await self.publish(
            topic=f"{self.config.topic_prefix}/status",
            payload=status_data,
            retain=True
        )

    async def _publish_metrics(self):
        """Periodically publish telemetry metrics."""
        while self._running:
            try:
                await asyncio.sleep(self.config.metrics_interval)

                # Calculate rates
                self.stats.calculate_rates()

                # Prepare metrics
                metrics = {
                    "timestamp": datetime.now().isoformat(),
                    "connection": {
                        "state": self.stats.current_state.value,
                        "uptime": str(self.stats.total_uptime),
                        "reconnects": self.stats.reconnect_count
                    },
                    "messages": {
                        "sent": self.stats.messages_sent,
                        "received": self.stats.messages_received,
                        "errors": self.stats.send_errors + self.stats.receive_errors,
                        "rate": self.stats.messages_per_second
                    },
                    "performance": {
                        "bytes_sent": self.stats.bytes_sent,
                        "bytes_received": self.stats.bytes_received,
                        "compression_ratio": self.stats.compression_ratio,
                        "latency_ms": self.stats.average_latency_ms
                    }
                }

                # Publish metrics
                await self.publish(
                    topic=f"{self.config.topic_prefix}/telemetry",
                    payload=metrics,
                    retain=False
                )

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error publishing metrics: {e}")

    def get_statistics(self) -> Dict[str, Any]:
        """
        Get current statistics.

        Returns:
            Statistics dictionary
        """
        self.stats.calculate_rates()

        return {
            "state": self.stats.current_state.value,
            "connections": {
                "total": self.stats.connect_count,
                "disconnects": self.stats.disconnect_count,
                "reconnects": self.stats.reconnect_count,
                "errors": self.stats.connection_errors
            },
            "messages": {
                "sent": self.stats.messages_sent,
                "received": self.stats.messages_received,
                "compressed": self.stats.messages_compressed,
                "errors": {
                    "send": self.stats.send_errors,
                    "receive": self.stats.receive_errors
                }
            },
            "data": {
                "bytes_sent": self.stats.bytes_sent,
                "bytes_received": self.stats.bytes_received,
                "compression_ratio": f"{self.stats.compression_ratio:.2%}"
            },
            "performance": {
                "messages_per_second": self.stats.messages_per_second,
                "latency": {
                    "avg_ms": self.stats.average_latency_ms,
                    "min_ms": self.stats.min_latency_ms,
                    "max_ms": self.stats.max_latency_ms
                }
            }
        }

    # ==================== Lifecycle Management ====================

    async def start(self):
        """Start MQTT controller."""
        logger.info("Starting MQTT controller")
        self._running = True
        await self.connect()

    async def stop(self):
        """Stop MQTT controller."""
        logger.info("Stopping MQTT controller")
        self._running = False
        await self.disconnect()

    async def __aenter__(self):
        """Async context manager entry."""
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        await self.stop()


# ==================== Factory Functions ====================

async def create_mqtt_controller(
    config: Optional[Union[MQTTConfig, NetworkConfig, EyesConfig]] = None,
    event_bus: Optional[EventBus] = None
) -> MQTTController:
    """
    Create and initialize MQTT controller.

    Args:
        config: Configuration (MQTTConfig, NetworkConfig, or EyesConfig)
        event_bus: Optional event bus for integration

    Returns:
        Initialized MQTT controller
    """
    # Handle different config types
    if isinstance(config, NetworkConfig):
        mqtt_config = MQTTConfig.from_network_config(config)
    elif isinstance(config, EyesConfig):
        mqtt_config = MQTTConfig.from_network_config(config.network)
    elif isinstance(config, MQTTConfig):
        mqtt_config = config
    else:
        mqtt_config = MQTTConfig()

    # Create controller
    controller = MQTTController(mqtt_config, event_bus)

    return controller


# ==================== Example Usage ====================

async def example_usage():
    """Example usage of MQTT controller."""

    # Load configuration
    from ..config.eyes_config import load_config
    config = load_config()

    # Create event bus
    from ..core.events import EventBus, EventBusConfig
    event_bus = EventBus(EventBusConfig())

    # Create MQTT controller
    mqtt = await create_mqtt_controller(config, event_bus)

    # Define message handler
    async def handle_control_message(message: MQTTMessage):
        print(f"Received control message: {message.payload}")

    # Subscribe to topics
    await mqtt.subscribe("chatterpi/eyes/control", handle_control_message)

    # Start controller
    async with mqtt:
        # Publish messages
        await mqtt.publish(
            "chatterpi/eyes/emotion",
            {"emotion": "happy", "intensity": 0.8}
        )

        # Run for a while
        await asyncio.sleep(60)

        # Get statistics
        stats = mqtt.get_statistics()
        print(f"Statistics: {stats}")


if __name__ == "__main__":
    # Run example
    asyncio.run(example_usage())