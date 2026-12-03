'use client';

import { createContext, useContext, useRef, type ReactNode } from 'react';
import { useFrame } from '@react-three/fiber';
import { RoundedBox } from '@react-three/drei';
import type { Group } from 'three';
import { story } from '../store';
import { ease, roomProgress, seg } from '../timeline';

// Room size in metres. Positions in this folder are given in cm from the
// back-left corner of the floor, like a floor plan: x along the back wall, z toward the viewer.
export const ROOM = { w: 4.2, d: 3.8, h: 2.7 };

/** Progress the scene animates from: the "how it works" scroll, mapped onto the scene timeline. */
export function sceneProgress() {
  return roomProgress(story.progress);
}

/** cm on the floor plan → world metres (centre of a box). */
export function place(x: number, z: number, w: number, d: number, y = 0, h = 0): [number, number, number] {
  return [-ROOM.w / 2 + (x + w / 2) / 100, (y + h / 2) / 100, -ROOM.d / 2 + (z + d / 2) / 100];
}

const AnchorCtx = createContext<[number, number, number]>([0, 0, 0]);

type BlockProps = {
  x: number; z: number; w: number; d: number; h: number; y?: number;
  color: string; rough?: number; metal?: number; rotY?: number; radius?: number;
  emissive?: string; emissiveIntensity?: number; cast?: boolean;
};

/** A rounded box placed in cm. The building block for every placeholder piece. */
export function Block({ x, z, w, d, h, y = 0, color, rough = 0.85, metal = 0, rotY = 0, radius, emissive, emissiveIntensity = 0, cast = true }: BlockProps) {
  const anchor = useContext(AnchorCtx);
  const [px, py, pz] = place(x, z, w, d, y, h);
  const W = w / 100, H = h / 100, D = d / 100;
  const r = radius ?? Math.min(0.025, Math.min(W, H, D) / 2.6);
  return (
    <RoundedBox
      args={[W, H, D]}
      radius={r}
      smoothness={3}
      position={[px - anchor[0], py - anchor[1], pz - anchor[2]]}
      rotation={[0, (rotY * Math.PI) / 180, 0]}
      castShadow={cast}
      receiveShadow
    >
      <meshStandardMaterial color={color} roughness={rough} metalness={metal} emissive={emissive ?? '#000000'} emissiveIntensity={emissiveIntensity} />
    </RoundedBox>
  );
}

type PieceProps = {
  /** Pivot of the piece on the floor plan, in cm (x, z). Scale and drop happen around it. */
  at: [number, number];
  enter?: readonly [number, number];
  exit?: readonly [number, number];
  /** Extra spin while leaving, in degrees (used for the messy "before" items). */
  spin?: number;
  /** Resting rotation in degrees (messy items sit at an angle). */
  rotY?: number;
  children: ReactNode;
};

/**
 * Wraps a piece of furniture and animates it from the timeline:
 * enter = drops in from above, exit = lifts up and shrinks away.
 * To swap a placeholder for a real model later, keep the Piece and replace its children
 * with <Gltf src="/models/bed.glb" ... /> from @react-three/drei.
 */
export function Piece({ at, enter, exit, spin = 0, rotY = 0, children }: PieceProps) {
  const ref = useRef<Group>(null);
  const anchor = place(at[0], at[1], 0, 0);
  anchor[1] = 0;

  useFrame(() => {
    const g = ref.current;
    if (!g) return;
    const p = sceneProgress();
    let s = 1;
    let dy = 0;
    let rot = 0;
    if (enter) {
      const t = ease(seg(p, enter[0], enter[1]));
      s *= t;
      dy += (1 - t) * 1.4;
    }
    if (exit) {
      const t = ease(seg(p, exit[0], exit[1]));
      s *= 1 - t;
      dy += t * 1.6;
      rot += t * spin;
    }
    g.visible = s > 0.002;
    g.scale.setScalar(Math.max(s, 0.0001));
    g.position.set(anchor[0], dy, anchor[2]);
    g.rotation.y = ((rotY + rot) * Math.PI) / 180;
  });

  return (
    <group ref={ref}>
      <AnchorCtx.Provider value={anchor}>{children}</AnchorCtx.Provider>
    </group>
  );
}
