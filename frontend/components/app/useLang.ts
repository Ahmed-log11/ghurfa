'use client';

import { useEffect, useState } from 'react';

export type Lang = 'ar' | 'en';

const KEY = 'ghurfa.lang';

/** Language for the app screens. Remembered in this browser, applied to <html lang dir>. */
export function useLang() {
  const [lang, setLang] = useState<Lang>('ar');

  useEffect(() => {
    try {
      const saved = localStorage.getItem(KEY);
      if (saved === 'ar' || saved === 'en') setLang(saved);
    } catch { /* storage blocked: stay on Arabic */ }
  }, []);

  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr';
    try { localStorage.setItem(KEY, lang); } catch { /* ignore */ }
  }, [lang]);

  const dir: 'rtl' | 'ltr' = lang === 'ar' ? 'rtl' : 'ltr';
  return { lang, dir, setLang, toggle: () => setLang((l) => (l === 'ar' ? 'en' : 'ar')) };
}
