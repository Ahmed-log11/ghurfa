'use client';

/**
 * EditChat.tsx
 *
 * Owner: Raghad (screen 6)
 * Purpose: the edit chat under the finished design.
 * - POST /rooms/{id}/edit with the user's message. The backend answers, and may propose changes.
 * - Proposed changes wait for the user: Apply → POST /edit/confirm {accept: true}, Keep → {accept: false}.
 *   Nothing in the design changes before that (project rule: the user confirms before any change).
 * - A typed "yes" can also apply the waiting change (EditResponse.applied): the room is then reloaded.
 * Replies are the backend's text, shown as data.
 *
 * TODO(Raghad): merge this chat into the side assistant (AssistantFab, /assist) later, so screen 6
 * has one chat: on screen 6 the assistant would send to /edit and show the Apply / Keep buttons.
 * Needs Ahmed's agreement (AssistantFab is his). Until then this chat is the only way to edit the design.
 */

import { useEffect, useRef, useState, type RefObject } from 'react';
import { useTranslations } from 'next-intl';
import { confirmEdit, errorText, getRoom, sendEdit, type Lang } from '@/lib/api';
import type { ProposedChange, Room } from '@/lib/room';
import s from './flow.module.css';

/** EditRequest.message: 1 to 500 characters. */
const MAX_MESSAGE = 500;

type Msg = { from: 'me' | 'bot'; text: string; error?: boolean };

export default function EditChat({ room, lang, onRoom, text, setText, inputRef }: {
  room: Room;
  lang: Lang;
  /** the room after an applied change */
  onRoom: (room: Room) => void;
  /** the input, kept by the screen so "Swap" can fill it in */
  text: string;
  setText: (v: string) => void;
  inputRef: RefObject<HTMLInputElement | null>;
}) {
  const t = useTranslations('design');
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [pending, setPending] = useState<ProposedChange[] | null>(null);
  const [waiting, setWaiting] = useState(false);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight }); }, [msgs, pending]);

  const say = (m: Msg) => setMsgs((cur) => [...cur, m]);

  /** A change in words: "Swap · Bed". Unknown products (an add) show their catalog id. */
  const describe = (c: ProposedChange) => {
    const ops = t.raw('editOps') as Record<ProposedChange['op'], string>;
    const it = (room.items ?? []).find((x) => x.product_id === c.product_id);
    const piece = it ? t(`categories.${it.category}`) : c.product_id;
    return `${ops[c.op]} · ${piece}`;
  };

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = text.trim();
    if (!q || waiting) return;
    say({ from: 'me', text: q });
    setText('');
    setWaiting(true);
    try {
      const res = await sendEdit(room.id, q);
      say({ from: 'bot', text: res.reply });
      // A new message that proposes nothing drops the old proposal on the backend too.
      setPending(res.requires_confirmation && res.proposed_changes.length ? res.proposed_changes : null);
      if (res.applied) onRoom(await getRoom(room.id));
    } catch (err) {
      say({ from: 'bot', text: errorText(err, lang), error: true });
    } finally {
      setWaiting(false);
    }
  };

  const answer = async (accept: boolean) => {
    if (waiting) return;
    setWaiting(true);
    try {
      const res = await confirmEdit(room.id, accept);
      if (res.applied) onRoom(res.room);
      say({ from: 'bot', text: accept ? t('editApplied') : t('editDropped') });
      setPending(null);
    } catch (err) {
      // e.g. the room changed since the proposal: the change is dropped on the backend.
      say({ from: 'bot', text: errorText(err, lang), error: true });
      setPending(null);
    } finally {
      setWaiting(false);
    }
  };

  const bubble = (m: Msg): React.CSSProperties => ({
    margin: 0, padding: '8px 12px', borderRadius: 14, maxWidth: '85%', fontSize: 14, lineHeight: 1.6,
    alignSelf: m.from === 'me' ? 'flex-end' : 'flex-start',
    background: m.from === 'me' ? 'var(--twist)' : 'transparent',
    color: m.from === 'me' ? '#1F2A1A' : m.error ? '#E8A39A' : 'inherit',
    border: m.from === 'me' ? 0 : '1px solid var(--line)',
    whiteSpace: 'pre-wrap',
  });

  return (
    <section className={s.card} aria-label={t('editTitle')} style={{ gap: 10 }}>
      <div className={s.rowBetween}>
        <span style={{ fontSize: 15, fontWeight: 500 }}>{t('editTitle')}</span>
        <span className={s.small}>{t('editSafe')}</span>
      </div>

      <div ref={list} aria-live="polite" aria-busy={waiting}
        style={{ display: 'flex', flexDirection: 'column', gap: 8, maxHeight: 260, overflowY: 'auto' }}>
        <p style={bubble({ from: 'bot', text: '' })}>{t('editHello')}</p>
        {msgs.map((m, i) => <p key={i} dir="auto" style={bubble(m)}>{m.text}</p>)}
        {waiting && <p style={bubble({ from: 'bot', text: '' })}>{t('editTyping')}</p>}
      </div>

      {pending && (
        <div className={s.viewBanner} role="group" aria-label={t('editPending')} style={{ flexDirection: 'column', alignItems: 'stretch', gap: 8 }}>
          <span>{t('editPending')}</span>
          <ul style={{ margin: 0, paddingInlineStart: 18 }}>
            {pending.map((c, i) => <li key={i} className={s.small}>{describe(c)}</li>)}
          </ul>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button type="button" className={s.goldBtn} onClick={() => answer(true)} disabled={waiting}>{t('editApply')}</button>
            <button type="button" className={s.ghostBtn} onClick={() => answer(false)} disabled={waiting}>{t('editKeep')}</button>
          </div>
        </div>
      )}

      <form onSubmit={send} style={{ display: 'flex', gap: 8 }}>
        <label htmlFor="edit-input" className={s.srOnly}>{t('editPlaceholder')}</label>
        <input id="edit-input" ref={inputRef} className={s.textInput} style={{ flex: 1 }} dir="auto"
          value={text} onChange={(e) => setText(e.target.value)} placeholder={t('editPlaceholder')} maxLength={MAX_MESSAGE} />
        <button type="submit" className={s.goldBtn} disabled={waiting || !text.trim()} aria-busy={waiting}>{t('editSend')}</button>
      </form>
    </section>
  );
}
