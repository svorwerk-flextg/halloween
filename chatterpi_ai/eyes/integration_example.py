#!/usr/bin/env python3
"""
Integration example for ChatterPi Eyes Event Bus with existing systems.

This example shows how to integrate the event bus with:
- UDP control system
- Eye animation system
- Emotion state management
- Display rendering
- Sensor monitoring
"""

import asyncio
import socket
import struct
import time
from typing import Optional, Dict, Any
import sys

# Add parent directory to path
sys.path.insert(0, '/Users/StephenVorwerk/ChatterPi')

from chatterpi_ai.eyes.core.events import (
    EventBus,
    EventBusConfig,
    EventCategory,
    EventPriority,
    get_event_bus,
    event_handler,
    EventHandler,
    UDPCommandEvent,
    EmotionChangeEvent,
    AnimationStateChangeEvent,
    GazeUpdateEvent,
    FrameReadyEvent,
    BlinkEvent,
    PerformanceMetricsEvent
)


class ChatterPiEyesController:
    """
    Main controller integrating the event bus with ChatterPi eyes systems.
    """

    def __init__(self):
        """Initialize the controller."""
        self.bus = get_event_bus(self._create_config())
        self.current_emotion = "neutral"
        self.current_animation = "idle"
        self.eye_position = {"x": 0.0, "y": 0.0}
        self.pupil_size = 0.5
        self.blink_state = {"left": False, "right": False}

        # UDP socket for receiving commands
        self.udp_socket = None
        self.udp_port = 12345

        # Performance tracking
        self.frame_count = 0
        self.last_metrics_time = time.perf_counter()

    def _create_config(self) -> EventBusConfig:
        """Create event bus configuration."""
        return EventBusConfig(
            max_queue_size=5000,
            enable_priority_queue=True,
            enable_history=True,
            max_history_size=1000,
            enable_metrics=True,
            metrics_interval=30.0,
            max_concurrent_handlers=20,
            handler_timeout=0.5,
            batch_size=10,
            batch_timeout=0.005,  # 5ms batching for 60Hz
            enable_throttling=True,
            max_events_per_second=2000.0
        )

    async def initialize(self):
        """Initialize all systems."""
        # Register event handlers
        self._register_handlers()

        # Start event bus
        await self.bus.start()

        # Initialize UDP listener
        self._setup_udp_listener()

        print("ChatterPi Eyes Controller initialized")

    def _register_handlers(self):
        """Register all event handlers."""
        # Control handlers
        self.bus.subscribe(self._handle_udp_command, event_type="udp_command")

        # Emotion handlers
        self.bus.subscribe(self._handle_emotion_change, event_type="emotion_change")

        # Animation handlers
        self.bus.subscribe(self._handle_animation_change, event_type="animation_state_change")

        # Tracking handlers
        self.bus.subscribe(self._handle_gaze_update, event_type="gaze_update")
        self.bus.subscribe(self._handle_blink, event_type="blink")

    def _setup_udp_listener(self):
        """Set up UDP socket for receiving commands."""
        self.udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp_socket.setblocking(False)
        self.udp_socket.bind(("0.0.0.0", self.udp_port))
        print(f"UDP listener started on port {self.udp_port}")

    async def _handle_udp_command(self, event: UDPCommandEvent):
        """Handle UDP commands."""
        command = event.data.get("command", "")
        params = event.data.get("params", {})

        print(f"Processing UDP command: {command}")

        # Map commands to events
        if command == "set_emotion":
            emotion = params.get("emotion", "neutral")
            intensity = params.get("intensity", 0.5)
            await self.bus.publish(
                EmotionChangeEvent(data={
                    "from_emotion": self.current_emotion,
                    "to_emotion": emotion,
                    "intensity": intensity
                })
            )

        elif command == "blink":
            eye = params.get("eye", "both")
            duration = params.get("duration", 100)
            await self.bus.publish(
                BlinkEvent(data={
                    "eye": eye,
                    "duration_ms": duration
                })
            )

        elif command == "look_at":
            x = params.get("x", 0.0)
            y = params.get("y", 0.0)
            await self.bus.publish(
                GazeUpdateEvent(data={
                    "left_eye_x": x,
                    "left_eye_y": y,
                    "right_eye_x": x,
                    "right_eye_y": y,
                    "convergence": 0.5
                })
            )

        elif command == "animate":
            animation = params.get("animation", "idle")
            await self.bus.publish(
                AnimationStateChangeEvent(data={
                    "from_state": self.current_animation,
                    "to_state": animation,
                    "animation_name": f"eye_{animation}"
                })
            )

    async def _handle_emotion_change(self, event: EmotionChangeEvent):
        """Handle emotion changes."""
        new_emotion = event.data["to_emotion"]
        intensity = event.data["intensity"]

        print(f"Emotion change: {self.current_emotion} -> {new_emotion} (intensity: {intensity})")

        # Update current emotion
        self.current_emotion = new_emotion

        # Trigger appropriate animations based on emotion
        animation_map = {
            "happy": "smile",
            "sad": "droop",
            "angry": "squint",
            "surprised": "wide",
            "neutral": "idle",
            "sleepy": "half_closed"
        }

        if new_emotion in animation_map:
            await self.bus.publish(
                AnimationStateChangeEvent(data={
                    "from_state": self.current_animation,
                    "to_state": animation_map[new_emotion],
                    "animation_name": f"eye_{animation_map[new_emotion]}",
                    "duration": 500  # ms
                })
            )

        # Adjust pupil size based on emotion
        pupil_sizes = {
            "happy": 0.6,
            "sad": 0.4,
            "angry": 0.3,
            "surprised": 0.8,
            "neutral": 0.5,
            "sleepy": 0.4
        }
        self.pupil_size = pupil_sizes.get(new_emotion, 0.5)

    async def _handle_animation_change(self, event: AnimationStateChangeEvent):
        """Handle animation state changes."""
        new_state = event.data["to_state"]
        print(f"Animation change: {self.current_animation} -> {new_state}")
        self.current_animation = new_state

        # Additional animation logic here
        # Could trigger blend events, update render state, etc.

    async def _handle_gaze_update(self, event: GazeUpdateEvent):
        """Handle gaze updates."""
        # Average left and right eye positions
        x = (event.data["left_eye_x"] + event.data["right_eye_x"]) / 2
        y = (event.data["left_eye_y"] + event.data["right_eye_y"]) / 2

        self.eye_position = {"x": x, "y": y}

        # Check for convergence (looking at something close)
        if event.data["convergence"] > 0.8:
            print(f"High convergence detected: focusing on near object")

    async def _handle_blink(self, event: BlinkEvent):
        """Handle blink events."""
        eye = event.data["eye"]
        duration = event.data["duration_ms"]

        print(f"Blink: {eye} for {duration}ms")

        # Update blink state
        if eye == "both":
            self.blink_state["left"] = True
            self.blink_state["right"] = True
        elif eye == "left":
            self.blink_state["left"] = True
        elif eye == "right":
            self.blink_state["right"] = True

        # Schedule blink end
        asyncio.create_task(self._end_blink(eye, duration / 1000.0))

    async def _end_blink(self, eye: str, duration: float):
        """End a blink after duration."""
        await asyncio.sleep(duration)

        if eye == "both":
            self.blink_state["left"] = False
            self.blink_state["right"] = False
        elif eye == "left":
            self.blink_state["left"] = False
        elif eye == "right":
            self.blink_state["right"] = False

    async def udp_listener_loop(self):
        """Main UDP listening loop."""
        while True:
            try:
                # Non-blocking receive
                try:
                    data, addr = self.udp_socket.recvfrom(1024)
                    await self._process_udp_data(data, addr)
                except BlockingIOError:
                    # No data available
                    pass

                await asyncio.sleep(0.001)  # 1ms polling

            except Exception as e:
                print(f"UDP listener error: {e}")
                await asyncio.sleep(0.1)

    async def _process_udp_data(self, data: bytes, addr: tuple):
        """Process received UDP data."""
        try:
            # Parse UDP packet (example format)
            # Format: command_byte, param_count, params...
            if len(data) < 2:
                return

            command_byte = data[0]
            param_count = data[1]

            # Map command bytes to commands
            command_map = {
                0x01: "set_emotion",
                0x02: "blink",
                0x03: "look_at",
                0x04: "animate",
                0x10: "auto_movement",
                0x11: "auto_blink",
                0x12: "auto_pupil"
            }

            command = command_map.get(command_byte, f"unknown_{command_byte:02x}")

            # Parse parameters based on command
            params = {}
            if command == "set_emotion" and len(data) >= 4:
                emotion_map = {0: "neutral", 1: "happy", 2: "sad", 3: "angry", 4: "surprised", 5: "sleepy"}
                params["emotion"] = emotion_map.get(data[2], "neutral")
                params["intensity"] = data[3] / 255.0

            elif command == "look_at" and len(data) >= 6:
                # Parse as signed bytes scaled to -1 to 1
                params["x"] = (struct.unpack('b', bytes([data[2]]))[0]) / 127.0
                params["y"] = (struct.unpack('b', bytes([data[3]]))[0]) / 127.0

            elif command == "blink" and len(data) >= 4:
                eye_map = {0: "both", 1: "left", 2: "right"}
                params["eye"] = eye_map.get(data[2], "both")
                params["duration"] = data[3] * 10  # Scale to ms

            # Publish UDP command event
            await self.bus.publish(
                UDPCommandEvent(
                    data={
                        "command": command,
                        "params": params,
                        "source_ip": addr[0],
                        "source_port": addr[1],
                        "raw_data": data.hex()
                    }
                )
            )

        except Exception as e:
            print(f"Error processing UDP data: {e}")

    async def render_loop(self):
        """Main rendering loop at 60 FPS."""
        target_fps = 60
        frame_time = 1.0 / target_fps

        while True:
            start = time.perf_counter()

            # Publish frame ready event
            await self.bus.publish(
                FrameReadyEvent(
                    data={
                        "frame_number": self.frame_count,
                        "timestamp_ns": time.perf_counter_ns(),
                        "eye_position": self.eye_position,
                        "pupil_size": self.pupil_size,
                        "blink_state": self.blink_state,
                        "current_emotion": self.current_emotion,
                        "current_animation": self.current_animation
                    }
                )
            )

            self.frame_count += 1

            # Publish performance metrics every second
            if self.frame_count % 60 == 0:
                await self._publish_performance_metrics()

            # Maintain frame rate
            elapsed = time.perf_counter() - start
            sleep_time = max(0, frame_time - elapsed)
            if sleep_time > 0:
                await asyncio.sleep(sleep_time)

    async def _publish_performance_metrics(self):
        """Publish performance metrics."""
        now = time.perf_counter()
        elapsed = now - self.last_metrics_time
        fps = 60.0 / elapsed if elapsed > 0 else 0

        metrics = self.bus.get_metrics()
        if metrics:
            await self.bus.publish(
                PerformanceMetricsEvent(
                    data={
                        "fps": fps,
                        "frame_time_ms": (elapsed / 60.0) * 1000,
                        "cpu_percent": 0.0,  # Would need psutil for real value
                        "memory_mb": 0.0,    # Would need psutil for real value
                        "event_queue_size": metrics.current_queue_size,
                        "event_latency_ms": metrics.average_latency_ms,
                        "events_per_second": metrics.events_per_second
                    }
                )
            )

        self.last_metrics_time = now

    async def auto_behavior_loop(self):
        """Autonomous behavior loop."""
        import random

        while True:
            # Random blinks
            if random.random() < 0.05:  # 5% chance per cycle
                await self.bus.publish(
                    BlinkEvent(data={
                        "eye": "both",
                        "duration_ms": random.randint(50, 150)
                    })
                )

            # Random small eye movements
            if random.random() < 0.1:  # 10% chance per cycle
                x = self.eye_position["x"] + random.uniform(-0.1, 0.1)
                y = self.eye_position["y"] + random.uniform(-0.1, 0.1)
                x = max(-1, min(1, x))  # Clamp
                y = max(-1, min(1, y))

                await self.bus.publish(
                    GazeUpdateEvent(data={
                        "left_eye_x": x,
                        "left_eye_y": y,
                        "right_eye_x": x,
                        "right_eye_y": y,
                        "convergence": 0.5
                    })
                )

            await asyncio.sleep(0.1)  # 10Hz update rate

    async def run(self):
        """Main run loop."""
        await self.initialize()

        # Create tasks
        tasks = [
            asyncio.create_task(self.udp_listener_loop()),
            asyncio.create_task(self.render_loop()),
            asyncio.create_task(self.auto_behavior_loop())
        ]

        print("ChatterPi Eyes running. Press Ctrl+C to stop.")

        try:
            await asyncio.gather(*tasks)
        except KeyboardInterrupt:
            print("\nShutting down...")
            for task in tasks:
                task.cancel()

        # Cleanup
        await self.bus.stop()
        if self.udp_socket:
            self.udp_socket.close()

        print("ChatterPi Eyes stopped.")


async def main():
    """Main entry point."""
    controller = ChatterPiEyesController()
    await controller.run()


if __name__ == "__main__":
    asyncio.run(main())