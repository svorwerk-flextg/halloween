"""
Network components for ChatterPi Eyes system.

This module provides network communication capabilities including:
- UDP server for control commands
- MQTT client for pub/sub messaging
- Discovery protocol for automatic client detection
- Multi-protocol support (JSON, MessagePack, legacy binary)
"""

from .udp_controller import (
    UDPServer,
    UDPServerConfig,
    UDPStatistics,
    PacketType,
    CommandLevel,
    get_udp_server,
    start_udp_server,
    stop_udp_server
)

from .mqtt_controller import (
    MQTTController,
    MQTTConfig,
    MQTTStatistics,
    MQTTMessage,
    ConnectionState,
    MessageType,
    create_mqtt_controller
)

__all__ = [
    # UDP components
    'UDPServer',
    'UDPServerConfig',
    'UDPStatistics',
    'PacketType',
    'CommandLevel',
    'get_udp_server',
    'start_udp_server',
    'stop_udp_server',

    # MQTT components
    'MQTTController',
    'MQTTConfig',
    'MQTTStatistics',
    'MQTTMessage',
    'ConnectionState',
    'MessageType',
    'create_mqtt_controller'
]