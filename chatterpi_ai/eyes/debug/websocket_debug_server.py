"""
WebSocket server for debug dashboard.

Serves real-time debug data to the web dashboard.
"""

import asyncio
import json
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Set, Any, Optional

try:
    import websockets
except ImportError:
    print("Please install websockets: pip install websockets")
    raise

from .profiler import get_profiler, init_profiler
from .inspector import get_inspector, init_inspector
from .logger import get_logger, init_logger

logger = logging.getLogger(__name__)


class DebugWebSocketServer:
    """
    WebSocket server for serving debug data to dashboard.

    Features:
    - Real-time metric streaming
    - Command handling
    - Multi-client support
    - Automatic reconnection handling
    """

    def __init__(
        self,
        host: str = '0.0.0.0',
        port: int = 8765,
        event_bus=None,
        config_manager=None
    ):
        """
        Initialize WebSocket debug server.

        Args:
            host: Server host address
            port: Server port
            event_bus: Event bus instance
            config_manager: Configuration manager instance
        """
        self.host = host
        self.port = port
        self.event_bus = event_bus
        self.config_manager = config_manager

        # Connected clients
        self.clients: Set[websockets.WebSocketServerProtocol] = set()

        # Debug tools
        self.profiler = get_profiler()
        self.inspector = get_inspector()
        self.logger = get_logger()

        # Initialize tools if needed
        if not self.profiler:
            self.profiler = init_profiler(enable=True)

        if not self.inspector:
            self.inspector = init_inspector(
                event_bus=event_bus,
                config_manager=config_manager
            )

        if not self.logger:
            self.logger = init_logger(enable_remote=False)

        # Broadcast task
        self._broadcast_task: Optional[asyncio.Task] = None
        self._running = False

    async def start(self) -> None:
        """Start the WebSocket server."""
        logger.info(f"Starting WebSocket debug server on {self.host}:{self.port}")

        self._running = True

        # Start broadcast task
        self._broadcast_task = asyncio.create_task(self._broadcast_loop())

        # Start WebSocket server
        async with websockets.serve(self.handle_client, self.host, self.port):
            logger.info(f"Debug server listening on ws://{self.host}:{self.port}")
            await asyncio.Future()  # Run forever

    async def stop(self) -> None:
        """Stop the WebSocket server."""
        logger.info("Stopping WebSocket debug server")

        self._running = False

        # Cancel broadcast task
        if self._broadcast_task:
            self._broadcast_task.cancel()

        # Close all client connections
        for client in self.clients.copy():
            await client.close()

        self.clients.clear()

    async def handle_client(
        self,
        websocket: websockets.WebSocketServerProtocol,
        path: str
    ) -> None:
        """
        Handle a WebSocket client connection.

        Args:
            websocket: Client WebSocket connection
            path: Connection path
        """
        client_addr = websocket.remote_address
        logger.info(f"Client connected: {client_addr}")

        # Add to clients set
        self.clients.add(websocket)

        try:
            # Send initial state
            await self.send_initial_state(websocket)

            # Handle client messages
            async for message in websocket:
                try:
                    data = json.loads(message)
                    await self.handle_command(websocket, data)
                except json.JSONDecodeError:
                    logger.error(f"Invalid JSON from client: {message}")
                except Exception as e:
                    logger.error(f"Error handling message: {e}")

        except websockets.exceptions.ConnectionClosed:
            logger.info(f"Client disconnected: {client_addr}")
        except Exception as e:
            logger.error(f"Error in client handler: {e}")
        finally:
            # Remove from clients set
            self.clients.discard(websocket)

    async def send_initial_state(self, websocket: websockets.WebSocketServerProtocol) -> None:
        """Send initial system state to client."""
        state = self.get_current_state()
        await websocket.send(json.dumps(state))

    async def handle_command(
        self,
        websocket: websockets.WebSocketServerProtocol,
        data: Dict[str, Any]
    ) -> None:
        """
        Handle command from client.

        Args:
            websocket: Client connection
            data: Command data
        """
        cmd_type = data.get('type')
        category = data.get('category')
        command = data.get('command')

        logger.debug(f"Received command: {cmd_type}/{category}/{command}")

        response = {}

        if cmd_type == 'get_state':
            response = self.get_current_state()

        elif cmd_type == 'command':
            if category == 'profiler':
                response = await self.handle_profiler_command(command)
            elif category == 'inspector':
                response = await self.handle_inspector_command(command)
            elif category == 'logs':
                response = await self.handle_log_command(command)
            elif category == 'animation':
                response = await self.handle_animation_command(command)
            elif category == 'system':
                response = await self.handle_system_command(command)
            elif category == 'network':
                response = await self.handle_network_command(command)

        # Send response
        if response:
            await websocket.send(json.dumps(response))

    async def handle_profiler_command(self, command: str) -> Dict[str, Any]:
        """Handle profiler commands."""
        if not self.profiler:
            return {'error': 'Profiler not initialized'}

        if command == 'start':
            self.profiler.enabled = True
            self.profiler.start()
            return {'status': 'Profiler started'}

        elif command == 'stop':
            self.profiler.stop()
            self.profiler.enabled = False
            return {'status': 'Profiler stopped'}

        elif command == 'export':
            path = self.profiler.export_metrics()
            return {'status': f'Exported to {path}'}

        return {'error': f'Unknown profiler command: {command}'}

    async def handle_inspector_command(self, command: str) -> Dict[str, Any]:
        """Handle inspector commands."""
        if not self.inspector:
            return {'error': 'Inspector not initialized'}

        if command == 'snapshot':
            snapshot = self.inspector.capture_snapshot()
            return snapshot.to_dict()

        elif command == 'export':
            path = self.inspector.export_state()
            return {'status': f'State exported to {path}'}

        return {'error': f'Unknown inspector command: {command}'}

    async def handle_log_command(self, command: str) -> Dict[str, Any]:
        """Handle logging commands."""
        if not self.logger:
            return {'error': 'Logger not initialized'}

        if command == 'export':
            path = self.logger.export_logs()
            return {'status': f'Logs exported to {path}'}

        elif command == 'clear':
            self.logger.buffer.clear()
            return {'status': 'Log buffer cleared'}

        return {'error': f'Unknown log command: {command}'}

    async def handle_animation_command(self, command: str) -> Dict[str, Any]:
        """Handle animation commands."""
        # This would interface with the actual animation system
        # For now, return placeholder
        return {'status': f'Animation command: {command}'}

    async def handle_system_command(self, command: str) -> Dict[str, Any]:
        """Handle system commands."""
        if command == 'reset':
            # This would reset the system
            # For now, return placeholder
            return {'status': 'System reset initiated'}

        return {'error': f'Unknown system command: {command}'}

    async def handle_network_command(self, command: str) -> Dict[str, Any]:
        """Handle network commands."""
        if command == 'refresh':
            # Refresh connection list
            if self.inspector:
                state = self.inspector.get_current_state()
                return {'connections': [c.__dict__ for c in state.connections]}

        return {'error': f'Unknown network command: {command}'}

    def get_current_state(self) -> Dict[str, Any]:
        """Get current system state for dashboard."""
        state = {}

        # Performance metrics
        if self.profiler and self.profiler.enabled:
            metrics = self.profiler.get_current_metrics()
            state['performance'] = {
                'fps': metrics.fps,
                'frame_time': metrics.frame_time,
                'cpu_percent': metrics.cpu_percent,
                'memory_rss': metrics.memory_rss,
                'memory_percent': metrics.memory_percent,
                'events_per_second': metrics.events_per_second,
                'spi_transfers_per_second': metrics.spi_transfers_per_second,
                'spi_bytes_per_second': metrics.spi_bytes_per_second
            }

        # System state
        if self.inspector:
            snapshot = self.inspector.get_current_state()

            # Eye positions
            state['eyes'] = {
                'left': {
                    'x': snapshot.left_eye.x,
                    'y': snapshot.left_eye.y,
                    'pupil_size': snapshot.left_eye.pupil_size,
                    'blink_amount': snapshot.left_eye.blink_amount
                },
                'right': {
                    'x': snapshot.right_eye.x,
                    'y': snapshot.right_eye.y,
                    'pupil_size': snapshot.right_eye.pupil_size,
                    'blink_amount': snapshot.right_eye.blink_amount
                }
            }

            # Animation state
            state['animation'] = {
                'name': snapshot.animation.animation_name,
                'is_playing': snapshot.animation.is_playing,
                'frame': snapshot.animation.frame_number,
                'total_frames': snapshot.animation.total_frames
            }

            # Network connections
            state['connections'] = [
                {
                    'protocol': c.protocol,
                    'port': c.port,
                    'status': c.status
                }
                for c in snapshot.connections
            ]

            # Event metrics
            state['events'] = {
                'total': snapshot.event_count,
                'queue_size': 0,  # Would come from event bus
                'per_second': 0,
                'processing_time': 0
            }

        # System info
        if self.profiler:
            metrics = self.profiler.get_current_metrics()
            state['system'] = {
                'thread_count': metrics.thread_count,
                'open_files': metrics.open_files,
                'spi_transfers_per_second': metrics.spi_transfers_per_second,
                'spi_bytes_per_second': metrics.spi_bytes_per_second
            }

        # Recent logs
        if self.logger:
            recent_logs = self.logger.get_recent_logs(count=10)
            state['logs'] = [
                {
                    'timestamp': log['timestamp'],
                    'level': log['level'],
                    'message': log['message']
                }
                for log in recent_logs
            ]

        return state

    async def _broadcast_loop(self) -> None:
        """Broadcast updates to all connected clients."""
        while self._running:
            try:
                # Wait for broadcast interval
                await asyncio.sleep(1.0)  # 1 second updates

                if not self.clients:
                    continue

                # Get current state
                state = self.get_current_state()
                message = json.dumps(state)

                # Send to all clients
                disconnected_clients = set()

                for client in self.clients:
                    try:
                        await client.send(message)
                    except websockets.exceptions.ConnectionClosed:
                        disconnected_clients.add(client)
                    except Exception as e:
                        logger.error(f"Error broadcasting to client: {e}")
                        disconnected_clients.add(client)

                # Remove disconnected clients
                self.clients -= disconnected_clients

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in broadcast loop: {e}")

    async def broadcast_event(self, event: Dict[str, Any]) -> None:
        """
        Broadcast an event to all connected clients.

        Args:
            event: Event data to broadcast
        """
        if not self.clients:
            return

        message = json.dumps({'event': event})

        for client in self.clients.copy():
            try:
                await client.send(message)
            except Exception:
                self.clients.discard(client)


async def main():
    """Main entry point for running the debug server."""
    import argparse

    parser = argparse.ArgumentParser(description='ChatterPi Eyes Debug WebSocket Server')
    parser.add_argument(
        '--host',
        default='0.0.0.0',
        help='Server host address'
    )
    parser.add_argument(
        '--port',
        type=int,
        default=8765,
        help='Server port'
    )

    args = parser.parse_args()

    # Create and start server
    server = DebugWebSocketServer(host=args.host, port=args.port)

    try:
        await server.start()
    except KeyboardInterrupt:
        logger.info("Server interrupted by user")
        await server.stop()


if __name__ == '__main__':
    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # Run server
    asyncio.run(main())