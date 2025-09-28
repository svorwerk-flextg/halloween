#!/usr/bin/env python3
"""
Center all servos to their initial positions.
Run this before mounting servo horns to ensure proper alignment.
"""

import sys
import time
import argparse
from typing import Dict

sys.path.append('/Users/StephenVorwerk/ChatterPi')

from chatterpi_ai.config.hardware_config import (
    PLATFORM, SERVO_CHANNELS, SERVO_SPECS, I2C_CONFIG
)


def center_servos(test_mode: bool = False):
    """Center all servos to their initial positions."""
    print("\n" + "="*60)
    print("🎯 ChatterPi Servo Centering Utility")
    print("="*60)
    print(f"Platform: {PLATFORM.value}")
    print(f"I2C Bus: {I2C_CONFIG.bus_number}")
    print(f"PCA9685 Address: 0x{I2C_CONFIG.pca9685_address:02X}\n")

    if test_mode:
        print("⚠️  TEST MODE - No actual servo movement")
        print("-"*60 + "\n")

    try:
        # Import servo libraries
        if not test_mode:
            from adafruit_pca9685 import PCA9685
            import busio
            import board

            # Initialize I2C
            if PLATFORM.value == "jetson":
                i2c = busio.I2C(board.SCL, board.SDA)  # Uses bus 0
            else:
                i2c = busio.I2C(board.SCL, board.SDA)  # Uses bus 1

            # Initialize PCA9685
            pca = PCA9685(i2c, address=I2C_CONFIG.pca9685_address)
            pca.frequency = 50  # 50Hz for servos

            print("✅ PCA9685 initialized successfully\n")
        else:
            pca = None

        # Center each servo
        print("Centering servos...")
        print("-"*60)

        for servo_name, channel in SERVO_CHANNELS.items():
            # Get servo specs
            if servo_name in SERVO_SPECS:
                spec = SERVO_SPECS[servo_name]
            elif 'eye' in servo_name:
                spec = SERVO_SPECS['eye_servo']
            elif 'eyelid' in servo_name:
                spec = SERVO_SPECS['eyelid_servo']
            else:
                print(f"⚠️  {servo_name:15} Ch{channel:2} - No spec found, skipping")
                continue

            initial_angle = spec['initial_angle']
            min_pulse = spec['min_pulse_us']
            max_pulse = spec['max_pulse_us']
            min_angle = spec['min_angle']
            max_angle = spec['max_angle']

            # Calculate pulse width for initial angle
            angle_range = max_angle - min_angle
            pulse_range = max_pulse - min_pulse
            normalized_angle = (initial_angle - min_angle) / angle_range
            pulse_us = min_pulse + (normalized_angle * pulse_range)

            # Convert to duty cycle (0-65535 for 16-bit PWM)
            # At 50Hz, period is 20ms (20000us)
            duty_cycle = int((pulse_us / 20000) * 65535)

            print(f"  {servo_name:15} Ch{channel:2}: {initial_angle:3}° "
                  f"({pulse_us:.0f}μs, duty:{duty_cycle})")

            if not test_mode and pca:
                # Set the servo position
                pca.channels[channel].duty_cycle = duty_cycle
                time.sleep(0.1)  # Small delay between servos

        print("\n" + "-"*60)
        print("✅ All servos centered to initial positions!")
        print("\n⚠️  IMPORTANT: Install servo horns NOW while servos are centered")
        print("   Then run test_servo_movement.py to verify ranges\n")

        if not test_mode and pca:
            # Keep servos powered for installation
            print("Servos will remain powered for 30 seconds...")
            print("Press Ctrl+C to exit early\n")

            for i in range(30, 0, -1):
                print(f"\r{i:2} seconds remaining...", end="")
                time.sleep(1)

            # Turn off all servos
            print("\n\nPowering down servos...")
            for channel in range(16):
                pca.channels[channel].duty_cycle = 0

            pca.deinit()

        print("\n✅ Complete!")

    except ImportError as e:
        print(f"\n❌ ERROR: Missing required library: {e}")
        print("\nInstall with:")
        print("  pip install adafruit-circuitpython-pca9685")
        sys.exit(1)

    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        print("\nTroubleshooting:")
        print("1. Check I2C is enabled: sudo raspi-config (RPi) or check /dev/i2c-* (Jetson)")
        print("2. Verify PCA9685 connection: sudo i2cdetect -y 1 (RPi) or -y 0 (Jetson)")
        print("3. Check wiring: SDA, SCL, VCC (3.3V), GND, V+ (5V servo power)")
        sys.exit(1)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Center all ChatterPi servos to initial positions"
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Test mode - calculate positions without moving servos"
    )
    args = parser.parse_args()

    try:
        center_servos(test_mode=args.test)
    except KeyboardInterrupt:
        print("\n\n⚠️  Centering cancelled by user")
        sys.exit(130)


if __name__ == "__main__":
    main()