"""
Unit tests for network communication protocols.

Tests UDP, MQTT, and WebSocket controllers with comprehensive
protocol validation and error handling.
"""

import pytest
import asyncio
import json
import struct
from unittest.mock import Mock, AsyncMock, patch, MagicMock, call
from typing import Dict, Any

from network import (
    UDPController,
    MQTTController,
    WebSocketServer,
)
from core.events.messages import EyeMessage, MessageType


# ============= UDP Controller Tests =============

class TestUDPController:
    """Test UDP network controller."""

    @pytest.mark.unit
    @pytest.mark.network
    def test_udp_controller_initialization(self, mock_udp_socket, event_bus):
        """Test UDP controller initialization."""
        with patch('socket.socket', return_value=mock_udp_socket):
            controller = UDPController(
                port=5005,
                buffer_size=4096,
                event_bus=event_bus
            )

            controller.start()
            mock_udp_socket.bind.assert_called_once_with(('', 5005))
            mock_udp_socket.setblocking.assert_called_once_with(False)
            assert controller.is_running()

    @pytest.mark.unit
    @pytest.mark.network
    def test_udp_message_reception(self, mock_udp_socket, event_bus):
        """Test UDP message reception and parsing."""
        message_data = json.dumps({
            "type": "animation",
            "data": {
                "animation": "blink",
                "duration": 0.2
            }
        }).encode('utf-8')

        mock_udp_socket.recvfrom.return_value = (message_data, ('192.168.1.100', 5005))

        with patch('socket.socket', return_value=mock_udp_socket):
            controller = UDPController(port=5005, event_bus=event_bus)
            controller.start()

            # Process incoming message
            controller.process_incoming()

            # Verify message was parsed and sent to event bus
            assert event_bus.message_count() > 0

    @pytest.mark.unit
    @pytest.mark.network
    def test_udp_message_sending(self, mock_udp_socket):
        """Test UDP message transmission."""
        with patch('socket.socket', return_value=mock_udp_socket):
            controller = UDPController(port=5005)
            controller.start()

            message = EyeMessage(
                type=MessageType.STATUS,
                data={"status": "ready"}
            )

            controller.send_message(message, ("192.168.1.100", 5005))

            # Verify message was sent
            mock_udp_socket.sendto.assert_called_once()
            sent_data = mock_udp_socket.sendto.call_args[0][0]
            assert b"status" in sent_data

    @pytest.mark.unit
    @pytest.mark.network
    def test_udp_binary_protocol(self, mock_udp_socket):
        """Test UDP binary protocol support."""
        # Binary message format: [header(4)] [type(1)] [length(2)] [data(...)]
        header = b'EYES'
        msg_type = struct.pack('B', 0x01)  # Animation message
        data = struct.pack('ff', 0.5, 0.3)  # x, y coordinates
        length = struct.pack('H', len(data))
        binary_message = header + msg_type + length + data

        mock_udp_socket.recvfrom.return_value = (binary_message, ('192.168.1.100', 5005))

        with patch('socket.socket', return_value=mock_udp_socket):
            controller = UDPController(port=5005, binary_mode=True)
            controller.start()

            message = controller.parse_binary_message(binary_message)
            assert message is not None
            assert message["type"] == 0x01

    @pytest.mark.unit
    @pytest.mark.network
    def test_udp_multicast_support(self, mock_udp_socket):
        """Test UDP multicast group support."""
        multicast_group = '224.1.1.1'

        with patch('socket.socket', return_value=mock_udp_socket):
            controller = UDPController(
                port=5005,
                multicast_group=multicast_group
            )
            controller.start()

            # Verify multicast setup
            mock_udp_socket.setsockopt.assert_called()

    @pytest.mark.unit
    @pytest.mark.network
    def test_udp_error_handling(self, mock_udp_socket, event_bus):
        """Test UDP error handling for malformed messages."""
        # Malformed JSON
        mock_udp_socket.recvfrom.return_value = (b'invalid json{', ('192.168.1.100', 5005))

        with patch('socket.socket', return_value=mock_udp_socket):
            controller = UDPController(port=5005, event_bus=event_bus)
            controller.start()

            # Should handle error gracefully
            controller.process_incoming()
            assert controller.is_running()  # Should continue running

    @pytest.mark.unit
    @pytest.mark.network
    def test_udp_buffer_overflow_protection(self, mock_udp_socket):
        """Test UDP buffer overflow protection."""
        large_message = b'x' * 65536  # Larger than typical buffer

        mock_udp_socket.recvfrom.return_value = (large_message, ('192.168.1.100', 5005))

        with patch('socket.socket', return_value=mock_udp_socket):
            controller = UDPController(port=5005, buffer_size=4096)
            controller.start()

            # Should handle large message safely
            controller.process_incoming()
            assert controller.is_running()


