"""OpenAI Realtime API WebSocket client for interactive conversations."""

import asyncio
import json
import base64
import time
import threading
from typing import Optional, Dict, Any, List, Callable, Tuple
from enum import Enum
from collections import deque
from dataclasses import dataclass, field
import numpy as np
import websockets
import structlog
from datetime import datetime, timedelta

from ..config.settings import settings
from ..core.models import (
    ConversationTurn, Conversation, SceneContext,
    AudioFrame, JawMovement
)


logger = structlog.get_logger()


@dataclass
class ConnectionMetrics:
    """Metrics for connection and performance tracking."""
    connected_at: Optional[datetime] = None
    disconnected_at: Optional[datetime] = None
    reconnect_attempts: int = 0
    total_messages_sent: int = 0
    total_messages_received: int = 0
    total_errors: int = 0
    average_latency_ms: float = 0.0
    total_tokens_used: int = 0
    total_audio_seconds: float = 0.0
    total_cost: float = 0.0

    def update_latency(self, new_latency_ms: float) -> None:
        """Update average latency with exponential moving average."""
        alpha = 0.1  # Smoothing factor
        if self.average_latency_ms == 0:
            self.average_latency_ms = new_latency_ms
        else:
            self.average_latency_ms = (
                alpha * new_latency_ms + (1 - alpha) * self.average_latency_ms
            )


@dataclass
class AudioBuffer:
    """Manages audio buffering for smooth streaming."""
    buffer: deque = field(default_factory=lambda: deque(maxlen=100))
    min_buffer_size: int = 5  # Minimum chunks before playback
    max_buffer_size: int = 100  # Maximum chunks to store
    is_buffering: bool = True
    buffer_lock: threading.Lock = field(default_factory=threading.Lock)

    def add_chunk(self, chunk: bytes) -> None:
        """Add audio chunk to buffer."""
        with self.buffer_lock:
            self.buffer.append(chunk)
            if len(self.buffer) >= self.min_buffer_size:
                self.is_buffering = False

    def get_chunk(self) -> Optional[bytes]:
        """Get audio chunk from buffer."""
        with self.buffer_lock:
            if not self.is_buffering and self.buffer:
                return self.buffer.popleft()
            return None

    def clear(self) -> None:
        """Clear the buffer."""
        with self.buffer_lock:
            self.buffer.clear()
            self.is_buffering = True


class PhonemeExtractor:
    """Extract phonemes from audio for jaw synchronization."""

    # Simplified phoneme to jaw position mapping
    PHONEME_JAW_MAP = {
        'silence': 0.0,
        'vowel_open': 0.8,   # a, o
        'vowel_mid': 0.5,    # e, i
        'vowel_closed': 0.3,  # u
        'consonant': 0.2,     # consonants
        'bilabial': 0.1,      # p, b, m
    }

    @staticmethod
    def extract_from_audio(
        audio_data: np.ndarray,
        sample_rate: int = 16000
    ) -> List[JawMovement]:
        """Extract jaw movements from audio data."""
        movements = []

        # Process in 10ms chunks
        chunk_size = int(sample_rate * 0.01)  # 10ms

        for i in range(0, len(audio_data), chunk_size):
            chunk = audio_data[i:i + chunk_size]
            if len(chunk) == 0:
                continue

            # Calculate features for phoneme detection
            # This is simplified - in production use a proper phoneme detector
            rms = np.sqrt(np.mean(chunk.astype(np.float32) ** 2))
            normalized_rms = min(1.0, rms / 16384.0)

            # Estimate phoneme type based on audio features
            # Simplified: using amplitude and zero-crossing rate
            zero_crossings = np.sum(np.diff(np.sign(chunk)) != 0)
            zcr = zero_crossings / len(chunk)

            # Map to jaw position
            if normalized_rms < 0.1:
                position = PhonemeExtractor.PHONEME_JAW_MAP['silence']
            elif zcr > 0.1:  # High frequency - consonants
                position = PhonemeExtractor.PHONEME_JAW_MAP['consonant']
            elif normalized_rms > 0.6:  # High energy - open vowels
                position = PhonemeExtractor.PHONEME_JAW_MAP['vowel_open']
            else:  # Mid energy - other vowels
                position = PhonemeExtractor.PHONEME_JAW_MAP['vowel_mid']

            movement = JawMovement(
                timestamp_ms=(i / sample_rate) * 1000,
                position=position
            )
            movements.append(movement)

        return movements


