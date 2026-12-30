/**
 * MITRA 6 — WebGL2 3D Quantum Crystal & Titanium Gimbal Assembly
 * Faithful port of graphics/QuantumGeometry.swift, graphics/MitraShaders.metal,
 * and graphics/MitraOrbScene.swift, refined for precision aerospace/horology contrast.
 * Zero external dependencies.
 */

const VISUAL_PROFILES = {
  idle:          { p: [0.557, 0.922, 1.000], s: [0.561, 0.659, 0.745], r1: 0.104, r2: -0.072, r3: 0.039, breath: 0.72, intensity: 0.96, ps: 0.14, scan: 0.0, pulse: 0.0, zoom: 0.0 },
  wakeListening: { p: [0.557, 0.922, 1.000], s: [0.322, 0.898, 1.000], r1: 0.18,  r2: -0.12,  r3: 0.24,  breath: 1.05, intensity: 1.06, ps: 0.24, scan: 1.0, pulse: 0.14, zoom: 0.0 },
  wakeDetected:  { p: [0.920, 0.985, 1.000], s: [0.557, 0.922, 1.000], r1: 0.88,  r2: -0.56,  r3: 0.46,  breath: 2.2,  intensity: 1.38, ps: 0.72, scan: 0.65, pulse: 0.92, zoom: -0.28 },
  recording:     { p: [0.557, 0.922, 1.000], s: [0.810, 0.900, 0.960], r1: 0.34,  r2: -0.23,  r3: 0.15,  breath: 1.45, intensity: 1.16, ps: 0.40, scan: 0.35, pulse: 0.34, zoom: -0.14 },
  processing:    { p: [0.380, 0.720, 1.000], s: [0.557, 0.922, 1.000], r1: 0.68,  r2: -0.82,  r3: 0.44,  breath: 2.0,  intensity: 1.22, ps: 0.62, scan: 0.85, pulse: 0.48, zoom: -0.10 },
  executing:     { p: [0.557, 0.922, 1.000], s: [0.322, 0.680, 0.980], r1: 0.56,  r2: -0.66,  r3: 0.34,  breath: 1.75, intensity: 1.24, ps: 0.56, scan: 1.0, pulse: 0.58, zoom: -0.12 },
  speaking:      { p: [0.380, 0.920, 0.780], s: [0.557, 0.922, 1.000], r1: 0.31,  r2: -0.22,  r3: 0.14,  breath: 1.35, intensity: 1.18, ps: 0.36, scan: 0.20, pulse: 0.30, zoom: -0.12 },
  success:       { p: [0.380, 0.920, 0.780], s: [0.910, 0.980, 1.000], r1: 0.40,  r2: -0.26,  r3: 0.17,  breath: 1.15, intensity: 1.28, ps: 0.44, scan: 0.0, pulse: 0.72, zoom: -0.06 },
  error:         { p: [1.000, 0.765, 0.500], s: [1.000, 0.480, 0.560], r1: 0.104, r2: -0.072, r3: 0.039, breath: 1.6,  intensity: 1.04, ps: 0.14, scan: 0.0, pulse: 0.28, zoom: 0.0 },
};

export const CAMERA_PRESETS = {
  front:     { yaw: 0.0,   pitch: 0.10, dist: 7.6 },
  orbit:     { yaw: 0.22,  pitch: 0.16, dist: 7.8 },
  detail:    { yaw: 0.45,  pitch: 0.24, dist: 4.1 },
  cinematic: { yaw: -0.38, pitch: 0.26, dist: 7.3 },
};

// Minimal column-major mat4 helpers
function mat4Identity() {
  const m = new Float32Array(16);
  m[0] = m[5] = m[10] = m[15] = 1;
  return m;
}
function mat4Mul(a, b) {
  const o = new Float32Array(16);
  for (let c = 0; c < 4; c++) {
    for (let r = 0; r < 4; r++) {
      o[c * 4 + r] =
        a[0 * 4 + r] * b[c * 4 + 0] +
        a[1 * 4 + r] * b[c * 4 + 1] +
        a[2 * 4 + r] * b[c * 4 + 2] +
        a[3 * 4 + r] * b[c * 4 + 3];
    }
  }
  return o;
}
function mat4Perspective(fovy, aspect, near, far) {
  const f = 1 / Math.tan(fovy * 0.5);
  const nf = 1 / (near - far);
  const o = new Float32Array(16);
  o[0] = f / aspect;
  o[5] = f;
  o[10] = (far + near) * nf;
  o[11] = -1;
  o[14] = 2 * far * near * nf;
  return o;
}
function mat4LookAt(eye, target, up) {
  let zx = eye[0] - target[0], zy = eye[1] - target[1], zz = eye[2] - target[2];
  let len = Math.hypot(zx, zy, zz) || 1;
  zx /= len; zy /= len; zz /= len;
  let xx = up[1] * zz - up[2] * zy;
  let xy = up[2] * zx - up[0] * zz;
  let xz = up[0] * zy - up[1] * zx;
  len = Math.hypot(xx, xy, xz) || 1;
  xx /= len; xy /= len; xz /= len;
  const yx = zy * xz - zz * xy;
  const yy = zz * xx - zx * xz;
  const yz = zx * xy - zy * xx;
  const o = new Float32Array(16);
  o[0] = xx; o[1] = yx; o[2] = zx; o[3] = 0;
  o[4] = xy; o[5] = yy; o[6] = zy; o[7] = 0;
  o[8] = xz; o[9] = yz; o[10] = zz; o[11] = 0;
  o[12] = -(xx * eye[0] + xy * eye[1] + xz * eye[2]);
  o[13] = -(yx * eye[0] + yy * eye[1] + yz * eye[2]);
  o[14] = -(zx * eye[0] + zy * eye[1] + zz * eye[2]);
  o[15] = 1;
  return o;
}
function mat4RotX(a) {
  const c = Math.cos(a), s = Math.sin(a), m = mat4Identity();
  m[5] = c; m[6] = s; m[9] = -s; m[10] = c;
  return m;
}
function mat4RotY(a) {
  const c = Math.cos(a), s = Math.sin(a), m = mat4Identity();
  m[0] = c; m[2] = -s; m[8] = s; m[10] = c;
  return m;
}
function mat4RotZ(a) {
  const c = Math.cos(a), s = Math.sin(a), m = mat4Identity();
  m[0] = c; m[1] = s; m[4] = -s; m[5] = c;
  return m;
}
function mat4Scale(sx, sy, sz) {
  const m = mat4Identity();
  m[0] = sx; m[5] = sy; m[10] = sz;
  return m;
}

function norm3(v) {
  const l = Math.hypot(v[0], v[1], v[2]) || 1;
  return [v[0] / l, v[1] / l, v[2] / l];
}
function sub3(a, b) { return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]; }
function cross3(a, b) { return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]; }
function dot3(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }

// Geometry builders ported from QuantumGeometry.swift
function buildCrystal(vanes = false) {
  const verts = [], idx = [];
  const sides = 8, sector = (Math.PI * 2) / sides;
  const pt = (a, r, y) => [Math.cos(a) * r, y, Math.sin(a) * r];
  const face = (a, b, c) => {
    let n = norm3(cross3(sub3(b, a), sub3(c, a)));
    if (dot3(n, [a[0] + b[0] + c[0], a[1] + b[1] + c[1], a[2] + b[2] + c[2]]) < 0) n = [-n[0], -n[1], -n[2]];
    const base = verts.length / 12;
    [a, b, c].forEach((p, i) => {
      verts.push(p[0], p[1], p[2], n[0], n[1], n[2], i === 1 ? 1 : 0, i === 2 ? 1 : 0, 0, 0, 0, 0);
    });
    idx.push(base, base + 1, base + 2);
  };
  for (let i = 0; i < sides; i++) {
    const a = i * sector + 0.13, b = a + sector;
    if (vanes) {
      const peak = pt(a, 0.21, 0.79), tail = pt(a, 0.21, -0.79), spine = pt(a, 0.699, 0);
      const l = pt(a - 0.21, 0.62, 0.12), r = pt(a + 0.21, 0.62, -0.12);
      face(peak, l, spine); face(peak, spine, r);
      face(tail, l, spine); face(tail, spine, r);
    } else {
      const m = pt(a, 0.575, 0), next = pt(b, 0.575, 0);
      for (const sign of [-1, 1]) {
        const u = pt(a + sector * 0.38, 0.417, sign * 0.35);
        const v = pt(b + sector * 0.38, 0.417, sign * 0.35);
        face(m, next, u);
        face(u, v, next);
        face(u, v, [0, sign * 0.86, 0]);
      }
    }
  }
  return { data: new Float32Array(verts), indices: new Uint32Array(idx) };
}

