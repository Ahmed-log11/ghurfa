'use client';

import SiteNav from '@/components/nav/SiteNav';
import AssistantFab from '@/components/app/AssistantFab';
import { useLang } from '@/components/app/useLang';
import { MOCK_PROFILE, MOCK_ROOMS, sar, type RoomSummary } from '@/components/app/mock';
import s from './profile.module.css';

const COPY = {
  ar: {
    hello: 'هلا،', rooms: 'غرف', lists: 'قوائم شراء', wip: 'قيد التصميم', myRooms: 'غرفي', newRoom: '+ غرفة جديدة', newRoomCard: 'صمّم غرفة جديدة',
    done: 'مكتملة', inProgress: 'قيد التصميم', stepNames: ['الغرفة', 'الأبواب والشبابيك', 'الأسئلة', 'الذوق', 'الفريق يشتغل', 'غرفتك', 'التسوق'],
    continue: 'كمّل التصميم ←', openRoom: 'افتح الغرفة', of: 'من', steps: 'خطوات', cm: 'سم',
    listsTitle: 'قوائم الشراء', pieces: 'قطع', storesWord: 'متاجر', openList: 'افتح القائمة', sample: 'أسعار تجريبية للتصميم فقط.',
    account: 'الحساب', name: 'الاسم', email: 'الإيميل', language: 'اللغة', city: 'المدينة', signOut: 'تسجيل خروج', screen: 'غرفي',
  },
  en: {
    hello: 'Hi,', rooms: 'Rooms', lists: 'Shopping lists', wip: 'In progress', myRooms: 'My rooms', newRoom: '+ New room', newRoomCard: 'Design a new room',
    done: 'Finished', inProgress: 'In progress', stepNames: ['Room', 'Doors & windows', 'Questions', 'Taste', 'Team at work', 'Your room', 'Shopping'],
    continue: 'Continue designing →', openRoom: 'Open room', of: 'of', steps: 'steps', cm: 'cm',
    listsTitle: 'Shopping lists', pieces: 'items', storesWord: 'stores', openList: 'Open list', sample: 'Sample prices, for the design only.',
    account: 'Account', name: 'Name', email: 'Email', language: 'Language', city: 'City', signOut: 'Sign out', screen: 'My rooms',
  },
};

type T = (typeof COPY)['ar'];

export default function Profile() {
  const { lang, dir, setLang, toggle } = useLang();
  const t = COPY[lang];
  const finished = MOCK_ROOMS.filter((r) => r.step === 7);
  const stats = [
    [MOCK_ROOMS.length, t.rooms],
    [finished.length, t.lists],
    [MOCK_ROOMS.length - finished.length, t.wip],
  ] as const;

  return (
    <div className={s.page} dir={dir} lang={lang}>
      <SiteNav lang={lang} onLang={toggle} onStart={() => window.location.assign('/design')} signedIn active="rooms" />

      <main className={s.main}>
        <section className={s.head}>
          <div className={s.who}>
            <div className={s.avatar} aria-hidden="true">{MOCK_PROFILE.initial}</div>
            <div>
              <h1 className={s.h1}>{t.hello} {MOCK_PROFILE.name[lang]}</h1>
              <p className={s.sub}>{MOCK_PROFILE.email} · {MOCK_PROFILE.since[lang]}</p>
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
            <h2 className={s.h2}>{t.myRooms}</h2>
            <a href="/design" className={s.darkBtn}>{t.newRoom}</a>
          </div>
          <div className={s.grid}>
            {MOCK_ROOMS.map((r) => <RoomCard key={r.id} r={r} t={t} lang={lang} />)}
            <a href="/design" className={s.newCard}>
              <span className={s.plus} aria-hidden="true">+</span>
              <span>{t.newRoomCard}</span>
            </a>
          </div>
        </section>

        <section id="lists" className={s.section}>
          <h2 className={s.h2}>{t.listsTitle}</h2>
          <div className={s.box}>
            {finished.map((r) => (
              <div key={r.id} className={s.listRow}>
                <img src={r.img} alt="" className={s.listImg} />
                <div className={s.listText}>
                  <span className={s.strong}>{r.name[lang]}</span>
                  <span className={s.sub}>{r.items} {t.pieces} · {r.stores} {t.storesWord}</span>
                </div>
                <span className={s.money}>{sar(r.total ?? 0, lang)}</span>
                <a href={`/design?room=${r.id}&step=7`} className={s.link}>{t.openList}</a>
              </div>
            ))}
          </div>
          <p className={s.note}>{t.sample}</p>
        </section>

        <section id="account" className={s.section}>
          <h2 className={s.h2}>{t.account}</h2>
          <div className={s.accountGrid}>
            <div className={s.card}>
              <label className={s.field}>{t.name}<input className={s.input} defaultValue={MOCK_PROFILE.name[lang]} key={lang} /></label>
              <label className={s.field}>{t.email}<input className={s.input} type="email" defaultValue={MOCK_PROFILE.email} /></label>
            </div>
            <div className={s.card}>
              <div className={s.row}>
                <span>{t.language}</span>
                <div className={s.segment} role="group" aria-label={t.language}>
                  <button type="button" aria-pressed={lang === 'ar'} onClick={() => setLang('ar')}>عربي</button>
                  <button type="button" aria-pressed={lang === 'en'} onClick={() => setLang('en')}>English</button>
                </div>
              </div>
              <div className={s.row}><span>{t.city}</span><span className={s.sub}>{MOCK_PROFILE.city[lang]}</span></div>
              {/* TODO(Ahmed): real sign out once auth exists */}
              <a href="/" className={s.signOut}>{t.signOut}</a>
            </div>
          </div>
        </section>
      </main>

      <AssistantFab lang={lang} context={t.screen} />
    </div>
  );
}

function RoomCard({ r, t, lang }: { r: RoomSummary; t: T; lang: 'ar' | 'en' }) {
  const done = r.step === 7;
  const href = done ? `/design?room=${r.id}&step=6` : `/design?room=${r.id}&step=${r.step}`;
  return (
    <article className={s.roomCard}>
      <div className={s.roomImgWrap}>
        <img src={r.img} alt={r.name[lang]} className={s.roomImg} />
        <span className={done ? s.badge : `${s.badge} ${s.badgeWip}`}>{done ? t.done : t.inProgress}</span>
      </div>
      <div className={s.roomBody}>
        <div className={s.roomTop}>
          <span className={s.roomName}>{r.name[lang]}</span>
          <span className={s.sub}>{r.dims[0]} × {r.dims[1]} {t.cm}</span>
        </div>
        <div className={s.dashes} role="img" aria-label={`${r.step} ${t.of} 7 ${t.steps}`}>
          {Array.from({ length: 7 }, (_, i) => (
            <span key={i} className={i < r.step ? (done ? s.dashDone : s.dashOn) : s.dash} />
          ))}
        </div>
        <div className={s.roomTop}>
          <span className={s.sub}>{done ? t.done : `${t.inProgress} · ${t.stepNames[r.step]}`}</span>
          {r.total != null && <span className={s.money}>{sar(r.total, lang)}</span>}
        </div>
        <a href={href} className={s.link}>{done ? t.openRoom : t.continue}</a>
      </div>
    </article>
  );
}
