#version 450
layout(push_constant) uniform Params { int layer; int offset; } pc;
layout(location = 0) out vec4 color;
void main() {
    vec2 p = gl_FragCoord.xy;
    float y = mod(p.y + float(pc.offset), 280.0);
    if (pc.layer == 0) {
        color = vec4(.92, .94, .96, 1.0);
    } else if (pc.layer == 1) {
        vec2 d = max(abs(vec2(p.x-430.0, y-140.0))-vec2(372.0,98.0), vec2(0.0));
        color = vec4(1.0, 1.0, 1.0, clamp(29.0-length(d),0.0,1.0));
    } else {
        bool box = p.x >= 54.0 && p.x < 254.0 && y > 40.0 && y < 240.0;
        bool line = p.x > 282.0 && p.x < 690.0 && y > 55.0 && y < 165.0 && mod(y,40.0) < 18.0;
        color = box ? vec4(.24, y / 290.0, .58, .94)
                    : vec4(.08, .14, .23, line ? .85 : 0.0);
    }
}
