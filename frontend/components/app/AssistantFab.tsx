'use client';

import { useEffect, useRef, useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { assist, errorText, type AssistScreen, type Lang } from '@/lib/api';
import s from './assistant.module.css';

type Msg = { from: 'bot' | 'me'; text: string };

/** POST /assist takes at most 1000 characters (AssistRequest.message). */
const MAX_MESSAGE = 1000;

/**
 * Gold chat button + side panel, on every screen except the landing page.
 * `context` = the screen or step the user is on, translated (shown in the panel header).
 * `screen` = the same screen as a stable key, sent to /assist; `roomId` = the backend room, if any.
 */
export default function AssistantFab({ context, screen, roomId, open: openProp, onOpenChange }: {
  context?: string;
  screen: AssistScreen;
  roomId?: string;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
}) {
  const t = useTranslations('assistant');
  const lang = useLocale() as Lang;
  const [openState, setOpenState] = useState(false);
  const open = openProp ?? openState;
  const setOpen = (v: boolean) => { setOpenState(v); onOpenChange?.(v); };
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState('');
  const [waiting, setWaiting] = useState(false);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight }); }, [msgs, open]);

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = text.trim();
    if (!q || waiting) return;
    // The last bot bubble shows "…" until the answer replaces it.
    setMsgs((m) => [...m, { from: 'me', text: q }, { from: 'bot', text: t('typing') }]);
    setText('');
    setWaiting(true);
    let answer: string;
    try {
      answer = await assist({ screen, message: q, ...(roomId ? { room_id: roomId } : {}) });
    } catch (err) {
      answer = errorText(err, lang);
    } finally {
      setWaiting(false);
    }
    setMsgs((m) => [...m.slice(0, -1), { from: 'bot', text: answer }]);
  };

  return (
    <>
      {open && (
        <aside className={s.panel} aria-label={t('title')}>
          <div className={s.head}>
            <span className={s.title}>{t('title')}</span>
            {context && <span className={s.context}>{t('on', { context })}</span>}
          </div>
          <div className={s.list} ref={list} aria-live="polite" aria-busy={waiting}>
            {[{ from: 'bot', text: t('hello') } as Msg, ...msgs].map((m, i) => (
              <p key={i} className={m.from === 'bot' ? s.bot : s.me}>{m.text}</p>
            ))}
          </div>
          <form className={s.form} onSubmit={send}>
            <label htmlFor="assistant-input" className={s.srOnly}>{t('placeholder')}</label>
            <input id="assistant-input" className={s.input} value={text} onChange={(e) => setText(e.target.value)} placeholder={t('placeholder')} maxLength={MAX_MESSAGE} />
            <button type="submit" className={s.send} aria-label={t('send')} disabled={waiting}>↑</button>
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
