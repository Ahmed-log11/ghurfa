'use client';

import { useTranslations } from 'next-intl';
import type { StepProps } from '../DesignFlow';
import { money } from '../state';
import s from '../flow.module.css';

const toggle = (list: number[], i: number) => (list.includes(i) ? list.filter((x) => x !== i) : [...list, i]);

/** Step 3 · intake questions (Person 4 owns the questions; this is the UI). */
export default function StepQuestions({ st, set, lang }: StepProps) {
  const t = useTranslations('design');
  return (
    <div className={s.group} style={{ gap: 16 }}>
      <div className={s.qGrid}>
        <div className={s.card}>
          <span style={{ fontSize: 15, fontWeight: 500 }}>{t('qWho')}</span>
          <div className={s.chips}>
            {(t.raw('who') as string[]).map((label, i) => (
              <button key={label} type="button" className={s.chip} aria-pressed={st.who.includes(i)} onClick={() => set({ who: toggle(st.who, i) })}>{label}</button>
            ))}
          </div>
        </div>

        <div className={s.card}>
          <div className={s.rowBetween}>
            <label htmlFor="budget" style={{ fontSize: 15, fontWeight: 500 }}>{t('qBudget')}</label>
            <span className={s.serifNum} style={{ fontSize: 28, color: 'var(--twist)' }}>{money(st.budget, lang)}</span>
          </div>
          <input id="budget" className={s.range} type="range" min={3000} max={60000} step={500} value={st.budget} onChange={(e) => set({ budget: Number(e.target.value) })} />
          <div className={s.rowBetween}><span className={s.small}>3,000</span><span className={s.small}>60,000</span></div>
        </div>

        <div className={s.card}>
          <span style={{ fontSize: 15, fontWeight: 500 }}>{t('qPriorities')}</span>
          <div className={s.chips}>
            {(t.raw('prios') as string[]).map((label, i) => (
              <button key={label} type="button" className={s.chip} aria-pressed={st.prios.includes(i)} onClick={() => set({ prios: toggle(st.prios, i) })}>{label}</button>
            ))}
          </div>
        </div>

        <div className={s.card} style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <span style={{ fontSize: 15, fontWeight: 500 }}>{t('qPrayer')}</span>
            <span className={s.small} style={{ fontSize: 13 }}>{t('qPrayerSub')}</span>
          </div>
          <button type="button" role="switch" aria-checked={st.prayer} aria-label={t('qPrayer')} className={s.switch} onClick={() => set({ prayer: !st.prayer })}>
            <span className={s.knob} />
          </button>
        </div>
      </div>
      <p className={s.note}>{t('qChatHint')}</p>
    </div>
  );
}
