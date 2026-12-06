import { cookies } from 'next/headers';
import { getRequestConfig } from 'next-intl/server';

export const LOCALES = ['ar', 'en'] as const;
export type Locale = (typeof LOCALES)[number];
export const DEFAULT_LOCALE: Locale = 'ar';

/** Cookie that holds the user's language. Set by useLang().toggle(). */
export const LOCALE_COOKIE = 'NEXT_LOCALE';

const isLocale = (v: string | undefined): v is Locale => LOCALES.includes(v as Locale);

// The language comes from a cookie, not the URL: /design stays /design in both languages.
export default getRequestConfig(async () => {
  const saved = (await cookies()).get(LOCALE_COOKIE)?.value;
  const locale = isLocale(saved) ? saved : DEFAULT_LOCALE;
  return {
    locale,
    messages: (await import(`../messages/${locale}.json`)).default,
  };
});
