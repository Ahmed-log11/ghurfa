'use client';

import { useEffect, useState, type ReactNode } from 'react';
import { api, getToken, type RoomSummary, type User } from '@/lib/api';

/** What the nav needs about the signed-in user. */
export type Session = {
  initial: string;
  roomCount: number;
  /** The most recent room the user hasn't finished, if any. step = how many of the 7 steps are done. */
  current: { id: string; name: { ar: string; en: string }; step: number } | null;
};

export type Account =
  | { status: 'loading' }
  | { status: 'signedOut' }
  | { status: 'signedIn'; user: User; rooms: RoomSummary[] }
  | { status: 'error'; error: unknown };

/** Room names by type (GET /rooms only sends the type). */
export const ROOM_NAMES: Record<RoomSummary['type'], { ar: string; en: string }> = {
  bedroom: { ar: 'غرفة النوم', en: 'Bedroom' },
  majlis: { ar: 'المجلس', en: 'Majlis' },
};

// One request pair per page load, shared by every component that asks (nav, profile, guard).
let pending: Promise<Account> | null = null;
// Every mounted useAccount, so a change (a deleted room) reaches the nav and the page at once.
const listeners = new Set<(a: Account) => void>();

/**
 * After DELETE /rooms/{id}: drop the room from the shared account. The profile list, the nav's
 * room count and its "Continue" link (which may have pointed at this room) all update.
 */
export function removeRoom(id: string): void {
  if (!pending) return;
  pending = pending.then((a) => (a.status === 'signedIn' ? { ...a, rooms: a.rooms.filter((r) => r.id !== id) } : a));
  pending.then((a) => listeners.forEach((l) => l(a)));
}

async function fetchAccount(): Promise<Account> {
  if (!getToken()) return { status: 'signedOut' };
  try {
    const [user, rooms] = await Promise.all([api<User>('/auth/me'), api<RoomSummary[]>('/rooms')]);
    return { status: 'signedIn', user, rooms };
  } catch (err) {
    // api() already forgot an expired or revoked token
    if (!getToken()) return { status: 'signedOut' };
    return { status: 'error', error: err };
  }
}

/** The signed-in user and their rooms (GET /auth/me + GET /rooms). */
export function useAccount(): Account {
  const [account, setAccount] = useState<Account>({ status: 'loading' });
  useEffect(() => {
    let live = true;
    pending ??= fetchAccount();
    pending.then((a) => { if (live) setAccount(a); });
    listeners.add(setAccount);
    return () => { live = false; listeners.delete(setAccount); };
  }, []);
  return account;
}

/** Nav session: null while loading and when signed out. */
export function useSession(_signedIn = false): Session | null {
  const account = useAccount();
  if (account.status !== 'signedIn') return null;
  const { user, rooms } = account;
  const open = rooms.find((r) => r.step < 7); // list is newest first
  return {
    initial: (user.name.trim()[0] ?? '?').toUpperCase(),
    roomCount: rooms.length,
    current: open ? { id: open.id, name: ROOM_NAMES[open.type], step: open.step } : null,
  };
}

/** /signin?next=<this page>, so the user comes back here after signing in. */
export function signInUrl(): string {
  return `/signin?next=${encodeURIComponent(window.location.pathname + window.location.search)}`;
}

/**
 * Wrap a screen that needs an account: signed-out users (or an expired token) go to
 * /signin and come back here after. Renders nothing until the session is confirmed.
 */
export function RequireSignIn({ children }: { children: ReactNode }): ReactNode {
  const account = useAccount();
  useEffect(() => {
    if (account.status === 'signedOut') window.location.replace(signInUrl());
  }, [account.status]);
  // 'error' (e.g. API down) still shows the screen: the screen's own calls will report it.
  return account.status === 'signedIn' || account.status === 'error' ? children : null;
}
