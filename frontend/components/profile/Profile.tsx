'use client';

import { useEffect, useState } from 'react';
import { useTranslations } from 'next-intl';
import SiteNav from '@/components/nav/SiteNav';
import AssistantFab from '@/components/app/AssistantFab';
import { useLang } from '@/components/app/useLang';
import { sar } from '@/components/app/mock';
import { removeRoom, ROOM_NAMES, signInUrl, useAccount } from '@/components/nav/session';
import { ApiError, deleteRoom, renderImageUrl, signOut, type RoomSummary } from '@/lib/api';
import s from './profile.module.css';

/** Card picture by room type: shown for rooms with no render, while the render loads, and if it fails. */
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


/**
 * The room's latest render as an object URL (the image route needs the sign-in token, so it
 * cannot be a plain src), or null: no render, still loading, or failed. Revoked on unmount.
 */
function useCover(roomId: string, renderId: string | null): string | null {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    setUrl(null);
    if (!renderId) return;
    const ctrl = new AbortController();
    let made: string | null = null;
    renderImageUrl(roomId, renderId, ctrl.signal)
      .then((u) => {
        if (ctrl.signal.aborted) URL.revokeObjectURL(u);
        else { made = u; setUrl(u); }
      })
      .catch(() => {}); // the template picture stays
    return () => { ctrl.abort(); if (made) URL.revokeObjectURL(made); };
  }, [roomId, renderId]);
  return url;
}

/** The render if loaded, else the template; a render that will not draw falls back to the template. */
function RoomImg({ r, alt, className }: { r: RoomSummary; alt: string; className: string }) {
  const cover = useCover(r.id, r.cover_render_id);
  const [broken, setBroken] = useState<string | null>(null);
  const src = cover && cover !== broken ? cover : ROOM_IMG[r.type];
  return <img src={src} alt={alt} className={className} onError={() => { if (src === cover) setBroken(cover); }} />;
}

// A text button with the .link look (profile.module.css has no button style for it).
const TEXT_BTN: React.CSSProperties = { background: 'none', border: 0, fontFamily: 'inherit', cursor: 'pointer' };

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
                <RoomImg r={r} alt="" className={s.listImg} />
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
  const errors = useTranslations('errors');
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const stepNames = useTranslations('design').raw('labels') as string[];
  const done = r.step === 7;
  const name = ROOM_NAMES[r.type][lang];
  const href = done ? `/design?room=${r.id}&step=6` : `/design?room=${r.id}&step=${r.step}`;

  // DELETE, then drop the room everywhere (this list, shopping lists, the nav's "Continue").
  const remove = async () => {
    setBusy(true);
    setError(null);
    try {
      await deleteRoom(r.id);
      removeRoom(r.id);
    } catch (e) {
      const err = e instanceof ApiError ? e : new ApiError(0, 'unknown', String(e));
      if (err.code === 'room_not_found') return removeRoom(r.id); // already gone
      setError(err);
      setBusy(false);
    }
  };

  return (
    <article className={s.roomCard}>
      <div className={s.roomImgWrap}>
        <RoomImg r={r} alt={name} className={s.roomImg} />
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
        <div className={s.roomTop}>
          <a href={href} className={s.link}>{done ? t('openRoom') : t('continue')}</a>
          {!asking && (
            <button type="button" className={s.link} style={{ ...TEXT_BTN, color: 'var(--ink-soft)', fontWeight: 400 }}
              aria-label={t('deleteAria', { name })} onClick={() => setAsking(true)}>{t('delete')}</button>
          )}
        </div>
        {asking && (
          <div role="group" aria-label={t('deleteAsk')} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <span className={s.sub}>{t('deleteAsk')}</span>
            <div style={{ display: 'flex', gap: 18 }}>
              <button type="button" className={s.link} style={TEXT_BTN} disabled={busy} aria-busy={busy} onClick={remove}>
                {busy ? t('deleting') : t('deleteYes')}
              </button>
              <button type="button" className={s.link} style={{ ...TEXT_BTN, color: 'var(--ink-soft)' }} disabled={busy}
                onClick={() => { setAsking(false); setError(null); }}>{t('cancel')}</button>
            </div>
          </div>
        )}
        {error && <p className={s.sub} role="alert" style={{ margin: 0 }}>{errors(error.code)}</p>}
      </div>
    </article>
  );
}
