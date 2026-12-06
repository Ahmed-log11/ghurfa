'use client';

import { useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import type { StepProps } from '../DesignFlow';
import { PALETTES } from '../state';
import s from '../flow.module.css';

const PIN = /^https?:\/\/([a-z]{2,3}\.)?(pinterest\.[a-z.]+|pin\.it)\//i;

/** Step 4 · palette + Pinterest inspiration (taste is Ahmed's area). Images are data only. */
export default function StepTaste({ st, set }: StepProps) {
  const t = useTranslations('design');
  const file = useRef<HTMLInputElement>(null);
  const [link, setLink] = useState('');
  const [msg, setMsg] = useState<string | null>(null);

  const addLink = () => {
    const v = link.trim();
    if (!PIN.test(v)) { setMsg(t('pinBad')); return; }
    // TODO(Ahmed): send the link to the taste tool; it fetches the images and builds the CLIP taste vector.
    set({ pinLinks: [...st.pinLinks, v] });
    setLink('');
    setMsg(t('pinAdded'));
  };

  const addFiles = (files: FileList | null) => {
    if (!files) return;
    const urls = Array.from(files).filter((f) => f.type.startsWith('image/')).map((f) => URL.createObjectURL(f));
    set({ inspiration: [...st.inspiration, ...urls].slice(0, 12) });
  };

  return (
    <div className={s.split}>
      <div className={s.wide}>
        <div className={s.group}>
          <span className={s.label}>{t('palTitle')}</span>
          <div className={s.palettes}>
            {(t.raw('palettes') as string[]).map((name, i) => (
              <button key={name} type="button" className={s.palette} aria-pressed={st.palette === i} onClick={() => set({ palette: i })}>
                <span className={s.swatches}>{PALETTES[i].map((c) => <span key={c} style={{ background: c }} />)}</span>
                <span style={{ fontSize: 14 }}>{name}</span>
              </button>
            ))}
          </div>
        </div>

        <div className={s.group}>
          <span className={s.label}>{t('inspTitle')}</span>
          <form className={s.pinRow} onSubmit={(e) => { e.preventDefault(); addLink(); }}>
            <label htmlFor="pin" className={s.srOnly}>{t('pinPh')}</label>
            <input id="pin" className={s.textInput} dir="ltr" value={link} onChange={(e) => { setLink(e.target.value); setMsg(null); }} placeholder={t('pinPh')} />
            <button type="submit" className={s.lightBtn}>{t('add')}</button>
          </form>
          {msg && <p className={s.note} role="status">{msg}</p>}
          <input ref={file} type="file" accept="image/*" multiple hidden onChange={(e) => { addFiles(e.target.files); e.target.value = ''; }} />
          <div className={s.insp}>
            {st.inspiration.map((src, i) => (
              <div key={src + i} className={s.inspItem}>
                <img src={src} alt={t('inspAlt')} className={s.wallImg} />
                <button type="button" className={s.xBtn} aria-label={t('remove')} onClick={() => set({ inspiration: st.inspiration.filter((_, j) => j !== i) })}>×</button>
              </div>
            ))}
            <button type="button" className={s.wallSlot} style={{ height: 128, background: 'transparent', font: 'inherit' }} onClick={() => file.current?.click()}>
              + {t('upload')}
            </button>
          </div>
          <p className={s.note}>{t('dataNote')}</p>
        </div>
      </div>

      <aside className={`${s.side} ${s.card}`}>
        <span className={s.label}>{t('readTitle')}</span>
        <div className={s.swatches} style={{ height: 70, borderRadius: 14 }}>
          {PALETTES[st.palette].map((c) => <span key={c} style={{ background: c }} />)}
        </div>
        {/* MOCK: these words come from the taste node once it runs */}
        <div className={s.chips}>{(t.raw('tags') as string[]).map((tag) => <span key={tag} className={s.tag}>{tag}</span>)}</div>
        <p className={s.note}>{t('readSub')}</p>
      </aside>
    </div>
  );
}