function extractPlanes(crystal) {
  const count = crystal.data.length / 12;
  const out = new Float32Array(48 * 4);
  let pi = 0;
  for (let i = 0; i < count && pi < 48; i += 3) {
    const o = i * 12;
    const px = crystal.data[o], py = crystal.data[o + 1], pz = crystal.data[o + 2];
    const nx = crystal.data[o + 3], ny = crystal.data[o + 4], nz = crystal.data[o + 5];
    out[pi * 4 + 0] = nx;
    out[pi * 4 + 1] = ny;
    out[pi * 4 + 2] = nz;
    out[pi * 4 + 3] = nx * px + ny * py + nz * pz;
    pi++;
  }
  return out;
}

function buildRace(radius, width, height, modules, gap, resolution) {
  const section = [
    [-1, -0.64], [-0.82, -1], [0.82, -1], [1, -0.64], [1, 0.64], [0.82, 1],
    [0.34, 1], [0.23, 0.62], [-0.23, 0.62], [-0.34, 1], [-0.82, 1], [-1, 0.64],
  ];
  const verts = [], idx = [];
  const step = (Math.PI * 2) / modules;
  const count = Math.max(4, Math.floor(resolution / modules));
  const vertex = (j, angle) => {
    const pair = section[j % section.length];
    const r = radius + width * pair[0];
    return [Math.cos(angle) * r, height * pair[1], Math.sin(angle) * r];
  };
  for (let k = 0; k < modules; k++) {
    const start = k * step, extent = step * (1 - gap);
    for (let j = 0; j < section.length; j++) {
      const base = verts.length / 12;
      const p = section[j], q = section[(j + 1) % section.length];
      const nx = (q[1] - p[1]) * height, ny = (p[0] - q[0]) * width;
      for (let n = 0; n <= count; n++) {
        const t = n / count, theta = start + extent * t;
        const norm = norm3([nx * Math.cos(theta), ny, nx * Math.sin(theta)]);
        const mat = j === 7 ? 2 : ([1, 3, 9, 11].includes(j) ? 1 : 0);
        for (let l = 0; l <= 1; l++) {
          const pos = vertex(j + l, theta);
          verts.push(pos[0], pos[1], pos[2], norm[0], norm[1], norm[2], t, l, k, t, theta, mat);
        }
        if (n > 0) {
          const a = base + (2 * n - 2);
          idx.push(a, a + 1, a + 2, a + 2, a + 1, a + 3);
        }
      }
    }
    if (gap > 0) {
      for (const end of [false, true]) {
        const theta = start + (end ? extent : 0);
        const sgn = end ? 1 : -1;
        const norm = [-Math.sin(theta) * sgn, 0, Math.cos(theta) * sgn];
        const center = [radius * Math.cos(theta), 0, radius * Math.sin(theta)];
        for (let j = 0; j < section.length; j++) {
          const a = verts.length / 12;
          for (const pos of [center, vertex(j, theta), vertex(j + 1, theta)]) {
            verts.push(pos[0], pos[1], pos[2], norm[0], norm[1], norm[2], 0, 0, k, 0, theta, 0);
          }
          idx.push(a, a + 1, a + 2);
        }
      }
    }
  }
  return { data: new Float32Array(verts), indices: new Uint32Array(idx) };
}

function buildBearings(radius, count, lift) {
  const lathe = [[0.052, 0], [0.052, 0.013], [0.044, 0.020], [0.034, 0.020], [0.029, 0.011], [0.018, 0.011], [0.014, 0.015], [0, 0.015]];
  const verts = [], idx = [];
  for (let i = 0; i < count; i++) {
    const angle = (2 * Math.PI * i) / count;
    const ox = radius * Math.cos(angle), oz = radius * Math.sin(angle);
    for (const side of [-1, 1]) {
      for (let j = 1; j < lathe.length; j++) {
        const a = lathe[j - 1], b = lathe[j];
        for (let k = 0; k <= 36; k++) {
          const t = k / 36, theta = t * 2 * Math.PI;
          const rx = Math.cos(theta), rz = Math.sin(theta);
          const n = norm3([rx * (b[1] - a[1]), side * (a[0] - b[0]), rz * (b[1] - a[1])]);
          const id = verts.length / 12;
          for (const pair of [a, b]) {
            verts.push(ox + rx * pair[0], side * (lift + pair[1]), oz + rz * pair[0], n[0], n[1], n[2], t, pair[0] * 16, i, 0.5, angle, j === 7 ? 2 : 1);
          }
          if (k > 0) idx.push(id - 2, id - 1, id, id, id - 1, id + 1);
        }
      }
    }
  }
  return { data: new Float32Array(verts), indices: new Uint32Array(idx) };
}

function buildTorus(majorR, minorR, majorSeg, minorSeg, segCount = 1, gapRatio = 0) {
  const verts = [], idx = [];
  const step = (Math.PI * 2) / segCount;
  const perSeg = Math.max(4, Math.floor(majorSeg / segCount));
  for (let s = 0; s < segCount; s++) {
    const start = s * step, extent = step * (1 - gapRatio);
    const base = verts.length / 12;
    for (let i = 0; i <= perSeg; i++) {
      const t = i / perSeg, theta = start + extent * t;
      const ct = Math.cos(theta), st = Math.sin(theta);
      for (let j = 0; j <= minorSeg; j++) {
        const phi = (j / minorSeg) * Math.PI * 2;
        const cp = Math.cos(phi), sp = Math.sin(phi);
        const r = majorR + minorR * cp;
        verts.push(r * ct, minorR * sp, r * st, cp * ct, sp, cp * st, t, j / minorSeg, s, t, theta, 0);
      }
    }
    const ring = minorSeg + 1;
    for (let i = 0; i < perSeg; i++) {
      for (let j = 0; j < minorSeg; j++) {
        const a = base + i * ring + j;
        const b = a + ring;
        idx.push(a, a + 1, b, b, a + 1, b + 1);
      }
    }
  }
  return { data: new Float32Array(verts), indices: new Uint32Array(idx) };
}

function buildSphere(stacks, slices, radius) {
  const verts = [], idx = [];
  for (let i = 0; i <= stacks; i++) {
    const v = i / stacks, phi = v * Math.PI;
    const sp = Math.sin(phi), cp = Math.cos(phi);
    for (let j = 0; j <= slices; j++) {
      const u = j / slices, theta = u * Math.PI * 2;
      const nx = sp * Math.cos(theta), ny = cp, nz = sp * Math.sin(theta);
      verts.push(nx * radius, ny * radius, nz * radius, nx, ny, nz, u, v, 0, 0, 0, 0);
    }
  }
  const stride = slices + 1;
  for (let i = 0; i < stacks; i++) {
    for (let j = 0; j < slices; j++) {
      const a = i * stride + j, b = a + stride;
      idx.push(a, b, a + 1, a + 1, b, b + 1);
    }
  }
  return { data: new Float32Array(verts), indices: new Uint32Array(idx) };
}

