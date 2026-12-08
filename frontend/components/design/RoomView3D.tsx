'use client';

import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { ContactShadows, OrbitControls } from '@react-three/drei';
import { footprints, PLAN_ROOM, PRAYER_SPOT } from './state';
// Screen 6 (Raghad)
import { Component, Suspense, useEffect, useMemo, useRef, useState, type MutableRefObject, type ReactNode } from 'react';
import { useGLTF } from '@react-three/drei';
import { productModelUrl, wallTextureUrl } from '@/lib/api';
import { useTranslations } from 'next-intl';
import type { Item, Opening, Room, Wall } from '@/lib/room';
import { CanvasTexture, FrontSide, RepeatWrapping, SRGBColorSpace, Texture, TextureLoader, Vector3, type Group } from 'three';
import { StandIn, hasStandIn } from './StandIns';
import { PhotoProjection, useProjectors, type Projector, type RenderColours } from './PhotoProjection';
import { CATEGORY_COLORS } from './state';

// 1 three.js unit = 1 m. Boxes are the catalog W×D×H.
// TODO(Person 2): swap each box for its TRELLIS GLB, scaled to the same W×D×H.
const M = 0.01;

export default function RoomView3D({ wallHeight, prayer, room, modelKinds, viewFrom }: {
  wallHeight: number; prayer: boolean;
  // Screen 6 (Raghad): a backend room → its real 3D; without it, the sample room below.
  room?: Room | null;
  // Screen 6 3D models (Basma): product id -> "trellis" | "box", so a box that became a real model reloads
  modelKinds?: Record<string, string | null>;
  // Screen 6 3D models (Basma): the wall the realistic photo faces, so the 3D opens from the same side
  viewFrom?: Wall | null;
}) {
  if (room) return <RealRoom3D room={room} kinds={modelKinds} viewFrom={viewFrom} />;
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

function Model({ it, kind }: { it: Item; kind?: string | null }) {
  // No Draco: the backend's files don't use it, and it would load a decoder from a CDN.
  // Screen 6 3D models (Basma): ?kind= changes the URL when the box becomes a TRELLIS model, so it loads again
  const { scene } = useGLTF(`${productModelUrl(it.product_id)}?kind=${kind ?? 'box'}`, false);
  // The same product can be placed twice (two nightstands): each needs its own copy.
  const copy = useMemo(() => scene.clone(true), [scene]);
  // no real model yet (a box with the store photo): a sofa or table is drawn as its shape (StandIns.tsx)
  if ((kind ?? 'box') === 'box' && hasStandIn(it)) return <StandIn it={it} scene={scene} />;
  return <primitive object={copy} />;
}

// ---------- Screen 6 3D models (Basma): walls, door and windows, and the opening view ----------
// Each wall is a plane that faces into the room and is drawn from its front side only, so from outside
// the near walls disappear and the far walls stay, from any angle the user turns to.
// Opening heights are standard drawing heights (the Room has no heights): door 210 cm, window sill
// 100 cm (design_rules.WINDOW_SILL_CM) and 120 cm tall, AC unit 30 cm high near the ceiling.
const DOOR_H = 2.1;
const SILL = 1.0;
const WINDOW_H = 1.2;
const AC_H = 0.3;

/** Where along a wall and how a plane on it is turned (facing into the room). */
function onWall(wall: Wall, along: number, W: number, L: number, inset = 0): { x: number; z: number; ry: number } {
  switch (wall) {
    case 'north': return { x: along, z: inset, ry: 0 };
    case 'south': return { x: along, z: L - inset, ry: Math.PI };
    case 'west': return { x: inset, z: along, ry: Math.PI / 2 };
    case 'east': return { x: W - inset, z: along, ry: -Math.PI / 2 };
  }
}

function WallPlane({ wall, W, L, H, photo, tint }: {
  wall: Wall; W: number; L: number; H: number; photo?: Texture;
  // walking inside: the realistic photos' own wall colour (sRGB), for a wall without a photo
  tint?: [number, number, number] | null;
}) {
  const len = wall === 'north' || wall === 'south' ? W : L;
  const p = onWall(wall, len / 2, W, L);
  return (
    <mesh position={[p.x, H / 2, p.z]} rotation={[0, p.ry, 0]} receiveShadow={!photo}>
      <planeGeometry args={[len, H]} />
      {photo
        // the user's own wall, straightened from their photo: shown as photographed (its own light)
        ? <meshBasicMaterial map={photo} side={FrontSide} toneMapped={false} />
        : tint
          ? <meshBasicMaterial color={`rgb(${tint.join(', ')})`} side={FrontSide} toneMapped={false} />
          : <meshStandardMaterial color={wall === 'north' || wall === 'south' ? '#E9E4D8' : '#E1DBCD'} side={FrontSide} />}
    </mesh>
  );
}

// ---------- Screen 6 walk-around 3D (Basma) ----------
// "Walk inside": the camera stands in the middle of the room at eye height and the user turns all the way
// round (drag). Each photographed wall shows the user's own photo of it, straightened with the 4 corners
// they set on screen 2 (GET /rooms/{id}/walls/{wall}/texture), so the room looks like theirs, door,
// window and sockets included; the furniture stands at its real size and place among them.
const EYE = 1.55;   // m, eye height of a standing person

/** Each wall's own photo as a texture (walls without a photo with corners are left out). */
function useWallPhotos(room: Room): Partial<Record<Wall, Texture>> {
  const [out, setOut] = useState<Partial<Record<Wall, Texture>>>({});
  const key = room.photos.map((p) => `${p.id}:${p.wall}:${(p.corners ?? []).flat().join(',')}`).join('|');
  useEffect(() => {
    const ctrl = new AbortController();
    const urls: string[] = [];
    const walls = [...new Set(room.photos.filter((p) => p.corners).map((p) => p.wall))];
    Promise.all(walls.map((w) => wallTextureUrl(room.id, w, ctrl.signal)
      .then((u) => { urls.push(u); return new Promise<[Wall, Texture]>((ok, bad) =>
        new TextureLoader().load(u, (t) => { t.colorSpace = SRGBColorSpace; ok([w, t]); }, undefined, bad)); })
      .catch(() => null)))                                   // a wall that fails keeps its plain colour
      .then((pairs) => { if (!ctrl.signal.aborted) setOut(Object.fromEntries(pairs.filter(Boolean) as [Wall, Texture][])); });
    return () => { ctrl.abort(); urls.forEach((u) => URL.revokeObjectURL(u)); };
  }, [room.id, key]); // eslint-disable-line react-hooks/exhaustive-deps
  return out;
}

/** A light oak floor: planks 20 x 120 cm, drawn once, repeated over the floor at real size.
 *  base: the realistic photos' own floor colour (sRGB), so the planks match them; else light oak. */
function oakFloor(W: number, L: number, base?: [number, number, number] | null): CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 512; c.height = 512;                         // 512 px = 1.2 m x 1.2 m
  const g = c.getContext('2d')!;
  const plank = 512 / 6;                                 // 20 cm
  for (let i = 0; i < 6; i++) {
    for (let j = -1; j < 2; j++) {
      const y = j * 512 + (i % 3) * 170;
      const tone = 200 + ((i * 37 + j * 53) % 25);
      const k = 0.93 + ((i * 37 + j * 53) % 25) / 200;      // each plank a little lighter or darker
      g.fillStyle = base ? `rgb(${base.map((v) => Math.min(255, Math.round(v * k))).join(', ')})`
        : `rgb(${tone}, ${tone - 38}, ${tone - 82})`;
      g.fillRect(i * plank, y, plank, 512);
      g.strokeStyle = 'rgba(80, 55, 30, 0.35)';
      g.strokeRect(i * plank + 0.5, y + 0.5, plank - 1, 511);
    }
  }
  const t = new CanvasTexture(c);
  t.wrapS = t.wrapT = RepeatWrapping;
  t.repeat.set(W / 1.2, L / 1.2);
  t.colorSpace = SRGBColorSpace;
  return t;
}

