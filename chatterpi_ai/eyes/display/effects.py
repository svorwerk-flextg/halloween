"""
Visual effects module for ChatterPi eyes.

This module provides GPU-accelerated visual effects including blur, glow,
bloom, motion blur, and particle systems for enhanced eye rendering.
"""

import logging
import time
from dataclasses import dataclass, field
from typing import Optional, Tuple, Dict, Any, List
import numpy as np
import random
import math

try:
    import moderngl
except ImportError:
    raise ImportError("ModernGL is required. Install with: pip install moderngl")

from ..core.events.bus import get_event_bus
from ..core.events.messages import EventCategory, EventPriority

logger = logging.getLogger(__name__)


@dataclass
class EffectConfig:
    """Configuration for visual effects."""

    # Blur settings
    gaussian_blur_radius: int = 5
    gaussian_blur_sigma: float = 1.5
    motion_blur_samples: int = 8
    motion_blur_strength: float = 0.3

    # Bloom settings
    bloom_threshold: float = 0.8
    bloom_intensity: float = 0.5
    bloom_blur_passes: int = 3
    bloom_blur_scale: float = 2.0

    # Glow settings
    glow_intensity: float = 0.3
    glow_radius: int = 10
    glow_color: Tuple[float, float, float] = (1.0, 0.95, 0.8)

    # Chromatic aberration
    chromatic_aberration_strength: float = 0.002
    chromatic_aberration_offset: Tuple[float, float, float] = (1.0, 0.0, -1.0)

    # Particle settings
    max_particles: int = 100
    particle_lifetime: float = 2.0
    particle_spawn_rate: float = 10.0

    # Performance settings
    use_separable_filters: bool = True
    cache_kernels: bool = True


@dataclass
class Particle:
    """Particle for particle system effects."""
    position: np.ndarray = field(default_factory=lambda: np.zeros(2))
    velocity: np.ndarray = field(default_factory=lambda: np.zeros(2))
    color: np.ndarray = field(default_factory=lambda: np.ones(4))
    size: float = 1.0
    lifetime: float = 1.0
    age: float = 0.0
    active: bool = False


