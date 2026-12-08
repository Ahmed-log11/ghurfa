'use client';

/**
 * ProductSpots.tsx
 *
 * Owner: Basma (Person 2, Vision)
 * Purpose: Screen 6, "Realistic photo" tab: a small dot on each piece in the photo; tapping it shows the
 * product's name and a link to its page at the store (like the shopping list). The dot's place comes from
 * the camera the photo was made from (GET /renders/{id}/camera) and the piece's place in the room, so it
 * sits on the piece; a photo of an older design gets no dots. The photo is shown with object-fit: cover,
 * so the same crop is worked out here.
 * The open dot is shared with the pieces list (StepResult): picking a piece there lights its dot here, and
 * the reverse. The popup also has Swap / Remove for exactly that piece, saved right away (POST /items/{index}).
 * Backend: GET /rooms/{id}/renders/{render_id}/camera, GET /rooms/{id}/shopping.
 */

import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import { getRenderCamera, getShopping, type RenderCamera } from '@/lib/api';
import type { Item, Room } from '@/lib/room';
import s from '../flow.module.css';

type Product = { name: string; url: string };
/** index: the piece's place in room.items, the same index the pieces list uses */
type Spot = { index: number; category: string; u: number; v: number; product: Product };

// Table lamps and small decor stand on a nightstand / desk / table (as in the 3D and the solver).
const TABLETOP_MAX_H: Record<string, number> = { lighting: 100, decor: 60 };
const SURFACES = new Set(['nightstand', 'desk', 'tv_unit', 'table']);

function standCm(it: Item, items: Item[]): number {
  const max = TABLETOP_MAX_H[it.category];
  if (max == null || it.h_cm > max) return 0;
  const host = items.find((h) => h !== it && SURFACES.has(h.category)
    && Math.abs(h.x_cm! - it.x_cm!) <= Math.max(h.w_cm, h.d_cm) / 2 && Math.abs(h.y_cm! - it.y_cm!) <= Math.max(h.w_cm, h.d_cm) / 2);
  return host ? host.h_cm : 0;
}

/** Where each piece's middle lands in the photo (0 to 1 across and down), for the pieces it shows. */
function spots(cam: RenderCamera, room: Room, products: Map<string, Product>): Spot[] {
  const items = (room.items ?? []).filter((it) => it.x_cm != null && it.y_cm != null);
  const out: Spot[] = [];
  (room.items ?? []).forEach((it, k) => {
    if (it.x_cm == null || it.y_cm == null) return;
    const product = products.get(it.product_id);
    if (!product?.url || it.category === 'rug') return;        // a rug's middle is under the bed
    if (cam.hidden?.includes(k)) return;                        // left out of this photo (beside the photographer)
    const P = [it.x_cm!, it.y_cm!, standCm(it, items) + it.h_cm / 2];
    const X = [0, 1, 2].map((r) => cam.R[r][0] * P[0] + cam.R[r][1] * P[1] + cam.R[r][2] * P[2] + cam.T[r]);
    if (X[2] < 40) return;                                      // behind or right at the camera
    const u = (cam.cx + (cam.f * X[0]) / X[2]) / cam.width;
    const v = (cam.cy + (cam.f * X[1]) / X[2]) / cam.height;
    if (u < 0.03 || u > 0.97 || v < 0.05 || v > 0.95) return;
    out.push({ index: k, category: it.category, u, v, product });
  });
  return out;
}

const popBtn: React.CSSProperties = {
  flex: 1, border: '1px solid #C9BFA8', borderRadius: 999, background: 'transparent', color: '#23291D',
  padding: '4px 10px', fontSize: 12, cursor: 'pointer', fontFamily: 'inherit',
};

