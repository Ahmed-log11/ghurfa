'use client';

/**
 * PhotoProjection.tsx
 *
 * Owner: Basma (Person 2, Vision)
 * Purpose: Screen 6 "walk inside" 3D: the realistic photos (renders) painted back onto the 3D room.
 * Each render was made from a known camera (the user's wall photo + its 4 corners). Like a projector
 * standing where the phone stood, each photo is thrown back onto the 3D walls, floor and furniture,
 * so turning around inside the room shows the real-looking fabric, wood and light of the renders.
 * Only the furniture is painted (walls are the user's own photos, the floor takes the photos' colour), and
 * only from photos the check passed, so a piece drawn a little off its spot never paints a ghost.
 * A surface the photo cannot see (behind a piece of furniture, out of the frame) keeps its 3D look.
 * Only renders that show the current design are used (their saved layout), never an older one.
 * Backend: GET /rooms/{id}/renders/{render_id}/camera, GET /rooms/{id}/renders/{render_id}/image.
 */

import { useFrame } from '@react-three/fiber';
import { useEffect, useMemo, useState, type RefObject } from 'react';
import {
  Color, DoubleSide, HalfFloatType, Matrix4, Mesh, NoColorSpace, PerspectiveCamera, ShaderMaterial, Texture,
  TextureLoader, Vector3, Vector4, WebGLRenderTarget, type Group, type Material,
} from 'three';
import { getRenderCamera, renderImageUrl, type RenderCamera } from '@/lib/api';
import type { Item, Room, Wall } from '@/lib/room';

const MAX = 4;                 // one per wall
const FAR_CM = 3000;           // depth maps hold distances up to 30 m
const NEAR_CM = 5;
const DEPTH_PX = 512;

// hide: up to HIDE floor boxes (three m: min x, min z, max x, max z) of pieces the render leaves out (a wardrobe
// right beside the photographer): this photo neither paints them nor is blocked by them
export type Projector = { tex: Texture; M: Matrix4; eye: Vector3; hide: Vector4[] };
const HIDE = 2;
const NO_BOX = () => new Vector4(1e6, 1e6, -1e6, -1e6);
type RGB = [number, number, number];
/** The renders' own floor and wall colours (sRGB 0-255), for the parts of the 3D no photo covers. */
export type RenderColours = { floor: RGB | null; wall: RGB | null };

function median(list: RGB[]): RGB | null {
  if (list.length < 5) return null;
  return [0, 1, 2].map((k) => list.map((c) => c[k]).sort((a, b) => a - b)[list.length >> 1]) as RGB;
}

/** Room points (cm) seen in the render -> their colours. Floor: the middle of the room (furniture stands
 *  mostly along the walls); walls: a band high up (above most furniture). The median ignores the rest. */
function sampleColours(img: CanvasImageSource & { width: number; height: number }, c: RenderCamera, W: number, L: number, H: number) {
  const cv = document.createElement('canvas');
  cv.width = 160; cv.height = Math.round((160 * img.height) / img.width);
  const g = cv.getContext('2d', { willReadFrequently: true });
  if (!g) return { floor: [] as RGB[], wall: [] as RGB[] };
  g.drawImage(img, 0, 0, cv.width, cv.height);
  const at = (P: number[]): RGB | null => {
    const X = [0, 1, 2].map((k) => c.R[k][0] * P[0] + c.R[k][1] * P[1] + c.R[k][2] * P[2] + c.T[k]);
    if (X[2] < 20) return null;
    const u = (c.cx + (c.f * X[0]) / X[2]) / c.width;
    const v = (c.cy + (c.f * X[1]) / X[2]) / c.height;
    if (u < 0.03 || u > 0.97 || v < 0.03 || v > 0.97) return null;
    const d = g.getImageData(Math.floor(u * cv.width), Math.floor(v * cv.height), 1, 1).data;
    return [d[0], d[1], d[2]];
  };
  const floor: RGB[] = [];
  const wall: RGB[] = [];
  for (let i = 1; i < 8; i++) for (let j = 1; j < 8; j++) {
    const f = at([W * (0.25 + (0.5 * i) / 8), L * (0.25 + (0.5 * j) / 8), 0]);
    if (f) floor.push(f);
  }
  for (let i = 1; i < 12; i++) for (const z of [H * 0.75, H * 0.85]) {
    for (const P of [[(W * i) / 12, 0, z], [(W * i) / 12, L, z], [0, (L * i) / 12, z], [W, (L * i) / 12, z]]) {
      const w = at(P);
      if (w) wall.push(w);
    }
  }
  return { floor, wall };
}

