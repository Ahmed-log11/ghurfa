'use client';

/**
 * StepOpeningsLive.tsx
 *
 * Owner: Basma (Person 2, Vision)
 * Purpose: Screen 2 for real rooms (mock rooms use StepOpenings).
 *  - Left: each wall photo. The user taps the wall's 4 corners (top-left, top-right, bottom-right,
 *    bottom-left) and can drag a dot to fix it; a magnifier shows the spot under the finger.
 *    Saved with PATCH /photos/{id}/corners. The render uses them to put furniture at its real
 *    size against the real wall, and the room scout uses them to put each door and window on
 *    the wall it is really on (the list on the right is reloaded).
 *  - Right: the doors, windows and AC the room scout found, which the user can fix, delete or
 *    add by hand. Saved with PATCH /openings on Continue (saveStep2 in DesignFlow).
 * Backend: backend/app/routes/photos.py. Units: cm for openings, pixels of the saved photo for corners.
 */

import { useEffect, useRef, useState, type PointerEvent } from 'react';
import { useTranslations } from 'next-intl';
import { errorText, getRoom, photoImageUrl, saveCorners } from '@/lib/api';
import type { Opening, OpeningKind, Photo, Wall } from '@/lib/room';
import type { StepProps } from '../DesignFlow';
import { WALLS } from '../state';
import s from '../flow.module.css';

const KINDS: OpeningKind[] = ['door', 'window', 'ac'];
const CORNER_KEYS = ['cornerTL', 'cornerTR', 'cornerBR', 'cornerBL'] as const;
const ZOOM = 3;          // magnifier zoom
const LOUPE = 120;       // magnifier size, px

type Pt = [number, number];