/** The photo's own size and the box it is shown in: object-fit cover crops it to fill the box. */
function useBox(ref: React.RefObject<HTMLDivElement | null>) {
  const [box, setBox] = useState({ w: 0, h: 0 });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setBox({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, [ref]);
  return box;
}

type Props = {
  room: Room;
  renderId: string;
  /** the piece picked in the pieces list or on its dot (index in room.items); its dot is lit and open */
  selected?: number | null;
  onSelect?: (index: number | null) => void;
  /** Remove / Swap on exactly this piece, saved right away (the click is the confirmation); none while busy */
  onItemAction?: (index: number, action: 'remove' | 'another') => void;
};

export default function ProductSpots({ room, renderId, selected = null, onSelect, onItemAction }: Props) {
  const t = useTranslations('design');
  const ref = useRef<HTMLDivElement>(null);
  const box = useBox(ref);
  const [cam, setCam] = useState<RenderCamera | null>(null);
  const [products, setProducts] = useState<Map<string, Product>>(new Map());
  // with onSelect the open dot is the shared selection (so the list lights up too); else its own
  const [ownOpen, setOwnOpen] = useState<number | null>(null);
  const open = onSelect ? selected : ownOpen;
  const setOpen = onSelect ?? setOwnOpen;

  useEffect(() => {
    const ctrl = new AbortController();
    getShopping(room.id, ctrl.signal)
      .then((list) => setProducts(new Map([...list.stores.flatMap((g) => g.lines), ...list.owned]
        .map((l) => [l.product_id, { name: l.name, url: l.url }]))))
      .catch(() => {});                                         // no links: no dots
    return () => ctrl.abort();
  }, [room.id, (room.items ?? []).map((i) => i.product_id).join(',')]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const ctrl = new AbortController();
    setCam(null);
    setOwnOpen(null);   // a shared selection stays when the view turns to another wall
    getRenderCamera(room.id, renderId, ctrl.signal).then(setCam).catch(() => {});
    return () => ctrl.abort();
  }, [room.id, renderId]);

  // a photo of an older design: its pieces stood elsewhere, so no dots
  const placed = (room.items ?? []).filter((i) => i.x_cm != null && i.y_cm != null);
  const current = !!cam && (!cam.layout || (cam.layout.length === placed.length && cam.layout.every(([pid, x, y], k) =>
    placed[k].product_id === pid && Math.abs(placed[k].x_cm! - x) < 1 && Math.abs(placed[k].y_cm! - y) < 1)));
  const list = cam && current ? spots(cam, room, products) : [];
  // object-fit: cover: the photo is scaled to fill the box and its middle is kept
  const scale = cam ? Math.max(box.w / cam.width, box.h / cam.height) : 1;
  const ox = cam ? (box.w - cam.width * scale) / 2 : 0;
  const oy = cam ? (box.h - cam.height * scale) / 2 : 0;

  return (
    <div ref={ref} style={{ position: 'absolute', inset: 0, pointerEvents: 'none' }}>
      {list.map((sp) => {
        const x = ox + sp.u * cam!.width * scale;
        const y = oy + sp.v * cam!.height * scale;
        if (x < 8 || y < 8 || x > box.w - 8 || y > box.h - 8) return null;   // cropped off by the cover fit
        const on = open === sp.index;
        // the popup opens upward on the photo's lower half, so it is not cut off at the bottom
        const up = y > box.h * 0.55;
        return (
          <div key={sp.index} style={{ position: 'absolute', left: x, top: y, transform: 'translate(-50%, -50%)', pointerEvents: 'auto', zIndex: on ? 3 : 2 }}
            onPointerDown={(e) => e.stopPropagation()} onPointerUp={(e) => e.stopPropagation()}>
            {/* a small dot that hides little of the piece, inside a bigger see-through button that is easy to tap */}
            <button type="button" aria-label={sp.product.name} aria-expanded={on} onClick={() => setOpen(on ? null : sp.index)}
              style={{ width: 32, height: 32, display: 'grid', placeItems: 'center', border: 0, background: 'transparent', cursor: 'pointer', padding: 0 }}>
              <span aria-hidden="true" style={{ width: on ? 14 : 12, height: on ? 14 : 12, borderRadius: 999, border: '1.5px solid #fff',
                background: on ? '#C9A45C' : 'rgba(255,255,255,0.45)', transition: 'all 0.2s ease',
                boxShadow: on ? '0 0 0 5px rgba(201,164,92,0.45), 0 1px 4px rgba(0,0,0,0.4)' : '0 1px 4px rgba(0,0,0,0.4)' }} />
            </button>
            {on && (
              <div style={{ position: 'absolute', [up ? 'bottom' : 'top']: 28, left: '50%', transform: 'translateX(-50%)', background: '#F4F2EC', color: '#23291D',
                borderRadius: 12, padding: '8px 12px', boxShadow: '0 4px 16px rgba(0,0,0,0.3)', minWidth: 170, maxWidth: 240,
                display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13 }}>
                <span style={{ fontWeight: 600 }}><bdi>{sp.product.name}</bdi></span>
                <a href={sp.product.url} target="_blank" rel="noopener noreferrer" className={s.storeLink}
                  style={{ color: '#8A6A2E', fontWeight: 600 }}>{t('atStore')}</a>
                {onSelect && (
                  <div style={{ display: 'flex', gap: 6 }}>
                    <button type="button" disabled={!onItemAction} onClick={() => onItemAction?.(sp.index, 'another')} style={popBtn}>{t('swap')}</button>
                    <button type="button" disabled={!onItemAction} onClick={() => onItemAction?.(sp.index, 'remove')} style={popBtn}>{t('remove')}</button>
                  </div>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
