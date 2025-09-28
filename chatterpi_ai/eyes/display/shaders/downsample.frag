#version 300 es
precision highp float;

// Input from vertex shader
in vec2 texcoord;

// Output color
out vec4 fragColor;

// Source texture to downsample
uniform sampler2D source;
uniform vec2 texel_size;

// Downsample method
uniform int filter_type; // 0: Box, 1: Gaussian, 2: Lanczos

// Box filter (2x2 average)
vec4 boxFilter(sampler2D tex, vec2 uv, vec2 texel) {
    vec4 color = vec4(0.0);

    // Sample 2x2 grid
    color += texture(tex, uv + vec2(-0.5, -0.5) * texel);
    color += texture(tex, uv + vec2( 0.5, -0.5) * texel);
    color += texture(tex, uv + vec2(-0.5,  0.5) * texel);
    color += texture(tex, uv + vec2( 0.5,  0.5) * texel);

    return color * 0.25;
}

// Gaussian filter (4x4 weighted average)
vec4 gaussianFilter(sampler2D tex, vec2 uv, vec2 texel) {
    vec4 color = vec4(0.0);
    float weight_sum = 0.0;

    // Gaussian weights for 4x4 kernel
    float weights[4] = float[4](0.383103, 0.241843, 0.060626, 0.00598);

    for (int x = -2; x <= 1; x++) {
        for (int y = -2; y <= 1; y++) {
            float weight = weights[abs(x)] * weights[abs(y)];
            color += texture(tex, uv + vec2(float(x), float(y)) * texel) * weight;
            weight_sum += weight;
        }
    }

    return color / weight_sum;
}

// Lanczos filter for higher quality
float lanczos(float x, float a) {
    if (x == 0.0) return 1.0;
    if (abs(x) >= a) return 0.0;

    float pix = 3.14159265359 * x;
    return a * sin(pix) * sin(pix / a) / (pix * pix);
}

vec4 lanczosFilter(sampler2D tex, vec2 uv, vec2 texel) {
    vec4 color = vec4(0.0);
    float weight_sum = 0.0;
    float a = 2.0; // Lanczos parameter

    for (int x = -2; x <= 2; x++) {
        for (int y = -2; y <= 2; y++) {
            vec2 offset = vec2(float(x), float(y));
            float weight = lanczos(length(offset), a);
            color += texture(tex, uv + offset * texel) * weight;
            weight_sum += weight;
        }
    }

    return color / weight_sum;
}

void main() {
    // Select filter based on uniform
    if (filter_type == 1) {
        fragColor = gaussianFilter(source, texcoord, texel_size);
    } else if (filter_type == 2) {
        fragColor = lanczosFilter(source, texcoord, texel_size);
    } else {
        // Default to box filter
        fragColor = boxFilter(source, texcoord, texel_size);
    }

    // Ensure alpha is preserved
    fragColor.a = clamp(fragColor.a, 0.0, 1.0);
}