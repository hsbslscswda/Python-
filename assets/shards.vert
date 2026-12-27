#version 330
uniform vec2 viewport;
uniform vec2 source_size;
uniform float age;
uniform int mirrored;
in vec2 in_point;
in vec2 in_uv;
in vec2 in_velocity;
in vec4 in_cell;
out vec2 tex_uv;
out float edge;
flat out float near_focus;
flat out float incidence;
void main() {
    float depth = in_cell.z;
    float spin = age * mix(-3.8, 4.6, depth);
    float tilt = age * (1.4 + 4.7 * fract(depth * 7.13));
    vec2 d = in_point - in_cell.xy;
    d.x *= cos(tilt);
    d = mat2(cos(spin),sin(spin),-sin(spin),cos(spin)) * d;
    vec2 p = in_cell.xy + d * (1.0 + age * (1.52 * depth - 0.66))
           + in_velocity * age * (0.7 + depth) + vec2(0.,200.*age*age);
    if (mirrored == 1) p.x = source_size.x - p.x;
    float fit = min(viewport.x/source_size.x,viewport.y/source_size.y);
    vec2 pixel = p * fit + (viewport-source_size*fit)*.5;
    gl_Position = vec4(pixel.x/viewport.x*2.-1.,1.-pixel.y/viewport.y*2.,0.,1.);
    tex_uv = in_uv;
    edge = in_cell.w;
    near_focus = smoothstep(0.55, 0.98, depth) * smoothstep(0., 0.46, age);
    incidence = abs(sin(tilt));
}
