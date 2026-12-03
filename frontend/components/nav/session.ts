'use client';

import { useEffect, useState } from 'react';

// MOCK until accounts exist in the backend (needs user_id on the Room + auth endpoints, see docs/API.md).
// Preview the signed-in nav by opening the page with ?as=user
export type Session = {
  initial: string;
  roomCount: number;
  /** The room the user hasn't finished, if any. step = how many of the 7 steps are done. */
  current: { name: { ar: string; en: string }; step: number } | null;
};

const MOCK_USER: Session = {
  initial: 'أ',
  roomCount: 3,
  current: { name: { ar: 'غرفة النوم', en: 'bedroom' }, step: 3 },
};

/** signedIn: app screens always show the signed-in nav (mock user for now). */
export function useSession(signedIn = false): Session | null {
  const [session, setSession] = useState<Session | null>(null);
  useEffect(() => {
    const as = new URLSearchParams(window.location.search).get('as');
    if (signedIn || as === 'user') setSession(MOCK_USER);
  }, [signedIn]);
  return session;
}
