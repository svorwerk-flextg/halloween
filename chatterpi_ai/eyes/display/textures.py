"""
Texture management system for ChatterPi eyes.

This module handles loading, caching, and managing textures for eye rendering
including iris, sclera, lid, and reflection textures with efficient memory usage.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional, Tuple, Any, List
from enum import Enum
import numpy as np
from PIL import Image

try:
    import moderngl
except ImportError:
    raise ImportError("ModernGL is required. Install with: pip install moderngl")

from ..core.events.bus import get_event_bus
from ..core.events.messages import EventCategory, EventPriority

logger = logging.getLogger(__name__)


class TextureType(Enum):
    """Types of eye textures."""
    IRIS = "iris"
    SCLERA = "sclera"
    LID = "lid"
    REFLECTION = "reflection"
    MASK = "mask"
    NORMAL = "normal"
    SPECULAR = "specular"


@dataclass
class TextureInfo:
    """Information about a loaded texture."""
    name: str
    texture_type: TextureType
    width: int
    height: int
    channels: int
    format: str
    mipmap_levels: int = 1
    last_used: float = 0.0
    reference_count: int = 0
    texture: Optional[moderngl.Texture] = None
    source_path: Optional[Path] = None


@dataclass
class TextureAtlas:
    """Texture atlas for efficient batching."""
    width: int
    height: int
    texture: moderngl.Texture
    regions: Dict[str, Tuple[int, int, int, int]] = field(default_factory=dict)
    used_space: int = 0


class TextureManager:
    """Manages textures for eye rendering."""

    def __init__(self, ctx: moderngl.Context, cache_dir: Optional[Path] = None):
        """
        Initialize texture manager.

        Args:
            ctx: ModernGL context
            cache_dir: Optional directory for texture cache
        """
        self.ctx = ctx
        self.cache_dir = cache_dir or Path.home() / ".chatterpi" / "texture_cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        # Texture storage
        self.textures: Dict[str, TextureInfo] = {}
        self.atlases: List[TextureAtlas] = []

        # Default textures
        self.default_textures: Dict[TextureType, moderngl.Texture] = {}

        # Configuration
        self.max_texture_size = min(
            self.ctx.max_texture_size,
            4096  # Reasonable limit for embedded systems
        )
        self.atlas_size = min(2048, self.max_texture_size)
        self.enable_mipmaps = True
        self.enable_compression = True

        # Memory management
        self.max_memory_mb = 128  # Maximum texture memory in MB
        self.current_memory_usage = 0

        # Event bus
        self.event_bus = get_event_bus()

        # Initialize default textures
        self._create_default_textures()

        logger.info(f"Texture manager initialized (max size: {self.max_texture_size})")

    def _create_default_textures(self):
        """Create default procedural textures."""
        # Default iris - radial gradient
        iris_data = self._generate_iris_texture(256, 256)
        self.default_textures[TextureType.IRIS] = self.ctx.texture(
            (256, 256), 4, iris_data.tobytes()
        )
        if self.enable_mipmaps:
            self.default_textures[TextureType.IRIS].build_mipmaps()

        # Default sclera - white with subtle veins
        sclera_data = self._generate_sclera_texture(256, 256)
        self.default_textures[TextureType.SCLERA] = self.ctx.texture(
            (256, 256), 4, sclera_data.tobytes()
        )
        if self.enable_mipmaps:
            self.default_textures[TextureType.SCLERA].build_mipmaps()

        # Default lid - gradient fade
        lid_data = self._generate_lid_texture(256, 256)
        self.default_textures[TextureType.LID] = self.ctx.texture(
            (256, 256), 4, lid_data.tobytes()
        )

        # Default reflection - simple highlight
        reflection_data = self._generate_reflection_texture(256, 256)
        self.default_textures[TextureType.REFLECTION] = self.ctx.texture(
            (256, 256), 4, reflection_data.tobytes()
        )

    def _generate_iris_texture(self, width: int, height: int) -> np.ndarray:
        """Generate procedural iris texture."""
        # Create coordinate grids
        x = np.linspace(-1, 1, width)
        y = np.linspace(-1, 1, height)
        xx, yy = np.meshgrid(x, y)

        # Radial distance from center
        radius = np.sqrt(xx**2 + yy**2)

        # Create iris pattern
        iris = np.zeros((height, width, 4), dtype=np.uint8)

        # Pupil (black center)
        pupil_mask = radius < 0.3
        iris[pupil_mask] = [0, 0, 0, 255]

        # Iris color (blue-green gradient)
        iris_mask = (radius >= 0.3) & (radius < 0.8)
        angle = np.arctan2(yy, xx)

        # Radial striations
        striations = np.sin(angle * 20) * 0.3 + 0.7

        # Color based on radius and striations
        iris[iris_mask, 0] = (50 + 50 * striations[iris_mask]).astype(np.uint8)  # R
        iris[iris_mask, 1] = (100 + 100 * striations[iris_mask]).astype(np.uint8)  # G
        iris[iris_mask, 2] = (150 + 50 * striations[iris_mask]).astype(np.uint8)  # B
        iris[iris_mask, 3] = 255  # A

        # Outer edge fade
        edge_mask = (radius >= 0.8) & (radius < 1.0)
        fade = 1.0 - (radius[edge_mask] - 0.8) / 0.2
        iris[edge_mask, 3] = (255 * fade).astype(np.uint8)

        return iris

    def _generate_sclera_texture(self, width: int, height: int) -> np.ndarray:
        """Generate procedural sclera texture."""
        sclera = np.ones((height, width, 4), dtype=np.uint8) * 255

        # Add subtle noise for realism
        noise = np.random.randn(height, width) * 5

        # Add subtle veins
        x = np.linspace(0, 10, width)
        y = np.linspace(0, 10, height)
        xx, yy = np.meshgrid(x, y)

        veins = np.sin(xx * 2) * np.cos(yy * 3) * 10

        # Apply to red channel for subtle pink veins
        sclera[:, :, 0] = np.clip(245 + veins + noise, 240, 255).astype(np.uint8)
        sclera[:, :, 1] = np.clip(245 + noise, 240, 255).astype(np.uint8)
        sclera[:, :, 2] = np.clip(245 + noise, 240, 255).astype(np.uint8)

        return sclera

    def _generate_lid_texture(self, width: int, height: int) -> np.ndarray:
        """Generate procedural eyelid texture."""
        lid = np.zeros((height, width, 4), dtype=np.uint8)

        # Vertical gradient for lid
        y_gradient = np.linspace(0, 1, height)

        for i in range(height):
            # Skin tone color
            lid[i, :, 0] = int(180 * (1 - y_gradient[i]))  # R
            lid[i, :, 1] = int(140 * (1 - y_gradient[i]))  # G
            lid[i, :, 2] = int(120 * (1 - y_gradient[i]))  # B
            lid[i, :, 3] = int(255 * (1 - y_gradient[i]**2))  # A (quadratic falloff)

        return lid

    def _generate_reflection_texture(self, width: int, height: int) -> np.ndarray:
        """Generate procedural reflection/highlight texture."""
        reflection = np.zeros((height, width, 4), dtype=np.uint8)

        # Create coordinate grids
        x = np.linspace(-1, 1, width)
        y = np.linspace(-1, 1, height)
        xx, yy = np.meshgrid(x, y)

        # Create highlight spots
        # Main highlight
        highlight1 = np.exp(-((xx - 0.3)**2 + (yy + 0.3)**2) * 10)

        # Secondary highlight
        highlight2 = np.exp(-((xx + 0.2)**2 + (yy - 0.2)**2) * 15) * 0.5

        # Combine highlights
        total_highlight = np.clip(highlight1 + highlight2, 0, 1)

        # Apply to texture
        reflection[:, :, 0] = (255 * total_highlight).astype(np.uint8)
        reflection[:, :, 1] = (255 * total_highlight).astype(np.uint8)
        reflection[:, :, 2] = (255 * total_highlight).astype(np.uint8)
        reflection[:, :, 3] = (255 * total_highlight * 0.7).astype(np.uint8)  # Semi-transparent

        return reflection

    async def load_texture(self, name: str, path: Path,
                          texture_type: TextureType,
                          generate_mipmaps: bool = True) -> TextureInfo:
        """
        Load a texture from file.

        Args:
            name: Unique name for the texture
            path: Path to texture file
            texture_type: Type of texture
            generate_mipmaps: Whether to generate mipmaps

        Returns:
            TextureInfo object
        """
        # Check if already loaded
        if name in self.textures:
            self.textures[name].reference_count += 1
            return self.textures[name]

        try:
            # Load image
            image = Image.open(path)

            # Convert to RGBA
            if image.mode != 'RGBA':
                image = image.convert('RGBA')

            # Resize if too large
            if image.width > self.max_texture_size or image.height > self.max_texture_size:
                scale = min(
                    self.max_texture_size / image.width,
                    self.max_texture_size / image.height
                )
                new_size = (
                    int(image.width * scale),
                    int(image.height * scale)
                )
                image = image.resize(new_size, Image.LANCZOS)

            # Convert to numpy array
            data = np.array(image, dtype=np.uint8)

            # Create texture
            texture = self.ctx.texture((image.width, image.height), 4, data.tobytes())

            # Generate mipmaps if requested
            if generate_mipmaps and self.enable_mipmaps:
                texture.build_mipmaps()

            # Set texture parameters
            texture.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
            texture.anisotropy = 4.0

            # Create texture info
            info = TextureInfo(
                name=name,
                texture_type=texture_type,
                width=image.width,
                height=image.height,
                channels=4,
                format="RGBA",
                mipmap_levels=texture.mipmap if generate_mipmaps else 1,
                texture=texture,
                source_path=path,
                reference_count=1
            )

            # Store texture
            self.textures[name] = info

            # Update memory usage
            self.current_memory_usage += (image.width * image.height * 4) / (1024 * 1024)

            # Publish event
            await self.event_bus.publish(
                "texture.loaded",
                data={
                    "name": name,
                    "type": texture_type.value,
                    "size": f"{image.width}x{image.height}"
                },
                category=EventCategory.DISPLAY,
                priority=EventPriority.LOW
            )

            logger.info(f"Loaded texture '{name}' ({image.width}x{image.height})")

            # Check memory limits
            if self.current_memory_usage > self.max_memory_mb:
                await self._evict_unused_textures()

            return info

        except Exception as e:
            logger.error(f"Failed to load texture '{name}': {e}")

            # Return default texture
            return self._get_default_texture_info(texture_type)

    def _get_default_texture_info(self, texture_type: TextureType) -> TextureInfo:
        """Get default texture info for a given type."""
        texture = self.default_textures.get(
            texture_type,
            self.default_textures[TextureType.SCLERA]
        )

        return TextureInfo(
            name=f"default_{texture_type.value}",
            texture_type=texture_type,
            width=256,
            height=256,
            channels=4,
            format="RGBA",
            texture=texture,
            reference_count=1
        )

    async def create_texture_atlas(self, textures: List[Tuple[str, Path, TextureType]]) -> TextureAtlas:
        """
        Create a texture atlas from multiple textures.

        Args:
            textures: List of (name, path, type) tuples

        Returns:
            TextureAtlas object
        """
        atlas_texture = self.ctx.texture((self.atlas_size, self.atlas_size), 4)
        atlas = TextureAtlas(
            width=self.atlas_size,
            height=self.atlas_size,
            texture=atlas_texture
        )

        # Packing algorithm (simple row packing)
        current_x = 0
        current_y = 0
        row_height = 0

        for name, path, texture_type in textures:
            # Load texture
            info = await self.load_texture(name, path, texture_type, generate_mipmaps=False)

            if info.texture is None:
                continue

            # Check if texture fits
            if current_x + info.width > self.atlas_size:
                # Move to next row
                current_x = 0
                current_y += row_height
                row_height = 0

            if current_y + info.height > self.atlas_size:
                logger.warning(f"Atlas full, skipping texture '{name}'")
                continue

            # Copy texture to atlas
            atlas_texture.write(
                info.texture.read(),
                viewport=(current_x, current_y, info.width, info.height)
            )

            # Store region
            atlas.regions[name] = (current_x, current_y, info.width, info.height)

            # Update position
            current_x += info.width
            row_height = max(row_height, info.height)
            atlas.used_space += info.width * info.height

        # Build mipmaps for atlas
        if self.enable_mipmaps:
            atlas_texture.build_mipmaps()

        self.atlases.append(atlas)

        logger.info(f"Created texture atlas ({len(atlas.regions)} textures, "
                   f"{atlas.used_space / (self.atlas_size * self.atlas_size) * 100:.1f}% used)")

        return atlas

    def get_texture(self, name: str) -> Optional[moderngl.Texture]:
        """Get a texture by name."""
        if name in self.textures:
            info = self.textures[name]
            info.last_used = asyncio.get_event_loop().time()
            return info.texture

        # Check atlases
        for atlas in self.atlases:
            if name in atlas.regions:
                return atlas.texture

        return None

    def get_atlas_region(self, name: str) -> Optional[Tuple[float, float, float, float]]:
        """
        Get normalized texture coordinates for a texture in an atlas.

        Returns:
            Tuple of (u_min, v_min, u_max, v_max) or None
        """
        for atlas in self.atlases:
            if name in atlas.regions:
                x, y, w, h = atlas.regions[name]
                return (
                    x / atlas.width,
                    y / atlas.height,
                    (x + w) / atlas.width,
                    (y + h) / atlas.height
                )
        return None

    async def preload_eye_set(self, eye_set_name: str, base_path: Path):
        """
        Preload a complete set of eye textures.

        Args:
            eye_set_name: Name of the eye set
            base_path: Base path containing texture files
        """
        texture_files = [
            ("iris", "iris.png", TextureType.IRIS),
            ("sclera", "sclera.png", TextureType.SCLERA),
            ("lid_upper", "lid_upper.png", TextureType.LID),
            ("lid_lower", "lid_lower.png", TextureType.LID),
            ("reflection", "reflection.png", TextureType.REFLECTION),
            ("mask", "mask.png", TextureType.MASK),
        ]

        loaded = []
        for name_suffix, filename, texture_type in texture_files:
            file_path = base_path / filename
            if file_path.exists():
                name = f"{eye_set_name}_{name_suffix}"
                await self.load_texture(name, file_path, texture_type)
                loaded.append(name)

        logger.info(f"Preloaded eye set '{eye_set_name}' ({len(loaded)} textures)")

        # Publish event
        await self.event_bus.publish(
            "texture.eye_set_loaded",
            data={
                "name": eye_set_name,
                "textures": loaded
            },
            category=EventCategory.DISPLAY,
            priority=EventPriority.LOW
        )

    async def _evict_unused_textures(self):
        """Evict least recently used textures to free memory."""
        # Sort textures by last used time
        sorted_textures = sorted(
            self.textures.items(),
            key=lambda x: x[1].last_used
        )

        # Evict until under memory limit
        for name, info in sorted_textures:
            if self.current_memory_usage <= self.max_memory_mb * 0.8:
                break

            if info.reference_count == 0:
                # Release texture
                if info.texture:
                    info.texture.release()

                # Update memory usage
                self.current_memory_usage -= (info.width * info.height * info.channels) / (1024 * 1024)

                # Remove from cache
                del self.textures[name]

                logger.info(f"Evicted texture '{name}' to free memory")

    def release_texture(self, name: str):
        """Release a texture reference."""
        if name in self.textures:
            info = self.textures[name]
            info.reference_count = max(0, info.reference_count - 1)

    def clear_cache(self):
        """Clear all cached textures."""
        for info in self.textures.values():
            if info.texture:
                info.texture.release()

        for atlas in self.atlases:
            atlas.texture.release()

        self.textures.clear()
        self.atlases.clear()
        self.current_memory_usage = 0

        logger.info("Texture cache cleared")

    def get_stats(self) -> Dict[str, Any]:
        """Get texture manager statistics."""
        return {
            "loaded_textures": len(self.textures),
            "atlases": len(self.atlases),
            "memory_usage_mb": self.current_memory_usage,
            "memory_limit_mb": self.max_memory_mb,
            "max_texture_size": self.max_texture_size,
            "atlas_size": self.atlas_size
        }

    def cleanup(self):
        """Clean up texture manager resources."""
        self.clear_cache()

        # Release default textures
        for texture in self.default_textures.values():
            texture.release()

        logger.info("Texture manager cleaned up")