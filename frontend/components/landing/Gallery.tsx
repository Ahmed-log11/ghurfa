'use client';

import { useState } from 'react';
import { ROOMS, type Copy, type Lang } from './content';
import s from './landing.module.css';

/** 3–4 finished rooms. Generated illustrations: no prices here, ever. */
export default function Gallery({ t, lang }: { t: Copy; lang: Lang }) {
  const [missing, setMissing] = useState<Record<string, boolean>>({});

  return (
    <section id="rooms" className={s.section}>
      <p className={s.eyebrow}>{t.roomsEyebrow}</p>
      <h2 className={s.sectionTitle}>{t.roomsTitle}</h2>
      <div className={s.gallery}>
        {[...ROOMS].sort((a, b) => Number(b.ready) - Number(a.ready)).map((room) => (
          <figure key={room.id} className={s.room}>
            {!room.ready || missing[room.id] ? (
              <div className={s.roomEmpty}>{t.roomsSoon}</div>
            ) : (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={room.src}
                alt={room[lang]}
                loading="lazy"
                decoding="async"
                className={s.roomImg}
                onError={() => setMissing((m) => ({ ...m, [room.id]: true }))}
              />
            )}
            <figcaption className={s.roomCaption}>
              <span>{room[lang]}</span>
              <span className={s.roomNote}>{t.roomsNote}</span>
            </figcaption>
          </figure>
        ))}
      </div>
    </section>
  );
}
