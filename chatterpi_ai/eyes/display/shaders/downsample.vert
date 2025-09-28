#version 300 es
precision highp float;

// Vertex attributes
in vec2 in_position;
in vec2 in_texcoord;

// Output to fragment shader
out vec2 texcoord;

void main() {
    gl_Position = vec4(in_position, 0.0, 1.0);
    texcoord = in_texcoord;
}