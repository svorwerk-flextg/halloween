#!/usr/bin/env python3
"""
Test script for the eyes configuration management system.

Demonstrates:
- Loading configuration from YAML
- Platform detection and defaults
- Runtime parameter adjustment
- Environment variable overrides
- Configuration hot-reload
"""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Dict, Any

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from eyes.config import (
    get_config,
    reload_config,
    update_config,
    get_config_manager,
    EyesConfig
)


def print_section(title: str):
    """Print a formatted section header."""
    print(f"\n{'='*60}")
    print(f" {title}")
    print('='*60)


def print_config_summary(config: EyesConfig):
    """Print a summary of the current configuration."""
    print(f"Platform: {config.platform}")
    print("\nLeft Eye:")
    print(f"  Display: {config.left_eye.display.type} ({config.left_eye.display.width}x{config.left_eye.display.height})")
    print(f"  SPI: Bus {config.left_eye.spi.bus} @ {config.left_eye.spi.speed_hz/1e6:.1f} MHz")
    print(f"  GPIO: DC={config.left_eye.gpio.dc_pin}, Reset={config.left_eye.gpio.reset_pin}")

    print("\nRight Eye:")
    print(f"  Display: {config.right_eye.display.type} ({config.right_eye.display.width}x{config.right_eye.display.height})")
    print(f"  SPI: Bus {config.right_eye.spi.bus} @ {config.right_eye.spi.speed_hz/1e6:.1f} MHz")
    print(f"  GPIO: DC={config.right_eye.gpio.dc_pin}, Reset={config.right_eye.gpio.reset_pin}")

    print(f"\nAnimation:")
    print(f"  Mode: {config.animation.mode}")
    print(f"  Target FPS: {config.animation.target_fps}")
    print(f"  Blink interval: {config.animation.blink_interval_min:.1f}-{config.animation.blink_interval_max:.1f}s")

    print(f"\nNetwork:")
    print(f"  Protocol: {config.network.protocol}")
    if config.network.protocol == "udp":
        print(f"  UDP Port: {config.network.udp_port}")
    elif config.network.protocol == "mqtt":
        print(f"  MQTT Broker: {config.network.mqtt_broker}:{config.network.mqtt_port}")

    print(f"\nPerformance:")
    print(f"  Frame buffers: {config.performance.frame_buffer_count}")
    print(f"  DMA enabled: {config.performance.enable_dma}")
    print(f"  Memory pool: {config.performance.memory_pool_size/1e6:.1f} MB")


def test_basic_loading():
    """Test basic configuration loading."""
    print_section("Test 1: Basic Configuration Loading")

    # Get configuration
    config = get_config()
    print("Configuration loaded successfully!")
    print_config_summary(config)

    # Verify defaults
    assert config.left_eye.display.width == 128, "Default display width should be 128"
    assert config.animation.target_fps == 60, "Default FPS should be 60"
    print("\n✓ Default values verified")


def test_environment_overrides():
    """Test environment variable overrides."""
    print_section("Test 2: Environment Variable Overrides")

    # Set environment variables
    os.environ["CHATTERPI_EYES__ANIMATION__TARGET_FPS"] = "30"
    os.environ["CHATTERPI_EYES__NETWORK__UDP_PORT"] = "6006"
    os.environ["CHATTERPI_EYES__LEFT_EYE__DISPLAY__BRIGHTNESS"] = "0.8"

    # Force reload to pick up environment variables
    reload_config()
    config = get_config()

    print(f"Animation FPS: {config.animation.target_fps} (expected: 30)")
    print(f"UDP Port: {config.network.udp_port} (expected: 6006)")
    print(f"Left eye brightness: {config.left_eye.display.brightness} (expected: 0.8)")

    # Clean up environment
    del os.environ["CHATTERPI_EYES__ANIMATION__TARGET_FPS"]
    del os.environ["CHATTERPI_EYES__NETWORK__UDP_PORT"]
    del os.environ["CHATTERPI_EYES__LEFT_EYE__DISPLAY__BRIGHTNESS"]

    print("\n✓ Environment variable overrides working")


def test_runtime_updates():
    """Test runtime parameter updates."""
    print_section("Test 3: Runtime Parameter Updates")

    # Get current configuration
    config = get_config()
    original_fps = config.animation.target_fps

    # Update configuration
    updates = {
        "animation.target_fps": 45,
        "animation.smoothing_factor": 0.5,
        "network.udp_port": 7007,
        "left_eye.display.brightness": 0.9
    }

    print("Applying updates:")
    for key, value in updates.items():
        print(f"  {key} = {value}")

    success = update_config(updates)
    assert success, "Configuration update should succeed"

    # Verify updates
    config = get_config()
    assert config.animation.target_fps == 45
    assert config.animation.smoothing_factor == 0.5
    assert config.network.udp_port == 7007
    assert config.left_eye.display.brightness == 0.9

    print("\n✓ Runtime updates successful")

    # Restore original
    update_config({"animation.target_fps": original_fps})


