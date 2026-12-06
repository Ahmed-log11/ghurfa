'use client';

import { useEffect, useState } from 'react';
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

export default function Auth() {
  const { lang, dir, toggle } = useLang();
  const t = useTranslations('auth');
  const c = useTranslations('common');
  const errors = useTranslations('errors');
  const [mode, setMode] = useState<'in' | 'up'>('in');
  // A message key (form check) or an API error; both re-render in the current language.
  const [error, setError] = useState<FormError | ApiError | null>(null);
  const [busy, setBusy] = useState(false);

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
      setError(err instanceof ApiError ? err : new ApiError(0, 'unknown', String(err)));
      setBusy(false);
    }
  };

  const switchMode = (m: 'in' | 'up') => { setMode(m); setError(null); };

  return (
    <div className={s.page} dir={dir} lang={lang}>
      <aside className={s.visual}>
        <img src="/landing/band/cozy-room.webp" alt="" className={s.visualImg} />
        <div className={s.visualShade} />
        <a href="/" className={s.logo} aria-label="Ghurfa"><span className={s.logoAr}>غرفة</span><span className={s.logoEn}>Ghurfa</span></a>
        <p className={s.quote}>{t('quote')}</p>
        <span className={s.credit}>{t('credit')}</span>
      </aside>

      <main className={s.formSide}>
        <div className={s.top}>
          <a href="/" className={`${s.logo} ${s.logoPhone}`} aria-label="Ghurfa"><span className={s.logoAr}>غرفة</span><span className={s.logoEn}>Ghurfa</span></a>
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
              <span className={s.fieldTop}>
                {t('password')}
                {mode === 'in' && <a href="#" className={s.small} onClick={(e) => e.preventDefault()}>{t('forgot')}</a>}
              </span>
              <input name="password" type="password" dir="ltr" className={s.input} autoComplete={mode === 'in' ? 'current-password' : 'new-password'} />
              {mode === 'up' && <span className={s.small}>{t('pwHint')}</span>}
            </label>
            {error && <p className={s.error} role="alert">{typeof error === 'string' ? t(error) : errors(error.code)}</p>}
            <button type="submit" className={s.submit} disabled={busy}>{mode === 'in' ? t('submitIn') : t('submitUp')}</button>
          </form>

          <p className={s.switch}>
            {mode === 'in' ? t('switchIn') : t('switchUp')}{' '}
            <button type="button" onClick={() => switchMode(mode === 'in' ? 'up' : 'in')}>{mode === 'in' ? t('signUp') : t('signIn')}</button>
          </p>
        </div>
      </main>
    </div>
  );
}
