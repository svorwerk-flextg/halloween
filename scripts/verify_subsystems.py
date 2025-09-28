#!/usr/bin/env python3
"""
Verify all ChatterPi subsystems are operational.
Run after starting the main orchestrator to confirm system health.
"""

import asyncio
import sys
import time
from typing import Dict, List, Tuple, Optional
from datetime import datetime
from dataclasses import dataclass
from enum import Enum

sys.path.append('/Users/StephenVorwerk/ChatterPi')

from chatterpi_ai.eyes.core.events.bus import get_event_bus
from chatterpi_ai.eyes.core.events.messages import EventFactory, EventCategory
from chatterpi_ai.core.system_integration import SystemHealth


class SubsystemStatus(Enum):
    """Status of a subsystem."""
    ONLINE = "✅ ONLINE"
    DEGRADED = "⚠️  DEGRADED"
    OFFLINE = "❌ OFFLINE"
    CHECKING = "🔄 CHECKING"


@dataclass
class SubsystemCheck:
    """Result of a subsystem check."""
    name: str
    status: SubsystemStatus
    latency_ms: float
    message: str
    details: Optional[Dict] = None


class SubsystemVerifier:
    """Verify all subsystems are operational."""

    def __init__(self):
        """Initialize the verifier."""
        self.event_bus = get_event_bus()
        self.checks: List[SubsystemCheck] = []
        self.start_time = time.time()

    async def verify_event_bus(self) -> SubsystemCheck:
        """Verify event bus is operational."""
        start = time.time()
        try:
            # Send a test event and verify it's processed
            test_event = EventFactory.create_system_event(
                "health_check",
                {"timestamp": datetime.now().isoformat()}
            )

            result_received = asyncio.Event()

            async def handler(event):
                if event.name == "health_check":
                    result_received.set()

            self.event_bus.subscribe("system.health_check", handler)
            await self.event_bus.publish(test_event)

            # Wait for event with timeout
            try:
                await asyncio.wait_for(result_received.wait(), timeout=1.0)
                latency = (time.time() - start) * 1000
                return SubsystemCheck(
                    name="Event Bus",
                    status=SubsystemStatus.ONLINE,
                    latency_ms=latency,
                    message=f"Message delivery: {latency:.1f}ms"
                )
            except asyncio.TimeoutError:
                return SubsystemCheck(
                    name="Event Bus",
                    status=SubsystemStatus.OFFLINE,
                    latency_ms=1000,
                    message="No response to test event"
                )

        except Exception as e:
            return SubsystemCheck(
                name="Event Bus",
                status=SubsystemStatus.OFFLINE,
                latency_ms=0,
                message=f"Error: {str(e)}"
            )

    async def verify_servo_controller(self) -> SubsystemCheck:
        """Verify servo controller is responsive."""
        start = time.time()
        try:
            from chatterpi_ai.hardware.servo_controller import AsyncServoController

            controller = AsyncServoController()
            await controller.initialize()

            # Test servo presence
            if controller.is_initialized:
                latency = (time.time() - start) * 1000
                servo_count = len(controller.servos)
                return SubsystemCheck(
                    name="Servo Controller",
                    status=SubsystemStatus.ONLINE,
                    latency_ms=latency,
                    message=f"{servo_count} servos configured",
                    details={"servo_count": servo_count}
                )
            else:
                return SubsystemCheck(
                    name="Servo Controller",
                    status=SubsystemStatus.OFFLINE,
                    latency_ms=0,
                    message="Controller not initialized"
                )

        except Exception as e:
            return SubsystemCheck(
                name="Servo Controller",
                status=SubsystemStatus.OFFLINE,
                latency_ms=0,
                message=f"Error: {str(e)}"
            )

    async def verify_vision_system(self) -> SubsystemCheck:
        """Verify vision system (RealSense + ESP32-CAM)."""
        start = time.time()
        try:
            from chatterpi_ai.vision.detector import VisionSystem

            vision = VisionSystem()

            # Check RealSense
            realsense_ok = vision.realsense_available()
            esp32_ok = vision.esp32_available()

            if realsense_ok and esp32_ok:
                latency = (time.time() - start) * 1000
                return SubsystemCheck(
                    name="Vision System",
                    status=SubsystemStatus.ONLINE,
                    latency_ms=latency,
                    message="RealSense + ESP32-CAM ready",
                    details={"realsense": True, "esp32": True}
                )
            elif realsense_ok:
                return SubsystemCheck(
                    name="Vision System",
                    status=SubsystemStatus.DEGRADED,
                    latency_ms=(time.time() - start) * 1000,
                    message="RealSense only (ESP32 offline)",
                    details={"realsense": True, "esp32": False}
                )
            else:
                return SubsystemCheck(
                    name="Vision System",
                    status=SubsystemStatus.OFFLINE,
                    latency_ms=0,
                    message="No cameras available"
                )

        except Exception as e:
            return SubsystemCheck(
                name="Vision System",
                status=SubsystemStatus.OFFLINE,
                latency_ms=0,
                message=f"Error: {str(e)}"
            )

    async def verify_display_system(self) -> SubsystemCheck:
        """Verify eye display system."""
        start = time.time()
        try:
            from chatterpi_ai.eyes.integration import EyesIntegration

            eyes = EyesIntegration()
            await eyes.initialize()

            if eyes.is_running():
                fps = eyes.get_fps()
                latency = (time.time() - start) * 1000
                return SubsystemCheck(
                    name="Display System",
                    status=SubsystemStatus.ONLINE if fps >= 30 else SubsystemStatus.DEGRADED,
                    latency_ms=latency,
                    message=f"Running at {fps:.1f} FPS",
                    details={"fps": fps}
                )
            else:
                return SubsystemCheck(
                    name="Display System",
                    status=SubsystemStatus.OFFLINE,
                    latency_ms=0,
                    message="Display not initialized"
                )

        except Exception as e:
            return SubsystemCheck(
                name="Display System",
                status=SubsystemStatus.OFFLINE,
                latency_ms=0,
                message=f"Error: {str(e)}"
            )

    async def verify_ai_connection(self) -> SubsystemCheck:
        """Verify OpenAI API connection."""
        start = time.time()
        try:
            import os
            from chatterpi_ai.api.openai_client import OpenAIRealtimeClient

            if not os.environ.get('OPENAI_API_KEY'):
                return SubsystemCheck(
                    name="AI Connection",
                    status=SubsystemStatus.OFFLINE,
                    latency_ms=0,
                    message="API key not configured"
                )

            client = OpenAIRealtimeClient()
            # Test connection with a simple ping
            connected = await client.test_connection()

            if connected:
                latency = (time.time() - start) * 1000
                return SubsystemCheck(
                    name="AI Connection",
                    status=SubsystemStatus.ONLINE,
                    latency_ms=latency,
                    message=f"API responsive ({latency:.0f}ms)"
                )
            else:
                return SubsystemCheck(
                    name="AI Connection",
                    status=SubsystemStatus.OFFLINE,
                    latency_ms=0,
                    message="Cannot reach OpenAI API"
                )

        except Exception as e:
            return SubsystemCheck(
                name="AI Connection",
                status=SubsystemStatus.OFFLINE,
                latency_ms=0,
                message=f"Error: {str(e)}"
            )

    async def verify_network_control(self) -> SubsystemCheck:
        """Verify network control interfaces (UDP/MQTT)."""
        start = time.time()
        try:
            udp_ok = False
            mqtt_ok = False

            # Test UDP listener
            try:
                import socket
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.settimeout(0.1)
                sock.sendto(b"PING", ("localhost", 5005))
                sock.close()
                udp_ok = True
            except:
                pass

            # Test MQTT if configured
            try:
                from chatterpi_ai.eyes.network.mqtt_controller import MQTTController
                mqtt = MQTTController()
                mqtt_ok = mqtt.is_connected()
            except:
                pass

            if udp_ok and mqtt_ok:
                status = SubsystemStatus.ONLINE
                message = "UDP + MQTT ready"
            elif udp_ok:
                status = SubsystemStatus.DEGRADED
                message = "UDP only (MQTT offline)"
            elif mqtt_ok:
                status = SubsystemStatus.DEGRADED
                message = "MQTT only (UDP offline)"
            else:
                status = SubsystemStatus.OFFLINE
                message = "No network control available"

            return SubsystemCheck(
                name="Network Control",
                status=status,
                latency_ms=(time.time() - start) * 1000,
                message=message,
                details={"udp": udp_ok, "mqtt": mqtt_ok}
            )

        except Exception as e:
            return SubsystemCheck(
                name="Network Control",
                status=SubsystemStatus.OFFLINE,
                latency_ms=0,
                message=f"Error: {str(e)}"
            )

    async def verify_system_integration(self) -> SubsystemCheck:
        """Verify the system integrator is coordinating properly."""
        start = time.time()
        try:
            from chatterpi_ai.core.system_integration import get_system_health

            health = await get_system_health()

            if health == SystemHealth.HEALTHY:
                status = SubsystemStatus.ONLINE
                message = "All systems integrated"
            elif health == SystemHealth.DEGRADED:
                status = SubsystemStatus.DEGRADED
                message = "Partial integration"
            else:
                status = SubsystemStatus.OFFLINE
                message = "Integration failed"

            return SubsystemCheck(
                name="System Integration",
                status=status,
                latency_ms=(time.time() - start) * 1000,
                message=message
            )

        except Exception as e:
            return SubsystemCheck(
                name="System Integration",
                status=SubsystemStatus.OFFLINE,
                latency_ms=0,
                message=f"Error: {str(e)}"
            )

    async def run_all_checks(self):
        """Run all subsystem checks."""
        print("\n" + "="*60)
        print("🔍 ChatterPi Subsystem Verification")
        print("="*60)
        print(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")

        # Run checks in parallel for speed
        tasks = [
            self.verify_event_bus(),
            self.verify_servo_controller(),
            self.verify_vision_system(),
            self.verify_display_system(),
            self.verify_ai_connection(),
            self.verify_network_control(),
            self.verify_system_integration()
        ]

        results = await asyncio.gather(*tasks)

        # Display results
        all_online = True
        for check in results:
            self.checks.append(check)
            print(f"{check.status.value:<15} {check.name:<20} {check.message}")
            if check.details and check.status != SubsystemStatus.ONLINE:
                for key, value in check.details.items():
                    print(f"{'':>15} └─ {key}: {value}")

            if check.status != SubsystemStatus.ONLINE:
                all_online = False

        # Summary
        print("\n" + "-"*60)
        elapsed = time.time() - self.start_time
        online_count = sum(1 for c in self.checks if c.status == SubsystemStatus.ONLINE)
        degraded_count = sum(1 for c in self.checks if c.status == SubsystemStatus.DEGRADED)
        offline_count = sum(1 for c in self.checks if c.status == SubsystemStatus.OFFLINE)

        print(f"Verification completed in {elapsed:.1f}s")
        print(f"Online: {online_count} | Degraded: {degraded_count} | Offline: {offline_count}")

        if all_online:
            print("\n✅ SYSTEM READY - All subsystems operational!")
            return 0
        elif offline_count == 0:
            print("\n⚠️  SYSTEM DEGRADED - Some subsystems need attention")
            return 1
        else:
            print("\n❌ SYSTEM NOT READY - Critical subsystems offline")
            return 2


async def main():
    """Main entry point."""
    verifier = SubsystemVerifier()
    exit_code = await verifier.run_all_checks()
    sys.exit(exit_code)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nVerification cancelled by user")
        sys.exit(130)