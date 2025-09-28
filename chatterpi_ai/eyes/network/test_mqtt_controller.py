"""
Test suite for MQTT controller.

Tests MQTT client functionality including:
- Connection management
- Message publishing and subscribing
- Event bus integration
- Automatic reconnection
- Topic pattern matching
- Message compression
"""

import asyncio
import json
import pytest
import ssl
from unittest.mock import Mock, AsyncMock, MagicMock, patch
from datetime import datetime, timedelta

from mqtt_controller import (
    MQTTController,
    MQTTConfig,
    MQTTMessage,
    MQTTStatistics,
    ConnectionState,
    MessageType,
    create_mqtt_controller
)


@pytest.fixture
def mqtt_config():
    """Create test MQTT configuration."""
    return MQTTConfig(
        broker_host="localhost",
        broker_port=1883,
        client_id="test_client",
        username="test_user",
        password="test_pass",
        topic_prefix="test/eyes",
        enable_compression=True,
        enable_metrics=False,
        debug_mode=True
    )


@pytest.fixture
def event_bus():
    """Create mock event bus."""
    bus = AsyncMock()
    bus.publish = AsyncMock()
    return bus


@pytest.fixture
async def mqtt_controller(mqtt_config, event_bus):
    """Create MQTT controller for testing."""
    controller = MQTTController(mqtt_config, event_bus)
    yield controller
    if controller._state == ConnectionState.CONNECTED:
        await controller.disconnect()


class TestMQTTConfig:
    """Test MQTT configuration."""

    def test_default_config(self):
        """Test default configuration values."""
        config = MQTTConfig()

        assert config.broker_host == "localhost"
        assert config.broker_port == 1883
        assert config.default_qos == 1
        assert config.enable_lwt is True
        assert config.enable_compression is True
        assert config.reconnect_on_failure is True

    def test_from_network_config(self):
        """Test creating config from network configuration."""
        from ..config.eyes_config import NetworkConfig

        network_config = NetworkConfig(
            mqtt_broker="mqtt.example.com",
            mqtt_port=8883,
            mqtt_username="user",
            mqtt_password="pass",
            mqtt_qos=2
        )

        mqtt_config = MQTTConfig.from_network_config(network_config)

        assert mqtt_config.broker_host == "mqtt.example.com"
        assert mqtt_config.broker_port == 8883
        assert mqtt_config.username == "user"
        assert mqtt_config.password == "pass"
        assert mqtt_config.default_qos == 2


class TestMQTTMessage:
    """Test MQTT message wrapper."""

    def test_message_creation(self):
        """Test creating MQTT message."""
        message = MQTTMessage(
            topic="test/topic",
            payload={"data": "test"},
            qos=1,
            retain=True
        )

        assert message.topic == "test/topic"
        assert message.payload == {"data": "test"}
        assert message.qos == 1
        assert message.retain is True
        assert message.message_type == MessageType.CUSTOM

    def test_to_bytes_conversion(self):
        """Test converting message to bytes."""
        # Test dict payload
        message = MQTTMessage(
            topic="test",
            payload={"key": "value"}
        )
        data = message.to_bytes()
        assert json.loads(data) == {"key": "value"}

        # Test string payload
        message = MQTTMessage(
            topic="test",
            payload="test string"
        )
        assert message.to_bytes() == b"test string"

        # Test bytes payload
        message = MQTTMessage(
            topic="test",
            payload=b"test bytes"
        )
        assert message.to_bytes() == b"test bytes"

    def test_to_json_conversion(self):
        """Test converting message to JSON."""
        # Test dict payload
        message = MQTTMessage(
            topic="test",
            payload={"key": "value"}
        )
        assert message.to_json() == {"key": "value"}

        # Test JSON string payload
        message = MQTTMessage(
            topic="test",
            payload='{"key": "value"}'
        )
        assert message.to_json() == {"key": "value"}

        # Test non-JSON string
        message = MQTTMessage(
            topic="test",
            payload="plain text"
        )
        assert message.to_json() == {"data": "plain text"}


