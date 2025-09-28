"""
WebSocket server for ChatterPi eyes control.

This module provides real-time bidirectional communication for controlling
the animatronic eyes through WebSocket connections with authentication,
rate limiting, and compression support.
"""

from __future__ import annotations
import asyncio
import json
import logging
import time
import jwt
import gzip
from collections import defaultdict
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Union, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from starlette.websockets import WebSocketState
from pydantic import BaseModel, Field

# Import ChatterPi modules
import sys
sys.path.append(str(Path(__file__).parent.parent))
from core.events.bus import EventBus, get_event_bus
from core.events.messages import EventMessage, EventCategory, EventPriority
from animation.procedural import EmotionState, ProceduralAnimator

logger = logging.getLogger(__name__)


# Configuration
JWT_SECRET = "your-secret-key-change-this-in-production"
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = 24


class MessageType(str, Enum):
    """WebSocket message types."""
    # Control messages
    REQUEST = "request"
    RESPONSE = "response"
    NOTIFICATION = "notification"
    ERROR = "error"

    # Subscription types
    SUBSCRIBE = "subscribe"
    UNSUBSCRIBE = "unsubscribe"

    # Stream types
    TELEMETRY = "telemetry"
    STATUS = "status"
    DEBUG = "debug"

    # Batch operations
    BATCH = "batch"

    # Connection management
    PING = "ping"
    PONG = "pong"
    AUTH = "auth"


@dataclass
class ClientInfo:
    """Information about a connected client."""
    client_id: str
    websocket: WebSocket
    rooms: Set[str]
    subscriptions: Set[str]
    authenticated: bool
    user_data: Optional[Dict[str, Any]]
    connected_at: datetime
    last_activity: datetime
    message_count: int
    rate_limit_tokens: float
    rate_limit_last_refill: float


class RateLimiter:
    """Token bucket rate limiter."""

    def __init__(self, rate: float = 10.0, burst: float = 20.0):
        """
        Initialize rate limiter.

        Args:
            rate: Messages per second sustained rate
            burst: Maximum burst size
        """
        self.rate = rate
        self.burst = burst
        self.tokens = burst
        self.last_refill = time.monotonic()

    def check(self) -> bool:
        """Check if request is allowed."""
        now = time.monotonic()
        elapsed = now - self.last_refill

        # Refill tokens
        self.tokens = min(self.burst, self.tokens + elapsed * self.rate)
        self.last_refill = now

        # Check if we have tokens
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False


class WebSocketMessage(BaseModel):
    """WebSocket message format (JSON-RPC 2.0 inspired)."""
    jsonrpc: str = "2.0"
    id: Optional[Union[str, int]] = None
    method: Optional[str] = None
    params: Optional[Dict[str, Any]] = None
    result: Optional[Any] = None
    error: Optional[Dict[str, Any]] = None
    type: MessageType = MessageType.REQUEST