/** Inside: where to look first, the photographed wall of the realistic photo (or north). */
function lookAt(viewFrom: Wall | null | undefined, eye: [number, number, number]): [number, number, number] {
  const d = 0.01;                                        // a hair in front: OrbitControls turns around it
  const [x, y, z] = eye;
  switch (viewFrom) {
    case 'south': return [x, y, z + d];
    case 'east': return [x + d, y, z];
    case 'west': return [x - d, y, z];
    default: return [x, y, z - d];
  }
}

/** Inside: where the walker stands: the middle of the room, or the nearest free spot to it (not inside the bed
 *  or a wardrobe), at least 40 cm from the walls and 30 cm from any standing piece (m, three axes). */
function freeSpot(items: Item[], W: number, L: number): [number, number, number] {
  const gap = 0.3;
  const blocked = (x: number, z: number) => items.some((it) => {
    if (it.category === 'rug') return false;
    const [fw, fd] = footprint(it);
    return Math.abs(x - it.x_cm! * M) < (fw * M) / 2 + gap && Math.abs(z - it.y_cm! * M) < (fd * M) / 2 + gap;
  });
  let best: [number, number] = [W / 2, L / 2];
  let bestD = Infinity;
  for (let x = 0.4; x <= W - 0.4 + 1e-6; x += 0.1) {
    for (let z = 0.4; z <= L - 0.4 + 1e-6; z += 0.1) {
      const d = (x - W / 2) ** 2 + (z - L / 2) ** 2;
      if (d < bestD && !blocked(x, z)) { best = [x, z]; bestD = d; }
    }
  }
  return [best[0], EYE, best[1]];
}

