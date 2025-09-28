#!/usr/bin/env python3
"""
Test and demonstration of the ChatterPi Eyes Event Bus system.

This script demonstrates the event bus capabilities including:
- High-frequency event publishing (60+ Hz)
- Priority queue processing
- Event filtering and routing
- Performance metrics
- Integration with ChatterPi systems
"""

import asyncio
import time
import random
import signal
import sys
from datetime import datetime, timedelta

# Add parent directory to path for imports
sys.path.insert(0, '/Users/StephenVorwerk/ChatterPi')

from chatterpi_ai.eyes.core.events import (
    EventBus,
    EventBusConfig,
    EventCategory,
    EventPriority,
    EventFactory,
    FrameReadyEvent,
    VSyncEvent,
    AnimationStateChangeEvent,
    EmotionChangeEvent,
    GazeUpdateEvent,
    UDPCommandEvent,
    PerformanceMetricsEvent,
    TemperatureEvent,
    event_handler,
    EventHandler,
    ThrottledEventHandler,
    BatchEventHandler,
    get_event_bus
)


class DisplayHandler(EventHandler):
    """Handler for display events."""

    def __init__(self):
        super().__init__("DisplayHandler")
        self.frame_count = 0
        self.last_frame_time = time.perf_counter()
        self.fps_samples = []

    async def handle(self, event):
        """Handle display events."""
        if event.event_type == "frame_ready":
            self.frame_count += 1
            now = time.perf_counter()
            delta = now - self.last_frame_time
            if delta > 0:
                fps = 1.0 / delta
                self.fps_samples.append(fps)
                if len(self.fps_samples) > 60:
                    self.fps_samples.pop(0)
            self.last_frame_time = now

            if self.frame_count % 60 == 0:
                avg_fps = sum(self.fps_samples) / len(self.fps_samples) if self.fps_samples else 0
                print(f"[Display] Frame {self.frame_count}, Average FPS: {avg_fps:.1f}")


class EmotionHandler(EventHandler):
    """Handler for emotion events."""

    def __init__(self):
        super().__init__("EmotionHandler")

    async def handle(self, event):
        """Handle emotion changes."""
        if event.event_type == "emotion_change":
            print(f"[Emotion] Changed from {event.data['from_emotion']} to {event.data['to_emotion']} "
                  f"(intensity: {event.data['intensity']:.2f})")


class ControlHandler(EventHandler):
    """Handler for control commands."""

    def __init__(self):
        super().__init__("ControlHandler")

    async def handle(self, event):
        """Handle control commands."""
        if event.event_type == "udp_command":
            cmd = event.data.get('command', 'unknown')
            print(f"[Control] UDP command received: {cmd}")

            # Trigger emotion change based on command
            if cmd == "happy":
                await get_event_bus().publish(
                    EmotionChangeEvent(data={
                        "from_emotion": "neutral",
                        "to_emotion": "happy",
                        "intensity": 0.8
                    })
                )


class MetricsCollector(BatchEventHandler):
    """Batch handler for collecting metrics."""

    def __init__(self):
        super().__init__(batch_size=100, batch_timeout=1.0, name="MetricsCollector")
        self.event_counts = {}

    async def process_batch(self, events):
        """Process batch of events for metrics."""
        for event in events:
            key = f"{event.category.value}:{event.event_type}"
            self.event_counts[key] = self.event_counts.get(key, 0) + 1

        # Print summary
        print(f"\n[Metrics] Batch of {len(events)} events processed:")
        for key, count in sorted(self.event_counts.items()):
            if count > 0:
                print(f"  {key}: {count}")


@event_handler(categories=EventCategory.TRACKING, event_types="gaze_update")
async def gaze_tracker(event):
    """Function-based handler for gaze tracking."""
    if event.data.get('convergence', 0) > 0.8:
        print(f"[Tracking] High convergence detected: {event.data['convergence']:.2f}")


class ThrottledTemperatureHandler(ThrottledEventHandler):
    """Throttled handler for temperature events."""

    def __init__(self):
        super().__init__(
            max_events_per_second=1.0,  # Only process 1 temp event per second
            name="TemperatureHandler"
        )

    async def _handle_throttled(self, event):
        """Handle temperature event."""
        temp = event.data.get('temperature_c', 0)
        if temp > 70:
            print(f"[System] WARNING: High temperature: {temp:.1f}°C")
        elif temp > 60:
            print(f"[System] Temperature: {temp:.1f}°C")


async def simulate_display_loop(bus: EventBus, target_fps: float = 60):
    """Simulate display rendering at target FPS."""
    frame_number = 0
    frame_time = 1.0 / target_fps

    while True:
        start = time.perf_counter()

        # Publish frame ready event
        await bus.publish(
            FrameReadyEvent(
                data={
                    "frame_number": frame_number,
                    "timestamp_ns": time.perf_counter_ns()
                }
            )
        )

        # Simulate vsync every 60 frames
        if frame_number % 60 == 0:
            await bus.publish(VSyncEvent())

        frame_number += 1

        # Sleep to maintain target FPS
        elapsed = time.perf_counter() - start
        sleep_time = max(0, frame_time - elapsed)
        if sleep_time > 0:
            await asyncio.sleep(sleep_time)


async def simulate_animation_system(bus: EventBus):
    """Simulate animation state changes."""
    animations = ["idle", "blink", "look_left", "look_right", "surprise", "sleep"]
    current = "idle"

    while True:
        await asyncio.sleep(random.uniform(2, 5))

        # Pick new animation
        new = random.choice(animations)
        if new != current:
            await bus.publish(
                AnimationStateChangeEvent(
                    data={
                        "from_state": current,
                        "to_state": new,
                        "animation_name": f"eye_{new}"
                    }
                )
            )
            current = new