class WebSocketServer:
    """WebSocket server for real-time eye control."""

    def __init__(
        self,
        event_bus: Optional[EventBus] = None,
        animator: Optional[ProceduralAnimator] = None,
        enable_auth: bool = True,
        enable_compression: bool = True,
        max_clients: int = 100,
        rate_limit: float = 10.0,
        rate_burst: float = 20.0
    ):
        """Initialize WebSocket server."""
        self.event_bus = event_bus or get_event_bus()
        self.animator = animator
        self.enable_auth = enable_auth
        self.enable_compression = enable_compression
        self.max_clients = max_clients
        self.default_rate_limit = rate_limit
        self.default_rate_burst = rate_burst

        # Client management
        self.clients: Dict[str, ClientInfo] = {}
        self.rooms: Dict[str, Set[str]] = defaultdict(set)
        self.client_counter = 0
        self._client_lock = asyncio.Lock()

        # Telemetry streaming
        self.telemetry_task: Optional[asyncio.Task] = None
        self.telemetry_interval = 0.1  # 10Hz by default

        # Method handlers
        self.method_handlers: Dict[str, Callable] = {
            "set_emotion": self._handle_set_emotion,
            "trigger_animation": self._handle_trigger_animation,
            "get_status": self._handle_get_status,
            "get_emotions": self._handle_get_emotions,
            "get_animations": self._handle_get_animations,
            "set_telemetry_rate": self._handle_set_telemetry_rate,
            "join_room": self._handle_join_room,
            "leave_room": self._handle_leave_room,
            "send_to_room": self._handle_send_to_room,
        }

        # Event subscriptions from event bus
        self._setup_event_subscriptions()

    def _setup_event_subscriptions(self):
        """Subscribe to relevant events from event bus."""
        # Subscribe to eye events
        async def handle_eye_event(event: EventMessage):
            await self.broadcast({
                "type": MessageType.NOTIFICATION,
                "method": "eye_event",
                "params": {
                    "event_type": event.event_type,
                    "data": event.data,
                    "timestamp": event.timestamp.isoformat()
                }
            })

        self.event_bus.subscribe(handle_eye_event, category=EventCategory.EYE_MOVEMENT)
        self.event_bus.subscribe(handle_eye_event, category=EventCategory.EXPRESSION)

    def generate_token(self, user_data: Dict[str, Any]) -> str:
        """Generate JWT token for authentication."""
        payload = {
            **user_data,
            "exp": datetime.utcnow() + timedelta(hours=JWT_EXPIRATION_HOURS),
            "iat": datetime.utcnow()
        }
        return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

    def verify_token(self, token: str) -> Optional[Dict[str, Any]]:
        """Verify JWT token."""
        try:
            payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
            return payload
        except jwt.ExpiredSignatureError:
            logger.warning("Expired token")
            return None
        except jwt.InvalidTokenError as e:
            logger.warning(f"Invalid token: {e}")
            return None

    async def connect_client(self, websocket: WebSocket, client_id: Optional[str] = None) -> ClientInfo:
        """Handle new client connection."""
        async with self._client_lock:
            # Generate client ID
            if not client_id:
                self.client_counter += 1
                client_id = f"client_{self.client_counter}_{int(time.time())}"

            # Check max clients
            if len(self.clients) >= self.max_clients:
                await websocket.close(code=1008, reason="Max clients reached")
                raise ValueError("Max clients reached")

            # Accept connection
            await websocket.accept()

            # Create client info
            client = ClientInfo(
                client_id=client_id,
                websocket=websocket,
                rooms={"global"},  # All clients join global room
                subscriptions=set(),
                authenticated=not self.enable_auth,  # Auth disabled = auto authenticated
                user_data=None,
                connected_at=datetime.now(),
                last_activity=datetime.now(),
                message_count=0,
                rate_limit_tokens=self.default_rate_burst,
                rate_limit_last_refill=time.monotonic()
            )

            self.clients[client_id] = client
            self.rooms["global"].add(client_id)

            # Send welcome message
            await self._send_to_client(client_id, {
                "type": MessageType.NOTIFICATION,
                "method": "welcome",
                "params": {
                    "client_id": client_id,
                    "authenticated": client.authenticated,
                    "server_time": datetime.now().isoformat(),
                    "features": {
                        "auth": self.enable_auth,
                        "compression": self.enable_compression,
                        "telemetry": True,
                        "rooms": True,
                        "batch": True
                    }
                }
            })

            logger.info(f"Client {client_id} connected")
            return client

    async def disconnect_client(self, client_id: str):
        """Handle client disconnection."""
        async with self._client_lock:
            if client_id not in self.clients:
                return

            client = self.clients[client_id]

            # Remove from all rooms
            for room in client.rooms:
                self.rooms[room].discard(client_id)

            # Close websocket if still open
            if client.websocket.client_state != WebSocketState.DISCONNECTED:
                await client.websocket.close()

            # Remove client
            del self.clients[client_id]

            logger.info(f"Client {client_id} disconnected")

    async def _send_to_client(self, client_id: str, message: Dict[str, Any]) -> bool:
        """Send message to specific client."""
        if client_id not in self.clients:
            return False

        client = self.clients[client_id]

        try:
            # Convert to JSON
            data = json.dumps(message)

            # Compress if enabled and beneficial
            if self.enable_compression and len(data) > 1024:
                compressed = gzip.compress(data.encode())
                if len(compressed) < len(data) * 0.9:  # Only use if >10% savings
                    await client.websocket.send_bytes(compressed)
                else:
                    await client.websocket.send_text(data)
            else:
                await client.websocket.send_text(data)

            return True

        except Exception as e:
            logger.error(f"Failed to send to client {client_id}: {e}")
            return False

    async def broadcast(self, message: Dict[str, Any], room: str = "global", exclude: Optional[Set[str]] = None):
        """Broadcast message to all clients in a room."""
        exclude = exclude or set()
        room_clients = self.rooms.get(room, set())

        # Send to all clients in parallel
        tasks = []
        for client_id in room_clients:
            if client_id not in exclude:
                tasks.append(self._send_to_client(client_id, message))

        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def handle_message(self, client_id: str, raw_message: Union[str, bytes]):
        """Handle incoming WebSocket message."""
        client = self.clients.get(client_id)
        if not client:
            return

        # Rate limiting
        limiter = RateLimiter(self.default_rate_limit, self.default_rate_burst)
        limiter.tokens = client.rate_limit_tokens
        limiter.last_refill = client.rate_limit_last_refill

        if not limiter.check():
            await self._send_error(client_id, None, "Rate limit exceeded", -32005)
            return

        client.rate_limit_tokens = limiter.tokens
        client.rate_limit_last_refill = limiter.last_refill

        # Update activity
        client.last_activity = datetime.now()
        client.message_count += 1

        # Decompress if needed
        if isinstance(raw_message, bytes):
            try:
                raw_message = gzip.decompress(raw_message).decode()
            except:
                raw_message = raw_message.decode()

        # Parse message
        try:
            data = json.loads(raw_message)
            message = WebSocketMessage(**data)
        except Exception as e:
            await self._send_error(client_id, None, f"Invalid message format: {e}", -32700)
            return

        # Handle authentication
        if message.method == "auth":
            await self._handle_auth(client_id, message)
            return

        # Check authentication for other methods
        if self.enable_auth and not client.authenticated:
            await self._send_error(client_id, message.id, "Not authenticated", -32001)
            return

        # Handle batch requests
        if message.type == MessageType.BATCH and isinstance(message.params, list):
            await self._handle_batch(client_id, message.params)
            return

        # Handle specific methods
        if message.method in self.method_handlers:
            try:
                result = await self.method_handlers[message.method](client_id, message.params or {})
                if message.id is not None:  # Only respond if request has ID
                    await self._send_response(client_id, message.id, result)
            except Exception as e:
                logger.error(f"Error handling method {message.method}: {e}")
                if message.id is not None:
                    await self._send_error(client_id, message.id, str(e), -32603)
        else:
            if message.id is not None:
                await self._send_error(client_id, message.id, f"Method not found: {message.method}", -32601)

    async def _send_response(self, client_id: str, request_id: Union[str, int], result: Any):
        """Send response to client."""
        await self._send_to_client(client_id, {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": result,
            "type": MessageType.RESPONSE
        })

    async def _send_error(self, client_id: str, request_id: Optional[Union[str, int]], message: str, code: int = -32603):
        """Send error to client."""
        await self._send_to_client(client_id, {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {
                "code": code,
                "message": message
            },
            "type": MessageType.ERROR
        })

    async def _handle_auth(self, client_id: str, message: WebSocketMessage):
        """Handle authentication."""
        client = self.clients.get(client_id)
        if not client:
            return

        token = message.params.get("token") if message.params else None
        if not token:
            await self._send_error(client_id, message.id, "Token required", -32002)
            return

        user_data = self.verify_token(token)
        if user_data:
            client.authenticated = True
            client.user_data = user_data
            await self._send_response(client_id, message.id, {
                "authenticated": True,
                "user": user_data.get("user", "unknown")
            })
            logger.info(f"Client {client_id} authenticated")
        else:
            await self._send_error(client_id, message.id, "Invalid token", -32003)

    async def _handle_batch(self, client_id: str, requests: List[Dict[str, Any]]):
        """Handle batch requests."""
        responses = []

        for req in requests:
            try:
                msg = WebSocketMessage(**req)
                if msg.method in self.method_handlers:
                    result = await self.method_handlers[msg.method](client_id, msg.params or {})
                    if msg.id is not None:
                        responses.append({
                            "jsonrpc": "2.0",
                            "id": msg.id,
                            "result": result
                        })
            except Exception as e:
                if req.get("id") is not None:
                    responses.append({
                        "jsonrpc": "2.0",
                        "id": req.get("id"),
                        "error": {"code": -32603, "message": str(e)}
                    })

        if responses:
            await self._send_to_client(client_id, {
                "jsonrpc": "2.0",
                "type": MessageType.BATCH,
                "result": responses
            })

    # Method handlers
    async def _handle_set_emotion(self, client_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Set emotion state."""
        emotion_name = params.get("emotion", "NEUTRAL")
        intensity = params.get("intensity", 1.0)

        try:
            emotion = EmotionState[emotion_name.upper()]
            if self.animator:
                self.animator.set_emotion(emotion, intensity)

            # Publish event
            await self.event_bus.publish(
                "emotion_changed",
                data={
                    "emotion": emotion_name,
                    "intensity": intensity,
                    "client_id": client_id
                }
            )

            return {"success": True, "emotion": emotion_name, "intensity": intensity}

        except KeyError:
            raise ValueError(f"Invalid emotion: {emotion_name}")

    async def _handle_trigger_animation(self, client_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Trigger an animation."""
        animation = params.get("animation")

        if animation == "blink":
            if self.animator:
                self.animator.trigger_blink()
        elif animation == "wink":
            side = params.get("side", "left")
            if self.animator:
                # Trigger wink (would need to be implemented in animator)
                pass
        elif animation == "look":
            x = params.get("x", 0.0)
            y = params.get("y", 0.0)
            if self.animator:
                await self.animator.look_at(x, y)
        else:
            raise ValueError(f"Unknown animation: {animation}")

        # Publish event
        await self.event_bus.publish(
            "animation_triggered",
            data={
                "animation": animation,
                "params": params,
                "client_id": client_id
            }
        )

        return {"success": True, "animation": animation}

    async def _handle_get_status(self, client_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Get system status."""
        status = {
            "connected_clients": len(self.clients),
            "rooms": {room: len(clients) for room, clients in self.rooms.items()},
            "animator_running": self.animator.is_running if self.animator else False,
            "event_bus_metrics": None
        }

        if self.event_bus:
            metrics = self.event_bus.get_metrics()
            if metrics:
                status["event_bus_metrics"] = {
                    "events_published": metrics.events_published,
                    "events_processed": metrics.events_processed,
                    "events_per_second": metrics.events_per_second
                }

        return status

    async def _handle_get_emotions(self, client_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Get available emotions."""
        emotions = [e.name for e in EmotionState]
        return {"emotions": emotions}

    async def _handle_get_animations(self, client_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Get available animations."""
        animations = [
            {"name": "blink", "description": "Blink both eyes"},
            {"name": "wink", "description": "Wink one eye", "params": ["side"]},
            {"name": "look", "description": "Look at position", "params": ["x", "y"]},
            {"name": "saccade", "description": "Quick eye movement"},
            {"name": "scan", "description": "Scan the environment"},
            {"name": "track", "description": "Track a target", "params": ["target_id"]}
        ]
        return {"animations": animations}

    async def _handle_set_telemetry_rate(self, client_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Set telemetry streaming rate."""
        rate = params.get("rate", 10.0)  # Hz
        self.telemetry_interval = 1.0 / max(1.0, min(100.0, rate))

        # Add to telemetry subscribers
        client = self.clients.get(client_id)
        if client:
            client.subscriptions.add("telemetry")

        return {"success": True, "interval": self.telemetry_interval}

    async def _handle_join_room(self, client_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Join a room."""
        room = params.get("room")
        if not room:
            raise ValueError("Room name required")

        client = self.clients.get(client_id)
        if client:
            client.rooms.add(room)
            self.rooms[room].add(client_id)

            # Notify room members
            await self.broadcast({
                "type": MessageType.NOTIFICATION,
                "method": "room_joined",
                "params": {"client_id": client_id, "room": room}
            }, room=room, exclude={client_id})

        return {"success": True, "room": room}

    async def _handle_leave_room(self, client_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Leave a room."""
        room = params.get("room")
        if not room or room == "global":  # Can't leave global
            raise ValueError("Invalid room")

        client = self.clients.get(client_id)
        if client:
            client.rooms.discard(room)
            self.rooms[room].discard(client_id)

            # Notify room members
            await self.broadcast({
                "type": MessageType.NOTIFICATION,
                "method": "room_left",
                "params": {"client_id": client_id, "room": room}
            }, room=room)

        return {"success": True, "room": room}

    async def _handle_send_to_room(self, client_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Send message to room."""
        room = params.get("room", "global")
        message = params.get("message")

        if not message:
            raise ValueError("Message required")

        await self.broadcast({
            "type": MessageType.NOTIFICATION,
            "method": "room_message",
            "params": {
                "from": client_id,
                "room": room,
                "message": message,
                "timestamp": datetime.now().isoformat()
            }
        }, room=room, exclude={client_id})

        return {"success": True, "room": room}

    async def stream_telemetry(self):
        """Stream telemetry data to subscribed clients."""
        while True:
            try:
                # Get current telemetry data
                telemetry = {}

                if self.animator:
                    left_eye = self.animator.left_eye
                    right_eye = self.animator.right_eye

                    telemetry = {
                        "timestamp": datetime.now().isoformat(),
                        "left_eye": {
                            "position": {"x": left_eye.eye_position_x, "y": left_eye.eye_position_y},
                            "pupil_dilation": left_eye.pupil_dilation,
                            "lid_position": {
                                "upper": left_eye.upper_lid_position,
                                "lower": left_eye.lower_lid_position
                            }
                        },
                        "right_eye": {
                            "position": {"x": right_eye.eye_position_x, "y": right_eye.eye_position_y},
                            "pupil_dilation": right_eye.pupil_dilation,
                            "lid_position": {
                                "upper": right_eye.upper_lid_position,
                                "lower": right_eye.lower_lid_position
                            }
                        },
                        "emotion": {
                            "state": self.animator.current_emotion.name,
                            "intensity": self.animator.emotion_intensity
                        }
                    }

                # Send to subscribed clients
                subscribers = [
                    client_id for client_id, client in self.clients.items()
                    if "telemetry" in client.subscriptions
                ]

                if subscribers and telemetry:
                    tasks = []
                    for client_id in subscribers:
                        tasks.append(self._send_to_client(client_id, {
                            "type": MessageType.TELEMETRY,
                            "method": "telemetry_update",
                            "params": telemetry
                        }))

                    if tasks:
                        await asyncio.gather(*tasks, return_exceptions=True)

                await asyncio.sleep(self.telemetry_interval)

            except Exception as e:
                logger.error(f"Error in telemetry stream: {e}")
                await asyncio.sleep(1.0)


# FastAPI app setup
security = HTTPBearer()


async def verify_api_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """Verify API token for REST endpoints."""
    token = credentials.credentials
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token"
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    # Startup
    server = app.state.ws_server
    if server.animator:
        await server.animator.start()
    if server.event_bus:
        await server.event_bus.start()

    # Start telemetry streaming
    server.telemetry_task = asyncio.create_task(server.stream_telemetry())

    yield

    # Shutdown
    if server.telemetry_task:
        server.telemetry_task.cancel()
        try:
            await server.telemetry_task
        except asyncio.CancelledError:
            pass

    # Disconnect all clients
    client_ids = list(server.clients.keys())
    for client_id in client_ids:
        await server.disconnect_client(client_id)

    if server.animator:
        await server.animator.stop()
    if server.event_bus:
        await server.event_bus.stop()


def create_app(
    event_bus: Optional[EventBus] = None,
    animator: Optional[ProceduralAnimator] = None,
    enable_auth: bool = False,  # Disabled by default for testing
    **kwargs
) -> FastAPI:
    """Create FastAPI application with WebSocket server."""

    app = FastAPI(
        title="ChatterPi Eyes WebSocket API",
        version="1.0.0",
        lifespan=lifespan
    )

    # Add CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # Configure appropriately for production
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Create WebSocket server
    ws_server = WebSocketServer(
        event_bus=event_bus,
        animator=animator,
        enable_auth=enable_auth,
        **kwargs
    )
    app.state.ws_server = ws_server

    # WebSocket endpoint
    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket):
        """Main WebSocket endpoint."""
        client = None
        try:
            client = await ws_server.connect_client(websocket)

            # Message loop
            while True:
                # Receive message (text or binary)
                message = None
                if websocket.client_state == WebSocketState.CONNECTED:
                    try:
                        # Try text first
                        message = await websocket.receive_text()
                    except:
                        # Try binary
                        try:
                            message = await websocket.receive_bytes()
                        except WebSocketDisconnect:
                            break

                if message:
                    await ws_server.handle_message(client.client_id, message)

        except WebSocketDisconnect:
            logger.info(f"Client disconnected normally")
        except Exception as e:
            logger.error(f"WebSocket error: {e}")
        finally:
            if client:
                await ws_server.disconnect_client(client.client_id)

    # REST endpoints
    @app.get("/api/status")
    async def get_status():
        """Get system status."""
        return await ws_server._handle_get_status("api", {})

    @app.get("/api/emotions")
    async def get_emotions():
        """Get available emotions."""
        return await ws_server._handle_get_emotions("api", {})

    @app.get("/api/animations")
    async def get_animations():
        """Get available animations."""
        return await ws_server._handle_get_animations("api", {})

    @app.post("/api/auth/token")
    async def get_token(user: str = "default"):
        """Get authentication token."""
        token = ws_server.generate_token({"user": user})
        return {"token": token}

    # Server-sent events endpoint
    @app.get("/stream")
    async def event_stream():
        """Server-sent events fallback for older browsers."""
        async def generate():
            client_id = f"sse_{int(time.time())}"

            try:
                while True:
                    # Get telemetry
                    if ws_server.animator:
                        telemetry = {
                            "timestamp": datetime.now().isoformat(),
                            "emotion": ws_server.animator.current_emotion.name
                        }

                        yield f"data: {json.dumps(telemetry)}\n\n"

                    await asyncio.sleep(1.0)

            except asyncio.CancelledError:
                pass

        return StreamingResponse(generate(), media_type="text/event-stream")

    return app


# Example usage
if __name__ == "__main__":
    import uvicorn

    # Create app with test configuration
    app = create_app(enable_auth=False)

    # Run server
    uvicorn.run(app, host="0.0.0.0", port=8000)