@pytest.mark.asyncio
class TestMQTTController:
    """Test MQTT controller functionality."""

    async def test_initialization(self, mqtt_controller):
        """Test controller initialization."""
        assert mqtt_controller._state == ConnectionState.DISCONNECTED
        assert mqtt_controller._client is None
        assert mqtt_controller._running is False
        assert len(mqtt_controller._subscriptions) == 0

    @patch('mqtt_controller.Client')
    async def test_connect_success(self, mock_client_class, mqtt_controller):
        """Test successful connection to broker."""
        # Setup mock client
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock()
        mock_client.subscribe = AsyncMock()
        mock_client.publish = AsyncMock()
        mock_client.messages = AsyncMock()
        mock_client_class.return_value = mock_client

        # Connect
        result = await mqtt_controller.connect()

        assert result is True
        assert mqtt_controller._state == ConnectionState.CONNECTED
        assert mqtt_controller.stats.connect_count == 1
        assert mqtt_controller.stats.current_state == ConnectionState.CONNECTED

    @patch('mqtt_controller.Client')
    async def test_connect_failure(self, mock_client_class, mqtt_controller):
        """Test connection failure handling."""
        # Setup mock to fail
        mock_client = AsyncMock()
        mock_client.__aenter__.side_effect = Exception("Connection failed")
        mock_client_class.return_value = mock_client

        # Try to connect
        result = await mqtt_controller.connect()

        assert result is False
        assert mqtt_controller._state == ConnectionState.ERROR
        assert mqtt_controller.stats.connection_errors == 1

    @patch('mqtt_controller.Client')
    async def test_disconnect(self, mock_client_class, mqtt_controller):
        """Test disconnection from broker."""
        # Setup and connect
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock()
        mock_client_class.return_value = mock_client

        await mqtt_controller.connect()

        # Disconnect
        await mqtt_controller.disconnect()

        assert mqtt_controller._state == ConnectionState.DISCONNECTED
        assert mqtt_controller._client is None
        assert mqtt_controller.stats.disconnect_count == 1

    def test_topic_matching(self, mqtt_controller):
        """Test MQTT topic pattern matching."""
        # Exact match
        assert mqtt_controller._topic_matches("test/topic", "test/topic") is True
        assert mqtt_controller._topic_matches("test/topic", "test/other") is False

        # Single-level wildcard (+)
        assert mqtt_controller._topic_matches("test/topic", "test/+") is True
        assert mqtt_controller._topic_matches("test/topic/sub", "test/+/sub") is True
        assert mqtt_controller._topic_matches("test/topic/sub", "test/+") is False

        # Multi-level wildcard (#)
        assert mqtt_controller._topic_matches("test/topic", "test/#") is True
        assert mqtt_controller._topic_matches("test/topic/sub", "test/#") is True
        assert mqtt_controller._topic_matches("other/topic", "test/#") is False

        # Combined wildcards
        assert mqtt_controller._topic_matches("test/any/sub", "test/+/#") is True
        assert mqtt_controller._topic_matches("test/any", "test/+/#") is True

    def test_message_type_determination(self, mqtt_controller):
        """Test determining message type from topic."""
        assert mqtt_controller._determine_message_type("eyes/control") == MessageType.CONTROL
        assert mqtt_controller._determine_message_type("eyes/emotion") == MessageType.EMOTION
        assert mqtt_controller._determine_message_type("eyes/animation") == MessageType.ANIMATION
        assert mqtt_controller._determine_message_type("eyes/status") == MessageType.STATUS
        assert mqtt_controller._determine_message_type("eyes/telemetry") == MessageType.TELEMETRY
        assert mqtt_controller._determine_message_type("eyes/config") == MessageType.CONFIG
        assert mqtt_controller._determine_message_type("eyes/custom") == MessageType.CUSTOM

    @patch('mqtt_controller.Client')
    async def test_publish_message(self, mock_client_class, mqtt_controller):
        """Test publishing MQTT message."""
        # Setup connected client
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.publish = AsyncMock()
        mock_client_class.return_value = mock_client

        await mqtt_controller.connect()

        # Publish message
        result = await mqtt_controller.publish(
            topic="test/topic",
            payload={"data": "test"},
            qos=2,
            retain=True
        )

        assert result is True
        assert mqtt_controller.stats.messages_sent == 1
        mock_client.publish.assert_called_once()

    @patch('mqtt_controller.Client')
    async def test_message_compression(self, mock_client_class, mqtt_controller):
        """Test message compression for large payloads."""
        # Setup connected client
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.publish = AsyncMock()
        mock_client_class.return_value = mock_client

        await mqtt_controller.connect()

        # Create large payload
        large_payload = {"data": "x" * 2000}

        # Publish with compression
        await mqtt_controller.publish(
            topic="test/topic",
            payload=large_payload,
            compress=True
        )

        # Verify compression was used
        assert mqtt_controller.stats.messages_compressed == 1
        call_args = mock_client.publish.call_args
        assert "/compressed" in call_args.kwargs["topic"]

    @patch('mqtt_controller.Client')
    async def test_subscribe_unsubscribe(self, mock_client_class, mqtt_controller):
        """Test topic subscription and unsubscription."""
        # Setup connected client
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.subscribe = AsyncMock()
        mock_client.unsubscribe = AsyncMock()
        mock_client_class.return_value = mock_client

        await mqtt_controller.connect()

        # Subscribe
        handler = AsyncMock()
        await mqtt_controller.subscribe("test/topic", handler)

        assert "test/topic" in mqtt_controller._subscriptions
        assert handler in mqtt_controller._topic_handlers["test/topic"]
        mock_client.subscribe.assert_called_once()

        # Unsubscribe
        await mqtt_controller.unsubscribe("test/topic")

        assert "test/topic" not in mqtt_controller._subscriptions
        assert "test/topic" not in mqtt_controller._topic_handlers
        mock_client.unsubscribe.assert_called_once()

    async def test_event_bus_bridge(self, mqtt_controller, event_bus):
        """Test bridging messages to event bus."""
        # Create test message
        message = MQTTMessage(
            topic="eyes/control",
            payload={"action": "move", "x": 50, "y": 50},
            message_type=MessageType.CONTROL
        )

        # Bridge to event bus
        await mqtt_controller._bridge_to_event_bus(message)

        # Verify event was published
        event_bus.publish.assert_called_once()
        call_args = event_bus.publish.call_args[0][0]
        assert call_args.data["topic"] == "eyes/control"
        assert call_args.data["payload"]["action"] == "move"

    async def test_statistics(self, mqtt_controller):
        """Test statistics collection and calculation."""
        # Set some stats
        mqtt_controller.stats.messages_sent = 100
        mqtt_controller.stats.messages_received = 200
        mqtt_controller.stats.bytes_sent = 10000
        mqtt_controller.stats.bytes_received = 20000
        mqtt_controller.stats.connection_errors = 2

        # Get statistics
        stats = mqtt_controller.get_statistics()

        assert stats["state"] == "disconnected"
        assert stats["messages"]["sent"] == 100
        assert stats["messages"]["received"] == 200
        assert stats["data"]["bytes_sent"] == 10000
        assert stats["data"]["bytes_received"] == 20000