async def simulate_sensors(bus: EventBus):
    """Simulate sensor readings."""
    base_temp = 45.0

    while True:
        # Temperature with some variance
        temp = base_temp + random.uniform(-5, 10) + random.gauss(0, 2)
        await bus.publish(
            TemperatureEvent(
                data={
                    "temperature_c": temp,
                    "sensor_id": "cpu_temp"
                }
            )
        )

        # Gaze updates
        await bus.publish(
            GazeUpdateEvent(
                data={
                    "left_eye_x": random.uniform(-1, 1),
                    "left_eye_y": random.uniform(-1, 1),
                    "right_eye_x": random.uniform(-1, 1),
                    "right_eye_y": random.uniform(-1, 1),
                    "convergence": random.uniform(0, 1)
                }
            )
        )

        await asyncio.sleep(0.1)  # 10Hz sensor updates


async def simulate_control_inputs(bus: EventBus):
    """Simulate control inputs."""
    commands = ["happy", "sad", "blink", "look_left", "look_right", "sleep"]

    while True:
        await asyncio.sleep(random.uniform(3, 8))

        # Simulate UDP command
        await bus.publish(
            UDPCommandEvent(
                data={
                    "command": random.choice(commands),
                    "source_ip": "192.168.1.100",
                    "timestamp": datetime.now().isoformat()
                }
            )
        )


async def report_metrics(bus: EventBus):
    """Report event bus metrics periodically."""
    while True:
        await asyncio.sleep(10)

        metrics = bus.get_metrics()
        if metrics:
            print(f"\n{'='*60}")
            print("EVENT BUS METRICS")
            print(f"{'='*60}")
            print(f"Events Published:     {metrics.events_published:,}")
            print(f"Events Processed:     {metrics.events_processed:,}")
            print(f"Events Dropped:       {metrics.events_dropped:,}")
            print(f"Events/Second:        {metrics.events_per_second:.1f}")
            print(f"Average Latency:      {metrics.average_latency_ms:.2f} ms")
            print(f"Min/Max Latency:      {metrics.min_latency_ms:.2f}/{metrics.max_latency_ms:.2f} ms")
            print(f"Queue Size:           {metrics.current_queue_size}/{metrics.max_queue_size_reached}")
            print(f"Handlers Registered:  {metrics.handlers_registered}")
            print(f"Handler Invocations:  {metrics.handler_invocations:,}")
            print(f"Handler Failures:     {metrics.handler_failures}")
            print(f"{'='*60}\n")


async def test_event_replay(bus: EventBus):
    """Test event history replay."""
    await asyncio.sleep(5)  # Let some events accumulate

    print("\n[History] Replaying last 30 seconds of events...")
    history = await bus.get_history()
    if history:
        print(f"[History] Found {len(history)} events to replay")

        # Create a handler to count replayed events
        replay_count = {"count": 0}

        async def replay_handler(event):
            replay_count["count"] += 1

        from chatterpi_ai.eyes.core.events import FunctionEventHandler
        handler = FunctionEventHandler(replay_handler)
        await bus.replay_history(handler)

        print(f"[History] Replayed {replay_count['count']} events")


async def main():
    """Main test function."""
    print("ChatterPi Eyes Event Bus Test")
    print("="*60)

    # Configure event bus
    config = EventBusConfig(
        max_queue_size=10000,
        enable_priority_queue=True,
        enable_history=True,
        max_history_size=5000,
        history_ttl=timedelta(minutes=5),
        enable_metrics=True,
        metrics_interval=10.0,
        max_concurrent_handlers=50,
        handler_timeout=1.0,
        batch_size=20,
        batch_timeout=0.01,
        enable_throttling=True,
        max_events_per_second=5000.0,
        enable_debug=False,
        enable_trace=False
    )

    # Create event bus
    bus = get_event_bus(config)

    # Register handlers
    display_handler = DisplayHandler()
    emotion_handler = EmotionHandler()
    control_handler = ControlHandler()
    metrics_collector = MetricsCollector()
    temp_handler = ThrottledTemperatureHandler()

    bus.subscribe(display_handler, category=EventCategory.DISPLAY)
    bus.subscribe(emotion_handler, category=EventCategory.EMOTION)
    bus.subscribe(control_handler, category=EventCategory.CONTROL)
    bus.subscribe(metrics_collector)  # Global handler for all events
    bus.subscribe(temp_handler, event_type="temperature")
    bus.subscribe(gaze_tracker)  # Function-based handler

    # Start event bus
    await bus.start()

    print("Event bus started. Press Ctrl+C to stop.\n")

    # Create simulation tasks
    tasks = [
        asyncio.create_task(simulate_display_loop(bus, target_fps=60)),
        asyncio.create_task(simulate_animation_system(bus)),
        asyncio.create_task(simulate_sensors(bus)),
        asyncio.create_task(simulate_control_inputs(bus)),
        asyncio.create_task(report_metrics(bus)),
        asyncio.create_task(test_event_replay(bus))
    ]

    # Handle shutdown
    def signal_handler(sig, frame):
        print("\nShutting down...")
        for task in tasks:
            task.cancel()

    signal.signal(signal.SIGINT, signal_handler)

    try:
        # Run until cancelled
        await asyncio.gather(*tasks)
    except asyncio.CancelledError:
        pass

    # Stop event bus
    await bus.stop()

    # Final metrics
    print("\nFinal Metrics:")
    metrics = bus.get_metrics()
    if metrics:
        print(f"Total events processed: {metrics.events_processed:,}")
        print(f"Average throughput: {metrics.events_per_second:.1f} events/sec")
        print(f"Average latency: {metrics.average_latency_ms:.2f} ms")

    print("\nTest completed.")


if __name__ == "__main__":
    # Run the test
    asyncio.run(main())