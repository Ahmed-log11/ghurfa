'use client';

import { useMemo, useRef, useState } from 'react';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { ContactShadows } from '@react-three/drei';
import { Color, Vector3, type DirectionalLight, type HemisphereLight, type PointLight } from 'three';
import { story } from '../store';
import { room } from '../theme';
import { ease, lerp, seg, T } from '../timeline';
import RoomShell from './RoomShell';
import { AfterSet, BeforeSet } from './Furniture';
import Annotations from './Annotations';
import { LabelProjector, type LabelDef } from './labels';
import { sceneProgress } from './helpers';

/** The 3D canvas. It sits behind the text, sticky, while the story section scrolls. */
export default function Scene({ labels, active = true }: { labels: LabelDef[]; active?: boolean }) {
  // Phones: lower resolution and a smaller shadow map keep the scroll smooth.
  const [phone] = useState(() => typeof window !== 'undefined' && window.innerWidth <= 640);
  return (
    <Canvas
      shadows="soft"
      dpr={phone ? [1, 1.25] : [1, 1.75]}
      frameloop={active ? 'always' : 'never'}
      gl={{ antialias: true, alpha: true }}
      camera={{ fov: 30, near: 0.1, far: 100, position: [6, 6, 8] }}
      style={{ position: 'absolute', inset: 0 }}
    >
      <Rig />
      <Lights shadowSize={phone ? 1024 : 2048} />
      <group position={[0, 0, 0]}>
        <RoomShell />
        <BeforeSet />
        <AfterSet />
        <Annotations />
        <LabelProjector labels={labels} />
      </group>
      <ContactShadows position={[0, -0.11, 0]} scale={11} blur={2.6} far={3} opacity={0.5} color="#0E1209" />
    </Canvas>
  );
}

/** Camera path: a slow orbit that ends on a warmer, closer three-quarter view. */
function Rig() {
  const { camera, size } = useThree();
  const look = useMemo(() => new Vector3(), []);

  useFrame(({ clock }) => {
    const p = story.progress;
    const e = ease(p);
    const narrow = size.width / size.height < 0.9;

    const idle = story.reducedMotion ? 0 : Math.sin(clock.elapsedTime * 0.3) * 0.04;
    const theta = lerp(0.58, 0.88, e) + idle;
    const dist = lerp(12.2, 11, e) * (narrow ? 1.55 : 1);
    const height = lerp(6.4, 5.2, e);

    camera.position.set(Math.sin(theta) * dist, height, Math.cos(theta) * dist);
    look.set(0, 0.7, 0);
    camera.lookAt(look);
  });
  return null;
}

/** Light goes from cold and flat (before) to warm and directional (after). */
function Lights({ shadowSize }: { shadowSize: number }) {
  const hemi = useRef<HemisphereLight>(null);
  const key = useRef<DirectionalLight>(null);
  const bulb = useRef<PointLight>(null);
  const pendant = useRef<PointLight>(null);
  const lamp = useRef<PointLight>(null);
  const c = useMemo(
    () => ({
      coldSky: new Color('#DCE6F2'), warmSky: new Color('#FFE6C8'),
      cold: new Color(room.before.light), warm: new Color(room.after.light),
    }),
    [],
  );

  useFrame(() => {
    const p = sceneProgress();
    const w = ease(seg(p, T.warm[0], T.warm[1]));
    if (hemi.current) {
      hemi.current.color.lerpColors(c.coldSky, c.warmSky, w);
      hemi.current.intensity = lerp(0.9, 0.7, w);
    }
    if (key.current) {
      key.current.color.lerpColors(c.cold, c.warm, w);
      key.current.intensity = lerp(1.5, 2.1, w);
    }
    const bulbOn = 1 - seg(p, 0.6, 0.66);
    if (bulb.current) bulb.current.intensity = 3 * bulbOn;
    if (pendant.current) pendant.current.intensity = 5 * seg(p, 0.66, 0.74);
    if (lamp.current) lamp.current.intensity = 2 * seg(p, 0.72, 0.78);
  });

  return (
    <>
      <hemisphereLight ref={hemi} args={['#DCE6F2', '#3A3A30', 0.9]} />
      <directionalLight
        ref={key}
        position={[3, 8, 6]}
        intensity={1.5}
        castShadow
        shadow-mapSize={[shadowSize, shadowSize]}
        shadow-camera-left={-4}
        shadow-camera-right={4}
        shadow-camera-top={4}
        shadow-camera-bottom={-4}
        shadow-bias={-0.0004}
        shadow-normalBias={0.02}
      />
      <pointLight ref={bulb} position={[0, 2.05, 0]} color="#EEF4FF" distance={6} decay={1.6} intensity={3} />
      <pointLight ref={pendant} position={[0, 1.78, 0]} color="#FFB870" distance={6} decay={1.5} intensity={0} />
      <pointLight ref={lamp} position={[-1.12, 0.85, -1.68]} color="#FFC080" distance={3} decay={1.8} intensity={0} />
    </>
  );
}
