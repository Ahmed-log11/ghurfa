'use client';

import { useEffect, useRef, useState, type DragEvent, type ReactNode } from 'react';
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

/** Dark marks read better than light ones on this colour (WCAG relative luminance). */
function isLight(hex: string): boolean {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const v = parseInt(hex.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.2;
}

/** Mock rooms (no backend): shades by mixing with white / black, light to dark. */
function mockShades(hex: string): string[] {
  const rgb = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return [0.85, 0.6, 0.3, 0, -0.3, -0.5, -0.7].map((f) => '#' + rgb
    .map((v) => Math.round(f >= 0 ? v + (255 - v) * f : v * (1 + f)).toString(16).padStart(2, '0'))
    .join('').toUpperCase());
}

// ---------- Style (saved as intake.style_lead, POST /intake): the style the Stylist leads with ----------

type StyleKey = 'modern' | 'classic' | 'minimal';
/** choice -> the closest backend StyleTag (backend/schemas/room.py) */
const STYLES: { key: StyleKey; tag: StyleTag }[] = [
  { key: 'modern', tag: 'contemporary' },
  { key: 'classic', tag: 'classic_gulf' },
  { key: 'minimal', tag: 'minimal' },
];

/** What the taste card shows while the pointer (or keyboard focus) rests on an option. */
type Preview = { colors?: string[]; style?: StyleTag };
type SectionState = 'active' | 'done' | 'locked' | 'open';

/** One numbered part of the step, on a thread that links 1 → 2 → 3. */
function Section({ n, state, title, sub, tag, action, children }: {
  n: number; state: SectionState; title: string; sub?: string; tag?: string; action?: ReactNode; children: ReactNode;
}) {
  return (
    <section className={s.tasteSection} data-state={state} aria-labelledby={`taste-sec-${n}`}>
      <span className={s.tasteNode} aria-hidden="true">{state === 'done' ? '✓' : n}</span>
      <div className={s.tasteSecBody}>
        <header className={s.tasteSecHead}>
          <div className={s.tasteSecText}>
            <h2 id={`taste-sec-${n}`} className={s.tasteSecTitle}>{title}</h2>
            {sub && <p className={s.tasteSecSub}>{sub}</p>}
          </div>
          {tag && <span className={s.tasteSecTag}>{tag}</span>}
          {action}
        </header>
        {children}
      </div>
    </section>
  );
}

/**
 * Step 4 · colours + style + inspiration images (taste is Ahmed's area). Images are data only.
 * Colours: the user picks a colour, then one of its shades (POST /taste/shades), then one of the 3 palettes
 * the palette agent suggests (POST /taste/suggest); that palette is saved (POST /taste/palette). The style
 * as intake.style_lead (POST /intake), images are uploaded when added (POST /taste/inspiration),
 * and the side card shows the backend's Style DNA.
 * The taste card on the side shows the colour, palette or style the user points at before they pick it.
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
  /** the option under the pointer: the taste card shows it before the user commits */
  const [preview, setPreview] = useState<Preview | null>(null);
  /** files are being dragged over the image board */
  const [drag, setDrag] = useState(false);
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
  // The option that was under the pointer is gone, so the taste card drops its preview.
  useEffect(() => {
    setPreview(null);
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
    setBase(null); setShadeList(null); setShade(null); setSuggest(null); setAgentBusy(false); setPreview(null);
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
      set({ inspiration: [...st.inspiration, ...urls].slice(0, MAX_INSPIRATION) });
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
  const coloursDone = !picking && savedColours != null;
  const colourName = (hex: string) => {
    const c = COLOURS.find((x) => x.hex === hex.toUpperCase());
    return c ? t(`colourNames.${c.name}`) : hex;
  };
  const busy = room != null && locked;
  const chosenStyle = room ? (savingStyle ?? room.intake?.style_lead ?? null) : mockStyle;
  const canAdd = st.inspiration.length + reading.length < MAX_INSPIRATION;
  const canDrop = canAdd && !(room != null && locked);
  // st.tasteBusy without a palette save = images still being read (also after leaving and coming back)
  const readingNow = reading.length > 0 || (room != null && st.tasteBusy && savingPal == null && savingStyle == null);

  // Side card, real rooms: top styles, up to 4 materials, the palette.
  const dna = st.styleDna;
  const topStyles = dna
    ? (Object.entries(dna.styles) as [StyleTag, number][]).filter(([, w]) => w > 0).sort((a, b) => b[1] - a[1]).slice(0, 3)
    : [];
  const materials = dna ? dna.materials.slice(0, 4) : [];

  // The taste card: the option under the pointer, else the colour being picked, else what is saved.
  const restColours = savedColours ?? (!room ? PALETTES[st.palette] : dna && dna.palette.length > 0 ? dna.palette : null);
  const pickingColour = picking ? (shade ?? base) : null;
  const cardColours = preview?.colors ?? (pickingColour ? [pickingColour] : restColours);
  const cardStyle: StyleTag | null = preview?.style ?? chosenStyle;
  /** The three options have their own short names; a style_lead saved elsewhere shows its full name. */
  const styleName = (tag: StyleTag) => {
    const opt = STYLES.find((o) => o.tag === tag);
    return opt ? t(`styleCards.${opt.key}`) : t(`styleTags.${tag}`);
  };
  const readDone = topStyles.length > 0 || materials.length > 0;

  const previewOn = (p: Preview) => ({
    onMouseEnter: () => setPreview(p),
    onMouseLeave: () => setPreview(null),
    onFocus: () => setPreview(p),
    onBlur: () => setPreview(null),
  });

  const onDragOver = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault(); // also keeps the browser from opening a dropped image in the tab
    if (canDrop) setDrag(true);
  };
  const onDragLeave = (e: DragEvent<HTMLDivElement>) => {
    if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDrag(false);
  };
  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDrag(false);
    if (canDrop) addFiles(e.dataTransfer.files);
  };

  return (
    <div className={s.tasteRoot}>
      <div className={s.tasteLayout}>
        <div className={s.tasteMain}>
          {/* 1 · colours */}
          <Section
            n={1}
            state={picking ? 'active' : 'done'}
            title={t('tasteUi.secColours')}
            action={coloursDone ? (
              <button type="button" className={s.tasteTextBtn} disabled={busy} onClick={() => { restart(); setReplay(true); }}>{t('tasteUi.change')}</button>
            ) : undefined}
          >
            {picking ? (
              <>
                <div ref={stepRef} aria-busy={agentBusy || savingPal != null}>
                  {colourStep === 0 && (
                    // 1. the box with every colour: one row each for light, mid and dark
                    <div className={s.tasteBands}>
                      <p className={s.tastePrompt}>{t('tasteUi.chooseColour')}</p>
                      {BANDS.map((band) => (
                        <div key={band} className={s.tasteBand}>
                          <div className={s.tastePaints}>
                            {COLOURS.filter((c) => c.band === band).map((c) => (
                              <button key={c.hex} type="button" className={s.tastePaint} disabled={busy} onClick={() => pickBase(c.hex)} {...previewOn({ colors: [c.hex] })}>
                                <span className={s.tastePaintChip} style={{ backgroundColor: c.hex }} />
                                <span className={s.tastePaintName}>{t(`colourNames.${c.name}`)}</span>
                              </button>
                            ))}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {colourStep === 1 && (
                    // 2. every shade of that colour
                    <div className={s.tasteStack}>
                      <p className={s.tastePrompt}>{t('tasteUi.chooseShade', { colour: colourName(base!) })}</p>
                      {shadeList == null ? (
                        <div className={s.tasteShadeGhost} role="status" aria-label={t('shadesLoading')} />
                      ) : (
                        <div className={s.tasteShades}>
                          {shadeList.map((c) => {
                            const yours = c.toUpperCase() === base!.toUpperCase();
                            return (
                              <button
                                key={c}
                                type="button"
                                className={s.tasteShade}
                                style={{ backgroundColor: c, color: isLight(c) ? '#1E2516' : '#F4F2EC' }}
                                aria-label={yours ? t('shadeYours', { colour: colourName(c) }) : t('shadePick')}
                                disabled={busy}
                                onClick={() => pickShade(c)}
                                {...previewOn({ colors: [c] })}
                              >
                                {yours && <span className={s.tasteShadeMark} />}
                              </button>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  )}

                  {colourStep === 2 && (
                    // 3. the palette agent's palettes for that shade: colours only, no words on them
                    agentBusy || suggest == null ? (
                      <div className={s.tasteStack} role="status">
                        <p className={s.tastePrompt}><span className={s.tasteOrb} aria-hidden="true" />{t('tasteUi.agentLoading')}</p>
                        <div className={s.tasteCards} aria-hidden="true">{[0, 1, 2].map((i) => <div key={i} className={s.tasteCardGhost} />)}</div>
                        <p className={s.tasteHint}>{t('tasteUi.agentLoadingSub')}</p>
                      </div>
                    ) : (
                      <div className={s.tasteStack}>
                        <p className={s.tastePrompt}>{t('tasteUi.palettesTitle')}</p>
                        <div className={s.tasteCards}>
                          {suggest.palettes.map((p, i) => (
                            <button
                              key={p.name + i}
                              type="button"
                              className={s.tastePlate}
                              aria-label={p.name}
                              aria-pressed={savingPal === i}
                              aria-busy={savingPal === i}
                              disabled={busy}
                              onClick={() => pickPalette(i)}
                              {...previewOn({ colors: p.colors })}
                            >
                              {p.colors.map((c, j) => <span key={c + j} style={{ backgroundColor: c }} />)}
                            </button>
                          ))}
                        </div>
                      </div>
                    )
                  )}
                </div>

                {/* Back: one colour step back. Changing a saved palette: keep the old one. */}
                {savingPal == null && (base != null || (replay && savedColours)) && (
                  <div className={s.tasteRow}>
                    {base != null && <button type="button" className={s.tasteTextBtn} disabled={busy} onClick={back}>{t('gameBack')}</button>}
                    {replay && savedColours && (
                      <button type="button" className={s.tasteTextBtn} disabled={busy} onClick={() => { restart(); setReplay(false); }}>{t('tasteUi.keepOld')}</button>
                    )}
                  </div>
                )}
              </>
            ) : (
              <div className={s.tasteSaved} aria-label={t('gameDone')}>
                {savedColours!.map((c, i) => <span key={c + i} style={{ backgroundColor: c }} />)}
              </div>
            )}
          </Section>

          {/* 2 · style: comes after the colours */}
          <Section
            n={2}
            state={!coloursDone ? 'locked' : chosenStyle ? 'done' : 'active'}
            title={t('tasteUi.secStyle')}
            sub={coloursDone ? undefined : t('tasteUi.secStyleLocked')}
            tag={t('tasteUi.optional')}
          >
            <div className={s.chips}>
              {STYLES.map(({ key, tag }) => (
                <button
                  key={key}
                  type="button"
                  className={s.chip}
                  aria-pressed={chosenStyle === tag}
                  aria-busy={savingStyle === tag}
                  disabled={!coloursDone || (room != null && locked)}
                  onClick={() => pickStyle(tag)}
                  {...previewOn({ style: tag })}
                >
                  {t(`styleCards.${key}`)}
                </button>
              ))}
            </div>
            {coloursDone && <p className={s.tasteHint}>{t('tasteUi.styleNote')}</p>}
          </Section>

          {/* 3 · inspiration images */}
          <Section
            n={3}
            state={st.inspiration.length > 0 ? 'done' : coloursDone && chosenStyle ? 'active' : 'open'}
            title={t('tasteUi.secInsp')}
            tag={st.inspiration.length > 0 ? t('tasteUi.count', { n: st.inspiration.length, max: MAX_INSPIRATION }) : t('tasteUi.optional')}
          >
            {SHOW_PIN_LINKS && (
              <form className={s.pinRow} onSubmit={(e) => { e.preventDefault(); addLink(); }}>
                <label htmlFor="pin" className={s.srOnly}>{t('pinPh')}</label>
                <input id="pin" className={s.textInput} dir="ltr" value={link} onChange={(e) => { setLink(e.target.value); setMsg(null); }} placeholder={t('pinPh')} />
                <button type="submit" className={s.lightBtn}>{t('add')}</button>
              </form>
            )}
            {msg && <p className={s.note} role="status">{msg}</p>}
            <input ref={file} type="file" accept="image/*" multiple hidden onChange={(e) => { addFiles(e.target.files); e.target.value = ''; }} />
            <div
              className={s.tasteBoard}
              data-drag={drag || undefined}
              data-empty={st.inspiration.length + reading.length === 0 || undefined}
              aria-busy={readingNow}
              onDragOver={onDragOver}
              onDragLeave={onDragLeave}
              onDrop={onDrop}
            >
              {canAdd && (
                <button type="button" className={s.tasteDrop} disabled={room != null && locked} onClick={() => file.current?.click()}>
                  <span className={s.tasteDropIcon} aria-hidden="true">+</span>
                  <span className={s.tasteDropText}>
                    <span className={s.tasteDropTitle}>{t('tasteUi.dropTitle')}</span>
                    <span className={s.tasteDropSub}>{t('tasteUi.dropSub')}</span>
                  </span>
                </button>
              )}
              {st.inspiration.map((src, i) => (
                <figure key={src + i} className={s.tasteTile}>
                  <img src={src} alt={t('inspAlt')} className={s.tasteTileImg} />
                  {/* Uploaded images stay: there is no route to delete one (like the wall photos on step 1). */}
                  {!room && (
                    <button type="button" className={s.xBtn} aria-label={t('remove')} onClick={() => set({ inspiration: st.inspiration.filter((_, j) => j !== i) })}>×</button>
                  )}
                </figure>
              ))}
              {reading.map((src) => (
                <figure key={src} className={`${s.tasteTile} ${s.tasteTileReading}`}>
                  <img src={src} alt={t('inspAlt')} className={s.tasteTileImg} />
                  <span className={s.tasteScan} aria-hidden="true" />
                  <span className={s.tasteTileLabel}>{t('tasteUi.reading')}</span>
                </figure>
              ))}
            </div>
            {readingNow && <p className={s.tasteHint} role="status">{t('inspReading')} {t('inspReadingSub')}</p>}
            <p className={s.tasteHint}>{t('dataNote')}</p>
          </Section>

          {err && <p className={s.error} role="alert">{err}</p>}
        </div>

        <aside className={s.tasteSide}>
          <div className={s.tasteCard}>
            <span className={s.tasteCardTitle}>{t('tasteUi.yourTaste')}</span>
            {cardColours ? (
              <div className={s.tasteCardPal}>{cardColours.map((c, i) => <span key={c + i} style={{ backgroundColor: c }} />)}</div>
            ) : (
              <div className={`${s.tasteCardPal} ${s.tasteCardEmpty}`}>{t('tasteUi.noColours')}</div>
            )}
            <div className={s.tasteCardStyle}>
              <span className={s.small}>{t('tasteUi.secStyle')}</span>
              <span>{cardStyle ? styleName(cardStyle) : t('tasteUi.notYet')}</span>
            </div>

            <hr className={s.tasteRule} />
            <span className={s.tasteCardTitle}>{t('readTitle')}</span>
            {!room ? (
              // MOCK rooms only: sample words
              <div className={s.chips}>{(t.raw('tags') as string[]).map((tag) => <span key={tag} className={s.tag}>{tag}</span>)}</div>
            ) : loading ? (
              <p className={s.note} role="status">{t('readLoading')}</p>
            ) : !readDone ? (
              <p className={s.note}>{t('tasteUi.readHint')}</p>
            ) : (
              <>
                {topStyles.length > 0 && (
                  <div className={s.tasteDnaBlock}>
                    <span className={s.small}>{t('readStyles')}</span>
                    <ul className={s.tasteBars}>
                      {topStyles.map(([tag, w]) => (
                        <li key={tag}>
                          <span className={s.tasteBarTop}><span>{t(`styleTags.${tag}`)}</span><span className={s.tasteBarPct}>{Math.round(w * 100)}%</span></span>
                          <span className={s.tasteBarTrack}><span className={s.tasteBarFill} style={{ width: `${Math.round(w * 100)}%` }} /></span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {materials.length > 0 && (
                  <div className={s.tasteDnaBlock}>
                    <span className={s.small}>{t('readMaterials')}</span>
                    {/* free text from the vision model: data, shown as is */}
                    <div className={s.chips}>{materials.map((m, i) => <span key={m + i} className={s.tag}>{m}</span>)}</div>
                  </div>
                )}
              </>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
