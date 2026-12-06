'use client';

import { useTranslations } from 'next-intl';
import type { StepProps } from '../DesignFlow';
import s from '../flow.module.css';
// Screen 2 (Basma): real rooms get the wired screen
import StepOpeningsLive from './StepOpeningsLive';

const UNSURE = 0.8;

/** Step 2 · what YOLO found in the wall photos. The user confirms each one. */
export default function StepOpenings(props: StepProps) {
  const { st, set, openChat } = props;
  const t = useTranslations('design');
  if (st.backendRoom) return <StepOpeningsLive {...props} />; // Screen 2 (Basma)
  const photo = st.photos[0];
  const confirm = (i: number) => set({ openings: st.openings.map((o, j) => (j === i ? { ...o, confirmed: true } : o)) });

  return (
    <div className={s.split}>
      <div className={s.photo} role="img" aria-label={t('wallPhoto')}>
        {photo ? (
          <img src={photo} alt="" className={s.photoImg} />
        ) : (
          // Stand-in wall when there is no photo yet
          <>
            <div style={{ position: 'absolute', inset: '0 0 26% 0', background: '#D9D2C2' }} />
            <div style={{ position: 'absolute', inset: '74% 0 0 0', background: '#9E8466' }} />
          </>
        )}
        {st.openings.map((o, i) => {
          const color = o.conf < UNSURE && !o.confirmed ? 'var(--twist)' : 'var(--secondary)';
          const [x, y, w, h] = o.box;
          return (
            <div key={i} className={s.box} style={{ left: `${x}%`, top: `${y}%`, width: `${w}%`, height: `${h}%`, borderColor: color }}>
              <span className={s.boxTag} style={{ background: color }}>{t(o.kind)} · <bdi dir="ltr">{Math.round(o.conf * 100)}%</bdi></span>
            </div>
          );
        })}
      </div>

      <div className={s.side} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {st.openings.map((o, i) => {
          const unsure = o.conf < UNSURE;
          return (
            <div key={i} className={`${s.opening} ${unsure && !o.confirmed ? s.openingWarn : ''}`}>
              <div className={s.rowBetween}>
                <span style={{ fontSize: 16, fontWeight: 500 }}>{t(o.kind)}</span>
                <span className={s.small} style={unsure ? { color: 'var(--twist)' } : undefined}>
                  <bdi dir="ltr">{Math.round(o.conf * 100)}%</bdi> · {unsure ? t('notSure') : t('sure')}
                </span>
              </div>
              <div className={s.chips}>
                <button
                  type="button"
                  className={o.confirmed ? s.chip : s.lightBtn}
                  aria-pressed={o.confirmed}
                  onClick={() => confirm(i)}
                  style={o.confirmed ? { background: 'var(--secondary)', borderColor: 'var(--secondary)', color: 'var(--on-accent)' } : undefined}
                >
                  {o.confirmed ? t('confirmed') : t('confirm')}
                </button>
                {/* TODO: drag the box on the photo; for now the assistant handles moves */}
                <button type="button" className={s.ghostBtn} onClick={openChat}>{t('move')}</button>
              </div>
            </div>
          );
        })}
        <button type="button" className={s.addDashed} onClick={openChat}>+ {t('addMissing')}</button>
      </div>
    </div>
  );
}
