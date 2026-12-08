'use client';

/**
 * RenderTab.tsx
 *
 * Owner: Basma (Person 2, Vision)
 * Purpose: Screen 6, "Realistic photo" tab, for real rooms (mock rooms keep the sample picture).
 * A 360 view of the user's own room with the designed furniture in it: one realistic photo per wall the
 * user photographed (up to 4: north, east, south, west), and the user turns between them like standing
 * in the middle of the room (arrows, drag, keyboard). With fewer than 4 wall photos it shows the walls it has.
 * The photos are made by themselves when the tab opens with none yet, and again whenever the design
 * changes (an edit from the assistant, a swap), and only then: the photos, the 3D and the plan always
 * show the same design. There is no "new photo" button: a second photo of the same design would come out
 * a little different from the image model and no longer match the 3D (and each wall costs one call).
 * Only when making them failed does a "try again" button show.
 * It waits until the real 3D models (TRELLIS) are ready (modelsReady, from useProductModels), because
 * the render draws those models in their places; without them the image model guesses the layout.
 * Backend: POST /rooms/{id}/render?all_walls=true, GET /rooms/{id}, GET /rooms/{id}/renders/{render_id}/image.
 */

import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import { errorText, getRoom, makeRender, renderImageUrl } from '@/lib/api';
import type { StepProps } from '../DesignFlow';
import type { Item, Render, RenderResponse, Room, Wall } from '@/lib/room';
import s from '../flow.module.css';
import ProductSpots from './ProductSpots';

/** Turning right (clockwise, seen from above) goes north → east → south → west. */
const WALLS: Wall[] = ['north', 'east', 'south', 'west'];
const DRAG_PX = 50;    // a drag this long turns to the next wall

// A render runs for a minute or two and is paid for: it belongs to the room, not to this tab. Opening the
// 3D or the plan and coming back remounts this tab; it must join the render already running (and know
// which design was last sent), never start a second one.
const running = new Map<string, Promise<RenderResponse>>();      // room id -> the render in progress
const sentKey = new Map<string, string>();                         // room id -> the design last sent

/** The wall photos the renders are made from (the newest of each wall, with its corners): a new or
 *  changed wall photo needs new renders too, or that wall would have none (or an old one). */
function photosKey(room: Room): string {
  const newest = new Map<Wall, string>();
  for (const p of room.photos) newest.set(p.wall, `${p.id}:${(p.corners ?? []).flat().map(Math.round).join(',')}`);
  return WALLS.map((w) => `${w}=${newest.get(w) ?? ''}`).join(';');
}

/** The furniture as placed: changes when an edit adds, removes, swaps or moves a piece. */
function layoutKey(items: Item[] | undefined): string {
  return (items ?? [])
    .filter((it) => it.x_cm != null && it.y_cm != null)
    .map((it) => `${it.product_id}@${Math.round(it.x_cm!)},${Math.round(it.y_cm!)},${it.rotation_deg ?? 0}`)
    .join('|');
}

/** The newest render of each photographed wall, in turning order. */
function views(room: Room): { wall: Wall; render: Render }[] {
  const wallOf = new Map(room.photos.map((p) => [p.id, p.wall]));
  const newest = new Map<Wall, Render>();
  for (const r of room.renders ?? []) {
    const wall = wallOf.get(r.source_photo);
    if (wall) newest.set(wall, r);           // renders are oldest first: the last one wins
  }
  return WALLS.filter((w) => newest.has(w)).map((w) => ({ wall: w, render: newest.get(w)! }));
}

const chip = { background: 'rgba(0,0,0,0.55)', color: '#fff', padding: '4px 10px', borderRadius: 999 } as const;

