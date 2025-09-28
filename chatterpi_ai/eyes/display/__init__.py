"""
ChatterPi Eyes Display Module - GPU-accelerated rendering system.

This module provides high-performance OpenGL ES 3.1 compatible rendering
for dual eye displays with support for multiple resolutions, textures,
and visual effects.
"""

from .renderer import EyeRenderer, RenderConfig, FramebufferPool
from .textures import TextureManager, TextureInfo, TextureType, TextureAtlas
from .effects import VisualEffects, EffectConfig, Particle

__all__ = [
    # Renderer
    'EyeRenderer',
    'RenderConfig',
    'FramebufferPool',

    # Textures
    'TextureManager',
    'TextureInfo',
    'TextureType',
    'TextureAtlas',

    # Effects
    'VisualEffects',
    'EffectConfig',
    'Particle'
]

# Version information
__version__ = '1.0.0'

# Default configurations
DEFAULT_OLED_CONFIG = RenderConfig(
    display_width=128,
    display_height=128,
    framebuffer_scale=2,
    target_fps=60,
    enable_effects=True
)

DEFAULT_IPS_CONFIG = RenderConfig(
    display_width=240,
    display_height=240,
    framebuffer_scale=2,
    target_fps=60,
    enable_effects=True,
    enable_bloom=True
)

def create_renderer(display_type: str = "oled") -> EyeRenderer:
    """
    Factory function to create a renderer with appropriate configuration.

    Args:
        display_type: Type of display ("oled", "tft", or "ips")

    Returns:
        Configured EyeRenderer instance
    """
    configs = {
        "oled": DEFAULT_OLED_CONFIG,
        "tft": DEFAULT_OLED_CONFIG,  # Same as OLED for 128x128 TFT
        "ips": DEFAULT_IPS_CONFIG
    }

    config = configs.get(display_type.lower(), DEFAULT_OLED_CONFIG)
    return EyeRenderer(config)