function OpeningPlane({ o, W, L, H }: { o: Opening; W: number; L: number; H: number }) {
  const w = o.width_cm * M;
  const p = onWall(o.wall, o.offset_cm * M + w / 2, W, L, 0.01);
  const [h, y, color] = o.kind === 'door' ? [Math.min(DOOR_H, H), Math.min(DOOR_H, H) / 2, '#B79B7A']
    : o.kind === 'window' ? [Math.min(WINDOW_H, H - SILL - 0.1), SILL + Math.min(WINDOW_H, H - SILL - 0.1) / 2, '#BFD8E8']
    : [AC_H, H - 0.25 - AC_H / 2, '#F4F2EC'];
  return (
    <group position={[p.x, y, p.z]} rotation={[0, p.ry, 0]}>
      {/* frame, then the opening itself a little in front of it */}
      <mesh><planeGeometry args={[w + 0.08, h + 0.08]} /><meshStandardMaterial color="#FFFFFF" side={FrontSide} /></mesh>
      <mesh position={[0, 0, 0.004]}>
        <planeGeometry args={[w, h]} />
        <meshStandardMaterial color={color} side={FrontSide} roughness={o.kind === 'window' ? 0.2 : 0.8}
          emissive={o.kind === 'window' ? '#BFD8E8' : '#000000'} emissiveIntensity={o.kind === 'window' ? 0.35 : 0} />
      </mesh>
    </group>
  );
}

// Table lamps and small decor stand on a nightstand, desk or table (the solver puts them there, at its
// centre): drawn on top of it. Same test as backend/tools/solver/rules.py surfaces_in_use.
const TABLETOP = new Set(['lighting', 'decor']);
const TABLETOP_MAX_H: Record<string, number> = { lighting: 100, decor: 60 };   // design_rules.TABLETOP_MAX_H_CM
const SURFACES = new Set(['nightstand', 'desk', 'tv_unit', 'table']);

/** The item's floor footprint (cm), turned by its rotation. */
function footprint(it: Item): [number, number] {
  const quarter = Math.round((it.rotation_deg ?? 0) / 90) % 2 !== 0;
  return quarter ? [it.d_cm, it.w_cm] : [it.w_cm, it.d_cm];
}

