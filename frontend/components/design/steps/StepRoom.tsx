'use client';

import { useRef } from 'react';
import { useTranslations } from 'next-intl';
import type { StepProps } from '../DesignFlow';
import { ROOM_TYPES } from '../state';
import s from '../flow.module.css';

const SOON_STYLE = { opacity: 0.5, cursor: 'not-allowed' } as const;

const CAM = 'M3 8h3l2-3h8l2 3h3v11H3z M12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z';
const PLUS = 'M12 5v14 M5 12h14';

/** Step 1 · room type, tape-measure sizes, wall photos. */
export default function StepRoom({ st, set }: StepProps) {
  const t = useTranslations('design');
  const c = useTranslations('common');
  const file = useRef<HTMLInputElement>(null);
  const [w, l] = st.dims;
  const scale = 200 / Math.max(w || 1, l || 1);
  const wallNames = t.raw('wallNames') as string[];
  /** The room exists on the backend: there is no route to change its type or size. */
  const locked = st.backendRoom != null;

  // Photos are uploaded on Next (DesignFlow); here they only get a local preview, slot i = WALLS[i].
  const addPhotos = (files: FileList | null) => {
    if (!files) return;
    const room = 4 - st.photos.length;
    const picked = Array.from(files).filter((f) => f.type.startsWith('image/')).slice(0, room);
    set({
      photos: [...st.photos, ...picked.map((f) => URL.createObjectURL(f))],
      photoFiles: [...st.photoFiles, ...picked],
    });
  };

  const removePhoto = (i: number) => {
    if (st.photos[i].startsWith('blob:')) URL.revokeObjectURL(st.photos[i]);
    set({ photos: st.photos.filter((_, j) => j !== i), photoFiles: st.photoFiles.filter((_, j) => j !== i) });
  };

  return (
    <div className={s.split}>
      <div className={s.wide}>
        <div className={s.group}>
          <span className={s.label}>{t('roomType')}</span>
          <div className={s.chips}>
            {(t.raw('types') as string[]).map((label, i) => {
              const soon = ROOM_TYPES[i] == null;
              return (
                <button
                  key={label}
                  type="button"
                  className={s.chip}
                  aria-pressed={st.type === i}
                  disabled={soon || locked}
                  style={soon || (locked && st.type !== i) ? SOON_STYLE : undefined}
                  onClick={() => set({ type: i })}
                >
                  {label}{soon && <span className={s.small}> · {t('soon')}</span>}
                </button>
              );
            })}
          </div>
        </div>

        <div className={s.group}>
          <span className={s.label}>{t('dims')}</span>
          <div className={s.dims}>
            {(t.raw('dimLabels') as string[]).map((label, i) => (
              <label key={label} className={s.dim}>
                <span className={s.label}>{label}</span>
                <span className={s.dimRow}>
                  <input
                    className={s.dimInput}
                    type="number"
                    inputMode="numeric"
                    min={100}
                    max={2000}
                    readOnly={locked}
                    value={st.dims[i] || ''}
                    onChange={(e) => {
                      const d = [...st.dims] as [number, number, number];
                      d[i] = Number(e.target.value) || 0;
                      set({ dims: d });
                    }}
                  />
                  <span className={s.label}>{c('cm')}</span>
                </span>
              </label>
            ))}
          </div>
          <p className={s.note}>{locked ? t('typeLocked') : t('noGuess')}</p>
        </div>

        <div className={s.group}>
          <span className={s.label}>{t('photos')}</span>
          <input ref={file} type="file" accept="image/*" multiple hidden onChange={(e) => { addPhotos(e.target.files); e.target.value = ''; }} />
          <div className={s.walls}>
            {[0, 1, 2, 3].map((i) => {
              const src = st.photos[i];
              const wall = wallNames[i];
              // On the backend already: no route to delete a photo, and keeping it keeps walls in slot order.
              const uploaded = locked && st.photoFiles[i] === null;
              return i < st.photos.length ? (
                <div key={i} className={s.wallSlot} style={{ borderStyle: 'solid', borderColor: 'var(--secondary)' }}>
                  {src ? <img src={src} alt="" className={s.wallImg} /> : <span className={s.small}>{t('uploaded')}</span>}
                  <span className={s.wallTag}>{wall}</span>
                  {!uploaded && (
                    <button type="button" className={s.xBtn} aria-label={t('removePhoto', { wall })} onClick={() => removePhoto(i)}>×</button>
                  )}
                </div>
              ) : (
                <button key={i} type="button" className={s.wallSlot} style={{ background: 'transparent', font: 'inherit' }} onClick={() => file.current?.click()}>
                  <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={i === st.photos.length ? CAM : PLUS} /></svg>
                  <span>{t('wallAdd', { wall })}</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      <div className={`${s.side} ${s.card}`} style={{ alignItems: 'center' }}>
        <span className={s.label} style={{ alignSelf: 'stretch' }}>{t('planTitle')}</span>
        <div className={s.planBox}>
          <div className={s.plan} style={{ width: Math.round((w || 0) * scale), height: Math.round((l || 0) * scale) }}>
            <span className={s.planW}>{w} {c('cm')}</span>
            <span className={s.planL}>{l} {c('cm')}</span>
          </div>
        </div>
        <span className={s.small}>{t('area', { area: ((w * l) / 10000).toFixed(1) })}</span>
      </div>
    </div>
  );
}
