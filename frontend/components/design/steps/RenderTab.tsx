'use client';

/**
 * RenderTab.tsx
 *
 * Owner: Basma (Person 2, Vision)
 * Purpose: Screen 6, "Realistic photo" tab, for real rooms (mock rooms keep the sample picture).
 * Shows the newest render of the user's own room with the designed furniture in it.
 * A render starts by itself when the tab opens with no render yet, and again whenever the furniture
 * changes (an edit from the assistant), so the photo always shows the current design. Otherwise a new
 * one is made only when the user asks (button): each one costs one image-model call.
 * It waits until the real 3D models (TRELLIS) are ready (modelsReady, from useProductModels), because
 * the render draws those models in their places; without them the image model guesses the layout.
 * Backend: POST /rooms/{id}/render, GET /rooms/{id}/renders/{render_id}/image.
 */

import { useEffect, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import { errorText, makeRender, renderImageUrl } from '@/lib/api';
import type { StepProps } from '../DesignFlow';
import type { Item } from '@/lib/room';
import s from '../flow.module.css';

/** The furniture as placed: changes when an edit adds, removes, swaps or moves a piece. */
function layoutKey(items: Item[] | undefined): string {
  return (items ?? [])
    .filter((it) => it.x_cm != null && it.y_cm != null)
    .map((it) => `${it.product_id}@${Math.round(it.x_cm!)},${Math.round(it.y_cm!)},${it.rotation_deg ?? 0}`)
    .join('|');
}

export default function RenderTab({ st, set, lang, modelsReady = true }: StepProps & { modelsReady?: boolean }) {
  const t = useTranslations('design');
  const room = st.backendRoom!;
  const latest = room.renders?.[room.renders.length - 1] ?? null;
  const [src, setSrc] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // this loads the newest render's image with the sign-in token, and frees it when it changes
  useEffect(() => {
    if (!latest) { setSrc(null); return; }
    const ctrl = new AbortController();
    let url: string | null = null;
    renderImageUrl(room.id, latest.id, ctrl.signal)
      .then((u) => { url = u; setSrc(u); })
      .catch((e) => { if (!(e instanceof DOMException)) setError(errorText(e, lang)); });
    return () => { ctrl.abort(); if (url) URL.revokeObjectURL(url); };
  }, [room.id, latest?.id, lang]); // eslint-disable-line react-hooks/exhaustive-deps

  // the layout the newest render shows: an existing render is taken as showing the layout of now
  const key = layoutKey(room.items);
  const rendered = useRef<string | null>(latest ? key : null);

  const make = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      const res = await makeRender(room.id);
      if (res.render) set({ backendRoom: { ...room, renders: [...(room.renders ?? []), res.render] } });
      else setNote(res.message);   // kept in English: the backend's own reason (no photo, no furniture yet)
    } catch (e) {
      setError(errorText(e, lang));
    } finally {
      setBusy(false);
    }
  };

  // this renders by itself when the shown photo is not the current layout (no render yet, or an edit),
  // once the 3D models are ready; the ref stops a second start for the same layout
  useEffect(() => {
    if (!modelsReady || busy || rendered.current === key) return;
    rendered.current = key;
    void make();
  }, [modelsReady, busy, key]); // eslint-disable-line react-hooks/exhaustive-deps

  const waiting = !modelsReady && rendered.current !== key;

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%' }}>
      {src ? (
        <img src={src} alt={t('renderAlt')} className={s.photoImg} />
      ) : (
        <div className={s.centerFill} style={{ flexDirection: 'column', gap: 12, padding: 24, textAlign: 'center' }}>
          <p className={s.small} style={{ fontSize: 15 }}>{busy ? t('renderMaking') : waiting ? t('renderModels') : t('renderNone')}</p>
        </div>
      )}
      <div style={{ position: 'absolute', insetInlineStart: 12, top: 12, display: 'flex', flexDirection: 'column', gap: 6, maxWidth: '70%' }}>
        <button type="button" className={s.goldBtn} onClick={() => { rendered.current = key; void make(); }}
          disabled={busy || waiting} aria-busy={busy || waiting}>
          {busy ? t('renderMaking') : waiting ? t('renderModels') : latest ? t('renderAgain') : t('renderMake')}
        </button>
        {latest && !latest.verified && <span className={s.small} style={{ background: 'rgba(0,0,0,0.55)', color: '#fff', padding: '4px 8px', borderRadius: 8 }}>{t('renderUnchecked')}</span>}
        {note && <span className={s.small} role="status" style={{ background: 'rgba(0,0,0,0.55)', color: '#fff', padding: '4px 8px', borderRadius: 8 }}><bdi dir="ltr">{note}</bdi></span>}
        {error && <span className={s.small} role="alert" style={{ background: 'rgba(0,0,0,0.55)', color: '#fff', padding: '4px 8px', borderRadius: 8 }}>{error}</span>}
      </div>
    </div>
  );
}
