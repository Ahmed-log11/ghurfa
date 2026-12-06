'use client';

import { useEffect } from 'react';
import { useTranslations } from 'next-intl';
import type { StepProps } from '../DesignFlow';
import PlanView from '../PlanView';
import s from '../flow.module.css';

const STAGES = 5;
const STAGE_MS = 1600;

/** Step 5 · live progress of the graph. */
export default function StepWork({ st, set }: StepProps) {
  const t = useTranslations('design');
  // MOCK: a timer stands in for the design route's SSE events.
  // TODO(Person 4): subscribe to the SSE stream here and set `work` from each node event.
  useEffect(() => {
    if (st.work >= STAGES) return;
    const id = window.setTimeout(() => set({ work: st.work + 1 }), STAGE_MS);
    return () => window.clearTimeout(id);
  }, [st.work]); // eslint-disable-line react-hooks/exhaustive-deps

  const pct = Math.round((Math.min(st.work, STAGES) / STAGES) * 100);
  const finished = st.work >= STAGES;

  return (
    <div className={s.split}>
      <div className={`${s.wide} ${s.card}`} style={{ gap: 14, padding: 22 }}>
        <div className={s.rowBetween}>
          <span style={{ fontSize: 15, fontWeight: 500 }}>{t('liveTitle')}</span>
          <span className={s.serifNum} style={{ fontSize: 28, color: 'var(--twist)' }}>{pct}%</span>
        </div>
        <div className={s.progress} role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={t('liveTitle')}>
          <div className={s.progressFill} style={{ width: `${pct}%` }} />
        </div>
        <ol style={{ listStyle: 'none', margin: 0, padding: 0 }} aria-live="polite">
          {(t.raw('nodes') as [string, string][]).map(([label, detail], i) => {
            const done = i < st.work;
            const cur = i === st.work;
            return (
              <li key={label} className={`${s.node} ${done ? s.nodeDone : cur ? s.nodeCur : s.nodeWait}`}>
                <span className={`${s.nodeIcon} ${cur ? s.pulse : ''}`}>{done ? '✓' : i + 1}</span>
                <span className={s.nodeText}>
                  <span style={{ fontSize: 15, fontWeight: 500 }}>{label}</span>
                  <span className={s.small} style={{ fontSize: 13 }}>{detail}</span>
                </span>
                <span className={s.nodeStatus}>{done ? t('stDone') : cur ? t('stWork') : t('stWait')}</span>
              </li>
            );
          })}
        </ol>
        {finished && <p className={s.note} role="status" style={{ color: 'var(--accent)' }}>{t('workDone')}</p>}
      </div>

      <div className={`${s.side} ${s.card}`} style={{ alignItems: 'center' }}>
        <span className={s.label} style={{ alignSelf: 'stretch' }}>{t('planLive')}</span>
        {/* pieces appear once the solver (stage 3) has placed them */}
        <PlanView width={240} showPieces={st.work >= 3} prayer={st.prayer} />
        <p className={s.note} style={{ textAlign: 'center' }}>{t('liveNote')}</p>
      </div>
    </div>
  );
}
