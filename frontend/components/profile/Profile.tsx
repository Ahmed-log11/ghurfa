'use client';

import { useEffect } from 'react';
import { useTranslations } from 'next-intl';
import SiteNav from '@/components/nav/SiteNav';
import AssistantFab from '@/components/app/AssistantFab';
import { useLang } from '@/components/app/useLang';
import { sar } from '@/components/app/mock';
import { ROOM_NAMES, signInUrl, useAccount } from '@/components/nav/session';
import { ApiError, signOut, type RoomSummary } from '@/lib/api';
import s from './profile.module.css';

/** Card picture by room type until rooms have their own photo or render in the list. */
const ROOM_IMG: Record<RoomSummary['type'], string> = {
  bedroom: '/landing/rooms/bedroom.webp',
  majlis: '/landing/band/cozy-room.webp',
};

const since = (iso: string, lang: 'ar' | 'en') =>
  new Intl.DateTimeFormat(lang === 'ar' ? 'ar-SA-u-ca-gregory' : 'en-US', { month: 'long', year: 'numeric' }).format(new Date(iso));

/** Sign out on the server, then go home. */
const onSignOut = (e: React.MouseEvent<HTMLAnchorElement>) => {
  e.preventDefault();
  signOut().finally(() => window.location.assign('/'));
};


export default function Profile() {
  const { lang, dir, setLang, toggle } = useLang();
  const t = useTranslations('profile');
  const errors = useTranslations('errors');
  const account = useAccount();

  // Signed out (or the token expired): sign in, then come back here.
  useEffect(() => {
    if (account.status === 'signedOut') window.location.replace(signInUrl());
  }, [account.status]);

  const user = account.status === 'signedIn' ? account.user : null;
  const rooms = account.status === 'signedIn' ? account.rooms : [];
  const finished = rooms.filter((r) => r.step === 7);
  const stats = [
    [rooms.length, t('rooms')],
    [finished.length, t('lists')],
    [rooms.length - finished.length, t('wip')],
  ] as const;

  return (
    <div className={s.page} dir={dir} lang={lang}>
      <SiteNav lang={lang} onLang={toggle} onStart={() => window.location.assign('/design')} signedIn active="rooms" />

      <main className={s.main}>
        <section className={s.head}>
          <div className={s.who}>
            <div className={s.avatar} aria-hidden="true">{user ? (user.name.trim()[0] ?? '?').toUpperCase() : ''}</div>
            <div>
              <h1 className={s.h1}>{t('hello', { name: user?.name ?? '' })}</h1>
              {user && <p className={s.sub}>{user.email} · {t('since', { date: since(user.created_at, lang) })}</p>}
              {account.status === 'error' && <p className={s.sub} role="alert">{errors(account.error instanceof ApiError ? account.error.code : 'unknown')}</p>}
            </div>
          </div>
          <div className={s.stats}>
            {stats.map(([v, l]) => (
              <div key={l} className={s.stat}><span className={s.statNum}>{v}</span><span className={s.sub}>{l}</span></div>
            ))}
          </div>
        </section>

        <section id="rooms" className={s.section}>
          <div className={s.sectionHead}>
            <h2 className={s.h2}>{t('myRooms')}</h2>
            <a href="/design" className={s.darkBtn}>{t('newRoom')}</a>
          </div>
          <div className={s.grid}>
            {rooms.map((r) => <RoomCard key={r.id} r={r} lang={lang} />)}
            <a href="/design" className={s.newCard}>
              <span className={s.plus} aria-hidden="true">+</span>
              <span>{t('newRoomCard')}</span>
            </a>
          </div>
        </section>

        <section id="lists" className={s.section}>
          <h2 className={s.h2}>{t('listsTitle')}</h2>
          <div className={s.box}>
            {finished.map((r) => (
              <div key={r.id} className={s.listRow}>
                <img src={ROOM_IMG[r.type]} alt="" className={s.listImg} />
                <div className={s.listText}>
                  <span className={s.strong}>{ROOM_NAMES[r.type][lang]}</span>
                  <span className={s.sub}>{t('size', { w: r.width_cm, l: r.length_cm })}</span>
                </div>
                {r.total_sar != null && <span className={s.money}>{sar(r.total_sar, lang)}</span>}
                <a href={`/design?room=${r.id}&step=7`} className={s.link}>{t('openList')}</a>
              </div>
            ))}
            {account.status === 'signedIn' && finished.length === 0 && <p className={s.note}>{t('noLists')}</p>}
          </div>
          <p className={s.note}>{t('sample')}</p>
        </section>

        <section id="account" className={s.section}>
          <h2 className={s.h2}>{t('account')}</h2>
          <div className={s.accountGrid}>
            <div className={s.card}>
              {/* Read-only: the API has no "update profile" endpoint yet. */}
              <label className={s.field}>{t('name')}<input className={s.input} value={user?.name ?? ''} readOnly /></label>
              <label className={s.field}>{t('email')}<input className={s.input} type="email" dir="ltr" value={user?.email ?? ''} readOnly /></label>
            </div>
            <div className={s.card}>
              <div className={s.row}>
                <span>{t('language')}</span>
                <div className={s.segment} role="group" aria-label={t('language')}>
                  <button type="button" aria-pressed={lang === 'ar'} onClick={() => setLang('ar')}>عربي</button>
                  <button type="button" aria-pressed={lang === 'en'} onClick={() => setLang('en')}>English</button>
                </div>
              </div>
              <a href="/" className={s.signOut} onClick={onSignOut}>{t('signOut')}</a>
            </div>
          </div>
        </section>
      </main>

      <AssistantFab context={t('screen')} screen="profile" />
    </div>
  );
}

function RoomCard({ r, lang }: { r: RoomSummary; lang: 'ar' | 'en' }) {
  const t = useTranslations('profile');
  const stepNames = useTranslations('design').raw('labels') as string[];
  const done = r.step === 7;
  const name = ROOM_NAMES[r.type][lang];
  const href = done ? `/design?room=${r.id}&step=6` : `/design?room=${r.id}&step=${r.step}`;
  return (
    <article className={s.roomCard}>
      <div className={s.roomImgWrap}>
        <img src={ROOM_IMG[r.type]} alt={name} className={s.roomImg} />
        <span className={done ? s.badge : `${s.badge} ${s.badgeWip}`}>{done ? t('done') : t('inProgress')}</span>
      </div>
      <div className={s.roomBody}>
        <div className={s.roomTop}>
          <span className={s.roomName}>{name}</span>
          <span className={s.sub}>{t('size', { w: r.width_cm, l: r.length_cm })}</span>
        </div>
        <div className={s.dashes} role="img" aria-label={t('stepsAria', { step: r.step, total: 7 })}>
          {Array.from({ length: 7 }, (_, i) => (
            <span key={i} className={i < r.step ? (done ? s.dashDone : s.dashOn) : s.dash} />
          ))}
        </div>
        <div className={s.roomTop}>
          <span className={s.sub}>{done ? t('done') : `${t('inProgress')} · ${stepNames[r.step]}`}</span>
          {r.total_sar != null && <span className={s.money}>{sar(r.total_sar, lang)}</span>}
        </div>
        <a href={href} className={s.link}>{done ? t('openRoom') : t('continue')}</a>
      </div>
    </article>
  );
}
