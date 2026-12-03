'use client';

import { Canvas } from '@react-three/fiber';
import { ContactShadows, OrbitControls } from '@react-three/drei';
import { footprints, PLAN_ROOM, PRAYER_SPOT } from './state';

// 1 three.js unit = 1 m. Boxes are the catalog W×D×H.
// TODO(Person 2): swap each box for its TRELLIS GLB, scaled to the same W×D×H.
const M = 0.01;

export default function RoomView3D({ wallHeight, prayer }: { wallHeight: number; prayer: boolean }) {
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
