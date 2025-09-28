#!/usr/bin/env python3
"""
MQTT client example for ChatterPi Eyes system.

Demonstrates:
- Connecting to MQTT broker
- Publishing control commands
- Subscribing to status updates
- Handling different message types
- Event bus integration
- Telemetry monitoring
"""

import asyncio
import json
import logging
import signal
import sys
from datetime import datetime
from typing import Optional

from mqtt_controller import (
    MQTTController,
    MQTTConfig,
    MQTTMessage,
    ConnectionState,
    MessageType,
    create_mqtt_controller
)


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class ChatterPiMQTTClient:
    """
    Example MQTT client for ChatterPi Eyes system.

    Provides high-level interface for controlling eyes via MQTT.
    """

    def __init__(self, config: Optional[MQTTConfig] = None):
        """
        Initialize MQTT client.

        Args:
            config: Optional MQTT configuration
        """
        self.config = config or self._create_default_config()
        self.controller: Optional[MQTTController] = None
        self._running = False

    def _create_default_config(self) -> MQTTConfig:
        """Create default configuration."""
        return MQTTConfig(
            broker_host="localhost",
            broker_port=1883,
            client_id="chatterpi_eyes_client",
            topic_prefix="chatterpi/eyes",
            enable_compression=True,
            enable_metrics=True,
            debug_mode=False
        )

    async def connect(self) -> bool:
        """
        Connect to MQTT broker.

        Returns:
            True if connected successfully
        """
        try:
            # Create controller
            self.controller = await create_mqtt_controller(self.config)

            # Setup message handlers
            await self._setup_subscriptions()

            # Connect to broker
            success = await self.controller.connect()

            if success:
                logger.info("Connected to MQTT broker")
                self._running = True

                # Send initial status
                await self.send_status("online", {"client": "example"})

            return success

        except Exception as e:
            logger.error(f"Failed to connect: {e}")
            return False

    async def disconnect(self):
        """Disconnect from MQTT broker."""
        if self.controller:
            self._running = False

            # Send offline status
            await self.send_status("offline", {"client": "example"})

            # Disconnect
            await self.controller.disconnect()
            logger.info("Disconnected from MQTT broker")

    async def _setup_subscriptions(self):
        """Setup topic subscriptions."""
        if not self.controller:
            return

        # Subscribe to all eyes topics
        await self.controller.subscribe(
            "chatterpi/eyes/+",
            self._handle_eyes_message
        )

        # Subscribe to legacy topics for compatibility
        await self.controller.subscribe(
            "chatterpi/play",
            self._handle_play_message
        )

        await self.controller.subscribe(
            "chatterpi/mouth",
            self._handle_mouth_message
        )

        await self.controller.subscribe(
            "chatterpi/status",
            self._handle_status_message
        )

    # ==================== Message Handlers ====================

    async def _handle_eyes_message(self, message: MQTTMessage):
        """Handle eyes-specific messages."""
        logger.info(f"Eyes message on {message.topic}: {message.payload}")

        # Route based on topic suffix
        topic_parts = message.topic.split('/')
        if len(topic_parts) >= 3:
            message_type = topic_parts[2]

            if message_type == "control":
                await self._handle_control(message)
            elif message_type == "emotion":
                await self._handle_emotion(message)
            elif message_type == "animation":
                await self._handle_animation(message)
            elif message_type == "telemetry":
                await self._handle_telemetry(message)

    async def _handle_control(self, message: MQTTMessage):
        """Handle control commands."""
        data = message.to_json()
        logger.info(f"Control command: {data}")

        # Example: Handle eye position command
        if "position" in data:
            x = data["position"].get("x", 0)
            y = data["position"].get("y", 0)
            logger.info(f"Moving eyes to position ({x}, {y})")

    async def _handle_emotion(self, message: MQTTMessage):
        """Handle emotion changes."""
        data = message.to_json()
        logger.info(f"Emotion change: {data}")

        emotion = data.get("emotion", "neutral")
        intensity = data.get("intensity", 0.5)
        logger.info(f"Setting emotion: {emotion} (intensity: {intensity})")

    async def _handle_animation(self, message: MQTTMessage):
        """Handle animation triggers."""
        data = message.to_json()
        logger.info(f"Animation trigger: {data}")

        animation = data.get("animation", "blink")
        duration = data.get("duration", 1.0)
        logger.info(f"Playing animation: {animation} for {duration}s")

    async def _handle_telemetry(self, message: MQTTMessage):
        """Handle telemetry data."""
        data = message.to_json()
        logger.debug(f"Telemetry: {data}")

        # Log performance metrics
        if "performance" in data:
            latency = data["performance"].get("latency_ms", 0)
            if latency > 100:
                logger.warning(f"High latency detected: {latency}ms")

    async def _handle_play_message(self, message: MQTTMessage):
        """Handle legacy play commands."""
        logger.info(f"Legacy play command: {message.payload}")

        # Convert to animation command
        await self.trigger_animation("play", {"source": "legacy"})

    async def _handle_mouth_message(self, message: MQTTMessage):
        """Handle legacy mouth/jaw commands."""
        logger.info(f"Legacy mouth command: {message.payload}")

        # Adapt for eyes (e.g., sync with speech)
        data = message.to_json()
        if "position" in data:
            # Map jaw position to eye expression
            await self.set_emotion("speaking", intensity=data["position"] / 100)

    async def _handle_status_message(self, message: MQTTMessage):
        """Handle system status messages."""
        data = message.to_json()
        logger.info(f"System status: {data}")

    # ==================== Control Methods ====================

    async def move_eyes(self, x: float, y: float, speed: float = 1.0):
        """
        Move eyes to position.

        Args:
            x: X coordinate (-100 to 100)
            y: Y coordinate (-100 to 100)
            speed: Movement speed multiplier
        """
        await self.controller.publish(
            "chatterpi/eyes/control",
            {
                "command": "move",
                "position": {"x": x, "y": y},
                "speed": speed,
                "timestamp": datetime.now().isoformat()
            }
        )

    async def set_emotion(self, emotion: str, intensity: float = 0.5):
        """
        Set emotional expression.

        Args:
            emotion: Emotion name (happy, sad, angry, etc.)
            intensity: Emotion intensity (0.0 to 1.0)
        """
        await self.controller.publish(
            "chatterpi/eyes/emotion",
            {
                "emotion": emotion,
                "intensity": max(0.0, min(1.0, intensity)),
                "timestamp": datetime.now().isoformat()
            }
        )

    async def trigger_animation(self, animation: str, params: dict = None):
        """
        Trigger eye animation.

        Args:
            animation: Animation name
            params: Animation parameters
        """
        await self.controller.publish(
            "chatterpi/eyes/animation",
            {
                "animation": animation,
                "params": params or {},
                "timestamp": datetime.now().isoformat()
            }
        )

    async def send_status(self, status: str, data: dict = None):
        """
        Send system status.

        Args:
            status: Status string
            data: Additional status data
        """
        await self.controller.publish(
            "chatterpi/eyes/status",
            {
                "status": status,
                "data": data or {},
                "timestamp": datetime.now().isoformat()
            },
            retain=True
        )

    async def send_config(self, config: dict):
        """
        Send configuration update.

        Args:
            config: Configuration parameters
        """
        await self.controller.publish(
            "chatterpi/eyes/config",
            {
                "config": config,
                "timestamp": datetime.now().isoformat()
            }
        )

    # ==================== Demo Functions ====================

    async def demo_eye_movements(self):
        """Demonstrate eye movement patterns."""
        logger.info("Starting eye movement demo...")

        # Look around in a pattern
        positions = [
            (0, 0),      # Center
            (50, 0),     # Right
            (50, 50),    # Top-right
            (0, 50),     # Top
            (-50, 50),   # Top-left
            (-50, 0),    # Left
            (-50, -50),  # Bottom-left
            (0, -50),    # Bottom
            (50, -50),   # Bottom-right
            (0, 0)       # Back to center
        ]

        for x, y in positions:
            logger.info(f"Looking at ({x}, {y})")
            await self.move_eyes(x, y, speed=2.0)
            await asyncio.sleep(1)

    async def demo_emotions(self):
        """Demonstrate emotional expressions."""
        logger.info("Starting emotion demo...")

        emotions = [
            ("neutral", 0.5),
            ("happy", 0.8),
            ("sad", 0.6),
            ("angry", 0.7),
            ("surprised", 0.9),
            ("sleepy", 0.4),
            ("neutral", 0.5)
        ]

        for emotion, intensity in emotions:
            logger.info(f"Expressing: {emotion} (intensity: {intensity})")
            await self.set_emotion(emotion, intensity)
            await asyncio.sleep(2)

    async def demo_animations(self):
        """Demonstrate animations."""
        logger.info("Starting animation demo...")

        animations = [
            ("blink", {}),
            ("wink_left", {}),
            ("wink_right", {}),
            ("roll_eyes", {"speed": 1.5}),
            ("look_around", {"duration": 3}),
            ("sleep", {"duration": 2}),
            ("wake_up", {})
        ]

        for animation, params in animations:
            logger.info(f"Playing animation: {animation}")
            await self.trigger_animation(animation, params)
            await asyncio.sleep(3)

    async def run_demo(self):
        """Run full demonstration."""
        logger.info("Starting ChatterPi MQTT demo")

        # Run demos
        await self.demo_eye_movements()
        await asyncio.sleep(2)

        await self.demo_emotions()
        await asyncio.sleep(2)

        await self.demo_animations()

        logger.info("Demo complete!")

    async def monitor_telemetry(self):
        """Monitor and display telemetry."""
        while self._running:
            if self.controller:
                stats = self.controller.get_statistics()

                logger.info(f"MQTT Statistics:")
                logger.info(f"  State: {stats['state']}")
                logger.info(f"  Messages sent: {stats['messages']['sent']}")
                logger.info(f"  Messages received: {stats['messages']['received']}")
                logger.info(f"  Data sent: {stats['data']['bytes_sent']} bytes")
                logger.info(f"  Data received: {stats['data']['bytes_received']} bytes")

            await asyncio.sleep(30)


async def main():
    """Main entry point."""
    # Parse command line arguments
    if len(sys.argv) > 1:
        broker_host = sys.argv[1]
    else:
        broker_host = "localhost"

    # Create configuration
    config = MQTTConfig(
        broker_host=broker_host,
        broker_port=1883,
        client_id="chatterpi_demo_client",
        enable_metrics=True,
        debug_mode=True
    )

    # Create client
    client = ChatterPiMQTTClient(config)

    # Setup signal handlers
    def signal_handler(sig, frame):
        logger.info("Interrupt received, shutting down...")
        asyncio.create_task(client.disconnect())
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    try:
        # Connect to broker
        if await client.connect():
            # Start telemetry monitoring
            telemetry_task = asyncio.create_task(client.monitor_telemetry())

            # Run demo
            await client.run_demo()

            # Keep running
            logger.info("Demo complete. Press Ctrl+C to exit.")
            await asyncio.sleep(3600)  # Run for an hour

            # Cancel telemetry
            telemetry_task.cancel()

        else:
            logger.error("Failed to connect to MQTT broker")

    except KeyboardInterrupt:
        logger.info("Shutting down...")

    finally:
        await client.disconnect()


if __name__ == "__main__":
    # Run the client
    asyncio.run(main())