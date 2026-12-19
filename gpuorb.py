"""GPU-rendered orb (OpenGL 3.3 fragment shader, runs on the laptop's Intel GPU).

A real ray-traced glass sphere: refracts the screen behind it with dispersion, holds a glowing
plasma volume (ray-marched 3D noise), a two-tone liquid split by a glossy S-shaped membrane,
iridescent thin-film rim, rim light, specular highlights and a soft bloom around it.
Rendered at 2x and downsampled for smooth edges.
"""
from __future__ import annotations

import numpy as np

VERT = """
#version 330
in vec2 pos; out vec2 uv;
void main(){ uv = pos; gl_Position = vec4(pos, 0.0, 1.0); }
"""

FRAG = """
#version 330
in vec2 uv; out vec4 frag;
uniform float t, R, lvl, plasma, membrane, swirl, frost, rimI, glowI, wave;
uniform vec3 cDeep, cLight, cRim, cGlow;
uniform mat3 rot;
uniform sampler2D bg; uniform float hasBg;

float hash(vec3 p){ p = fract(p*0.3183099 + 0.1); p *= 17.0; return fract(p.x*p.y*p.z*(p.x+p.y+p.z)); }
float noise(vec3 x){
  vec3 i = floor(x), f = fract(x); f = f*f*(3.0-2.0*f);
  return mix(mix(mix(hash(i+vec3(0,0,0)),hash(i+vec3(1,0,0)),f.x), mix(hash(i+vec3(0,1,0)),hash(i+vec3(1,1,0)),f.x),f.y),
             mix(mix(hash(i+vec3(0,0,1)),hash(i+vec3(1,0,1)),f.x), mix(hash(i+vec3(0,1,1)),hash(i+vec3(1,1,1)),f.x),f.y), f.z);
}
float fbm(vec3 p){ float a=0.5, s=0.0; for(int i=0;i<3;i++){ s+=a*noise(p); p=p*2.03+vec3(1.7,9.2,3.1); a*=0.5; } return s; }
vec3 spectrum(float h){ return 0.5 + 0.5*cos(6.28318*(h + vec3(0.0, 0.33, 0.67))); }

vec3 sampleBg(vec2 p){ return texture(bg, clamp(p*0.5+0.5, 0.0, 1.0)).rgb; }

void main(){
  float r = length(uv);
  vec3 outc = vec3(0.0); float a = 0.0;
  if (r < R) {
    float z = sqrt(R*R - r*r);
    vec3 N = vec3(uv, z) / R;
    float edge = 1.0 - N.z;
    float F = 0.04 + 0.96*pow(edge, 3.0);

    // ---- refraction of the screen behind (with dispersion), frosted when resting ----
    vec3 refr = vec3(0.06,0.06,0.08);
    if (hasBg > 0.5) {
      vec2 o = -N.xy * (0.35 + 0.25*edge) * R;
      vec2 base = uv*0.55;
      refr.r = sampleBg(base + o*1.00).r; refr.g = sampleBg(base + o*1.07).g; refr.b = sampleBg(base + o*1.14).b;
      if (frost > 0.01) {
        vec3 acc = vec3(0.0);
        for (int k=0;k<8;k++){ float an = float(k)*0.785; acc += sampleBg(base + o + vec2(cos(an),sin(an))*0.12*frost); }
        refr = mix(refr, acc/8.0, frost);
      }
    }

    // ---- ray-march the inside: plasma + two liquids + membrane ----
    vec3 ro = vec3(uv, z), rd = vec3(0.0, 0.0, -1.0);
    float len = 2.0*z; int STEPS = 16; float dt = len/float(STEPS);
    vec3 emit = vec3(0.0); float trans = 1.0; float lip = 0.0; float deepAmt = 0.0;
    float prevSide = 0.0;
    for (int i=0;i<STEPS;i++){
      vec3 p = ro + rd*(dt*(float(i)+0.5));
      vec3 q = rot * (p / R);                            // object space (tumbles)
      // membrane: S-shaped sheet through the core
      float sheet = q.y - (0.30 + wave*0.25)*sin(q.x*2.4 + t*1.1) - 0.12*sin(q.z*3.0 - t*0.8);
      float side = step(0.0, sheet);
      if (i>0 && side != prevSide) lip += 1.0;
      prevSide = side;
      deepAmt += (1.0-side) * membrane / float(STEPS);
      // plasma: domain-warped noise, brighter towards the centre
      vec3 w = q*1.6 + vec3(0.0, 0.0, t*0.35);
      w += 0.6*vec3(fbm(w+vec3(t*0.2)), fbm(w+vec3(4.3)), fbm(w-vec3(t*0.15)));
      float d = fbm(w*1.3);
      d = smoothstep(0.42, 0.92, d) * (1.0 - 0.55*length(q));
      // swirl fibres when working
      float ang = atan(q.y, q.x);
      float fib = pow(0.5+0.5*sin(ang*7.0 + length(q.xy)*14.0 - t*5.0), 22.0) * swirl * (1.0-length(q));
      vec3 pc = mix(cDeep, cLight, side*membrane + (1.0-membrane)*d);
      pc = mix(pc, spectrum(d*0.6 + t*0.05 + q.y*0.3), 0.22);
      vec3 e = pc * (d*plasma*2.8) + spectrum(ang*0.16 + t*0.1)*fib*1.4;
      emit += e * trans * dt / R * 2.2;
      trans *= exp(-d*plasma*dt/R*1.2);
    }
    // two liquids tint what you see through them
    refr = refr * 0.55;                                     // smoked glass: what's behind shows, darker
    vec3 liquid = mix(cLight*0.30, cDeep*0.22, clamp(deepAmt*1.5, 0.0, 1.0)) * (0.45 + 0.55*N.z);
    vec3 body = mix(refr, liquid, 0.45*membrane + 0.25);
    body += emit;
    // glossy lip where the ray crossed the membrane
    body += min(lip, 1.0) * membrane * (0.55 + 0.45*spectrum(uv.x*0.8 + t*0.07)) * 0.55;

    // ---- surface: thin-film iridescence, rim light, speculars ----
    vec3 film = spectrum(edge*1.3 + atan(uv.y, uv.x)*0.08 + t*0.03);
    body = mix(body, film*0.8, F*0.35);
    body += cRim * pow(edge, 2.2) * rimI;
    body += cRim * smoothstep(0.90, 1.0, r/R) * 0.6 * rimI;
    vec3 L = normalize(vec3(-0.45, 0.6, 0.65)), H = normalize(L + vec3(0,0,1));
    body += vec3(1.0) * (pow(max(dot(N,H),0.0), 140.0)*0.9 + pow(max(dot(N,H),0.0), 14.0)*0.06);
    vec3 L2 = normalize(vec3(0.55, -0.55, 0.6)), H2 = normalize(L2 + vec3(0,0,1));
    body += cRim * pow(max(dot(N,H2),0.0), 60.0) * 0.5;
    float aa = clamp((R - r) * 400.0, 0.0, 1.0);             // anti-aliased silhouette
    body = 1.0 - exp(-body*1.35);                            // soft tone map that keeps colours rich
    outc = body; a = aa;
  }
  // ---- bloom outside the sphere ----
  float g = exp(-max(r - R, 0.0) * 22.0) * glowI;
  vec3 gl = cGlow * g;
  outc = outc * a + gl * (1.0 - a);
  float alpha = clamp(a + g * (1.0 - a), 0.0, 1.0);
  frag = vec4(outc / max(alpha, 1e-4), alpha);
}
"""