# ============= MQTT Controller Tests =============

class TestMQTTController:
    """Test MQTT network controller."""

    @pytest.mark.unit
    @pytest.mark.network
    def test_mqtt_controller_initialization(self, mock_mqtt_client, event_bus):
        """Test MQTT controller initialization."""
        with patch('paho.mqtt.client.Client', return_value=mock_mqtt_client):
            controller = MQTTController(
                broker="localhost",
                port=1883,
                topic="chatterpi/eyes",
                event_bus=event_bus
            )

            controller.connect()

            mock_mqtt_client.connect.assert_called_once_with("localhost", 1883, 60)
            mock_mqtt_client.subscribe.assert_called_once_with("chatterpi/eyes")
            mock_mqtt_client.loop_start.assert_called_once()

    @pytest.mark.unit
    @pytest.mark.network
    def test_mqtt_message_reception(self, mock_mqtt_client, event_bus):
        """Test MQTT message reception."""
        message_data = json.dumps({
            "type": "emotion",
            "data": {"emotion": "happy"}
        })

        with patch('paho.mqtt.client.Client', return_value=mock_mqtt_client):
            controller = MQTTController(
                broker="localhost",
                topic="chatterpi/eyes",
                event_bus=event_bus
            )
            controller.connect()

            # Simulate message reception
            msg = Mock()
            msg.payload = message_data.encode('utf-8')
            msg.topic = "chatterpi/eyes"

            controller.on_message(mock_mqtt_client, None, msg)

            # Verify message was processed
            assert event_bus.message_count() > 0

    @pytest.mark.unit
    @pytest.mark.network
    def test_mqtt_message_publishing(self, mock_mqtt_client):
        """Test MQTT message publishing."""
        with patch('paho.mqtt.client.Client', return_value=mock_mqtt_client):
            controller = MQTTController(
                broker="localhost",
                topic="chatterpi/eyes"
            )
            controller.connect()

            message = EyeMessage(
                type=MessageType.ANIMATION,
                data={"animation": "wink"}
            )

            controller.publish_message(message)

            mock_mqtt_client.publish.assert_called_once()
            topic, payload = mock_mqtt_client.publish.call_args[0]
            assert topic == "chatterpi/eyes"
            assert b"wink" in payload

    @pytest.mark.unit
    @pytest.mark.network
    def test_mqtt_qos_levels(self, mock_mqtt_client):
        """Test MQTT QoS level support."""
        with patch('paho.mqtt.client.Client', return_value=mock_mqtt_client):
            controller = MQTTController(
                broker="localhost",
                topic="chatterpi/eyes",
                qos=2  # Exactly once delivery
            )
            controller.connect()

            message = EyeMessage(type=MessageType.STATUS)
            controller.publish_message(message)

            # Verify QoS level was used
            call_args = mock_mqtt_client.publish.call_args
            assert call_args[1]['qos'] == 2

    @pytest.mark.unit
    @pytest.mark.network
    def test_mqtt_reconnection(self, mock_mqtt_client):
        """Test MQTT automatic reconnection."""
        with patch('paho.mqtt.client.Client', return_value=mock_mqtt_client):
            controller = MQTTController(
                broker="localhost",
                auto_reconnect=True
            )

            # Simulate disconnection
            controller.on_disconnect(mock_mqtt_client, None, 1)

            # Should attempt reconnection
            assert controller.reconnect_timer is not None

    @pytest.mark.unit
    @pytest.mark.network
    def test_mqtt_topic_wildcards(self, mock_mqtt_client, event_bus):
        """Test MQTT topic wildcard subscriptions."""
        with patch('paho.mqtt.client.Client', return_value=mock_mqtt_client):
            controller = MQTTController(
                broker="localhost",
                topic="chatterpi/+/eyes",  # Wildcard subscription
                event_bus=event_bus
            )
            controller.connect()

            # Test messages from different sources
            for device in ["robot1", "robot2"]:
                msg = Mock()
                msg.topic = f"chatterpi/{device}/eyes"
                msg.payload = b'{"type": "test"}'

                controller.on_message(mock_mqtt_client, None, msg)

            assert event_bus.message_count() == 2


# ============= WebSocket Server Tests =============

