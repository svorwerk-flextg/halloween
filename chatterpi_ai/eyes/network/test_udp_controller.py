"""
Test script for UDP Controller functionality.

This script demonstrates:
- Server startup and configuration
- Different packet formats (JSON, MessagePack, legacy binary)
- Rate limiting and security features
- Event bus integration
- Statistics tracking
"""

import asyncio
import json
import socket
import struct
import time
from datetime import timedelta

try:
    import msgpack
    HAS_MSGPACK = True
except ImportError:
    HAS_MSGPACK = False
    print("Warning: msgpack not installed. Install with: pip install msgpack")

from udp_controller import (
    UDPServer,
    UDPServerConfig,
    CommandLevel,
    get_udp_server
)
from ..core.events.bus import get_event_bus
from ..core.events.handlers import FunctionEventHandler


class UDPTestClient:
    """Test client for sending UDP packets."""

    def __init__(self, host='127.0.0.1', port=5005):
        """Initialize test client."""
        self.host = host
        self.port = port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send_json(self, data):
        """Send JSON packet."""
        packet = json.dumps(data).encode('utf-8')
        self.sock.sendto(packet, (self.host, self.port))

    def send_msgpack(self, data):
        """Send MessagePack packet."""
        if HAS_MSGPACK:
            packet = msgpack.packb(data)
            self.sock.sendto(packet, (self.host, self.port))
        else:
            print("MessagePack not available")

    def send_legacy_eye_position(self, x, y):
        """Send legacy eye position packet."""
        # Convert from -1..1 to 0..255
        x_byte = int((x + 1) * 127.5)
        y_byte = int((y + 1) * 127.5)
        packet = struct.pack('BBB', 0x20, x_byte, y_byte)
        self.sock.sendto(packet, (self.host, self.port))

    def send_legacy_lid_position(self, position, eye='left'):
        """Send legacy lid position packet."""
        cmd = 0x30 if eye == 'left' else 0x31
        pos_byte = int(position * 255)
        packet = struct.pack('BB', cmd, pos_byte)
        self.sock.sendto(packet, (self.host, self.port))

    def send_legacy_blink(self, eye='both', action='start'):
        """Send legacy blink command."""
        cmd_map = {
            ('left', 'start'): 0x40,
            ('left', 'end'): 0x41,
            ('right', 'start'): 0x42,
            ('right', 'end'): 0x43,
            ('both', 'start'): 0x44,
            ('both', 'end'): 0x45,
        }
        cmd = cmd_map.get((eye, action), 0x44)
        packet = struct.pack('B', cmd)
        self.sock.sendto(packet, (self.host, self.port))

    def send_discovery(self):
        """Send discovery broadcast."""
        packet = b'CHTRDISC'
        # Enable broadcast
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.sock.sendto(packet, ('255.255.255.255', 5006))

    def send_heartbeat(self):
        """Send heartbeat packet."""
        packet = b'\xFF\x00\x00\x00\x00'
        self.sock.sendto(packet, (self.host, self.port))

    def close(self):
        """Close the client socket."""
        self.sock.close()


async def test_basic_functionality():
    """Test basic UDP server functionality."""
    print("\n=== Testing Basic Functionality ===")

    # Create server config
    config = UDPServerConfig(
        host='127.0.0.1',
        port=5005,
        enable_stats=True,
        rate_limit_per_second=10.0,  # Low rate for testing
        rate_limit_burst=20
    )

    # Get event bus
    event_bus = get_event_bus()
    await event_bus.start()

    # Subscribe to events
    received_events = []

    async def event_handler(event):
        received_events.append(event)
        print(f"Event received: {event.event_type} - {event.data}")

    event_bus.subscribe(event_handler, "udp_command")
    event_bus.subscribe(event_handler, "gaze_update")
    event_bus.subscribe(event_handler, "emotion_change")

    # Start server
    server = UDPServer(config)
    await server.start()

    # Create test client
    client = UDPTestClient()

    print("\n1. Testing JSON packets...")
    # Test JSON eye position
    client.send_json({
        'command': 'eye_position',
        'x': 0.5,
        'y': -0.3
    })
    await asyncio.sleep(0.1)

    # Test JSON with backward compatible format
    client.send_json({
        'x': 0.2,
        'y': 0.4,
        'lid_upper': 0.8,
        'lid_lower': 0.1
    })
    await asyncio.sleep(0.1)

    print("\n2. Testing legacy binary packets...")
    # Test legacy eye position
    client.send_legacy_eye_position(-0.5, 0.7)
    await asyncio.sleep(0.1)

    # Test legacy lid position
    client.send_legacy_lid_position(0.6, 'left')
    client.send_legacy_lid_position(0.7, 'right')
    await asyncio.sleep(0.1)

    # Test legacy blink
    client.send_legacy_blink('both', 'start')
    await asyncio.sleep(0.2)
    client.send_legacy_blink('both', 'end')
    await asyncio.sleep(0.1)

    print("\n3. Testing extended commands...")
    # Test emotion command
    client.send_json({
        'command': 'set_emotion',
        'emotion': 'happy',
        'intensity': 0.8
    })
    await asyncio.sleep(0.1)

    # Test animation command
    client.send_json({
        'command': 'play_animation',
        'animation': 'wink_left',
        'action': 'play'
    })
    await asyncio.sleep(0.1)

    print("\n4. Testing batch commands...")
    # Send multiple commands in one packet
    client.send_json([
        {'command': 'eye_position', 'x': 0.0, 'y': 0.0},
        {'command': 'set_emotion', 'emotion': 'surprised', 'intensity': 1.0},
        {'command': 'blink', 'eye': 'left', 'duration_ms': 150}
    ])
    await asyncio.sleep(0.2)

    # Print statistics
    stats = server.get_statistics()
    if stats:
        print(f"\n=== Server Statistics ===")
        print(f"Packets received: {stats.packets_received}")
        print(f"Packets processed: {stats.packets_processed}")
        print(f"Packets dropped: {stats.packets_dropped}")
        print(f"Average latency: {stats.average_latency_ms:.2f}ms")
        print(f"Active clients: {stats.active_clients}")
        print(f"Protocol breakdown: {dict(stats.protocol_counts)}")
        print(f"Top commands: {dict(list(stats.command_counts.items())[:5])}")

    print(f"\n=== Events Received: {len(received_events)} ===")

    # Cleanup
    client.close()
    await server.stop()
    await event_bus.stop()


