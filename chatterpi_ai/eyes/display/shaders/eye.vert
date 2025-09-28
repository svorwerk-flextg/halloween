#version 300 es
precision highp float;

// Vertex attributes
in vec2 in_position;
in vec2 in_texcoord;

// Outputs to fragment shader
out vec2 texcoord;
out vec2 screen_pos;

// Uniforms
uniform mat4 mvp_matrix;
uniform vec2 eye_offset;
uniform float eye_scale;

void main() {
    // Apply eye transformations
    vec2 transformed_pos = in_position * eye_scale + eye_offset;

    // Calculate final position
    gl_Position = mvp_matrix * vec4(transformed_pos, 0.0, 1.0);

    // Pass through texture coordinates
    texcoord = in_texcoord;

    // Screen space position for effects
    screen_pos = transformed_pos;
}