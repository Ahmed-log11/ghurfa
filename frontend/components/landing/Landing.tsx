'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Journey from './Journey';
import RoomStory from './RoomStory';
import Gallery from './Gallery';
import SiteNav from '../nav/SiteNav';
import { copy, type Lang } from './content';
import { readTwist } from './twist';
import s from './landing.module.css';

// TODO: point this at screen 1 (room setup) once it exists.
const SETUP_ROUTE = '/design';

export default function Landing() {
  const [lang, setLang] = useState<Lang>('ar');
  const t = copy[lang];
  const router = useRouter();
  const dir = lang === 'ar' ? 'rtl' : 'ltr';

  useEffect(() => {
    const twist = readTwist();
    document.documentElement.dataset.twist = twist;
  }, []);

  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = dir;
  }, [lang, dir]);

  const start = () => router.push(SETUP_ROUTE);

  return (
    <div className={s.page} dir={dir} lang={lang}>
      <SiteNav lang={lang} onLang={() => setLang(lang === 'ar' ? 'en' : 'ar')} onStart={start} />

      <Journey t={t} lang={lang} onCta={start} />
      <RoomStory t={t} lang={lang} />
      <div className={s.light}>
        <Gallery t={t} lang={lang} />
      </div>

      <section id="rules" className={s.section}>
        <p className={s.eyebrow}>{t.rulesTitle}</p>
        <h2 className={s.sectionTitle}>{t.rulesHeading}</h2>
        <div className={s.cards}>
          {t.rules.map((r) => (
            <article key={r.t} className={s.card}>
              <span className={s.cardKey}>{r.k}</span>
              <h3 className={s.cardTitle}>{r.t}</h3>
              <p className={s.cardBody}>{r.b}</p>
            </article>
          ))}
        </div>
      </section>

      {/* Photo band: the last push before the CTA */}
      <section className={s.band} aria-label={t.finalTitle}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/landing/band/cozy-room.webp" alt="" className={s.bandImg} loading="lazy" decoding="async" />
        <div className={s.bandShade} aria-hidden="true" />
        <div className={s.bandText}>
          <p className={s.bandEyebrow}>{t.bandEyebrow}</p>
          <h2 className={s.bandTitle}>{t.finalTitle}</h2>
          <p className={s.heroBody}>{t.finalBody}</p>
          <button type="button" className={s.cta} onClick={start}>{t.nav.cta}</button>
        </div>
      </section>

      <footer className={s.footer}>
        <span>{t.footer}</span>
        <span>{t.credit}</span>
      </footer>
    </div>
  );
}