class TestWebSocketServer:
    """Test WebSocket server."""

    @pytest.mark.asyncio
    @pytest.mark.unit
    @pytest.mark.network
    async def test_websocket_server_initialization(self, async_event_bus):
        """Test WebSocket server initialization."""
        server = WebSocketServer(
            port=8765,
            event_bus=async_event_bus
        )

        # Mock the serve function
        with patch('websockets.serve', new_callable=AsyncMock) as mock_serve:
            await server.start()
            mock_serve.assert_called_once()
            assert server.is_running()

    @pytest.mark.asyncio
    @pytest.mark.unit
    @pytest.mark.network
    async def test_websocket_client_connection(self, mock_websocket, async_event_bus):
        """Test WebSocket client connection handling."""
        server = WebSocketServer(port=8765, event_bus=async_event_bus)

        # Simulate client connection
        await server.handle_client(mock_websocket, "/")

        assert mock_websocket in server.clients

    @pytest.mark.asyncio
    @pytest.mark.unit
    @pytest.mark.network
    async def test_websocket_message_reception(self, mock_websocket, async_event_bus):
        """Test WebSocket message reception."""
        server = WebSocketServer(port=8765, event_bus=async_event_bus)

        message = json.dumps({
            "type": "command",
            "data": {"action": "reset"}
        })

        mock_websocket.recv.return_value = message

        # Process message
        await server.process_message(mock_websocket, message)

        # Verify message was processed
        assert async_event_bus.message_count() > 0

    @pytest.mark.asyncio
    @pytest.mark.unit
    @pytest.mark.network
    async def test_websocket_broadcasting(self, async_event_bus):
        """Test WebSocket message broadcasting to all clients."""
        server = WebSocketServer(port=8765, event_bus=async_event_bus)

        # Create mock clients
        clients = [AsyncMock() for _ in range(3)]
        for client in clients:
            server.clients.add(client)

        message = EyeMessage(
            type=MessageType.STATUS,
            data={"status": "active"}
        )

        await server.broadcast(message)

        # Verify all clients received message
        for client in clients:
            client.send.assert_called_once()

    @pytest.mark.asyncio
    @pytest.mark.unit
    @pytest.mark.network
    async def test_websocket_client_disconnection(self, mock_websocket, async_event_bus):
        """Test WebSocket client disconnection handling."""
        server = WebSocketServer(port=8765, event_bus=async_event_bus)

        # Add client
        server.clients.add(mock_websocket)

        # Simulate disconnection
        mock_websocket.recv.side_effect = ConnectionClosed(None, None)

        await server.handle_client(mock_websocket, "/")

        # Client should be removed
        assert mock_websocket not in server.clients

    @pytest.mark.asyncio
    @pytest.mark.unit
    @pytest.mark.network
    async def test_websocket_ping_pong(self, mock_websocket, async_event_bus):
        """Test WebSocket ping/pong keepalive."""
        server = WebSocketServer(
            port=8765,
            event_bus=async_event_bus,
            ping_interval=1.0
        )

        server.clients.add(mock_websocket)

        # Run ping cycle
        await server.ping_clients()

        mock_websocket.ping.assert_called()

    @pytest.mark.asyncio
    @pytest.mark.unit
    @pytest.mark.network
    async def test_websocket_binary_frames(self, mock_websocket, async_event_bus):
        """Test WebSocket binary frame support."""
        server = WebSocketServer(port=8765, event_bus=async_event_bus)

        # Binary message
        binary_data = struct.pack('BBff', 0x01, 0x02, 0.5, 0.7)
        mock_websocket.recv.return_value = binary_data

        await server.process_binary_message(mock_websocket, binary_data)

        # Should handle binary data
        assert server.stats["binary_messages"] > 0


# ============= Protocol Validation Tests =============

class TestProtocolValidation:
    """Test network protocol validation."""

    @pytest.mark.unit
    def test_message_schema_validation(self):
        """Test message schema validation."""
        from network.protocol import MessageValidator

        validator = MessageValidator()

        # Valid message
        valid_msg = {
            "type": "animation",
            "data": {"animation": "blink"},
            "timestamp": 1234567890
        }
        assert validator.validate(valid_msg) == True

        # Invalid message (missing type)
        invalid_msg = {
            "data": {"animation": "blink"}
        }
        assert validator.validate(invalid_msg) == False

    @pytest.mark.unit
    def test_protocol_version_negotiation(self):
        """Test protocol version negotiation."""
        from network.protocol import ProtocolNegotiator

        negotiator = ProtocolNegotiator(supported_versions=["1.0", "1.1", "2.0"])

        # Compatible version
        client_version = "1.1"
        agreed_version = negotiator.negotiate(client_version)
        assert agreed_version == "1.1"

        # Incompatible version
        client_version = "3.0"
        agreed_version = negotiator.negotiate(client_version)
        assert agreed_version is None

    @pytest.mark.unit
    def test_message_compression(self):
        """Test message compression for large payloads."""
        from network.protocol import MessageCompressor

        compressor = MessageCompressor()

        large_data = {"data": "x" * 10000}  # Large payload
        compressed = compressor.compress(large_data)
        decompressed = compressor.decompress(compressed)

        assert decompressed == large_data
        assert len(compressed) < len(json.dumps(large_data))


# ============= Network Performance Tests =============

