'use client';

import { useTransition } from 'react';
import { useRouter } from 'next/navigation';
import { useLocale } from 'next-intl';

export type Lang = 'ar' | 'en';

// Same name as LOCALE_COOKIE in i18n/request.ts (that file is server-only).
const COOKIE = 'NEXT_LOCALE';

/**
 * The app language. The server reads it from a cookie (i18n/request.ts) and sets <html lang dir>,
 * so switching = write the cookie + refresh. Same API as before: { lang, dir, setLang, toggle }.
 */
export function useLang() {
  const lang = useLocale() as Lang;
  const router = useRouter();
  const [, startTransition] = useTransition();

  const setLang = (next: Lang) => {
    if (next === lang) return;
    document.cookie = `${COOKIE}=${next}; path=/; max-age=31536000; samesite=lax`;
    startTransition(() => router.refresh());
  };

  const dir: 'rtl' | 'ltr' = lang === 'ar' ? 'rtl' : 'ltr';
  return { lang, dir, setLang, toggle: () => setLang(lang === 'ar' ? 'en' : 'ar') };
}
