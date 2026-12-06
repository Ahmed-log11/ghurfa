'use client';

import { useEffect, useState } from 'react';
import { useTranslations } from 'next-intl';
import { ApiError, errorText, getShopping, swapProduct } from '@/lib/api';
import type { ShoppingLine, Suggestion } from '@/lib/room';
import type { StepProps } from '../DesignFlow';
import { ITEMS, itemTotal, money, TOTAL } from '../state';
import s from '../flow.module.css';

/**
 * Step 7 · priced shopping list grouped by store (Shaden).
 * Real rooms: GET /rooms/{id}/shopping (catalog prices, store links, photos) and, near or over
 * the budget, cheaper same-style swaps applied with POST /rooms/{id}/shopping/swap.
 * Mock rooms (no backendRoom) keep the sample list.
 */
export default function StepShopping(props: StepProps) {
  return props.st.backendRoom ? <RealShopping {...props} /> : <MockShopping {...props} />;
}

// ---------- real rooms ----------

function RealShopping({ st, set, lang }: StepProps) {
  const t = useTranslations('design');
  const room = st.backendRoom!;
  const list = st.shopping;
  const [loading, setLoading] = useState(true);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  /** alternative_id + product_id of the swap running now */
  const [swapping, setSwapping] = useState<string | null>(null);
  const [swapMsg, setSwapMsg] = useState<{ ok: boolean; text: string } | null>(null);

  // Every visit asks again: the design may have changed on step 6. The last list shows meanwhile.
  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true);
    setLoadErr(null);
    getShopping(room.id, ctrl.signal)
      .then((res) => set({ shopping: res }))
      .catch((e) => { if (!ctrl.signal.aborted) setLoadErr(errorText(e, lang)); })
      .finally(() => { if (!ctrl.signal.aborted) setLoading(false); });
    return () => ctrl.abort();
  }, [room.id, reload]); // eslint-disable-line react-hooks/exhaustive-deps

  const swap = async (sg: Suggestion) => {
    if (swapping) return;
    setSwapping(sg.alternative_id + sg.product_id);
    setSwapMsg(null);
    try {
      const res = await swapProduct(room.id, sg.product_id, sg.alternative_id);
      set({ shopping: res.shopping });
      setSwapMsg({ ok: true, text: t('swapDone', { amount: money(res.saving_sar, lang) }) });
    } catch (e) {
      const text = e instanceof ApiError && e.code === 'no_fit' ? t('swapNoFit') : errorText(e, lang);
      setSwapMsg({ ok: false, text });
    } finally {
      setSwapping(null);
    }
  };

  if (!list) {
    return loadErr ? (
      <div className={s.group}>
        <p className={s.error} role="alert">{loadErr}</p>
        <button type="button" className={s.lightBtn} onClick={() => setReload((n) => n + 1)}>{t('shopRetry')}</button>
      </div>
    ) : (
      <p className={s.note} role="status" aria-busy="true">{t('shopLoading')}</p>
    );
  }

  const empty = list.stores.length === 0 && list.owned.length === 0;
  const names = new Map(list.stores.flatMap((g) => g.lines.map((l) => [l.product_id, l.name] as const)));

  return (
    <div className={s.split}>
      <div className={s.wide} style={{ gap: 14 }} aria-busy={loading}>
        {loadErr && <p className={s.error} role="alert">{loadErr}</p>}
        {empty && <p className={s.note}>{t('shopEmpty')}</p>}

        {list.stores.map((g) => (
          <section key={g.store} className={s.store}>
            <div className={s.storeHead}><span style={{ fontSize: 16, fontWeight: 600 }}>{g.store}</span><span className={s.small} style={{ fontSize: 14 }}>{money(g.subtotal_sar, lang)}</span></div>
            {g.lines.map((l) => <Line key={l.product_id} line={l} lang={lang} />)}
          </section>
        ))}

        {list.owned.length > 0 && (
          <section className={s.store}>
            <div className={s.storeHead}><span style={{ fontSize: 16, fontWeight: 600 }}>{t('ownedTitle')}</span><span className={s.small} style={{ fontSize: 14 }}>{t('ownedNote')}</span></div>
            {list.owned.map((l) => <Line key={l.product_id} line={l} lang={lang} />)}
          </section>
        )}

        {list.suggestions.length > 0 && (
          <section className={s.store}>
            <div className={s.storeHead} style={{ flexDirection: 'column', gap: 4 }}>
              <span style={{ fontSize: 16, fontWeight: 600 }}>{t('swapsTitle')}</span>
              <span className={s.small}>{t('swapsSub')}</span>
            </div>
            {list.suggestions.map((sg) => {
              const id = sg.alternative_id + sg.product_id;
              return (
                <div key={id} className={s.storeRow}>
                  <Thumb src={sg.alternative_image_url} />
                  <span className={s.itemText} style={{ flex: '1 1 200px' }}>
                    <span className={s.small}>{t('swapNow')}: {names.get(sg.product_id) ?? sg.product_id}{sg.item_indexes.length > 1 ? ` × ${sg.item_indexes.length}` : ''}</span>
                    <span style={{ fontSize: 15 }}>{t('swapInstead')}: {sg.alternative_name}</span>
                    <span className={s.small}>
                      {money(sg.price_sar, lang)} → {money(sg.alternative_price_sar, lang)}
                      {sg.fit === 'solver' ? ` · ${t('swapChecked')}` : ''}
                    </span>
                    <a href={sg.alternative_url} target="_blank" rel="noopener noreferrer" className={s.storeLink}>{t('atStore')}</a>
                  </span>
                  <span className={s.price} style={{ fontSize: 15 }}>{t('swapSave', { amount: money(sg.saving_sar, lang) })}</span>
                  <button
                    type="button"
                    className={s.lightBtn}
                    onClick={() => swap(sg)}
                    disabled={swapping != null || loading}
                    aria-busy={swapping === id}
                  >
                    {swapping === id ? t('swapping') : t('swapBtn')}
                  </button>
                </div>
              );
            })}
          </section>
        )}
        {swapMsg && <p className={swapMsg.ok ? s.note : s.error} role={swapMsg.ok ? 'status' : 'alert'}>{swapMsg.text}</p>}
      </div>

      <Summary total={list.total_sar} limit={list.limit_sar} lang={lang} note={t('realNote')} real />
    </div>
  );
}