class ConnectionState(str, Enum):
    """Connection state enumeration."""
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    RECONNECTING = "reconnecting"
    FAILED = "failed"


class RealtimeEventType(str, Enum):
    """OpenAI Realtime API event types."""
    # Client events
    SESSION_UPDATE = "session.update"
    INPUT_AUDIO_BUFFER_APPEND = "input_audio_buffer.append"
    INPUT_AUDIO_BUFFER_COMMIT = "input_audio_buffer.commit"
    INPUT_AUDIO_BUFFER_CLEAR = "input_audio_buffer.clear"
    CONVERSATION_ITEM_CREATE = "conversation.item.create"
    CONVERSATION_ITEM_TRUNCATE = "conversation.item.truncate"
    CONVERSATION_ITEM_DELETE = "conversation.item.delete"
    RESPONSE_CREATE = "response.create"
    RESPONSE_CANCEL = "response.cancel"

    # Server events
    ERROR = "error"
    SESSION_CREATED = "session.created"
    SESSION_UPDATED = "session.updated"
    CONVERSATION_CREATED = "conversation.created"
    INPUT_AUDIO_BUFFER_COMMITTED = "input_audio_buffer.committed"
    INPUT_AUDIO_BUFFER_CLEARED = "input_audio_buffer.cleared"
    INPUT_AUDIO_BUFFER_SPEECH_STARTED = "input_audio_buffer.speech_started"
    INPUT_AUDIO_BUFFER_SPEECH_STOPPED = "input_audio_buffer.speech_stopped"
    CONVERSATION_ITEM_CREATED = "conversation.item.created"
    CONVERSATION_ITEM_INPUT_AUDIO_TRANSCRIPTION_COMPLETED = "conversation.item.input_audio_transcription.completed"
    CONVERSATION_ITEM_INPUT_AUDIO_TRANSCRIPTION_FAILED = "conversation.item.input_audio_transcription.failed"
    CONVERSATION_ITEM_TRUNCATED = "conversation.item.truncated"
    CONVERSATION_ITEM_DELETED = "conversation.item.deleted"
    RESPONSE_CREATED = "response.created"
    RESPONSE_DONE = "response.done"
    RESPONSE_OUTPUT_ITEM_ADDED = "response.output_item.added"
    RESPONSE_OUTPUT_ITEM_DONE = "response.output_item.done"
    RESPONSE_CONTENT_PART_ADDED = "response.content_part.added"
    RESPONSE_CONTENT_PART_DONE = "response.content_part.done"
    RESPONSE_TEXT_DELTA = "response.text.delta"
    RESPONSE_TEXT_DONE = "response.text.done"
    RESPONSE_AUDIO_TRANSCRIPT_DELTA = "response.audio_transcript.delta"
    RESPONSE_AUDIO_TRANSCRIPT_DONE = "response.audio_transcript.done"
    RESPONSE_AUDIO_DELTA = "response.audio.delta"
    RESPONSE_AUDIO_DONE = "response.audio.done"
    RESPONSE_FUNCTION_CALL_ARGUMENTS_DELTA = "response.function_call_arguments.delta"
    RESPONSE_FUNCTION_CALL_ARGUMENTS_DONE = "response.function_call_arguments.done"
    RATE_LIMITS_UPDATED = "rate_limits.updated"