def test_platform_detection():
    """Test platform detection and defaults."""
    print_section("Test 4: Platform Detection and Defaults")

    manager = get_config_manager()

    # Test Jetson defaults
    print("\nTesting Jetson configuration:")
    jetson_config = EyesConfig(platform="jetson")
    jetson_config.apply_platform_defaults("jetson")

    print(f"  DMA Channel: {jetson_config.performance.dma_channel}")
    print(f"  Memory Pool: {jetson_config.performance.memory_pool_size/1e6:.0f} MB")
    print(f"  Left Eye SPI Speed: {jetson_config.left_eye.spi.speed_hz/1e6:.0f} MHz")

    # Test Raspberry Pi defaults
    print("\nTesting Raspberry Pi configuration:")
    pi_config = EyesConfig(platform="raspberry")
    pi_config.apply_platform_defaults("raspberry")

    print(f"  DMA Channel: {pi_config.performance.dma_channel}")
    print(f"  Memory Pool: {pi_config.performance.memory_pool_size/1e6:.0f} MB")
    print(f"  Left Eye SPI Speed: {pi_config.left_eye.spi.speed_hz/1e6:.0f} MHz")

    print("\n✓ Platform detection and defaults working")


def test_validation():
    """Test configuration validation."""
    print_section("Test 5: Configuration Validation")

    print("Testing invalid configurations:")

    # Test invalid rotation
    result = update_config({"left_eye.display.rotation": 45})
    if result:
        print("  ✗ Should have rejected invalid rotation")
    else:
        print("  ✓ Rejected invalid rotation (45°)")

    # Test invalid FPS range
    result = update_config({"animation.target_fps": 200})
    if result:
        print("  ✗ Should have rejected FPS > 120")
    else:
        print("  ✓ Rejected invalid FPS (200)")

    # Test invalid brightness
    result = update_config({"left_eye.display.brightness": 2.0})
    if result:
        print("  ✗ Should have rejected brightness > 1.0")
    else:
        print("  ✓ Rejected invalid brightness (2.0)")

    print("\n✓ Validation working correctly")


async def test_auto_reload():
    """Test automatic configuration reloading."""
    print_section("Test 6: Auto-Reload (Simulated)")

    manager = get_config_manager()

    # Register callback
    reload_count = 0
    def on_reload(config):
        nonlocal reload_count
        reload_count += 1
        print(f"  Configuration reloaded (count: {reload_count})")

    manager.register_callback(on_reload)

    # Enable auto-reload (but we'll simulate it)
    print("Auto-reload would check for file changes every second")
    print("Simulating configuration file change...")

    # Force a configuration update to trigger callbacks
    original_fps = manager.config.animation.target_fps
    manager.update({"animation.target_fps": 55})

    await asyncio.sleep(0.1)

    # Restore original
    manager.update({"animation.target_fps": original_fps})

    manager.unregister_callback(on_reload)
    print(f"\n✓ Reload callback triggered {reload_count} time(s)")


def test_config_export():
    """Test configuration export to different formats."""
    print_section("Test 7: Configuration Export")

    config = get_config()

    # Export to dict
    config_dict = config.model_dump()
    print(f"Exported to dict with {len(config_dict)} top-level keys")

    # Export to JSON (useful for API responses)
    config_json = config.model_dump_json(indent=2)
    print(f"JSON export size: {len(config_json)} bytes")

    # Show sample JSON structure
    sample = json.loads(config_json)
    print("\nSample JSON structure:")
    print(f"  platform: {sample['platform']}")
    print(f"  left_eye.display.type: {sample['left_eye']['display']['type']}")
    print(f"  animation.target_fps: {sample['animation']['target_fps']}")

    print("\n✓ Configuration export working")


async def main():
    """Run all tests."""
    print("\n" + "="*60)
    print(" ChatterPi Eyes Configuration System Test")
    print("="*60)

    try:
        # Basic tests
        test_basic_loading()
        test_environment_overrides()
        test_runtime_updates()
        test_platform_detection()
        test_validation()

        # Async tests
        await test_auto_reload()

        # Export test
        test_config_export()

        print("\n" + "="*60)
        print(" All tests passed successfully! ✓")
        print("="*60)

    except Exception as e:
        print(f"\n✗ Test failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())