'use client';

import { useEffect, useRef } from 'react';
import { useTranslations } from 'next-intl';
import s from './flow.module.css';

export default function RebuildDialog({ stepLabel, onCancel, onView, onEdit }: {
  stepLabel: string; onCancel: () => void; onView: () => void; onEdit: () => void;
}) {
  const t = useTranslations('design');
  const first = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    first.current?.focus();
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') onCancel(); };
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [onCancel]);

  return (
    <div className={s.scrim} onClick={onCancel}>
      <div className={s.dialog} role="dialog" aria-modal="true" aria-labelledby="rb-title" onClick={(e) => e.stopPropagation()}>
        <h2 id="rb-title" className={s.dialogTitle}>{t('rbTitle')}</h2>
        <p className={s.sub}>{t('rbBody', { step: stepLabel })}</p>
        <div className={s.dialogActions}>
          <button type="button" className={s.backBtn} onClick={onCancel}>{t('cancel')}</button>
          <button type="button" ref={first} className={s.ghostBtn} onClick={onView}>{t('rbView')}</button>
          <button type="button" className={s.goldBtn} onClick={onEdit}>{t('rbEdit')}</button>
        </div>
      </div>
    </div>
  );
}