class OpenAIRealtimeClient:
    """WebSocket client for OpenAI Realtime API with auto-reconnection and metrics."""

    def __init__(
        self,
        on_audio_received: Optional[Callable[[bytes], None]] = None,
        on_text_received: Optional[Callable[[str], None]] = None,
        on_speech_started: Optional[Callable[[], None]] = None,
        on_speech_stopped: Optional[Callable[[], None]] = None,
        on_connection_state_changed: Optional[Callable[[ConnectionState], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
        auto_reconnect: bool = True,
        max_reconnect_attempts: int = 5,
        reconnect_delay: float = 1.0,
    ):
        self.api_key = settings.openai.api_key.get_secret_value()
        self.ws_url = "wss://api.openai.com/v1/realtime"
        self.model = settings.openai.realtime_model

        # Callbacks
        self.on_audio_received = on_audio_received
        self.on_text_received = on_text_received
        self.on_speech_started = on_speech_started
        self.on_speech_stopped = on_speech_stopped
        self.on_connection_state_changed = on_connection_state_changed
        self.on_error = on_error

        # Connection settings
        self.auto_reconnect = auto_reconnect
        self.max_reconnect_attempts = max_reconnect_attempts
        self.reconnect_delay = reconnect_delay

        # State
        self.websocket: Optional[websockets.WebSocketClientProtocol] = None
        self.session_id: Optional[str] = None
        self.conversation: Optional[Conversation] = None
        self.connection_state = ConnectionState.DISCONNECTED
        self._running = False
        self._receive_task: Optional[asyncio.Task] = None
        self._reconnect_task: Optional[asyncio.Task] = None
        self._heartbeat_task: Optional[asyncio.Task] = None

        # Audio management
        self.audio_output_buffer = AudioBuffer()
        self.audio_input_buffer = bytearray()
        self.transcript_buffer = ""

        # Metrics
        self.metrics = ConnectionMetrics()

        # Phoneme timing for jaw sync
        self.phoneme_queue: asyncio.Queue[JawMovement] = asyncio.Queue()
        self.phoneme_extractor = PhonemeExtractor()

        # Request tracking for latency measurement
        self._pending_requests: Dict[str, float] = {}
        self._request_counter = 0

        # System prompt and emotional state
        self.system_prompt = settings.openai.system_prompt
        self.emotional_state: Optional[str] = None

        # Group conversation mode
        self.group_mode = False
        self.active_speakers: List[str] = []

    async def connect(self) -> None:
        """Connect to the OpenAI Realtime API with auto-reconnection."""
        await self._connect_with_retry()

    async def _connect_with_retry(self) -> None:
        """Internal connection with retry logic."""
        attempt = 0

        while attempt < self.max_reconnect_attempts:
            try:
                await self._establish_connection()

                # Reset reconnect attempts on successful connection
                self.metrics.reconnect_attempts = 0

                # Start background tasks
                self._start_background_tasks()

                return

            except Exception as e:
                attempt += 1
                self.metrics.reconnect_attempts = attempt

                logger.warning(
                    "connection_attempt_failed",
                    attempt=attempt,
                    max_attempts=self.max_reconnect_attempts,
                    error=str(e)
                )

                if attempt < self.max_reconnect_attempts:
                    delay = self.reconnect_delay * (2 ** (attempt - 1))  # Exponential backoff
                    await asyncio.sleep(min(delay, 30))  # Cap at 30 seconds
                else:
                    self._set_connection_state(ConnectionState.FAILED)
                    if self.on_error:
                        self.on_error(f"Failed to connect after {attempt} attempts")
                    raise

    async def _establish_connection(self) -> None:
        """Establish WebSocket connection."""
        self._set_connection_state(ConnectionState.CONNECTING)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "OpenAI-Beta": "realtime=v1"
        }

        self.websocket = await websockets.connect(
            f"{self.ws_url}?model={self.model}",
            extra_headers=headers,
            ping_interval=20,
            ping_timeout=10
        )

        self._running = True
        self.metrics.connected_at = datetime.now()

        # Start receive loop
        self._receive_task = asyncio.create_task(self._receive_loop())

        # Wait for session creation
        await self._wait_for_session()

        # Configure session
        await self._configure_session()

        self._set_connection_state(ConnectionState.CONNECTED)

        logger.info(
            "openai_realtime_connected",
            session_id=self.session_id,
            reconnect_attempts=self.metrics.reconnect_attempts
        )

    def _start_background_tasks(self) -> None:
        """Start background monitoring tasks."""
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

        if self.auto_reconnect and not self._reconnect_task:
            self._reconnect_task = asyncio.create_task(self._auto_reconnect_loop())

    def _set_connection_state(self, state: ConnectionState) -> None:
        """Update connection state and notify callback."""
        self.connection_state = state
        if self.on_connection_state_changed:
            self.on_connection_state_changed(state)

    async def disconnect(self) -> None:
        """Disconnect from the API and cleanup."""
        self._running = False
        self.auto_reconnect = False  # Prevent auto-reconnection

        # Cancel all background tasks
        tasks = [
            self._receive_task,
            self._heartbeat_task,
            self._reconnect_task
        ]

        for task in tasks:
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        if self.websocket:
            await self.websocket.close()

        self.metrics.disconnected_at = datetime.now()
        self._set_connection_state(ConnectionState.DISCONNECTED)

        # Clear buffers
        self.audio_output_buffer.clear()
        self.audio_input_buffer.clear()

        logger.info("openai_realtime_disconnected")

    async def _heartbeat_loop(self) -> None:
        """Send periodic heartbeats to maintain connection."""
        while self._running:
            try:
                await asyncio.sleep(30)  # Heartbeat every 30 seconds

                if self.websocket and not self.websocket.closed:
                    # Send a minimal event to keep connection alive
                    await self.websocket.ping()

            except Exception as e:
                logger.debug("heartbeat_failed", error=str(e))

    async def _auto_reconnect_loop(self) -> None:
        """Monitor connection and auto-reconnect if needed."""
        while self._running and self.auto_reconnect:
            try:
                await asyncio.sleep(5)  # Check every 5 seconds

                if self.websocket and self.websocket.closed:
                    logger.info("connection_lost_attempting_reconnect")
                    self._set_connection_state(ConnectionState.RECONNECTING)

                    await self._connect_with_retry()

            except Exception as e:
                logger.error("auto_reconnect_failed", error=str(e))

    async def start_conversation(
        self,
        scene_context: Optional[SceneContext] = None
    ) -> Conversation:
        """Start a new conversation."""
        self.conversation = Conversation(
            id=f"conv_{int(time.time())}",
            started_at=datetime.now(),
            participants=scene_context.people if scene_context else []
        )

        # Send initial system message with context
        system_content = self._build_system_prompt(scene_context)
        await self._send_message(system_content, role="system")

        return self.conversation

    async def send_audio_chunk(self, audio_data: bytes) -> None:
        """Send audio chunk to the API."""
        if self.connection_state != ConnectionState.CONNECTED:
            logger.warning("cannot_send_audio_not_connected")
            return

        try:
            # Track send time for latency measurement
            request_id = f"audio_{self._request_counter}"
            self._request_counter += 1
            self._pending_requests[request_id] = time.time()

            # Convert audio to base64
            audio_b64 = base64.b64encode(audio_data).decode('utf-8')

            # Append to input buffer
            await self._send_event({
                "type": RealtimeEventType.INPUT_AUDIO_BUFFER_APPEND,
                "audio": audio_b64
            })

            # Update metrics
            self.metrics.total_messages_sent += 1

        except Exception as e:
            self.metrics.total_errors += 1
            logger.error("send_audio_failed", error=str(e))
            if self.on_error:
                self.on_error(f"Failed to send audio: {str(e)}")

    async def receive_audio_chunk(self) -> Optional[bytes]:
        """Receive buffered audio chunk for playback."""
        return self.audio_output_buffer.get_chunk()

    async def commit_audio(self) -> None:
        """Commit the audio buffer to trigger processing."""
        if self.connection_state != ConnectionState.CONNECTED:
            return

        await self._send_event({
            "type": RealtimeEventType.INPUT_AUDIO_BUFFER_COMMIT
        })

    async def set_system_prompt(self, prompt: str) -> None:
        """Update the system prompt."""
        self.system_prompt = prompt

        if self.connection_state == ConnectionState.CONNECTED:
            # Update session with new system prompt
            await self._send_event({
                "type": RealtimeEventType.SESSION_UPDATE,
                "session": {
                    "instructions": prompt
                }
            })

            logger.info("system_prompt_updated", length=len(prompt))

    async def update_emotion_state(self, emotion: str) -> None:
        """Update the emotional state for context."""
        self.emotional_state = emotion

        # Append emotional context to system prompt
        emotional_context = f"\n\nCurrent emotional tone: {emotion}"
        updated_prompt = self.system_prompt + emotional_context

        await self.set_system_prompt(updated_prompt)

        logger.info("emotion_state_updated", emotion=emotion)

    async def get_transcript(self) -> str:
        """Get the current conversation transcript."""
        if not self.conversation:
            return ""

        transcript_lines = []
        for turn in self.conversation.turns:
            prefix = turn.role.upper()
            transcript_lines.append(f"{prefix}: {turn.content}")

        return "\n".join(transcript_lines)

    async def clear_context(self) -> None:
        """Clear conversation context and reset."""
        # Clear conversation history
        if self.conversation:
            self.conversation.turns.clear()

        # Clear transcript buffer
        self.transcript_buffer = ""

        # Clear audio buffers
        self.audio_output_buffer.clear()
        self.audio_input_buffer.clear()

        # Clear phoneme queue
        while not self.phoneme_queue.empty():
            try:
                self.phoneme_queue.get_nowait()
            except asyncio.QueueEmpty:
                break

        # Send clear message to API
        if self.connection_state == ConnectionState.CONNECTED:
            await self._send_event({
                "type": RealtimeEventType.INPUT_AUDIO_BUFFER_CLEAR
            })

        logger.info("context_cleared")

    def get_metrics(self) -> Dict[str, Any]:
        """Get current connection metrics."""
        uptime = None
        if self.metrics.connected_at:
            uptime = (datetime.now() - self.metrics.connected_at).total_seconds()

        return {
            "connection_state": self.connection_state,
            "session_id": self.session_id,
            "uptime_seconds": uptime,
            "reconnect_attempts": self.metrics.reconnect_attempts,
            "messages_sent": self.metrics.total_messages_sent,
            "messages_received": self.metrics.total_messages_received,
            "total_errors": self.metrics.total_errors,
            "average_latency_ms": self.metrics.average_latency_ms,
            "total_tokens": self.metrics.total_tokens_used,
            "total_audio_seconds": self.metrics.total_audio_seconds,
            "estimated_cost": self.metrics.total_cost
        }

    async def send_text(
        self,
        text: str,
        scene_context: Optional[SceneContext] = None
    ) -> None:
        """Send text message to the API."""
        if not self.is_connected:
            return

        # Add to conversation
        if self.conversation:
            turn = ConversationTurn(
                id=f"turn_{int(time.time())}",
                role="user",
                content=text,
                scene_context=scene_context
            )
            self.conversation.add_turn(turn)

        # Send to API
        await self._send_message(text, role="user")

    async def request_response(self) -> None:
        """Request a response from the model."""
        if not self.is_connected:
            return

        await self._send_event({
            "type": RealtimeEventType.RESPONSE_CREATE,
            "response": {
                "modalities": ["text", "audio"],
                "instructions": self._get_response_instructions()
            }
        })

    async def cancel_response(self) -> None:
        """Cancel the current response."""
        if not self.is_connected:
            return

        await self._send_event({
            "type": RealtimeEventType.RESPONSE_CANCEL
        })

    async def _wait_for_session(self) -> None:
        """Wait for session to be created."""
        timeout = 5.0
        start = time.time()

        while time.time() - start < timeout:
            if self.session_id:
                return
            await asyncio.sleep(0.1)

        raise TimeoutError("Session creation timeout")

    async def _configure_session(self) -> None:
        """Configure the session settings."""
        # Build session configuration
        session_config = {
            "modalities": ["text", "audio"],
            "instructions": self.system_prompt,
            "voice": settings.openai.voice if hasattr(settings.openai, 'voice') else "alloy",
            "input_audio_format": "pcm16",
            "output_audio_format": "pcm16",
            "input_audio_transcription": {
                "model": "whisper-1"
            },
            "turn_detection": {
                "type": "server_vad",
                "threshold": settings.audio.vad_threshold,
                "prefix_padding_ms": 300,
                "silence_duration_ms": int(settings.audio.silence_duration * 1000)
            },
            "tools": self._get_function_tools(),
            "tool_choice": "auto",
            "temperature": settings.openai.temperature,
            "max_response_output_tokens": settings.openai.max_tokens or 4096
        }

        # Apply group conversation settings if enabled
        if self.group_mode:
            session_config["turn_detection"]["silence_duration_ms"] = 1500  # Longer pauses for groups
            session_config["temperature"] = min(0.9, settings.openai.temperature + 0.1)  # More variety

        await self._send_event({
            "type": RealtimeEventType.SESSION_UPDATE,
            "session": session_config
        })

    async def _send_event(self, event: Dict[str, Any]) -> None:
        """Send an event to the API."""
        if self.websocket:
            await self.websocket.send(json.dumps(event))

    async def _send_message(self, content: str, role: str = "user") -> None:
        """Send a conversation message."""
        await self._send_event({
            "type": RealtimeEventType.CONVERSATION_ITEM_CREATE,
            "item": {
                "type": "message",
                "role": role,
                "content": [{
                    "type": "input_text",
                    "text": content
                }]
            }
        })

    async def _receive_loop(self) -> None:
        """Main loop for receiving events from the API."""
        while self._running and self.websocket:
            try:
                message = await self.websocket.recv()
                event = json.loads(message)

                # Update metrics
                self.metrics.total_messages_received += 1

                # Calculate latency if this is a response
                if event.get("response_id") in self._pending_requests:
                    send_time = self._pending_requests.pop(event["response_id"])
                    latency_ms = (time.time() - send_time) * 1000
                    self.metrics.update_latency(latency_ms)

                await self._handle_event(event)

            except websockets.ConnectionClosed:
                logger.warning("websocket_connection_closed")
                self._set_connection_state(ConnectionState.DISCONNECTED)

                # Attempt reconnection if enabled
                if self.auto_reconnect and self._running:
                    asyncio.create_task(self._connect_with_retry())
                break

            except Exception as e:
                self.metrics.total_errors += 1
                logger.error("receive_loop_error", error=str(e))
                if self.on_error:
                    self.on_error(f"Receive error: {str(e)}")
                await asyncio.sleep(0.1)

    async def _handle_event(self, event: Dict[str, Any]) -> None:
        """Handle an event from the API."""
        event_type = event.get("type")

        if event_type == RealtimeEventType.SESSION_CREATED:
            self.session_id = event["session"]["id"]

        elif event_type == RealtimeEventType.SESSION_UPDATED:
            logger.debug("session_updated", session_id=self.session_id)

        elif event_type == RealtimeEventType.INPUT_AUDIO_BUFFER_SPEECH_STARTED:
            if self.on_speech_started:
                self.on_speech_started()

        elif event_type == RealtimeEventType.INPUT_AUDIO_BUFFER_SPEECH_STOPPED:
            if self.on_speech_stopped:
                self.on_speech_stopped()

        elif event_type == RealtimeEventType.RESPONSE_AUDIO_DELTA:
            await self._handle_audio_delta(event)

        elif event_type == RealtimeEventType.RESPONSE_AUDIO_DONE:
            await self._handle_audio_done(event)

        elif event_type == RealtimeEventType.RESPONSE_TEXT_DELTA:
            await self._handle_text_delta(event)

        elif event_type == RealtimeEventType.RESPONSE_TEXT_DONE:
            await self._handle_text_done(event)

        elif event_type == RealtimeEventType.RESPONSE_AUDIO_TRANSCRIPT_DELTA:
            self.transcript_buffer += event.get("delta", "")

        elif event_type == RealtimeEventType.RESPONSE_DONE:
            await self._handle_response_done(event)

        elif event_type == RealtimeEventType.ERROR:
            logger.error("api_error", error=event.get("error"))

        elif event_type == RealtimeEventType.RATE_LIMITS_UPDATED:
            await self._handle_rate_limits(event)

    async def _handle_audio_delta(self, event: Dict[str, Any]) -> None:
        """Handle audio delta event with buffering and phoneme extraction."""
        audio_b64 = event.get("delta", "")
        if audio_b64:
            audio_bytes = base64.b64decode(audio_b64)

            # Add to output buffer for smooth playback
            self.audio_output_buffer.add_chunk(audio_bytes)

            # Stream audio to callback if buffer is ready
            if not self.audio_output_buffer.is_buffering and self.on_audio_received:
                chunk = self.audio_output_buffer.get_chunk()
                if chunk:
                    self.on_audio_received(chunk)

            # Generate jaw movements from audio using enhanced phoneme extraction
            await self._generate_jaw_movements_enhanced(audio_bytes)

    async def _handle_audio_done(self, event: Dict[str, Any]) -> None:
        """Handle audio done event."""
        # Flush any remaining buffered audio
        while not self.audio_output_buffer.is_buffering:
            chunk = self.audio_output_buffer.get_chunk()
            if chunk and self.on_audio_received:
                self.on_audio_received(chunk)
            else:
                break

        logger.debug("audio_complete", buffered_chunks=len(self.audio_output_buffer.buffer))

    async def _handle_text_delta(self, event: Dict[str, Any]) -> None:
        """Handle text delta event."""
        text = event.get("delta", "")
        if text and self.on_text_received:
            self.on_text_received(text)

    async def _handle_text_done(self, event: Dict[str, Any]) -> None:
        """Handle text done event."""
        text = event.get("text", "")

        # Add to conversation
        if self.conversation and text:
            turn = ConversationTurn(
                id=f"turn_{int(time.time())}",
                role="assistant",
                content=text
            )
            self.conversation.add_turn(turn)

    async def _handle_response_done(self, event: Dict[str, Any]) -> None:
        """Handle response done event with metrics tracking."""
        response = event.get("response", {})
        usage = response.get("usage", {})

        # Update metrics
        if usage:
            tokens = usage.get("total_tokens", 0)
            input_audio_seconds = usage.get("input_audio_seconds", 0)
            output_audio_seconds = usage.get("output_audio_seconds", 0)

            self.metrics.total_tokens_used += tokens
            self.metrics.total_audio_seconds += input_audio_seconds + output_audio_seconds

            # Calculate cost (approximate rates as of 2024)
            # Text: ~$0.01 per 1K tokens
            # Audio input: ~$0.006 per second
            # Audio output: ~$0.024 per second
            text_cost = tokens * 0.00001
            audio_input_cost = input_audio_seconds * 0.006
            audio_output_cost = output_audio_seconds * 0.024
            total_cost = text_cost + audio_input_cost + audio_output_cost

            self.metrics.total_cost += total_cost

            if self.conversation:
                self.conversation.total_cost += total_cost

            logger.info(
                "response_complete",
                tokens=tokens,
                input_audio_seconds=input_audio_seconds,
                output_audio_seconds=output_audio_seconds,
                cost=total_cost,
                total_cost=self.metrics.total_cost
            )

    async def _handle_rate_limits(self, event: Dict[str, Any]) -> None:
        """Handle rate limits update."""
        rate_limits = event.get("rate_limits", [])
        for limit in rate_limits:
            logger.warning("rate_limit_update",
                         name=limit.get("name"),
                         remaining=limit.get("remaining"),
                         reset_seconds=limit.get("reset_seconds"))

    async def _generate_jaw_movements_enhanced(self, audio_bytes: bytes) -> None:
        """Generate enhanced jaw movements from audio using phoneme extraction."""
        # Convert bytes to numpy array (assuming PCM16)
        audio_array = np.frombuffer(audio_bytes, dtype=np.int16)

        # Use enhanced phoneme extractor
        movements = self.phoneme_extractor.extract_from_audio(audio_array, sample_rate=16000)

        # Add movements to queue for synchronization
        for movement in movements:
            await self.phoneme_queue.put(movement)

    def _build_system_prompt(
        self,
        scene_context: Optional[SceneContext]
    ) -> str:
        """Build system prompt with current context."""
        base_prompt = settings.openai.system_prompt

        if not scene_context:
            return base_prompt

        # Add scene context
        context_parts = [base_prompt]

        if scene_context.people:
            people_desc = []
            for person in scene_context.people:
                desc = f"Person {person.id}"
                if person.costume_category:
                    desc += f" dressed as {person.costume_category.value}"
                if person.age_group:
                    desc += f" ({person.age_group.value})"
                people_desc.append(desc)

            context_parts.append(
                f"Current visitors: {', '.join(people_desc)}"
            )

        if scene_context.interaction_mode:
            context_parts.append(
                f"Interaction mode: {scene_context.interaction_mode}"
            )

        return "\n\n".join(context_parts)

    def _get_response_instructions(self) -> str:
        """Get dynamic response instructions based on context."""
        if self.conversation and self.conversation.participants:
            num_people = len(self.conversation.participants)
            if num_people == 1:
                return "Respond directly to the individual visitor."
            elif num_people <= 3:
                return "Address the small group with inclusive comments."
            else:
                return "Entertain the crowd with general spooky humor."

        return "Be spooky and entertaining."

    def set_group_mode(self, enabled: bool, speaker_ids: Optional[List[str]] = None) -> None:
        """Enable or disable group conversation mode."""
        self.group_mode = enabled
        if speaker_ids:
            self.active_speakers = speaker_ids

        logger.info(
            "group_mode_updated",
            enabled=enabled,
            speakers=len(self.active_speakers) if self.active_speakers else 0
        )

    async def add_speaker(self, speaker_id: str) -> None:
        """Add a speaker to the conversation."""
        if speaker_id not in self.active_speakers:
            self.active_speakers.append(speaker_id)

            # Update context if in group mode
            if self.group_mode and self.conversation:
                context_update = f"\n\nNew participant joined: {speaker_id}"
                await self.set_system_prompt(self.system_prompt + context_update)

    async def remove_speaker(self, speaker_id: str) -> None:
        """Remove a speaker from the conversation."""
        if speaker_id in self.active_speakers:
            self.active_speakers.remove(speaker_id)

            # Update context if in group mode
            if self.group_mode and self.conversation:
                context_update = f"\n\nParticipant left: {speaker_id}"
                await self.set_system_prompt(self.system_prompt + context_update)

    async def get_phoneme_movements(self, max_items: int = 10) -> List[JawMovement]:
        """Get queued phoneme movements for jaw sync."""
        movements = []
        for _ in range(max_items):
            try:
                movement = self.phoneme_queue.get_nowait()
                movements.append(movement)
            except asyncio.QueueEmpty:
                break
        return movements

    def _get_function_tools(self) -> List[Dict[str, Any]]:
        """Get function tools for the API."""
        return [
            {
                "type": "function",
                "name": "take_photo",
                "description": "Take a photo of the current visitors",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "reason": {
                            "type": "string",
                            "description": "Reason for taking the photo"
                        }
                    },
                    "required": ["reason"]
                }
            },
            {
                "type": "function",
                "name": "adjust_personality",
                "description": "Adjust personality mode based on audience",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "mode": {
                            "type": "string",
                            "enum": ["scary", "funny", "educational"],
                            "description": "Personality mode to switch to"
                        }
                    },
                    "required": ["mode"]
                }
            }
        ]