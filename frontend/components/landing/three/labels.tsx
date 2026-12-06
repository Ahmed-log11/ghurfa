'use client';

import { useMemo } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import { Vector3 } from 'three';
import { PRODUCTS } from '../content';

/** t from useTranslations('landing') */
type T = (key: string) => string;
import { seg, T, window01 } from '../timeline';
import { ROOM, sceneProgress } from './helpers';

// Labels pinned to points in the room (dimensions, detections, checks, price tags).
// They are plain HTML in one layer over the canvas; LabelProjector moves them every frame.
// (One HTML layer instead of a React root per label: lighter on phones, no dev warnings.)

export type LabelDef = {
  id: string;
  /** World position in metres */
  at: [number, number, number];
  fade: (p: number) => number;
  kind: 'label' | 'tag';
  text?: string;
  name?: string;
  price?: string;
};

const cm = (x: number, y: number, z: number): [number, number, number] => [
  -ROOM.w / 2 + x / 100,
  y / 100,
  -ROOM.d / 2 + z / 100,
];

const TAG_AT: Record<string, [number, number, number]> = {
  bed: [210, 95, 120],
  wardrobe: [30, 228, 295],
  armchair: [346, 112, 300],
  nightstand: [315, 72, 22],
  rug: [215, 8, 300],
  pendant: [210, 178, 190],
  plant: [398, 150, 190],
};

export function buildLabels(t: T): LabelDef[] {
  const dims = (p: number) => window01(p, T.dims[0], T.dims[1], T.dimsOut[0], T.dimsOut[1]);
  const detect = (p: number) => window01(p, T.detect[0], T.detect[1], T.detectOut[0], T.detectOut[1]);
  const clear = (p: number) => window01(p, T.clearance[0], T.clearance[1], T.clearanceOut[0], T.clearanceOut[1]);

  const labels: LabelDef[] = [
    { id: 'dim-w', at: cm(210, 2, 412), fade: dims, kind: 'label', text: t('dims.w') },
    { id: 'dim-d', at: cm(452, 2, 190), fade: dims, kind: 'label', text: t('dims.d') },
    { id: 'dim-h', at: cm(446, 135, -6), fade: dims, kind: 'label', text: t('dims.h') },
    { id: 'det-window', at: cm(4, 222, 130), fade: detect, kind: 'label', text: t('detect.window') },
    { id: 'det-door', at: cm(376, 226, 4), fade: detect, kind: 'label', text: t('detect.door') },
    { id: 'det-ac', at: cm(65, 262, 10), fade: detect, kind: 'label', text: t('detect.ac') },
    { id: 'chk-walk', at: cm(280, 3, 240), fade: clear, kind: 'label', text: t('checks.walk') },
    { id: 'chk-wardrobe', at: cm(106, 3, 300), fade: clear, kind: 'label', text: t('checks.wardrobe') },
    { id: 'chk-door', at: cm(372, 3, 62), fade: clear, kind: 'label', text: t('checks.door') },
  ];

  PRODUCTS.forEach((item, i) => {
    const [x, y, z] = TAG_AT[item.id];
    const a = T.tags[0] + i * 0.008;
    labels.push({
      id: `tag-${item.id}`,
      at: cm(x, y, z),
      fade: (p) => seg(p, a, a + 0.03),
      kind: 'tag',
      name: t(`products.${item.id}`),
      price: `${item.price.toLocaleString('en-US')} ${t('sar')}`,
    });
  });
  return labels;
}

/** Element registry shared by the HTML layer (writes) and the projector (reads). */
export const labelEls = new Map<string, HTMLDivElement>();

/** Inside the Canvas: projects each label's 3D point to the screen and fades it. */
export function LabelProjector({ labels }: { labels: LabelDef[] }) {
  const { camera, size } = useThree();
  const v = useMemo(() => new Vector3(), []);
  useFrame(() => {
    const p = sceneProgress();
    for (const l of labels) {
      const el = labelEls.get(l.id);
      if (!el) continue;
      const o = l.fade(p);
      if (o < 0.01) {
        el.style.visibility = 'hidden';
        continue;
      }
      v.set(l.at[0], l.at[1], l.at[2]).project(camera);
      const x = ((v.x + 1) / 2) * size.width;
      const y = ((1 - v.y) / 2) * size.height + (1 - o) * 8;
      el.style.visibility = v.z > 1 ? 'hidden' : 'visible';
      el.style.opacity = String(o);
      el.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) translate(-50%, -50%)`;
    }
  });
  return null;
}

/** Outside the Canvas: the HTML for every label, positioned by LabelProjector. */
export function LabelLayer({ labels }: { labels: LabelDef[] }) {
  return (
    <div style={{ position: 'absolute', inset: 0, pointerEvents: 'none', overflow: 'hidden' }} aria-hidden="true">
      {labels.map((l) => (
        <div
          key={l.id}
          ref={(el) => { if (el) labelEls.set(l.id, el); else labelEls.delete(l.id); }}
          className={l.kind === 'tag' ? 'r3f-tag' : 'r3f-label'}
          style={{ position: 'absolute', left: 0, top: 0, visibility: 'hidden', willChange: 'transform, opacity' }}
        >
          {l.kind === 'tag' ? (
            <>
              <span className="r3f-tag-name">{l.name}</span>
              <span className="r3f-tag-price">{l.price}</span>
            </>
          ) : (
            l.text
          )}
        </div>
      ))}
    </div>
  );
}
