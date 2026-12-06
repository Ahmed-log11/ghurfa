'use client';

import { useEffect, useState } from 'react';
import { useTranslations } from 'next-intl';
import AssistantFab from '@/components/app/AssistantFab';
import { useLang } from '@/components/app/useLang';
import { initialState, type FlowState } from './state';
import StepRoom from './steps/StepRoom';
import StepOpenings from './steps/StepOpenings';
import StepQuestions from './steps/StepQuestions';
import StepTaste from './steps/StepTaste';
import StepWork from './steps/StepWork';
import StepResult from './steps/StepResult';
import StepShopping from './steps/StepShopping';
import RebuildDialog from './RebuildDialog';
import s from './flow.module.css';

export type StepProps = {
  st: FlowState;
  set: (patch: Partial<FlowState>) => void;
  lang: 'ar' | 'en';
  openChat: () => void;
};

/** Steps 1–4 shape the design; once it exists, editing them rebuilds it. */
const SHAPES_DESIGN = (n: number) => n <= 4;

export default function DesignFlow() {
  const { lang, dir, toggle } = useLang();
  const t = useTranslations('design');
  const c = useTranslations('common');
  const labels = t.raw('labels') as string[];
  const [st, setSt] = useState<FlowState | null>(null);
  const [pending, setPending] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [chat, setChat] = useState(false);

  // ?room=bedroom&step=3 (links from the profile). Read once on the client.
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const step = Number(q.get('step')) || null;
    setSt(initialState(q.get('room'), step));
  }, []);

  // Keep the URL in step with the screen, so refresh and back links land here.
  useEffect(() => {
    if (!st) return;
    const url = `/design?room=${st.roomId}&step=${st.step}`;
    window.history.replaceState(null, '', url);
    window.scrollTo({ top: 0 });
  }, [st?.step, st?.roomId]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!st) return <div className={s.page} />;

  const set = (patch: Partial<FlowState>) => { setError(null); setSt((cur) => (cur ? { ...cur, ...patch } : cur)); };
  const designed = st.reached >= 6;

  /** Go to a step, asking first if that would touch a finished design. */
  const goTo = (n: number) => {
    if (n === st.step || n < 1 || n > st.reached) return;
    if (designed && SHAPES_DESIGN(n) && !st.view) { setPending(n); return; }
    set({ step: n, view: st.view && SHAPES_DESIGN(n) });
  };

  const validate = (): string | null => {
    if (st.view) return null;
    if (st.step === 1) {
      if (st.dims.some((d) => !(d >= 100 && d <= 2000))) return t('dimsError');
      if (st.photos.length < 2) return t('photosError');
    }
    if (st.step === 2 && st.openings.some((o) => !o.confirmed)) return t('openingsError');
    return null;
  };

  const next = () => {
    if (st.step >= 7) { window.location.assign('/profile#rooms'); return; }
    const err = validate();
    if (err) { setError(err); return; }
    if (st.view) {
      // Looking only: skip straight back to the finished design.
      if (st.step < 4) set({ step: st.step + 1 });
      else set({ step: Math.max(6, st.reached), view: false });
      return;
    }
    const n = st.step + 1;
    // TODO(Person 4): entering step 5 starts the design route (SSE) with the confirmed inputs.
    set({ step: n, reached: Math.max(st.reached, n), work: n === 5 && st.reached < 5 ? 0 : st.work });
  };

  const back = () => goTo(st.step - 1);

  const props: StepProps = { st, set, lang, openChat: () => setChat(true) };

  return (
    <div className={s.page} dir={dir} lang={lang}>
      <header className={s.header}>
        <div className={s.headStart}>
          <a href="/" className={s.logo} aria-label="Ghurfa"><span className={s.logoAr}>غرفة</span><span className={s.logoEn}>Ghurfa</span></a>
          <a href="/profile#rooms" className={s.roomName}>{st.name[lang]}</a>
        </div>
        <div className={s.headEnd}>
          <span className={s.saved}><span className={s.savedDot} aria-hidden="true" />{t('saved')}</span>
          <button type="button" className={s.ghostBtn} onClick={toggle}>{c('langBtn')}</button>
          <a href="/profile#account" className={s.avatar} aria-label={c('account')}>أ</a>
        </div>
      </header>

      <div className={s.body}>
        <nav aria-label={t('stepsLabel')} className={s.rail}>
          {labels.map((label, i) => {
            const n = i + 1;
            const cur = n === st.step;
            const locked = n > st.reached;
            const done = !cur && !locked;
            return (
              <button
                key={n}
                type="button"
                className={`${s.railItem} ${cur ? s.railCur : done ? s.railDone : s.railLocked}`}
                onClick={() => goTo(n)}
                disabled={locked}
                aria-current={cur ? 'step' : undefined}
              >
                <span className={s.railDash} />
                <span className={s.railText}>
                  <span className={s.railNum}>{String(n).padStart(2, '0')}</span>
                  <span className={s.railLabel}>{label}</span>
                </span>
              </button>
            );
          })}
        </nav>

        <main className={s.main}>
          {st.view && designed && SHAPES_DESIGN(st.step) && (
            <div className={s.viewBanner}>
              <span>{t('viewBanner')}</span>
              <button type="button" className={s.goldBtn} onClick={() => setPending(st.step)}>{t('rbEdit')}</button>
            </div>
          )}

          <div className={s.intro}>
            <p className={s.eyebrow}>{t('stepOf', { step: st.step, total: 7 })}</p>
            <h1 className={s.h1}>{(t.raw('titles') as string[])[st.step - 1]}</h1>
            <p className={s.sub}>{(t.raw('subs') as string[])[st.step - 1]}</p>
          </div>

          <fieldset className={s.stepBody} disabled={st.view && SHAPES_DESIGN(st.step)}>
            {st.step === 1 && <StepRoom {...props} />}
            {st.step === 2 && <StepOpenings {...props} />}
            {st.step === 3 && <StepQuestions {...props} />}
            {st.step === 4 && <StepTaste {...props} />}
            {st.step === 5 && <StepWork {...props} />}
            {st.step === 6 && <StepResult {...props} />}
            {st.step === 7 && <StepShopping {...props} />}
          </fieldset>

          {error && <p className={s.error} role="alert">{error}</p>}

          <div className={s.actions}>
            <button type="button" className={s.backBtn} onClick={back} disabled={st.step === 1}>{t('back')}</button>
            {!(st.step === 5 && st.work < 5) && (
              <button type="button" className={s.nextBtn} onClick={next}>{st.step === 7 ? t('finish') : t('next')}</button>
            )}
          </div>
        </main>
      </div>

      {pending != null && (
        <RebuildDialog
          stepLabel={labels[pending - 1]}
          onCancel={() => setPending(null)}
          onView={() => { set({ step: pending, view: true }); setPending(null); }}
          onEdit={() => {
            // Editing a finished design: later steps lock until the team designs again.
            // TODO(Person 4): this is where the old design is discarded / versioned on the backend.
            set({ step: pending, reached: pending, view: false, work: 0 });
            setPending(null);
          }}
        />
      )}

      <AssistantFab context={labels[st.step - 1]} open={chat} onOpenChange={setChat} />
    </div>
  );
}