export default function StepOpeningsLive({ st, set, lang }: StepProps) {
  const t = useTranslations('design');
  const room = st.backendRoom!;
  const [error, setError] = useState<string | null>(null);

  // this loads the room again: the photo upload answer has no photo list, GET /rooms has it
  useEffect(() => {
    const ctrl = new AbortController();
    getRoom(room.id, ctrl.signal)
      .then((fresh) => set({ backendRoom: fresh, openingsDraft: st.openingsDraft ?? fresh.openings }))
      .catch((e) => { if (!(e instanceof DOMException)) setError(errorText(e, lang)); });
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [room.id]);

  const photos = room.photos;
  const [pick, setPick] = useState(0);
  const photo: Photo | undefined = photos[Math.min(pick, Math.max(photos.length - 1, 0))];
  const draft = st.openingsDraft ?? room.openings;

  // ---------- openings list ----------
  const setDraft = (list: Opening[]) => set({ openingsDraft: list });
  const edit = (i: number, patch: Partial<Opening>) => setDraft(draft.map((o, j) => (j === i ? { ...o, ...patch } : o)));
  const remove = (i: number) => setDraft(draft.filter((_, j) => j !== i));
  const add = () => setDraft([...draft, {
    kind: 'window', wall: photo?.wall ?? 'north', offset_cm: 0, width_cm: 100, confidence: 1, confirmed: true,
  }]);
  const wallLength = (w: Wall) => (w === 'north' || w === 'south' ? room.room.width_cm : room.room.length_cm);

  return (
    <div className={s.split}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {photos.length > 1 && (
          <div className={s.chips} role="tablist">
            {photos.map((p, i) => (
              <button key={p.id} type="button" role="tab" aria-selected={i === pick}
                className={i === pick ? s.chip : s.lightBtn} onClick={() => setPick(i)}>
                {(t.raw('wallNames') as string[])[WALLS.indexOf(p.wall)] ?? p.wall}{p.corners ? ' ✓' : ''}
              </button>
            ))}
          </div>
        )}
        {photo ? <CornerEditor key={photo.id} roomId={room.id} photo={photo} lang={lang}
          onSaved={() => {
            // the backend ran the room scout again with the corners: the list now has each door and
            // window on its real wall, so the screen takes the new list
            getRoom(room.id).then((fresh) => set({ backendRoom: fresh, openingsDraft: fresh.openings }))
              .catch((e) => setError(errorText(e, lang)));
          }} />
          : <p className={s.small}>{t('photoMissing')}</p>}
      </div>

      <div className={s.side} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <span className={s.label}>{t('openingsTitle')}</span>
        {draft.length === 0 && <p className={s.small}>{t('noOpenings')}</p>}
        {draft.map((o, i) => (
          <div key={i} className={s.opening}>
            <div className={s.rowBetween}>
              <select aria-label={t('openingKind')} value={o.kind} onChange={(e) => edit(i, { kind: e.target.value as OpeningKind })}>
                {KINDS.map((k) => <option key={k} value={k}>{t(k)}</option>)}
              </select>
              {!o.confirmed && <span className={s.small}>{t('detected', { pct: Math.round(o.confidence * 100) })}</span>}
              <button type="button" className={s.ghostBtn} onClick={() => remove(i)}>{t('openingDelete')}</button>
            </div>
            <div className={s.chips}>
              <label className={s.small}>{t('openingWall')}{' '}
                <select value={o.wall} onChange={(e) => edit(i, { wall: e.target.value as Wall })}>
                  {WALLS.map((w, k) => <option key={w} value={w}>{(t.raw('wallNames') as string[])[k]}</option>)}
                </select>
              </label>
              <label className={s.small}>{t('openingOffset')}{' '}
                <input className={s.dimInput} type="number" inputMode="numeric" min={0} max={wallLength(o.wall)}
                  value={o.offset_cm} onChange={(e) => edit(i, { offset_cm: Number(e.target.value) })} />
              </label>
              <label className={s.small}>{t('openingWidth')}{' '}
                <input className={s.dimInput} type="number" inputMode="numeric" min={1} max={wallLength(o.wall)}
                  value={o.width_cm} onChange={(e) => edit(i, { width_cm: Number(e.target.value) })} />
              </label>
            </div>
          </div>
        ))}
        <button type="button" className={s.addDashed} onClick={add}>{t('openingAdd')}</button>
        {error && <p className={s.small} role="alert" style={{ color: 'var(--twist)' }}>{error}</p>}
      </div>
    </div>
  );
}

// ---------- the corner editor ----------

function CornerEditor({ roomId, photo, lang, onSaved }: {
  roomId: string; photo: Photo; lang: 'ar' | 'en'; onSaved: (p: Photo) => void;
}) {
  const t = useTranslations('design');
  const [src, setSrc] = useState<string | null>(null);
  const [size, setSize] = useState<Pt | null>(null);              // saved photo size, px
  const [pts, setPts] = useState<Pt[]>((photo.corners as Pt[] | null | undefined) ?? []);
  const [saved, setSaved] = useState(Boolean(photo.corners));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [drag, setDrag] = useState<number | null>(null);
  const [loupe, setLoupe] = useState<Pt | null>(null);           // where the finger is, px of the photo
  const box = useRef<HTMLDivElement>(null);

  // this fetches the photo with the sign-in token and frees it when the editor closes
  useEffect(() => {
    const ctrl = new AbortController();
    let url: string | null = null;
    photoImageUrl(roomId, photo.id, ctrl.signal)
      .then((u) => { url = u; setSrc(u); })
      .catch((e) => { if (!(e instanceof DOMException)) setError(errorText(e, lang)); });
    return () => { ctrl.abort(); if (url) URL.revokeObjectURL(url); };
  }, [roomId, photo.id, lang]);

  // this turns a pointer position on screen into pixels of the saved photo
  const toPhoto = (e: PointerEvent): Pt | null => {
    const r = box.current?.getBoundingClientRect();
    if (!r || !size) return null;
    return [((e.clientX - r.left) / r.width) * size[0], ((e.clientY - r.top) / r.height) * size[1]];
  };

  const onDown = (e: PointerEvent) => {
    const p = toPhoto(e);
    if (!p || !size) return;
    // this grabs the nearest dot if the finger is on one, else adds the next corner
    const near = pts.findIndex((q) => Math.hypot(q[0] - p[0], q[1] - p[1]) < size[0] * 0.03);
    if (near >= 0) setDrag(near);
    else if (pts.length < 4) { setPts([...pts, p]); setDrag(pts.length); }
    else return;
    setSaved(false);
    setLoupe(p);
    (e.target as Element).setPointerCapture?.(e.pointerId);
  };
  const onMove = (e: PointerEvent) => {
    if (drag == null) return;
    const p = toPhoto(e);
    if (!p) return;
    setPts(pts.map((q, i) => (i === drag ? p : q)));
    setLoupe(p);
  };
  const onUp = () => { setDrag(null); setLoupe(null); };

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const rounded = pts.map(([x, y]) => [Math.round(x), Math.round(y)] as Pt);
      onSaved(await saveCorners(roomId, photo.id, rounded));
      setSaved(true);
    } catch (e) {
      setError(errorText(e, lang));
    } finally {
      setBusy(false);
    }
  };

  const r = size ? size[0] * 0.012 : 6;                           // dot radius in photo px
  const nextCorner = pts.length < 4 ? t(CORNER_KEYS[pts.length]) : null;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <span className={s.label}>{t('cornersTitle')}</span>
      <p className={s.small}>{nextCorner ? t('cornersNext', { corner: nextCorner }) : t('cornersDone')}</p>

      <div ref={box} style={{ position: 'relative', touchAction: 'none', userSelect: 'none', borderRadius: 12, overflow: 'hidden' }}>
        {src ? (
          <img src={src} alt={t('wallPhoto')} draggable={false} style={{ display: 'block', width: '100%', height: 'auto' }}
            onLoad={(e) => setSize([e.currentTarget.naturalWidth, e.currentTarget.naturalHeight])} />
        ) : (
          <div className={s.small} style={{ padding: 40, textAlign: 'center' }}>{error ? t('photoMissing') : t('photoLoading')}</div>
        )}
        {src && size && (
          <svg viewBox={`0 0 ${size[0]} ${size[1]}`} preserveAspectRatio="none"
            style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', cursor: pts.length < 4 ? 'crosshair' : 'default' }}
            onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}>
            {pts.length > 1 && (
              <polygon points={pts.map((p) => p.join(',')).join(' ')} fill={pts.length === 4 ? 'rgba(239,159,39,0.12)' : 'none'}
                stroke="#EF9F27" strokeWidth={r / 2} />
            )}
            {pts.map(([x, y], i) => (
              <g key={i}>
                <circle cx={x} cy={y} r={r} fill="#EF9F27" stroke="#fff" strokeWidth={r / 3} />
                <text x={x} y={y - r * 1.6} textAnchor="middle" fontSize={r * 2} fill="#fff" stroke="#000" strokeWidth={r / 6}>{i + 1}</text>
              </g>
            ))}
          </svg>
        )}
        {src && size && loupe && box.current && (() => {
          // this draws the magnifier: the photo around the finger, ZOOM times bigger
          const w = box.current.clientWidth, h = box.current.clientHeight;
          const px = (loupe[0] / size[0]) * w, py = (loupe[1] / size[1]) * h;
          return (
            <div aria-hidden style={{
              position: 'absolute', width: LOUPE, height: LOUPE, borderRadius: '50%', pointerEvents: 'none',
              left: Math.min(Math.max(px - LOUPE / 2, 0), w - LOUPE), top: Math.max(py - LOUPE * 1.4, 0),
              border: '3px solid #fff', boxShadow: '0 2px 8px rgba(0,0,0,0.35)',
              backgroundImage: `url(${src})`, backgroundRepeat: 'no-repeat',
              backgroundSize: `${w * ZOOM}px ${h * ZOOM}px`,
              backgroundPosition: `${LOUPE / 2 - px * ZOOM}px ${LOUPE / 2 - py * ZOOM}px`,
            }}>
              <div style={{ position: 'absolute', left: LOUPE / 2 - 1, top: LOUPE / 2 - 8, width: 2, height: 16, background: '#EF9F27' }} />
              <div style={{ position: 'absolute', left: LOUPE / 2 - 8, top: LOUPE / 2 - 1, width: 16, height: 2, background: '#EF9F27' }} />
            </div>
          );
        })()}
      </div>

      <div className={s.chips}>
        <button type="button" className={s.lightBtn} onClick={() => { setPts([]); setSaved(false); }} disabled={pts.length === 0 || busy}>
          {t('cornersReset')}
        </button>
        <button type="button" className={saved ? s.chip : s.lightBtn} onClick={save} disabled={pts.length !== 4 || busy || saved}
          aria-busy={busy}>
          {saved ? t('cornersSaved') : t('cornersSave')}
        </button>
      </div>
      {error && <p className={s.small} role="alert" style={{ color: 'var(--twist)' }}>{error}</p>}
    </div>
  );
}
