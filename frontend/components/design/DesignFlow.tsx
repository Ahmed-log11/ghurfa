'use client';

import { useEffect, useState } from 'react';
import { useTranslations } from 'next-intl';
import AssistantFab from '@/components/app/AssistantFab';
import { useLang } from '@/components/app/useLang';
import { ApiError, createRoom, errorText, getRoom, uploadPhotos } from '@/lib/api';
// Screen 2 (Basma)
import { saveOpenings } from '@/lib/api';
// Assist (Ahmed)
import type { AssistScreen } from '@/lib/api';
// Screen 3 (Raghad)
import { saveIntake } from '@/lib/api';
import { initialState, isMockRoom, ROOM_TYPES, stateFromRoom, TYPE_NAMES, WALLS, type FlowState } from './state';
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
  /** Screen 6 (Raghad): opens the assistant to edit the design, with an optional text in its input */
  askEdit: (text?: string) => void;
};

/** Steps 1–4 shape the design; once it exists, editing them rebuilds it. */
const SHAPES_DESIGN = (n: number) => n <= 4;

// Only used for the qibla direction (POST /rooms). Riyadh for now; later: ask the browser for the location.
const RIYADH = { lat: 24.7136, lng: 46.6753 };

// Assist (Ahmed): step n → the stable screen key sent to POST /assist.
const STEP_SCREENS: AssistScreen[] = ['setup', 'openings', 'questions', 'taste', 'work', 'result', 'shopping'];

/** Width and length: backend RoomInfo limits. Height: frontend only (the backend needs > 0). */
const DIM_RANGES: [number, number][] = [[150, 1500], [150, 1500], [200, 600]];