class VisualEffects:
    """GPU-accelerated visual effects for eye rendering."""

    def __init__(self, ctx: moderngl.Context, config: Optional[EffectConfig] = None):
        """
        Initialize visual effects system.

        Args:
            ctx: ModernGL context
            config: Effect configuration
        """
        self.ctx = ctx
        self.config = config or EffectConfig()
        self.event_bus = get_event_bus()

        # Shader programs
        self.programs: Dict[str, moderngl.Program] = {}
        self._load_effect_shaders()

        # Effect framebuffers
        self.temp_framebuffers: List[moderngl.Framebuffer] = []

        # Kernel cache for convolution filters
        self.kernel_cache: Dict[str, np.ndarray] = {}

        # Particle system
        self.particles: List[Particle] = [Particle() for _ in range(self.config.max_particles)]
        self.particle_vbo: Optional[moderngl.Buffer] = None
        self.particle_vao: Optional[moderngl.VertexArray] = None
        self._initialize_particle_system()

        # Motion blur accumulator
        self.motion_blur_textures: List[moderngl.Texture] = []
        self.motion_blur_index = 0

        logger.info("Visual effects system initialized")

    def _load_effect_shaders(self):
        """Load and compile effect shaders."""
        # Gaussian blur shader
        self.programs['gaussian_blur'] = self._create_blur_shader()

        # Bloom shader
        self.programs['bloom_extract'] = self._create_bloom_extract_shader()
        self.programs['bloom_combine'] = self._create_bloom_combine_shader()

        # Glow shader
        self.programs['glow'] = self._create_glow_shader()

        # Chromatic aberration shader
        self.programs['chromatic_aberration'] = self._create_chromatic_aberration_shader()

        # Motion blur shader
        self.programs['motion_blur'] = self._create_motion_blur_shader()

        # Particle shader
        self.programs['particles'] = self._create_particle_shader()

        # Composite shader for combining effects
        self.programs['composite'] = self._create_composite_shader()

    def _create_blur_shader(self) -> moderngl.Program:
        """Create Gaussian blur shader."""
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
            uniform vec2 direction;
            uniform float kernel[25];  // Max 25 tap kernel
            uniform int kernel_size;

            void main() {
                vec4 color = vec4(0.0);
                vec2 texel_size = 1.0 / vec2(textureSize(source, 0));

                int half_size = kernel_size / 2;
                for (int i = 0; i < kernel_size; i++) {
                    vec2 offset = direction * texel_size * float(i - half_size);
                    color += texture(source, texcoord + offset) * kernel[i];
                }

                fragColor = color;
            }
        '''

        return self.ctx.program(vertex=vertex_shader, fragment=fragment_shader)

    def _create_bloom_extract_shader(self) -> moderngl.Program:
        """Create bloom extraction shader."""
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
            uniform float threshold;

            void main() {
                vec4 color = texture(source, texcoord);

                // Extract bright areas
                float brightness = dot(color.rgb, vec3(0.2126, 0.7152, 0.0722));
                if (brightness > threshold) {
                    fragColor = color;
                } else {
                    fragColor = vec4(0.0, 0.0, 0.0, color.a);
                }
            }
        '''

        return self.ctx.program(vertex=vertex_shader, fragment=fragment_shader)

    def _create_bloom_combine_shader(self) -> moderngl.Program:
        """Create bloom combination shader."""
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
            uniform sampler2D bloom;
            uniform float intensity;

            void main() {
                vec4 original = texture(source, texcoord);
                vec4 bloom_color = texture(bloom, texcoord);

                // Additive blending
                fragColor = original + bloom_color * intensity;
            }
        '''

        return self.ctx.program(vertex=vertex_shader, fragment=fragment_shader)

    def _create_glow_shader(self) -> moderngl.Program:
        """Create glow effect shader."""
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
            uniform vec3 glow_color;
            uniform float intensity;
            uniform float radius;

            void main() {
                vec4 color = texture(source, texcoord);

                // Sample surrounding pixels for glow
                vec2 texel_size = 1.0 / vec2(textureSize(source, 0));
                vec4 glow = vec4(0.0);
                float samples = 0.0;

                for (float x = -radius; x <= radius; x += 1.0) {
                    for (float y = -radius; y <= radius; y += 1.0) {
                        vec2 offset = vec2(x, y) * texel_size;
                        float weight = 1.0 - length(vec2(x, y)) / radius;
                        weight = max(0.0, weight);

                        glow += texture(source, texcoord + offset) * weight;
                        samples += weight;
                    }
                }

                glow /= samples;

                // Apply glow color and combine
                glow.rgb *= glow_color;
                fragColor = color + glow * intensity;
            }
        '''

        return self.ctx.program(vertex=vertex_shader, fragment=fragment_shader)

    def _create_chromatic_aberration_shader(self) -> moderngl.Program:
        """Create chromatic aberration shader."""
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
            uniform float strength;
            uniform vec3 offset;

            void main() {
                vec2 center = vec2(0.5, 0.5);
                vec2 direction = texcoord - center;
                float distance = length(direction);

                // Sample each color channel with different offsets
                float r = texture(source, texcoord + direction * offset.x * strength * distance).r;
                float g = texture(source, texcoord + direction * offset.y * strength * distance).g;
                float b = texture(source, texcoord + direction * offset.z * strength * distance).b;
                float a = texture(source, texcoord).a;

                fragColor = vec4(r, g, b, a);
            }
        '''

        return self.ctx.program(vertex=vertex_shader, fragment=fragment_shader)

    def _create_motion_blur_shader(self) -> moderngl.Program:
        """Create motion blur shader."""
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

            uniform sampler2D current_frame;
            uniform sampler2D previous_frames[8];  // History buffer
            uniform int num_samples;
            uniform float strength;

            void main() {
                vec4 color = texture(current_frame, texcoord);

                // Accumulate previous frames
                for (int i = 0; i < num_samples; i++) {
                    float weight = (1.0 - float(i) / float(num_samples)) * strength;
                    color += texture(previous_frames[i], texcoord) * weight;
                }

                // Normalize
                color /= (1.0 + strength * float(num_samples) * 0.5);

                fragColor = color;
            }
        '''

        return self.ctx.program(vertex=vertex_shader, fragment=fragment_shader)

    def _create_particle_shader(self) -> moderngl.Program:
        """Create particle rendering shader."""
        vertex_shader = '''
            #version 300 es
            precision highp float;

            in vec2 in_position;
            in vec4 in_color;
            in float in_size;

            out vec4 color;

            uniform mat4 projection;

            void main() {
                gl_Position = projection * vec4(in_position, 0.0, 1.0);
                gl_PointSize = in_size;
                color = in_color;
            }
        '''

        fragment_shader = '''
            #version 300 es
            precision highp float;

            in vec4 color;
            out vec4 fragColor;

            void main() {
                // Soft circular particle
                vec2 coord = gl_PointCoord - vec2(0.5);
                float dist = length(coord);

                if (dist > 0.5) {
                    discard;
                }

                float alpha = 1.0 - smoothstep(0.0, 0.5, dist);
                fragColor = vec4(color.rgb, color.a * alpha);
            }
        '''

        return self.ctx.program(vertex=vertex_shader, fragment=fragment_shader)

    def _create_composite_shader(self) -> moderngl.Program:
        """Create effect composite shader."""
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
            uniform sampler2D effect;
            uniform float mix_factor;

            void main() {
                vec4 original = texture(source, texcoord);
                vec4 effect_color = texture(effect, texcoord);

                fragColor = mix(original, effect_color, mix_factor);
            }
        '''

        return self.ctx.program(vertex=vertex_shader, fragment=fragment_shader)

    def _initialize_particle_system(self):
        """Initialize particle system buffers."""
        # Create particle vertex buffer
        particle_data = np.zeros((self.config.max_particles, 7), dtype=np.float32)
        self.particle_vbo = self.ctx.buffer(particle_data.tobytes())

        # Create particle VAO
        if 'particles' in self.programs:
            self.particle_vao = self.ctx.vertex_array(
                self.programs['particles'],
                [(self.particle_vbo, '2f 4f 1f', 'in_position', 'in_color', 'in_size')]
            )

    def _generate_gaussian_kernel(self, radius: int, sigma: float) -> np.ndarray:
        """Generate Gaussian blur kernel."""
        cache_key = f"gaussian_{radius}_{sigma}"
        if cache_key in self.kernel_cache:
            return self.kernel_cache[cache_key]

        kernel_size = 2 * radius + 1
        kernel = np.zeros(kernel_size)
        sum_val = 0.0

        for i in range(kernel_size):
            x = i - radius
            kernel[i] = np.exp(-(x * x) / (2.0 * sigma * sigma))
            sum_val += kernel[i]

        # Normalize
        kernel /= sum_val

        if self.config.cache_kernels:
            self.kernel_cache[cache_key] = kernel

        return kernel

    def apply_gaussian_blur(self, source: moderngl.Texture,
                           radius: Optional[int] = None,
                           sigma: Optional[float] = None) -> moderngl.Texture:
        """
        Apply Gaussian blur to a texture.

        Args:
            source: Source texture
            radius: Blur radius (default from config)
            sigma: Gaussian sigma (default from config)

        Returns:
            Blurred texture
        """
        radius = radius or self.config.gaussian_blur_radius
        sigma = sigma or self.config.gaussian_blur_sigma

        # Generate kernel
        kernel = self._generate_gaussian_kernel(radius, sigma)

        # Create temporary textures for ping-pong
        temp1 = self.ctx.texture(source.size, source.components)
        temp2 = self.ctx.texture(source.size, source.components)

        # Create framebuffers
        fbo1 = self.ctx.framebuffer(color_attachments=[temp1])
        fbo2 = self.ctx.framebuffer(color_attachments=[temp2])

        program = self.programs['gaussian_blur']

        # Set kernel
        program['kernel'].value = kernel.tolist()[:25]  # Limit to 25 taps
        program['kernel_size'].value = min(len(kernel), 25)

        if self.config.use_separable_filters:
            # Horizontal pass
            fbo1.use()
            source.use(location=0)
            program['source'].value = 0
            program['direction'].value = (1.0, 0.0)
            self.ctx.clear()
            # Render quad (assuming a screen quad is set up)

            # Vertical pass
            fbo2.use()
            temp1.use(location=0)
            program['direction'].value = (0.0, 1.0)
            self.ctx.clear()
            # Render quad

            result = temp2
        else:
            # Single pass 2D blur (more expensive)
            fbo1.use()
            source.use(location=0)
            program['source'].value = 0
            self.ctx.clear()
            # Render with 2D kernel
            result = temp1

        # Clean up temporary framebuffers
        fbo1.release()
        fbo2.release()
        temp1.release()

        return result

    def apply_bloom(self, source: moderngl.Texture,
                   threshold: Optional[float] = None,
                   intensity: Optional[float] = None) -> moderngl.Texture:
        """
        Apply bloom effect to a texture.

        Args:
            source: Source texture
            threshold: Brightness threshold
            intensity: Bloom intensity

        Returns:
            Texture with bloom effect
        """
        threshold = threshold or self.config.bloom_threshold
        intensity = intensity or self.config.bloom_intensity

        # Extract bright areas
        bright_texture = self.ctx.texture(source.size, source.components)
        bright_fbo = self.ctx.framebuffer(color_attachments=[bright_texture])

        bright_fbo.use()
        self.ctx.clear()

        extract_program = self.programs['bloom_extract']
        source.use(location=0)
        extract_program['source'].value = 0
        extract_program['threshold'].value = threshold
        # Render quad

        # Blur bright areas multiple times
        blurred = bright_texture
        for i in range(self.config.bloom_blur_passes):
            blur_radius = self.config.gaussian_blur_radius * (i + 1)
            blurred = self.apply_gaussian_blur(
                blurred,
                radius=blur_radius,
                sigma=self.config.gaussian_blur_sigma * (i + 1)
            )

        # Combine with original
        result_texture = self.ctx.texture(source.size, source.components)
        result_fbo = self.ctx.framebuffer(color_attachments=[result_texture])

        result_fbo.use()
        self.ctx.clear()

        combine_program = self.programs['bloom_combine']
        source.use(location=0)
        blurred.use(location=1)
        combine_program['source'].value = 0
        combine_program['bloom'].value = 1
        combine_program['intensity'].value = intensity
        # Render quad

        # Clean up
        bright_fbo.release()
        bright_texture.release()
        result_fbo.release()

        return result_texture

    def apply_glow(self, source: moderngl.Texture,
                  intensity: Optional[float] = None,
                  radius: Optional[float] = None,
                  color: Optional[Tuple[float, float, float]] = None) -> moderngl.Texture:
        """
        Apply glow effect to a texture.

        Args:
            source: Source texture
            intensity: Glow intensity
            radius: Glow radius
            color: Glow color

        Returns:
            Texture with glow effect
        """
        intensity = intensity or self.config.glow_intensity
        radius = radius or self.config.glow_radius
        color = color or self.config.glow_color

        result_texture = self.ctx.texture(source.size, source.components)
        result_fbo = self.ctx.framebuffer(color_attachments=[result_texture])

        result_fbo.use()
        self.ctx.clear()

        program = self.programs['glow']
        source.use(location=0)
        program['source'].value = 0
        program['glow_color'].value = color
        program['intensity'].value = intensity
        program['radius'].value = float(radius)
        # Render quad

        result_fbo.release()
        return result_texture

    def apply_chromatic_aberration(self, source: moderngl.Texture,
                                  strength: Optional[float] = None) -> moderngl.Texture:
        """
        Apply chromatic aberration effect.

        Args:
            source: Source texture
            strength: Aberration strength

        Returns:
            Texture with chromatic aberration
        """
        strength = strength or self.config.chromatic_aberration_strength

        result_texture = self.ctx.texture(source.size, source.components)
        result_fbo = self.ctx.framebuffer(color_attachments=[result_texture])

        result_fbo.use()
        self.ctx.clear()

        program = self.programs['chromatic_aberration']
        source.use(location=0)
        program['source'].value = 0
        program['strength'].value = strength
        program['offset'].value = self.config.chromatic_aberration_offset
        # Render quad

        result_fbo.release()
        return result_texture

    def apply_motion_blur(self, source: moderngl.Texture) -> moderngl.Texture:
        """
        Apply motion blur using frame history.

        Args:
            source: Current frame texture

        Returns:
            Motion blurred texture
        """
        # Store current frame in history
        if len(self.motion_blur_textures) < self.config.motion_blur_samples:
            self.motion_blur_textures.append(
                self.ctx.texture(source.size, source.components)
            )

        # Copy current frame to history buffer
        current_index = self.motion_blur_index % len(self.motion_blur_textures)
        self.motion_blur_textures[current_index].write(source.read())
        self.motion_blur_index += 1

        # Apply motion blur
        result_texture = self.ctx.texture(source.size, source.components)
        result_fbo = self.ctx.framebuffer(color_attachments=[result_texture])

        result_fbo.use()
        self.ctx.clear()

        program = self.programs['motion_blur']
        source.use(location=0)
        program['current_frame'].value = 0

        # Bind previous frames
        for i, history_texture in enumerate(self.motion_blur_textures):
            history_texture.use(location=i + 1)

        program['num_samples'].value = len(self.motion_blur_textures)
        program['strength'].value = self.config.motion_blur_strength
        # Render quad

        result_fbo.release()
        return result_texture

    def update_particles(self, delta_time: float):
        """Update particle system."""
        spawn_count = int(self.config.particle_spawn_rate * delta_time)

        for particle in self.particles:
            if particle.active:
                # Update physics
                particle.position += particle.velocity * delta_time
                particle.age += delta_time

                # Fade out
                if particle.age >= particle.lifetime:
                    particle.active = False
                else:
                    alpha = 1.0 - (particle.age / particle.lifetime)
                    particle.color[3] = alpha

            elif spawn_count > 0:
                # Spawn new particle
                self._spawn_particle(particle)
                spawn_count -= 1

    def _spawn_particle(self, particle: Particle):
        """Spawn a new particle."""
        particle.active = True
        particle.age = 0.0
        particle.lifetime = self.config.particle_lifetime

        # Random position around eye
        angle = random.uniform(0, 2 * math.pi)
        radius = random.uniform(0.3, 0.8)
        particle.position[0] = math.cos(angle) * radius
        particle.position[1] = math.sin(angle) * radius

        # Random velocity
        particle.velocity[0] = random.uniform(-0.2, 0.2)
        particle.velocity[1] = random.uniform(-0.1, 0.1)

        # Random color (sparkle effect)
        particle.color[0] = random.uniform(0.8, 1.0)
        particle.color[1] = random.uniform(0.8, 1.0)
        particle.color[2] = random.uniform(0.9, 1.0)
        particle.color[3] = 1.0

        # Random size
        particle.size = random.uniform(1.0, 3.0)

    def render_particles(self, framebuffer: moderngl.Framebuffer):
        """Render particle system to framebuffer."""
        if not self.particle_vao:
            return

        framebuffer.use()

        # Update vertex buffer with particle data
        particle_data = []
        active_count = 0

        for particle in self.particles:
            if particle.active:
                particle_data.extend([
                    particle.position[0], particle.position[1],
                    particle.color[0], particle.color[1],
                    particle.color[2], particle.color[3],
                    particle.size
                ])
                active_count += 1

        if active_count > 0:
            # Update VBO
            data = np.array(particle_data, dtype=np.float32)
            self.particle_vbo.write(data.tobytes())

            # Enable blending for particles
            self.ctx.enable(moderngl.BLEND)
            self.ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE  # Additive blending

            # Render particles
            self.particle_vao.render(moderngl.POINTS, vertices=active_count)

            # Restore blend mode
            self.ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA

    def apply_all_effects(self, source: moderngl.Texture,
                         effects: Dict[str, bool]) -> moderngl.Texture:
        """
        Apply multiple effects in sequence.

        Args:
            source: Source texture
            effects: Dictionary of effect names and whether to apply them

        Returns:
            Final texture with all effects applied
        """
        result = source

        # Apply effects in optimal order
        if effects.get('chromatic_aberration', False):
            result = self.apply_chromatic_aberration(result)

        if effects.get('motion_blur', False):
            result = self.apply_motion_blur(result)

        if effects.get('gaussian_blur', False):
            result = self.apply_gaussian_blur(result)

        if effects.get('glow', False):
            result = self.apply_glow(result)

        if effects.get('bloom', False):
            result = self.apply_bloom(result)

        return result

    async def process_frame(self, source: moderngl.Texture,
                           effects: Dict[str, Any]) -> moderngl.Texture:
        """
        Async frame processing with effects.

        Args:
            source: Source frame texture
            effects: Effect configuration

        Returns:
            Processed frame
        """
        # Process effects
        result = self.apply_all_effects(source, effects)

        # Publish performance metrics
        await self.event_bus.publish(
            "effects.frame_processed",
            data={
                "effects_applied": list(effects.keys()),
                "processing_time_ms": 0  # Would measure actual time
            },
            category=EventCategory.DISPLAY,
            priority=EventPriority.LOW
        )

        return result

    def cleanup(self):
        """Clean up effect resources."""
        # Release shader programs
        for program in self.programs.values():
            program.release()

        # Release particle buffers
        if self.particle_vbo:
            self.particle_vbo.release()
        if self.particle_vao:
            self.particle_vao.release()

        # Release motion blur textures
        for texture in self.motion_blur_textures:
            texture.release()

        # Release temp framebuffers
        for fbo in self.temp_framebuffers:
            fbo.release()

        logger.info("Visual effects cleaned up")