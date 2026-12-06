'use client';

import { useState } from 'react';
import { useTranslations } from 'next-intl';
import type { StepProps } from '../DesignFlow';
import { ITEMS, itemTotal, money, TOTAL } from '../state';
import s from '../flow.module.css';

/** Step 7 · priced shopping list grouped by store. */
export default function StepShopping({ st, lang }: StepProps) {
  const t = useTranslations('design');
  const c = useTranslations('common');
  const [copied, setCopied] = useState(false);
  const stores = Array.from(new Set(ITEMS.map((it) => it.store)));
  const left = st.budget - TOTAL;
  const pct = Math.min(100, Math.round((TOTAL / st.budget) * 100));

  const share = async () => {
    const url = window.location.href;
    try {
      if (navigator.share) await navigator.share({ title: 'Ghurfa', url });
      else { await navigator.clipboard.writeText(url); setCopied(true); }
    } catch { /* user closed the share sheet */ }
  };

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
                  {/* TODO(Shaden): product URL from the catalog */}
                  <a href="#" className={s.storeLink} onClick={(e) => e.preventDefault()}>{t('atStore')}</a>
                </div>
              ))}
            </section>
          );
        })}
      </div>

      <aside className={`${s.side} ${s.card}`} style={{ padding: 22 }}>
        <span className={s.label}>{t('total')}</span>
        <span className={s.bigTotal}>{money(TOTAL, lang)}</span>
        <div className={s.budgetBar}><div className={`${s.budgetFill} ${left < 0 ? s.budgetOver : ''}`} style={{ width: `${pct}%` }} /></div>
        <span className={s.small} style={{ fontSize: 13 }}>{left >= 0 ? t('inBudget', { amount: money(left, lang) }) : t('overBudget', { amount: money(-left, lang) })}</span>
        <button type="button" className={s.lightBtn} onClick={share}>{copied ? t('copied') : t('share')}</button>
        <button type="button" className={s.ghostBtn} onClick={() => window.print()}>{t('pdf')}</button>
        <p className={s.note} style={{ fontSize: 12 }}>{t('sampleNote')}</p>
      </aside>
    </div>
  );
}
