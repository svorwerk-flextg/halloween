#version 300 es
precision highp float;

// Input from vertex shader
in vec2 texcoord;

// Output color
out vec4 fragColor;

// Eye textures
uniform sampler2D left_eye;
uniform sampler2D right_eye;

// Layout parameters
uniform float eye_separation;  // Distance between eyes (0.0 - 0.5)
uniform vec2 eye_scale;        // Scale factor for each eye
uniform vec2 left_eye_offset;  // Position offset for left eye
uniform vec2 right_eye_offset; // Position offset for right eye

// Display parameters
uniform vec2 display_size;     // Target display resolution
uniform int display_mode;      // 0: Side-by-side, 1: Top-bottom, 2: Anaglyph
uniform float ipd_adjustment;  // Inter-pupillary distance adjustment

// Color correction
uniform float gamma;           // Gamma correction value
uniform float contrast;        // Contrast adjustment
uniform float saturation;      // Color saturation

// Helper function for color adjustments
vec3 adjustColor(vec3 color) {
    // Apply contrast
    color = (color - 0.5) * contrast + 0.5;

    // Apply saturation
    float gray = dot(color, vec3(0.299, 0.587, 0.114));
    color = mix(vec3(gray), color, saturation);

    // Apply gamma correction
    color = pow(color, vec3(1.0 / gamma));

    return clamp(color, 0.0, 1.0);
}

// Anaglyph rendering for 3D effect
vec4 renderAnaglyph(vec2 uv) {
    // Sample both eyes
    vec4 left = texture(left_eye, uv);
    vec4 right = texture(right_eye, uv);

    // Red-cyan anaglyph
    return vec4(
        left.r,              // Red from left eye
        right.g,             // Green from right eye
        right.b,             // Blue from right eye
        max(left.a, right.a) // Combined alpha
    );
}

// Side-by-side stereo rendering
vec4 renderSideBySide(vec2 uv) {
    vec4 color = vec4(0.0, 0.0, 0.0, 1.0);

    // Determine which eye based on x coordinate
    if (uv.x < 0.5) {
        // Left half of screen - render right eye (from observer's perspective)
        vec2 eye_uv = vec2((uv.x - eye_separation) * 2.0, uv.y);
        eye_uv = (eye_uv - 0.5) * eye_scale + 0.5 + right_eye_offset;

        if (eye_uv.x >= 0.0 && eye_uv.x <= 1.0 && eye_uv.y >= 0.0 && eye_uv.y <= 1.0) {
            color = texture(right_eye, eye_uv);
        }
    } else {
        // Right half of screen - render left eye
        vec2 eye_uv = vec2((uv.x - 0.5 + eye_separation) * 2.0, uv.y);
        eye_uv = (eye_uv - 0.5) * eye_scale + 0.5 + left_eye_offset;

        if (eye_uv.x >= 0.0 && eye_uv.x <= 1.0 && eye_uv.y >= 0.0 && eye_uv.y <= 1.0) {
            color = texture(left_eye, eye_uv);
        }
    }

    return color;
}

// Top-bottom stereo rendering
vec4 renderTopBottom(vec2 uv) {
    vec4 color = vec4(0.0, 0.0, 0.0, 1.0);

    // Determine which eye based on y coordinate
    if (uv.y < 0.5) {
        // Top half - left eye
        vec2 eye_uv = vec2(uv.x, uv.y * 2.0);
        eye_uv = (eye_uv - 0.5) * eye_scale + 0.5 + left_eye_offset;

        if (eye_uv.x >= 0.0 && eye_uv.x <= 1.0 && eye_uv.y >= 0.0 && eye_uv.y <= 1.0) {
            color = texture(left_eye, eye_uv);
        }
    } else {
        // Bottom half - right eye
        vec2 eye_uv = vec2(uv.x, (uv.y - 0.5) * 2.0);
        eye_uv = (eye_uv - 0.5) * eye_scale + 0.5 + right_eye_offset;

        if (eye_uv.x >= 0.0 && eye_uv.x <= 1.0 && eye_uv.y >= 0.0 && eye_uv.y <= 1.0) {
            color = texture(right_eye, eye_uv);
        }
    }

    return color;
}

void main() {
    vec4 color;

    // Select rendering mode
    if (display_mode == 1) {
        color = renderTopBottom(texcoord);
    } else if (display_mode == 2) {
        color = renderAnaglyph(texcoord);
    } else {
        // Default to side-by-side
        color = renderSideBySide(texcoord);
    }

    // Apply color adjustments
    color.rgb = adjustColor(color.rgb);

    // Add subtle vignette for OLED displays
    vec2 center = vec2(0.5, 0.5);
    float vignette = 1.0 - length(texcoord - center) * 0.3;
    color.rgb *= vignette;

    fragColor = color;
}