async def test_rate_limiting():
    """Test rate limiting functionality."""
    print("\n=== Testing Rate Limiting ===")

    # Create server with strict rate limiting
    config = UDPServerConfig(
        host='127.0.0.1',
        port=5005,
        enable_stats=True,
        rate_limit_per_second=5.0,  # Only 5 packets per second
        rate_limit_burst=10
    )

    event_bus = get_event_bus()
    await event_bus.start()

    server = UDPServer(config)
    await server.start()

    client = UDPTestClient()

    print("Sending 20 packets rapidly (rate limit: 5/sec)...")
    for i in range(20):
        client.send_json({'command': 'eye_position', 'x': i * 0.1, 'y': 0})

    await asyncio.sleep(1)

    stats = server.get_statistics()
    if stats:
        print(f"Packets received: {stats.packets_received}")
        print(f"Packets processed: {stats.packets_processed}")
        print(f"Packets dropped: {stats.packets_dropped} (due to rate limiting)")

    client.close()
    await server.stop()
    await event_bus.stop()


async def test_discovery():
    """Test discovery protocol."""
    print("\n=== Testing Discovery Protocol ===")

    config = UDPServerConfig(
        host='0.0.0.0',  # Listen on all interfaces for broadcast
        port=5005,
        enable_discovery=True,
        discovery_port=5006
    )

    event_bus = get_event_bus()
    await event_bus.start()

    server = UDPServer(config)
    await server.start()

    # Create client and send discovery
    client = UDPTestClient()

    print("Sending discovery broadcast...")
    client.send_discovery()

    await asyncio.sleep(1)

    print("Discovery test complete")

    client.close()
    await server.stop()
    await event_bus.stop()


async def test_security_features():
    """Test security features."""
    print("\n=== Testing Security Features ===")

    # Create server with whitelist enabled
    config = UDPServerConfig(
        host='127.0.0.1',
        port=5005,
        enable_stats=True,
        enable_whitelist=True,
        whitelist_networks=['127.0.0.0/8'],  # Only localhost
        default_auth_level=CommandLevel.BASIC  # Restrict commands
    )

    event_bus = get_event_bus()
    await event_bus.start()

    server = UDPServer(config)
    await server.start()

    client = UDPTestClient()

    print("1. Testing allowed command (BASIC level)...")
    client.send_json({'command': 'eye_position', 'x': 0, 'y': 0})
    await asyncio.sleep(0.1)

    print("2. Testing restricted command (CONFIG level)...")
    client.send_json({
        'command': 'set_config',
        'key': 'test_key',
        'value': 'test_value'
    })
    await asyncio.sleep(0.1)

    stats = server.get_statistics()
    if stats:
        print(f"\nPackets processed: {stats.packets_processed}")
        print(f"Commands executed: {dict(stats.command_counts)}")

    client.close()
    await server.stop()
    await event_bus.stop()


async def test_msgpack_protocol():
    """Test MessagePack protocol support."""
    if not HAS_MSGPACK:
        print("\n=== Skipping MessagePack Test (not installed) ===")
        return

    print("\n=== Testing MessagePack Protocol ===")

    config = UDPServerConfig(
        host='127.0.0.1',
        port=5005,
        enable_stats=True,
        enable_msgpack=True
    )

    event_bus = get_event_bus()
    await event_bus.start()

    server = UDPServer(config)
    await server.start()

    client = UDPTestClient()

    print("Sending MessagePack packets...")
    # Single command
    client.send_msgpack({
        'command': 'eye_position',
        'x': 0.3,
        'y': -0.2
    })
    await asyncio.sleep(0.1)

    # Batch commands
    client.send_msgpack([
        {'command': 'set_emotion', 'emotion': 'neutral'},
        {'command': 'blink', 'eye': 'both'}
    ])
    await asyncio.sleep(0.1)

    stats = server.get_statistics()
    if stats and stats.protocol_counts:
        print(f"Protocol usage: {dict(stats.protocol_counts)}")

    client.close()
    await server.stop()
    await event_bus.stop()


async def main():
    """Run all tests."""
    print("=" * 50)
    print("UDP Controller Test Suite")
    print("=" * 50)

    # Run tests
    await test_basic_functionality()
    await test_rate_limiting()
    await test_discovery()
    await test_security_features()
    await test_msgpack_protocol()

    print("\n" + "=" * 50)
    print("All tests completed!")
    print("=" * 50)


if __name__ == "__main__":
    # Run tests
    asyncio.run(main())