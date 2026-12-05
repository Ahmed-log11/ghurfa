'use client';

import { useEffect, useRef } from 'react';
import type { Copy } from './copy';
import s from './flow.module.css';

export default function RebuildDialog({ t, stepLabel, onCancel, onView, onEdit }: {
  t: Copy; stepLabel: string; onCancel: () => void; onView: () => void; onEdit: () => void;
}) {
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
        <h2 id="rb-title" className={s.dialogTitle}>{t.rbTitle}</h2>
        <p className={s.sub}>{t.rbBody1} «{stepLabel}» {t.rbBody2}</p>
        <div className={s.dialogActions}>
          <button type="button" className={s.backBtn} onClick={onCancel}>{t.cancel}</button>
          <button type="button" ref={first} className={s.ghostBtn} onClick={onView}>{t.rbView}</button>
          <button type="button" className={s.goldBtn} onClick={onEdit}>{t.rbEdit}</button>
        </div>
      </div>
    </div>
  );
}