class GpuOrb:
    def __init__(self, size: int = 132, ss: int = 2):
        import moderngl
        self.size, self.ss = size, ss
        n = size * ss
        self.ctx = moderngl.create_standalone_context()
        self.prog = self.ctx.program(vertex_shader=VERT, fragment_shader=FRAG)
        quad = np.array([-1, -1, 1, -1, -1, 1, 1, 1], np.float32)
        self.vao = self.ctx.vertex_array(self.prog, [(self.ctx.buffer(quad.tobytes()), "2f", "pos")])
        self.fbo = self.ctx.simple_framebuffer((n, n), components=4)
        self.bgtex = self.ctx.texture((size, size), 3)
        self.bgtex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.renderer = self.ctx.info["GL_RENDERER"]

    def render(self, params: dict, bg: np.ndarray | None) -> np.ndarray:
        """-> (size, size, 4) float32 straight RGBA 0..255."""
        u = self.prog
        for k, v in params.items():
            if k in u and k != "rot":
                u[k].value = tuple(float(x) for x in v) if isinstance(v, (list, tuple, np.ndarray)) else float(v)
        if "rot" in params and "rot" in u:
            u["rot"].write(np.asarray(params["rot"], np.float32).T.copy().tobytes())
        if bg is not None:
            self.bgtex.write(np.flipud(np.clip(bg, 0, 255)).astype(np.uint8).tobytes())
            self.bgtex.use(0)
            u["bg"].value = 0
            u["hasBg"].value = 1.0
        else:
            u["hasBg"].value = 0.0
        self.fbo.use()
        self.fbo.clear(0, 0, 0, 0)
        self.vao.render(mode=5)        # triangle strip
        n = self.size * self.ss
        img = np.frombuffer(self.fbo.read(components=4), np.uint8).reshape(n, n, 4)[::-1].astype(np.float32)
        if self.ss > 1:                # downsample: premultiplied average for clean edges
            a = img[..., 3:4] / 255
            pm = np.concatenate([img[..., :3] * a, a], -1)
            pm = pm.reshape(self.size, self.ss, self.size, self.ss, 4).mean(axis=(1, 3))
            al = pm[..., 3:4]
            img = np.concatenate([pm[..., :3] / np.maximum(al, 1e-6), al * 255], -1)
        return img
