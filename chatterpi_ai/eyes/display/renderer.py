"""
GPU-accelerated renderer for ChatterPi eyes using ModernGL.

This module provides a high-performance OpenGL ES 3.1 compatible renderer
for dual eye displays with support for multiple resolutions and visual effects.
"""

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Optional, Tuple, Dict, Any, List
from pathlib import Path
import numpy as np

try:
    import moderngl
except ImportError:
    raise ImportError("ModernGL is required. Install with: pip install moderngl")

from ..core.events.bus import get_event_bus, EventBus
from ..core.events.messages import EventCategory, EventPriority, EventMessage

logger = logging.getLogger(__name__)


# Import configuration from central config system
from ..config.eyes_config import get_config, DisplayConfig, AnimationConfig, PerformanceConfig

@dataclass
class RenderConfig:
    """Configuration for the GPU renderer.

    This bridges the central configuration system with renderer-specific settings.
    """

    # Display configuration (from DisplayConfig)
    display_width: int = 128  # Width per eye (128 for OLED/TFT, 240 for IPS)
    display_height: int = 128  # Height per eye
    framebuffer_scale: int = 2  # 2x2 downsampling for antialiasing
    target_fps: int = 60  # From AnimationConfig

    # OpenGL configuration
    gl_version: tuple = (3, 1)  # OpenGL ES 3.1
    enable_vsync: bool = True
    enable_multisampling: bool = True
    samples: int = 4

    # Performance settings (from PerformanceConfig)
    enable_resource_pooling: bool = True  # Maps to enable_memory_pool
    max_framebuffers: int = 4  # Maps to frame_buffer_count
    enable_zero_copy: bool = True
    enable_async_readback: bool = True

    # Visual settings (from AnimationConfig)
    enable_effects: bool = True
    enable_bloom: bool = True
    bloom_intensity: float = 0.3
    enable_motion_blur: bool = False  # From AnimationConfig
    motion_blur_samples: int = 4

    # Debug settings
    enable_debug: bool = False
    enable_performance_overlay: bool = False

    @classmethod
    def from_config(cls, display_cfg: DisplayConfig = None,
                    animation_cfg: AnimationConfig = None,
                    performance_cfg: PerformanceConfig = None) -> 'RenderConfig':
        """Create RenderConfig from central configuration objects."""
        # Get global config if not provided
        if not display_cfg or not animation_cfg or not performance_cfg:
            global_config = get_config()
            display_cfg = display_cfg or global_config.left_eye.display
            animation_cfg = animation_cfg or global_config.animation
            performance_cfg = performance_cfg or global_config.performance

        return cls(
            display_width=display_cfg.width,
            display_height=display_cfg.height,
            target_fps=animation_cfg.target_fps,
            enable_resource_pooling=performance_cfg.enable_memory_pool,
            max_framebuffers=performance_cfg.frame_buffer_count,
            enable_motion_blur=animation_cfg.enable_motion_blur,
            # Other fields use defaults or can be extended
        )


class FramebufferPool:
    """Pool of reusable framebuffers for zero-copy operations."""

    def __init__(self, ctx: moderngl.Context, size: Tuple[int, int], max_buffers: int = 4):
        """Initialize framebuffer pool."""
        self.ctx = ctx
        self.size = size
        self.max_buffers = max_buffers
        self._pool: List[moderngl.Framebuffer] = []
        self._in_use: Dict[int, moderngl.Framebuffer] = {}
        self._next_id = 0

    def acquire(self) -> Tuple[int, moderngl.Framebuffer]:
        """Acquire a framebuffer from the pool."""
        if self._pool:
            fbo = self._pool.pop()
        else:
            # Create new framebuffer
            color_attachment = self.ctx.texture(self.size, 4)
            depth_attachment = self.ctx.depth_texture(self.size)
            fbo = self.ctx.framebuffer(
                color_attachments=[color_attachment],
                depth_attachment=depth_attachment
            )

        fb_id = self._next_id
        self._next_id += 1
        self._in_use[fb_id] = fbo
        return fb_id, fbo

    def release(self, fb_id: int):
        """Release a framebuffer back to the pool."""
        if fb_id in self._in_use:
            fbo = self._in_use.pop(fb_id)
            if len(self._pool) < self.max_buffers:
                # Clear framebuffer before returning to pool
                fbo.use()
                self.ctx.clear(0.0, 0.0, 0.0, 0.0)
                self._pool.append(fbo)
            else:
                # Release resources if pool is full
                fbo.release()

    def clear(self):
        """Clear all framebuffers."""
        for fbo in self._pool:
            fbo.release()
        for fbo in self._in_use.values():
            fbo.release()
        self._pool.clear()
        self._in_use.clear()


