'use client';

/**
 * StandIns.tsx
 *
 * Owner: Basma (Person 2, Vision)
 * Purpose: Screen 6 3D: a piece with no real 3D model yet comes from the backend as a plain box with its store
 * photo on the front (product_to_3d.make_box). For the pieces people sit at most (a sofa or armchair, a table)
 * that box is drawn as a simple real shape instead: seat, back, arms and cushions; a top on legs. Same size
 * and place (the solver's numbers), in the product's own colour, taken from the box's photo.
 */

import { useMemo } from 'react';
import { Color, Mesh, type MeshStandardMaterial, type Object3D } from 'three';
import type { Item } from '@/lib/room';

const M = 0.01;   // cm -> m

/** The product's main colour: the middle of the box's front photo (the piece itself, not its background). */
function photoColour(scene: Object3D): Color {
  let found: Color | null = null;
  scene.traverse((o) => {
    const mesh = o as Mesh;
    if (found || !mesh.isMesh) return;
    const mat = (Array.isArray(mesh.material) ? mesh.material[0] : mesh.material) as MeshStandardMaterial;
    const img = mat?.map?.image as (CanvasImageSource & { width: number; height: number }) | undefined;
    if (img && img.width) {
      try {
        const cv = document.createElement('canvas');
        cv.width = 32; cv.height = 32;
        const g = cv.getContext('2d', { willReadFrequently: true });
        if (g) {
          // the middle third: where the piece is in a product photo
          g.drawImage(img, img.width / 3, img.height / 3, img.width / 3, img.height / 3, 0, 0, 32, 32);
          const d = g.getImageData(0, 0, 32, 32).data;
          const px: [number, number, number][] = [];
          for (let k = 0; k < d.length; k += 4) {
            const [r, gr, b] = [d[k], d[k + 1], d[k + 2]];
            if (r + gr + b < 720) px.push([r, gr, b]);          // skip the white studio background
          }
          if (px.length > 20) {
            const mid = (k: number) => px.map((p) => p[k]).sort((a, b) => a - b)[px.length >> 1] / 255;
            found = new Color().setRGB(mid(0), mid(1), mid(2), 'srgb');
          }
        }
      } catch { /* a photo the browser will not read: the material's own colour */ }
    }
    if (!found && mat?.color) found = mat.color.clone();
  });
  return found ?? new Color('#8C8478');
}

export function hasStandIn(it: Item): boolean {
  return it.category === 'sofa' || it.category === 'table';
}

/** The shape for a stand-in box, built in the item's own frame (front towards +z, as the solver's front +y). */
export function StandIn({ it, scene }: { it: Item; scene: Object3D }) {
  const colour = useMemo(() => photoColour(scene), [scene]);
  const legs = useMemo(() => colour.clone().multiplyScalar(0.35), [colour]);
  const w = it.w_cm * M, d = it.d_cm * M, h = Math.max(it.h_cm, 1) * M;
  const fabric = <meshStandardMaterial color={colour} roughness={0.95} metalness={0} />;
  const wood = <meshStandardMaterial color={legs} roughness={0.6} metalness={0} />;

  if (it.category === 'table') {
    const top = Math.min(0.05, h * 0.15);
    const leg = Math.min(0.05, Math.min(w, d) * 0.08);
    const lx = w / 2 - leg, lz = d / 2 - leg;
    return (
      <group>
        <mesh position={[0, h - top / 2, 0]} castShadow receiveShadow>
          <boxGeometry args={[w, top, d]} />
          <meshStandardMaterial color={colour} roughness={0.5} metalness={0} />
        </mesh>
        {[[-lx, -lz], [lx, -lz], [-lx, lz], [lx, lz]].map(([x, z], k) => (
          <mesh key={k} position={[x, (h - top) / 2, z]} castShadow>
            <boxGeometry args={[leg, h - top, leg]} />
            {wood}
          </mesh>
        ))}
      </group>
    );
  }

  // sofa or armchair: legs, a seat base, seat cushions, a back with cushions, two arms
  const legH = 0.08;
  const seatH = Math.min(0.45, h * 0.52);                 // top of the seat cushions
  const arm = Math.min(0.18, w * 0.12);
  const back = Math.min(0.22, d * 0.25);
  const innerW = w - 2 * arm;
  const seats = innerW > 1.6 ? 3 : innerW > 0.9 ? 2 : 1;
  const cw = innerW / seats;
  const baseTop = seatH - 0.12;
  return (
    <group>
      {[[-w / 2 + 0.06, -d / 2 + 0.06], [w / 2 - 0.06, -d / 2 + 0.06], [-w / 2 + 0.06, d / 2 - 0.06], [w / 2 - 0.06, d / 2 - 0.06]]
        .map(([x, z], k) => (
          <mesh key={k} position={[x, legH / 2, z]} castShadow>
            <cylinderGeometry args={[0.02, 0.015, legH, 10]} />
            {wood}
          </mesh>
        ))}
      {/* base under the cushions */}
      <mesh position={[0, legH + (baseTop - legH) / 2, 0]} castShadow receiveShadow>
        <boxGeometry args={[w, baseTop - legH, d]} />
        {fabric}
      </mesh>
      {/* seat cushions, a little gap between them */}
      {Array.from({ length: seats }, (_, k) => (
        <mesh key={`s${k}`} position={[-innerW / 2 + cw * (k + 0.5), baseTop + 0.06, back / 2]} castShadow receiveShadow>
          <boxGeometry args={[cw - 0.015, 0.12, d - back - 0.02]} />
          {fabric}
        </mesh>
      ))}
      {/* the back, and its cushions */}
      <mesh position={[0, legH + (h - legH) / 2, -d / 2 + back / 2]} castShadow receiveShadow>
        <boxGeometry args={[w, h - legH, back]} />
        {fabric}
      </mesh>
      {Array.from({ length: seats }, (_, k) => (
        <mesh key={`b${k}`} position={[-innerW / 2 + cw * (k + 0.5), seatH + (h - seatH) * 0.45, -d / 2 + back + 0.06]}
          rotation={[-0.12, 0, 0]} castShadow>
          <boxGeometry args={[cw - 0.03, (h - seatH) * 0.8, 0.12]} />
          {fabric}
        </mesh>
      ))}
      {/* arms */}
      {[-1, 1].map((side) => (
        <mesh key={`a${side}`} position={[side * (w / 2 - arm / 2), legH + (seatH + 0.15 - legH) / 2, 0]} castShadow receiveShadow>
          <boxGeometry args={[arm, seatH + 0.15 - legH, d]} />
          {fabric}
        </mesh>
      ))}
    </group>
  );
}
