"""
Unit tests for GPU renderer and display system.

Tests OpenGL rendering, framebuffer operations, texture management,
and visual effects with comprehensive mocking.
"""

import pytest
import numpy as np
from unittest.mock import Mock, patch, MagicMock, call
from typing import Dict, Any

from display import (
    EyeRenderer,
    RenderConfig,
    FramebufferPool,
    TextureManager,
    TextureInfo,
    TextureType,
    TextureAtlas,
    VisualEffects,
    EffectConfig,
    Particle
)


# ============= Renderer Tests =============

class TestEyeRenderer:
    """Test GPU renderer functionality."""

    @pytest.mark.unit
    @pytest.mark.gpu
    def test_renderer_initialization(self, mock_gl_context, test_config):
        """Test renderer initialization with OpenGL context."""
        config = RenderConfig(
            width=240,
            height=240,
            fps=60,
            double_buffer=True,
            vsync=False
        )

        with patch('OpenGL.GL', mock_gl_context):
            renderer = EyeRenderer(config)
            renderer.initialize()

            # Verify OpenGL initialization calls
            mock_gl_context.glViewport.assert_called_once_with(0, 0, 240, 240)
            mock_gl_context.glClearColor.assert_called()
            assert renderer.is_initialized()

    @pytest.mark.unit
    @pytest.mark.gpu
    def test_shader_compilation(self, mock_gl_context):
        """Test shader program compilation."""
        vertex_shader = """
        #version 310 es
        in vec2 position;
        out vec2 uv;
        void main() {
            gl_Position = vec4(position, 0.0, 1.0);
            uv = position * 0.5 + 0.5;
        }
        """

        fragment_shader = """
        #version 310 es
        precision mediump float;
        in vec2 uv;
        out vec4 fragColor;
        void main() {
            fragColor = vec4(uv, 0.0, 1.0);
        }
        """

        mock_gl_context.glGetShaderiv.return_value = [1]  # Success
        mock_gl_context.glGetProgramiv.return_value = [1]  # Success

        with patch('OpenGL.GL', mock_gl_context):
            renderer = EyeRenderer(RenderConfig())
            program = renderer.compile_shader_program(vertex_shader, fragment_shader)

            assert program == 1
            mock_gl_context.glCreateShader.assert_any_call(mock_gl_context.GL_VERTEX_SHADER)
            mock_gl_context.glCreateShader.assert_any_call(mock_gl_context.GL_FRAGMENT_SHADER)
            mock_gl_context.glLinkProgram.assert_called_once()

    @pytest.mark.unit
    @pytest.mark.gpu
    def test_frame_rendering(self, mock_gl_context, sample_render_data):
        """Test single frame rendering."""
        config = RenderConfig(width=240, height=240)

        with patch('OpenGL.GL', mock_gl_context):
            renderer = EyeRenderer(config)
            renderer.initialize()

            renderer.render_frame(sample_render_data)

            # Verify rendering pipeline
            mock_gl_context.glClear.assert_called()
            mock_gl_context.glUseProgram.assert_called()
            mock_gl_context.glDrawElements.assert_called()

    @pytest.mark.unit
    def test_framebuffer_to_spi_format(self, mock_framebuffer):
        """Test framebuffer conversion to SPI display format."""
        renderer = EyeRenderer(RenderConfig(width=240, height=240))

        # RGB888 to RGB565 conversion
        rgb888_buffer = np.full((240, 240, 3), [255, 128, 64], dtype=np.uint8)
        rgb565_buffer = renderer.convert_to_rgb565(rgb888_buffer)

        assert rgb565_buffer.shape == (240, 240)
        assert rgb565_buffer.dtype == np.uint16

        # Verify color conversion accuracy
        # Red: 255 >> 3 = 31 (5 bits)
        # Green: 128 >> 2 = 32 (6 bits)
        # Blue: 64 >> 3 = 8 (5 bits)
        expected = (31 << 11) | (32 << 5) | 8
        assert rgb565_buffer[0, 0] == expected

    @pytest.mark.unit
    @pytest.mark.performance
    def test_render_performance(self, mock_gl_context, benchmark_timer):
        """Benchmark rendering performance."""
        config = RenderConfig(width=240, height=240, fps=60)

        with patch('OpenGL.GL', mock_gl_context):
            renderer = EyeRenderer(config)
            renderer.initialize()

            # Benchmark 100 frames
            benchmark_timer.start()
            for _ in range(100):
                renderer.render_frame({})
            elapsed = benchmark_timer.stop()

            fps = 100 / elapsed
            assert fps >= 60  # Should achieve target FPS


# ============= Framebuffer Pool Tests =============

