"""
Debug CLI tool for ChatterPi eyes system.

Features:
- Interactive shell for system control
- Command history
- Tab completion
- Live metrics display
- Scriptable commands
"""

import asyncio
import cmd
import json
import os
import readline
import shlex
import sys
import time
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from datetime import datetime, timedelta

# Import debug tools
try:
    from .profiler import get_profiler, init_profiler
    from .inspector import get_inspector, init_inspector
    from .logger import get_logger, init_logger
except ImportError:
    # Handle imports when running as script
    sys.path.insert(0, str(Path(__file__).parent))
    from profiler import get_profiler, init_profiler
    from inspector import get_inspector, init_inspector
    from logger import get_logger, init_logger


class ChatterPiDebugCLI(cmd.Cmd):
    """
    Interactive debug CLI for ChatterPi eyes system.

    Commands:
    - System monitoring
    - Performance profiling
    - Event inspection
    - Configuration management
    - Real-time metrics
    """

    intro = """
╔═══════════════════════════════════════════════════════╗
║        ChatterPi Eyes Debug CLI v1.0                  ║
║   Type 'help' for commands or 'help <command>'        ║
╚═══════════════════════════════════════════════════════╝
    """
    prompt = 'chatterpi> '

    def __init__(self, event_bus=None, config_manager=None):
        """
        Initialize the debug CLI.

        Args:
            event_bus: Event bus instance
            config_manager: Configuration manager instance
        """
        super().__init__()

        # System components
        self.event_bus = event_bus
        self.config_manager = config_manager

        # Debug tools
        self.profiler = None
        self.inspector = None
        self.logger = None

        # Display settings
        self.auto_refresh = False
        self.refresh_interval = 1.0
        self._refresh_thread = None
        self._stop_refresh = threading.Event()

        # Command history
        self.history_file = Path.home() / '.chatterpi_debug_history'
        self._load_history()

        # Script mode
        self.script_mode = False
        self.script_output = []

    def _load_history(self) -> None:
        """Load command history."""
        if self.history_file.exists():
            readline.read_history_file(self.history_file)

    def _save_history(self) -> None:
        """Save command history."""
        readline.write_history_file(self.history_file)

    def preloop(self):
        """Initialize before command loop starts."""
        print("Initializing debug tools...")

        # Initialize profiler
        if not self.profiler:
            self.profiler = init_profiler(enable=False)
            print("✓ Profiler initialized (disabled)")

        # Initialize inspector
        if not self.inspector:
            self.inspector = init_inspector(
                event_bus=self.event_bus,
                config_manager=self.config_manager
            )
            print("✓ Inspector initialized")

        # Initialize logger
        if not self.logger:
            self.logger = init_logger(enable_console=False)
            print("✓ Logger initialized")

        print("\nReady for debugging!\n")

    def postloop(self):
        """Cleanup after command loop ends."""
        self._save_history()
        if self.auto_refresh:
            self._stop_auto_refresh()

    def emptyline(self):
        """Do nothing on empty line."""
        pass

    def do_exit(self, arg):
        """Exit the debug CLI."""
        print("Goodbye!")
        return True

    def do_quit(self, arg):
        """Exit the debug CLI."""
        return self.do_exit(arg)

    # ==================== Profiler Commands ====================

    def do_profiler(self, arg):
        """
        Profiler control commands.

        Usage:
            profiler start              - Start profiling
            profiler stop               - Stop profiling
            profiler status             - Show profiler status
            profiler metrics            - Show current metrics
            profiler summary            - Show performance summary
            profiler export [json|csv]  - Export profiler data
        """
        if not arg:
            print("Usage: profiler <start|stop|status|metrics|summary|export>")
            return

        args = shlex.split(arg)
        command = args[0]

        if command == 'start':
            if self.profiler:
                self.profiler.enabled = True
                self.profiler.start()
                print("✓ Profiler started")
            else:
                print("✗ Profiler not initialized")

        elif command == 'stop':
            if self.profiler:
                self.profiler.stop()
                self.profiler.enabled = False
                print("✓ Profiler stopped")

        elif command == 'status':
            if self.profiler:
                status = "enabled" if self.profiler.enabled else "disabled"
                print(f"Profiler: {status}")
            else:
                print("Profiler: not initialized")

        elif command == 'metrics':
            if self.profiler:
                metrics = self.profiler.get_current_metrics()
                self._print_metrics(metrics)
            else:
                print("✗ Profiler not initialized")

        elif command == 'summary':
            if self.profiler:
                summary = self.profiler.get_summary()
                self._print_json(summary)
            else:
                print("✗ Profiler not initialized")

        elif command == 'export':
            format = args[1] if len(args) > 1 else 'json'
            if self.profiler:
                path = self.profiler.export_metrics(format)
                print(f"✓ Exported to {path}")
            else:
                print("✗ Profiler not initialized")

        else:
            print(f"Unknown profiler command: {command}")

    def _print_metrics(self, metrics):
        """Print performance metrics."""
        print("\n═══ Performance Metrics ═══")
        print(f"FPS: {metrics.fps:.2f}")
        print(f"Frame Time: {metrics.frame_time:.2f}ms")
        print(f"CPU: {metrics.cpu_percent:.1f}%")
        print(f"Memory: {metrics.memory_rss:.1f}MB ({metrics.memory_percent:.1f}%)")
        print(f"Events/sec: {metrics.events_per_second:.1f}")
        print(f"SPI transfers/sec: {metrics.spi_transfers_per_second:.1f}")
        print(f"Threads: {metrics.thread_count}")
        print()

    # ==================== Inspector Commands ====================

    def do_inspect(self, arg):
        """
        System inspection commands.

        Usage:
            inspect state              - Show current system state
            inspect animation          - Show animation state
            inspect eyes              - Show eye positions
            inspect connections       - Show network connections
            inspect events [type]     - Show event history
            inspect statistics        - Show inspection statistics
            inspect export            - Export current state to JSON
        """
        if not arg:
            print("Usage: inspect <state|animation|eyes|connections|events|statistics|export>")
            return

        args = shlex.split(arg)
        command = args[0]

        if not self.inspector:
            print("✗ Inspector not initialized")
            return

        if command == 'state':
            state = self.inspector.get_current_state()
            self._print_json(state.to_dict())

        elif command == 'animation':
            state = self.inspector.get_current_state()
            print("\n═══ Animation State ═══")
            print(f"Animation: {state.animation.animation_name}")
            print(f"Playing: {state.animation.is_playing}")
            print(f"Frame: {state.animation.frame_number}/{state.animation.total_frames}")
            print()

        elif command == 'eyes':
            state = self.inspector.get_current_state()
            print("\n═══ Eye States ═══")
            for eye in [state.left_eye, state.right_eye]:
                print(f"\n{eye.eye_id.upper()} Eye:")
                print(f"  Position: ({eye.x:.2f}, {eye.y:.2f})")
                print(f"  Pupil Size: {eye.pupil_size:.2f}")
                print(f"  Eyelids: top={eye.eyelid_top:.2f}, bottom={eye.eyelid_bottom:.2f}")

        elif command == 'connections':
            state = self.inspector.get_current_state()
            print("\n═══ Network Connections ═══")
            for conn in state.connections:
                status_icon = "✓" if conn.status == "connected" else "✗"
                print(f"{status_icon} {conn.protocol}: {conn.local_address}:{conn.port}")
                print(f"  Status: {conn.status}")
                print(f"  Sent: {conn.bytes_sent} bytes")
                print(f"  Received: {conn.bytes_received} bytes")

        elif command == 'events':
            event_type = args[1] if len(args) > 1 else None
            events = self.inspector.get_event_history(event_type=event_type, limit=20)
            print(f"\n═══ Recent Events {'(' + event_type + ')' if event_type else ''} ═══")
            for event in events[-10:]:  # Show last 10
                timestamp = datetime.fromtimestamp(event.get('timestamp', 0))
                print(f"[{timestamp.strftime('%H:%M:%S')}] {event.get('type', 'unknown')}: {event.get('message', '')}")

        elif command == 'statistics':
            stats = self.inspector.get_statistics()
            print("\n═══ Inspector Statistics ═══")
            print(f"Uptime: {stats['uptime'] / 3600:.2f} hours")
            print(f"Total Events: {stats['total_events']}")
            print(f"Event Types: {stats['event_types']}")
            print(f"Connections: {stats['active_connections']}/{stats['connection_count']}")
            print(f"Errors: {stats['error_count']}")

        elif command == 'export':
            path = self.inspector.export_state()
            print(f"✓ State exported to {path}")

        else:
            print(f"Unknown inspect command: {command}")

    # ==================== Logger Commands ====================

    def do_log(self, arg):
        """
        Logging control commands.

        Usage:
            log level <DEBUG|INFO|WARNING|ERROR>  - Set log level
            log show [count] [level]              - Show recent logs
            log stats                             - Show logging statistics
            log export                             - Export logs to file
            log clear                              - Clear log buffer
        """
        if not arg:
            print("Usage: log <level|show|stats|export|clear>")
            return

        args = shlex.split(arg)
        command = args[0]

        if not self.logger:
            print("✗ Logger not initialized")
            return

        if command == 'level':
            if len(args) < 2:
                print("Usage: log level <DEBUG|INFO|WARNING|ERROR>")
                return
            level = args[1]
            self.logger.set_level(level)
            print(f"✓ Log level set to {level}")

        elif command == 'show':
            count = int(args[1]) if len(args) > 1 else 20
            level = args[2] if len(args) > 2 else None

            if level:
                import logging
                level = getattr(logging, level.upper())

            logs = self.logger.get_recent_logs(count=count, level=level)
            print(f"\n═══ Recent Logs ═══")
            for log in logs:
                timestamp = datetime.fromtimestamp(log['timestamp'])
                print(f"[{timestamp.strftime('%H:%M:%S')}] {log['level']}: {log['message']}")

        elif command == 'stats':
            stats = self.logger.get_statistics()
            print("\n═══ Logging Statistics ═══")
            print(f"Total Logs: {stats['total_logs']}")
            print(f"Logs/second: {stats['logs_per_second']:.2f}")
            print(f"Log Levels: {stats['level_counts']}")
            print(f"Log Directory: {stats['log_dir']}")

        elif command == 'export':
            path = self.logger.export_logs()
            print(f"✓ Logs exported to {path}")

        elif command == 'clear':
            self.logger.buffer.clear()
            print("✓ Log buffer cleared")

        else:
            print(f"Unknown log command: {command}")

    # ==================== Display Commands ====================

    def do_monitor(self, arg):
        """
        Start live monitoring display.

        Usage:
            monitor [interval]  - Start monitoring (default 1s interval)
            monitor stop        - Stop monitoring
        """
        if arg == 'stop':
            if self.auto_refresh:
                self._stop_auto_refresh()
                print("✓ Monitoring stopped")
            else:
                print("Monitoring not active")
            return

        interval = float(arg) if arg else 1.0
        self._start_auto_refresh(interval)
        print(f"✓ Monitoring started (refresh every {interval}s)")
        print("Press Ctrl+C to stop monitoring")

    def _start_auto_refresh(self, interval: float):
        """Start auto-refresh display."""
        self.auto_refresh = True
        self.refresh_interval = interval
        self._stop_refresh.clear()

        def refresh_loop():
            while not self._stop_refresh.is_set():
                self._display_dashboard()
                time.sleep(self.refresh_interval)

        self._refresh_thread = threading.Thread(target=refresh_loop, daemon=True)
        self._refresh_thread.start()

    def _stop_auto_refresh(self):
        """Stop auto-refresh display."""
        self.auto_refresh = False
        self._stop_refresh.set()
        if self._refresh_thread:
            self._refresh_thread.join(timeout=2)

    def _display_dashboard(self):
        """Display live dashboard."""
        # Clear screen (works on Unix-like systems)
        os.system('clear' if os.name == 'posix' else 'cls')

        print("╔═══════════════════════════════════════════════════════╗")
        print("║            ChatterPi Eyes Live Monitor                ║")
        print("╚═══════════════════════════════════════════════════════╝")
        print()

        # Performance metrics
        if self.profiler and self.profiler.enabled:
            metrics = self.profiler.get_current_metrics()
            print("📊 Performance")
            print(f"  FPS: {metrics.fps:.1f} | Frame: {metrics.frame_time:.1f}ms")
            print(f"  CPU: {metrics.cpu_percent:.1f}% | Memory: {metrics.memory_rss:.0f}MB")
            print()

        # System state
        if self.inspector:
            state = self.inspector.get_current_state()
            summary = self.inspector.get_summary()

            print("🎭 Animation")
            print(f"  {state.animation.animation_name} ({'playing' if state.animation.is_playing else 'stopped'})")
            print()

            print("👁️ Eyes")
            print(f"  Left:  ({state.left_eye.x:.2f}, {state.left_eye.y:.2f})")
            print(f"  Right: ({state.right_eye.x:.2f}, {state.right_eye.y:.2f})")
            print()

            print("🌐 Network")
            print(f"  Connections: {summary['network']['active_connections']}/{summary['network']['total_connections']}")
            print()

            print("📨 Events")
            print(f"  Total: {summary['events']['total']} | Types: {summary['events']['types']}")
            print()

        print(f"Last update: {datetime.now().strftime('%H:%M:%S')}")

    # ==================== Script Commands ====================

    def do_script(self, arg):
        """
        Run a script file with debug commands.

        Usage:
            script <filename>  - Run commands from file
        """
        if not arg:
            print("Usage: script <filename>")
            return

        script_file = Path(arg)
        if not script_file.exists():
            print(f"✗ Script file not found: {script_file}")
            return

        print(f"Running script: {script_file}")
        self.script_mode = True
        self.script_output = []

        with open(script_file) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    print(f"> {line}")
                    self.onecmd(line)

        self.script_mode = False

        # Save script output
        output_file = script_file.with_suffix('.out')
        with open(output_file, 'w') as f:
            f.write('\n'.join(self.script_output))
        print(f"✓ Script output saved to {output_file}")

    # ==================== Utility Methods ====================

    def _print_json(self, data: Any, indent: int = 2):
        """Print data as formatted JSON."""
        output = json.dumps(data, indent=indent, default=str)
        print(output)
        if self.script_mode:
            self.script_output.append(output)

    def do_clear(self, arg):
        """Clear the terminal screen."""
        os.system('clear' if os.name == 'posix' else 'cls')

    def do_help(self, arg):
        """Show help for commands."""
        if arg:
            # Show help for specific command
            super().do_help(arg)
        else:
            # Show command categories
            print("\n═══ Available Commands ═══\n")
            print("System Control:")
            print("  profiler  - Performance profiling")
            print("  inspect   - System state inspection")
            print("  log       - Logging control")
            print("  monitor   - Live monitoring display")
            print()
            print("Utilities:")
            print("  script    - Run script file")
            print("  clear     - Clear screen")
            print("  help      - Show this help")
            print("  exit/quit - Exit the CLI")
            print()
            print("Type 'help <command>' for detailed help on a command.")
            print()


def main():
    """Main entry point for CLI."""
    import argparse

    parser = argparse.ArgumentParser(description='ChatterPi Eyes Debug CLI')
    parser.add_argument(
        '--script',
        help='Script file to run on startup'
    )
    parser.add_argument(
        '--monitor',
        action='store_true',
        help='Start in monitoring mode'
    )
    parser.add_argument(
        '--profiler',
        action='store_true',
        help='Enable profiler on startup'
    )

    args = parser.parse_args()

    # Create and start CLI
    cli = ChatterPiDebugCLI()

    try:
        # Run startup commands
        if args.profiler:
            cli.onecmd('profiler start')

        if args.monitor:
            cli.onecmd('monitor')

        if args.script:
            cli.onecmd(f'script {args.script}')
        else:
            # Interactive mode
            cli.cmdloop()

    except KeyboardInterrupt:
        print("\n\nInterrupted by user")
        sys.exit(0)


if __name__ == '__main__':
    main()