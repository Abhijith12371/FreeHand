#version 330 core
// Glass ribbons looped around each other. Each ribbon is the film between two closed curves that cross, so it seems to twist.
in vec2 at;
out vec4 fragColor;
uniform float time;
uniform float energy;   // 0 resting, 1 working hard
uniform float voice;    // 0 to 1
uniform float warm;     // 0 blue and violet, 1 rosy, for when something went wrong
mat2 turn(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }

void main() {
    vec2 p = (at - 0.5) * 2.75;
    vec3 light = vec3(0.0);
    float body = 0.0;
    for (int i = 0; i < 3; i++) {
        float k = float(i);
        float t = time * (0.16 + 0.03 * k) + k * 1.7;
        vec2 q = turn(k * 1.047 + 0.5 + 0.22 * sin(time * 0.21 + k)) * p;
        q -= vec2(0.13 * sin(t * 1.3 + k), 0.09 * cos(t));
        q /= vec2(1.0, 0.56 + 0.09 * sin(t * 0.9 + k));
        float r = length(q), a = atan(q.y, q.x);
        float swell = voice * 0.16 * sin(a * 3.0 + time * 6.0 + k) + energy * 0.03 * sin(a * 4.0 - time * 5.0);
        float mid = 0.78 + 0.05 * sin(a * 2.0 + t) + swell;
        float twist = sin(a + t * 1.1 + k * 0.9) * 0.62 + 0.38 * sin(a * 2.0 - t * 0.8);
        float wide = 0.05 + 0.33 * twist;                     // changes sign where the ribbon turns over
        float e1 = mid + wide, e2 = mid - wide;
        float px = 0.010;
        float inside = smoothstep(px, -px, (r - e1) * (r - e2) / max(abs(e1 - e2), 0.02));
        float across = clamp((r - min(e1, e2)) / max(abs(wide) * 2.0, 0.02), 0.0, 1.0);
        float rim = exp(-abs(r - e1) * 75.0) + 0.8 * exp(-abs(r - e2) * 75.0) + 0.30 * exp(-abs(r - e1) * 16.0);
        float halo = exp(-abs(r - mid) * 6.5);
        float silk = 0.5 + 0.5 * sin(across * 17.0 + a * 3.0 + t * 2.0);
        silk = pow(silk, 3.0) * 0.5 + pow(0.5 + 0.5 * sin(across * 41.0 - a * 2.0), 6.0) * 0.28;
        float sheen = pow(0.5 + 0.5 * sin(a * 2.0 + t * 1.6 + k * 1.3), 3.0);
        vec3 blue = vec3(0.10, 0.34, 1.0), violet = vec3(0.46, 0.17, 1.0), ice = vec3(0.62, 0.80, 1.0);
        vec3 hue = mix(blue, violet, 0.5 + 0.5 * sin(a + k * 1.9 + t * 0.5));
        hue = mix(hue, vec3(1.0, 0.28, 0.50), warm * 0.75);
        float edge = smoothstep(0.0, 0.5, across) * smoothstep(1.0, 0.5, across);
        light += hue * inside * (0.20 + 0.34 * silk + 0.55 * pow(1.0 - edge, 2.0) + 0.60 * sheen * (0.35 + silk));
        light += mix(hue, ice, 0.35 + 0.65 * sheen) * rim * (0.45 + 1.15 * sheen);
        light += hue * halo * (0.075 + 0.05 * energy + 0.08 * voice);
        body += inside * 0.20;
    }
    float d = length(p);
    light += vec3(0.16, 0.12, 0.62) * exp(-d * d * 1.9) * (0.34 + 0.25 * energy);
    light *= (1.0 + 0.22 * energy + 0.35 * voice) * smoothstep(1.45, 1.02, d);
    vec3 col = 1.0 - exp(-light * 1.45);
    float alpha = clamp(max(max(col.r, col.g), col.b) + body * 0.35 * smoothstep(1.4, 1.0, d), 0.0, 1.0);
    fragColor = vec4(col, alpha);
}
