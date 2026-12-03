// The scroll story, in one place. Progress runs from 0 (top) to 1 (end).
// To change the pacing, change the numbers here; nothing else needs to move.

export type BeatId = 'before' | 'measure' | 'clear' | 'place' | 'decorate' | 'shop' | 'end';

export const BEATS: { id: BeatId; start: number; end: number }[] = [
  { id: 'before', start: 0, end: 0.12 },
  { id: 'measure', start: 0.12, end: 0.28 },
  { id: 'clear', start: 0.28, end: 0.42 },
  { id: 'place', start: 0.42, end: 0.6 },
  { id: 'decorate', start: 0.6, end: 0.8 },
  { id: 'shop', start: 0.8, end: 0.92 },
  { id: 'end', start: 0.92, end: 1.0001 },
];

// Windows inside the beats that the scene uses.
export const T = {
  scan: [0.13, 0.22] as const,
  detect: [0.16, 0.24] as const,
  dims: [0.14, 0.2] as const,
  dimsOut: [0.58, 0.64] as const,
  detectOut: [0.3, 0.34] as const,
  clearance: [0.52, 0.57] as const,
  clearanceOut: [0.62, 0.66] as const,
  warm: [0.62, 0.78] as const,
  walls: [0.6, 0.74] as const,
  tags: [0.81, 0.88] as const,
  total: [0.84, 0.91] as const,
  compare: 0.93,
};

export const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v));
export const seg = (p: number, a: number, b: number) => clamp((p - a) / (b - a), 0, 1);
export const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

/** 0 → 1 → 0 bell for a window that fades in, holds, and fades out. */
export function window01(p: number, inA: number, inB: number, outA: number, outB: number) {
  return Math.min(seg(p, inA, inB), 1 - seg(p, outA, outB));
}

export function beatIndex(p: number) {
  const i = BEATS.findIndex((b) => p >= b.start && p < b.end);
  return i === -1 ? BEATS.length - 1 : i;
}

// ---------------------------------------------------------------------------
// "How it works" room: 3 steps on one pinned section.
// Scroll progress q (0–1) of that section is mapped onto the scene timeline above,
// so the furniture timing in three/Furniture.tsx stays as it is.
//   step 1  q 0.00–0.34  empty room, scan, dimensions, detections   (scene 0.12–0.40)
//   step 2  q 0.34–0.67  first pieces land, clearance checks         (scene 0.40–0.60)
//   step 3  q 0.67–1.00  decor, colours, warm light, price tags      (scene 0.60–0.92)
export const STEPS = [0, 0.34, 0.67, 1.0001];

const MAP: [number, number][] = [
  [0, 0.12],
  [0.34, 0.4],
  [0.67, 0.6],
  [1, 0.92],
];

export function roomProgress(q: number) {
  for (let i = 1; i < MAP.length; i++) {
    const [q0, p0] = MAP[i - 1];
    const [q1, p1] = MAP[i];
    if (q <= q1) return lerp(p0, p1, clamp((q - q0) / (q1 - q0), 0, 1));
  }
  return MAP[MAP.length - 1][1];
}

export function stepIndex(q: number) {
  if (q < STEPS[1]) return 0;
  if (q < STEPS[2]) return 1;
  return 2;
}