/** How high (m) an item stands: the height of the surface under it, or 0 on the floor. */
function standHeight(it: Item, items: Item[]): number {
  if (!TABLETOP.has(it.category) || it.h_cm > TABLETOP_MAX_H[it.category]) return 0;
  const host = items.find((s) => {
    if (s === it || !SURFACES.has(s.category)) return false;
    const [fw, fd] = footprint(s);
    return Math.abs(it.x_cm! - s.x_cm!) <= fw / 2 && Math.abs(it.y_cm! - s.y_cm!) <= fd / 2;
  });
  return host ? host.h_cm * M : 0;
}

// Curtains on every window, the same as the realistic photo asks for (backend/tools/render.py CURTAINS):
// a thin rod 15 cm above the window, and two panels from it to the floor, each 12 cm over the window edge
// and 30 cm over the wall, 8 cm in front of the wall, light linen. Strips at two depths make the folds; like the walls, they are
// seen only from inside, so the curtains of a hidden near wall hide with it.
const CURTAIN_IN = 0.12;
const CURTAIN_OUT = 0.3;
const CURTAIN_GAP = 0.08;
const CURTAIN_STRIP = 0.05;
const CURTAIN_ROD_ABOVE = 0.15;

function Curtains({ o, W, L, H }: { o: Opening; W: number; L: number; H: number }) {
  const len = o.wall === 'north' || o.wall === 'south' ? W : L;
  const a0 = o.offset_cm * M;
  const a1 = a0 + o.width_cm * M;
  const panels = [[a0 - CURTAIN_OUT, a0 + CURTAIN_IN], [a1 - CURTAIN_IN, a1 + CURTAIN_OUT]]
    .map(([s0, s1]) => [Math.max(0.02, s0), Math.min(len - 0.02, s1)])
    .filter(([s0, s1]) => s1 - s0 > 0.05);
  const top = Math.min(H - 0.04, SILL + Math.min(WINDOW_H, H - SILL - 0.1) + CURTAIN_ROD_ABOVE);
  const bottom = 0.02;
  const rodFrom = Math.max(0.02, a0 - CURTAIN_OUT - 0.05);
  const rodTo = Math.min(len - 0.02, a1 + CURTAIN_OUT + 0.05);
  const rod = onWall(o.wall, (rodFrom + rodTo) / 2, W, L, CURTAIN_GAP);
  return (
    <>
      <mesh position={[rod.x, top + 0.015, rod.z]} rotation={[0, rod.ry, Math.PI / 2]}>
        <cylinderGeometry args={[0.012, 0.012, rodTo - rodFrom, 12]} />
        <meshStandardMaterial color="#B8AE9C" metalness={0} roughness={0.5} />
      </mesh>
      {panels.flatMap(([s0, s1], k) => {
        const n = Math.max(2, Math.round((s1 - s0) / CURTAIN_STRIP));
        const w = (s1 - s0) / n;
        return Array.from({ length: n }, (_, j) => {
          const p = onWall(o.wall, s0 + w * (j + 0.5), W, L, CURTAIN_GAP + (j % 2 ? 0.015 : 0));
          return (
            <mesh key={`${k}-${j}`} position={[p.x, (top + bottom) / 2, p.z]} rotation={[0, p.ry, 0]} castShadow receiveShadow>
              <planeGeometry args={[w * 1.02, top - bottom]} />
              <meshStandardMaterial color={j % 2 ? '#E9E1D3' : '#DDD4C4'} roughness={1} side={FrontSide} />
            </mesh>
          );
        });
      })}
    </>
  );
}

/** Camera start: behind the wall opposite the photographed one, raised, looking at it (as in the photo). */
function startCamera(viewFrom: Wall | null | undefined, far: number): [number, number, number] {
  const d = far * 1.55;
  const side = far * 0.35;                 // a little to the side, so two walls show and the room has depth
  switch (viewFrom) {
    case 'north': return [side, far * 1.1, d];
    case 'south': return [-side, far * 1.1, -d];
    case 'west': return [d, far * 1.1, -side];
    case 'east': return [-d, far * 1.1, side];
    default: return [far * 1.5, far * 1.25, far * 1.6];
  }
}

