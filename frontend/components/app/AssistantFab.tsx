'use client';

import { useEffect, useRef, useState } from 'react';
import { useLocale, useTranslations } from 'next-intl';
import { assist, errorText, type AssistScreen, type Lang } from '@/lib/api';
// Screen 6 (Raghad): editing the design from the assistant
import { confirmEdit, getRoom, sendEdit } from '@/lib/api';
import type { ProposedChange, Room } from '@/lib/room';
import s from './assistant.module.css';

type Msg = { from: 'bot' | 'me'; text: string };

/** Screen 6 (Raghad): the design the assistant edits, and where the edited room goes. */
export type AssistEdit = { room: Room; onRoom: (room: Room) => void };

/** EditRequest.message: at most 500 characters. */
const MAX_EDIT = 500;

/** POST /assist takes at most 1000 characters (AssistRequest.message). */
const MAX_MESSAGE = 1000;

/**
 * Gold chat button + side panel, on every screen except the landing page.
 * `context` = the screen or step the user is on, translated (shown in the panel header).
 * `screen` = the same screen as a stable key, sent to /assist; `roomId` = the backend room, if any.
 * Screen 6 (Raghad): with `edit`, messages go to POST /rooms/{id}/edit instead of /assist; a proposed
 * change waits for the user's Apply (POST /edit/confirm) or Keep. Nothing changes before that.
 * `prefill` puts a text in the input (e.g. "Swap the Bed for another one"); a new object each time.
 */
export default function AssistantFab({ context, screen, roomId, open: openProp, onOpenChange, edit, prefill }: {
  context?: string;
  screen: AssistScreen;
  roomId?: string;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  edit?: AssistEdit;
  prefill?: { text: string };
}) {
  const t = useTranslations('assistant');
  const d = useTranslations('design');
  const lang = useLocale() as Lang;
  const [openState, setOpenState] = useState(false);
  const open = openProp ?? openState;
  const setOpen = (v: boolean) => { setOpenState(v); onOpenChange?.(v); };
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState('');
  const [waiting, setWaiting] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  // Screen 6 (Raghad)
  const [pending, setPending] = useState<ProposedChange[] | null>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight }); }, [msgs, open, pending]);

  // Screen 6 (Raghad): "Swap" fills the input; leaving screen 6 drops a waiting proposal from the panel.
  useEffect(() => {
    if (!prefill) return;
    setText(prefill.text);
    window.setTimeout(() => input.current?.focus(), 0);
  }, [prefill]);
  useEffect(() => { if (!edit) setPending(null); }, [edit]);

  /** A change in words: "Swap · Bed". Unknown products (an add) show their catalog id. */
  const describe = (c: ProposedChange) => {
    const ops = d.raw('editOps') as Record<ProposedChange['op'], string>;
    const it = (edit?.room.items ?? []).find((x) => x.product_id === c.product_id);
    return `${ops[c.op]} · ${it ? d(`categories.${it.category}`) : c.product_id}`;
  };

  /** Screen 6 (Raghad): POST /rooms/{id}/edit. A reply that proposes nothing drops the old proposal. */
  const sendEditMsg = async (q: string, ed: AssistEdit) => {
    try {
      const res = await sendEdit(ed.room.id, q);
      setPending(res.requires_confirmation && res.proposed_changes.length ? res.proposed_changes : null);
      if (res.applied) ed.onRoom(await getRoom(ed.room.id));
      return res.reply;
    } catch (err) {
      return errorText(err, lang);
    }
  };

  /** Screen 6 (Raghad): Apply → {accept: true}, Keep → {accept: false}. */
  const answer = async (accept: boolean) => {
    if (!edit || waiting) return;
    setWaiting(true);
    let reply: string;
    try {
      const res = await confirmEdit(edit.room.id, accept);
      if (res.applied) edit.onRoom(res.room);
      reply = accept ? d('editApplied') : d('editDropped');
    } catch (err) {
      // e.g. the room changed since the proposal: the backend drops it.
      reply = errorText(err, lang);
    } finally {
      setPending(null);
      setWaiting(false);
    }
    setMsgs((m) => [...m, { from: 'bot', text: reply }]);
  };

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
      answer = edit
        ? await sendEditMsg(q, edit)
        : await assist({ screen, message: q, ...(roomId ? { room_id: roomId } : {}) });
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
            {[{ from: 'bot', text: edit ? d('editHello') : t('hello') } as Msg, ...msgs].map((m, i) => (
              <p key={i} dir="auto" className={m.from === 'bot' ? s.bot : s.me}>{m.text}</p>
            ))}
            {/* Screen 6 (Raghad): the change waits for the user's yes */}
            {edit && pending && (
              <div className={s.pending} role="group" aria-label={d('editPending')}>
                <span>{d('editPending')}</span>
                <ul>{pending.map((c, i) => <li key={i}>{describe(c)}</li>)}</ul>
                <div className={s.actions}>
                  <button type="button" className={s.apply} onClick={() => answer(true)} disabled={waiting}>{d('editApply')}</button>
                  <button type="button" className={s.keep} onClick={() => answer(false)} disabled={waiting}>{d('editKeep')}</button>
                </div>
              </div>
            )}
          </div>
          <form className={s.form} onSubmit={send}>
            <label htmlFor="assistant-input" className={s.srOnly}>{t('placeholder')}</label>
            <input id="assistant-input" ref={input} dir="auto" className={s.input} value={text} onChange={(e) => setText(e.target.value)}
              placeholder={edit ? d('editPlaceholder') : t('placeholder')} maxLength={edit ? MAX_EDIT : MAX_MESSAGE} />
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
