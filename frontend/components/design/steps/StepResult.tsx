'use client';

import dynamic from 'next/dynamic';
import { useEffect, useState } from 'react';
import { useTranslations } from 'next-intl';
import type { StepProps } from '../DesignFlow';
import PlanView from '../PlanView';
import { CATEGORY_COLORS, ITEMS, itemTotal, money, TOTAL } from '../state';
import s from '../flow.module.css';
import { errorText, itemAction } from '@/lib/api';
// Screen 6 render tab (Basma)
import RenderTab from './RenderTab';
// Screen 6 3D models (Basma)
import useProductModels from '../useProductModels';

const RoomView3D = dynamic(() => import('../RoomView3D'), { ssr: false });

/**
 * Step 6 · the finished design: 3D, render, plan + the pieces.
 * Real rooms (Raghad): plan, 3D and pieces come from backendRoom (GET /rooms/{id} after the design run);
 * changes go through the assistant (POST /edit, then the user's yes on /edit/confirm).
 * Sample rooms: the mock pieces, changes through the assistant.
 * Render tab: Basma (POST /rooms/{id}/render).
 */
export default function StepResult(props: StepProps) {
  const { st, lang, openChat, askEdit } = props;
  const t = useTranslations('design');
  const c = useTranslations('common');
  const views = t.raw('views') as string[];
  const [view, setView] = useState(1);
  // Screen 6 (Raghad)
  const room = st.backendRoom;

  const items = room?.items ?? [];
  // Screen 6 (Shaden): the piece picked in the list or on its dot in the realistic photo (index in items)
  const [selected, setSelected] = useState<number | null>(null);
  const itemsKey = items.map((it) => it.product_id).join(',');
  useEffect(() => setSelected(null), [itemsKey]);   // an edit changed the pieces: the index no longer fits
  const pick = (i: number) => {
    const next = selected === i ? null : i;
    setSelected(next);
    if (next != null) setView(1);   // the dots live on the realistic photo
  };
  // Remove / Swap on one piece: the click is the confirmation, saved right away (POST /items/{index}).
  // More detailed wishes still go through the assistant (the "ask for a change" button).
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const act = async (i: number, action: 'remove' | 'another') => {
    if (!room || busy) return;
    const piece = t(`categories.${items[i].category}`);
    setBusy(true);
    setNote(t('itemBusy'));
    try {
      const res = await itemAction(room.id, i, action);
      if (res.applied) props.set({ backendRoom: res.room });
      setNote(res.applied ? t(action === 'remove' ? 'itemRemoved' : 'itemSwapped', { piece }) : t('itemFailed', { piece }));
    } catch (e) {
      setNote(errorText(e, lang));
    } finally {
      setBusy(false);
    }
  };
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
            ? <RenderTab {...props} modelsReady={models.ready} selected={selected} onSelect={setSelected}
                onItemAction={busy ? undefined : act} />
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
              {items.length === 0 ? <p className={s.note}>{t('noPieces')}</p> : <p className={s.small}>{t('showInPhoto')}</p>}
              {note && <p className={s.small} role="status" style={{ color: '#C9A45C' }}>{note}</p>}
              {items.map((it, i) => {
                const name = t(`categories.${it.category}`);
                const on = selected === i;
                return (
                  <div key={`${it.product_id}-${i}`} className={s.itemRow}
                    style={on ? { outline: '1.5px solid #C9A45C', outlineOffset: -1 } : undefined}>
                    <span className={s.itemSw} style={{ background: CATEGORY_COLORS[it.category] }} />
                    {/* Screen 6 (Shaden): picking a piece lights its dot in the realistic photo */}
                    <button type="button" className={s.itemText} aria-pressed={on} onClick={() => pick(i)}
                      style={{ background: 'none', border: 0, padding: 0, color: 'inherit', font: 'inherit', textAlign: 'start', cursor: 'pointer' }}>
                      <span className={s.itemName}>{name}</span>
                      <span className={s.small}>{[it.w_cm, it.d_cm, it.h_cm].filter((n) => n > 1).map(Math.round).join(' × ')} {c('cm')}</span>
                    </button>
                    <span className={s.price}>{money(it.price_sar, lang)}</span>
                    <button type="button" className={s.miniBtn} disabled={busy} onClick={() => act(i, 'another')}>{t('swap')}</button>
                    <button type="button" className={s.miniBtn} disabled={busy} onClick={() => act(i, 'remove')}>{t('remove')}</button>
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
        {/* Screen 6 (Raghad): real rooms open the assistant in edit mode; sample rooms keep the plain assistant */}
        <button type="button" className={s.goldBtn} onClick={room ? () => askEdit() : openChat}>{t('askChange')}</button>
      </div>
    </div>
  );
}
