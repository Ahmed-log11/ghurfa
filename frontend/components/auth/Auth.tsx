'use client';

import { useEffect, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import { useLang } from '@/components/app/useLang';
import { api, ApiError, setToken, type AuthResponse } from '@/lib/api';
import s from './auth.module.css';


type FormError = 'errEmail' | 'errPw' | 'errName';

/** Where to go after signing in: ?next=/design..., same-site paths only, else /profile. */
function nextPath(): string {
  const next = new URLSearchParams(window.location.search).get('next');
  return next && next.startsWith('/') && !next.startsWith('//') ? next : '/profile';
}

// ---------- Google sign-in (Google Identity Services, POST /auth/google) ----------

/** Empty = no Google button (the backend answers google_disabled anyway). */
const GOOGLE_CLIENT_ID = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID ?? '';

let gsiScript: Promise<void> | null = null;
/** Load https://accounts.google.com/gsi/client once per page. */
function loadGsi(): Promise<void> {
  gsiScript ??= new Promise<void>((resolve, reject) => {
    if (window.google?.accounts?.id) return resolve();
    const el = document.createElement('script');
    el.src = 'https://accounts.google.com/gsi/client';
    el.async = true;
    el.onload = () => resolve();
    el.onerror = () => { gsiScript = null; reject(new Error('Google sign-in script failed to load')); };
    document.head.appendChild(el);
  });
  return gsiScript;
}

// initialize() is called once; its callback forwards to the mounted Auth's handler.
let gsiReady = false;
let onGoogleCredential: ((credential: string) => void) | null = null;

export default function Auth() {
  const { lang, dir, toggle } = useLang();
  const t = useTranslations('auth');
  const c = useTranslations('common');
  const errors = useTranslations('errors');
  const [mode, setMode] = useState<'in' | 'up'>('in');
  // A message key (form check) or an API error; both re-render in the current language.
  const [error, setError] = useState<FormError | ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const googleRef = useRef<HTMLDivElement>(null);
  const [googleOff, setGoogleOff] = useState(!GOOGLE_CLIENT_ID);

  useEffect(() => {
    if (new URLSearchParams(window.location.search).get('mode') === 'up') setMode('up');
  }, []);

  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const name = String(f.get('name') ?? '').trim();
    const email = String(f.get('email') ?? '').trim();
    const pw = String(f.get('password') ?? '');
    if (mode === 'up' && !name) return setError('errName');
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return setError('errEmail');
    if (pw.length < 8) return setError('errPw');
    setError(null);
    setBusy(true);
    try {
      const res = mode === 'up'
        ? await api<AuthResponse>('/auth/signup', { method: 'POST', body: { name, email, password: pw } })
        : await api<AuthResponse>('/auth/signin', { method: 'POST', body: { email, password: pw } });
      setToken(res.token);
      window.location.assign(nextPath());
    } catch (err) {
      fail(err);
    }
  };

  const fail = (err: unknown) => {
    setError(err instanceof ApiError ? err : new ApiError(0, 'unknown', String(err)));
    setBusy(false);
  };

  // Same ending as the email flow: save the token, then go on.
  const google = async (credential: string) => {
    if (busy) return;
    setError(null);
    setBusy(true);
    try {
      const res = await api<AuthResponse>('/auth/google', { method: 'POST', body: { credential } });
      setToken(res.token);
      window.location.assign(nextPath());
    } catch (err) {
      fail(err);
    }
  };

  useEffect(() => {
    onGoogleCredential = google;
    return () => { onGoogleCredential = null; };
  });

  // (Re)draw the button for the current language and mode.
  useEffect(() => {
    if (googleOff) return;
    let live = true;
    loadGsi()
      .then(() => {
        const el = googleRef.current;
        const id = window.google?.accounts?.id;
        if (!live || !el || !id) return;
        if (!gsiReady) {
          id.initialize({ client_id: GOOGLE_CLIENT_ID, callback: (r) => onGoogleCredential?.(r.credential) });
          gsiReady = true;
        }
        el.replaceChildren();
        id.renderButton(el, {
          theme: 'filled_black',
          shape: 'pill',
          size: 'large',
          text: mode === 'up' ? 'signup_with' : 'signin_with',
          locale: lang,
          width: Math.min(400, el.clientWidth || 400),
        });
      })
      .catch(() => { if (live) setGoogleOff(true); }); // blocked or offline: email only
    return () => { live = false; };
  }, [lang, mode, googleOff]);

  const switchMode = (m: 'in' | 'up') => { setMode(m); setError(null); };

  return (
    <div className={s.page} dir={dir} lang={lang}>
      <aside className={s.visual}>
        <img src="/landing/band/cozy-room.webp" alt="" className={s.visualImg} />
        <div className={s.visualShade} />
        <a href="/" className={s.logo} aria-label="LamH"><img src="/brand/lamh-mark.png" alt="" className={s.logoMark} /><span className={s.logoEn}>LamH</span></a>
        <p className={s.quote}>{t('quote')}</p>
        <span className={s.credit}>{t('credit')}</span>
      </aside>

      <main className={s.formSide}>
        <div className={s.top}>
          <a href="/" className={`${s.logo} ${s.logoPhone}`} aria-label="LamH"><img src="/brand/lamh-mark.png" alt="" className={s.logoMark} /><span className={s.logoEn}>LamH</span></a>
          <button type="button" className={s.lang} onClick={toggle}>{c('langBtn')}</button>
        </div>

        <div className={s.box}>
          <div className={s.tabs} role="tablist" aria-label={t('modes')}>
            <button type="button" role="tab" aria-selected={mode === 'in'} onClick={() => switchMode('in')}>{t('signIn')}</button>
            <button type="button" role="tab" aria-selected={mode === 'up'} onClick={() => switchMode('up')}>{t('signUp')}</button>
          </div>

          <div>
            <h1 className={s.h1}>{mode === 'in' ? t('titleIn') : t('titleUp')}</h1>
            <p className={s.sub}>{mode === 'in' ? t('subIn') : t('subUp')}</p>
          </div>

          <form className={s.form} onSubmit={submit} noValidate>
            {mode === 'up' && (
              <label className={s.field}>{t('name')}<input name="name" className={s.input} autoComplete="name" /></label>
            )}
            <label className={s.field}>{t('email')}<input name="email" type="email" dir="ltr" className={s.input} autoComplete="email" /></label>
            <label className={s.field}>
              {t('password')}
              <input name="password" type="password" dir="ltr" className={s.input} autoComplete={mode === 'in' ? 'current-password' : 'new-password'} />
              {mode === 'up' && <span className={s.small}>{t('pwHint')}</span>}
            </label>
            {error && <p className={s.error} role="alert">{typeof error === 'string' ? t(error) : errors(error.code)}</p>}
            <button type="submit" className={s.submit} disabled={busy}>{mode === 'in' ? t('submitIn') : t('submitUp')}</button>
          </form>

          {!googleOff && (
            <>
              <div className={s.or} role="separator"><span>{t('or')}</span></div>
              <div ref={googleRef} className={s.google} />
            </>
          )}

          <p className={s.switch}>
            {mode === 'in' ? t('switchIn') : t('switchUp')}{' '}
            <button type="button" onClick={() => switchMode(mode === 'in' ? 'up' : 'in')}>{mode === 'in' ? t('signUp') : t('signIn')}</button>
          </p>
        </div>
      </main>
    </div>
  );
}