function Line({ line, lang }: { line: ShoppingLine; lang: 'ar' | 'en' }) {
  const t = useTranslations('design');
  const c = useTranslations('common');
  const size = [line.w_cm, line.d_cm, line.h_cm].filter((n) => n > 1).join(' × ');
  return (
    <div className={s.storeRow}>
      <Thumb src={line.image_url} />
      <span className={s.itemText} style={{ flex: '1 1 160px' }}>
        <span style={{ fontSize: 15 }}>{line.name}{line.qty > 1 ? ` × ${line.qty}` : ''}</span>
        <span className={s.small}>{size} {c('cm')}</span>
      </span>
      {!line.owned && <span className={s.price} style={{ fontSize: 15 }}>{money(line.line_total_sar, lang)}</span>}
      {line.url && <a href={line.url} target="_blank" rel="noopener noreferrer" className={s.storeLink}>{t('atStore')}</a>}
    </div>
  );
}

/** The store's photo; a plain swatch when there is none or it does not load. */
function Thumb({ src }: { src: string }) {
  const [broken, setBroken] = useState(false);
  const box = { width: 48, height: 48, background: '#fff', objectFit: 'contain' as const, padding: 3 };
  return src && !broken
    ? <img src={src} alt="" className={s.itemSw} style={box} loading="lazy" onError={() => setBroken(true)} />
    : <span className={s.itemSw} style={{ width: 48, height: 48, background: 'var(--line)' }} />;
}

/** Side card: total, budget bar, share and print. */
function Summary({ total, limit, lang, note, real = false }: { total: number; limit: number | null; lang: 'ar' | 'en'; note: string; real?: boolean }) {
  const t = useTranslations('design');
  const [copied, setCopied] = useState(false);
  const left = limit == null ? null : limit - total;
  const pct = limit ? Math.min(100, Math.round((total / limit) * 100)) : 0;

  const share = async () => {
    const url = window.location.href;
    try {
      if (navigator.share) await navigator.share({ title: 'Ghurfa', url });
      else { await navigator.clipboard.writeText(url); setCopied(true); }
    } catch { /* user closed the share sheet */ }
  };

  return (
    <aside className={`${s.side} ${s.card}`} style={{ padding: 22 }}>
      <span className={s.label}>{t('total')}</span>
      <span className={s.bigTotal}>{money(total, lang)}</span>
      {limit != null && left != null ? (
        <>
          {real && <span className={s.small} style={{ fontSize: 13 }}>{t('budgetOf', { amount: money(limit, lang) })}</span>}
          <div className={s.budgetBar}><div className={`${s.budgetFill} ${left < 0 ? s.budgetOver : ''}`} style={{ width: `${pct}%` }} /></div>
          <span className={s.small} style={{ fontSize: 13 }}>{left >= 0 ? t('inBudget', { amount: money(left, lang) }) : t('overBudget', { amount: money(-left, lang) })}</span>
        </>
      ) : (
        <span className={s.small} style={{ fontSize: 13 }}>{t('noBudget')}</span>
      )}
      <button type="button" className={s.lightBtn} onClick={share}>{copied ? t('copied') : t('share')}</button>
      <button type="button" className={s.ghostBtn} onClick={() => window.print()}>{t('pdf')}</button>
      <p className={s.note} style={{ fontSize: 12 }}>{note}</p>
    </aside>
  );
}

// ---------- mock rooms (sample list, unchanged) ----------

function MockShopping({ st, lang }: StepProps) {
  const t = useTranslations('design');
  const c = useTranslations('common');
  const stores = Array.from(new Set(ITEMS.map((it) => it.store)));

  return (
    <div className={s.split}>
      <div className={s.wide} style={{ gap: 14 }}>
        {stores.map((store) => {
          const items = ITEMS.filter((it) => it.store === store);
          const sub = items.reduce((a, it) => a + itemTotal(it), 0);
          return (
            <section key={store} className={s.store}>
              <div className={s.storeHead}><span style={{ fontSize: 16, fontWeight: 600 }}>{store}</span><span className={s.small} style={{ fontSize: 14 }}>{money(sub, lang)}</span></div>
              {items.map((it) => (
                <div key={it.name.en} className={s.storeRow}>
                  <span className={s.itemSw} style={{ background: it.color, width: 40, height: 40 }} />
                  <span className={s.itemText} style={{ flex: '1 1 160px' }}>
                    <span style={{ fontSize: 15 }}>{it.name[lang]}{it.qty ? ` × ${it.qty}` : ''}</span>
                    <span className={s.small}>{it.size.filter((n) => n > 1).join(' × ')} {c('cm')}</span>
                  </span>
                  <span className={s.price} style={{ fontSize: 15 }}>{money(itemTotal(it), lang)}</span>
                  <a href="#" className={s.storeLink} onClick={(e) => e.preventDefault()}>{t('atStore')}</a>
                </div>
              ))}
            </section>
          );
        })}
      </div>

      <Summary total={TOTAL} limit={st.budget} lang={lang} note={t('sampleNote')} />
    </div>
  );
}