/** world (three m: x east, y up, z south) -> (u z, v z, z, 1), u and v from 0 to 1 over the photo, z in cm. */
function projectorMatrix(c: RenderCamera): { M: Matrix4; eye: Vector3 } {
  // room cm (x east, y south, z up) = 100 * (X, Z, Y) of three
  const A = c.R.map((r) => [100 * r[0], 100 * r[2], 100 * r[1]]);
  const T = c.T;
  const row = (k: number, cc: number, d: number) => [0, 1, 2].map((j) => (c.f * A[k][j] + cc * A[2][j]) / d);
  const r0 = row(0, c.cx, c.width);
  const r1 = row(1, c.cy, c.height);
  const M = new Matrix4().set(
    r0[0], r0[1], r0[2], (c.f * T[0] + c.cx * T[2]) / c.width,
    r1[0], r1[1], r1[2], (c.f * T[1] + c.cy * T[2]) / c.height,
    A[2][0], A[2][1], A[2][2], T[2],
    0, 0, 0, 1,
  );
  // the camera stands at -R^T T (room cm) -> three m
  const p = [0, 1, 2].map((j) => -(c.R[0][j] * T[0] + c.R[1][j] * T[1] + c.R[2][j] * T[2]));
  return { M, eye: new Vector3(p[0] / 100, p[2] / 100, p[1] / 100) };
}

/** The floor box (three m) of a piece, turned by its rotation, 5 cm bigger all round. */
function hideBox(it: Item): Vector4 {
  const rad = ((it.rotation_deg ?? 0) * Math.PI) / 180;
  const c = Math.abs(Math.cos(rad)), s = Math.abs(Math.sin(rad));
  const hw = (it.w_cm * c + it.d_cm * s) / 2 + 5, hd = (it.w_cm * s + it.d_cm * c) / 2 + 5;
  return new Vector4((it.x_cm! - hw) / 100, (it.y_cm! - hd) / 100, (it.x_cm! + hw) / 100, (it.y_cm! + hd) / 100);
}

/** The render shows this layout (same pieces, same places and turns). An older render without one counts. */
function showsLayout(layout: RenderCamera['layout'], items: Item[]): boolean {
  if (!layout) return true;
  const placed = items.filter((i) => i.x_cm != null && i.y_cm != null);
  return layout.length === placed.length && layout.every(([pid, x, y, rot], k) => {
    const it = placed[k];
    return it.product_id === pid && Math.abs(it.x_cm! - x) < 1 && Math.abs(it.y_cm! - y) < 1
      && Math.abs((it.rotation_deg ?? 0) - rot) < 1;
  });
}