export default function RenderTab({ st, set, lang, modelsReady = true, selected = null, onSelect, onItemAction }:
  StepProps & { modelsReady?: boolean; selected?: number | null; onSelect?: (index: number | null) => void;
    onItemAction?: (index: number, action: 'remove' | 'another') => void }) {
  const t = useTranslations('design');
  const room = st.backendRoom!;
  const shots = useMemo(() => views(room), [room]);
  const photoWalls = new Set(room.photos.map((p) => p.wall));
  const [at, setAt] = useState(0);
  const [srcs, setSrcs] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);     // the last try made no photo: offer "try again"
  const dragFrom = useRef<number | null>(null);
  const current = shots[Math.min(at, Math.max(shots.length - 1, 0))];

  // this loads every wall's image with the sign-in token (all of them, so turning is instant),
  // and frees the old ones when the set changes
  const ids = shots.map((v) => v.render.id).join(',');
  useEffect(() => {
    const ctrl = new AbortController();
    const made: string[] = [];
    Promise.all(shots.map((v) => renderImageUrl(room.id, v.render.id, ctrl.signal)
      .then((u) => { made.push(u); return [v.render.id, u] as const; })))
      .then((pairs) => setSrcs(Object.fromEntries(pairs)))
      .catch((e) => { if (!(e instanceof DOMException)) setError(errorText(e, lang)); });
    return () => { ctrl.abort(); made.forEach((u) => URL.revokeObjectURL(u)); };
  }, [room.id, ids, lang]); // eslint-disable-line react-hooks/exhaustive-deps

  // the layout and wall photos the renders show: existing renders are taken as showing the layout of now,
  // unless a photographed wall has none (a wall photo added after them): then all walls are made again
  const key = `${layoutKey(room.items)}#${photosKey(room)}`;
  const complete = shots.length > 0 && [...photoWalls].every((w) => shots.some((v) => v.wall === w));
  const rendered = useRef<string | null>(complete || sentKey.get(room.id) === key ? key : null);

  const make = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    setNote(null);
    setFailed(false);
    try {
      let job = running.get(room.id);
      if (!job) {                                             // every photographed wall, one image call
        job = makeRender(room.id, true).finally(() => running.delete(room.id));
        running.set(room.id, job);
      }
      const res = await job;
      if (res.render) {
        const fresh = await getRoom(room.id);                   // all the new photos, one per wall
        set({ backendRoom: { ...room, renders: fresh.renders ?? [] } });
      } else {
        setNote(res.message);   // kept in English: the backend's own reason (no photo, no furniture yet)
        setFailed(true);
      }
    } catch (e) {
      setError(errorText(e, lang));
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  // this renders by itself when the photos do not show the current layout (none yet, or an edit),
  // once the 3D models are ready; the ref stops a second start for the same layout
  // a render started before this tab was opened again: wait for it here too (spinner, then its photos)
  useEffect(() => {
    if (running.has(room.id) && !busy) void make();
  }, [room.id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!modelsReady || busy || rendered.current === key) return;
    rendered.current = key;
    sentKey.set(room.id, key);
    void make();
  }, [modelsReady, busy, key]); // eslint-disable-line react-hooks/exhaustive-deps

  const waiting = !modelsReady && rendered.current !== key;
  const turn = (step: number) => shots.length > 1 && setAt((i) => (i + step + shots.length) % shots.length);
  // the walls as named in step 1 (first to fourth wall): the photos are not taken by compass
  const wallName = (w: Wall) => (t.raw('wallNames') as string[])[WALLS.indexOf(w)] ?? w;

  return (
    <div
      style={{ position: 'relative', width: '100%', height: '100%', touchAction: 'pan-y', outline: 'none' }}
      tabIndex={0}
      aria-roledescription="360"
      onKeyDown={(e) => { if (e.key === 'ArrowRight') turn(1); if (e.key === 'ArrowLeft') turn(-1); }}
      onPointerDown={(e) => { dragFrom.current = e.clientX; }}
      onPointerUp={(e) => {
        if (dragFrom.current == null) return;
        const dx = e.clientX - dragFrom.current;
        dragFrom.current = null;
        if (Math.abs(dx) >= DRAG_PX) turn(dx < 0 ? 1 : -1);     // drag the room left = turn to the right
      }}
    >
      {shots.length ? (
        // all walls stacked; the one we face fades in, so turning feels like looking around
        shots.map((v, i) => srcs[v.render.id] && (
          <img key={v.render.id} src={srcs[v.render.id]} alt={`${t('renderAlt')}: ${wallName(v.wall)}`} draggable={false}
            className={s.photoImg}
            style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', opacity: v === current ? 1 : 0,
              transition: 'opacity 0.45s ease', pointerEvents: 'none' }} />
        ))
      ) : (
        <div className={s.centerFill} style={{ flexDirection: 'column', gap: 12, padding: 24, textAlign: 'center' }}>
          <p className={s.small} style={{ fontSize: 15 }}>{busy ? t('renderMaking') : waiting ? t('renderModels') : t('renderNone')}</p>
        </div>
      )}

      {/* a dot on each piece of the photo we face: its name and a link to the store */}
      {current && srcs[current.render.id] && <ProductSpots room={room} renderId={current.render.id}
        selected={selected} onSelect={onSelect} onItemAction={onItemAction} />}

      {/* turning: physical left / right (not start / end), so the arrows point the way the view turns;
          SVG chevrons, since the ‹ › characters are mirrored in RTL */}
      {shots.length > 1 && (
        <>
          <button type="button" className={s.miniBtn} onClick={() => turn(-1)} aria-label={t('renderTurnLeft')}
            style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', fontSize: 22, width: 44, height: 44, borderRadius: 999, display: 'grid', placeItems: 'center' }}><svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" /></svg></button>
          <button type="button" className={s.miniBtn} onClick={() => turn(1)} aria-label={t('renderTurnRight')}
            style={{ position: 'absolute', right: 12, top: '50%', transform: 'translateY(-50%)', fontSize: 22, width: 44, height: 44, borderRadius: 999, display: 'grid', placeItems: 'center' }}><svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" /></svg></button>
        </>
      )}

      {/* which way the user faces: the 4 directions, the photographed ones clickable; small, in the top corner */}
      {shots.length > 0 && (
        <div role="tablist" aria-label={t('renderTurnHint')}
          style={{ position: 'absolute', insetInlineEnd: 12, top: 12, display: 'flex', gap: 2, ...chip, padding: 3 }}>
          {WALLS.map((w) => {
            const i = shots.findIndex((v) => v.wall === w);
            const on = current?.wall === w;
            return (
              <button key={w} type="button" role="tab" aria-selected={on} disabled={i < 0} onClick={() => setAt(i)}
                style={{ border: 0, borderRadius: 999, padding: '3px 8px', cursor: i < 0 ? 'default' : 'pointer', fontSize: 12,
                  background: on ? '#F4F2EC' : 'transparent', color: on ? '#23291D' : i < 0 ? 'rgba(255,255,255,0.35)' : '#fff' }}>
                {wallName(w)}
              </button>
            );
          })}
        </div>
      )}

      <div style={{ position: 'absolute', insetInlineStart: 12, top: 12, display: 'flex', flexDirection: 'column', gap: 6, maxWidth: '70%' }}>
        {(busy || waiting) && shots.length > 0 && (
          <span className={s.small} role="status" style={chip}>{busy ? t('renderMaking') : t('renderModels')}</span>
        )}
        {failed && !busy && (
          <button type="button" className={s.goldBtn} onClick={() => { rendered.current = key; void make(); }}>
            {t('renderRetry')}
          </button>
        )}
        {shots.length > 0 && photoWalls.size < 4 && (
          <span className={s.small} style={chip}>{t('renderMoreWalls', { n: photoWalls.size })}</span>
        )}
        {note && <span className={s.small} role="status" style={chip}><bdi dir="ltr">{note}</bdi></span>}
        {error && <span className={s.small} role="alert" style={chip}>{error}</span>}
      </div>
      {shots.length > 1 && (
        <span className={s.small} style={{ position: 'absolute', left: '50%', bottom: 12, transform: 'translateX(-50%)', ...chip, opacity: 0.8 }}>{t('renderTurnHint')}</span>
      )}
    </div>
  );
}
