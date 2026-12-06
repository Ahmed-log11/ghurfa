'use client';

import dynamic from 'next/dynamic';
import { useState } from 'react';
import { useTranslations } from 'next-intl';
import type { StepProps } from '../DesignFlow';
import PlanView from '../PlanView';
import { ITEMS, itemTotal, money, TOTAL } from '../state';
import s from '../flow.module.css';
// Screen 6 render tab (Basma)
import RenderTab from './RenderTab';

const RoomView3D = dynamic(() => import('../RoomView3D'), { ssr: false });

/** Step 6 · the finished design: 3D, render, plan + the pieces. */
export default function StepResult(props: StepProps) {
  const { st, lang, openChat } = props;
  const t = useTranslations('design');
  const c = useTranslations('common');
  const views = t.raw('views') as string[];
  const [view, setView] = useState(1);

  return (
    <div className={s.group} style={{ gap: 16 }}>
      <div role="tablist" aria-label={t('viewsLabel')} className={s.chips}>
        {views.map((label, i) => (
          <button key={label} type="button" role="tab" className={s.chip} aria-selected={view === i} onClick={() => setView(i)}>{label}</button>
        ))}
      </div>

      <div className={s.split}>
        <div className={s.viewer} role="tabpanel">
          {view === 0 && (
            <>
              <RoomView3D wallHeight={st.dims[2]} prayer={st.prayer} />
              <span className={s.viewerHint}>{t('drag')}</span>
            </>
          )}
          {/* Screen 6 render tab (Basma): real rooms show their own render; mock rooms keep the sample */}
          {view === 1 && (st.backendRoom
            ? <RenderTab {...props} />
            : <img src="/landing/rooms/bedroom.webp" alt={t('renderAlt')} className={s.photoImg} />)}
          {view === 2 && (
            <div className={s.centerFill}><PlanView width={330} prayer={st.prayer} label={views[2]} /></div>
          )}
          <span className={s.viewerNote}>{(t.raw('viewNotes') as string[])[view]}</span>
        </div>

        <div className={s.side} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <span className={s.label}>{t('piecesTitle')}</span>
          {ITEMS.map((it) => (
            <div key={it.name.en} className={s.itemRow}>
              <span className={s.itemSw} style={{ background: it.color }} />
              <span className={s.itemText}>
                <span className={s.itemName}>{it.name[lang]}{it.qty ? ` × ${it.qty}` : ''}</span>
                <span className={s.small}>{it.size.filter((n) => n > 1).join(' × ')} {c('cm')}</span>
              </span>
              <span className={s.price}>{money(itemTotal(it), lang)}</span>
              {/* Swapping goes through the assistant so the user confirms the change */}
              <button type="button" className={s.miniBtn} onClick={openChat}>{t('swap')}</button>
            </div>
          ))}
          <div className={s.rowBetween} style={{ padding: '8px 4px 0' }}>
            <span className={s.label}>{t('total')}</span>
            <span className={s.serifNum} style={{ fontSize: 28 }}>{money(TOTAL, lang)}</span>
          </div>
        </div>
      </div>

      <div className={s.bar}>
        <span className={s.small} style={{ fontSize: 14 }}>{t('changeHint')}</span>
        <button type="button" className={s.goldBtn} onClick={openChat}>{t('askChange')}</button>
      </div>
    </div>
  );
}