/** The newest render of each wall that shows the current design, ready to paint (loaded with the token). */
export function useProjectors(room: Room, on: boolean): { projectors: Projector[]; colours: RenderColours } {
  const [out, setOut] = useState<Projector[]>([]);
  const [colours, setColours] = useState<RenderColours>({ floor: null, wall: null });
  const wallOf = new Map(room.photos.map((p) => [p.id, p.wall]));
  const newest = new Map<Wall, string>();
  for (const r of room.renders ?? []) {
    const w = wallOf.get(r.source_photo);
    if (w) newest.set(w, r.id);                    // oldest first: the last one wins
    // only a photo the check passed (every piece in its place): one with a piece off its spot would paint the
    // 3D piece with what stands beside it in the photo
    if (w && !r.verified) newest.delete(w);
  }
  const ids = [...newest.values()].slice(0, MAX);
  const key = `${on}|${ids.join(',')}|${(room.items ?? []).map((i) => `${i.product_id}${i.x_cm},${i.y_cm},${i.rotation_deg}`).join('|')}`;
  useEffect(() => {
    if (!on || !ids.length) { setOut([]); setColours({ floor: null, wall: null }); return; }
    const floors: RGB[] = [];
    const walls: RGB[] = [];
    const ctrl = new AbortController();
    const urls: string[] = [];
    // one after another: a local SQLite database fails on several reads at once
    const load = async (rid: string): Promise<Projector | null> => {
      try {
        const cam = await getRenderCamera(room.id, rid, ctrl.signal);
        if (!showsLayout(cam.layout, room.items ?? [])) return null;      // an older design: never painted
        const url = await renderImageUrl(room.id, rid, ctrl.signal);
        urls.push(url);
        const tex = await new TextureLoader().loadAsync(url);
        tex.colorSpace = NoColorSpace;          // painted as it is, after the 3D's own light and colour steps
        const seen = sampleColours(tex.image as HTMLImageElement, cam, room.room.width_cm, room.room.length_cm, room.room.height_cm);
        floors.push(...seen.floor);
        walls.push(...seen.wall);
        const items = room.items ?? [];
        const hide = (cam.hidden ?? []).map((k) => items[k]).filter((it) => it && it.x_cm != null && it.y_cm != null)
          .slice(0, HIDE).map(hideBox);
        return { tex, ...projectorMatrix(cam), hide };
      } catch {
        return null;                            // this wall keeps its 3D look
      }
    };
    (async () => {
      const list: Projector[] = [];
      for (const rid of ids) {
        const p = await load(rid);
        if (ctrl.signal.aborted) return;
        if (p) list.push(p);
      }
      setOut(list);
      setColours({ floor: median(floors), wall: median(walls) });
    })();
    return () => { ctrl.abort(); urls.forEach((u) => URL.revokeObjectURL(u)); };
  }, [room.id, key]); // eslint-disable-line react-hooks/exhaustive-deps
  return { projectors: out, colours };
}

// ---------- the shader ----------
// For each projector: where this point lands in its photo, whether the photo sees it (its depth map: nothing
// nearer in the way), and how squarely (a surface seen edge-on stretches the photo, so it counts less).
// The photos that see the point are blended by those weights; the rest of the room keeps its 3D look.

// Only surfaces that face the projector count, here and when painting: a phone that stood just outside the
// room (a doorway, up to 60 cm) has the wall behind it right in front of it, seen from its back, and that wall
// would otherwise hide the whole room and get the whole photo shrunk onto it.
const DEPTH_VERT = /* glsl */ `
uniform mat4 uM;
varying float vZ;
varying vec3 vW;
varying vec3 vN;
void main() {
  vec4 w = modelMatrix * vec4(position, 1.0);
  vW = w.xyz;
  vN = mat3(modelMatrix) * normal;
  vec4 h = uM * w;
  float z = h.z;
  vZ = z;
  float n = ${NEAR_CM.toFixed(1)}, f = ${FAR_CM.toFixed(1)};
  gl_Position = vec4(2.0 * h.x - z, z - 2.0 * h.y, (f + n) / (f - n) * z - 2.0 * f * n / (f - n), z);
}`;
const IN_BOX = /* glsl */ `
bool pjInBox(vec3 p, vec4 b) { return p.x > b.x && p.x < b.z && p.z > b.y && p.z < b.w; }`;
const DEPTH_FRAG = /* glsl */ `
uniform vec3 uEye;
uniform vec4 uHideA;
uniform vec4 uHideB;
varying float vZ;
varying vec3 vW;
varying vec3 vN;
${IN_BOX}
void main() {
  if (dot(vN, uEye - vW) <= 0.0) discard;          // seen from its back: not in the way
  if (pjInBox(vW, uHideA) || pjInBox(vW, uHideB)) discard;   // left out of this photo: not in the way
  gl_FragColor = vec4(vZ / ${FAR_CM.toFixed(1)}, 0.0, 0.0, 1.0);
}`;

