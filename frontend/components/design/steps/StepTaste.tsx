'use client';

import { useEffect, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import { errorText, getTaste, savePalette, uploadInspiration } from '@/lib/api';
import type { StyleTag } from '@/lib/room';
import type { StepProps } from '../DesignFlow';
import { MAX_INSPIRATION, PALETTES, savedPaletteIndex } from '../state';
import s from '../flow.module.css';

const PIN = /^https?:\/\/([a-z]{2,3}\.)?(pinterest\.[a-z.]+|pin\.it)\//i;

// No backend route for Pinterest links yet: the row is hidden; its code and message keys stay for later.
const SHOW_PIN_LINKS = false;

/**
 * Step 4 · palette + inspiration images (taste is Ahmed's area). Images are data only.
 * Real rooms: the palette is saved when picked (POST /taste/palette), images are uploaded when
 * added (POST /taste/inspiration), and the side card shows the backend's Style DNA.
 * Mock rooms (no backendRoom) keep the local-only behaviour.
 */
export default function StepTaste({ st, set, lang }: StepProps) {
  const t = useTranslations('design');
  const file = useRef<HTMLInputElement>(null);
  const [link, setLink] = useState('');
  const [msg, setMsg] = useState<string | null>(null);

  const room = st.backendRoom;
  const [loading, setLoading] = useState(room != null);
  /** palette being saved (shown as chosen meanwhile) */
  const [savingPal, setSavingPal] = useState<number | null>(null);
  /** previews of the images the backend is reading now */
  const [reading, setReading] = useState<string[]>([]);
  const [err, setErr] = useState<string | null>(null);
  /** one taste call at a time: a palette saved while images are read could come back out of order */
  const locked = loading || st.tasteBusy;

  // Reload, or coming back to this step: the saved Style DNA, and which palette it holds.
  useEffect(() => {
    if (!room || st.tasteBusy) { setLoading(false); return; }
    const ctrl = new AbortController();
    getTaste(room.id, ctrl.signal)
      .then((dna) => set({ styleDna: dna, paletteSaved: savedPaletteIndex(dna) }))
      .catch((e) => { if (!ctrl.signal.aborted) setErr(errorText(e, lang)); })
      .finally(() => { if (!ctrl.signal.aborted) setLoading(false); });
    return () => ctrl.abort();
  }, [room?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const addLink = () => {
    const v = link.trim();
    if (!PIN.test(v)) { setMsg(t('pinBad')); return; }
    // TODO(Ahmed): send the link to the taste tool once a route exists.
    set({ pinLinks: [...st.pinLinks, v] });
    setLink('');
    setMsg(t('pinAdded'));
  };

  const pickPalette = async (i: number) => {
    if (!room) { set({ palette: i }); return; }
    if (locked || i === st.paletteSaved) return;
    setErr(null);
    setSavingPal(i);
    set({ tasteBusy: true });
    try {
      const dna = await savePalette(room.id, PALETTES[i]);
      set({ palette: i, paletteSaved: i, styleDna: dna, tasteBusy: false });
    } catch (e) {
      set({ tasteBusy: false });
      setErr(errorText(e, lang));
    } finally {
      setSavingPal(null);
    }
  };

  const addFiles = async (files: FileList | null) => {
    if (!files) return;
    const images = Array.from(files).filter((f) => f.type.startsWith('image/'));
    if (!room) {
      const urls = images.map((f) => URL.createObjectURL(f));
      set({ inspiration: [...st.inspiration, ...urls].slice(0, 12) });
      return;
    }
    if (locked) return;
    const picked = images.slice(0, Math.max(MAX_INSPIRATION - st.inspiration.length, 0));
    setErr(picked.length < images.length ? t('inspMax') : null);
    if (picked.length === 0) return;
    const urls = picked.map((f) => URL.createObjectURL(f));
    setReading(urls);
    set({ tasteBusy: true });
    try {
      const res = await uploadInspiration(room.id, picked);
      set({ inspiration: [...st.inspiration, ...urls], styleDna: res.style_dna, tasteBusy: false });
    } catch (e) {
      urls.forEach((u) => URL.revokeObjectURL(u)); // nothing was saved: drop the previews
      set({ tasteBusy: false });
      setErr(errorText(e, lang));
    } finally {
      setReading([]);
    }
  };

  const chosen = room ? (savingPal ?? st.paletteSaved) : st.palette;
  const canAdd = !room || st.inspiration.length + reading.length < MAX_INSPIRATION;
  // st.tasteBusy without a palette save = images still being read (also after leaving and coming back)
  const readingNow = reading.length > 0 || (room != null && st.tasteBusy && savingPal == null);

  // Side card, real rooms: top styles, up to 4 materials, the palette.
  const dna = st.styleDna;
  const topStyles = dna
    ? (Object.entries(dna.styles) as [StyleTag, number][]).filter(([, w]) => w > 0).sort((a, b) => b[1] - a[1]).slice(0, 3)
    : [];
  const materials = dna ? dna.materials.slice(0, 4) : [];
  const dnaEmpty = !dna || (topStyles.length === 0 && materials.length === 0 && dna.palette.length === 0);

  return (
    <div className={s.split}>
      <div className={s.wide}>
        <div className={s.group}>
          <span className={s.label}>{t('palTitle')}</span>
          <div className={s.palettes}>
            {(t.raw('palettes') as string[]).map((name, i) => (
              <button
                key={name}
                type="button"
                className={s.palette}
                aria-pressed={chosen === i}
                aria-busy={savingPal === i}
                disabled={room != null && locked}
                onClick={() => pickPalette(i)}
              >
                <span className={s.swatches}>{PALETTES[i].map((c) => <span key={c} style={{ background: c }} />)}</span>
                <span style={{ fontSize: 14 }}>{name}</span>
              </button>
            ))}
          </div>
        </div>

        <div className={s.group}>
          <span className={s.label}>{t('inspTitle')}</span>
          {SHOW_PIN_LINKS && (
            <form className={s.pinRow} onSubmit={(e) => { e.preventDefault(); addLink(); }}>
              <label htmlFor="pin" className={s.srOnly}>{t('pinPh')}</label>
              <input id="pin" className={s.textInput} dir="ltr" value={link} onChange={(e) => { setLink(e.target.value); setMsg(null); }} placeholder={t('pinPh')} />
              <button type="submit" className={s.lightBtn}>{t('add')}</button>
            </form>
          )}
          {msg && <p className={s.note} role="status">{msg}</p>}
          <input ref={file} type="file" accept="image/*" multiple hidden onChange={(e) => { addFiles(e.target.files); e.target.value = ''; }} />
          <div className={s.insp} aria-busy={readingNow}>
            {st.inspiration.map((src, i) => (
              <div key={src + i} className={s.inspItem}>
                <img src={src} alt={t('inspAlt')} className={s.wallImg} />
                {/* Uploaded images stay: there is no route to delete one (like the wall photos on step 1). */}
                {!room && (
                  <button type="button" className={s.xBtn} aria-label={t('remove')} onClick={() => set({ inspiration: st.inspiration.filter((_, j) => j !== i) })}>×</button>
                )}
              </div>
            ))}
            {reading.map((src) => (
              <div key={src} className={s.inspItem} style={{ opacity: 0.45 }}>
                <img src={src} alt={t('inspAlt')} className={s.wallImg} />
              </div>
            ))}
            {canAdd && (
              <button
                type="button"
                className={s.wallSlot}
                style={{ height: 128, background: 'transparent', font: 'inherit', ...(room && locked ? { opacity: 0.5, cursor: 'wait' } : null) }}
                disabled={room != null && locked}
                onClick={() => file.current?.click()}
              >
                + {t('upload')}
              </button>
            )}
          </div>
          {readingNow && (
            <div className={s.viewBanner} role="status">
              <span>{t('inspReading')}</span>
              <span className={s.small}>{t('inspReadingSub')}</span>
            </div>
          )}
          {err && <p className={s.error} role="alert">{err}</p>}
          <p className={s.note}>{t('dataNote')}</p>
        </div>
      </div>

      <aside className={`${s.side} ${s.card}`}>
        <span className={s.label}>{t('readTitle')}</span>
        {!room ? (
          <>
            <div className={s.swatches} style={{ height: 70, borderRadius: 14 }}>
              {PALETTES[st.palette].map((c) => <span key={c} style={{ background: c }} />)}
            </div>
            {/* MOCK rooms only: sample words */}
            <div className={s.chips}>{(t.raw('tags') as string[]).map((tag) => <span key={tag} className={s.tag}>{tag}</span>)}</div>
            <p className={s.note}>{t('readSub')}</p>
          </>
        ) : loading ? (
          <p className={s.note} role="status">{t('readLoading')}</p>
        ) : dnaEmpty ? (
          <p className={s.note}>{t('readEmpty')}</p>
        ) : (
          <>
            {dna!.palette.length > 0 && (
              <div className={s.swatches} style={{ height: 70, borderRadius: 14 }}>
                {dna!.palette.map((c, k) => <span key={c + k} style={{ background: c }} />)}
              </div>
            )}
            {topStyles.length > 0 && (
              <>
                <span className={s.small}>{t('readStyles')}</span>
                <div className={s.chips}>
                  {topStyles.map(([tag, w]) => (
                    <span key={tag} className={s.tag}>{t(`styleTags.${tag}`)} · {Math.round(w * 100)}%</span>
                  ))}
                </div>
              </>
            )}
            {materials.length > 0 && (
              <>
                <span className={s.small}>{t('readMaterials')}</span>
                {/* free text from the vision model: data, shown as is */}
                <div className={s.chips}>{materials.map((m, k) => <span key={m + k} className={s.tag}>{m}</span>)}</div>
              </>
            )}
            <p className={s.note}>{t('readSub')}</p>
          </>
        )}
      </aside>
    </div>
  );
}
