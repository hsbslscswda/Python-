#version 330 core
in vec2 uv;
layout(location = 0) out vec4 frag_color;
layout(location = 1) out vec4 bloom_color;

uniform sampler2D camera_tex;
uniform sampler2D hand_tex;
uniform int has_hands;
uniform vec2 viewport;
uniform vec2 source_size;
uniform vec2 center;
uniform vec2 palm;
uniform float radius;
uniform float time;
uniform float visibility;
uniform float intensity;
uniform float migration;
uniform float mirror_angle;
uniform int mode;
uniform int mirrored;
uniform int lightning;
uniform float folded;
uniform float effect_gain;
uniform int quality;
uniform float body_yaw;
uniform float mirror_time;
uniform int mirror_closing;
uniform vec3 cast_direction;
uniform int slash_count;
uniform vec4 slashes[8];
uniform vec2 slash_data[8];
uniform int object_count;
uniform vec4 objects[12];
uniform vec4 object_motion[12];

const float PI = 3.14159265359;
const float TAU = 6.28318530718;

mat2 rot(float a) {
    float c = cos(a), s = sin(a);
    return mat2(c, -s, s, c);
}

vec3 magicColor(vec3 base) {
    vec3 violet = vec3(base.b * 0.86 + base.r * 0.14, base.g * 0.40 + base.r * 0.10, base.b);
    return lightning == 1 ? mix(base, violet, 0.90) : base;
}

float hash21(vec2 p) {
    p = fract(p * vec2(234.34, 435.345));
    p += dot(p, p + 34.23);
    return fract(p.x * p.y);
}

vec2 hash22(vec2 p) {
    float n = hash21(p);
    return vec2(n, hash21(p + n + 19.19));
}

float noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(
        mix(hash21(i), hash21(i + vec2(1.0, 0.0)), u.x),
        mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), u.x),
        u.y
    );
}

float fbm(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    mat2 m = mat2(0.8, -0.6, 0.6, 0.8);
    int octaves = quality == 0 ? 3 : 4;
    for (int i = 0; i < 4; i++) {
        if (i >= octaves) break;
        v += a * noise(p);
        p = m * p * 2.03 + vec2(11.7, 7.3);
        a *= 0.5;
    }
    return v;
}

float ridgedFbm(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    float weight = 1.0;
    mat2 m = mat2(0.8, -0.6, 0.6, 0.8);
    int octaves = quality == 0 ? 3 : 4;
    for (int i = 0; i < 4; i++) {
        if (i >= octaves) break;
        float n = 1.0 - abs(noise(p) * 2.0 - 1.0);
        n = n * n * weight;
        weight = clamp(n * 1.8, 0.0, 1.0);
        v += a * n;
        p = m * p * 2.12 + vec2(5.3, 13.1);
        a *= 0.5;
    }
    return v;
}

float sdSegment(vec2 p, vec2 a, vec2 b) {
    vec2 pa = p - a, ba = b - a;
    float h = clamp(dot(pa, ba) / max(1e-5, dot(ba, ba)), 0.0, 1.0);
    return length(pa - ba * h);
}

float sdRegularPolygon(vec2 p, float r, int n) {
    float an = PI / float(n);
    float bn = mod(atan(p.y, p.x) + an, 2.0 * an) - an;
    vec2 q = length(p) * vec2(cos(bn), abs(sin(bn)));
    return q.x - r * cos(an);
}

float stroke(float d, float w) {
    return 1.0 - smoothstep(w * 0.38, w * 1.05 + 0.0012, abs(d));
}

float runeGlyph(vec2 uv, float seed) {
    vec2 p = uv * 2.0 - 1.0;
    float d = 1e4;
    if (fract(seed * 1.3) > 0.22) d = min(d, sdSegment(p, vec2(0.0, -0.82), vec2(0.0, 0.82)));
    if (fract(seed * 2.7) > 0.30) d = min(d, sdSegment(p, vec2(-0.65, -0.45), vec2(0.65, 0.45)));
    if (fract(seed * 4.1) > 0.30) d = min(d, sdSegment(p, vec2(-0.65, 0.45), vec2(0.65, -0.45)));
    if (fract(seed * 5.9) > 0.40) d = min(d, abs(length(p) - 0.54));
    if (fract(seed * 7.3) > 0.35) d = min(d, abs(abs(p.x) + abs(p.y) - 0.68));
    return 1.0 - smoothstep(0.05, 0.13, d);
}

// 3 Crystal Morphologies with Independent 3D Tilt Foreshortening (大小不一、3D方向不一、形状不一的雪花: 羊齿星芒、扇形晶盘、十二芒星冠)
vec2 sdSnowflake3D(vec2 p, float s, float kind_hash, vec2 tilt_3d) {
    vec2 p_tilted = vec2(p.x / max(0.38, tilt_3d.x), (p.y + p.x * tilt_3d.y * 0.35) / max(1e-4, s));
    p_tilted.x /= max(1e-4, s);
    float r = length(p_tilted);
    if (r > 1.25) return vec2(0.0);

    float a = atan(p_tilted.y, p_tilted.x);
    float body = 0.0;
    float core_ridge = 0.0;

    if (kind_hash < 0.38) {
        // Type A: Stellar Fern Dendrite (六角羊齿分形雪花)
        float sec = PI / 3.0;
        float b = mod(a + sec * 0.5, sec) - sec * 0.5;
        vec2 q = r * vec2(cos(b), abs(sin(b)));
        float d = sdSegment(q, vec2(0.0), vec2(0.98, 0.0)) - 0.028;
        d = min(d, abs(q.x * 0.866025 + q.y * 0.5 - 0.22) - 0.022);
        d = min(d, sdSegment(q - vec2(0.28, 0.0), vec2(0.0), vec2(0.18, 0.22)) - 0.022);
        d = min(d, sdSegment(q - vec2(0.50, 0.0), vec2(0.0), vec2(0.24, 0.28)) - 0.022);
        d = min(d, sdSegment(q - vec2(0.72, 0.0), vec2(0.0), vec2(0.16, 0.19)) - 0.019);
        body = 1.0 - smoothstep(0.0, 0.038, d);
        core_ridge = 1.0 - smoothstep(0.0, 0.016, d + 0.012);
    } else if (kind_hash < 0.72) {
        // Type B: Sectored Hexagonal Crystal Plate (双环扇形晶盘雪花)
        float sec = PI / 3.0;
        float b = mod(a + sec * 0.5, sec) - sec * 0.5;
        vec2 q = r * vec2(cos(b), abs(sin(b)));
        float hex_outer = (q.x * 0.866025 + q.y * 0.5) - 0.62;
        float petal = max(hex_outer, abs(q.y) - 0.16 * (1.1 - q.x * 0.6));
        float inner_ring = abs(q.x * 0.866025 + q.y * 0.5 - 0.34) - 0.032;
        float spine = sdSegment(q, vec2(0.0), vec2(0.92, 0.0)) - 0.026;
        float d = min(min(petal, inner_ring), spine);
        body = (1.0 - smoothstep(0.0, 0.036, d)) * (0.65 + 0.35 * cos(r * 14.0));
        core_ridge = (1.0 - smoothstep(0.0, 0.022, min(inner_ring, spine))) + (1.0 - smoothstep(0.0, 0.18, r));
    } else {
        // Type C: 12-Branched Capped Star Rosette (十二芒星冠冰花)
        float sec = PI / 6.0;
        float b = mod(a + sec * 0.5, sec) - sec * 0.5;
        vec2 q = r * vec2(cos(b), abs(sin(b)));
        float d = sdSegment(q, vec2(0.0), vec2(0.94, 0.0)) - 0.025;
        d = min(d, sdSegment(q - vec2(0.58, 0.0), vec2(0.0), vec2(0.15, 0.16)) - 0.020);
        d = min(d, abs(q.x - 0.86) + abs(q.y) * 1.8 - 0.085);
        d = min(d, abs(r - 0.38) - 0.024);
        body = 1.0 - smoothstep(0.0, 0.036, d);
        core_ridge = 1.0 - smoothstep(0.0, 0.015, d + 0.010);
    }
    return vec2(clamp(body, 0.0, 1.0), clamp(core_ridge, 0.0, 1.0));
}

// 3D Faceted Polygonal Ice Shard (带亮面切面与暗部折射棱的不规则冰渣/冰刃破片)
vec2 sdFacetedIceShard(vec2 p, float s, float angle, float aspect) {
    p = rot(angle) * (p / max(1e-4, s));
    p.x *= aspect;
    float d1 = abs(p.x) * 1.9 + abs(p.y) * 0.75 - 0.52;
    float d2 = abs(p.x - 0.08) * 1.4 + abs(p.y + 0.12) * 1.1 - 0.48;
    float d = max(d1, d2);
    float body = 1.0 - smoothstep(-0.02, 0.04, d);
    float ridge = exp(-abs(p.x * 1.6 - p.y * 0.3) * 18.0) * body;
    float lit_facet = smoothstep(-0.05, 0.05, p.x + p.y * 0.25) * body;
    return vec2(body, clamp(ridge + lit_facet * 0.75, 0.0, 1.0));
}