class EyeRenderer:
    """GPU-accelerated eye renderer using ModernGL."""

    def __init__(self, config: Optional[RenderConfig] = None, eye_side: str = "left"):
        """Initialize the eye renderer.

        Args:
            config: Optional RenderConfig. If None, loads from global config.
            eye_side: Which eye this renderer is for ("left" or "right")
        """
        if config is None:
            # Load from global configuration
            global_cfg = get_config()
            eye_cfg = global_cfg.left_eye if eye_side == "left" else global_cfg.right_eye
            self.config = RenderConfig.from_config(
                display_cfg=eye_cfg.display,
                animation_cfg=global_cfg.animation,
                performance_cfg=global_cfg.performance
            )
        else:
            self.config = config

        self.eye_side = eye_side
        self.event_bus = get_event_bus()

        # Initialize OpenGL context
        self.ctx = self._create_context()

        # Display dimensions
        self.eye_width = self.config.display_width
        self.eye_height = self.config.display_height
        self.fb_width = self.eye_width * self.config.framebuffer_scale
        self.fb_height = self.eye_height * self.config.framebuffer_scale

        # Create framebuffer pool
        self.fb_pool = FramebufferPool(
            self.ctx,
            (self.fb_width * 2, self.fb_height),  # Both eyes side by side
            self.config.max_framebuffers
        )

        # Shader programs
        self.programs: Dict[str, moderngl.Program] = {}
        self._load_shaders()

        # Rendering resources
        self.quad_vbo = self._create_quad()
        self.vao = self._create_vao()

        # Eye framebuffers
        self.left_eye_fbo: Optional[moderngl.Framebuffer] = None
        self.right_eye_fbo: Optional[moderngl.Framebuffer] = None
        self.composite_fbo: Optional[moderngl.Framebuffer] = None

        self._create_framebuffers()

        # Textures (will be managed by textures.py)
        self.textures: Dict[str, moderngl.Texture] = {}

        # Performance tracking
        self.frame_count = 0
        self.last_fps_time = time.perf_counter()
        self.current_fps = 0.0
        self.frame_time_ms = 0.0

        # Rendering state
        self.is_running = False
        self.render_task: Optional[asyncio.Task] = None

        logger.info(f"Eye renderer initialized: {self.eye_width}x{self.eye_height} @ {self.config.target_fps} FPS")

    def _create_context(self) -> moderngl.Context:
        """Create ModernGL context with OpenGL ES 3.1 compatibility."""
        try:
            # Create context with specific version
            ctx = moderngl.create_context(
                standalone=True,
                require=310  # OpenGL ES 3.1
            )

            # Configure context
            ctx.enable(moderngl.BLEND)
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA

            if self.config.enable_multisampling:
                ctx.enable(moderngl.MULTISAMPLE)

            logger.info(f"Created OpenGL context: {ctx.version_code}")
            return ctx

        except Exception as e:
            logger.error(f"Failed to create OpenGL context: {e}")
            raise

    def _load_shaders(self):
        """Load and compile shader programs."""
        shader_dir = Path(__file__).parent / "shaders"

        # Basic eye rendering shader
        self.programs['eye'] = self._load_shader_program(
            shader_dir / "eye.vert",
            shader_dir / "eye.frag"
        )

        # Downsample shader for antialiasing
        self.programs['downsample'] = self._load_shader_program(
            shader_dir / "downsample.vert",
            shader_dir / "downsample.frag"
        )

        # Composite shader for combining eyes
        self.programs['composite'] = self._load_shader_program(
            shader_dir / "composite.vert",
            shader_dir / "composite.frag"
        )

    def _load_shader_program(self, vertex_path: Path, fragment_path: Path) -> moderngl.Program:
        """Load and compile a shader program from files."""
        # For now, use inline shaders
        # In production, these would be loaded from the shader files

        if "eye" in str(vertex_path):
            vertex_shader = '''
                #version 300 es
                precision highp float;

                in vec2 in_position;
                in vec2 in_texcoord;

                out vec2 texcoord;

                uniform mat4 mvp_matrix;

                void main() {
                    gl_Position = mvp_matrix * vec4(in_position, 0.0, 1.0);
                    texcoord = in_texcoord;
                }
            '''

            fragment_shader = '''
                #version 300 es
                precision highp float;

                in vec2 texcoord;
                out vec4 fragColor;

                uniform sampler2D iris_texture;
                uniform sampler2D sclera_texture;
                uniform sampler2D lid_texture;
                uniform sampler2D reflection_texture;

                uniform float lid_position;
                uniform vec2 pupil_size;
                uniform vec2 iris_offset;
                uniform float brightness;

                void main() {
                    // Sample textures
                    vec4 sclera = texture(sclera_texture, texcoord);

                    // Apply iris with offset
                    vec2 iris_coord = (texcoord - 0.5 - iris_offset) / pupil_size + 0.5;
                    vec4 iris = texture(iris_texture, iris_coord);

                    // Blend iris over sclera
                    vec4 eye = mix(sclera, iris, iris.a * step(0.0, iris_coord.x) *
                                  step(iris_coord.x, 1.0) * step(0.0, iris_coord.y) *
                                  step(iris_coord.y, 1.0));

                    // Apply lid
                    float lid_mask = step(texcoord.y, lid_position);
                    vec4 lid = texture(lid_texture, texcoord);
                    eye = mix(eye, lid, lid_mask * lid.a);

                    // Add reflection
                    vec4 reflection = texture(reflection_texture, texcoord);
                    eye = eye + reflection * reflection.a * 0.3;

                    // Apply brightness
                    fragColor = vec4(eye.rgb * brightness, eye.a);
                }
            '''

        elif "downsample" in str(vertex_path):
            vertex_shader = '''
                #version 300 es
                precision highp float;

                in vec2 in_position;
                in vec2 in_texcoord;

                out vec2 texcoord;

                void main() {
                    gl_Position = vec4(in_position, 0.0, 1.0);
                    texcoord = in_texcoord;
                }
            '''

            fragment_shader = '''
                #version 300 es
                precision highp float;

                in vec2 texcoord;
                out vec4 fragColor;

                uniform sampler2D source;
                uniform vec2 texel_size;

                void main() {
                    // 2x2 box filter for downsampling
                    vec4 color = vec4(0.0);
                    color += texture(source, texcoord + vec2(-0.5, -0.5) * texel_size);
                    color += texture(source, texcoord + vec2( 0.5, -0.5) * texel_size);
                    color += texture(source, texcoord + vec2(-0.5,  0.5) * texel_size);
                    color += texture(source, texcoord + vec2( 0.5,  0.5) * texel_size);
                    fragColor = color * 0.25;
                }
            '''

        else:  # composite
            vertex_shader = '''
                #version 300 es
                precision highp float;

                in vec2 in_position;
                in vec2 in_texcoord;

                out vec2 texcoord;

                void main() {
                    gl_Position = vec4(in_position, 0.0, 1.0);
                    texcoord = in_texcoord;
                }
            '''

            fragment_shader = '''
                #version 300 es
                precision highp float;

                in vec2 texcoord;
                out vec4 fragColor;

                uniform sampler2D left_eye;
                uniform sampler2D right_eye;
                uniform float separation;

                void main() {
                    // Determine which eye based on x coordinate
                    if (texcoord.x < 0.5) {
                        // Left half - right eye (observer's perspective)
                        vec2 eye_coord = vec2((texcoord.x - separation) * 2.0, texcoord.y);
                        fragColor = texture(right_eye, eye_coord);
                    } else {
                        // Right half - left eye
                        vec2 eye_coord = vec2((texcoord.x - 0.5 + separation) * 2.0, texcoord.y);
                        fragColor = texture(left_eye, eye_coord);
                    }
                }
            '''

        return self.ctx.program(vertex=vertex_shader, fragment=fragment_shader)

    def _create_quad(self) -> moderngl.Buffer:
        """Create a quad vertex buffer for rendering."""
        vertices = np.array([
            # Position    Texcoord
            -1.0, -1.0,   0.0, 1.0,
             1.0, -1.0,   1.0, 1.0,
             1.0,  1.0,   1.0, 0.0,
            -1.0,  1.0,   0.0, 0.0,
        ], dtype='f4')

        return self.ctx.buffer(vertices.tobytes())

    def _create_vao(self) -> moderngl.VertexArray:
        """Create vertex array object for rendering."""
        program = self.programs.get('composite', self.programs['eye'])
        return self.ctx.vertex_array(
            program,
            [(self.quad_vbo, '2f 2f', 'in_position', 'in_texcoord')]
        )

    def _create_framebuffers(self):
        """Create framebuffers for rendering."""
        # Left eye framebuffer
        left_color = self.ctx.texture((self.fb_width, self.fb_height), 4)
        left_depth = self.ctx.depth_texture((self.fb_width, self.fb_height))
        self.left_eye_fbo = self.ctx.framebuffer(
            color_attachments=[left_color],
            depth_attachment=left_depth
        )

        # Right eye framebuffer
        right_color = self.ctx.texture((self.fb_width, self.fb_height), 4)
        right_depth = self.ctx.depth_texture((self.fb_width, self.fb_height))
        self.right_eye_fbo = self.ctx.framebuffer(
            color_attachments=[right_color],
            depth_attachment=right_depth
        )

        # Composite framebuffer (both eyes side by side)
        composite_color = self.ctx.texture((self.eye_width * 2, self.eye_height), 4)
        self.composite_fbo = self.ctx.framebuffer(
            color_attachments=[composite_color]
        )

    def render_eye(self, eye: str, eye_state: Dict[str, Any]):
        """Render a single eye to its framebuffer."""
        fbo = self.left_eye_fbo if eye == "left" else self.right_eye_fbo
        fbo.use()

        # Clear framebuffer
        self.ctx.clear(0.0, 0.0, 0.0, 1.0)

        # Set up eye shader
        program = self.programs['eye']
        program['brightness'].value = eye_state.get('brightness', 1.0)
        program['lid_position'].value = eye_state.get('lid_position', 1.0)
        program['pupil_size'].value = eye_state.get('pupil_size', (1.0, 1.0))
        program['iris_offset'].value = eye_state.get('iris_offset', (0.0, 0.0))

        # Set textures if available
        if 'iris_texture' in self.textures:
            self.textures['iris_texture'].use(location=0)
            program['iris_texture'].value = 0

        if 'sclera_texture' in self.textures:
            self.textures['sclera_texture'].use(location=1)
            program['sclera_texture'].value = 1

        # Render quad
        self.vao.render(moderngl.TRIANGLE_FAN, vertices=4)

    def downsample_eye(self, source_fbo: moderngl.Framebuffer,
                       target_size: Tuple[int, int]) -> moderngl.Texture:
        """Downsample eye framebuffer for antialiasing."""
        # Create temporary framebuffer for downsampled result
        target_texture = self.ctx.texture(target_size, 4)
        target_fbo = self.ctx.framebuffer(color_attachments=[target_texture])

        target_fbo.use()
        self.ctx.clear(0.0, 0.0, 0.0, 0.0)

        # Set up downsample shader
        program = self.programs['downsample']
        source_fbo.color_attachments[0].use(location=0)
        program['source'].value = 0
        program['texel_size'].value = (1.0 / self.fb_width, 1.0 / self.fb_height)

        # Render
        self.vao.render(moderngl.TRIANGLE_FAN, vertices=4)

        return target_texture

    def composite_eyes(self, left_texture: moderngl.Texture,
                      right_texture: moderngl.Texture):
        """Composite both eyes into final framebuffer."""
        self.composite_fbo.use()
        self.ctx.clear(0.0, 0.0, 0.0, 0.0)

        # Set up composite shader
        program = self.programs['composite']
        left_texture.use(location=0)
        right_texture.use(location=1)
        program['left_eye'].value = 0
        program['right_eye'].value = 1
        program['separation'].value = 0.0  # Adjust for eye separation

        # Render composite
        self.vao.render(moderngl.TRIANGLE_FAN, vertices=4)

    async def render_frame(self, eye_states: Dict[str, Dict[str, Any]]):
        """Render a complete frame with both eyes."""
        frame_start = time.perf_counter()

        # Render each eye
        self.render_eye("left", eye_states.get("left", {}))
        self.render_eye("right", eye_states.get("right", {}))

        # Downsample for antialiasing
        left_downsampled = self.downsample_eye(
            self.left_eye_fbo,
            (self.eye_width, self.eye_height)
        )
        right_downsampled = self.downsample_eye(
            self.right_eye_fbo,
            (self.eye_width, self.eye_height)
        )

        # Composite both eyes
        self.composite_eyes(left_downsampled, right_downsampled)

        # Read back pixels for display (zero-copy if possible)
        if self.config.enable_zero_copy:
            # Use pixel buffer object for async readback
            pixels = self._async_readback()
        else:
            pixels = self.composite_fbo.read(components=4)

        # Update performance metrics
        self.frame_count += 1
        frame_time = time.perf_counter() - frame_start
        self.frame_time_ms = frame_time * 1000

        # Calculate FPS
        current_time = time.perf_counter()
        if current_time - self.last_fps_time >= 1.0:
            self.current_fps = self.frame_count / (current_time - self.last_fps_time)
            self.frame_count = 0
            self.last_fps_time = current_time

            # Publish performance metrics
            await self.event_bus.publish(
                "renderer.performance",
                data={
                    "fps": self.current_fps,
                    "frame_time_ms": self.frame_time_ms,
                    "target_fps": self.config.target_fps
                },
                category=EventCategory.DISPLAY,
                priority=EventPriority.LOW
            )

        # Publish frame ready event
        await self.event_bus.publish(
            "renderer.frame_ready",
            data={
                "pixels": pixels,
                "width": self.eye_width * 2,
                "height": self.eye_height,
                "format": "RGBA"
            },
            category=EventCategory.DISPLAY,
            priority=EventPriority.HIGH
        )

        return pixels

    def _async_readback(self) -> bytes:
        """Perform async pixel readback using PBO."""
        # This would use pixel buffer objects for zero-copy readback
        # For now, use standard readback
        return self.composite_fbo.read(components=4)

    async def start(self):
        """Start the rendering loop."""
        if self.is_running:
            return

        self.is_running = True
        self.render_task = asyncio.create_task(self._render_loop())

        await self.event_bus.publish(
            "renderer.started",
            category=EventCategory.DISPLAY,
            priority=EventPriority.HIGH
        )

        logger.info("Renderer started")

    async def stop(self):
        """Stop the rendering loop."""
        if not self.is_running:
            return

        self.is_running = False

        if self.render_task:
            self.render_task.cancel()
            try:
                await self.render_task
            except asyncio.CancelledError:
                pass

        await self.event_bus.publish(
            "renderer.stopped",
            category=EventCategory.DISPLAY,
            priority=EventPriority.HIGH
        )

        logger.info("Renderer stopped")

    async def _render_loop(self):
        """Main rendering loop."""
        frame_duration = 1.0 / self.config.target_fps

        # Default eye states
        eye_states = {
            "left": {
                "brightness": 1.0,
                "lid_position": 1.0,
                "pupil_size": (1.0, 1.0),
                "iris_offset": (0.0, 0.0)
            },
            "right": {
                "brightness": 1.0,
                "lid_position": 1.0,
                "pupil_size": (1.0, 1.0),
                "iris_offset": (0.0, 0.0)
            }
        }

        while self.is_running:
            try:
                frame_start = time.perf_counter()

                # Listen for eye state updates
                # This would normally come from animation system

                # Render frame
                await self.render_frame(eye_states)

                # Frame rate limiting
                frame_time = time.perf_counter() - frame_start
                if frame_time < frame_duration:
                    await asyncio.sleep(frame_duration - frame_time)

            except Exception as e:
                logger.error(f"Render error: {e}")
                await asyncio.sleep(0.1)

    def set_texture(self, name: str, texture: moderngl.Texture):
        """Set a texture for rendering."""
        self.textures[name] = texture

    def update_config(self, **kwargs):
        """Update renderer configuration.

        Can accept either direct RenderConfig parameters or
        central config objects.
        """
        # Check for central config objects
        if 'display_config' in kwargs:
            display_cfg = kwargs.pop('display_config')
            kwargs['display_width'] = display_cfg.width
            kwargs['display_height'] = display_cfg.height

        if 'animation_config' in kwargs:
            animation_cfg = kwargs.pop('animation_config')
            kwargs['target_fps'] = animation_cfg.target_fps
            kwargs['enable_motion_blur'] = animation_cfg.enable_motion_blur

        if 'performance_config' in kwargs:
            perf_cfg = kwargs.pop('performance_config')
            kwargs['enable_resource_pooling'] = perf_cfg.enable_memory_pool
            kwargs['max_framebuffers'] = perf_cfg.frame_buffer_count

        # Apply remaining kwargs
        for key, value in kwargs.items():
            if hasattr(self.config, key):
                setattr(self.config, key, value)

    def get_stats(self) -> Dict[str, Any]:
        """Get renderer statistics."""
        return {
            "fps": self.current_fps,
            "frame_time_ms": self.frame_time_ms,
            "frame_count": self.frame_count,
            "resolution": f"{self.eye_width}x{self.eye_height}",
            "framebuffer_scale": self.config.framebuffer_scale,
            "gl_version": self.ctx.version_code
        }

    def cleanup(self):
        """Clean up renderer resources."""
        # Stop rendering
        if self.is_running:
            asyncio.create_task(self.stop())

        # Release framebuffers
        self.fb_pool.clear()

        if self.left_eye_fbo:
            self.left_eye_fbo.release()
        if self.right_eye_fbo:
            self.right_eye_fbo.release()
        if self.composite_fbo:
            self.composite_fbo.release()

        # Release textures
        for texture in self.textures.values():
            texture.release()

        # Release shader programs
        for program in self.programs.values():
            program.release()

        # Release buffers
        if self.quad_vbo:
            self.quad_vbo.release()
        if self.vao:
            self.vao.release()

        # Release context
        if self.ctx:
            self.ctx.release()

        logger.info("Renderer cleaned up")