class TestNetworkPerformance:
    """Test network performance and throughput."""

    @pytest.mark.performance
    @pytest.mark.network
    def test_udp_throughput(self, mock_udp_socket, benchmark_timer):
        """Benchmark UDP message throughput."""
        with patch('socket.socket', return_value=mock_udp_socket):
            controller = UDPController(port=5005)
            controller.start()

            message = EyeMessage(type=MessageType.ANIMATION)

            benchmark_timer.start()
            for _ in range(1000):
                controller.send_message(message, ("localhost", 5005))
            elapsed = benchmark_timer.stop()

            messages_per_second = 1000 / elapsed
            assert messages_per_second > 1000  # Should handle 1000+ msg/sec

    @pytest.mark.asyncio
    @pytest.mark.performance
    @pytest.mark.network
    async def test_websocket_throughput(self, benchmark_timer):
        """Benchmark WebSocket message throughput."""
        server = WebSocketServer(port=8765)

        # Mock clients
        clients = [AsyncMock() for _ in range(10)]
        for client in clients:
            server.clients.add(client)

        message = EyeMessage(type=MessageType.STATUS)

        benchmark_timer.start()
        for _ in range(100):
            await server.broadcast(message)
        elapsed = benchmark_timer.stop()

        broadcasts_per_second = 100 / elapsed
        assert broadcasts_per_second > 100  # Should handle 100+ broadcasts/sec

    @pytest.mark.performance
    @pytest.mark.network
    def test_mqtt_latency(self, mock_mqtt_client, benchmark_timer):
        """Test MQTT message latency."""
        with patch('paho.mqtt.client.Client', return_value=mock_mqtt_client):
            controller = MQTTController(broker="localhost")
            controller.connect()

            # Measure round-trip time
            benchmark_timer.start()
            message = EyeMessage(type=MessageType.STATUS)
            controller.publish_message(message)
            # Simulate received response
            controller.on_message(mock_mqtt_client, None, Mock())
            latency = benchmark_timer.stop()

            assert latency < 0.1  # Should be under 100ms


# ============= Network Error Recovery Tests =============

class TestNetworkErrorRecovery:
    """Test network error recovery mechanisms."""

    @pytest.mark.unit
    @pytest.mark.network
    def test_udp_socket_recovery(self, mock_udp_socket):
        """Test UDP socket recovery after errors."""
        mock_udp_socket.recvfrom.side_effect = OSError("Network error")

        with patch('socket.socket', return_value=mock_udp_socket):
            controller = UDPController(port=5005, auto_recover=True)
            controller.start()

            # Should handle error and attempt recovery
            controller.process_incoming()
            assert controller.recovery_attempts > 0

    @pytest.mark.unit
    @pytest.mark.network
    def test_mqtt_connection_retry(self, mock_mqtt_client):
        """Test MQTT connection retry logic."""
        mock_mqtt_client.connect.side_effect = [
            ConnectionError("Failed"),
            ConnectionError("Failed"),
            None  # Success on third attempt
        ]

        with patch('paho.mqtt.client.Client', return_value=mock_mqtt_client):
            controller = MQTTController(
                broker="localhost",
                max_retries=3,
                retry_delay=0.1
            )

            controller.connect_with_retry()
            assert mock_mqtt_client.connect.call_count == 3

    @pytest.mark.asyncio
    @pytest.mark.unit
    @pytest.mark.network
    async def test_websocket_reconnection(self, mock_websocket):
        """Test WebSocket client reconnection."""
        server = WebSocketServer(port=8765)

        # Simulate connection drop
        mock_websocket.recv.side_effect = ConnectionError("Connection lost")

        await server.handle_client(mock_websocket, "/")

        # Client should be removed and ready for reconnection
        assert mock_websocket not in server.clients


# ============= Memory Tests =============

class TestNetworkMemory:
    """Test for memory leaks in network operations."""

    @pytest.mark.unit
    @pytest.mark.slow
    @pytest.mark.network
    def test_udp_memory_leak(self, mock_udp_socket, memory_tracker):
        """Test for memory leaks in UDP operations."""
        memory_tracker.start()

        with patch('socket.socket', return_value=mock_udp_socket):
            for _ in range(1000):
                controller = UDPController(port=5005)
                controller.start()
                controller.send_message(EyeMessage(type=MessageType.STATUS), ("localhost", 5005))
                controller.stop()

        memory_tracker.checkpoint()
        diff = memory_tracker.get_diff()

        if diff:
            top_stats = diff[:5]
            for stat in top_stats:
                assert stat.size_diff < 1024 * 1024  # Less than 1MB growth


# Exception for WebSocket testing
class ConnectionClosed(Exception):
    """Mock WebSocket connection closed exception."""
    def __init__(self, code, reason):
        self.code = code
        self.reason = reason