function buildQuad(size) {
  const s = size;
  const data = new Float32Array([
    -s, -s, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0,
     s, -s, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0,
     s,  s, 0, 0, 0, 1, 1, 1, 0, 0, 0, 0,
    -s,  s, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0,
  ]);
  return { data, indices: new Uint32Array([0, 1, 2, 0, 2, 3]) };
}

// Precision horology radial degree ticks (180 divisions around outer perimeter)
function buildDegreeTicks(radius, count = 180) {
  const data = new Float32Array(count * 2 * 8);
  for (let i = 0; i < count; i++) {
    const a = (i / count) * Math.PI * 2;
    const isCardinal = i % 45 === 0;
    const isMajor = i % 15 === 0;
    const isMid = i % 5 === 0;
    const len = isCardinal ? 0.14 : (isMajor ? 0.095 : (isMid ? 0.055 : 0.030));
    const r0 = radius;
    const r1 = radius + len;
    const ca = Math.cos(a), sa = Math.sin(a);
    const alpha = isCardinal ? 0.62 : (isMajor ? 0.42 : (isMid ? 0.25 : 0.12));
    const o = i * 16;
    // Inner point
    data[o + 0] = ca * r0; data[o + 1] = 0; data[o + 2] = sa * r0; data[o + 3] = 1;
    data[o + 4] = isCardinal ? 0.90 : 0.36; data[o + 5] = isCardinal ? 0.97 : 0.88; data[o + 6] = 1.0; data[o + 7] = alpha * 0.7;
    // Outer point
    data[o + 8] = ca * r1; data[o + 9] = 0; data[o + 10] = sa * r1; data[o + 11] = 1;
    data[o + 12] = isCardinal ? 0.95 : 0.48; data[o + 13] = isCardinal ? 0.99 : 0.90; data[o + 14] = 1.0; data[o + 15] = alpha;
  }
  return data;
}

// GLSL 300 es Shaders — Refined specular contrast & razor-crisp facet optics
const SPHERE_VERT = `#version 300 es
precision highp float;
layout(location=0) in vec3 aPos;
layout(location=1) in vec3 aNormal;
layout(location=2) in vec2 aUv;
layout(location=3) in vec4 aMeta;
uniform mat4 uViewProj;
uniform mat4 uModel;
uniform mat4 uNormalMat;
uniform vec4 uParamsA;
uniform vec4 uParamsB;
out vec3 vWorldPos;
out vec3 vWorldNormal;
out vec3 vLocalPos;
out vec2 vUv;
void main() {
  float t = uParamsA.x;
  float audio = uParamsA.y;
  float layer = uParamsB.w;
  float disp = layer == 1.0 ? 1.0 + 0.004 * sin(6.0 * aPos.y + t) : 1.0 + audio * 0.045;
  vec3 localD = aPos * disp;
  vec4 wp = uModel * vec4(localD, 1.0);
  gl_Position = uViewProj * wp;
  vWorldPos = wp.xyz;
  vWorldNormal = normalize((uNormalMat * vec4(aNormal, 0.0)).xyz);
  vLocalPos = localD;
  vUv = aUv;
}`;

const SPHERE_FRAG = `#version 300 es
precision highp float;
in vec3 vWorldPos;
in vec3 vWorldNormal;
in vec3 vLocalPos;
in vec2 vUv;
uniform mat4 uModel;
uniform vec4 uCamPos;
uniform vec4 uPrimary;
uniform vec4 uSecondary;
uniform vec4 uParamsA;
uniform vec4 uParamsB;
uniform vec4 uPlanes[48];
out vec4 fragColor;

float sq(float v) { return v * v; }
vec3 acesToneMap(vec3 x) {
  return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0);
}
float gyroidField(vec3 p, float t) {
  vec3 q = p * 3.8 + vec3(t * 0.42, -t * 0.29, t * 0.24);
  float g1 = dot(sin(q), cos(q.yzx));
  vec3 q2 = p * 7.6 - vec3(t * 0.62, t * 0.38, -t * 0.48);
  float g2 = dot(sin(q2), cos(q2.zxy));
  vec3 q3 = p * 14.5 + vec3(-t * 0.31, t * 0.55, t * 0.22);
  float g3 = dot(sin(q3), cos(q3.yzx));
  return g1 * 0.55 + g2 * 0.30 + g3 * 0.15;
}
vec3 studio(vec3 r) {
  float soft = exp(-sq((r.y + 0.28) * 5.8));
  float key = exp(-sq((r.x + 0.46 + r.y * 0.32) * 10.5));
  float edge = exp(-sq((r.y - 0.54 + r.x * 0.16) * 28.0));
  float kicker = pow(clamp(dot(r, normalize(vec3(0.84, -0.34, 0.30))), 0.0, 1.0), 20.0);
  // Cool silver-white studio softboxes for diamond-clear ice-crystal glass
  return vec3(0.06, 0.09, 0.14)
       + vec3(0.561, 0.659, 0.745) * (0.48 * soft + 1.45 * kicker)
       + vec3(0.95, 0.98, 1.0) * (1.85 * key + 2.35 * edge + 0.42 * clamp(r.y, 0.0, 1.0));
}

void main() {
  float t = uParamsA.x;
  float audio = uParamsA.y;
  float glow = uParamsA.z;
  float intensity = uParamsA.w;
  float pulse = uParamsB.z;
  float layer = uParamsB.w;

  vec3 N = normalize(vWorldNormal);
  vec3 V = normalize(uCamPos.xyz - vWorldPos);
  float facing = clamp(abs(dot(N, V)), 0.0, 1.0);
  vec3 ice = vec3(0.94, 0.985, 1.0);
  vec3 paleCyan = vec3(0.557, 0.922, 1.0); // #8EEBFF
  vec3 accent = mix(paleCyan, uPrimary.rgb, 0.45);
  vec3 pos = vLocalPos;
  float front = exp(-58.0 * sq(abs(length(pos) - uPrimary.a)));

  if (layer == 1.0) {
    float v = vUv.y * 160.0 + sin(vUv.x * 37.7 + t * 0.6) * 2.2;
    float contour = smoothstep(0.92, 0.997, cos(v));
    float rim = pow(1.0 - facing, 5.2);
    float sheen = (rim * 0.13 + contour * 0.011) * (0.35 + 0.55 * glow + audio * 0.6);
    float a = clamp(sheen + front * 0.16, 0.0, 1.0);
    fragColor = vec4(mix(paleCyan, ice, rim * 0.7) * a, 0.0);
    return;
  }

  vec3 bary = vec3(vUv, 1.0 - vUv.x - vUv.y);
  vec3 fw = max(vec3(0.00001), fwidth(bary) * 1.15);
  vec3 edges = smoothstep(vec3(0.0), fw, bary);
  float seam = 1.0 - min(min(edges.x, edges.y), edges.z);
  vec3 surface = studio(reflect(-V, N));

  if (layer < 0.5) {
    float rim = pow(1.0 - facing, 3.4);
    float a = clamp(0.02 + 0.18 * seam + 0.11 * rim, 0.0, 1.0);
    fragColor = vec4(acesToneMap((surface + 0.22 * accent) * intensity) * a, a);
    return;
  }

  if (dot(N, V) < 0.0) discard;
  mat3 basis = mat3(uModel[0].xyz, uModel[1].xyz, uModel[2].xyz);
  const float ior = 1.56;
  vec3 ray = transpose(basis) * refract(-V, N, 1.0 / ior);
  vec3 p = pos / (1.0 + 0.045 * audio);
  vec3 energy = vec3(0.0);
  vec3 absorb = vec3(1.0);
  for (int bounce = 0; bounce < 3; bounce++) {
    float d = 5.0;
    vec3 normal = vec3(0.0, 1.0, 0.0);
    for (int k = 0; k < 48; k++) {
      vec4 pl = uPlanes[k];
      float denom = dot(ray, pl.xyz);
      float hit = (pl.w - dot(pl.xyz, p)) / max(denom, 0.00001);
      if (denom > 0.0001 && hit > 0.0001 && hit < d) { d = hit; normal = pl.xyz; }
    }
    vec3 mid = p + ray * clamp(dot(-p, ray), 0.0, d);
    float light = exp(-length(mid) * (8.2 - 1.8 * audio));
    float filament = pow(clamp(1.0 - abs(gyroidField(mid * 1.45, t * 0.16)) * 3.0, 0.0, 1.0), 5.0);
    // Translucent ice-crystal interior: soft white-cyan luminous core instead of dense cobalt
    energy += absorb * (mix(vec3(0.32, 0.62, 0.80), accent, 0.35) * (0.04 + 0.18 * filament + light * 1.35) + ice * light * light * 2.25);
    p += d * ray;
    absorb *= exp(-vec3(0.72, 0.40, 0.24) * d);
    vec3 exitRay = refract(ray, -normal, ior);
    if (dot(exitRay, exitRay) > 0.1) {
      energy += absorb * studio(basis * exitRay) * 1.65;
      break;
    }
    ray = reflect(ray, normal);
    energy += absorb * studio(basis * ray) * 0.42;
  }
  float fresnel = 0.09 + 0.91 * pow(1.0 - facing, 4.0);
  float coreGlow = exp(-length(cross(vWorldPos, V)) * (9.5 - 1.8 * audio));
  float specHot = pow(clamp(dot(reflect(-V, N), normalize(vec3(-0.34, 0.78, 0.50))), 0.0, 1.0), 42.0);
  vec3 col = mix(energy, surface * 0.86, fresnel * 0.78);
  col += (paleCyan * 0.55 + ice * coreGlow * 3.4) * coreGlow * (0.85 + 1.5 * audio + pulse * 0.8);
  col += ice * specHot * 1.55;
  col += paleCyan * pow(1.0 - facing, 3.6) * 0.55;
  col += accent * (front * 0.75 + pulse * 0.10) + seam * (ice * 0.34 + surface * 0.32);
  fragColor = vec4(acesToneMap(col * intensity * 1.12), 1.0);
}`;

