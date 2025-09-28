#version 300 es
precision highp float;

// Inputs from vertex shader
in vec2 texcoord;
in vec2 screen_pos;

// Output color
out vec4 fragColor;

// Texture samplers
uniform sampler2D iris_texture;
uniform sampler2D sclera_texture;
uniform sampler2D lid_texture;
uniform sampler2D reflection_texture;
uniform sampler2D mask_texture;

// Eye parameters
uniform float lid_top_position;     // Upper lid position (0-1)
uniform float lid_bottom_position;  // Lower lid position (0-1)
uniform vec2 pupil_size;           // Pupil scale (x, y)
uniform vec2 iris_offset;          // Iris position offset
uniform float iris_scale;          // Iris size scale
uniform float pupil_dilation;      // Pupil dilation factor
uniform float brightness;          // Overall brightness
uniform vec3 iris_color_tint;      // Iris color modification
uniform float squint_factor;       // Eye squint amount

// Lighting parameters
uniform vec3 light_direction;      // Light source direction
uniform vec3 ambient_color;        // Ambient light color
uniform float specular_intensity;  // Specular highlight strength

// Helper function for smooth transitions
float smootherstep(float edge0, float edge1, float x) {
    x = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0);
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0);
}

// Calculate iris mask based on position
float getIrisMask(vec2 uv, vec2 center, float radius) {
    float dist = length(uv - center);
    return 1.0 - smoothstep(radius - 0.01, radius + 0.01, dist);
}

void main() {
    // Base sclera color
    vec4 sclera = texture(sclera_texture, texcoord);

    // Calculate iris texture coordinates with offset
    vec2 iris_center = vec2(0.5, 0.5) + iris_offset;
    vec2 iris_coord = (texcoord - iris_center) / iris_scale + vec2(0.5, 0.5);

    // Sample iris texture
    vec4 iris = texture(iris_texture, iris_coord);

    // Apply iris color tint
    iris.rgb *= iris_color_tint;

    // Calculate pupil with dilation
    vec2 pupil_coord = (iris_coord - vec2(0.5, 0.5)) / (pupil_size * pupil_dilation) + vec2(0.5, 0.5);
    float pupil_mask = getIrisMask(pupil_coord, vec2(0.5, 0.5), 0.3);

    // Darken pupil area
    if (pupil_mask > 0.0) {
        iris.rgb *= (1.0 - pupil_mask * 0.9);
    }

    // Blend iris over sclera using circular mask
    float iris_mask = getIrisMask(texcoord, iris_center, 0.4 * iris_scale);
    vec4 eye_color = mix(sclera, iris, iris_mask * iris.a);

    // Apply eyelid occlusion
    float lid_top_mask = smoothstep(lid_top_position - 0.05, lid_top_position, texcoord.y);
    float lid_bottom_mask = 1.0 - smoothstep(lid_bottom_position, lid_bottom_position + 0.05, texcoord.y);
    float lid_mask = lid_top_mask * lid_bottom_mask;

    // Apply squint factor to lid positions
    if (squint_factor > 0.0) {
        float squint_top = mix(lid_top_position, 0.6, squint_factor);
        float squint_bottom = mix(lid_bottom_position, 0.4, squint_factor);
        lid_top_mask = smoothstep(squint_top - 0.05, squint_top, texcoord.y);
        lid_bottom_mask = 1.0 - smoothstep(squint_bottom, squint_bottom + 0.05, texcoord.y);
        lid_mask = lid_top_mask * lid_bottom_mask;
    }

    // Sample lid texture
    vec4 lid = texture(lid_texture, texcoord);

    // Blend lid over eye
    eye_color = mix(lid, eye_color, lid_mask);

    // Add reflection/specular highlights
    vec4 reflection = texture(reflection_texture, texcoord);

    // Calculate specular based on light direction
    vec3 normal = vec3(0.0, 0.0, 1.0);
    vec3 view_dir = vec3(0.0, 0.0, 1.0);
    vec3 reflect_dir = reflect(-light_direction, normal);
    float spec = pow(max(dot(view_dir, reflect_dir), 0.0), 32.0);

    // Add reflection and specular
    eye_color.rgb += reflection.rgb * reflection.a * 0.3;
    eye_color.rgb += vec3(1.0) * spec * specular_intensity * lid_mask;

    // Apply ambient lighting
    eye_color.rgb = eye_color.rgb * (ambient_color + vec3(0.7));

    // Apply overall brightness
    eye_color.rgb *= brightness;

    // Apply mask if available
    vec4 mask = texture(mask_texture, texcoord);
    eye_color.a *= mask.r;

    // Final color output
    fragColor = eye_color;

    // Ensure we maintain alpha
    fragColor.a = clamp(fragColor.a, 0.0, 1.0);
}