class TestFramebufferPool:
    """Test framebuffer pooling and management."""

    @pytest.mark.unit
    def test_framebuffer_pool_allocation(self):
        """Test framebuffer pool allocation and reuse."""
        pool = FramebufferPool(
            width=240,
            height=240,
            pool_size=3,
            format="RGB888"
        )

        # Allocate buffers
        buffer1 = pool.acquire()
        buffer2 = pool.acquire()

        assert buffer1 is not None
        assert buffer2 is not None
        assert buffer1 is not buffer2
        assert buffer1.shape == (240, 240, 3)

    @pytest.mark.unit
    def test_framebuffer_pool_recycling(self):
        """Test framebuffer recycling."""
        pool = FramebufferPool(
            width=240,
            height=240,
            pool_size=2
        )

        buffer1 = pool.acquire()
        buffer2 = pool.acquire()

        # Pool exhausted
        buffer3 = pool.acquire()
        assert buffer3 is None

        # Release and reacquire
        pool.release(buffer1)
        buffer4 = pool.acquire()
        assert buffer4 is buffer1  # Should reuse same buffer

    @pytest.mark.unit
    def test_framebuffer_clear_on_acquire(self):
        """Test that framebuffers are cleared when acquired."""
        pool = FramebufferPool(width=240, height=240)

        buffer = pool.acquire()
        buffer.fill(255)  # Contaminate buffer
        pool.release(buffer)

        buffer2 = pool.acquire()
        assert np.all(buffer2 == 0)  # Should be cleared


# ============= Texture Manager Tests =============

class TestTextureManager:
    """Test texture loading and management."""

    @pytest.mark.unit
    def test_texture_loading(self, mock_gl_context):
        """Test texture loading from file."""
        with patch('PIL.Image.open') as mock_image:
            mock_img_data = Mock()
            mock_img_data.size = (128, 128)
            mock_img_data.mode = 'RGBA'
            mock_img_data.tobytes.return_value = bytes(128 * 128 * 4)
            mock_image.return_value = mock_img_data

            with patch('OpenGL.GL', mock_gl_context):
                manager = TextureManager()
                texture_id = manager.load_texture("eye_texture.png")

                assert texture_id is not None
                mock_gl_context.glGenTextures.assert_called()
                mock_gl_context.glBindTexture.assert_called()
                mock_gl_context.glTexImage2D.assert_called()

    @pytest.mark.unit
    def test_texture_atlas_creation(self):
        """Test texture atlas creation for multiple textures."""
        atlas = TextureAtlas(width=512, height=512)

        # Add textures to atlas
        tex1 = TextureInfo("eye", 64, 64, TextureType.DIFFUSE)
        tex2 = TextureInfo("pupil", 32, 32, TextureType.DIFFUSE)

        uv1 = atlas.add_texture(tex1)
        uv2 = atlas.add_texture(tex2)

        assert uv1 is not None
        assert uv2 is not None
        assert uv1 != uv2  # Different UV coordinates

    @pytest.mark.unit
    def test_texture_caching(self, mock_gl_context):
        """Test texture caching mechanism."""
        with patch('OpenGL.GL', mock_gl_context):
            manager = TextureManager(cache_size=10)

            # Load same texture multiple times
            mock_gl_context.glGenTextures.return_value = [1]

            tex1 = manager.get_texture("eye.png")
            tex2 = manager.get_texture("eye.png")

            assert tex1 == tex2  # Should return cached texture
            mock_gl_context.glGenTextures.assert_called_once()


# ============= Visual Effects Tests =============

class TestVisualEffects:
    """Test visual effects system."""

    @pytest.mark.unit
    def test_particle_system(self):
        """Test particle system for visual effects."""
        effects = VisualEffects()
        config = EffectConfig(
            particle_count=100,
            lifetime=2.0,
            emit_rate=10.0
        )

        # Create particle effect
        effect_id = effects.create_particle_effect("sparkle", config)
        assert effect_id is not None

        # Update particles
        effects.update(0.016)  # 60 FPS frame time

        particles = effects.get_active_particles(effect_id)
        assert len(particles) > 0

    @pytest.mark.unit
    def test_glow_effect(self, mock_gl_context):
        """Test glow/bloom effect."""
        with patch('OpenGL.GL', mock_gl_context):
            effects = VisualEffects()

            # Apply glow effect
            framebuffer = np.zeros((240, 240, 3), dtype=np.uint8)
            result = effects.apply_glow(framebuffer, intensity=0.5)

            assert result.shape == framebuffer.shape
            # Glow should brighten the image
            assert np.mean(result) >= np.mean(framebuffer)

    @pytest.mark.unit
    def test_motion_blur(self):
        """Test motion blur effect."""
        effects = VisualEffects()

        # Create sequence of frames for motion blur
        frames = [
            np.full((240, 240, 3), i * 10, dtype=np.uint8)
            for i in range(5)
        ]

        result = effects.apply_motion_blur(frames, strength=0.5)
        assert result.shape == (240, 240, 3)

        # Motion blur should blend frames
        assert np.min(result) > 0
        assert np.max(result) < 50


# ============= Shader Tests =============

