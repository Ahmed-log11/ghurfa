'use client';

import dynamic from 'next/dynamic';
import { useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import type { StepProps } from '../DesignFlow';
import PlanView from '../PlanView';
import { CATEGORY_COLORS, ITEMS, itemTotal, money, TOTAL } from '../state';
// Screen 6 (Raghad)
import EditChat from '../EditChat';
import s from '../flow.module.css';
// Screen 6 render tab (Basma)
import RenderTab from './RenderTab';
// Screen 6 3D models (Basma)
import useProductModels from '../useProductModels';

const RoomView3D = dynamic(() => import('../RoomView3D'), { ssr: false });

/**
 * Step 6 · the finished design: 3D, render, plan + the pieces.
 * Real rooms (Raghad): plan, 3D and pieces come from backendRoom (GET /rooms/{id} after the design run);
 * changes go through the edit chat (POST /edit, then the user's yes on /edit/confirm).
 * Sample rooms: the mock pieces, changes through the assistant.
 * Render tab: Basma (POST /rooms/{id}/render).
 */
export default function StepResult(props: StepProps) {
  const { st, set, lang, openChat } = props;
  const t = useTranslations('design');
  const c = useTranslations('common');
  const views = t.raw('views') as string[];
  const [view, setView] = useState(1);
  // Screen 6 (Raghad)
  const room = st.backendRoom;
  const [draft, setDraft] = useState('');
  /** the edit chat opens from "Ask for a change" (or "Swap"), under the original bar */
  const [chatOpen, setChatOpen] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const askEdit = (text = '') => {
    if (text) setDraft(text);
    setChatOpen(true);
    // after the chat has rendered
    window.setTimeout(() => {
      input.current?.focus();
      input.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 0);
  };

  const items = room?.items ?? [];
  // Screen 6 3D models (Basma): real TRELLIS models for the placed pieces; the render waits for them
  const models = useProductModels(room?.items, !!room);
  // the wall the newest realistic photo faces (or the first photo's), so the 3D opens from the same side
  const lastRender = room?.renders?.[room.renders.length - 1];
  const viewFrom = room?.photos.find((p) => p.id === lastRender?.source_photo)?.wall ?? room?.photos[0]?.wall ?? null;
  const total = room ? room.budget?.total_sar ?? items.reduce((a, it) => a + it.price_sar, 0) : TOTAL;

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
              {/* Screen 6 3D models (Basma): real rooms show the 3D once every piece is ready, all together */}
              {room && !models.ready ? (
                <div className={s.centerFill} style={{ padding: 24, textAlign: 'center' }}>
                  <p className={s.small} style={{ fontSize: 15 }} role="status">{t('renderModels')}</p>
                </div>
              ) : (
                <>
                  <RoomView3D wallHeight={st.dims[2]} prayer={false} room={room} modelKinds={models.kinds} viewFrom={viewFrom} />
                  <span className={s.viewerHint}>{t('drag')}</span>
                </>
              )}
            </>
          )}
          {/* Screen 6 render tab (Basma): real rooms show their own render; mock rooms keep the sample */}
          {view === 1 && (st.backendRoom
            ? <RenderTab {...props} modelsReady={models.ready} />
            : <img src="/landing/rooms/bedroom.webp" alt={t('renderAlt')} className={s.photoImg} />)}
          {view === 2 && (
            <div className={s.centerFill}>
              <PlanView width={room ? 360 : 330} maxHeight={360} prayer={false} label={views[2]} room={room} />
            </div>
          )}
          <span className={s.viewerNote}>{(t.raw('viewNotes') as string[])[view]}</span>
        </div>

        <div className={s.side} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <span className={s.label}>{t('piecesTitle')}</span>
          {room ? (
            <>
              {/* Screen 6 (Raghad): the real pieces. Sizes and prices are the catalog's. */}
              {items.length === 0 && <p className={s.note}>{t('noPieces')}</p>}
              {items.map((it, i) => {
                const name = t(`categories.${it.category}`);
                return (
                  <div key={`${it.product_id}-${i}`} className={s.itemRow}>
                    <span className={s.itemSw} style={{ background: CATEGORY_COLORS[it.category] }} />
                    <span className={s.itemText}>
                      <span className={s.itemName}>{name}</span>
                      <span className={s.small}>{[it.w_cm, it.d_cm, it.h_cm].filter((n) => n > 1).map(Math.round).join(' × ')} {c('cm')}</span>
                    </span>
                    <span className={s.price}>{money(it.price_sar, lang)}</span>
                    <button type="button" className={s.miniBtn} onClick={() => askEdit(t('swapAsk', { piece: name }))}>{t('swap')}</button>
                  </div>
                );
              })}
              <div className={s.rowBetween} style={{ padding: '8px 4px 0' }}>
                <span className={s.label}>{t('total')}</span>
                <span className={s.serifNum} style={{ fontSize: 28 }}>{money(total, lang)}</span>
              </div>
            </>
          ) : (
            <>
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
            </>
          )}
        </div>
      </div>

      <div className={s.bar}>
        <span className={s.small} style={{ fontSize: 14 }}>{t('changeHint')}</span>
        {/* Screen 6 (Raghad): real rooms open the edit chat; sample rooms keep the assistant */}
        <button type="button" className={s.goldBtn} onClick={room ? () => askEdit() : openChat}>{t('askChange')}</button>
      </div>

      {/* Screen 6 (Raghad): the change is applied only after the user's yes. */}
      {room && chatOpen && (
        <EditChat room={room} lang={lang} onRoom={(r) => set({ backendRoom: r })} text={draft} setText={setDraft} inputRef={input} />
      )}
    </div>
  );
}
