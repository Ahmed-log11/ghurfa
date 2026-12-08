'use client';

import { useEffect, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import { useSession, type Session } from './session';
import { signOut } from '@/lib/api';
import s from './nav.module.css';

type Lang = 'ar' | 'en';


const ROUTES = { signIn: '/signin', myRooms: '/profile#rooms', lists: '/profile#lists', account: '/profile#account' };

/** Sign out on the server, then go home. */
const onSignOut = (e: React.MouseEvent<HTMLAnchorElement>) => {
  e.preventDefault();
  signOut().finally(() => window.location.assign('/'));
};
const SECTIONS = ['how', 'rooms', 'rules'] as const;

/**
 * Nav B · "Measure line".
 * Signed out: a ruler under the bar fills as you scroll the page.
 * Signed in: the ruler becomes the 7 step dashes of the room in progress.
 */
export default function SiteNav({ lang, onLang, onStart, signedIn = false, active: activePage }: {
  lang: Lang; onLang: () => void; onStart: () => void;
  /** App screens: always the signed-in bar. */ signedIn?: boolean;
  /** Which signed-in link is the current page. */ active?: 'rooms' | 'lists';
}) {
  const t = useTranslations('nav');
  const session = useSession(signedIn);
  const [active, setActive] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [menu, setMenu] = useState(false);
  const fill = useRef<HTMLDivElement>(null);
  const menuWrap = useRef<HTMLDivElement>(null);

  // The account menu closes on a click outside it or on Escape (and after picking an item, below).
  useEffect(() => {
    if (!menu) return;
    const onDown = (e: PointerEvent) => { if (!menuWrap.current?.contains(e.target as Node)) setMenu(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setMenu(false); };
    document.addEventListener('pointerdown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('pointerdown', onDown); document.removeEventListener('keydown', onKey); };
  }, [menu]);
  const pick = () => setMenu(false);

  // Page progress → ruler fill (no re-render, just a style update)
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      const max = document.documentElement.scrollHeight - window.innerHeight;
      const p = max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0;
      if (fill.current) fill.current.style.transform = `scaleX(${p})`;
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, []);

  // Which section is on screen → underline its link
  useEffect(() => {
    const els = SECTIONS.map((id) => document.getElementById(id)).filter(Boolean) as HTMLElement[];
    const inView = new Set<string>();
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((e) => { if (e.isIntersecting) inView.add(e.target.id); else inView.delete(e.target.id); });
        // Nothing in the middle band (e.g. the hero) → no link underlined
        setActive(SECTIONS.find((id) => inView.has(id)) ?? null);
      },
      { rootMargin: '-45% 0px -50% 0px' },
    );
    els.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    document.body.style.overflow = open ? 'hidden' : '';
    return () => { document.body.style.overflow = ''; };
  }, [open]);

  return (
    <>
    <header className={signedIn ? `${s.nav} ${s.navSolid}` : s.nav}>
      <div className={s.bar}>
        <a href="/" className={s.logo} aria-label="LamH">
          <img src="/brand/lamh-mark.png" alt="" className={s.logoMark} />
          <span className={s.logoEn}>LamH</span>
        </a>

        <nav className={s.links} aria-label={t('menu')}>
          {session ? (
            <>
              <a href={ROUTES.myRooms} className={activePage === 'rooms' ? `${s.link} ${s.linkOn}` : s.link}>
                {t('myRooms')} <span className={s.count}>{session.roomCount}</span>
              </a>
              <a href={ROUTES.lists} className={activePage === 'lists' ? `${s.link} ${s.linkOn}` : s.link}>{t('lists')}</a>
            </>
          ) : (
            SECTIONS.map((id) => (
              <a key={id} href={`#${id}`} className={active === id ? `${s.link} ${s.linkOn}` : s.link}>{t(id)}</a>
            ))
          )}
        </nav>

        <div className={s.actions}>
          {session ? (
            <>
              {session.current ? (
                <a href={`/design?room=${session.current.id}&step=${session.current.step}`} className={s.resume}>
                  <span className={s.thumb} aria-hidden="true" />
                  <span>{t('resume')} {session.current.name[lang]} {lang === 'ar' ? '←' : '→'}</span>
                </a>
              ) : (
                <button type="button" className={s.cta} onClick={onStart}>{t('newRoom')}</button>
              )}
              <button type="button" className={s.lang} onClick={onLang}>{t('lang')}</button>
              <div className={s.avatarWrap} ref={menuWrap}>
                <button type="button" className={s.avatar} aria-haspopup="menu" aria-expanded={menu} aria-label={t('account')} onClick={() => setMenu(!menu)}>
                  {session.initial}
                </button>
                {menu && (
                  <div className={s.dropdown} role="menu">
                    <a role="menuitem" href={ROUTES.myRooms} onClick={pick}>{t('myRooms')}</a>
                    <a role="menuitem" href={ROUTES.lists} onClick={pick}>{t('lists')}</a>
                    <button role="menuitem" type="button" onClick={() => { pick(); onStart(); }}>{t('newRoom')}</button>
                    <a role="menuitem" href={ROUTES.account} onClick={pick}>{t('account')}</a>
                    <hr />
                    <a role="menuitem" href="/" onClick={(e) => { pick(); onSignOut(e); }}>{t('signOut')}</a>
                  </div>
                )}
              </div>
            </>
          ) : (
            <>
              <button type="button" className={s.lang} onClick={onLang}>{t('lang')}</button>
              <a href={ROUTES.signIn} className={s.signIn}>{t('signIn')}</a>
              {/* ctaGuest: on phone this one hides and the sign-in link shows instead (nav.module.css) */}
              <button type="button" className={`${s.cta} ${s.ctaGuest}`} onClick={onStart}>{t('cta')}</button>
            </>
          )}
          <button type="button" className={s.burger} aria-label={t('menu')} aria-expanded={open} onClick={() => setOpen(true)}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16" /></svg>
          </button>
        </div>
      </div>

      <Ruler session={session} fillRef={fill} t={t} />
    </header>

      {/* Outside the header: the header's blur would trap a fixed panel inside the bar */}
      {open && (
        <div className={s.sheet} role="dialog" aria-modal="true" aria-label={t('menu')}>
          <button type="button" className={s.sheetClose} onClick={() => setOpen(false)}>{t('close')}</button>
          <div className={s.sheetLinks}>
            {session ? (
              <>
                <a href={ROUTES.myRooms}>{t('myRooms')} <span className={s.count}>{session.roomCount}</span></a>
                <a href={ROUTES.lists}>{t('lists')}</a>
                <a href={ROUTES.account}>{t('account')}</a>
              </>
            ) : (
              SECTIONS.map((id) => <a key={id} href={`#${id}`} onClick={() => setOpen(false)}>{t(id)}</a>)
            )}
          </div>
          <div className={s.sheetActions}>
            <button type="button" className={s.lang} onClick={onLang}>{t('lang')}</button>
            {session ? <a href="/" className={s.signIn} onClick={onSignOut}>{t('signOut')}</a> : <a href={ROUTES.signIn} className={s.signIn}>{t('signIn')}</a>}
          </div>
        </div>
      )}
    </>
  );
}

function Ruler({ session, fillRef, t }: { session: Session | null; fillRef: React.RefObject<HTMLDivElement | null>; t: ReturnType<typeof useTranslations<'nav'>> }) {
  if (session?.current) {
    const { step } = session.current;
    return (
      <div className={s.dashes} role="img" aria-label={t('stepOf', { step, total: 7 })}>
        {Array.from({ length: 7 }, (_, i) => (
          <span key={i} className={i < step ? s.dashOn : s.dash} />
        ))}
      </div>
    );
  }
  return (
    <div className={s.ruler} aria-hidden="true">
      <div className={s.ticks} />
      <div ref={fillRef} className={s.rulerFill} />
    </div>
  );
}