function RealRoom3D({ room, kinds, viewFrom }: { room: Room; kinds?: Record<string, string | null>; viewFrom?: Wall | null }) {
  const t = useTranslations('design');
  const [inside, setInside] = useState(false);
  const photos = useWallPhotos(room);
  // inside: the realistic photos of this design, painted back onto the 3D (PhotoProjection.tsx)
  const { projectors, colours } = useProjectors(room, inside);
  const turn = useRef<((step: number) => void) | null>(null);
  const arrow = (side: 'left' | 'right') => ({
    position: 'absolute' as const, [side]: 12, top: '50%', transform: 'translateY(-50%)', zIndex: 2, width: 44, height: 44,
    border: 0, borderRadius: 999, cursor: 'pointer', display: 'grid', placeItems: 'center', background: 'rgba(0,0,0,0.55)', color: '#fff',
  });
  return (
    <>
      <RoomScene key={inside ? 'in' : 'out'} room={room} kinds={kinds} viewFrom={viewFrom} inside={inside} photos={photos}
        projectors={projectors} colours={colours} turn={turn} />
      {inside && (
        // turning a quarter left / right (physical sides, not start / end: the view turns that way in RTL too)
        <>
          <button type="button" aria-label={t('renderTurnLeft')} onClick={() => turn.current?.(-1)} style={arrow('left')}>
            <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </button>
          <button type="button" aria-label={t('renderTurnRight')} onClick={() => turn.current?.(1)} style={arrow('right')}>
            <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </button>
        </>
      )}
      <button type="button" onClick={() => setInside((v) => !v)}
        style={{ position: 'absolute', insetInlineEnd: 12, bottom: 12, zIndex: 2, border: 0, borderRadius: 999, cursor: 'pointer',
          padding: '8px 16px', fontSize: 14, fontWeight: 600, background: '#C9A45C', color: '#23291D' }}>
        {inside ? t('walkOutside') : t('walkInside')}
      </button>
      {inside && (
        <span style={{ position: 'absolute', left: '50%', top: 12, transform: 'translateX(-50%)', zIndex: 2, borderRadius: 999,
          padding: '4px 12px', fontSize: 13, background: 'rgba(0,0,0,0.55)', color: '#fff' }}>{t('walkHint')}</span>
      )}
    </>
  );
}

