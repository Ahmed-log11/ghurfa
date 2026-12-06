'use client';

import { Canvas } from '@react-three/fiber';
import { ContactShadows, OrbitControls } from '@react-three/drei';
import { footprints, PLAN_ROOM, PRAYER_SPOT } from './state';
// Screen 6 (Raghad)
import { Component, Suspense, useMemo, type ReactNode } from 'react';
import { useGLTF } from '@react-three/drei';
import { productModelUrl } from '@/lib/api';
import type { Item, Room } from '@/lib/room';
import { CATEGORY_COLORS } from './state';

// 1 three.js unit = 1 m. Boxes are the catalog W×D×H.
// TODO(Person 2): swap each box for its TRELLIS GLB, scaled to the same W×D×H.
const M = 0.01;

export default function RoomView3D({ wallHeight, prayer, room }: {
  wallHeight: number; prayer: boolean;
  // Screen 6 (Raghad): a backend room → its real 3D; without it, the sample room below.
  room?: Room | null;
}) {
  if (room) return <RealRoom3D room={room} />;
  const [W, L] = PLAN_ROOM;
  const H = wallHeight * M;
  const cx = (W * M) / 2;
  const cz = (L * M) / 2;
  return (
    <Canvas shadows dpr={[1, 1.75]} camera={{ fov: 35, position: [6.2, 5.2, 6.8] }} style={{ position: 'absolute', inset: 0 }}>
      <color attach="background" args={['#2C3624']} />
      <hemisphereLight args={['#F4F2EC', '#3E4A32', 0.9]} />
      <directionalLight position={[4, 7, 3]} intensity={1.6} castShadow shadow-mapSize={[1024, 1024]} />
      <group position={[-cx, 0, -cz]}>
        {/* floor */}
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[cx, 0, cz]} receiveShadow>
          <planeGeometry args={[W * M, L * M]} />
          <meshStandardMaterial color="#D9D2C2" />
        </mesh>
        {/* two back walls, so the room stays open to the camera */}
        <mesh position={[cx, H / 2, -0.04]} receiveShadow>
          <boxGeometry args={[W * M, H, 0.08]} />
          <meshStandardMaterial color="#E9E4D8" />
        </mesh>
        <mesh position={[-0.04, H / 2, cz]} receiveShadow>
          <boxGeometry args={[0.08, H, L * M]} />
          <meshStandardMaterial color="#E1DBCD" />
        </mesh>
        {prayer && (
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[(PRAYER_SPOT.at[0] + PRAYER_SPOT.size[0] / 2) * M, 0.004, (PRAYER_SPOT.at[1] + PRAYER_SPOT.size[1] / 2) * M]}>
            <planeGeometry args={[PRAYER_SPOT.size[0] * M, PRAYER_SPOT.size[1] * M]} />
            <meshStandardMaterial color="#C9A45C" transparent opacity={0.35} />
          </mesh>
        )}
        {footprints().map((p, i) => {
          const h = Math.max(p.h, 1) * M;
          return (
            <mesh key={i} position={[(p.x + p.w / 2) * M, h / 2 + (p.flat ? 0.002 : 0), (p.y + p.d / 2) * M]} castShadow={!p.flat} receiveShadow>
              <boxGeometry args={[p.w * M, h, p.d * M]} />
              <meshStandardMaterial color={p.color} roughness={0.85} />
            </mesh>
          );
        })}
      </group>
      <ContactShadows position={[0, 0.001, 0]} scale={8} blur={2.4} far={2.5} opacity={0.35} />
      <OrbitControls enablePan={false} minDistance={4} maxDistance={14} maxPolarAngle={Math.PI / 2.15} target={[0, 0.6, 0]} />
    </Canvas>
  );
}

// ---------- Screen 6 (Raghad): the real 3D of a backend room ----------
// Each placed item loads its .glb from GET /products/{id}/model (Person 2's route: a TRELLIS model or a
// box, already scaled to the catalog W × D × H, centred, standing on the floor). While it loads, or if it
// fails, a box of the catalog size stands in. Backend x (west → east) = three x, backend y (north → south) = three z.

/** Keeps the 3D view alive when one model fails: the box shows instead. */
class Fallback extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}

function Box({ it }: { it: Item }) {
  const flat = it.category === 'rug';
  const h = Math.max(it.h_cm, 1) * M;
  return (
    <mesh position={[0, h / 2 + (flat ? 0.002 : 0), 0]} castShadow={!flat} receiveShadow>
      <boxGeometry args={[it.w_cm * M, h, it.d_cm * M]} />
      <meshStandardMaterial color={CATEGORY_COLORS[it.category]} roughness={0.85} />
    </mesh>
  );
}

function Model({ it }: { it: Item }) {
  // No Draco: the backend's files don't use it, and it would load a decoder from a CDN.
  const { scene } = useGLTF(productModelUrl(it.product_id), false);
  // The same product can be placed twice (two nightstands): each needs its own copy.
  const copy = useMemo(() => scene.clone(true), [scene]);
  return <primitive object={copy} />;
}

function RealRoom3D({ room }: { room: Room }) {
  const W = room.room.width_cm * M;
  const L = room.room.length_cm * M;
  const H = room.room.height_cm * M;
  const items = (room.items ?? []).filter((it) => it.x_cm != null && it.y_cm != null);
  const far = Math.max(W, L);

  return (
    <Canvas shadows dpr={[1, 1.75]} camera={{ fov: 35, position: [far * 1.5, far * 1.25, far * 1.6] }} style={{ position: 'absolute', inset: 0 }}>
      <color attach="background" args={['#2C3624']} />
      <hemisphereLight args={['#F4F2EC', '#3E4A32', 0.9]} />
      <directionalLight position={[4, 7, 3]} intensity={1.6} castShadow shadow-mapSize={[1024, 1024]} />
      <group position={[-W / 2, 0, -L / 2]}>
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[W / 2, 0, L / 2]} receiveShadow>
          <planeGeometry args={[W, L]} />
          <meshStandardMaterial color="#D9D2C2" />
        </mesh>
        {/* north and west walls only, so the room stays open to the camera */}
        <mesh position={[W / 2, H / 2, -0.04]} receiveShadow>
          <boxGeometry args={[W, H, 0.08]} />
          <meshStandardMaterial color="#E9E4D8" />
        </mesh>
        <mesh position={[-0.04, H / 2, L / 2]} receiveShadow>
          <boxGeometry args={[0.08, H, L]} />
          <meshStandardMaterial color="#E1DBCD" />
        </mesh>
        {items.map((it, i) => (
          // rotation_deg is clockwise seen from above; three's y rotation is counter-clockwise from above.
          <group key={`${it.product_id}-${i}`} position={[it.x_cm! * M, 0, it.y_cm! * M]} rotation={[0, (-(it.rotation_deg ?? 0) * Math.PI) / 180, 0]}>
            <Fallback fallback={<Box it={it} />}>
              <Suspense fallback={<Box it={it} />}>
                <Model it={it} />
              </Suspense>
            </Fallback>
          </group>
        ))}
      </group>
      <ContactShadows position={[0, 0.001, 0]} scale={far * 2} blur={2.4} far={2.5} opacity={0.35} />
      <OrbitControls enablePan={false} minDistance={far * 0.8} maxDistance={far * 3.5} maxPolarAngle={Math.PI / 2.15} target={[0, 0.6, 0]} />
    </Canvas>
  );
}
