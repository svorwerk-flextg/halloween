"""
Advanced logging system for ChatterPi eyes.

Features:
- Rotating file handler
- Structured logging (JSON)
- Remote log streaming
- Log level filtering
- Performance impact minimization
"""

import asyncio
import json
import logging
import logging.handlers
import os
import queue
import socket
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Callable, Union
import traceback

logger = logging.getLogger(__name__)


class StructuredLogRecord:
    """Structured log record with additional metadata."""

    def __init__(self, record: logging.LogRecord):
        """Initialize from a standard log record."""
        self.timestamp = record.created
        self.timestamp_str = datetime.fromtimestamp(record.created).isoformat()
        self.name = record.name
        self.level = record.levelname
        self.level_no = record.levelno
        self.message = record.getMessage()
        self.module = record.module
        self.function = record.funcName
        self.line = record.lineno
        self.thread = record.thread
        self.thread_name = record.threadName
        self.process = record.process

        # Add exception info if present
        if record.exc_info:
            self.exception = {
                'type': record.exc_info[0].__name__ if record.exc_info[0] else None,
                'message': str(record.exc_info[1]) if record.exc_info[1] else None,
                'traceback': traceback.format_exception(*record.exc_info) if record.exc_info else None
            }
        else:
            self.exception = None

        # Custom fields
        self.extra = {}
        for key, value in record.__dict__.items():
            if key not in ['name', 'msg', 'args', 'created', 'filename', 'funcName',
                          'levelname', 'levelno', 'lineno', 'module', 'msecs',
                          'message', 'pathname', 'process', 'processName',
                          'relativeCreated', 'stack_info', 'thread', 'threadName',
                          'exc_info', 'exc_text']:
                self.extra[key] = value

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        data = {
            'timestamp': self.timestamp,
            'timestamp_str': self.timestamp_str,
            'level': self.level,
            'level_no': self.level_no,
            'message': self.message,
            'logger': self.name,
            'module': self.module,
            'function': self.function,
            'line': self.line,
            'thread': self.thread,
            'thread_name': self.thread_name,
            'process': self.process
        }

        if self.exception:
            data['exception'] = self.exception

        if self.extra:
            data['extra'] = self.extra

        return data


class JSONFormatter(logging.Formatter):
    """JSON formatter for structured logging."""

    def format(self, record: logging.LogRecord) -> str:
        """Format log record as JSON."""
        structured_record = StructuredLogRecord(record)
        return json.dumps(structured_record.to_dict())


class MinimalJSONFormatter(logging.Formatter):
    """Minimal JSON formatter for performance."""

    def format(self, record: logging.LogRecord) -> str:
        """Format log record as minimal JSON."""
        return json.dumps({
            't': record.created,
            'l': record.levelname[0],  # First letter only
            'm': record.getMessage(),
            'n': record.name
        })


class AsyncRotatingFileHandler(logging.handlers.RotatingFileHandler):
    """Async-friendly rotating file handler with minimal blocking."""

    def __init__(self, *args, **kwargs):
        """Initialize with a queue for async writes."""
        super().__init__(*args, **kwargs)
        self._queue = queue.Queue(maxsize=10000)
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()
        self._running = True

    def emit(self, record: logging.LogRecord) -> None:
        """Queue the record for async writing."""
        try:
            self._queue.put_nowait(record)
        except queue.Full:
            # Drop the record if queue is full to prevent blocking
            pass

    def _worker(self) -> None:
        """Worker thread for writing logs."""
        while self._running:
            try:
                record = self._queue.get(timeout=1)
                super().emit(record)
            except queue.Empty:
                continue
            except Exception:
                pass  # Ignore errors in logging

    def close(self) -> None:
        """Close the handler."""
        self._running = False
        self._thread.join(timeout=5)
        super().close()


class RemoteLogHandler(logging.Handler):
    """Handler for streaming logs to a remote server."""

    def __init__(
        self,
        host: str = 'localhost',
        port: int = 9999,
        protocol: str = 'udp'
    ):
        """
        Initialize remote log handler.

        Args:
            host: Remote host
            port: Remote port
            protocol: 'udp' or 'tcp'
        """
        super().__init__()
        self.host = host
        self.port = port
        self.protocol = protocol
        self._socket = None
        self._connect()

    def _connect(self) -> None:
        """Connect to remote server."""
        try:
            if self.protocol == 'udp':
                self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            else:
                self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self._socket.connect((self.host, self.port))
        except Exception as e:
            logger.error(f"Failed to connect to remote log server: {e}")
            self._socket = None

    def emit(self, record: logging.LogRecord) -> None:
        """Send log record to remote server."""
        if not self._socket:
            return

        try:
            # Format as JSON
            structured_record = StructuredLogRecord(record)
            data = json.dumps(structured_record.to_dict()).encode('utf-8')

            # Send data
            if self.protocol == 'udp':
                self._socket.sendto(data, (self.host, self.port))
            else:
                # TCP - send with length prefix
                length = len(data).to_bytes(4, 'big')
                self._socket.send(length + data)

        except Exception:
            # Reconnect on error
            self._connect()

    def close(self) -> None:
        """Close the handler."""
        if self._socket:
            self._socket.close()


