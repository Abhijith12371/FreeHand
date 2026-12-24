#version 330 core
// Dark cloth folding slowly behind everything.
in vec2 at;
out vec4 fragColor;
uniform float time;
uniform float aspect;
float hash(vec2 p) { return fract(sin(dot(p, vec2(41.3, 289.1))) * 43758.5); }

vec3 fold(vec2 p, vec2 at, float angle, float bend, float seed, vec3 tint) {
    float c = cos(angle), s = sin(angle);
    vec2 q = mat2(c, -s, s, c) * (p - at);
    float t = time * 0.06 + seed;
    float y = q.y + bend * sin(q.x * 2.1 + t * 1.3) + 0.05 * sin(q.x * 5.3 - t * 2.0 + seed);
    float thick = 0.10 + 0.07 * sin(q.x * 1.7 + seed * 2.0 + t);
    float v = y / thick;
    float sheet = exp(-v * v * 0.9) * smoothstep(-0.9, 0.7, v);
    float thread = 0.0;
    for (int i = 0; i < 5; i++) {
        float k = float(i);
        float line = y - thick * (0.55 - k * 0.32) * (0.75 + 0.5 * sin(q.x * (1.5 + k * 0.4) + seed + k + t));
        thread += exp(-abs(line) * (190.0 - k * 18.0)) * (0.55 - k * 0.07);
    }
    float fade = exp(-q.x * q.x * 1.1) * (0.6 + 0.4 * sin(q.x * 3.0 + t + seed));
    return tint * (sheet * 0.30 + thread * 0.55) * fade;
}
void main() {
    vec2 p = vec2(at.x * aspect, at.y);
    vec3 col = mix(vec3(0.020, 0.022, 0.050), vec3(0.012, 0.013, 0.030), at.y);
    col += vec3(0.05, 0.05, 0.17) * exp(-length((p - vec2(0.32, 0.45)) * vec2(1.5, 1.8)) * 2.0) * 0.55;
    vec3 steel = vec3(0.30, 0.38, 0.72), plum = vec3(0.32, 0.20, 0.68);
    col += fold(p, vec2(0.62, 0.05), -0.62, 0.10, 0.4, steel);
    col += fold(p, vec2(0.05, 0.24), 0.42, 0.09, 2.1, plum) * 0.7;
    col += fold(p, vec2(0.38, 0.90), -0.50, 0.12, 4.0, plum);
    col += fold(p, vec2(1.12, 0.90), 0.16, 0.08, 5.6, steel);
    col += fold(p, vec2(1.45, 0.02), 0.50, 0.08, 7.3, steel) * 0.45;
    col += (hash(gl_FragCoord.xy) - 0.5) * 0.008;   // keeps dark areas from banding
    fragColor = vec4(max(col, 0.0), 1.0);
}