const RING_VERT = `#version 300 es
precision highp float;
layout(location=0) in vec3 aPos;
layout(location=1) in vec3 aNormal;
layout(location=2) in vec2 aUv;
layout(location=3) in vec4 aMeta;
uniform mat4 uViewProj;
uniform mat4 uModel;
uniform mat4 uNormalMat;
uniform vec4 uParamsA;
uniform vec4 uParamsB;
out vec3 vWorldPos;
out vec3 vWorldNormal;
out vec2 vUv;
out vec4 vMeta;
void main() {
  float audio = uParamsA.y;
  float layer = uParamsB.w;
  float rs = 1.0 + audio * (layer == 2.0 ? 0.05 : (layer == 1.0 ? 0.025 : 0.015));
  vec3 scaled = aPos * vec3(rs, 1.0, rs);
  vec4 wp = uModel * vec4(scaled, 1.0);
  gl_Position = uViewProj * wp;
  vWorldPos = wp.xyz;
  vWorldNormal = normalize((uNormalMat * vec4(aNormal, 0.0)).xyz);
  vUv = aUv;
  vMeta = aMeta;
}`;

const RING_FRAG = `#version 300 es
precision highp float;
in vec3 vWorldPos;
in vec3 vWorldNormal;
in vec2 vUv;
in vec4 vMeta;
uniform vec4 uCamPos;
uniform vec4 uPrimary;
uniform vec4 uSecondary;
uniform vec4 uParamsA;
uniform vec4 uParamsB;
out vec4 fragColor;

float sq(float v) { return v * v; }
vec3 acesToneMap(vec3 x) {
  return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0);
}
vec3 studio(vec3 r) {
  float soft = exp(-sq((r.y + 0.28) * 6.0));
  float key = exp(-sq((r.x + 0.48 + r.y * 0.34) * 11.0));
  float edge = exp(-sq((r.y - 0.55 + r.x * 0.18) * 28.0));
  float kicker = pow(clamp(dot(r, normalize(vec3(0.84, -0.36, 0.29))), 0.0, 1.0), 22.0);
  // Brushed dark titanium base (#182332) with cool platinum softbox reflections (#8FA8BE)
  return vec3(0.094, 0.137, 0.196)
       + vec3(0.561, 0.659, 0.745) * (0.48 * soft + 1.35 * kicker)
       + vec3(0.82, 0.88, 0.94) * (1.35 * key + 1.65 * edge + 0.28 * clamp(r.y, 0.0, 1.0));
}
vec3 titanium(vec3 n, vec3 v, vec3 l, float roughness) {
  vec3 h = normalize(l + v);
  float nl = clamp(dot(n, l), 0.0, 1.0);
  float nv = max(0.001, dot(n, v));
  float nh = clamp(dot(n, h), 0.0, 1.0);
  float a2 = sq(sq(roughness));
  float D = a2 / (3.14159265 * sq(nh * nh * (a2 - 1.0) + 1.0));
  float G = 0.5 / max(0.001, nl * sqrt(nv * nv * (1.0 - a2) + a2) + nv * sqrt(nl * nl * (1.0 - a2) + a2));
  vec3 F = mix(vec3(0.561, 0.659, 0.745), vec3(0.95, 0.97, 1.0), pow(1.0 - clamp(dot(v, h), 0.0, 1.0), 5.0));
  return F * D * G * nl;
}

void main() {
  float t = uParamsA.x;
  float audio = uParamsA.y;
  float glow = uParamsA.z;
  float intensity = uParamsA.w;
  float scanAngle = uParamsB.x;
  float scanActive = uParamsB.y;
  float pulseBoost = uParamsB.z;
  float layer = uParamsB.w;

  vec3 N = normalize(vWorldNormal);
  vec3 V = normalize(uCamPos.xyz - vWorldPos);
  float fresnel = pow(1.0 - max(dot(N, V), 0.0), 2.5);
  vec3 R = reflect(-V, N);
  float theta = vMeta.z;
  vec3 iceCyan = vec3(0.557, 0.922, 1.0); // #8EEBFF
  vec3 trace = mix(iceCyan, uPrimary.rgb, 0.45);
  float front = exp(-62.0 * sq(abs(length(vWorldPos) - uPrimary.a)));
  float sweep = pow(max(0.0, cos(theta - scanAngle)), 22.0) * scanActive * 0.65;
  float charge = (mod(theta, 6.2831853) / 6.2831853 < uSecondary.a) ? 0.55 : 0.0;
  vec3 L = normalize(vec3(-0.52, 0.82, 0.43));
  float directional = 0.60 + 0.40 * cos(theta * 3.0 + 0.8);
  float grain = sin(vUv.y * 88.0 + 0.25 * sin(theta * 6.0));
  float brushed = 1.0 + 0.045 * grain;
  float roughness = 0.30 + 0.03 * grain;
  vec3 darkTi = vec3(0.094, 0.137, 0.196);
  vec3 platinum = vec3(0.561, 0.659, 0.745);
  vec3 alloy = darkTi * 0.58 + studio(R) * (0.34 + 0.24 * fresnel) + titanium(N, V, L, roughness) * 0.82;
  alloy += titanium(N, V, normalize(vec3(0.89, -0.4, 0.22)), 0.36) * platinum * 0.58;
  vec3 toStone = -vWorldPos;
  float shadow = smoothstep(0.36, 0.79, length(cross(toStone, L)));
  if (dot(toStone, L) > 0.0) alloy *= mix(0.36, 1.0, shadow);
  alloy += trace * (0.07 + audio * 0.22) * clamp(dot(N, normalize(toStone)), 0.0, 1.0) / max(0.14, dot(toStone, toStone));
  float lit = 0.07 * glow + front * 1.1 + sweep + 0.24 * audio;
  vec3 color = alloy * brushed;

  if (layer == 5.0) {
    // Delicate thin pale ice-cyan inlaid filament blended with brushed titanium shading
    color = mix(alloy * 0.85, mix(platinum, trace, 0.58), 0.52) * (0.68 + charge + lit * 0.85 + 0.06 * sin(theta * 3.0 - t * 1.0));
  } else if (layer == 6.0) {
    float d = distance(vUv, vec2(0.5));
    color = mix(alloy * 1.25, darkTi * 0.45, 1.0 - smoothstep(0.24, 0.29, d));
    color += trace * (1.0 - smoothstep(0.06, 0.14, d)) * 0.95;
  } else if (vMeta.w > 1.5) {
    // Refined recessed hairline channel — no harsh stripes
    float litSec = smoothstep(0.06, 0.14, vMeta.y) * smoothstep(0.06, 0.14, 1.0 - vMeta.y);
    float lane = smoothstep(0.18, 0.42, vUv.y) * smoothstep(0.18, 0.42, 1.0 - vUv.y);
    color = darkTi * 0.32 + trace * litSec * lane * (0.78 + charge + lit + pulseBoost * 0.28);
  } else {
    float etch = smoothstep(0.72, 0.98, cos(theta * 144.0)) * (1.0 - smoothstep(0.15, 0.95, vUv.y));
    float beveled = vMeta.w > 0.5 ? 1.38 : 0.72;
    float tone = layer == 2.0 ? 0.68 + 0.32 * directional : 1.0;
    color *= beveled * tone * (1.0 - 0.32 * etch);
    color += trace * (lit * 0.28 + 0.018 * directional);
  }
  fragColor = vec4(acesToneMap(color * intensity * 1.05), 1.0);
}`;

