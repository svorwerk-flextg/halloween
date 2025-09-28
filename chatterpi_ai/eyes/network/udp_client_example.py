"""
UDP Client Example for ChatterPi Eyes Control

This example demonstrates how to control the ChatterPi eyes using various
UDP packet formats and commands.
"""

import json
import socket
import struct
import time
from typing import Dict, Any, Optional, Tuple

try:
    import msgpack
    HAS_MSGPACK = True
except ImportError:
    HAS_MSGPACK = False


class ChatterPiEyesClient:
    """
    Client for controlling ChatterPi eyes via UDP.

    Supports multiple protocols:
    - JSON (recommended for new applications)
    - MessagePack (efficient binary format)
    - Legacy binary (backward compatibility)
    """

    def __init__(self, host: str = '127.0.0.1', port: int = 5005,
                 protocol: str = 'json'):
        """
        Initialize the ChatterPi eyes client.

        Args:
            host: Server hostname or IP address
            port: Server UDP port (default: 5005)
            protocol: Protocol to use ('json', 'msgpack', or 'legacy')
        """
        self.host = host
        self.port = port
        self.protocol = protocol
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.settimeout(1.0)  # 1 second timeout for responses

    def send_command(self, command: Dict[str, Any]) -> bool:
        """
        Send a command to the server.

        Args:
            command: Command dictionary

        Returns:
            True if sent successfully
        """
        try:
            if self.protocol == 'json':
                packet = json.dumps(command).encode('utf-8')
            elif self.protocol == 'msgpack' and HAS_MSGPACK:
                packet = msgpack.packb(command)
            else:
                # Fallback to JSON
                packet = json.dumps(command).encode('utf-8')

            self.sock.sendto(packet, (self.host, self.port))
            return True
        except Exception as e:
            print(f"Error sending command: {e}")
            return False

    def send_batch(self, commands: list) -> bool:
        """
        Send multiple commands in a single packet.

        Args:
            commands: List of command dictionaries

        Returns:
            True if sent successfully
        """
        return self.send_command(commands)

    # Eye Control Methods

    def set_eye_position(self, x: float, y: float) -> bool:
        """
        Set eye position.

        Args:
            x: Horizontal position (-1.0 to 1.0, 0 is center)
            y: Vertical position (-1.0 to 1.0, 0 is center)

        Returns:
            True if sent successfully
        """
        return self.send_command({
            'command': 'eye_position',
            'x': x,
            'y': y
        })

    def set_eye_position_legacy(self, x: float, y: float) -> bool:
        """
        Set eye position using legacy format (backward compatibility).

        Args:
            x: Horizontal position (-1.0 to 1.0)
            y: Vertical position (-1.0 to 1.0)

        Returns:
            True if sent successfully
        """
        return self.send_command({
            'x': x,
            'y': y
        })

    def set_lid_position(self, upper: float = 1.0, lower: float = 0.0,
                        eye: str = 'both') -> bool:
        """
        Set eyelid positions.

        Args:
            upper: Upper lid position (0.0 = closed, 1.0 = open)
            lower: Lower lid position (0.0 = normal, 1.0 = raised)
            eye: Which eye ('left', 'right', or 'both')

        Returns:
            True if sent successfully
        """
        command = {
            'command': 'lid_position',
            'lid_upper': upper,
            'lid_lower': lower
        }
        if eye != 'both':
            command['eye'] = eye
        return self.send_command(command)

    def blink(self, eye: str = 'both', duration_ms: int = 100) -> bool:
        """
        Trigger a blink animation.

        Args:
            eye: Which eye to blink ('left', 'right', or 'both')
            duration_ms: Blink duration in milliseconds

        Returns:
            True if sent successfully
        """
        return self.send_command({
            'command': 'blink',
            'eye': eye,
            'action': 'blink',
            'duration_ms': duration_ms
        })

    def wink(self, eye: str = 'left', duration_ms: int = 200) -> bool:
        """
        Trigger a wink animation.

        Args:
            eye: Which eye to wink ('left' or 'right')
            duration_ms: Wink duration in milliseconds

        Returns:
            True if sent successfully
        """
        return self.blink(eye, duration_ms)

    # Emotion Control Methods

    def set_emotion(self, emotion: str, intensity: float = 1.0) -> bool:
        """
        Set emotional state.

        Args:
            emotion: Emotion name (e.g., 'happy', 'sad', 'surprised', 'angry', 'neutral')
            intensity: Emotion intensity (0.0 to 1.0)

        Returns:
            True if sent successfully
        """
        return self.send_command({
            'command': 'set_emotion',
            'emotion': emotion,
            'intensity': intensity
        })

    # Animation Control Methods

    def play_animation(self, animation: str) -> bool:
        """
        Play a named animation.

        Args:
            animation: Animation name

        Returns:
            True if sent successfully
        """
        return self.send_command({
            'command': 'play_animation',
            'animation': animation,
            'action': 'play'
        })

    def stop_animation(self, animation: Optional[str] = None) -> bool:
        """
        Stop an animation.

        Args:
            animation: Animation name (or None to stop all)

        Returns:
            True if sent successfully
        """
        command = {
            'command': 'play_animation',
            'action': 'stop'
        }
        if animation:
            command['animation'] = animation
        return self.send_command(command)

    def set_animation_speed(self, speed: float = 1.0) -> bool:
        """
        Set animation playback speed.

        Args:
            speed: Speed multiplier (1.0 = normal, 0.5 = half speed, 2.0 = double speed)

        Returns:
            True if sent successfully
        """
        return self.send_command({
            'command': 'set_animation_speed',
            'speed': speed
        })

    # Complex Movements

    def look_at(self, x: float, y: float, duration: float = 1.0) -> bool:
        """
        Smoothly look at a position.

        Args:
            x: Target horizontal position (-1.0 to 1.0)
            y: Target vertical position (-1.0 to 1.0)
            duration: Animation duration in seconds

        Returns:
            True if sent successfully
        """
        return self.send_command({
            'command': 'look_at',
            'x': x,
            'y': y,
            'duration': duration
        })

    def saccade(self, positions: list, interval: float = 0.1) -> bool:
        """
        Perform rapid eye movements between positions.

        Args:
            positions: List of (x, y) tuples
            interval: Time between movements in seconds

        Returns:
            True if sent successfully
        """
        commands = []
        for x, y in positions:
            commands.append({
                'command': 'eye_position',
                'x': x,
                'y': y,
                'delay_ms': int(interval * 1000)
            })
        return self.send_batch(commands)

    # Utility Methods

    def discover_server(self, timeout: float = 2.0) -> Optional[Tuple[str, int]]:
        """
        Discover ChatterPi server using broadcast.

        Args:
            timeout: Discovery timeout in seconds

        Returns:
            Tuple of (host, port) if found, None otherwise
        """
        discovery_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        discovery_sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        discovery_sock.settimeout(timeout)

        try:
            # Send discovery broadcast
            discovery_sock.sendto(b'CHTRDISC', ('255.255.255.255', 5006))

            # Wait for response
            data, addr = discovery_sock.recvfrom(1024)
            response = json.loads(data.decode('utf-8'))

            if response.get('type') == 'discovery_response':
                return (response.get('host', addr[0]), response.get('port', 5005))
        except socket.timeout:
            print("Discovery timeout - no server found")
        except Exception as e:
            print(f"Discovery error: {e}")
        finally:
            discovery_sock.close()

        return None

    def send_heartbeat(self) -> bool:
        """
        Send a heartbeat packet to maintain connection.

        Returns:
            True if sent successfully
        """
        try:
            packet = b'\xFF\x00\x00\x00\x00'
            self.sock.sendto(packet, (self.host, self.port))
            return True
        except Exception as e:
            print(f"Error sending heartbeat: {e}")
            return False

    def close(self):
        """Close the client socket."""
        self.sock.close()

    # Context manager support

    def __enter__(self):
        """Enter context manager."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Exit context manager."""
        self.close()


