'use client';

import { useState } from 'react';
import { useTranslations } from 'next-intl';
import { ROOMS } from './content';
import s from './landing.module.css';

/** 3–4 finished rooms. Generated illustrations: no prices here, ever. */
export default function Gallery() {
  const t = useTranslations('landing');
  const [missing, setMissing] = useState<Record<string, boolean>>({});

  return (
    <section id="rooms" className={s.section}>
      <h2 className={s.sectionTitle}>{t('roomsTitle')}</h2>
      <div className={s.gallery}>
        {/* Only rooms with a ready image; set ready: true in content.ts to show majlis / kids later. */}
        {ROOMS.filter((room) => room.ready).map((room) => (
          <figure key={room.id} className={s.room}>
            {!room.ready || missing[room.id] ? (
              <div className={s.roomEmpty}>{t('roomsSoon')}</div>
            ) : (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={room.src}
                alt={t(`roomNames.${room.id}`)}
                loading="lazy"
                decoding="async"
                className={s.roomImg}
                onError={() => setMissing((m) => ({ ...m, [room.id]: true }))}
              />
            )}
            <figcaption className={s.roomCaption}>
              <span>{t(`roomNames.${room.id}`)}</span>
              <span className={s.roomNote}>{t('roomsNote')}</span>
            </figcaption>
          </figure>
        ))}
      </div>
    </section>
  );
}
