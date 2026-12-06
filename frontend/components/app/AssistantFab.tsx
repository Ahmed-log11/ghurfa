'use client';

import { useEffect, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import s from './assistant.module.css';

type Msg = { from: 'bot' | 'me'; text: string };


/**
 * Gold chat button + side panel, on every screen except the landing page.
 * `context` = the screen or step the user is on (shown in the panel header, later sent to /assist).
 */
export default function AssistantFab({ context, open: openProp, onOpenChange }: {
  context?: string;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
}) {
  const t = useTranslations('assistant');
  const [openState, setOpenState] = useState(false);
  const open = openProp ?? openState;
  const setOpen = (v: boolean) => { setOpenState(v); onOpenChange?.(v); };
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState('');
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight }); }, [msgs, open]);

  const send = (e: React.FormEvent) => {
    e.preventDefault();
    const q = text.trim();
    if (!q) return;
    // TODO(Ahmed): POST /assist with the room id + context, stream the reply (SSE).
    setMsgs((m) => [...m, { from: 'me', text: q }, { from: 'bot', text: t('pending') }]);
    setText('');
  };

  return (
    <>
      {open && (
        <aside className={s.panel} aria-label={t('title')}>
          <div className={s.head}>
            <span className={s.title}>{t('title')}</span>
            {context && <span className={s.context}>{t('on', { context })}</span>}
          </div>
          <div className={s.list} ref={list}>
            {[{ from: 'bot', text: t('hello') } as Msg, ...msgs].map((m, i) => (
              <p key={i} className={m.from === 'bot' ? s.bot : s.me}>{m.text}</p>
            ))}
          </div>
          <form className={s.form} onSubmit={send}>
            <label htmlFor="assistant-input" className={s.srOnly}>{t('placeholder')}</label>
            <input id="assistant-input" className={s.input} value={text} onChange={(e) => setText(e.target.value)} placeholder={t('placeholder')} />
            <button type="submit" className={s.send} aria-label={t('send')}>↑</button>
          </form>
        </aside>
      )}
      <button type="button" className={s.fab} aria-label={open ? t('close') : t('open')} aria-expanded={open} onClick={() => setOpen(!open)}>
        <svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z" />
          <path d="M8.5 11h.01M12 11h.01M15.5 11h.01" />
        </svg>
      </button>
    </>
  );
}