def demo_basic_control():
    """Demonstrate basic eye control."""
    print("=== Basic Eye Control Demo ===\n")

    with ChatterPiEyesClient() as client:
        print("1. Center eyes")
        client.set_eye_position(0, 0)
        time.sleep(1)

        print("2. Look left")
        client.set_eye_position(-0.7, 0)
        time.sleep(1)

        print("3. Look right")
        client.set_eye_position(0.7, 0)
        time.sleep(1)

        print("4. Look up")
        client.set_eye_position(0, 0.7)
        time.sleep(1)

        print("5. Look down")
        client.set_eye_position(0, -0.7)
        time.sleep(1)

        print("6. Back to center")
        client.set_eye_position(0, 0)
        time.sleep(1)

        print("7. Blink both eyes")
        client.blink()
        time.sleep(0.5)

        print("8. Wink left eye")
        client.wink('left')
        time.sleep(0.5)

        print("9. Wink right eye")
        client.wink('right')
        time.sleep(0.5)


def demo_emotions():
    """Demonstrate emotion control."""
    print("\n=== Emotion Control Demo ===\n")

    with ChatterPiEyesClient() as client:
        emotions = [
            ('neutral', 1.0),
            ('happy', 0.8),
            ('sad', 0.6),
            ('surprised', 1.0),
            ('angry', 0.7),
            ('neutral', 1.0)
        ]

        for emotion, intensity in emotions:
            print(f"Setting emotion: {emotion} (intensity: {intensity})")
            client.set_emotion(emotion, intensity)
            time.sleep(2)


