'use client';

import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { useTranslations } from 'next-intl';
import { errorText, getShades, getTaste, saveIntake, savePalette, suggestPalettes, uploadInspiration } from '@/lib/api';
import type { SuggestResponse } from '@/lib/api';
import type { StyleTag } from '@/lib/room';
import type { StepProps } from '../DesignFlow';
import { MAX_INSPIRATION, PALETTES, savedPaletteIndex } from '../state';
import s from '../flow.module.css';

const PIN = /^https?:\/\/([a-z]{2,3}\.)?(pinterest\.[a-z.]+|pin\.it)\//i;

// No backend route for Pinterest links yet: the row is hidden; its code and message keys stay for later.
const SHOW_PIN_LINKS = false;

// ---------- Colours: pick one colour, then one of its shades, then one of the palette agent's 3 palettes ----------

type Band = 'light' | 'mid' | 'dark';
/** The colour box. name: key in design.colourNames. #RRGGBB upper case, like the backend saves them. */
const COLOURS: { hex: string; name: string; band: Band }[] = [
  { hex: '#E9DCC4', name: 'sand', band: 'light' },
  { hex: '#DCE3E8', name: 'mist', band: 'light' },
  { hex: '#F6F4EF', name: 'cream', band: 'light' },
  { hex: '#F2E6D0', name: 'ivory', band: 'light' },
  { hex: '#D9D4CC', name: 'greige', band: 'light' },
  { hex: '#C9A97E', name: 'camel', band: 'mid' },
  { hex: '#C9A86A', name: 'gold', band: 'mid' },
  { hex: '#B85C38', name: 'terracotta', band: 'mid' },
  { hex: '#8C6B4A', name: 'walnut', band: 'mid' },
  { hex: '#A3B27C', name: 'sage', band: 'mid' },
  { hex: '#8FA6B5', name: 'dustyBlue', band: 'mid' },
  { hex: '#7A1F2B', name: 'burgundy', band: 'dark' },
  { hex: '#3E5566', name: 'slate', band: 'dark' },
  { hex: '#5F6B45', name: 'olive', band: 'dark' },
  { hex: '#3E3226', name: 'espresso', band: 'dark' },
  { hex: '#2F2F2F', name: 'charcoal', band: 'dark' },
];
const BANDS: Band[] = ['light', 'mid', 'dark'];

/** st.paletteSaved for a palette picked from the agent's suggestions (no PALETTES index). Continue only checks != null. */
const CUSTOM_PALETTE = -1;

/** Mock rooms (no backend): shades by mixing with white / black, light to dark. */
function mockShades(hex: string): string[] {
  const rgb = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return [0.85, 0.6, 0.3, 0, -0.3, -0.5, -0.7].map((k) => '#' + rgb
    .map((v) => Math.round(k >= 0 ? v + (255 - v) * k : v * (1 + k)).toString(16).padStart(2, '0'))
    .join('').toUpperCase());
}

/** A small round swatch. */
const dot = (hex: string, size: number): CSSProperties => ({
  width: size, height: size, borderRadius: '50%', background: hex, border: '1px solid var(--line)', display: 'block', flex: 'none',
});

// ---------- Style choice (words only): saved as intake.style_lead (POST /intake), the style the Stylist leads with ----------

type StyleKey = 'modern' | 'classic' | 'minimal';
/** choice -> the closest backend StyleTag (backend/schemas/room.py) */
const STYLES: { key: StyleKey; tag: StyleTag }[] = [
  { key: 'modern', tag: 'contemporary' },
  { key: 'classic', tag: 'classic_gulf' },
  { key: 'minimal', tag: 'minimal' },
];

/**
 * Step 4 · colours + style (words) + inspiration images (taste is Ahmed's area). Images are data only.
 * Colours: the user picks a colour, then one of its shades (POST /taste/shades), then one of the 3 palettes
 * the palette agent suggests (POST /taste/suggest); that palette is saved (POST /taste/palette). The style
 * as intake.style_lead (POST /intake), images are uploaded when added (POST /taste/inspiration),
 * and the side card shows the backend's Style DNA.
 * Mock rooms (no backendRoom) keep everything local.
 */
