#version 450
// Cost knob: `loops` dependent FMAs per fragment (push constant), so a draw's GPU time is
// linear in `loops` for a fixed target size. Output depends on the loop to keep it alive.
layout(push_constant) uniform PC { uint loops; float seed; } pc;
layout(location = 0) out vec4 color;
void main() {
    float x = gl_FragCoord.x * 1e-3 + pc.seed;
    for (uint i = 0u; i < pc.loops; i++) x = fma(x, 0.999, 0.001);
    color = vec4(x, 0.0, 0.0, 1.0);
}