class TestShaders:
    """Test shader programs and effects."""

    @pytest.mark.unit
    @pytest.mark.gpu
    def test_eye_shader(self, mock_gl_context):
        """Test eye rendering shader."""
        eye_vertex = """
        #version 310 es
        in vec3 position;
        in vec2 texCoord;
        out vec2 vTexCoord;
        uniform mat4 mvpMatrix;
        void main() {
            gl_Position = mvpMatrix * vec4(position, 1.0);
            vTexCoord = texCoord;
        }
        """

        eye_fragment = """
        #version 310 es
        precision mediump float;
        in vec2 vTexCoord;
        out vec4 fragColor;
        uniform sampler2D eyeTexture;
        uniform vec4 tintColor;
        void main() {
            vec4 texColor = texture(eyeTexture, vTexCoord);
            fragColor = texColor * tintColor;
        }
        """

        with patch('OpenGL.GL', mock_gl_context):
            renderer = EyeRenderer(RenderConfig())

            # Test shader uniforms
            uniforms = renderer.get_shader_uniforms(eye_vertex, eye_fragment)
            assert "mvpMatrix" in uniforms
            assert "eyeTexture" in uniforms
            assert "tintColor" in uniforms

    @pytest.mark.unit
    def test_shader_hot_reload(self, mock_gl_context):
        """Test shader hot reloading for development."""
        with patch('OpenGL.GL', mock_gl_context):
            renderer = EyeRenderer(RenderConfig())
            renderer.enable_hot_reload("shaders/")

            # Simulate shader file change
            with patch('pathlib.Path.stat') as mock_stat:
                mock_stat.return_value.st_mtime = 1234567890
                renderer.check_shader_updates()

                # Should trigger recompilation
                mock_gl_context.glCreateShader.assert_called()


# ============= Performance Benchmarks =============

class TestRenderingPerformance:
    """Benchmark rendering performance."""

    @pytest.mark.performance
    def test_framebuffer_conversion_speed(self, benchmark_timer):
        """Benchmark RGB888 to RGB565 conversion."""
        renderer = EyeRenderer(RenderConfig(width=240, height=240))
        framebuffer = np.random.randint(0, 255, (240, 240, 3), dtype=np.uint8)

        benchmark_timer.start()
        for _ in range(100):
            result = renderer.convert_to_rgb565(framebuffer)
        elapsed = benchmark_timer.stop()

        conversions_per_second = 100 / elapsed
        assert conversions_per_second > 60  # Should handle 60+ FPS

    @pytest.mark.performance
    @pytest.mark.gpu
    def test_texture_upload_speed(self, mock_gl_context, benchmark_timer):
        """Benchmark texture upload to GPU."""
        with patch('OpenGL.GL', mock_gl_context):
            manager = TextureManager()
            texture_data = np.random.randint(0, 255, (256, 256, 4), dtype=np.uint8)

            benchmark_timer.start()
            for _ in range(50):
                manager.upload_texture(texture_data)
            elapsed = benchmark_timer.stop()

            uploads_per_second = 50 / elapsed
            assert uploads_per_second > 30  # Should handle dynamic textures

    @pytest.mark.performance
    def test_particle_system_scaling(self, benchmark_timer):
        """Test particle system performance with many particles."""
        effects = VisualEffects()
        config = EffectConfig(
            particle_count=1000,
            lifetime=5.0,
            emit_rate=100.0
        )

        effect_id = effects.create_particle_effect("test", config)

        benchmark_timer.start()
        for _ in range(100):
            effects.update(0.016)  # 60 FPS
        elapsed = benchmark_timer.stop()

        updates_per_second = 100 / elapsed
        assert updates_per_second > 60  # Should maintain 60+ FPS


# ============= Memory Tests =============

class TestRendererMemory:
    """Test for memory leaks in rendering system."""

    @pytest.mark.unit
    @pytest.mark.slow
    def test_texture_memory_leak(self, mock_gl_context, memory_tracker):
        """Test for memory leaks in texture operations."""
        memory_tracker.start()

        with patch('OpenGL.GL', mock_gl_context):
            manager = TextureManager(cache_size=5)

            for i in range(100):
                # Load and unload textures
                tex_id = manager.load_texture(f"texture_{i}.png")
                if i > 10:
                    manager.unload_texture(f"texture_{i-10}.png")

        memory_tracker.checkpoint()
        diff = memory_tracker.get_diff()

        if diff:
            top_stats = diff[:5]
            for stat in top_stats:
                assert stat.size_diff < 10 * 1024 * 1024  # Less than 10MB growth

    @pytest.mark.unit
    @pytest.mark.slow
    def test_framebuffer_pool_memory(self, memory_tracker):
        """Test framebuffer pool memory management."""
        memory_tracker.start()

        pool = FramebufferPool(width=240, height=240, pool_size=5)

        for _ in range(1000):
            buffer = pool.acquire()
            if buffer:
                # Simulate usage
                buffer[0, 0] = [255, 255, 255]
                pool.release(buffer)

        memory_tracker.checkpoint()
        diff = memory_tracker.get_diff()

        if diff:
            top_stats = diff[:5]
            for stat in top_stats:
                assert stat.size_diff < 1024 * 1024  # Less than 1MB growth