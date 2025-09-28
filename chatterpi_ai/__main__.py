#!/usr/bin/env python3
"""
ChatterPi AI - Main Entry Point
AI-driven animatronic controller with OpenAI Realtime API integration
"""

import asyncio
import logging
import signal
import sys
from pathlib import Path
from typing import Optional

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from chatterpi_ai.config.settings import settings
from chatterpi_ai.core.orchestrator import ChatterPiOrchestrator

# Configure logging
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper()),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Global orchestrator instance for signal handling
orchestrator: Optional[ChatterPiOrchestrator] = None


def signal_handler(signum, frame):
    """Handle shutdown signals gracefully"""
    logger.info(f"Received signal {signum}, initiating shutdown...")
    if orchestrator:
        asyncio.create_task(orchestrator.shutdown())
    sys.exit(0)


async def main():
    """Main application entry point"""
    global orchestrator

    # Register signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    try:
        # Display startup banner
        logger.info("=" * 50)
        logger.info("ChatterPi AI - Animatronic Controller v2.0.0")
        logger.info(f"Platform: {settings.hardware.platform}")
        logger.info(f"Environment: {settings.ENVIRONMENT}")
        logger.info("=" * 50)

        # Validate configuration
        warnings = settings.validate_configuration()
        if warnings:
            for warning in warnings:
                logger.warning(f"Configuration: {warning}")

        # Create and start orchestrator
        logger.info("Initializing ChatterPi orchestrator...")
        orchestrator = ChatterPiOrchestrator()

        logger.info("Starting ChatterPi AI system...")
        await orchestrator.start()

        logger.info("ChatterPi AI is running! Press Ctrl+C to stop.")
        logger.info(f"Web interface available at: http://localhost:{settings.WEB_PORT}")

        # Keep running until shutdown
        while True:
            await asyncio.sleep(1)

    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received, shutting down...")
    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=True)
    finally:
        if orchestrator:
            await orchestrator.shutdown()
        logger.info("ChatterPi AI shutdown complete")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        logger.error(f"Failed to start ChatterPi AI: {e}")
        sys.exit(1)