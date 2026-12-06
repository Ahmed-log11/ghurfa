'use client';

/**
 * RenderTab.tsx
 *
 * Owner: Basma (Person 2, Vision)
 * Purpose: Screen 6, "Realistic photo" tab, for real rooms (mock rooms keep the sample picture).
 * Shows the newest render of the user's own room with the designed furniture in it. The first
 * render starts by itself when the tab opens (it is what the user came to see); after that a new
 * one is made only when the user asks (button), because each one costs one image-model call and
 * takes up to a minute. Backend: POST /rooms/{id}/render, GET /rooms/{id}/renders/{render_id}/image.
 */

import { useEffect, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import { errorText, makeRender, renderImageUrl } from '@/lib/api';
import type { StepProps } from '../DesignFlow';
import s from '../flow.module.css';

export default function RenderTab({ st, set, lang }: StepProps) {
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

  const started = useRef(false);   // the automatic first render runs once, even if React mounts twice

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

  // this starts the first render by itself: no render yet means the user has not seen their room
  useEffect(() => {
    if (latest || started.current) return;
    started.current = true;
    void make();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%' }}>
      {src ? (
        <img src={src} alt={t('renderAlt')} className={s.photoImg} />
      ) : (
        <div className={s.centerFill} style={{ flexDirection: 'column', gap: 12, padding: 24, textAlign: 'center' }}>
          <p className={s.small} style={{ fontSize: 15 }}>{busy ? t('renderMaking') : t('renderNone')}</p>
        </div>
      )}
      <div style={{ position: 'absolute', insetInlineStart: 12, top: 12, display: 'flex', flexDirection: 'column', gap: 6, maxWidth: '70%' }}>
        <button type="button" className={s.goldBtn} onClick={make} disabled={busy} aria-busy={busy}>
          {busy ? t('renderMaking') : latest ? t('renderAgain') : t('renderMake')}
        </button>
        {latest && !latest.verified && <span className={s.small} style={{ background: 'rgba(0,0,0,0.55)', color: '#fff', padding: '4px 8px', borderRadius: 8 }}>{t('renderUnchecked')}</span>}
        {note && <span className={s.small} role="status" style={{ background: 'rgba(0,0,0,0.55)', color: '#fff', padding: '4px 8px', borderRadius: 8 }}><bdi dir="ltr">{note}</bdi></span>}
        {error && <span className={s.small} role="alert" style={{ background: 'rgba(0,0,0,0.55)', color: '#fff', padding: '4px 8px', borderRadius: 8 }}>{error}</span>}
      </div>
    </div>
  );
}