export default function DesignFlow() {
  const { lang, dir, toggle } = useLang();
  const t = useTranslations('design');
  const c = useTranslations('common');
  const nav = useTranslations('nav');
  const labels = t.raw('labels') as string[];
  const [st, setSt] = useState<FlowState | null>(null);
  const [pending, setPending] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [chat, setChat] = useState(false);
  // Screen 6 (Raghad): text for the assistant's input ("Swap the Bed for another one")
  const [prefill, setPrefill] = useState<{ text: string } | undefined>();
  const [loadErr, setLoadErr] = useState<unknown>(null);
  /** a backend call is running: no double submit, step inputs locked */
  const [busy, setBusy] = useState(false);
  /** the room scout's "add a photo" message; shown once, the next Next goes on anyway */
  const [warning, setWarning] = useState<string | null>(null);

  // ?room=bedroom&step=3 (links from the profile). Read once on the client.
  // A sample room or 'new' starts from the mock; a real id (room_…) is loaded from the backend.
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const room = q.get('room');
    const step = Number(q.get('step')) || null;
    if (isMockRoom(room)) { setSt(initialState(room, step)); return; }
    const ctrl = new AbortController();
    getRoom(room!, ctrl.signal)
      .then((r) => setSt(stateFromRoom(r, step)))
      .catch((e) => { if (!ctrl.signal.aborted) setLoadErr(e); });
    return () => ctrl.abort();
  }, []);

  // Keep the URL in step with the screen, so refresh and back links land here.
  useEffect(() => {
    if (!st) return;
    const url = `/design?room=${st.roomId}&step=${st.step}`;
    window.history.replaceState(null, '', url);
    window.scrollTo({ top: 0 });
  }, [st?.step, st?.roomId]); // eslint-disable-line react-hooks/exhaustive-deps

  if (loadErr) {
    return (
      <div className={s.page} dir={dir} lang={lang}>
        <main className={s.main}>
          <p className={s.error} role="alert">{errorText(loadErr, lang)}</p>
          <a href="/profile#rooms" className={s.backBtn}>{nav('myRooms')}</a>
        </main>
      </div>
    );
  }
  if (!st) return <div className={s.page} />;

  const set = (patch: Partial<FlowState>) => { setError(null); setWarning(null); setSt((cur) => (cur ? { ...cur, ...patch } : cur)); };
  const designed = st.reached >= 6;
  /** A new room or one from the backend; the sample rooms (bedroom/living/majlis) stay mock. */
  const live = st.roomId === 'new' || st.backendRoom != null;

  /** Go to a step, asking first if that would touch a finished design. */
  const goTo = (n: number) => {
    if (st.designRunning) return; // Screen 5 (Ahmed): no leaving step 5 while the design runs
    if (n === st.step || n < 1 || n > st.reached) return;
    if (designed && SHAPES_DESIGN(n) && !st.view) { setPending(n); return; }
    set({ step: n, view: st.view && SHAPES_DESIGN(n) });
  };

  const validate = (): string | null => {
    if (st.view) return null;
    if (st.step === 1) {
      if (st.dims.some((d, i) => !(d >= DIM_RANGES[i][0] && d <= DIM_RANGES[i][1]))) return t('dimsError');
      if (st.photos.length < 2) return t('photosError');
      if (live && !st.backendRoom && !ROOM_TYPES[st.type]) return t('typeError');
    }
    if (st.step === 2 && !st.backendRoom && st.openings.some((o) => !o.confirmed)) return t('openingsError'); // Screen 2 (Basma): mock rooms only
    // Screen 4 (Ahmed): palette and images are saved when picked/added (StepTaste), so Continue only checks.
    if (st.step === 4 && st.backendRoom) {
      if (st.tasteBusy) return t('tasteBusyError');
      if (st.paletteSaved == null) return t('palError');
    }
    return null;
  };

  /**
   * Step 1 → backend: create the room (once), then upload only the photos not uploaded yet.
   * Resolves true to go on to step 2, false to stay (warning shown). Throws ApiError.
   */
  const saveStep1 = async (): Promise<boolean> => {
    let room = st.backendRoom;
    if (!room) {
      const type = ROOM_TYPES[st.type]!; // checked in validate()
      const [width_cm, length_cm, height_cm] = st.dims;
      room = await createRoom({ type, width_cm, length_cm, height_cm, ...RIYADH });
      // Saved right away: if the upload fails, a retry must not create a second room.
      set({ backendRoom: room, roomId: room.id, name: TYPE_NAMES[type] });
    }
    const todo = st.photoFiles.flatMap((f, i) => (f ? [i] : []));
    if (todo.length === 0) return true; // second Next after a warning, or nothing new
    const res = await uploadPhotos(room.id, todo.map((i) => st.photoFiles[i]!), todo.map((i) => WALLS[i]));
    // The answer has no photos list; backendRoom.photos is refreshed by GET /rooms/{id} on reload.
    set({ backendRoom: { ...room, openings: res.openings }, photoFiles: st.photoFiles.map(() => null) });
    if (res.needs_more_photos) {
      // Kept in English (the backend's text); Arabic shows our own text, see the warning below.
      setWarning(res.message ?? new ApiError(0, 'low_confidence', '').text('en'));
      return false;
    }
    return true;
  };

  // Screen 2 (Basma)
  /** Step 2 → backend: save the user's list of openings (all count as confirmed). Throws ApiError. */
  const saveStep2 = async (): Promise<boolean> => {
    const room = st.backendRoom;
    if (!room || st.openingsDraft == null) return true;
    const saved = await saveOpenings(room.id, st.openingsDraft);
    set({ backendRoom: { ...room, openings: saved }, openingsDraft: saved });
    return true;
  };

  // Screen 3 (Raghad)
  /** Step 3 → backend: save the taps (option indices + budget). Throws ApiError. */
  const saveStep3 = async (): Promise<void> => {
    const room = st.backendRoom!;
    const res = await saveIntake(room.id, { who: st.who, budget: st.budget, priorities: st.prios });
    set({ backendRoom: { ...room, intake: res.intake } });
  };

  const next = async () => {
    if (busy) return;
    if (st.step >= 7) { window.location.assign('/profile#rooms'); return; }
    const err = validate();
    if (err) { setError(err); return; }
    if (st.view) {
      // Looking only: skip straight back to the finished design.
      if (st.step < 4) set({ step: st.step + 1 });
      else set({ step: Math.max(6, st.reached), view: false });
      return;
    }
    if (st.step === 1 && live) {
      setBusy(true);
      setError(null);
      setWarning(null);
      try {
        if (!(await saveStep1())) return;
      } catch (e) {
        setError(errorText(e, lang));
        return;
      } finally {
        setBusy(false);
      }
    }
    // Screen 2 (Basma)
    if (st.step === 2 && st.backendRoom) {
      setBusy(true);
      setError(null);
      try {
        if (!(await saveStep2())) return;
      } catch (e) {
        setError(errorText(e, lang));
        return;
      } finally {
        setBusy(false);
      }
    }
    // Screen 3 (Raghad): same busy / error handling as step 1.
    if (st.step === 3 && st.backendRoom) {
      setBusy(true);
      setError(null);
      try {
        await saveStep3();
      } catch (e) {
        setError(errorText(e, lang));
        return;
      } finally {
        setBusy(false);
      }
    }
    const n = st.step + 1;
    // TODO(Person 4): entering step 5 starts the design route (SSE) with the confirmed inputs.
    set({ step: n, reached: Math.max(st.reached, n), work: n === 5 && st.reached < 5 ? 0 : st.work });
  };

  const back = () => goTo(st.step - 1);

  const props: StepProps = {
    st, set, lang, openChat: () => setChat(true),
    // Screen 6 (Raghad)
    askEdit: (text = '') => { setPrefill({ text }); setChat(true); },
  };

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
                disabled={locked || st.designRunning /* Screen 5 (Ahmed) */}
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

          <fieldset className={s.stepBody} disabled={busy || (st.view && SHAPES_DESIGN(st.step))}>
            {st.step === 1 && <StepRoom {...props} />}
            {st.step === 2 && <StepOpenings {...props} />}
            {st.step === 3 && <StepQuestions {...props} />}
            {st.step === 4 && <StepTaste {...props} />}
            {st.step === 5 && <StepWork {...props} />}
            {st.step === 6 && <StepResult {...props} />}
            {st.step === 7 && <StepShopping {...props} />}
          </fieldset>

          {error && <p className={s.error} role="alert">{error}</p>}
          {warning && (
            <div className={s.viewBanner} role="status">
              <span>{lang === 'ar' ? t('photoWarn') : warning}</span>
              <span className={s.small}>{t('photoWarnHint')}</span>
            </div>
          )}

          <div className={s.actions}>
            <button type="button" className={s.backBtn} onClick={back} disabled={st.step === 1 || busy || st.designRunning /* Screen 5 (Ahmed) */}>{t('back')}</button>
            {!(st.step === 5 && st.work < 5) && (
              <button type="button" className={s.nextBtn} onClick={next} disabled={busy} aria-busy={busy}>
                {busy ? t('saving') : st.step === 7 ? t('finish') : t('next')}
              </button>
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

      <AssistantFab context={labels[st.step - 1]} screen={STEP_SCREENS[st.step - 1]} roomId={st.backendRoom?.id} open={chat} onOpenChange={setChat}
        // Screen 6 (Raghad): on the finished design the assistant edits it (POST /edit, then the user's yes)
        edit={st.step === 6 && st.backendRoom ? { room: st.backendRoom, onRoom: (r) => set({ backendRoom: r }) } : undefined}
        prefill={prefill} />
    </div>
  );
}