const PARS = /* glsl */ `
varying vec3 vPjWorld;
varying vec3 vPjNormal;
uniform vec4 uPjOn;
${[0, 1, 2, 3].map((i) => `uniform sampler2D uPjTex${i}; uniform sampler2D uPjDepth${i}; uniform mat4 uPjM${i}; uniform vec3 uPjEye${i}; uniform vec4 uPjHideA${i}; uniform vec4 uPjHideB${i};`).join('\n')}
${IN_BOX}
vec4 pjSample(sampler2D tex, sampler2D dep, mat4 M, vec3 eye, vec4 hideA, vec4 hideB) {
  if (pjInBox(vPjWorld, hideA) || pjInBox(vPjWorld, hideB)) return vec4(0.0);   // a piece this photo leaves out
  vec4 h = M * vec4(vPjWorld, 1.0);
  float z = h.z;
  if (z < ${NEAR_CM.toFixed(1)}) return vec4(0.0);
  vec2 uv = vec2(h.x / z, 1.0 - h.y / z);
  if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) return vec4(0.0);
  float d = texture2D(dep, uv).r * ${FAR_CM.toFixed(1)};
  if (z > d + 4.0 + 0.015 * z) return vec4(0.0);
  float facing = dot(normalize(vPjNormal), normalize(eye - vPjWorld));
  if (facing <= 0.0) return vec4(0.0);            // turned away from this photo's camera
  float edge = smoothstep(0.0, 0.05, min(min(uv.x, 1.0 - uv.x), min(uv.y, 1.0 - uv.y)));
  float w = pow(facing, 3.0) * edge + 1e-4 * edge;
  return vec4(texture2D(tex, uv).rgb * w, w);
}`;
const APPLY = /* glsl */ `
{
  vec4 pj = vec4(0.0);
  ${[0, 1, 2, 3].map((i) => `if (uPjOn[${i}] > 0.5) pj += pjSample(uPjTex${i}, uPjDepth${i}, uPjM${i}, uPjEye${i}, uPjHideA${i}, uPjHideB${i});`).join('\n  ')}
  if (pj.a > 0.0) gl_FragColor.rgb = mix(gl_FragColor.rgb, pj.rgb / pj.a, clamp(pj.a * 6.0, 0.0, 1.0));
}`;

type Uniforms = Record<string, { value: unknown }>;

function sharedUniforms(): Uniforms {
  const u: Uniforms = { uPjOn: { value: [0, 0, 0, 0] } };
  for (let i = 0; i < MAX; i++) {
    u[`uPjTex${i}`] = { value: null };
    u[`uPjDepth${i}`] = { value: null };
    u[`uPjM${i}`] = { value: new Matrix4() };
    u[`uPjEye${i}`] = { value: new Vector3() };
    u[`uPjHideA${i}`] = { value: NO_BOX() };
    u[`uPjHideB${i}`] = { value: NO_BOX() };
  }
  return u;
}

/** Adds the photo painting to a material (once); its uniforms are the shared ones, so all update together. */
function patch(mat: Material, u: Uniforms) {
  if (mat.userData.pj) return;
  mat.userData.pj = true;
  const before = mat.onBeforeCompile;
  mat.onBeforeCompile = (shader, renderer) => {
    before?.call(mat, shader, renderer);
    Object.assign(shader.uniforms, u);
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vPjWorld;\nvarying vec3 vPjNormal;')
      .replace('#include <project_vertex>', `#include <project_vertex>
  vPjWorld = (modelMatrix * vec4(transformed, 1.0)).xyz;
  vPjNormal = normalize(mat3(modelMatrix) * normal);`);
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>\n${PARS}`)
      .replace('#include <colorspace_fragment>', `#include <colorspace_fragment>\n${APPLY}`);
  };
  mat.customProgramCacheKey = () => 'pj';
  mat.needsUpdate = true;
}