// Fast Polar-Folded Gothic Astrolabe Plane (Warm Champagne-Platinum & Deep Glacier Sapphire, O(1) per-pixel cost!)
vec4 evaluateAstrolabePlane(vec2 q, float px_w, float t, float power, float over) {
    float r = length(q);
    if (r > 1.25) return vec4(0.0);

    float a = atan(q.y, q.x);
    float a_cw = a - t * 0.22;
    float a_ccw = a + t * 0.16;

    float metal = 0.0;
    float rune_glow = 0.0;
    float sapphire_plate = 0.0;

    metal += stroke(r - 1.000, px_w * 2.0);
    metal += stroke(r - 0.962, px_w * 1.05);
    metal += stroke(r - 0.935, px_w * 0.95);
    metal += stroke(r - 0.815, px_w * 1.5);
    metal += stroke(r - 0.780, px_w * 0.95);
    metal += stroke(r - 0.585, px_w * 1.4);
    metal += stroke(r - 0.555, px_w * 0.85);
    metal += stroke(r - 0.365, px_w * 1.25);
    metal += stroke(r - 0.175, px_w * 1.25);

    if (r > 0.935 && r < 1.000) {
        metal += smoothstep(0.94, 0.995, abs(sin(a_cw * 72.0))) * 0.52;
        metal += smoothstep(0.96, 0.999, abs(sin(a_cw * 12.0))) * 0.88;
        sapphire_plate += 0.28;
    }
    if (r > 0.56 && r < 0.80) {
        float arch1 = abs(r - (0.62 + 0.14 * abs(sin(a_ccw * 6.0))));
        float arch2 = abs(r - (0.62 + 0.14 * abs(cos(a_ccw * 6.0))));
        metal += stroke(min(arch1, arch2), px_w * 1.10) * 0.78;
    }
    if (r > 0.82 && r < 0.93) {
        float sec_i = floor((a_cw + PI) / (TAU / 32.0));
        float sec_u = fract((a_cw + PI) / (TAU / 32.0));
        float sec_v = (r - 0.825) / 0.10;
        if (sec_u > 0.12 && sec_u < 0.88 && sec_v > 0.08 && sec_v < 0.92) {
            rune_glow += runeGlyph(vec2(sec_u, sec_v), sec_i + 5.1) * 0.95;
        }
        sapphire_plate += 0.34;
    }
    for (int k = 0; k < 4; k++) {
        vec2 qk = rot(float(k) * PI / 6.0 + t * 0.10 * (k % 2 == 0 ? 1.0 : -1.0)) * q;
        metal += stroke(sdRegularPolygon(qk, 0.780, 3), px_w * 1.20) * 0.82;
    }
    for (int k = 0; k < 2; k++) {
        vec2 qh = rot(float(k) * PI / 3.0 - t * 0.14) * q;
        metal += stroke(sdRegularPolygon(qh, 0.555, 3), px_w * 1.10) * 0.75;
    }
    if (r > 0.175 && r < 0.935) {
        float sp12 = abs(sin(a_ccw * 6.0));
        metal += (1.0 - smoothstep(0.0, px_w * 2.0 / max(r, 0.18), sp12)) * 0.60;
    }
    // O(1) Polar-folded 8-node ice crystal medallions at r = 0.68
    if (r > 0.59 && r < 0.77) {
        float sec8 = mod(a_cw + PI / 8.0, PI / 4.0) - PI / 8.0;
        vec2 dq = vec2(cos(sec8), sin(sec8)) * r - vec2(0.68, 0.0);
        float mr = length(dq);
        metal += stroke(mr - 0.064, px_w * 1.10) * 0.92;
        if (mr < 0.068) {
            rune_glow += sdSnowflake3D(rot(t * 0.6) * dq, 0.056, 0.2, vec2(1.0, 0.0)).x * 0.95;
        }
    }
    if (over > 0.01) {
        metal += stroke(r - 1.11, px_w * 1.65) * over;
        metal += stroke(sdRegularPolygon(rot(t * 0.25) * q, 1.11, 12), px_w * 1.15) * over * 0.85;
    }

    vec3 deep_sapphire = vec3(0.05, 0.13, 0.28);
    vec3 champagne_gold = vec3(0.94, 0.83, 0.63);
    vec3 platinum_spec = vec3(0.98, 0.99, 1.00);

    float aniso = 0.82 + 0.18 * cos(a_cw * 8.0 - t * 2.4);
    vec3 col = deep_sapphire * (sapphire_plate + clamp(metal, 0.0, 1.0) * 0.45);
    col += champagne_gold * clamp(metal, 0.0, 1.45) * aniso;
    col += platinum_spec * clamp(rune_glow, 0.0, 1.5);

    float alpha = clamp(metal * 0.90 + rune_glow * 0.85 + sapphire_plate * 0.38, 0.0, 1.0);
    return vec4(col, alpha);
}

vec2 map_point(vec2 pt) {
    float scale = min(viewport.x / source_size.x, viewport.y / source_size.y);
    vec2 offset = (viewport - source_size * scale) * 0.5;
    float x = mirrored == 1 ? source_size.x - pt.x : pt.x;
    return offset + vec2(x, pt.y) * scale;
}

vec2 unmap_point(vec2 px) {
    float scale = min(viewport.x / source_size.x, viewport.y / source_size.y);
    vec2 offset = (viewport - source_size * scale) * 0.5;
    vec2 src = (px - offset) / max(1e-4, scale);
    if (mirrored == 1) src.x = source_size.x - src.x;
    return clamp(src / source_size, vec2(0.002), vec2(0.998));
}

// Bounded exposure of existing features. Black objects absorb more light and
// white fabric keeps its texture as the remaining highlight headroom shrinks.
vec3 bounce(vec3 surface, vec3 light, float energy) {
    float albedo = dot(surface, vec3(0.2126, 0.7152, 0.0722));
    vec3 exposure = light * energy * (0.06 + 1.8 * albedo);
    return surface + (1.0 - surface) * exposure / (1.0 + exposure);
}