function RoomScene({ room, kinds, viewFrom, inside, photos, projectors, colours, turn }: {
  room: Room; kinds?: Record<string, string | null>; viewFrom?: Wall | null; inside: boolean;
  photos: Partial<Record<Wall, Texture>>; projectors: Projector[]; colours: RenderColours; turn: MutableRefObject<((step: number) => void) | null>;
}) {
  const roomGroup = useRef<Group>(null);
  // walking inside: only the furniture takes the realistic photos (walls are the user's own photos, so a piece
  // the image model drew a little off its spot never shows as a ghost on a wall or the floor)
  const furniture = useRef<Group>(null);
  const W = room.room.width_cm * M;
  const L = room.room.length_cm * M;
  const H = room.room.height_cm * M;
  const items = (room.items ?? []).filter((it) => it.x_cm != null && it.y_cm != null);
  const far = Math.max(W, L);
  const floor = useMemo(() => (inside ? oakFloor(W, L, colours.floor) : null), [inside, W, L, colours.floor]);
  // inside, the scene is not centred: the room's own corner is the origin, the camera stands in its middle
  // inside: the nearest free spot to the middle of the room (not inside the bed)
  const eye = useMemo(() => freeSpot(items, W, L), [items, W, L]);
  const camera = inside ? { fov: 75, position: eye, near: 0.05 } : { fov: 35, position: startCamera(viewFrom, far) };

  return (
    <Canvas shadows dpr={[1, 1.75]} camera={camera} style={{ position: 'absolute', inset: 0 }}>
      <color attach="background" args={['#2C3624']} />
      <hemisphereLight args={['#F4F2EC', '#3E4A32', 0.9]} />
      <directionalLight position={[4, 7, 3]} intensity={1.6} castShadow shadow-mapSize={[1024, 1024]} />
      <group ref={roomGroup} position={inside ? [0, 0, 0] : [-W / 2, 0, -L / 2]}>
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[W / 2, 0, L / 2]} receiveShadow>
          <planeGeometry args={[W, L]} />
          {floor && colours.floor
            // the renders' floor colour as it looks in them (their own light), like the photographed walls
            ? <meshBasicMaterial map={floor} toneMapped={false} />
            : floor ? <meshStandardMaterial map={floor} roughness={0.7} /> : <meshStandardMaterial color="#D9D2C2" />}
        </mesh>
        {inside && (
          // the ceiling, seen from below only
          <mesh rotation={[Math.PI / 2, 0, 0]} position={[W / 2, H, L / 2]}>
            <planeGeometry args={[W, L]} />
            <meshBasicMaterial color="#E4E1DA" side={FrontSide} toneMapped={false} />
          </mesh>
        )}
        {/* Screen 6 3D models (Basma): all four walls, seen only from inside, with the door and windows.
            A wall with its own photo already shows its real door and window, so only plain walls get drawn ones. */}
        {(['north', 'east', 'south', 'west'] as const).map((w) => <WallPlane key={w} wall={w} W={W} L={L} H={H} photo={photos[w]} tint={inside ? colours.wall : null} />)}
        {room.openings.filter((o) => !photos[o.wall]).map((o, i) => <OpeningPlane key={`o-${i}`} o={o} W={W} L={L} H={H} />)}
        {/* a wall with its own photo shows its own window as it is (its curtains too, if it has any) */}
        {room.openings.filter((o) => o.kind === 'window' && !photos[o.wall]).map((o, i) => <Curtains key={`c-${i}`} o={o} W={W} L={L} H={H} />)}
        <group ref={furniture}>
        {items.map((it, i) => (
          // rotation_deg is clockwise seen from above; three's y rotation is counter-clockwise from above.
          <group key={`${it.product_id}-${i}`} position={[it.x_cm! * M, standHeight(it, items), it.y_cm! * M]} rotation={[0, (-(it.rotation_deg ?? 0) * Math.PI) / 180, 0]}>
            <Fallback fallback={<Box it={it} />}>
              <Suspense fallback={<Box it={it} />}>
                <Model it={it} kind={kinds?.[it.product_id]} />
              </Suspense>
            </Fallback>
          </group>
        ))}
        </group>
      </group>
      <ContactShadows position={inside ? [W / 2, 0.001, L / 2] : [0, 0.001, 0]} scale={far * 2} blur={2.4} far={2.5} opacity={0.35} />
      {inside
        // standing in the middle: dragging turns the head (all the way round, a little up and down)
        ? <OrbitControls makeDefault enablePan={false} enableZoom={false} rotateSpeed={-0.35} target={lookAt(viewFrom, eye)}
            minPolarAngle={Math.PI * 0.3} maxPolarAngle={Math.PI * 0.7} />
        : <OrbitControls enablePan={false} minDistance={far * 0.8} maxDistance={far * 3.5} maxPolarAngle={Math.PI / 2.15} target={[0, 0.6, 0]} />}
      {inside && <PhotoProjection target={furniture} projectors={projectors} />}
      {inside && <Turner turn={turn} />}
    </Canvas>
  );
}

/** Inside: the arrows turn the head a quarter round (smoothly), keeping where it stands. */
function Turner({ turn }: { turn: MutableRefObject<((step: number) => void) | null> }) {
  const { camera, controls } = useThree();
  const left = useRef(0);                      // radians still to turn
  useEffect(() => {
    turn.current = (step) => { left.current += (-step * Math.PI) / 2; };   // right = clockwise from above
    return () => { turn.current = null; };
  }, [turn]);
  useFrame((_, dt) => {
    const c = controls as unknown as { target: Vector3; update: () => void } | null;
    if (!c || Math.abs(left.current) < 1e-4) return;
    const a = Math.sign(left.current) * Math.min(Math.abs(left.current), dt * 4);
    left.current -= a;
    const dir = c.target.clone().sub(camera.position).applyAxisAngle(new Vector3(0, 1, 0), a);
    c.target.copy(camera.position).add(dir);
    c.update();
  });
  return null;
}
