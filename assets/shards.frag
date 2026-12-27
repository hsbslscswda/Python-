#version 330
uniform sampler2D frozen_tex;
uniform float age;
in vec2 tex_uv;
in float edge;
flat in float near_focus;
flat in float incidence;
out vec4 color;
void main() {
    vec2 blur = vec2(3.6 * near_focus) / vec2(textureSize(frozen_tex, 0));
    vec3 reflection = texture(frozen_tex, tex_uv).rgb;
    if (near_focus > 0.02) {
        reflection = (2.0 * reflection + texture(frozen_tex, tex_uv + blur).rgb
                    + texture(frozen_tex, tex_uv - blur).rgb
                    + texture(frozen_tex, tex_uv + vec2(blur.x,-blur.y)).rgb
                    + texture(frozen_tex, tex_uv - vec2(blur.x,-blur.y)).rgb) / 6.0;
    }
    // Only the outside side of each fan triangle is a broken glass edge.
    float distance_px = edge / max(0.0001, fwidth(edge));
    float bevel = 1.0 - smoothstep(0.0, 1.65 + 2.8 * near_focus, distance_px);
    float glint = pow(incidence, 6.0);
    vec3 glass = reflection * (1.0 - 0.40 * incidence)
               + vec3(0.76,0.89,0.98) * (0.14 * glint + bevel * (0.10 + 0.38 * glint) * (1.0 - 0.8 * near_focus))
                 * smoothstep(0.0,0.10,age);
    color = vec4(glass, (1.0 - smoothstep(0.14, 0.85, age)) * (1.0 - (0.19 + 0.55 * near_focus) * bevel * smoothstep(0.0,0.1,age)));
}