const PARTICLE_VERT = `#version 300 es
precision highp float;
layout(location=0) in vec4 aPosSize;
layout(location=1) in vec4 aColor;
uniform mat4 uViewProj;
uniform vec4 uCamPos;
out vec4 vColor;
out float vFade;
void main() {
  gl_Position = uViewProj * vec4(aPosSize.xyz, 1.0);
  float dist = length(uCamPos.xyz - aPosSize.xyz);
  gl_PointSize = clamp(aPosSize.w * (6.2 / max(1.5, dist)), 2.0, 14.0);
  vColor = aColor;
  vFade = clamp(1.0 - (dist - 3.2) * 0.11, 0.38, 1.0);
}`;

const PARTICLE_FRAG = `#version 300 es
precision highp float;
in vec4 vColor;
in float vFade;
out vec4 fragColor;
void main() {
  vec2 c = gl_PointCoord - vec2(0.5);
  float r = length(c) * 2.0;
  if (r > 1.0) discard;
  float core = exp(-r * r * 6.5);
  float halo = pow(max(0.0, 1.0 - r), 2.8) * 0.35;
  float k = (core + halo) * vFade;
  float a = clamp(vColor.a * k, 0.0, 1.0);
  fragColor = vec4(vColor.rgb * k * 1.35 * a, 0.0);
}`;

const CORONA_VERT = `#version 300 es
precision highp float;
layout(location=0) in vec3 aPos;
layout(location=2) in vec2 aUv;
uniform mat4 uViewProj;
uniform mat4 uModel;
out vec2 vUv;
void main() {
  gl_Position = uViewProj * uModel * vec4(aPos, 1.0);
  vUv = aUv;
}`;

const CORONA_FRAG = `#version 300 es
precision highp float;
in vec2 vUv;
uniform vec4 uPrimary;
uniform vec4 uParamsA;
uniform vec4 uParamsB;
out vec4 fragColor;
void main() {
  vec2 c = (vUv - vec2(0.5)) * 2.0;
  float d = length(c);
  if (d > 1.0) discard;
  float audio = uParamsA.y, glow = uParamsA.z, intensity = uParamsA.w, pulse = uParamsB.z;
  float fog = exp(-d * d * 4.4);
  float inner = exp(-d * d * 12.0);
  float streak = exp(-abs(c.y) * 165.0) * exp(-abs(c.x) * 4.2);
  vec3 paleCyan = vec3(0.557, 0.922, 1.0);
  vec3 col = mix(vec3(0.04, 0.14, 0.26), mix(paleCyan, uPrimary.rgb, 0.4), fog);
  vec3 spec = col * (0.18 * fog + 0.016) + vec3(0.90, 0.97, 1.0) * inner * 0.10 + streak * vec3(0.45, 0.80, 1.0) * 0.38;
  float amt = (0.50 + 0.22 * audio + 0.24 * pulse) * glow * intensity;
  float fade = 1.0 - smoothstep(0.48, 1.0, d);
  // Premultiplied pure additive glow: alpha 0 ensures we never darken the backdrop.
  fragColor = vec4(spec * amt * fade, 0.0);
}`;

const WAVE_VERT = `#version 300 es
precision highp float;
layout(location=0) in vec4 aPosSize;
layout(location=1) in vec4 aColor;
uniform mat4 uViewProj;
out vec4 vColor;
void main() {
  gl_Position = uViewProj * vec4(aPosSize.xyz, 1.0);
  vColor = aColor;
}`;

const WAVE_FRAG = `#version 300 es
precision highp float;
in vec4 vColor;
out vec4 fragColor;
void main() { fragColor = vec4(vColor.rgb * vColor.a, 0.0); }`;

function compileShader(gl, type, src) {
  const sh = gl.createShader(type);
  gl.shaderSource(sh, src);
  gl.compileShader(sh);
  if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
    throw new Error(gl.getShaderInfoLog(sh) || "Shader compile error");
  }
  return sh;
}

function createProgram(gl, vs, fs) {
  const prog = gl.createProgram();
  gl.attachShader(prog, compileShader(gl, gl.VERTEX_SHADER, vs));
  gl.attachShader(prog, compileShader(gl, gl.FRAGMENT_SHADER, fs));
  gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
    throw new Error(gl.getProgramInfoLog(prog) || "Program link error");
  }
  return prog;
}

export class MitraCrystalRenderer {
  constructor(canvas, opts = {}) {
    this.canvas = canvas;
    this.onFps = opts.onFps || (() => {});
    this.onStats = opts.onStats || (() => {});
    this.onTapCore = opts.onTapCore || (() => {});
    this.gl = canvas.getContext("webgl2", { alpha: true, antialias: true, premultipliedAlpha: true });
    if (!this.gl) {
      this.failed = true;
      return;
    }

    this.state = "idle";
    this.progress = 0;
    this.micLevel = 0;
    this.levels = new Float32Array(24);
    this.micLive = false;
    this.isSpeaking = false;
    this.quality = "cinematic"; // cinematic | ultra | balanced | eco
    this.glowStrength = 0.88;
    this.particleDensity = 0.85;
    this.animationIntensity = 0.85;
    this.voiceSensitivity = 1.0;
    this.reduceMotion = false;
    this.isMini = Boolean(opts.mini);

    // Camera state
    this.activePreset = "orbit";
    this.yaw = CAMERA_PRESETS.orbit.yaw;
    this.pitch = CAMERA_PRESETS.orbit.pitch;
    this.dist = this.isMini ? 6.2 : CAMERA_PRESETS.orbit.dist;
    this.targetYaw = this.yaw;
    this.targetPitch = this.pitch;
    this.targetDist = this.dist;
    this.curAudio = 0;
    this.parallaxX = 0;
    this.parallaxY = 0;
    this.dragging = false;
    this.dragMoved = false;

    // Simulation state
    this.t = 0;
    this.ringA1 = 0;
    this.ringA2 = 0;
    this.ringA3 = 0;
    this.scanAngle = 0;
    this.curP = [...VISUAL_PROFILES.idle.p];
    this.curS = [...VISUAL_PROFILES.idle.s];
    this.curInt = VISUAL_PROFILES.idle.intensity;
    this.curScan = 0;
    this.curPulse = 0;
    this.curR1 = VISUAL_PROFILES.idle.r1;
    this.curR2 = VISUAL_PROFILES.idle.r2;
    this.curR3 = VISUAL_PROFILES.idle.r3;
    this.wakePulse = 0;

    this._initGL();
    this._bindInteractions();

    this._lastTs = performance.now();
    this._fpsFrames = 0;
    this._fpsAccum = 0;
    this._frameMsAccum = 0;
    this._raf = null;
    this.start();
  }