class CircularLogBuffer:
    """Circular buffer for recent logs."""

    def __init__(self, max_size: int = 10000):
        """
        Initialize circular buffer.

        Args:
            max_size: Maximum number of log records to retain
        """
        self.max_size = max_size
        self._buffer = deque(maxlen=max_size)
        self._lock = threading.Lock()

    def add(self, record: logging.LogRecord) -> None:
        """Add a log record to the buffer."""
        with self._lock:
            self._buffer.append(StructuredLogRecord(record))

    def get_recent(
        self,
        count: Optional[int] = None,
        level: Optional[int] = None,
        since: Optional[float] = None
    ) -> List[Dict[str, Any]]:
        """
        Get recent log records.

        Args:
            count: Maximum number of records to return
            level: Minimum log level to include
            since: Only return logs after this timestamp

        Returns:
            List of log records as dictionaries
        """
        with self._lock:
            records = list(self._buffer)

        # Filter by level
        if level is not None:
            records = [r for r in records if r.level_no >= level]

        # Filter by time
        if since is not None:
            records = [r for r in records if r.timestamp >= since]

        # Limit count
        if count is not None:
            records = records[-count:]

        return [r.to_dict() for r in records]

    def clear(self) -> None:
        """Clear the buffer."""
        with self._lock:
            self._buffer.clear()


class BufferLogHandler(logging.Handler):
    """Handler that stores logs in a circular buffer."""

    def __init__(self, buffer: CircularLogBuffer):
        """
        Initialize buffer handler.

        Args:
            buffer: Circular buffer instance
        """
        super().__init__()
        self.buffer = buffer

    def emit(self, record: logging.LogRecord) -> None:
        """Add record to buffer."""
        self.buffer.add(record)