void main() {
    vec2 px = uv * viewport;
    float s_scale = min(viewport.x / source_size.x, viewport.y / source_size.y);
    vec2 fitted_size = source_size * s_scale;
    vec2 offset = (viewport - fitted_size) * 0.5;
    vec2 src = (px - offset) / max(1e-4, s_scale);

    if (src.x < 0.0 || src.y < 0.0 || src.x > source_size.x || src.y > source_size.y) {
        frag_color = vec4(0.025, 0.035, 0.055, 1.0);
        bloom_color = vec4(0.0);
        return;
    }

    vec2 cam_uv = vec2(mirrored == 1 ? 1.0 - src.x / source_size.x : src.x / source_size.x, src.y / source_size.y);

    vec2 silhouette = has_hands == 1 ? texture(hand_tex, cam_uv).rg : vec2(0.);
    float hand = smoothstep(0.28, 0.72, silhouette.r);
    vec2 camera_axis = vec2(mirrored == 1 ? -1.0 : 1.0, 1.0);
    vec2 refract_offset = vec2(0.0);
    if (object_count > 0) {
        for (int i = 0; i < 12; i++) {
            if (i >= object_count) break;
            vec4 o = objects[i];
            vec4 m = object_motion[i];
            int kind = int(m.w + 0.5);
            vec2 c_px = map_point(o.xy);
            float r_px = max(2.0, o.z * s_scale);
            vec2 dp = px - c_px;
            if (kind == 4 && length(dp) < r_px * 1.85) {
                float heat = (1.0 - smoothstep(r_px * 0.2, r_px * 1.85, length(dp))) * o.w;
                refract_offset += vec2(
                    sin(dp.y * 0.11 - time * 13.0 + float(i)) * 0.0032,
                    cos(dp.x * 0.09 - time * 10.0) * 0.0024
                ) * heat;
            }
        }
    }

    vec3 color = texture(camera_tex, clamp(cam_uv + refract_offset * (1.0 - hand), vec2(0.001), vec2(0.999))).rgb;
    vec3 bloom = vec3(0.0);

    // ═══════════════════════════════════════════════════════════════════════════
    // MODE 0: Body-anchored ice and palm-centred volumetric mist
    // ═══════════════════════════════════════════════════════════════════════════
    if (mode == 0 && visibility > 0.01 && radius > 1.0) {
        vec2 base_center_px = map_point(center);
        vec2 palm_px = map_point(palm);
        float R = max(2.0,min(radius*s_scale, viewport.y*0.40)) * (1.0+0.045*migration);
        float yaw_angle = clamp(body_yaw*camera_axis.x, -1.08, 1.08);
        float pitch_angle = 0.0;
        vec3 n3 = normalize(vec3(
            sin(yaw_angle) * cos(pitch_angle),
            sin(pitch_angle),
            -cos(yaw_angle) * cos(pitch_angle)
        ));

        vec2 array_center_px = base_center_px;
        vec2 p = px - array_center_px;

        float tilt_len = length(n3.xy);
        vec2 tilt_dir = tilt_len > 1e-3 ? n3.xy / tilt_len : vec2(1.0, 0.0);
        vec2 perp_dir = vec2(-tilt_dir.y, tilt_dir.x);
        float cos_tilt = max(0.44, abs(n3.z));
        float sin_tilt = sqrt(max(0.0, 1.0 - cos_tilt * cos_tilt));

        float u_scr = dot(p, tilt_dir) / R;
        float v_scr = dot(p, perp_dir) / R;
        float persp_denom = max(0.40, cos_tilt - u_scr * sin_tilt * 0.26);
        float u_plane = u_scr / persp_denom;
        float v_plane = v_scr * (1.0 + (u_plane * sin_tilt) * 0.26);
        vec2 q_front = tilt_dir * u_plane + perp_dir * v_plane;

        vec2 p_back = p + n3.xy * (R * 0.105);
        float u_scr_b = dot(p_back, tilt_dir) / R;
        float v_scr_b = dot(p_back, perp_dir) / R;
        float persp_b = max(0.40, cos_tilt - u_scr_b * sin_tilt * 0.26);
        vec2 q_back = (tilt_dir * (u_scr_b / persp_b) + perp_dir * (v_scr_b * (1.0 + (u_scr_b / persp_b) * sin_tilt * 0.15))) * 1.04;

        float power = clamp(intensity, 0.0, 1.5);
        float over = clamp(intensity - 1.0, 0.0, 0.5) * 2.0;
        float px_w = max(0.0034, 1.50 / max(78.0, R * cos_tilt));

        vec4 front_disk = evaluateAstrolabePlane(q_front, px_w, 0., power, over);
        vec4 back_disk = quality >= 1 ? evaluateAstrolabePlane(q_back, px_w * 1.15, 1.7, power, over) : vec4(0.0);

        vec3 array_rgb = back_disk.rgb * (0.42 * (1.0 - front_disk.a * 0.75)) + front_disk.rgb;
        float array_alpha = clamp(front_disk.a + back_disk.a * 0.38, 0.0, 1.0) * visibility;

        // A thick, absorbing rim lets white engraving survive a bright shirt.
        // Refraction and transmitted colour both come from the current frame.
        float radial = length(q_front);
        float scatter = (1.0-smoothstep(0.56,1.38,radial))*visibility;
        vec3 plate = color;
        vec3 deep = magicColor(vec3(10.,36.,77.)/255.);
        vec3 far_ice = magicColor(vec3(36.,117.,194.)/255.);
        vec3 middle = magicColor(vec3(97.,189.,242.)/255.);
        vec3 frost_white = magicColor(vec3(245.,252.,255.)/255.);
        float gain = clamp(effect_gain,0.35,1.25);
        float energy = min(1.,power);
        if (radial < 1.38) {
            float a = atan(q_front.y,q_front.x);
            float rim = exp(-abs(radial-0.96)*12.);
            float rim2 = exp(-abs(radial-0.58)*19.);
            float band = smoothstep(0.765,0.79,radial)*(1.-smoothstep(1.,1.018,radial));
            float sheet = smoothstep(0.09,0.57,radial)*(1.-smoothstep(0.99,1.04,radial));
            float ridge = clamp(dot(array_rgb,vec3(0.23,0.53,0.24)),0.,1.);
            float spec = pow(max(0.,cos(a*3.0-time*0.39)),10.);
            float stria = noise(q_front*15.+noise(q_front*6.)*2.);
            float facets = abs(fract((a+0.02)*24./TAU)*2.-1.);
            vec2 bend = q_front*(0.03*sheet*(stria-0.5)+band*0.056*(facets-0.5)+0.018*ridge);
            vec2 ref_uv = cam_uv + camera_axis*bend*R/(s_scale*source_size);
            vec3 behind = texture(camera_tex,clamp(ref_uv,0.002,0.998)).rgb;
            float light_bg = smoothstep(0.18,0.84,dot(behind,vec3(0.24,0.65,0.11)));
            float cover = clamp(visibility*gain,0.,1.);
            float density = sheet*(0.24+0.26*light_bg+0.17*stria)+0.33*band+rim2*0.24;
            vec3 glass = mix(behind,deep,min(0.88,density));
            glass += far_ice*(0.26*sheet*stria+0.32*band*facets+rim*0.19);
            glass = bounce(glass,far_ice,(0.11*scatter+0.47*rim)*(0.85+power));
            color = mix(plate,glass,cover);
            float face = clamp((array_alpha-0.13*band*visibility)*gain*1.17,0.,1.);
            vec3 frost = mix(middle,frost_white,clamp(0.20+0.40*spec+0.29*ridge+0.15*energy,0.,1.));
            color = mix(color,frost,face*(0.61+0.37*ridge));
            bloom += frost*face*(0.17+0.29*spec+0.08*energy)+middle*rim*0.10*cover;
        }
        if (power > 0.01) {
            // Expand toward the viewer when the palm faces the lens. Tilted
            // hands advect the plume along the projected palm normal only.
            vec2 axis = cast_direction.xy*camera_axis;
            float head_on = smoothstep(0.62,0.96,abs(cast_direction.z));
            axis *= 1.0-0.86*head_on;
            vec2 rel = (px-palm_px)/R;
            float power_gain = min(1.0,0.56+power*0.95)*visibility*gain;
            float reach = 1.18+1.32*power;
            float closest = clamp(dot(rel,axis)/max(0.001,dot(axis,axis)),0.,reach);
            float dist = length(rel-axis*closest);
            float spread = 0.74 + 0.42*head_on + 0.52*power;
            if (dist < spread*1.32) {
                float veil = 0., flash = 0., grains = 0.;
                for (int layer=0; layer<4; ++layer) {
                    float seed = float(layer);
                    float life = fract(time*0.61+seed*0.25);
                    float weight = smoothstep(0.,0.22,life)*(1.-smoothstep(0.51,1.,life));
                    float size = 0.27+life*spread;
                    vec2 local = (rel-axis*life*reach)/size;
                    float rr = length(local);
                    if (rr > 1.20) continue;
                    vec2 drift = rot(seed*2.11+time*0.14)*local;
                    vec2 fog_uv = drift*2.0 + seed*6.4 + vec2(0.,time*0.38);
                    float cloud = fbm(fog_uv + noise(fog_uv*1.45)*0.72);
                    float profile = weight*(1.-smoothstep(0.38,1.2,rr));
                    float stream = abs(sin(atan(drift.y,drift.x)*6.+cloud*6.+life));
                    profile *= 0.76+0.47*stream;
                    veil += profile*smoothstep(0.16,0.82,cloud);
                    float wave = abs(rr - 0.72 + (cloud-0.5)*0.26);
                    flash += exp(-wave*22.0)*profile;
                    vec2 grid = drift*(6.1-3.1*life);
                    vec2 id = floor(grid);
                    vec2 rnd = hash22(id+seed*52.0);
                    vec2 flake = fract(grid)-0.5-(rnd-0.5)*0.54;
                    if (rnd.x > 0.44 && dot(flake,flake)<0.055) {
                        float spin = time*(rnd.x-0.5)*2.4 + rnd.y*6.28;
                        vec2 crystal = sdFacetedIceShard(flake,0.13+0.21*rnd.y,spin,0.7);
                        if (rnd.x > 0.87 && quality > 0)
                            crystal = sdSnowflake3D(rot(spin)*flake,0.21,rnd.y,vec2(0.78,0.12));
                        grains += dot(crystal,vec2(0.58,0.67))*profile;
                    }
                }
                float halo = exp(-dot(rel,rel)*3.)*power_gain;
                scatter = max(scatter,halo);
                float opacity = 1.-exp(-1.47*veil*power_gain);
                // A driven front with a dark ice core and wind-torn edges.
                // Distort the room immediately behind the advancing crest.
                vec2 flow = rel-axis*reach*0.35;
                float depth = length(flow);
                float plume = clamp(veil*0.65+flash*0.53,0.,1.)*power_gain;
                float density = smoothstep(0.02,0.70,plume);
                float vortex = atan(flow.y,flow.x);
                float wisps = noise(vec2(22.*cos(vortex)+depth*2.,22.*sin(vortex)-time*1.7));
                float burst = fract(time*0.91);
                float front = depth-(0.32+1.26*burst)*(0.63+0.47*energy);
                float curl = abs(front+0.38*(wisps-0.5));
                float shock = exp(-curl*18.)*smoothstep(0.02,0.28,burst)*(1.-smoothstep(0.62,1.,burst));
                shock *= power_gain*(0.12+0.88*energy)*smoothstep(0.,0.42,depth);
                vec2 ref = cam_uv+flow*camera_axis*shock*0.095*R/(source_size*s_scale);
                color=mix(color,texture(camera_tex,clamp(ref,0.002,0.998)).rgb,min(0.76,shock));
                color=mix(color,deep,0.44*density);
                color=mix(color,far_ice,0.32*shock);
                flash += shock*(0.28+0.88*wisps);
                color = bounce(color,middle,halo*0.98);
                vec3 snow = mix(deep,far_ice,0.42+0.58*wisps);
                snow=mix(snow,middle,clamp((veil-0.50)*1.05+flash*0.5,0.,1.));
                snow=mix(snow,frost_white,smoothstep(0.92,1.8,veil+flash+0.30*wisps));
                color = mix(color,snow,opacity);
                // Two shells of tapered, refracting crystal splinters. Each
                // sector travels away from the palm at its own depth and speed.
                for (int j=0;j<2;j++) {
                    float h = float(j);
                    float n = 11.+5.*h;
                    vec2 v = rel-axis*reach*(0.32+0.31*h);
                    float shift = h*0.23;
                    float arc = mod(atan(v.y,v.x)+PI+shift,TAU);
                    float id = floor(arc*n/TAU);
                    vec2 rnd = hash22(vec2(id,17.+h));
                    float life = fract(time*(0.64+0.24*rnd.y)+rnd.x);
                    float theta = (id+0.5)*TAU/n-PI-shift;
                    vec2 u = rot(theta)*v;
                    float growth = 0.60+0.56*life;
                    float len = growth*(0.18+0.39*rnd.y)*(0.61+energy*0.81);
                    float radial_pos = 0.30+life*(0.58+0.63*energy+0.21*h);
                    float w = min(0.14*radial_pos,(0.029+0.062*rnd.x)*growth);
                    vec2 ice = vec2((u.x-radial_pos)/len, (u.y-u.x*(rnd.x-0.5)*0.08)/w);
                    float d = abs(ice.y)+max(-ice.x*2.6,ice.x*1.4);
                    float branch=abs(ice.y-0.43+ice.x*0.58)+abs(ice.x+0.13)*2.6;
                    d=min(d,branch*1.95);
                    float appear = smoothstep(0.,0.24,life)*(1.-smoothstep(0.59,1.,life));
                    float mask = (1.-smoothstep(0.77,1.06,d))*appear;
                    float trail = exp(-abs(ice.y)*2.3)*smoothstep(-1.65,-0.2,ice.x)*(1.-smoothstep(-0.26,0.12,ice.x));
                    color = mix(color,middle,trail*appear*power_gain*0.39);
                    if (mask > 0.001) {
                        vec2 prism = vec2(-sin(theta),cos(theta))*sign(ice.y)*0.055;
                        vec3 sampled = texture(camera_tex,clamp(cam_uv+prism*camera_axis*R/(s_scale*source_size),0.002,0.998)).rgb;
                        float shine = pow(max(0.,1.-abs(ice.y)),8.);
                        float side = smoothstep(-0.12,0.05,ice.y);
                        vec3 gem = mix(sampled*vec3(0.25,0.58,0.92),middle,0.11+0.59*side);
                        gem += vec3(0.14,0.20,0.26)*step(0.08,ice.x-ice.y*0.39);
                        gem = mix(gem,frost_white,min(1.,shine+0.41*smoothstep(0.60,0.86,d)+side*0.10));
                        color = mix(color,gem,mask*min(1.,power_gain));
                        bloom += middle*shine*mask*power_gain*0.52;
                    }
                }
                color = mix(color,frost_white,clamp((grains+flash*0.50)*power_gain,0.,0.93));
                bloom += (middle*halo*0.24+frost_white*(grains+flash*0.38)*power_gain*0.36);
            }
        }
        if (silhouette.g > 0.0 || hand > 0.0) {
            float frost = scatter * (0.17 + 0.57 * min(power, 1.0)) * silhouette.g;
            vec3 lit_hand = bounce(plate * (1.-vec3(0.45,0.14,0.01)*frost), vec3(0.06,0.68,1.0), frost*1.4);
            float cover = mix(silhouette.g,hand,0.58) * (0.36 + 0.58 * silhouette.g);
            color = mix(color, lit_hand, cover * (0.62 + 0.38 * silhouette.g));
            bloom *= 1.0 - cover;
        }
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // MODE 2: Prismatic glass. A live centre and separately refracted perimeter panes
    // ═══════════════════════════════════════════════════════════════════════════
    if (mode == 2 && visibility > 0.001) {
        vec3 outside = color;
        vec2 c_px = map_point(center);
        float r_px = max(0.001, radius * s_scale);
        // Restore the v0.4.2 display-to-source transform before folding/reflection.
        vec2 display_axis = vec2(mirrored == 1 ? -1.0 : 1.0, 1.0);
        vec2 local = rot(mirror_angle) * ((px - c_px) * display_axis);
        vec2 q = vec2(local.x / r_px, local.y / (r_px * 0.68));
        vec2 aq = abs(q);
        float sdf = max(max(aq.x - 1.0, aq.y - 1.0), (aq.x + aq.y - 1.68) * 0.70710678);

        if (sdf < 0.21) {
            float inside = 1.0 - smoothstep(-0.008, 0.008, sdf);
            if (inside > 0.001) {
                float mt = mod(mirror_time,4096.);
                float phase = folded;
                float rho = max(max(aq.x,aq.y),(aq.x+aq.y)/1.68);
                float arc = atan(q.y,q.x);
                // The clear central aperture survives folding. Each outer
                // pane pivots a different part of the live room into view.
                float gate = 0.79-0.21*phase+0.045*cos(8.*arc+0.28*sin(mt*0.45));
                float pane = smoothstep(gate-0.012,gate+0.012,rho);
                float step2 = smoothstep(0.887,0.897,rho);
                float sector = floor((arc+PI/8.)*4./PI);
                vec2 axis = vec2(cos(sector*PI/4.),sin(sector*PI/4.));
                vec2 prism = q-2.*dot(q,axis)*axis;
                vec2 lens = mix(vec2(-q.x,q.y)*(0.90+0.02*dot(q,q)),
                                prism*(0.71+0.09*phase)+axis*(0.37+step2*0.44),pane);
                float horizon = q.y - 0.36;
                float water = smoothstep(0.,0.10,horizon)*(1.-pane);
                float wave = sin(143.*horizon+3.*sin(9.*q.x+mt)+mt*1.75)
                           *cos(31.*q.x-3.*mt+47.*horizon);
                lens.y += water*(0.018+0.035*horizon)*wave;
                vec2 u_v = lens*0.5+0.5;
                float facet = exp(-abs(rho-gate)*115.)+0.66*exp(-abs(rho-0.892)*160.);
                float bevel = smoothstep(-0.12, -0.008, sdf) * (1.0 - smoothstep(-0.008, 0.012, sdf));
                float q_norm = length(q + vec2(1e-4));
                vec2 n_dir = (q + vec2(1e-4)) / q_norm;

                float r_src = max(4.0, radius);
                vec3 factors = vec3(0.45, 0.15, -0.35);
                vec3 reflected;
                for (int ch = 0; ch < 3; ++ch) {
                    float f_ch = (ch == 0) ? factors.x : ((ch == 1) ? factors.y : factors.z);
                    vec2 s_px = center + (u_v - 0.5 + n_dir * bevel * 0.014 * f_ch) * vec2(r_src * 2.0, r_src * 2.0 * 0.68);
                    // Reflect beyond the sensor edge. Clamping used to smear the last row.
                    s_px = (1.-abs(mod(s_px/source_size,2.)-1.))*source_size;
                    s_px = clamp(s_px, source_size * 0.002, source_size * 0.998);
                    vec2 s_uv = s_px / source_size;
                    float val = texture(camera_tex, s_uv)[ch];
                    if (ch == 0) reflected.r = val;
                    else if (ch == 1) reflected.g = val;
                    else reflected.b = val;
                }

                float shade = 0.13+0.12*phase+0.17*rho+0.18*pane;
                vec3 sky = vec3(0.025,0.064,0.16)+vec3(0.05,0.18,0.22)*exp(-abs(horizon)*5.5);
                reflected = mix(reflected*vec3(0.82,0.94,1.),sky,shade);
                reflected += vec3(0.035,0.115,0.154)*pane*(1.+cos(arc*8.+mt*0.58));
                reflected += vec3(0.55,0.89,1.)*(0.16*bevel+facet*0.59);
                reflected = clamp(reflected,0.,1.);
                color = mix(color, reflected, inside * visibility);
            }

            // A cut silver edge with a second reflection displaced toward the
            // opposite side of the room. Keep the interior free of overlay lines.
            float width = clamp(1.4/r_px,0.003,0.024);
            float lip = 1.-smoothstep(0.0,width*1.25,abs(sdf));
            float inner = 1.-smoothstep(0.0,width,abs(sdf+0.043));
            float band = smoothstep(-0.064,-0.028,sdf)*(1.-smoothstep(-0.005,0.008,sdf));
            vec2 edge_normal = aq.x+aq.y > 1.55 && min(aq.x,aq.y)>0.66
                ? sign(q)*0.7071 : (aq.x>aq.y ? vec2(sign(q.x),0.) : vec2(0.,sign(q.y)));
            vec2 probe = center/source_size + (vec2(-q.x,q.y)*vec2(0.72,0.54)
                       - edge_normal*0.32)*radius/source_size;
            vec3 room = texture(camera_tex,clamp(probe,0.002,0.998)).rgb;
            float glint = pow(abs(dot(edge_normal,vec2(cos(mirror_angle+0.54),sin(mirror_angle+0.54)))),6.);
            vec3 silver = mix(room,vec3(0.68,0.80,0.87),0.27+0.21*glint);
            float fade = visibility * (mirror_closing == 1 ? visibility : 1.0);
            color = mix(color,silver*(0.67+0.30*glint),band*fade);
            vec3 bevel_light = (0.38+0.52*room)*vec3(0.85,0.96,1.0)*(lip+inner*0.52);
            color += bevel_light*fade*clamp(effect_gain,0.4,1.15);
            // Floating gilded splinters ride outside the glass, so the
            // reflection and its frozen fragments keep the same interior.
            vec2 orbit = vec2(q.x,q.y*0.68);
            float polar = atan(orbit.y,orbit.x);
            float ph = mirror_time*0.28;
            float shimmer = 0.54+0.46*cos(polar*6.-ph*2.);
            float rim = exp(-abs(sdf)*14.)*smoothstep(-0.09,-0.024,sdf);
            float strand = 0.028+0.058*(0.5+0.5*sin(polar*8.+ph));
            float silk = stroke(sdf-strand,width*0.64)*shimmer;
            silk += stroke(sdf-0.024,width*0.55)*(0.21+0.66*pow(shimmer,4.));
            float stepA = TAU/32.;
            float pointA = mod(polar-ph*0.21+stepA*0.5,stepA)-stepA*0.5;
            float dust = abs(pointA)*0.78+abs(sdf-strand-0.036)*0.53;
            float charm = stroke(dust-0.013,width*0.68);
            float star = exp(-abs(pointA)*270.-abs(sdf-strand-0.036)*39.)
                       + exp(-abs(pointA)*46.-abs(sdf-strand-0.036)*270.);
            vec3 gold = vec3(1.,0.80,0.49);
            vec3 edge_light = (gold*(silk+0.58*charm+star*0.84)
                               +vec3(0.11,0.42,0.65)*rim*0.42)*fade*(1.-smoothstep(0.145,0.21,sdf));
            color += edge_light * smoothstep(-0.015,0.018,sdf);
            bloom += edge_light*0.45*(1.-hand);
            float fingers = has_hands == 1 ? silhouette.r : 0.;
            color = mix(color, outside, fingers);
            bloom += bevel_light*fade*0.08*(1.-fingers);
        }
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // EFFECT OBJECTS:
    // KIND 1, 2: PHOTOREALISTIC LIQUID WATER ORB (晶莹剔透真实水球折射、连续流动焦散水纹、球面弯月高光、贴体旋涡水环)
    //            + (KIND 2) 3D TILTED MACH WATER SONIC BOOM CLOUD (3D 环腰圆锥水爆音爆云盘) & HYDRO-JET WAKE
    // KIND 3: WATER SPLASH & DROPLET BURST
    // KIND 4: REALISTIC 3D VOLUMETRIC ROLLING FIREBALL + SPIRAL VORTEX PLUME & DARK SOOT CONTRAST
    // ═══════════════════════════════════════════════════════════════════════════
    if (object_count > 0) {
        for (int i = 0; i < 12; i++) {
            if (i >= object_count) break;
            vec4 o = objects[i];
            vec4 m = object_motion[i];
            int kind = int(m.w + 0.5);
            vec2 c = map_point(o.xy);
            float r = max(2.0, o.z * s_scale);
            vec2 p = px - c;

            if (kind == 1 || kind == 2) {
                if (kind == 1 && length(p) > 1.90 * r) continue;
                vec3 under_water = color;
                vec3 prior_bloom = bloom;
                vec2 obj_vel = m.xy;
                // Compute motion and optical normals together in camera coordinates.
                p *= camera_axis;
                float speed = length(obj_vel);
                vec2 v_dir = (speed > 4.0) ? (obj_vel / speed) : normalize(vec2(1.0, -0.04));
                vec2 v_ort = vec2(-v_dir.y, v_dir.x);
                float stretch = kind == 1 ? min(speed / 5500.,0.045) : clamp(speed / 650.0, 0.0, 0.18);

                vec2 u_raw = p / r;
                float proj_par = dot(u_raw, v_dir);
                float proj_perp = dot(u_raw, v_ort);

                // ── KIND 2 BACKGROUND WAKE & AFT SONIC BOOM CONE (rendered behind the water sphere!) ──
                float front_boom_mask = 0.0;
                vec3 front_boom_col = vec3(0.0);
                if (kind == 2 && speed > 120.0 && proj_par > -3.80 && proj_par < 1.38 && abs(proj_perp) < 2.40) {
                    float shot_age = max(0.0, m.z);
                    float launch_burst = 0.62 + 0.38 * exp(-shot_age * 2.4);
                    float gain_w = clamp(effect_gain, 0.45, 1.30) * o.w;
                    float abs_perp = abs(proj_perp);

                    // 1. Streamlined High-Speed Hydro-Jet Slipstream & Receding Shockwave Rings (高速流线型破空水柱尾羽与扩散激波水环!)
                    if (proj_par < 0.10 && proj_par > -3.65) {
                        float wake_u = clamp((-proj_par + 0.10) / 3.75, 0.0, 1.0);
                        float wake_fade = pow(1.0 - wake_u, 1.55);
                        float jet_half_w = mix(0.76, 0.10, pow(wake_u, 0.72));
                        float jet_profile = exp(-pow(proj_perp / max(0.05, jet_half_w), 2.0));
                        float jet_flow = ridgedFbm(vec2(proj_par * 3.2 - time * 14.0, proj_perp * 4.5));
                        float jet_mist = fbm(vec2(proj_par * 2.4 - time * 10.0, proj_perp * 3.2));
                        float jet_core = exp(-pow(proj_perp / max(0.03, jet_half_w * 0.38), 2.0)) * (0.6 + 0.4 * jet_flow) * wake_fade;

                        // Coaxial receding hydro-shockwave rings punched along the trajectory
                        float wake_rings = 0.0;
                        for (int wr = 0; wr < 3; wr++) {
                            float fwr = float(wr);
                            float r_pos = -0.55 - mod(time * 3.2 + fwr * 0.95, 2.75);
                            float r_prog = clamp(-r_pos / 3.3, 0.0, 1.0);
                            float r_rad = 0.72 + r_prog * 0.65;
                            vec2 rp = vec2((proj_par - r_pos) / 0.22, proj_perp / r_rad);
                            float rd = abs(length(rp) - 1.0);
                            wake_rings += exp(-pow(rd / 0.12, 2.0)) * (1.0 - r_prog) * (0.65 + 0.35 * cos(atan(rp.y, rp.x) * 6.0));
                        }

                        // Atomized high-speed water droplets in the wake
                        vec2 drop_uv = vec2(proj_par * 3.2 - time * 12.0, proj_perp * 3.6);
                        vec2 did = floor(drop_uv);
                        vec2 df = fract(drop_uv) - 0.5;
                        vec2 drnd = hash22(did + vec2(37.1, 83.7));
                        float wake_drops = 0.0;
                        if (drnd.x > 0.46 && abs_perp < jet_half_w * 1.45) {
                            float d_r = length(df - (drnd - 0.5) * 0.35);
                            wake_drops = (1.0 - smoothstep(0.03, 0.13, d_r)) * wake_fade;
                        }

                        float wake_alpha = clamp((jet_profile * (0.35 + 0.45 * jet_mist) * wake_fade * 0.65 + jet_core * 0.75 + wake_rings * 0.72 + wake_drops * 0.90) * gain_w, 0.0, 0.85);
                        vec3 wake_col = mix(vec3(0.22, 0.62, 0.88), vec3(0.72, 0.92, 0.99), clamp(jet_flow * 0.6 + jet_core * 0.5, 0.0, 1.0));
                        wake_col = mix(wake_col, vec3(0.97, 0.995, 1.00), clamp(wake_rings * 0.8 + wake_drops + jet_core * 0.6, 0.0, 1.0));
                        color = mix(color, wake_col, wake_alpha);
                    }

                    // 2. 3D Tilted Prandtl-Glauert Conical Mach Vapor Disc & Skirt (3D 透视环腰圆锥「水爆音爆云」!)
                    // Swept-back conical disc centered at proj_par = -0.18 wrapping around the water orb
                    float disc_x = proj_par + 0.18 + 0.24 * pow(abs_perp, 1.25);
                    vec2 d_ell = vec2(disc_x / 0.34, proj_perp / 1.58);
                    float d_r = length(d_ell);
                    float d_ang = atan(d_ell.y, d_ell.x);
                    if (d_r < 1.35) {
                        float n_mach = ridgedFbm(vec2(d_r * 4.5 - time * 9.0, d_ang * 3.8));
                        float n_soft = fbm(vec2(d_r * 3.0 - time * 6.5, d_ang * 5.0 + 2.1));
                        // Dense conical vapor cloud peaking around d_r in [0.48, 1.05] with radial shock striations
                        float ring_profile = smoothstep(0.32, 0.62, d_r) * (1.0 - smoothstep(0.78, 1.28, d_r - 0.12 * n_soft));
                        float radial_spikes = pow(0.5 + 0.5 * cos(d_ang * 14.0 - time * 4.0), 2.2) * smoothstep(0.55, 1.15, d_r) * (1.0 - smoothstep(1.05, 1.34, d_r));
                        float boom_val = clamp((ring_profile * (0.62 + 0.48 * n_mach) + radial_spikes * 0.55) * launch_burst, 0.0, 1.35);
                        vec3 b_col = mix(vec3(0.36, 0.68, 0.88), vec3(0.84, 0.95, 1.00), smoothstep(0.15, 0.70, boom_val));
                        b_col = mix(b_col, vec3(0.98, 1.00, 1.00), smoothstep(0.55, 1.15, boom_val + n_mach * 0.3));
                        // Back half of the 3D tilted cone renders behind the sphere; front half renders over the sphere waist!
                        if (proj_par < -0.12) {
                            color = mix(color, b_col, clamp(boom_val * 0.78 * gain_w, 0.0, 0.86));
                        } else {
                            front_boom_mask = clamp(boom_val * 0.82 * gain_w, 0.0, 0.88);
                            front_boom_col = b_col;
                        }
                        bloom += b_col * boom_val * 0.22 * gain_w;
                    }
                }

                vec2 u = v_dir * (proj_par / (1.0 + stretch * (proj_par < 0.0 ? 1.12 : 0.55)))
                       + v_ort * (proj_perp * sqrt(1.0 + stretch * 0.55));

                float u_len = length(u);
                float ang = atan(u.y, u.x);

                // Organic Swirling Liquid Tendrils & Suspended Micro-Droplets Hugging the Sphere (贴体流动水旋涡与悬浮小水珠!)
                if (u_len > 0.88 && u_len < 1.36) {
                    float swirl_a = ang + time * 2.4 - u_len * 3.2;
                    float tendril = pow(0.5 + 0.5 * sin(swirl_a * 3.0), 3.0)
                                  * exp(-pow((u_len - 1.05) / 0.11, 2.0))
                                  * (0.5 + 0.5 * fbm(u * 3.5 - time * 2.0));
                    // 6 orbiting spherical water beads around the main orb
                    float droplets = 0.0;
                    float drop_spec = 0.0;
                    for (int d_i = 0; d_i < 6; d_i++) {
                        float fd = float(d_i);
                        float da = fd * TAU / 6.0 + time * (1.1 + 0.15 * (d_i % 2 == 0 ? 1.0 : -1.0));
                        float dr_orb = 1.12 + 0.08 * sin(time * 2.2 + fd * 1.7);
                        vec2 d_pos = vec2(cos(da), sin(da) * 0.72) * dr_orb;
                        float rad_b = 0.048 + 0.016 * cos(fd * 2.3);
                        float dist_b = length(u - d_pos);
                        if (dist_b < rad_b) {
                            float bz = sqrt(max(0.0, 1.0 - (dist_b / rad_b) * (dist_b / rad_b)));
                            droplets = max(droplets, 1.0 - smoothstep(rad_b * 0.7, rad_b, dist_b));
                            drop_spec = max(drop_spec, pow(bz, 12.0));
                        }
                    }
                    vec3 sur_water = vec3(0.48, 0.86, 0.98) * (tendril * 0.65 + droplets * 0.75) + vec3(0.98, 1.00, 1.00) * (tendril * 0.35 + drop_spec * 1.15);
                    color = mix(color, sur_water, clamp((tendril * 0.20 + droplets * 0.58) * o.w, 0.0, 0.82));
                }

                float slosh = 0.022 * sin(ang * 3.0 - time * 3.8 + m.z)
                            + 0.012 * cos(ang * 5.0 + time * 5.2)
                            + 0.007 * sin(ang * 7.0 - time * 6.8);
                float undulation = noise(u * 6.0 + vec2(time * 0.66, -time * 1.28)) - 0.5;
                vec2 u_liq = u * (1.0 - slosh + undulation * 0.042);
                float d2 = dot(u_liq, u_liq);

                if (d2 < 1.0) {
                    float z = sqrt(max(0.0, 1.0 - d2));
                    vec2 wp = u_liq * 2.0 + vec2(time * 1.05, -time * 0.85);
                    vec2 warp_w = vec2(
                        fbm(wp + vec2(0.0, time * 0.6)) - 0.5,
                        fbm(wp + vec2(3.7, -time * 0.6)) - 0.5
                    );
                    float h0 = fbm(wp + warp_w * 0.65);
                    float hx = fbm(wp + warp_w * 0.65 + vec2(0.08, 0.0)) - h0;
                    float hy = fbm(wp + warp_w * 0.65 + vec2(0.0, 0.08)) - h0;
                    vec3 N = normalize(vec3(u_liq.x + hx * 1.35, u_liq.y + hy * 1.35, z));

                    // Snell spherical lens refraction of the background camera feed
                    vec3 R_vec = refract(vec3(0.0, 0.0, -1.0), N, 1.0 / 1.333);
                    // Use lens radius in source pixels. A mirrored preview must bend
                    // the same scene inward, independent of aspect ratio or zoom.
                    vec2 lens = o.z / source_size;
                    vec2 refr_uv = clamp(cam_uv + R_vec.xy * lens * (1.38 - 0.42*z), 0.002, 0.998);
                    vec2 dispersion = N.xy * lens * 0.012 * (1.0-z);
                    vec2 reflection_uv = clamp(cam_uv - lens * N.xy * (1.8 + 1.2*z), 0.002, 0.998);
                    vec2 spread = lens * 0.066;
                    vec3 environment = (texture(camera_tex, reflection_uv).rgb * 2.0
                                      + texture(camera_tex, clamp(reflection_uv + spread,0.002,0.998)).rgb
                                      + texture(camera_tex, clamp(reflection_uv - spread,0.002,0.998)).rgb) * 0.25;
                    vec3 refracted_bg = vec3(
                        texture(camera_tex, clamp(refr_uv + dispersion, vec2(0.002), vec2(0.998))).r,
                        texture(camera_tex, refr_uv).g,
                        texture(camera_tex, clamp(refr_uv - dispersion, vec2(0.002), vec2(0.998))).b
                    );

                    // Natural crystal-clear aqua refraction & bottom-right internal caustic focusing
                    float focus_grad = clamp(dot(u_liq, normalize(vec2(0.52, 0.62))) * 0.62 + 0.38, 0.0, 1.0);
                    float path_len = (1.0 - z * 0.68) * 1.20;
                    vec3 absorption = exp(-vec3(0.13, 0.036, 0.012) * path_len);
                    vec3 clear_water = refracted_bg * absorption
                                     + vec3(0.02, 0.14, 0.26) * (1.0 - z) * 0.20
                                     + vec3(0.10, 0.44, 0.66) * pow(focus_grad, 2.1) * z * 0.27;

                    // Continuous interconnected ridged caustic network
                    vec2 caust_uv = N.xy * 2.5 + warp_w * 0.85 + vec2(time * 0.75, -time * 0.55);
                    float caust_net = ridgedFbm(caust_uv);
                    float smooth_caustic = pow(clamp(caust_net, 0.0, 1.0), 2.4) * z * (0.38 + 0.62 * focus_grad);

                    // Sub-surface Total Internal Reflection (TIR) luminous crescent at the lower-right rim
                    float tir_crescent = pow(max(0.0, dot(N, normalize(vec3(0.52, 0.60, 0.58)))), 7.0) * pow(1.0 - z, 1.20);

                    // Broad Curved Spherical Meniscus Highlight & Crisp Fresnel Rim (真实水滴球面弯月形通透高光带!)
                    float fresnel = 0.05 + 0.95 * pow(1.0 - max(0.0, N.z), 3.4);
                    float r_norm = sqrt(d2);
                    float a_norm = atan(u_liq.y + hx * 0.18, u_liq.x + hy * 0.18);
                    float arc_ang = abs(mod(a_norm - (-2.18) + PI, TAU) - PI);
                    float meniscus_arc = exp(-pow((r_norm - 0.72) / 0.085, 2.0)) * exp(-pow(arc_ang / 0.62, 2.0));
                    float meniscus_dot = exp(-pow(length(u_liq - vec2(-0.34, -0.58)) / 0.065, 2.0));
                    vec3 H_secondary = normalize(vec3(0.38, 0.44, 0.81));
                    float spec_back = pow(max(0.0, dot(N, H_secondary)), 28.0) * (1.0 - z) * 0.48;

                    // Internal rising micro-bubbles following swirl streamlines
                    float bubbles = 0.0;
                    for (int b_i = 0; b_i < 4; b_i++) {
                        float fb = float(b_i);
                        float by = 0.52 - mod(time * (0.32 + fb * 0.07) + fb * 0.39, 1.04);
                        float bx = sin(time * 1.6 + fb * 2.3) * 0.26 + (fb - 1.5) * 0.14;
                        vec2 bp = u_liq - vec2(bx, by);
                        float br = 0.024 + 0.010 * sin(fb * 3.1);
                        float bd = length(bp);
                        if (bd < br && d2 < 0.74) {
                            float bz = sqrt(max(0.0, 1.0 - (bd / br) * (bd / br)));
                            bubbles += pow(1.0 - bz, 2.0) * 0.85 + (1.0 - smoothstep(0.0, br * 0.42, length(bp + vec2(br * 0.28, br * 0.28)))) * 1.25;
                        }
                    }

                    vec3 water_rgb = mix(clear_water, environment, 0.045 + 0.66 * fresnel)
                                   + vec3(0.38, 0.86, 1.00) * (smooth_caustic * 0.26 + tir_crescent * 0.72)
                                   + vec3(0.78, 0.95, 1.00) * (fresnel * 0.64 + spec_back)
                                   + vec3(0.98, 1.00, 1.00) * (meniscus_arc * 0.48 + meniscus_dot * 0.78 + bubbles * 0.72) * (0.88 + environment * 0.54);

                    // Broken highlights follow the moving surface instead of a fixed white ring.
                    float fold = 0.77 + 0.10 * (h0 - 0.5) + 0.05 * undulation;
                    float glint = 1.0 - smoothstep(0.002, 0.025, abs(r_norm - fold + hy*0.7));
                    float grazing = smoothstep(0.32, 0.94, r_norm) * (1.0 - smoothstep(0.95,1.0,r_norm));
                    float sparkle = smoothstep(0.36, 0.76, caust_net) * grazing;
                    water_rgb += (vec3(0.54,0.75,0.88) + environment*0.42)
                               * (sparkle * 0.36 + glint * (0.075 + 0.47 * meniscus_arc));
                    float edge_aa = (1.0 - smoothstep(0.946, 1.0, d2)) * o.w;
                    color = mix(color, water_rgb, edge_aa);
                    bloom += (vec3(0.55, 0.90, 1.0) * (fresnel * 0.30 + tir_crescent * 0.38) + vec3(1.0) * (meniscus_arc * 0.55 + meniscus_dot * 0.65)) * edge_aa;
                }

                if (kind == 1) {
                    float pool = 1.0 - smoothstep(0.80, 1.90, u_len);
                    float ripple = sin(15.0*u.y + 3.5*sin(5.0*u.x - time*2.0) + time*3.0);
                    float caustic = pool * o.w * (0.12 + 0.28 * pow(max(0.0, ripple), 6.0));
                    vec3 wet = bounce(under_water, vec3(0.32, 0.82, 1.0), caustic);
                    color = mix(color, wet, hand);
                    bloom = mix(bloom, prior_bloom, hand);
                }
                // Composite the front half of the 3D Mach sonic-boom vapor ring & leading bow shockwave over the flying orb!
                if (kind == 2 && speed > 120.0) {
                    if (front_boom_mask > 0.01) {
                        color = mix(color, front_boom_col, front_boom_mask);
                    }
                    if (proj_par > 0.25 && proj_par < 1.34 && abs(proj_perp) < 1.32) {
                        float gain_w = clamp(effect_gain, 0.45, 1.30) * o.w;
                        float bow_curve = 1.06 - 0.36 * proj_perp * proj_perp;
                        float bow_d = abs(proj_par - bow_curve);
                        float bow_arc = exp(-pow(bow_d / 0.065, 2.0)) * (1.0 - smoothstep(0.62, 1.24, abs(proj_perp)));
                        vec3 bow_col = mix(vec3(0.62, 0.88, 0.98), vec3(0.98, 1.00, 1.00), bow_arc);
                        color = mix(color, bow_col, clamp(bow_arc * 0.82 * gain_w, 0.0, 0.86));
                    }
                }
            }
            else if (kind == 3) {
                float age = m.z;
                float fade = clamp(1.0 - age / 1.05, 0.0, 1.0);
                vec2 u = p / r;
                float dist = length(u);
                float mist_r = 0.30 + age * 1.90;
                float ripple_d = dist-mist_r;
                float travel = exp(-abs(ripple_d)*4.8)*sin(ripple_d*21.0)*fade;
                vec2 wave_uv = cam_uv + u*camera_axis*travel*0.128*o.z/source_size;
                vec3 wet_glass = texture(camera_tex,clamp(wave_uv,0.002,0.998)).rgb;
                color = mix(color,wet_glass,fade);
                float mist_ring = exp(-pow((dist - mist_r) * 3.4, 2.0)) * fbm(u * 4.0 + time * 2.2) * fade;
                float splash_spec = 0.0, splash_body = 0.0;
                for (int k = 0; k < 28; k++) {
                    float fk = float(k);
                    float a = fk * 2.39996 + o.w;
                    float spd = 0.80 + 1.05 * fract(sin(fk * 43.17) * 197.3);
                    vec2 pos = vec2(cos(a), sin(a)) * (0.15 + age * spd * 1.70) + vec2(0.0, age * age * 1.10);
                    float dr = mix(0.032, 0.082, fract(fk * 0.37)) * fade;
                    float d_drop = length(u - pos);
                    if (d_drop < dr) {
                        float dz = sqrt(max(0.0, 1.0 - (d_drop / dr) * (d_drop / dr)));
                        vec2 lens_normal = (u-pos)/dr;
                        vec2 drop_uv = cam_uv - lens_normal*camera_axis*dr*o.z/source_size;
                        color = mix(color,texture(camera_tex,clamp(drop_uv,0.002,0.998)).rgb,0.84*fade);
                        splash_body += 0.42 * (1.0 - dz);
                        splash_spec += pow(max(0.,dot(vec3(lens_normal,dz),normalize(vec3(-0.48,-0.60,0.71)))),36.);
                    }
                }
                vec3 sp_col = vec3(0.68, 0.92, 1.00) * (mist_ring * 0.65 + splash_body * 0.75) + vec3(1.0) * splash_spec * 1.25;
                color += sp_col * fade * clamp(effect_gain, 0.45, 1.30);
                bloom += sp_col * fade * 0.35;
            }
            // ── KIND 4: REALISTIC 3D VOLUMETRIC ROLLING FIREBALL + SPIRAL VORTEX PLUME & DARK SOOT CONTRAST ──
            else if (kind == 4) {
                vec2 obj_vel = m.xy;
                if (mirrored == 1) obj_vel.x = -obj_vel.x;
                float dist2 = dot(p,p) / (r*r);
                if (dist2 > 22.0) continue;
                float flicker = 0.95 + 0.09*sin(time*8.1 + m.z*3.7) + 0.055*sin(time*13.7 + float(i));
                float light = flicker * o.w * clamp(effect_gain,0.45,1.25)
                            * (1.0 - smoothstep(8.0,22.0,dist2)) / (1.0 + 0.61*dist2);
                vec3 amber = vec3(1.0,0.32,0.043);
                color *= 1.0 - vec3(0.,0.038,0.23) * min(1.0,light*1.45);
                color = bounce(color, amber, light * (1.50 + 1.16 * silhouette.g));
                color += (1.0 - color) * amber * light * (0.098 + 0.12 * silhouette.g);
                vec3 lit_surface = color;
                vec3 prior_bloom = bloom;
                float shear_x = clamp(-obj_vel.x / 420.0, -0.45, 0.45);

                vec2 u = vec2(p.x / r, (p.y + r * 0.42) / (r * 1.55));
                if (abs(u.x) < 1.45 && u.y > -1.15 && u.y < 0.85) {
                    float raw_h = (0.52 - u.y) / 1.48;
                    float h = clamp(raw_h, 0.0, 1.0);
                    float phase_seed = m.z * 3.7;
                    u.x -= shear_x * pow(h, 1.25) * 0.55;

                    // Upward swirling fluid domain warp (genuine rolling Kelvin-Helmholtz billows!)
                    vec2 flow_p = vec2(u.x * 2.2, u.y * 2.2 + time * 4.8 + phase_seed);
                    vec2 warp1 = vec2(
                        fbm(flow_p * 1.3 + vec2(0.0, time * 1.5)) - 0.5,
                        fbm(flow_p * 1.3 + vec2(4.7, -time * 1.5)) - 0.5
                    );
                    vec2 warp2 = vec2(
                        fbm((flow_p + warp1 * 0.85) * 2.6 - vec2(time * 2.2, 0.0)) - 0.5,
                        fbm((flow_p + warp1 * 0.85) * 2.6 + vec2(0.0, time * 2.2)) - 0.5
                    );
                    vec2 p_warped = u + warp1 * (0.28 + 0.42 * h) + warp2 * (0.14 + 0.25 * h);

                    // Rounded 3D Fireball Base + Spiraling Upward Plume Envelope (NO flat bottom cut!)
                    vec2 orb_center = vec2(0.0, 0.16);
                    float d_orb = length((p_warped - orb_center) / vec2(0.58, 0.48));
                    float sway_plume = sin(h * 4.5 - time * 5.5 + phase_seed) * 0.16 * pow(h, 1.2);
                    float plume_w = mix(0.56, 0.06, pow(h, 1.15));
                    float d_plume = length(vec2((p_warped.x - sway_plume) / max(0.06, plume_w), max(0.0, abs(raw_h - 0.48) - 0.32) / 0.28));
                    d_plume += (1.0 - smoothstep(-0.03, 0.12, raw_h)) * 1.4;
                    float vessel_d = min(d_orb, d_plume);

                    float billow = fbm(flow_p * 1.8 + warp1 * 1.4);
                    float sharp_sheet = ridgedFbm(flow_p * 2.4 + warp2 * 1.6);
                    float dark_soot_turbulence = fbm(flow_p * 3.2 - warp1 * 1.8 + vec2(2.3, -time * 3.5));

                    // Turbulent Helical Fire-Dragon Vortex Streams wrapping around the fireball
                    float spiral_tongues = 0.0;
                    for (int st = 0; st < 2; st++) {
                        float fst = float(st) * PI;
                        float s_x = sin(h * 6.2 - time * 6.5 + fst + phase_seed) * mix(0.54, 0.12, h);
                        float s_d = abs(p_warped.x - s_x);
                        float s_w = mix(0.18, 0.04, h) * (0.6 + 0.6 * billow);
                        spiral_tongues += exp(-pow(s_d / max(0.03, s_w), 2.0)) * smoothstep(0.02, 0.20, h) * (1.0 - smoothstep(0.75, 0.98, h));
                    }

                    float radial_contain = 1.0 - smoothstep(0.55, 1.32, vessel_d);
                    float raw_density = clamp((1.15 - vessel_d * 0.85) * 0.72 + sharp_sheet * 0.48 + billow * 0.35 + spiral_tongues * 0.55, 0.0, 1.6) * radial_contain;

                    // Carve dark, rolling smoke/soot pockets into the outer & upper flame billows for photorealistic 3D depth!
                    float soot_carve = smoothstep(0.42, 0.82, dark_soot_turbulence) * smoothstep(0.35, 0.95, vessel_d) * (0.35 + 0.65 * h);
                    float temp = clamp(raw_density - soot_carve * 0.52, 0.0, 1.45);
                    float soot_smoke = clamp(raw_density * soot_carve * 1.35, 0.0, 0.85);

                    float sparks = 0.0;
                    if (vessel_d < 1.38) {
                        for (int e_i = 0; e_i < 2; e_i++) {
                            float fe = float(e_i);
                            vec2 s_uv = vec2(
                                u.x * (5.5 + fe * 2.5) + warp1.x * 2.2,
                                u.y * (4.5 + fe * 2.0) + time * (6.8 + fe * 2.6) + phase_seed
                            );
                            vec2 sid = floor(s_uv);
                            vec2 sf = fract(s_uv) - 0.5;
                            vec2 srnd = hash22(sid + vec2(47.1 + fe * 23.0, 89.3));
                            if (srnd.x > 0.56) {
                                vec2 sj = (srnd - 0.5) * 0.40;
                                vec2 sd = rot(warp1.x * 0.8) * (sf - sj) * vec2(1.6, 0.62);
                                sparks += (1.0 - smoothstep(0.012, 0.11, length(sd))) * (1.0 - smoothstep(0.65, 1.38, vessel_d));
                            }
                        }
                    }

                    if (temp > 0.02 || soot_smoke > 0.03 || sparks > 0.01) {
                        vec3 c_soot = vec3(0.06, 0.02, 0.02);
                        vec3 c_crimson = vec3(0.68, 0.05, 0.01);
                        vec3 c_vermilion = vec3(0.98, 0.26, 0.01);
                        vec3 c_gold = vec3(1.00, 0.72, 0.10);
                        vec3 c_white_core = vec3(1.00, 0.99, 0.92);

                        vec3 fire_rgb = mix(c_soot, c_crimson, smoothstep(0.02, 0.28, temp));
                        fire_rgb = mix(fire_rgb, c_vermilion, smoothstep(0.24, 0.54, temp));
                        fire_rgb = mix(fire_rgb, c_gold, smoothstep(0.50, 0.82, temp));
                        fire_rgb = mix(fire_rgb, c_white_core, smoothstep(0.78, 1.20, temp));

                        fire_rgb = mix(fire_rgb, c_soot, clamp(soot_smoke * (1.0 - smoothstep(0.55, 0.95, temp)), 0.0, 0.72));
                        fire_rgb += vec3(1.0, 0.82, 0.32) * sparks * 1.50;

                        float bounds_fade = (1.0 - smoothstep(1.20, 1.45, abs(u.x)))
                                          * smoothstep(-1.15, -0.95, u.y)
                                          * (1.0 - smoothstep(0.65, 0.85, u.y));
                        float alpha = clamp(smoothstep(0.02, 0.22, temp + soot_smoke * 0.5) * 0.95 + sparks, 0.0, 1.0) * o.w * bounds_fade;
                        float gain_f = clamp(effect_gain, 0.45, 1.30);
                        float density = smoothstep(0.06, 0.90, temp);
                        vec3 source_fire = clamp(fire_rgb * (0.80 + 0.20 * gain_f), 0.0, 1.0);
                        source_fire = max(source_fire, color * (1.0 - 0.45 * soot_smoke));
                        color = mix(color, source_fire, alpha * (0.32 + 0.68 * density));
                        bloom += (fire_rgb * smoothstep(0.45, 1.15, temp) * 0.50 + vec3(1.0, 0.72, 0.22) * sparks * 0.65) * o.w * gain_f * bounds_fade;
                        color = mix(color, lit_surface, hand);
                        bloom = mix(bloom, prior_bloom, hand);
                    }
                }
            }
        }
    }

    for (int i = 0; i < 8; i++) {
        if (i >= slash_count) break;
        vec4 s = slashes[i];
        vec2 info = slash_data[i];
        float age = info.x;
        float fade = clamp(1.0 - age / 0.80, 0.0, 1.0);
        vec2 a = map_point(s.xy);
        vec2 b = map_point(s.zw);
        vec2 ba = b - a;
        vec2 pa = px - a;
        float t = clamp(dot(pa, ba) / max(1.0, dot(ba, ba)), 0.0, 1.0);
        vec2 normal = normalize(vec2(-ba.y, ba.x));
        float arc = sin(t * PI) * max(16.0, length(ba) * 0.08);
        vec2 curve = a + ba * t + normal * arc;
        float d = length(px - curve);
        float w = (8.0 + info.y * 10.0) * sin(t * PI);
        float blade = (exp(-d / max(2.0, w * 0.32)) + 0.35 * exp(-d / max(8.0, w * 1.4))) * fade;
        vec3 slash_col = vec3(0.62, 0.88, 1.0) * blade;
        color += slash_col * clamp(effect_gain, 0.35, 1.2);
        bloom += slash_col * 0.20;
    }

    frag_color = vec4(clamp(color, 0.0, 1.0), 1.0);
    bloom_color = vec4(clamp(bloom, 0.0, 1.0), 1.0);
}