  _uploadMesh(mesh) {
    const gl = this.gl;
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, mesh.data, gl.STATIC_DRAW);
    const stride = 12 * 4;
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, stride, 0);
    gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 3, gl.FLOAT, false, stride, 12);
    gl.enableVertexAttribArray(2); gl.vertexAttribPointer(2, 2, gl.FLOAT, false, stride, 24);
    gl.enableVertexAttribArray(3); gl.vertexAttribPointer(3, 4, gl.FLOAT, false, stride, 32);
    const ebo = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ebo);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, mesh.indices, gl.STATIC_DRAW);
    gl.bindVertexArray(null);
    return { vao, count: mesh.indices.length };
  }

  _initGL() {
    const gl = this.gl;
    this.progSphere = createProgram(gl, SPHERE_VERT, SPHERE_FRAG);
    this.progRing = createProgram(gl, RING_VERT, RING_FRAG);
    this.progParticle = createProgram(gl, PARTICLE_VERT, PARTICLE_FRAG);
    this.progCorona = createProgram(gl, CORONA_VERT, CORONA_FRAG);
    this.progWave = createProgram(gl, WAVE_VERT, WAVE_FRAG);

    const stone = buildCrystal(false);
    this.planes = extractPlanes(stone);
    this.crystalMesh = this._uploadMesh(stone);
    this.vaneMesh = this._uploadMesh(buildCrystal(true));
    this.fieldMesh = this._uploadMesh(buildSphere(28, 56, 1.015));
    this.coronaMesh = this._uploadMesh(buildQuad(2.25));

    // Slimmer, razor-smooth machined titanium rings (~28% slimmer profile, higher segment resolution)
    this.nucleusGimbal = this._uploadMesh(buildRace(0.925, 0.017, 0.023, 6, 0.08, 192));
    this.primaryRace = this._uploadMesh(buildRace(1.10, 0.027, 0.030, 8, 0.023, 256));
    this.primaryTrack = this._uploadMesh(buildTorus(1.044, 0.0055, 192, 12, 12, 0.34));
    this.statorRace = this._uploadMesh(buildRace(1.39, 0.056, 0.040, 12, 0.12, 288));
    this.statorTrack = this._uploadMesh(buildTorus(1.28, 0.0060, 216, 12, 1, 0));
    this.conductor = this._uploadMesh(buildRace(1.516, 0.009, 0.011, 36, 0.12, 288));
    this.outerRace = this._uploadMesh(buildRace(1.796, 0.032, 0.028, 4, 0.018, 288));
    this.bezel = this._uploadMesh(buildTorus(1.735, 0.0050, 216, 12, 8, 0.34));
    this.keyStops = this._uploadMesh(buildRace(1.81, 0.048, 0.032, 8, 0.855, 224));
    this.bearings = this._uploadMesh(buildBearings(1.796, 8, 0.042));

    // Precision outer radial degree ticks (180 divisions)
    this.tickCount = 180;
    const tickData = buildDegreeTicks(2.14, this.tickCount);
    this.tickVao = gl.createVertexArray();
    gl.bindVertexArray(this.tickVao);
    this.tickVbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this.tickVbo);
    gl.bufferData(gl.ARRAY_BUFFER, tickData, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 32, 0);
    gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 4, gl.FLOAT, false, 32, 16);
    gl.bindVertexArray(null);

    // Subtle, slow-drifting jewel-like micro-particles
    this.maxParticles = 210;
    this.seeds = [];
    for (let i = 0; i < this.maxParticles; i++) {
      this.seeds.push({
        angle: Math.random() * Math.PI * 2,
        r: 1.08 + Math.random() * 1.42,
        y: (Math.random() - 0.5) * 1.25,
        speed: 0.10 + Math.random() * 0.26,
        size: 0.85 + Math.random() * 1.35,
        tilt: (Math.random() - 0.5) * 0.52,
        phase: Math.random() * Math.PI * 2,
      });
    }
    this.particleData = new Float32Array(this.maxParticles * 8);
    this.particleVao = gl.createVertexArray();
    gl.bindVertexArray(this.particleVao);
    this.particleVbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this.particleVbo);
    gl.bufferData(gl.ARRAY_BUFFER, this.particleData.byteLength, gl.DYNAMIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 32, 0);
    gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 4, gl.FLOAT, false, 32, 16);
    gl.bindVertexArray(null);

    // 360° radial waveform ring (72 bars = 144 vertices)
    this.waveCount = 72;
    this.waveData = new Float32Array(this.waveCount * 2 * 8);
    this.waveVao = gl.createVertexArray();
    gl.bindVertexArray(this.waveVao);
    this.waveVbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this.waveVbo);
    gl.bufferData(gl.ARRAY_BUFFER, this.waveData.byteLength, gl.DYNAMIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 32, 0);
    gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 4, gl.FLOAT, false, 32, 16);
    gl.bindVertexArray(null);

    this.uPlanesLoc = gl.getUniformLocation(this.progSphere, "uPlanes[0]");
    gl.useProgram(this.progSphere);
    gl.uniform4fv(this.uPlanesLoc, this.planes);
  }

  _bindInteractions() {
    let lastX = 0, lastY = 0;
    this.canvas.addEventListener("pointerdown", (e) => {
      this.dragging = true;
      this.dragMoved = false;
      lastX = e.clientX; lastY = e.clientY;
      this.canvas.setPointerCapture(e.pointerId);
    });
    this.canvas.addEventListener("pointermove", (e) => {
      const rect = this.canvas.getBoundingClientRect();
      this.parallaxX = ((e.clientX - rect.left) / Math.max(1, rect.width) - 0.5) * 0.16;
      this.parallaxY = ((e.clientY - rect.top) / Math.max(1, rect.height) - 0.5) * 0.10;
      if (!this.dragging) return;
      const dx = e.clientX - lastX, dy = e.clientY - lastY;
      if (Math.hypot(dx, dy) > 2) this.dragMoved = true;
      lastX = e.clientX; lastY = e.clientY;
      this.targetYaw -= dx * 0.008;
      this.targetPitch = Math.max(-1.05, Math.min(1.05, this.targetPitch + dy * 0.007));
    });
    this.canvas.addEventListener("pointerup", (e) => {
      if (this.dragging && !this.dragMoved) {
        this.onTapCore();
      }
      this.dragging = false;
      try { this.canvas.releasePointerCapture(e.pointerId); } catch {}
    });
    this.canvas.addEventListener("wheel", (e) => {
      e.preventDefault();
      this.targetDist = Math.max(3.2, Math.min(11.0, this.targetDist + e.deltaY * 0.004));
    }, { passive: false });
    this.canvas.addEventListener("dblclick", () => this.setPreset("orbit"));
  }

  setPreset(name) {
    const p = CAMERA_PRESETS[name] || CAMERA_PRESETS.orbit;
    this.activePreset = name in CAMERA_PRESETS ? name : "orbit";
    this.targetYaw = p.yaw;
    this.targetPitch = p.pitch;
    this.targetDist = p.dist;
  }

  triggerWakePulse() {
    this.wakePulse = 1.0;
  }

  start() {
    if (this._raf) return;
    const loop = (ts) => {
      this._raf = requestAnimationFrame(loop);
      if (document.hidden) {
        this._lastTs = ts;
        return;
      }
      const frameStart = performance.now();
      const dt = Math.min(0.05, Math.max(0.001, (ts - this._lastTs) / 1000));
      this._lastTs = ts;
      this._render(dt);
      const drawMs = performance.now() - frameStart;
      this._fpsFrames++;
      this._fpsAccum += dt;
      this._frameMsAccum += drawMs;
      if (this._fpsAccum >= 0.75) {
        const fps = Math.round((this._fpsFrames / this._fpsAccum) * 10) / 10;
        const avgMs = Math.max(0.1, Math.round((this._frameMsAccum / this._fpsFrames) * 10) / 10);
        this.onFps(fps);
        this.onStats({ fps, frameMs: avgMs });
        this._fpsFrames = 0;
        this._fpsAccum = 0;
        this._frameMsAccum = 0;
      }
    };
    this._raf = requestAnimationFrame(loop);
  }

  destroy() {
    if (this._raf) cancelAnimationFrame(this._raf);
    this._raf = null;
  }

  _resize() {
    const cw = this.canvas.clientWidth || 0;
    const ch = this.canvas.clientHeight || 0;
    if (cw < 2 || ch < 2) return 0;
    const dprCap = this.quality === "eco" ? 1 : (this.quality === "balanced" ? 1.5 : 2);
    const dpr = Math.min(window.devicePixelRatio || 1, dprCap);
    const w = Math.max(1, Math.floor(cw * dpr));
    const h = Math.max(1, Math.floor(ch * dpr));
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w;
      this.canvas.height = h;
    }
    this.gl.viewport(0, 0, w, h);
    return w / Math.max(1, h);
  }

  _setCommonUniforms(prog, vp, model, cam, primary, secondary, paramsA, paramsB) {
    const gl = this.gl;
    gl.uniformMatrix4fv(gl.getUniformLocation(prog, "uViewProj"), false, vp);
    gl.uniformMatrix4fv(gl.getUniformLocation(prog, "uModel"), false, model);
    const nLoc = gl.getUniformLocation(prog, "uNormalMat");
    if (nLoc) gl.uniformMatrix4fv(nLoc, false, model);
    const cLoc = gl.getUniformLocation(prog, "uCamPos");
    if (cLoc) gl.uniform4f(cLoc, cam[0], cam[1], cam[2], 1);
    const pLoc = gl.getUniformLocation(prog, "uPrimary");
    if (pLoc) gl.uniform4f(pLoc, primary[0], primary[1], primary[2], primary[3]);
    const sLoc = gl.getUniformLocation(prog, "uSecondary");
    if (sLoc) gl.uniform4f(sLoc, secondary[0], secondary[1], secondary[2], secondary[3]);
    const aLoc = gl.getUniformLocation(prog, "uParamsA");
    if (aLoc) gl.uniform4f(aLoc, paramsA[0], paramsA[1], paramsA[2], paramsA[3]);
    const bLoc = gl.getUniformLocation(prog, "uParamsB");
    if (bLoc) gl.uniform4f(bLoc, paramsB[0], paramsB[1], paramsB[2], paramsB[3]);
  }

  _render(dt) {
    const gl = this.gl;
    const aspect = this._resize();
    if (!aspect) return;
    const prof = VISUAL_PROFILES[this.state] || VISUAL_PROFILES.idle;
    const lerp = (a, b, k) => a + (b - a) * k;
    const damp = (rate) => 1 - Math.exp(-rate * dt);
    const k = damp(3.6);

    for (let i = 0; i < 3; i++) {
      this.curP[i] = lerp(this.curP[i], prof.p[i], k);
      this.curS[i] = lerp(this.curS[i], prof.s[i], k);
    }
    this.curInt = lerp(this.curInt, prof.intensity, k);
    this.curScan = lerp(this.curScan, prof.scan, k);
    this.curPulse = lerp(this.curPulse, prof.pulse, k);
    this.curR1 = lerp(this.curR1, prof.r1, k);
    this.curR2 = lerp(this.curR2, prof.r2, k);
    this.curR3 = lerp(this.curR3, prof.r3, k);
    this.wakePulse = Math.max(0, this.wakePulse - dt * 1.15);

    const motionScale = this.reduceMotion ? 0.14 : this.animationIntensity;
    this.t += dt * (0.76 + 0.28 * motionScale);
    this.ringA1 += dt * this.curR1 * motionScale;
    this.ringA2 += dt * this.curR2 * motionScale;
    this.ringA3 += dt * this.curR3 * motionScale;
    this.scanAngle = (this.scanAngle + dt * 0.95 * motionScale) % (Math.PI * 2);

    const targetAudio = Math.min(1.0, this.micLevel * this.voiceSensitivity * (this.isSpeaking ? 1.1 : 1.0));
    this.curAudio = lerp(this.curAudio, targetAudio, damp(8.0));
    const audioAmp = this.curAudio;
    const frontR = this.wakePulse > 0.01 ? (1.0 - this.wakePulse) * 2.4 : -5.0;
    const primary = [this.curP[0], this.curP[1], this.curP[2], frontR];
    const secondary = [this.curS[0], this.curS[1], this.curS[2], this.progress];
    const paramsA = [this.t, audioAmp, this.glowStrength, this.curInt];

    const camDamp = damp(5.2);
    this.yaw = lerp(this.yaw, this.targetYaw + this.parallaxX, camDamp);
    this.pitch = lerp(this.pitch, this.targetPitch + this.parallaxY, camDamp);
    const goalDist = this.targetDist + prof.zoom * 0.45;
    this.dist = lerp(this.dist, goalDist, damp(4.2));
    const cam = [
      this.dist * Math.cos(this.pitch) * Math.sin(this.yaw),
      this.dist * Math.sin(this.pitch),
      this.dist * Math.cos(this.pitch) * Math.cos(this.yaw),
    ];
    // Narrower ~34° vertical FOV removes wide-angle distortion on the outer titanium ring
    const proj = mat4Perspective((34 * Math.PI) / 180, aspect, 0.1, 45.0);
    // Slight upward look-at offset centers the crystal optically between top HUD and bottom quick-action strip
    const targetY = this.isMini ? 0.0 : 0.10;
    const view = mat4LookAt(cam, [0, targetY, 0], [0, 1, 0]);
    const vp = mat4Mul(proj, view);

    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST);
    gl.depthMask(true);
    gl.enable(gl.BLEND);

    // 1. Ambient corona billboard (pure additive, alpha=0)
    gl.depthMask(false);
    gl.blendFunc(gl.ONE, gl.ONE);
    gl.useProgram(this.progCorona);
    const billModel = mat4Mul(mat4RotY(this.yaw), mat4RotX(-this.pitch));
    this._setCommonUniforms(this.progCorona, vp, billModel, cam, primary, secondary, paramsA, [this.scanAngle, this.curScan, this.curPulse + this.wakePulse * 0.6, 0]);
    gl.bindVertexArray(this.coronaMesh.vao);
    gl.drawElements(gl.TRIANGLES, this.coronaMesh.count, gl.UNSIGNED_INT, 0);

    // 2. Opaque machined titanium gimbal races & bearing caps
    gl.depthMask(true);
    gl.blendFuncSeparate(gl.ONE, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.useProgram(this.progRing);

    const drawRing = (mesh, model, layerFlag) => {
      this._setCommonUniforms(this.progRing, vp, model, cam, primary, secondary, paramsA, [this.scanAngle, this.curScan, this.curPulse + this.wakePulse * 0.5, layerFlag]);
      gl.bindVertexArray(mesh.vao);
      gl.drawElements(gl.TRIANGLES, mesh.count, gl.UNSIGNED_INT, 0);
    };

    // Counter-tilted gimbal angles frame the crystal gracefully with no edge-on slicing across any preset
    const mNuc = mat4Mul(mat4RotX(0.46 + this.t * 0.04 * motionScale), mat4Mul(mat4RotZ(-0.08), mat4RotY(this.ringA1 * 1.35)));
    drawRing(this.nucleusGimbal, mNuc, 0);

    const mPri = mat4Mul(mat4RotX(0.30), mat4Mul(mat4RotZ(0.16), mat4RotY(this.ringA1)));
    drawRing(this.primaryRace, mPri, 1);
    drawRing(this.primaryTrack, mPri, 5);

    const mSta = mat4Mul(mat4RotX(-0.58), mat4Mul(mat4RotZ(-0.20), mat4RotY(this.ringA2)));
    drawRing(this.statorRace, mSta, 2);
    drawRing(this.statorTrack, mSta, 5);
    drawRing(this.conductor, mSta, 5);

    const mOut = mat4Mul(mat4RotX(0.16), mat4Mul(mat4RotZ(0.06), mat4RotY(this.ringA3)));
    drawRing(this.outerRace, mOut, 3);
    drawRing(this.bezel, mOut, 5);
    drawRing(this.keyStops, mOut, 0);
    drawRing(this.bearings, mOut, 6);

    // 3. Central double-terminated ray-traced translucent ice crystal (layer 2)
    const bob = this.reduceMotion ? 0 : Math.sin(this.t * prof.breath) * 0.018;
    const cryScale = 1.0 + Math.sin(this.t * prof.breath * 1.05) * 0.009 + audioAmp * 0.028;
    const mCry = mat4Mul(mat4RotY(this.t * 0.16 * motionScale), mat4Mul(mat4RotX(0.09 + bob), mat4Scale(cryScale, cryScale, cryScale)));
    gl.useProgram(this.progSphere);
    this._setCommonUniforms(this.progSphere, vp, mCry, cam, primary, secondary, paramsA, [this.scanAngle, this.curScan, this.curPulse + this.wakePulse * 0.8, 2.0]);
    gl.bindVertexArray(this.crystalMesh.vao);
    gl.drawElements(gl.TRIANGLES, this.crystalMesh.count, gl.UNSIGNED_INT, 0);

    // 4. Open facet vanes (layer 0, translucent)
    gl.depthMask(false);
    const mVane = mat4Mul(mat4RotY(-this.t * 0.16 * motionScale), mat4Scale(1.03, 1.03, 1.03));
    this._setCommonUniforms(this.progSphere, vp, mVane, cam, primary, secondary, paramsA, [this.scanAngle, this.curScan, this.curPulse, 0.0]);
    gl.bindVertexArray(this.vaneMesh.vao);
    gl.drawElements(gl.TRIANGLES, this.vaneMesh.count, gl.UNSIGNED_INT, 0);

    // 5. Outer holographic field shell (layer 1, pure additive rim)
    gl.blendFunc(gl.ONE, gl.ONE);
    this._setCommonUniforms(this.progSphere, vp, mat4Identity(), cam, primary, secondary, paramsA, [this.scanAngle, this.curScan, this.curPulse, 1.0]);
    gl.bindVertexArray(this.fieldMesh.vao);
    gl.drawElements(gl.TRIANGLES, this.fieldMesh.count, gl.UNSIGNED_INT, 0);

    // 6. Precision horology radial degree ticks
    const tickModel = mat4Mul(mat4RotX(0.14), mat4RotY(-this.t * 0.025 * motionScale));
    const tickVP = mat4Mul(vp, tickModel);
    gl.useProgram(this.progWave);
    gl.uniformMatrix4fv(gl.getUniformLocation(this.progWave, "uViewProj"), false, tickVP);
    gl.bindVertexArray(this.tickVao);
    gl.drawArrays(gl.LINES, 0, this.tickCount * 2);

    // 7. 360° Radial voice waveform ring
    const waveR = 1.98;
    for (let i = 0; i < this.waveCount; i++) {
      const a = (i / this.waveCount) * Math.PI * 2 + this.t * 0.06;
      const lvl = this.levels[i % this.levels.length] || 0;
      const idleWave = 0.015 + 0.015 * Math.sin(a * 6 - this.t * 2.2);
      const len = idleWave + lvl * (0.28 * this.voiceSensitivity) * (this.isSpeaking || this.micLive ? 1.0 : 0.25);
      const r0 = waveR, r1 = waveR + len;
      const ca = Math.cos(a), sa = Math.sin(a);
      const base = i * 16;
      const alpha = this.isSpeaking || this.micLive ? 0.62 + lvl * 0.38 : 0.24;
      this.waveData[base + 0] = ca * r0; this.waveData[base + 1] = sa * r0 * 0.14; this.waveData[base + 2] = sa * r0; this.waveData[base + 3] = 1;
      this.waveData[base + 4] = primary[0]; this.waveData[base + 5] = primary[1]; this.waveData[base + 6] = primary[2]; this.waveData[base + 7] = alpha * 0.55;
      this.waveData[base + 8] = ca * r1; this.waveData[base + 9] = sa * r1 * 0.14; this.waveData[base + 10] = sa * r1; this.waveData[base + 11] = 1;
      this.waveData[base + 12] = secondary[0]; this.waveData[base + 13] = secondary[1]; this.waveData[base + 14] = secondary[2]; this.waveData[base + 15] = alpha;
    }
    gl.uniformMatrix4fv(gl.getUniformLocation(this.progWave, "uViewProj"), false, vp);
    gl.bindVertexArray(this.waveVao);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.waveVbo);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.waveData);
    gl.drawArrays(gl.LINES, 0, this.waveCount * 2);

    // 8. Guided orbital particles (pure additive)
    const activeCount = Math.floor(this.maxParticles * this.particleDensity * (this.quality === "eco" ? 0.45 : 1.0));
    for (let i = 0; i < activeCount; i++) {
      const s = this.seeds[i];
      const ang = s.angle + this.t * s.speed * prof.ps * motionScale;
      const rr = s.r * (1.0 + audioAmp * 0.08 * Math.sin(this.t * 3 + s.phase));
      const x = Math.cos(ang) * rr;
      const z = Math.sin(ang) * rr;
      const y = s.y * Math.cos(s.tilt) + z * Math.sin(s.tilt) * 0.35 + Math.sin(this.t * 0.8 + s.phase) * 0.06;
      const o = i * 8;
      this.particleData[o + 0] = x;
      this.particleData[o + 1] = y;
      this.particleData[o + 2] = z;
      this.particleData[o + 3] = s.size * (1.0 + audioAmp * 0.6);
      const blend = 0.5 + 0.5 * Math.sin(s.phase + this.t);
      this.particleData[o + 4] = lerp(primary[0], secondary[0], blend);
      this.particleData[o + 5] = lerp(primary[1], secondary[1], blend);
      this.particleData[o + 6] = lerp(primary[2], secondary[2], blend);
      this.particleData[o + 7] = (0.18 + 0.26 * (0.5 + 0.5 * Math.sin(this.t * 0.9 + s.phase))) * this.glowStrength;
    }
    gl.useProgram(this.progParticle);
    gl.uniformMatrix4fv(gl.getUniformLocation(this.progParticle, "uViewProj"), false, vp);
    gl.uniform4f(gl.getUniformLocation(this.progParticle, "uCamPos"), cam[0], cam[1], cam[2], 1);
    gl.bindVertexArray(this.particleVao);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.particleVbo);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.particleData.subarray(0, activeCount * 8));
    gl.drawArrays(gl.POINTS, 0, activeCount);

    gl.bindVertexArray(null);
    gl.depthMask(true);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
  }
}