class AdvancedLogger:
    """
    Advanced logging system with multiple output options.

    Features:
    - Rotating file logs
    - JSON structured logging
    - Remote log streaming
    - Circular buffer for recent logs
    - Performance-optimized handlers
    """

    def __init__(
        self,
        name: str = 'chatterpi_eyes',
        log_dir: Optional[Path] = None,
        level: Union[int, str] = logging.INFO,
        enable_file: bool = True,
        enable_console: bool = True,
        enable_json: bool = True,
        enable_remote: bool = False,
        remote_host: str = 'localhost',
        remote_port: int = 9999,
        max_bytes: int = 10 * 1024 * 1024,  # 10MB
        backup_count: int = 5,
        buffer_size: int = 10000
    ):
        """
        Initialize advanced logger.

        Args:
            name: Logger name
            log_dir: Directory for log files
            level: Logging level
            enable_file: Enable file logging
            enable_console: Enable console logging
            enable_json: Use JSON formatting
            enable_remote: Enable remote log streaming
            remote_host: Remote log server host
            remote_port: Remote log server port
            max_bytes: Max size per log file
            backup_count: Number of backup files
            buffer_size: Size of circular buffer
        """
        self.name = name
        self.log_dir = log_dir or Path('/tmp/chatterpi_logs')
        self.log_dir.mkdir(parents=True, exist_ok=True)

        # Convert string level to int if needed
        if isinstance(level, str):
            level = getattr(logging, level.upper())
        self.level = level

        # Create logger
        self.logger = logging.getLogger(name)
        self.logger.setLevel(level)
        self.logger.handlers.clear()  # Clear existing handlers

        # Create circular buffer
        self.buffer = CircularLogBuffer(buffer_size)

        # Setup handlers
        self._setup_handlers(
            enable_file=enable_file,
            enable_console=enable_console,
            enable_json=enable_json,
            enable_remote=enable_remote,
            remote_host=remote_host,
            remote_port=remote_port,
            max_bytes=max_bytes,
            backup_count=backup_count
        )

        # Performance metrics
        self._log_count = 0
        self._start_time = time.time()

    def _setup_handlers(
        self,
        enable_file: bool,
        enable_console: bool,
        enable_json: bool,
        enable_remote: bool,
        remote_host: str,
        remote_port: int,
        max_bytes: int,
        backup_count: int
    ) -> None:
        """Setup log handlers."""
        # Format strings
        if enable_json:
            formatter = JSONFormatter()
            minimal_formatter = MinimalJSONFormatter()
        else:
            formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            )
            minimal_formatter = logging.Formatter('%(levelname)s: %(message)s')

        # Console handler
        if enable_console:
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setLevel(self.level)
            console_handler.setFormatter(minimal_formatter)
            self.logger.addHandler(console_handler)

        # File handler
        if enable_file:
            log_file = self.log_dir / f"{self.name}.log"
            file_handler = AsyncRotatingFileHandler(
                log_file,
                maxBytes=max_bytes,
                backupCount=backup_count
            )
            file_handler.setLevel(self.level)
            file_handler.setFormatter(formatter)
            self.logger.addHandler(file_handler)

            # Error file handler
            error_file = self.log_dir / f"{self.name}_errors.log"
            error_handler = AsyncRotatingFileHandler(
                error_file,
                maxBytes=max_bytes,
                backupCount=backup_count
            )
            error_handler.setLevel(logging.ERROR)
            error_handler.setFormatter(formatter)
            self.logger.addHandler(error_handler)

        # Buffer handler (always enabled)
        buffer_handler = BufferLogHandler(self.buffer)
        buffer_handler.setLevel(logging.DEBUG)  # Capture all levels
        self.logger.addHandler(buffer_handler)

        # Remote handler
        if enable_remote:
            remote_handler = RemoteLogHandler(remote_host, remote_port)
            remote_handler.setLevel(self.level)
            self.logger.addHandler(remote_handler)

    def set_level(self, level: Union[int, str]) -> None:
        """
        Set logging level.

        Args:
            level: New logging level
        """
        if isinstance(level, str):
            level = getattr(logging, level.upper())

        self.level = level
        self.logger.setLevel(level)

        # Update handler levels
        for handler in self.logger.handlers:
            if not isinstance(handler, BufferLogHandler):
                handler.setLevel(level)

    def get_recent_logs(self, **kwargs) -> List[Dict[str, Any]]:
        """
        Get recent log entries from buffer.

        Args:
            **kwargs: Arguments for CircularLogBuffer.get_recent()

        Returns:
            List of log records
        """
        return self.buffer.get_recent(**kwargs)

    def export_logs(
        self,
        filepath: Optional[Path] = None,
        since: Optional[float] = None
    ) -> Path:
        """
        Export logs to file.

        Args:
            filepath: Output file path
            since: Export logs since this timestamp

        Returns:
            Path to exported file
        """
        if filepath is None:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filepath = self.log_dir / f"export_{timestamp}.json"

        logs = self.get_recent_logs(since=since)

        with open(filepath, 'w') as f:
            json.dump(logs, f, indent=2)

        return filepath

    def get_statistics(self) -> Dict[str, Any]:
        """Get logging statistics."""
        uptime = time.time() - self._start_time

        # Count logs by level
        recent_logs = self.get_recent_logs()
        level_counts = {}
        for log in recent_logs:
            level = log.get('level', 'UNKNOWN')
            level_counts[level] = level_counts.get(level, 0) + 1

        return {
            'uptime': uptime,
            'total_logs': len(recent_logs),
            'logs_per_second': len(recent_logs) / uptime if uptime > 0 else 0,
            'level_counts': level_counts,
            'log_dir': str(self.log_dir)
        }

    def create_child_logger(self, name: str) -> logging.Logger:
        """
        Create a child logger.

        Args:
            name: Child logger name

        Returns:
            Child logger instance
        """
        child_name = f"{self.name}.{name}"
        return logging.getLogger(child_name)

    def context_logger(self, **context):
        """
        Create a logger with context fields.

        Args:
            **context: Context fields to add to all logs

        Returns:
            Context manager that adds fields to logs
        """
        class ContextLogger:
            def __init__(self, parent_logger, context_fields):
                self.logger = parent_logger
                self.context = context_fields

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_val, exc_tb):
                pass

            def _log(self, level, msg, *args, **kwargs):
                extra = kwargs.get('extra', {})
                extra.update(self.context)
                kwargs['extra'] = extra
                getattr(self.logger, level)(msg, *args, **kwargs)

            def debug(self, msg, *args, **kwargs):
                self._log('debug', msg, *args, **kwargs)

            def info(self, msg, *args, **kwargs):
                self._log('info', msg, *args, **kwargs)

            def warning(self, msg, *args, **kwargs):
                self._log('warning', msg, *args, **kwargs)

            def error(self, msg, *args, **kwargs):
                self._log('error', msg, *args, **kwargs)

            def critical(self, msg, *args, **kwargs):
                self._log('critical', msg, *args, **kwargs)

        return ContextLogger(self.logger, context)


# Global logger instance
_global_logger: Optional[AdvancedLogger] = None


def get_logger() -> Optional[AdvancedLogger]:
    """Get the global logger instance."""
    return _global_logger


def set_logger(logger: AdvancedLogger) -> None:
    """Set the global logger instance."""
    global _global_logger
    _global_logger = logger


def init_logger(**kwargs) -> AdvancedLogger:
    """Initialize and return the global logger."""
    logger = AdvancedLogger(**kwargs)
    set_logger(logger)
    return logger