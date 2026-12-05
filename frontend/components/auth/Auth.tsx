'use client';

import { useEffect, useState } from 'react';
import { useLang } from '@/components/app/useLang';
import s from './auth.module.css';

const COPY = {
  ar: {
    langBtn: 'EN', signIn: 'دخول', signUp: 'حساب جديد', modes: 'طريقة الدخول',
    titleIn: 'هلا فيك من جديد.', titleUp: 'خلنا نصمم غرفتك.',
    subIn: 'كمّل غرفك من المكان اللي وقفت فيه.', subUp: 'حساب واحد يحفظ غرفك وقوائم الشراء.',
    name: 'الاسم', email: 'الإيميل', password: 'كلمة المرور', forgot: 'نسيت كلمة المرور؟',
    submitIn: 'دخول', submitUp: 'أنشئ الحساب', pwHint: '٨ أحرف على الأقل.',
    errEmail: 'اكتب إيميل صحيح.', errPw: 'كلمة المرور لازم تكون ٨ أحرف على الأقل.', errName: 'اكتب اسمك.',
    switchIn: 'ما عندك حساب؟', switchUp: 'عندك حساب؟', quote: 'من المتر إلى غرفة جاهزة، بقطع حقيقية من متاجر سعودية.',
    credit: 'صورة: Clay Banks على Unsplash',
  },
  en: {
    langBtn: 'عربي', signIn: 'Sign in', signUp: 'Create account', modes: 'Sign in or sign up',
    titleIn: 'Welcome back.', titleUp: "Let's design your room.",
    subIn: 'Pick up your rooms where you left them.', subUp: 'One account keeps your rooms and shopping lists.',
    name: 'Name', email: 'Email', password: 'Password', forgot: 'Forgot password?',
    submitIn: 'Sign in', submitUp: 'Create account', pwHint: 'At least 8 characters.',
    errEmail: 'Enter a valid email.', errPw: 'Password must be at least 8 characters.', errName: 'Enter your name.',
    switchIn: 'No account yet?', switchUp: 'Already have an account?', quote: 'From a tape measure to a finished room, with real pieces from Saudi stores.',
    credit: 'Photo: Clay Banks on Unsplash',
  },
};

export default function Auth() {
  const { lang, dir, toggle } = useLang();
  const t = COPY[lang];
  const [mode, setMode] = useState<'in' | 'up'>('in');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (new URLSearchParams(window.location.search).get('mode') === 'up') setMode('up');
  }, []);

  const submit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const name = String(f.get('name') ?? '').trim();
    const email = String(f.get('email') ?? '').trim();
    const pw = String(f.get('password') ?? '');
    if (mode === 'up' && !name) return setError(t.errName);
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return setError(t.errEmail);
    if (pw.length < 8) return setError(t.errPw);
    setError(null);
    setBusy(true);
    // TODO(Ahmed): POST /auth/signin or /auth/signup (not in docs/API.md yet), then keep the session.
    window.setTimeout(() => window.location.assign('/profile'), 400);
  };

  const switchMode = (m: 'in' | 'up') => { setMode(m); setError(null); };

  return (
    <div className={s.page} dir={dir} lang={lang}>
      <aside className={s.visual}>
        <img src="/landing/band/cozy-room.webp" alt="" className={s.visualImg} />
        <div className={s.visualShade} />
        <a href="/" className={s.logo} aria-label="Ghurfa"><span className={s.logoAr}>غرفة</span><span className={s.logoEn}>Ghurfa</span></a>
        <p className={s.quote}>{t.quote}</p>
        <span className={s.credit}>{t.credit}</span>
      </aside>

      <main className={s.formSide}>
        <div className={s.top}>
          <a href="/" className={`${s.logo} ${s.logoPhone}`} aria-label="Ghurfa"><span className={s.logoAr}>غرفة</span><span className={s.logoEn}>Ghurfa</span></a>
          <button type="button" className={s.lang} onClick={toggle}>{t.langBtn}</button>
        </div>

        <div className={s.box}>
          <div className={s.tabs} role="tablist" aria-label={t.modes}>
            <button type="button" role="tab" aria-selected={mode === 'in'} onClick={() => switchMode('in')}>{t.signIn}</button>
            <button type="button" role="tab" aria-selected={mode === 'up'} onClick={() => switchMode('up')}>{t.signUp}</button>
          </div>

          <div>
            <h1 className={s.h1}>{mode === 'in' ? t.titleIn : t.titleUp}</h1>
            <p className={s.sub}>{mode === 'in' ? t.subIn : t.subUp}</p>
          </div>

          <form className={s.form} onSubmit={submit} noValidate>
            {mode === 'up' && (
              <label className={s.field}>{t.name}<input name="name" className={s.input} autoComplete="name" /></label>
            )}
            <label className={s.field}>{t.email}<input name="email" type="email" dir="ltr" className={s.input} autoComplete="email" /></label>
            <label className={s.field}>
              <span className={s.fieldTop}>
                {t.password}
                {mode === 'in' && <a href="#" className={s.small} onClick={(e) => e.preventDefault()}>{t.forgot}</a>}
              </span>
              <input name="password" type="password" dir="ltr" className={s.input} autoComplete={mode === 'in' ? 'current-password' : 'new-password'} />
              {mode === 'up' && <span className={s.small}>{t.pwHint}</span>}
            </label>
            {error && <p className={s.error} role="alert">{error}</p>}
            <button type="submit" className={s.submit} disabled={busy}>{mode === 'in' ? t.submitIn : t.submitUp}</button>
          </form>

          <p className={s.switch}>
            {mode === 'in' ? t.switchIn : t.switchUp}{' '}
            <button type="button" onClick={() => switchMode(mode === 'in' ? 'up' : 'in')}>{mode === 'in' ? t.signUp : t.signIn}</button>
          </p>
        </div>
      </main>
    </div>
  );
}
