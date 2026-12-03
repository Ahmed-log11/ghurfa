'use client';

import { useMemo, useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import { Line } from '@react-three/drei';
import type { Mesh, MeshBasicMaterial } from 'three';
import { brand } from '../theme';
import { seg, T, window01 } from '../timeline';
import { ROOM, sceneProgress } from './helpers';

// Lines drawn ON the room: dimensions, the scan, detection boxes and clearance checks.
// Their text labels and the price tags are HTML, in labels.tsx. Positions are in cm, like the furniture.

const cm = (x: number, y: number, z: number): [number, number, number] => [
  -ROOM.w / 2 + x / 100,
  y / 100,
  -ROOM.d / 2 + z / 100,
];

type Fader = (p: number) => number;

/** A line (or segments) faded by the timeline. */
function FadeLine({ points, fade, dashed = false, segments = false, width = 1.6 }: { points: [number, number, number][]; fade: Fader; dashed?: boolean; segments?: boolean; width?: number }) {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const ref = useRef<any>(null);
  useFrame(() => {
    const o = fade(sceneProgress());
    if (ref.current) {
      ref.current.material.opacity = o;
      ref.current.visible = o > 0.01;
    }
  });
  return (
    <Line
      ref={ref}
      points={points}
      segments={segments}
      color={brand.accent}
      lineWidth={width}
      dashed={dashed}
      dashSize={0.06}
      gapSize={0.05}
      transparent
      opacity={0}
      depthTest={false}
      renderOrder={10}
    />
  );
}

/** 12 edges of a box, from cm corners. */
function boxEdges(x0: number, y0: number, z0: number, x1: number, y1: number, z1: number) {
  const c = [
    [x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1],
    [x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1],
  ].map(([x, y, z]) => cm(x, y, z));
  const e = [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]];
  return e.flatMap(([a, b]) => [c[a], c[b]]);
}

export default function Annotations() {
  const dims: Fader = (p) => window01(p, T.dims[0], T.dims[1], T.dimsOut[0], T.dimsOut[1]);
  const detect: Fader = (p) => window01(p, T.detect[0], T.detect[1], T.detectOut[0], T.detectOut[1]);
  const clear: Fader = (p) => window01(p, T.clearance[0], T.clearance[1], T.clearanceOut[0], T.clearanceOut[1]);

  const doorArc = useMemo(() => {
    const pts: [number, number, number][] = [];
    for (let i = 0; i <= 24; i++) {
      const a = Math.PI - (i / 24) * (Math.PI / 2);
      pts.push(cm(416 + 80 * Math.cos(a), 2, 80 * Math.sin(a)));
    }
    return pts;
  }, []);

  return (
    <group>
      <ScanBar />

      {/* Room dimensions */}
      <FadeLine points={[cm(0, 2, 398), cm(420, 2, 398)]} fade={dims} />
      <FadeLine points={[cm(0, 2, 390), cm(0, 2, 406), cm(420, 2, 390), cm(420, 2, 406)]} fade={dims} segments />
      <FadeLine points={[cm(438, 2, 0), cm(438, 2, 380)]} fade={dims} />
      <FadeLine points={[cm(430, 2, 0), cm(446, 2, 0), cm(430, 2, 380), cm(446, 2, 380)]} fade={dims} segments />
      <FadeLine points={[cm(432, 0, -6), cm(432, 270, -6)]} fade={dims} />

      {/* What the vision model finds */}
      <FadeLine points={boxEdges(-2, 86, 66, 8, 214, 194)} fade={detect} segments />
      <FadeLine points={boxEdges(332, 0, -4, 420, 216, 8)} fade={detect} segments />
      <FadeLine points={boxEdges(16, 211, -4, 114, 249, 26)} fade={detect} segments />

      {/* Fit checks from the solver */}
      <FadeLine points={[cm(280, 3, 212), cm(280, 3, 268)]} fade={clear} dashed />
      <FadeLine points={[cm(62, 3, 300), cm(150, 3, 300)]} fade={clear} dashed />
      <FadeLine points={doorArc} fade={clear} dashed />
    </group>
  );
}

function ScanBar() {
  const mesh = useRef<Mesh>(null);
  const mat = useRef<MeshBasicMaterial>(null);
  useFrame(() => {
    const p = sceneProgress();
    const s = seg(p, T.scan[0], T.scan[1]);
    const o = Math.sin(s * Math.PI);
    if (mesh.current) {
      mesh.current.position.x = -ROOM.w / 2 + s * ROOM.w;
      mesh.current.visible = o > 0.01;
    }
    if (mat.current) mat.current.opacity = o * 0.85;
  });
  return (
    <mesh ref={mesh} position={[0, 0.012, 0]} rotation={[-Math.PI / 2, 0, 0]} renderOrder={9}>
      <planeGeometry args={[0.05, ROOM.d]} />
      <meshBasicMaterial ref={mat} color={brand.accent} transparent opacity={0} depthWrite={false} />
    </mesh>
  );
}