/**
 * Inside the Canvas: paints the projectors' photos onto every mesh under `target`.
 * Each projector's depth map is drawn again now and then (models load in later).
 */
export function PhotoProjection({ target, projectors }: { target: RefObject<Group | null>; projectors: Projector[] }) {
  const u = useMemo(sharedUniforms, []);
  const depth = useMemo(() => new ShaderMaterial({ vertexShader: DEPTH_VERT, fragmentShader: DEPTH_FRAG, side: DoubleSide,
    uniforms: { uM: { value: new Matrix4() }, uEye: { value: new Vector3() }, uHideA: { value: NO_BOX() }, uHideB: { value: NO_BOX() } } }), []);
  const targets = useMemo(() => Array.from({ length: MAX }, () => new WebGLRenderTarget(DEPTH_PX, DEPTH_PX, { type: HalfFloatType })), []);
  const dummy = useMemo(() => new PerspectiveCamera(), []);
  const white = useMemo(() => new Color(1, 1, 1), []);
  let frame = 0;

  useEffect(() => {
    const on = [0, 0, 0, 0];
    projectors.slice(0, MAX).forEach((p, i) => {
      on[i] = 1;
      u[`uPjTex${i}`].value = p.tex;
      u[`uPjDepth${i}`].value = targets[i].texture;
      (u[`uPjM${i}`].value as Matrix4).copy(p.M);
      (u[`uPjEye${i}`].value as Vector3).copy(p.eye);
      (u[`uPjHideA${i}`].value as Vector4).copy(p.hide[0] ?? NO_BOX());
      (u[`uPjHideB${i}`].value as Vector4).copy(p.hide[1] ?? NO_BOX());
    });
    u.uPjOn.value = on;
  }, [projectors, u, targets]);

  useEffect(() => () => { targets.forEach((t) => t.dispose()); depth.dispose(); }, [targets, depth]);

  useFrame(({ gl, scene }) => {
    const root = target.current;
    if (!root || !projectors.length) return;
    // this paints every mesh, also models that came in since the last frame
    root.traverse((o) => {
      const m = o as Mesh;
      if (!m.isMesh) return;
      m.frustumCulled = false;                 // the depth pass looks from other places than the camera
      (Array.isArray(m.material) ? m.material : [m.material]).forEach((mat) => patch(mat, u));
    });
    frame++;
    if (frame > 90 && frame % 30 !== 0) return;      // depth maps: every frame at first, then twice a second
    const bg = scene.background;
    const prevTarget = gl.getRenderTarget();
    const prevClear = gl.getClearColor(new Color());
    const prevAlpha = gl.getClearAlpha();
    scene.background = null;
    scene.overrideMaterial = depth;
    gl.setClearColor(white, 1);
    projectors.slice(0, MAX).forEach((p, i) => {
      (depth.uniforms.uM.value as Matrix4).copy(p.M);
      (depth.uniforms.uEye.value as Vector3).copy(p.eye);
      (depth.uniforms.uHideA.value as Vector4).copy(p.hide[0] ?? NO_BOX());
      (depth.uniforms.uHideB.value as Vector4).copy(p.hide[1] ?? NO_BOX());
      gl.setRenderTarget(targets[i]);
      gl.clear();
      gl.render(scene, dummy);
    });
    scene.overrideMaterial = null;
    scene.background = bg;
    gl.setRenderTarget(prevTarget);
    gl.setClearColor(prevClear, prevAlpha);
  });
  return null;
}
