#!/usr/bin/env python3
"""
Example WebSocket server for ChatterPi eyes.

This script demonstrates how to run the WebSocket server with the procedural animator
and event bus integration.

Usage:
    python websocket_example.py [--auth] [--port PORT]
"""

import asyncio
import argparse
import logging
import sys
from pathlib import Path

# Add parent directory to path
sys.path.append(str(Path(__file__).parent.parent))

import uvicorn
from websocket_server import create_app
from core.events.bus import EventBus, EventBusConfig
from animation.procedural import ProceduralAnimator, EmotionState


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


async def setup_demo_animator():
    """Create and configure a demo animator."""
    animator = ProceduralAnimator()

    # Set initial emotion
    animator.set_emotion(EmotionState.CURIOUS, intensity=0.7)

    # Start the animator
    await animator.start()

    # Enable some behaviors
    animator.enable_random_blinks(True)
    animator.enable_micro_saccades(True)

    logger.info("Demo animator configured and started")
    return animator


async def setup_event_bus():
    """Create and configure the event bus."""
    config = EventBusConfig(
        enable_metrics=True,
        enable_history=True,
        max_history_size=500
    )

    bus = EventBus(config)
    await bus.start()

    # Subscribe to some events for logging
    async def log_event(event):
        logger.debug(f"Event: {event.event_type} - {event.data}")

    bus.subscribe(log_event)

    logger.info("Event bus configured and started")
    return bus


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description='ChatterPi Eyes WebSocket Server')
    parser.add_argument(
        '--port',
        type=int,
        default=8000,
        help='Port to run the server on (default: 8000)'
    )
    parser.add_argument(
        '--host',
        type=str,
        default='0.0.0.0',
        help='Host to bind to (default: 0.0.0.0)'
    )
    parser.add_argument(
        '--auth',
        action='store_true',
        help='Enable authentication (default: disabled)'
    )
    parser.add_argument(
        '--no-animator',
        action='store_true',
        help='Run without animator (API only)'
    )
    parser.add_argument(
        '--max-clients',
        type=int,
        default=100,
        help='Maximum number of concurrent clients (default: 100)'
    )
    parser.add_argument(
        '--rate-limit',
        type=float,
        default=10.0,
        help='Rate limit per client in messages/second (default: 10)'
    )
    parser.add_argument(
        '--compression',
        action='store_true',
        default=True,
        help='Enable message compression (default: enabled)'
    )
    parser.add_argument(
        '--reload',
        action='store_true',
        help='Enable auto-reload for development'
    )
    parser.add_argument(
        '--log-level',
        choices=['DEBUG', 'INFO', 'WARNING', 'ERROR'],
        default='INFO',
        help='Logging level'
    )

    args = parser.parse_args()

    # Set logging level
    logging.getLogger().setLevel(getattr(logging, args.log_level))

    # Create async components
    async def setup():
        # Setup event bus
        event_bus = await setup_event_bus()

        # Setup animator if enabled
        animator = None
        if not args.no_animator:
            animator = await setup_demo_animator()

        # Create app
        app = create_app(
            event_bus=event_bus,
            animator=animator,
            enable_auth=args.auth,
            enable_compression=args.compression,
            max_clients=args.max_clients,
            rate_limit=args.rate_limit,
            rate_burst=args.rate_limit * 2
        )

        return app

    # Run the setup
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    app = loop.run_until_complete(setup())

    # Server configuration
    config = uvicorn.Config(
        app,
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level=args.log_level.lower(),
        access_log=args.log_level == 'DEBUG'
    )

    # Print startup information
    print(f"""
    ╔════════════════════════════════════════════╗
    ║     ChatterPi Eyes WebSocket Server        ║
    ╠════════════════════════════════════════════╣
    ║  Server:    http://{args.host}:{args.port:<27}║
    ║  WebSocket: ws://{args.host}:{args.port}/ws{' ' * 16}║
    ║  Client:    http://{args.host}:{args.port}/web_client.html{' ' * 5}║
    ╠════════════════════════════════════════════╣
    ║  Settings:                                 ║
    ║  - Authentication: {'Enabled' if args.auth else 'Disabled':<24}║
    ║  - Compression:    {'Enabled' if args.compression else 'Disabled':<24}║
    ║  - Animator:       {'Enabled' if not args.no_animator else 'Disabled':<24}║
    ║  - Max Clients:    {args.max_clients:<24}║
    ║  - Rate Limit:     {f'{args.rate_limit} msg/s':<24}║
    ╚════════════════════════════════════════════╝

    Press Ctrl+C to stop the server
    """)

    # Create and run server
    server = uvicorn.Server(config)

    try:
        server.run()
    except KeyboardInterrupt:
        print("\n\nShutting down server...")
        loop.run_until_complete(app.state.ws_server.event_bus.stop())
        if app.state.ws_server.animator:
            loop.run_until_complete(app.state.ws_server.animator.stop())


if __name__ == "__main__":
    main()