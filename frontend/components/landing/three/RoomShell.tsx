'use client';

import { useMemo, useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import { Color, type MeshStandardMaterial } from 'three';
import { room, material } from '../theme';
import { ease, seg, T } from '../timeline';
import { Block, ROOM, place, sceneProgress } from './helpers';

const WALL_T = 0.1;

/** The cut-away room: floor, back wall and left wall, with the door, window and AC on them. */
export default function RoomShell() {
  const floorMat = useRef<MeshStandardMaterial>(null);
  const leftMat = useRef<MeshStandardMaterial>(null);
  const backMat = useRef<MeshStandardMaterial>(null);

  const c = useMemo(
    () => ({
      floorA: new Color(room.before.floor), floorB: new Color(room.after.floor),
      wallA: new Color(room.before.wall), wallB: new Color(room.after.wall),
      backA: new Color(room.before.wallBack), backB: new Color(room.after.wallBack),
    }),
    [],
  );

  useFrame(() => {
    const t = ease(seg(sceneProgress(), T.walls[0], T.walls[1]));
    floorMat.current?.color.lerpColors(c.floorA, c.floorB, t);
    leftMat.current?.color.lerpColors(c.wallA, c.wallB, t);
    backMat.current?.color.lerpColors(c.backA, c.backB, t);
  });

  return (
    <group>
      {/* Floor slab */}
      <mesh position={[0, -0.05, 0]} receiveShadow>
        <boxGeometry args={[ROOM.w + WALL_T, 0.1, ROOM.d + WALL_T]} />
        <meshStandardMaterial ref={floorMat} color={room.before.floor} roughness={0.75} />
      </mesh>
      {/* Back wall (along x) */}
      <mesh position={[0, ROOM.h / 2, -ROOM.d / 2 - WALL_T / 2]} receiveShadow castShadow>
        <boxGeometry args={[ROOM.w + WALL_T * 2, ROOM.h, WALL_T]} />
        <meshStandardMaterial ref={backMat} color={room.before.wallBack} roughness={0.95} />
      </mesh>
      {/* Left wall (along z) */}
      <mesh position={[-ROOM.w / 2 - WALL_T / 2, ROOM.h / 2, 0]} receiveShadow castShadow>
        <boxGeometry args={[WALL_T, ROOM.h, ROOM.d]} />
        <meshStandardMaterial ref={leftMat} color={room.before.wall} roughness={0.95} />
      </mesh>

      {/* Window on the left wall: z 70–190 cm, from 90 to 210 cm high */}
      <Window />
      {/* Door on the back wall: x 336–416 cm */}
      <Block x={336} z={-3} w={80} d={4} h={210} color={material.door} rough={0.6} cast={false} />
      <Block x={404} z={1} w={4} d={3} h={6} y={100} color={material.brass} metal={0.6} rough={0.3} cast={false} />
      {/* Split AC on the back wall, above the left nightstand */}
      <Block x={20} z={0} w={90} d={22} h={30} y={215} color={material.ac} rough={0.4} />
    </group>
  );
}

function Window() {
  const [, , zc] = place(0, 70, 0, 120);
  const x = -ROOM.w / 2 + 0.005;
  return (
    <group position={[x, 1.5, zc]}>
      <mesh>
        <boxGeometry args={[0.04, 1.24, 1.24]} />
        <meshStandardMaterial color="#F2EFE8" roughness={0.6} />
      </mesh>
      <mesh position={[0.025, 0, 0]}>
        <boxGeometry args={[0.01, 1.12, 1.12]} />
        <meshStandardMaterial color={material.glass} emissive={material.glass} emissiveIntensity={0.45} roughness={0.1} />
      </mesh>
      <mesh position={[0.035, 0, 0]}>
        <boxGeometry args={[0.012, 1.12, 0.03]} />
        <meshStandardMaterial color="#F2EFE8" />
      </mesh>
    </group>
  );
}
