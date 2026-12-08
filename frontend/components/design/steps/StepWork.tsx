'use client';

import { useEffect, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import { errorText, getRoom, runDesign } from '@/lib/api';
import type { StepEvent } from '@/lib/room';
import type { StepProps } from '../DesignFlow';
import SketchPlan from '../SketchPlan';
import s from '../flow.module.css';

const STAGES = 5;
const STAGE_MS = 1600;

/** Graph node (backend/graph/graph.py) → stage on this screen (t.raw('nodes')). */
const NODE_STAGE: Record<string, number> = {
  room_scout: 0,
  coordinator: 1, taste: 1, stylist: 1,
  solver: 2,
  budget: 3,
  render: 4,
};

/** How many events the live log keeps ('en' only: the backend's text is English). */
const LOG_SIZE = 5;

/**
 * Step 5 · live progress of the graph.
 * Real rooms: POST /rooms/{id}/design streams step events; on done the room is reloaded.
 * Mock rooms (no backendRoom): a timer stands in for the events.
 */
export default function StepWork({ st, set, lang }: StepProps) {
  const t = useTranslations('design');
  const live = st.backendRoom != null;

  // MOCK rooms only: a timer stands in for the design route's SSE events.
  useEffect(() => {
    if (live) return;
    if (st.work >= STAGES) return;
    const id = window.setTimeout(() => set({ work: st.work + 1 }), STAGE_MS);
    return () => window.clearTimeout(id);
  }, [st.work]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---------- real rooms ----------
  /** latest backend text per stage ('en') */
  const [texts, setTexts] = useState<(string | undefined)[]>([]);
  const [log, setLog] = useState<StepEvent[]>([]);
  const [err, setErr] = useState<unknown>(null);
  const [pass, setPass] = useState<boolean | null>(null);
  /** the run in progress; also the StrictMode guard (refs survive its unmount/remount) */
  const ctrlRef = useRef<AbortController | null>(null);
  const abortTimer = useRef<number | undefined>(undefined);

  const start = () => {
    const room = st.backendRoom!;
    const ctrl = new AbortController();
    ctrlRef.current = ctrl;
    setErr(null);
    setTexts([]);
    setLog([]);
    setPass(null);
    set({ work: 0, designRunning: true });
    let top = 0; // furthest stage so far: a repeated stylist/solver never moves progress back

    runDesign(room.id, (ev) => {
      if (ev.event !== 'step') return;
      const stage = NODE_STAGE[ev.data.node];
      if (stage != null && stage > top) {
        top = stage;
        set({ work: top });
      }
      setTexts((cur) => { const n = [...cur]; n[top] = ev.data.text; return n; });
      setLog((cur) => [...cur, ev.data].slice(-LOG_SIZE));
    }, ctrl.signal)
      .then(async (done) => {
        setPass(done.all_rules_pass);
        // The backend saved the design: reload it for screens 6-7 (items, checks, budget).
        const saved = await getRoom(room.id, ctrl.signal);
        set({ backendRoom: saved, work: STAGES, designRunning: false });
      })
      .catch((e) => {
        set({ designRunning: false });
        if (!ctrl.signal.aborted) setErr(e);
      });
  };

  // Start once per visit. StrictMode runs this effect twice (mount, unmount, mount): the abort
  // is put off by one tick, the second mount cancels it and finds the run already started.
  // A real unmount (leaving the page) lets the abort happen.
  useEffect(() => {
    window.clearTimeout(abortTimer.current);
    if (live && !ctrlRef.current) {
      if (st.reached >= 6) {
        // Design already finished (not rebuilt from steps 1-4): nothing to run.
        if (st.work < STAGES) set({ work: STAGES });
      } else if (st.work < STAGES) {
        start();
      }
    }
    return () => {
      const ctrl = ctrlRef.current;
      if (ctrl) abortTimer.current = window.setTimeout(() => ctrl.abort(), 0);
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const pct = Math.round((Math.min(st.work, STAGES) / STAGES) * 100);
  const finished = st.work >= STAGES;
  const running = live ? st.designRunning : !finished;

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
            const cur = i === st.work && running;
            // 'en': the backend's own text as it arrives; 'ar': our text (the backend's is English).
            const text = live && lang === 'en' && texts[i] ? texts[i] : detail;
            return (
              <li key={label} className={`${s.node} ${done ? s.nodeDone : cur ? s.nodeCur : s.nodeWait}`}>
                <span className={`${s.nodeIcon} ${cur ? s.pulse : ''}`}>{done ? '✓' : i + 1}</span>
                <span className={s.nodeText}>
                  <span style={{ fontSize: 15, fontWeight: 500 }}>{label}</span>
                  <span className={s.small} style={{ fontSize: 13 }}>{text}</span>
                </span>
                <span className={s.nodeStatus}>{done ? t('stDone') : cur ? t('stWork') : t('stWait')}</span>
              </li>
            );
          })}
        </ol>

        {live && st.designRunning && <p className={s.note} role="status">{t('workWait')}</p>}

        {live && lang === 'en' && log.length > 0 && (
          <div className={s.group} style={{ gap: 4 }}>
            <span className={s.small}>{t('workLog')}</span>
            <ul style={{ listStyle: 'none', margin: 0, padding: 0 }} dir="ltr">
              {log.map((ev, k) => (
                <li key={k} className={s.small}><strong>{ev.label}</strong>: {ev.text}</li>
              ))}
            </ul>
          </div>
        )}

        {err != null && (
          <div className={s.rowBetween} role="alert">
            <p className={s.error}>{errorText(err, lang)}</p>
            <button type="button" className={s.goldBtn} onClick={start}>{t('workRetry')}</button>
          </div>
        )}

        {finished && <p className={s.note} role="status" style={{ color: 'var(--accent)' }}>{t('workDone')}</p>}
        {finished && pass === false && <p className={s.note}>{t('workRules')}</p>}
      </div>

      <div className={`${s.side} ${s.card}`} style={{ alignItems: 'center' }}>
        <span className={s.label} style={{ alignSelf: 'stretch' }}>{t('planLive')}</span>
        {/* The room's plan, the same layout as step 6; its pieces appear once the solver (stage 3) has placed them */}
        <SketchPlan room={st.backendRoom} showPieces={st.work >= 3} label={t('planLive')} maxWidth={260} />
        <p className={s.note} style={{ textAlign: 'center' }}>{t('liveNote')}</p>
      </div>
    </div>
  );
}