export default function StepTaste({ st, set, lang }: StepProps) {
  const t = useTranslations('design');
  const file = useRef<HTMLInputElement>(null);
  /** the colour step being shown: fades in when it changes */
  const stepRef = useRef<HTMLDivElement>(null);
  /** drops answers to requests the user has moved on from */
  const ask = useRef(0);
  const [link, setLink] = useState('');
  const [msg, setMsg] = useState<string | null>(null);

  const room = st.backendRoom;
  const [loading, setLoading] = useState(room != null);
  /** the colour picked in the box, its shades, the shade picked, and the agent's palettes */
  const [base, setBase] = useState<string | null>(null);
  const [shadeList, setShadeList] = useState<string[] | null>(null);
  const [shade, setShade] = useState<string | null>(null);
  const [suggest, setSuggest] = useState<SuggestResponse | null>(null);
  /** the palette agent is working */
  const [agentBusy, setAgentBusy] = useState(false);
  /** picking again although a palette is saved */
  const [replay, setReplay] = useState(false);
  /** index of the suggested palette being saved */
  const [savingPal, setSavingPal] = useState<number | null>(null);
  /** mock rooms: the palette picked (nothing is saved) */
  const [mockPal, setMockPal] = useState<string[] | null>(null);
  /** style card being saved (shown as chosen meanwhile) */
  const [savingStyle, setSavingStyle] = useState<StyleTag | null>(null);
  /** mock rooms: the style picked (nothing is saved) */
  const [mockStyle, setMockStyle] = useState<StyleTag | null>(null);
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
      .then((dna) => set({ styleDna: dna, paletteSaved: savedPaletteIndex(dna) ?? (dna && dna.palette.length > 0 ? CUSTOM_PALETTE : null) }))
      .catch((e) => { if (!ctrl.signal.aborted) setErr(errorText(e, lang)); })
      .finally(() => { if (!ctrl.signal.aborted) setLoading(false); });
    return () => ctrl.abort();
  }, [room?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const colourStep = base == null ? 0 : shade == null ? 1 : 2;

  // A short fade for each colour step (skipped when the user asks for less motion).
  useEffect(() => {
    const el = stepRef.current;
    if (!el || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    el.animate([{ opacity: 0, transform: 'translateY(6px)' }, { opacity: 1, transform: 'none' }], { duration: 220, easing: 'ease-out' });
  }, [colourStep]);

  const addLink = () => {
    const v = link.trim();
    if (!PIN.test(v)) { setMsg(t('pinBad')); return; }
    // TODO(Ahmed): send the link to the taste tool once a route exists.
    set({ pinLinks: [...st.pinLinks, v] });
    setLink('');
    setMsg(t('pinAdded'));
  };

  const restart = () => {
    ask.current++;
    setBase(null); setShadeList(null); setShade(null); setSuggest(null); setAgentBusy(false);
  };

  const pickBase = async (hex: string) => {
    const id = ++ask.current;
    setErr(null);
    setBase(hex); setShade(null); setSuggest(null); setShadeList(null);
    if (!room) { setShadeList(mockShades(hex)); return; }
    try {
      const list = await getShades(room.id, hex);
      if (id === ask.current) setShadeList(list);
    } catch (e) {
      if (id === ask.current) { setErr(errorText(e, lang)); setBase(null); }
    }
  };

  const pickShade = async (hex: string) => {
    const id = ++ask.current;
    setErr(null);
    setShade(hex); setSuggest(null);
    if (!room) {
      // MOCK rooms only: the preset palettes stand in for the agent
      const names = t.raw('palettes') as string[];
      setSuggest({ source: 'rules', palettes: PALETTES.slice(0, 3).map((colors, i) => ({ name: names[i], why: '', colors })) });
      return;
    }
    setAgentBusy(true);
    try {
      const res = await suggestPalettes(room.id, hex, lang);
      if (id === ask.current) setSuggest(res);
    } catch (e) {
      if (id === ask.current) { setErr(errorText(e, lang)); setShade(null); }
    } finally {
      if (id === ask.current) setAgentBusy(false);
    }
  };

  const back = () => {
    ask.current++;
    setErr(null);
    setAgentBusy(false);
    if (shade != null) { setShade(null); setSuggest(null); } else restart();
  };

  const pickPalette = async (i: number) => {
    const colors = suggest?.palettes[i]?.colors;
    if (!colors) return;
    if (!room) { setMockPal(colors); restart(); setReplay(false); return; }
    if (locked) return;
    setErr(null);
    setSavingPal(i);
    set({ tasteBusy: true });
    try {
      const dna = await savePalette(room.id, colors);
      set({ paletteSaved: CUSTOM_PALETTE, styleDna: dna, tasteBusy: false });
      restart();
      setReplay(false);
    } catch (e) {
      set({ tasteBusy: false });
      setErr(errorText(e, lang));
    } finally {
      setSavingPal(null);
    }
  };

  const pickStyle = async (tag: StyleTag) => {
    if (!room) { setMockStyle(tag); return; }
    if (locked || savingStyle || tag === room.intake?.style_lead) return;
    setErr(null);
    setSavingStyle(tag);
    set({ tasteBusy: true });
    try {
      const res = await saveIntake(room.id, { style_lead: tag });
      set({ backendRoom: { ...room, intake: res.intake }, tasteBusy: false });
    } catch (e) {
      set({ tasteBusy: false });
      setErr(errorText(e, lang));
    } finally {
      setSavingStyle(null);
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

  // The palette already chosen (from the agent, or an older preset pick); null = pick one.
  const savedColours = !room
    ? mockPal
    : st.paletteSaved == null ? null
    : st.paletteSaved === CUSTOM_PALETTE ? (st.styleDna?.palette ?? null)
    : PALETTES[st.paletteSaved];
  const picking = replay || !savedColours || savingPal != null;
  const colourName = (hex: string) => {
    const c = COLOURS.find((x) => x.hex === hex.toUpperCase());
    return c ? t(`colourNames.${c.name}`) : hex;
  };
  const busy = room != null && locked;
  const chosenStyle = room ? (savingStyle ?? room.intake?.style_lead ?? null) : mockStyle;
  const canAdd = !room || st.inspiration.length + reading.length < MAX_INSPIRATION;
  // st.tasteBusy without a palette save = images still being read (also after leaving and coming back)
  const readingNow = reading.length > 0 || (room != null && st.tasteBusy && savingPal == null && savingStyle == null);

  // Side card, real rooms: top styles, up to 4 materials, the palette.
  const dna = st.styleDna;
  const topStyles = dna
    ? (Object.entries(dna.styles) as [StyleTag, number][]).filter(([, w]) => w > 0).sort((a, b) => b[1] - a[1]).slice(0, 3)
    : [];
  const materials = dna ? dna.materials.slice(0, 4) : [];
  const dnaEmpty = !dna || (topStyles.length === 0 && materials.length === 0 && dna.palette.length === 0);

  // "Change colours" sits right under the side card, once a palette is chosen.
  const changeColours = savedColours && !picking ? (
    <div style={{ display: 'flex', justifyContent: 'center' }}>
      <button type="button" className={s.lightBtn} disabled={busy} onClick={() => { restart(); setReplay(true); }}>{t('gameAgain')}</button>
    </div>
  ) : null;

  return (
    <div className={s.split}>
      <div className={s.wide}>
        <div className={s.group}>
          <span className={s.label}>{t('palTitle')}</span>
          {picking ? (
            <>
              <div ref={stepRef} aria-busy={agentBusy || savingPal != null}>
                {colourStep === 0 && (
                  // 1. the box with every colour
                  <div className={s.card} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                    <span className={s.small}>{t('pickColour')}</span>
                    {BANDS.map((band) => (
                      <div key={band} style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
                        {COLOURS.filter((c) => c.band === band).map((c) => (
                          <button
                            key={c.hex}
                            type="button"
                            disabled={busy}
                            onClick={() => pickBase(c.hex)}
                            style={{ font: 'inherit', color: 'var(--text)', background: 'transparent', border: 0, padding: 4, width: 76, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6, cursor: 'pointer' }}
                          >
                            <span style={dot(c.hex, 46)} />
                            <span className={s.small} style={{ textAlign: 'center' }}>{t(`colourNames.${c.name}`)}</span>
                          </button>
                        ))}
                      </div>
                    ))}
                  </div>
                )}

                {colourStep === 1 && (
                  // 2. every shade of that colour
                  <div className={s.card} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <span className={s.small}>{t('pickShade', { colour: colourName(base!) })}</span>
                    {shadeList == null ? (
                      <p className={s.note} role="status">{t('shadesLoading')}</p>
                    ) : (
                      <div style={{ display: 'flex', borderRadius: 14, overflow: 'hidden', height: 96 }}>
                        {shadeList.map((c) => (
                          <button
                            key={c}
                            type="button"
                            aria-label={c === base ? t('shadeYours', { colour: colourName(c) }) : t('shadePick')}
                            disabled={busy}
                            onClick={() => pickShade(c)}
                            style={{ flex: 1, background: c, border: 0, cursor: 'pointer', position: 'relative' }}
                          >
                            {c === base && <span style={{ ...dot('var(--text)', 8), position: 'absolute', bottom: 8, insetInlineStart: 'calc(50% - 4px)', border: 0 }} />}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {colourStep === 2 && (
                  // 3. the palette agent's palettes for that shade
                  agentBusy || suggest == null ? (
                    <div className={s.viewBanner} role="status">
                      <span>{t('agentLoading')}</span>
                      <span className={s.small}>{t('agentLoadingSub')}</span>
                    </div>
                  ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                      <span className={s.small}>{t('agentTitle')}</span>
                      <div className={s.palettes}>
                        {suggest.palettes.map((p, i) => (
                          <button
                            key={p.name + i}
                            type="button"
                            className={s.palette}
                            aria-label={p.name}
                            aria-pressed={savingPal === i}
                            aria-busy={savingPal === i}
                            disabled={busy}
                            onClick={() => pickPalette(i)}
                          >
                            <span className={s.swatches}>{p.colors.map((c, k) => <span key={c + k} style={{ background: c }} />)}</span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )
                )}
              </div>
              {/* Back: one colour step back. Cancel: start over, or keep the saved colours when changing them. */}
              {(base != null || (replay && savedColours)) && savingPal == null && (
                <div style={{ display: 'flex', gap: 10 }}>
                  {base != null && (
                    <button type="button" className={s.lightBtn} disabled={busy} onClick={back}>{t('gameBack')}</button>
                  )}
                  <button type="button" className={s.lightBtn} disabled={busy} onClick={() => { restart(); setReplay(false); }}>{t('gameCancel')}</button>
                </div>
              )}
            </>
          ) : (
            <>
              <div className={s.swatches} style={{ height: 46, maxWidth: 320 }} aria-label={t('gameDone')}>
                {savedColours!.map((c, k) => <span key={c + k} style={{ background: c }} />)}
              </div>
            </>
          )}
        </div>

        {/* the style comes after the colours */}
        {savedColours && !picking && (
          <div className={s.group}>
            <span className={s.label}>{t('styleTitle')}</span>
            <div className={s.chips}>
              {STYLES.map(({ key, tag }) => (
                <button
                  key={key}
                  type="button"
                  className={s.chip}
                  aria-pressed={chosenStyle === tag}
                  aria-busy={savingStyle === tag}
                  disabled={room != null && locked}
                  onClick={() => pickStyle(tag)}
                >
                  {t(`styleCards.${key}`)}
                </button>
              ))}
            </div>
            <p className={s.note}>{t('styleNote')}</p>
          </div>
        )}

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

      <aside className={s.side} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div className={s.card}>
          <span className={s.label}>{t('readTitle')}</span>
          {!room ? (
            <>
              <div className={s.swatches} style={{ height: 70, borderRadius: 14 }}>
                {(mockPal ?? PALETTES[st.palette]).map((c) => <span key={c} style={{ background: c }} />)}
              </div>
              {/* MOCK rooms only: sample words */}
              <div className={s.chips}>{(t.raw('tags') as string[]).map((tag) => <span key={tag} className={s.tag}>{tag}</span>)}</div>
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
            </>
          )}
        </div>
        {changeColours}
      </aside>
    </div>
  );
}