def demo_animations():
    """Demonstrate animation control."""
    print("\n=== Animation Demo ===\n")

    with ChatterPiEyesClient() as client:
        animations = [
            'idle_look_around',
            'double_blink',
            'eye_roll',
            'cross_eyes'
        ]

        for animation in animations:
            print(f"Playing animation: {animation}")
            client.play_animation(animation)
            time.sleep(3)

        print("Stopping all animations")
        client.stop_animation()


def demo_complex_movements():
    """Demonstrate complex eye movements."""
    print("\n=== Complex Movement Demo ===\n")

    with ChatterPiEyesClient() as client:
        print("1. Smooth look-at animation")
        client.look_at(0.5, 0.3, duration=1.5)
        time.sleep(2)

        print("2. Saccadic movements (rapid jumps)")
        positions = [
            (-0.5, 0.5),
            (0.5, 0.5),
            (0.5, -0.5),
            (-0.5, -0.5),
            (0, 0)
        ]
        client.saccade(positions, interval=0.2)
        time.sleep(2)

        print("3. Figure-8 pattern")
        import math
        for t in range(100):
            angle = t * 0.1
            x = 0.5 * math.sin(angle)
            y = 0.5 * math.sin(2 * angle)
            client.set_eye_position(x, y)
            time.sleep(0.05)


def demo_discovery():
    """Demonstrate server discovery."""
    print("\n=== Server Discovery Demo ===\n")

    client = ChatterPiEyesClient()
    print("Searching for ChatterPi server...")

    server = client.discover_server()
    if server:
        host, port = server
        print(f"Found server at {host}:{port}")
        client.host = host
        client.port = port
        print("Sending test command...")
        client.set_eye_position(0, 0)
    else:
        print("No server found")

    client.close()


if __name__ == "__main__":
    import sys

    # Command-line argument handling
    if len(sys.argv) > 1:
        demo = sys.argv[1]
        if demo == 'basic':
            demo_basic_control()
        elif demo == 'emotions':
            demo_emotions()
        elif demo == 'animations':
            demo_animations()
        elif demo == 'complex':
            demo_complex_movements()
        elif demo == 'discovery':
            demo_discovery()
        elif demo == 'all':
            demo_basic_control()
            demo_emotions()
            demo_animations()
            demo_complex_movements()
        else:
            print(f"Unknown demo: {demo}")
            print("Available demos: basic, emotions, animations, complex, discovery, all")
    else:
        # Run basic demo by default
        print("ChatterPi Eyes UDP Client Demo")
        print("=" * 40)
        print("\nUsage: python udp_client_example.py [demo]")
        print("Available demos: basic, emotions, animations, complex, discovery, all")
        print("\nRunning basic demo...\n")
        demo_basic_control()