@pytest.mark.asyncio
class TestFactoryFunctions:
    """Test factory functions."""

    async def test_create_mqtt_controller_with_mqtt_config(self, mqtt_config, event_bus):
        """Test creating controller with MQTTConfig."""
        controller = await create_mqtt_controller(mqtt_config, event_bus)

        assert isinstance(controller, MQTTController)
        assert controller.config.broker_host == mqtt_config.broker_host
        assert controller.event_bus == event_bus

    async def test_create_mqtt_controller_with_network_config(self, event_bus):
        """Test creating controller with NetworkConfig."""
        from ..config.eyes_config import NetworkConfig

        network_config = NetworkConfig(
            mqtt_broker="mqtt.example.com",
            mqtt_port=8883
        )

        controller = await create_mqtt_controller(network_config, event_bus)

        assert isinstance(controller, MQTTController)
        assert controller.config.broker_host == "mqtt.example.com"
        assert controller.config.broker_port == 8883

    async def test_create_mqtt_controller_default(self):
        """Test creating controller with defaults."""
        controller = await create_mqtt_controller()

        assert isinstance(controller, MQTTController)
        assert controller.config.broker_host == "localhost"
        assert controller.config.broker_port == 1883
        assert controller.event_bus is None


@pytest.mark.integration
@pytest.mark.asyncio
class TestMQTTIntegration:
    """Integration tests with real MQTT broker (requires broker running)."""

    @pytest.mark.skip(reason="Requires MQTT broker")
    async def test_real_broker_connection(self):
        """Test connecting to real MQTT broker."""
        config = MQTTConfig(
            broker_host="test.mosquitto.org",
            broker_port=1883,
            client_id="chatterpi_test"
        )

        controller = MQTTController(config)

        # Connect
        result = await controller.connect()
        assert result is True
        assert controller._state == ConnectionState.CONNECTED

        # Publish and subscribe
        received = []

        async def handler(msg):
            received.append(msg)

        await controller.subscribe("chatterpi/test/#", handler)
        await controller.publish("chatterpi/test/message", {"test": "data"})

        # Wait for message
        await asyncio.sleep(1)

        # Disconnect
        await controller.disconnect()

        assert len(received) > 0


if __name__ == "__main__":
    # Run tests
    pytest.main([__file__, "-v"])