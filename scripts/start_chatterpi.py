#!/usr/bin/env python3
"""
ChatterPi System Startup Script
================================
Main entry point for starting the complete ChatterPi animatronic system.
"""

import asyncio
import sys
import os
import signal
import time
import argparse
import logging
from pathlib import Path
from typing import Optional

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from chatterpi_ai.config.hardware_config import PLATFORM, HardwarePlatform
from chatterpi_ai.core.orchestrator_v2 import ChatterPiOrchestrator
from chatterpi_ai.core.system_integration import SystemHealth


# Configure logging
def setup_logging(verbose: bool = False):
    """Configure logging for the application."""
    level = logging.DEBUG if verbose else logging.INFO

    logging.basicConfig(
        level=level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler('/var/log/chatterpi/system.log'),
            logging.StreamHandler()
        ]
    )

    # Reduce verbosity of some libraries
    logging.getLogger('urllib3').setLevel(logging.WARNING)
    logging.getLogger('asyncio').setLevel(logging.WARNING)

    return logging.getLogger(__name__)


class ChatterPiLauncher:
    """Main launcher for ChatterPi system."""

    def __init__(self, args):
        """Initialize the launcher."""
        self.args = args
        self.logger = setup_logging(args.verbose)
        self.orchestrator: Optional[ChatterPiOrchestrator] = None
        self.shutdown_event = asyncio.Event()

    async def startup_checks(self) -> bool:
        """Perform pre-startup checks."""
        self.logger.info("🔍 Running startup checks...")

        # Check platform
        self.logger.info(f"Platform: {PLATFORM.value}")

        if PLATFORM == HardwarePlatform.MOCK and not self.args.mock:
            self.logger.warning("No hardware platform detected, running in mock mode")

        # Check for required environment variables
        if not self.args.no_ai:
            if not os.environ.get('OPENAI_API_KEY'):
                self.logger.error("❌ OPENAI_API_KEY not set in environment")
                return False

        # Check I2C bus
        if PLATFORM != HardwarePlatform.MOCK:
            i2c_bus = 0 if PLATFORM == HardwarePlatform.JETSON else 1
            if not Path(f"/dev/i2c-{i2c_bus}").exists():
                self.logger.error(f"❌ I2C bus {i2c_bus} not available")
                return False

        # Check for camera
        if not self.args.no_vision:
            try:
                import pyrealsense2 as rs
                ctx = rs.context()
                if len(ctx.devices) == 0:
                    self.logger.warning("⚠️  No RealSense camera detected")
            except ImportError:
                self.logger.warning("⚠️  pyrealsense2 not installed")

        self.logger.info("✅ Startup checks passed")
        return True

    async def initialize_system(self) -> bool:
        """Initialize the ChatterPi system."""
        self.logger.info("🚀 Initializing ChatterPi system...")

        try:
            # Create orchestrator with configuration
            config = {
                'enable_ai': not self.args.no_ai,
                'enable_vision': not self.args.no_vision,
                'enable_servos': not self.args.no_servos,
                'enable_display': not self.args.no_display,
                'mock_mode': self.args.mock,
                'interaction_mode': self.args.mode,
                'verbose': self.args.verbose
            }

            self.orchestrator = ChatterPiOrchestrator(**config)

            # Initialize subsystems
            await self.orchestrator.initialize()

            # Verify system health
            health = await self.orchestrator.get_system_health()

            if health == SystemHealth.HEALTHY:
                self.logger.info("✅ System initialized successfully")
                return True
            elif health == SystemHealth.DEGRADED:
                self.logger.warning("⚠️  System initialized with degraded functionality")
                if not self.args.force:
                    response = input("Continue anyway? (y/N): ")
                    if response.lower() != 'y':
                        return False
                return True
            else:
                self.logger.error("❌ System initialization failed")
                return False

        except Exception as e:
            self.logger.error(f"❌ Failed to initialize: {e}")
            return False

    async def run_system(self):
        """Run the main system loop."""
        self.logger.info("🎭 ChatterPi system running...")
        self.logger.info("Press Ctrl+C to shutdown gracefully")

        # Setup signal handlers
        def signal_handler(sig, frame):
            self.logger.info("\n🛑 Shutdown signal received")
            self.shutdown_event.set()

        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)

        try:
            # Start the orchestrator
            await self.orchestrator.start()

            # Run until shutdown
            await self.shutdown_event.wait()

        except Exception as e:
            self.logger.error(f"❌ System error: {e}")
            raise

    async def shutdown(self):
        """Gracefully shutdown the system."""
        self.logger.info("🔄 Shutting down ChatterPi...")

        if self.orchestrator:
            try:
                await self.orchestrator.shutdown()
                self.logger.info("✅ System shutdown complete")
            except Exception as e:
                self.logger.error(f"⚠️  Error during shutdown: {e}")

    async def main(self):
        """Main entry point."""
        print("\n" + "="*60)
        print("🎭 ChatterPi Animatronic System v2.0")
        print("="*60 + "\n")

        # Run startup checks
        if not await self.startup_checks():
            self.logger.error("Startup checks failed")
            return 1

        # Initialize system
        if not await self.initialize_system():
            self.logger.error("System initialization failed")
            return 1

        # Run system
        try:
            await self.run_system()
            return 0
        except Exception as e:
            self.logger.error(f"System error: {e}")
            return 1
        finally:
            await self.shutdown()


def parse_arguments():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Start the ChatterPi animatronic system"
    )

    parser.add_argument(
        "--mode",
        choices=["halloween", "friendly", "educational", "performance"],
        default="halloween",
        help="Interaction mode (default: halloween)"
    )

    parser.add_argument(
        "--no-ai",
        action="store_true",
        help="Disable AI functionality (offline mode)"
    )

    parser.add_argument(
        "--no-vision",
        action="store_true",
        help="Disable vision system"
    )

    parser.add_argument(
        "--no-servos",
        action="store_true",
        help="Disable servo movements"
    )

    parser.add_argument(
        "--no-display",
        action="store_true",
        help="Disable eye displays"
    )

    parser.add_argument(
        "--mock",
        action="store_true",
        help="Run in mock mode without hardware"
    )

    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logging"
    )

    parser.add_argument(
        "--force",
        action="store_true",
        help="Force start even with degraded subsystems"
    )

    return parser.parse_args()


async def async_main():
    """Async main entry point."""
    args = parse_arguments()
    launcher = ChatterPiLauncher(args)
    return await launcher.main()


if __name__ == "__main__":
    # Ensure log directory exists
    Path('/var/log/chatterpi').mkdir(parents=True, exist_ok=True)

    # Run the system
    try:
        exit_code = asyncio.run(async_main())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\n🛑 System stopped by user")
        sys.exit(0)
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        sys.exit(1)