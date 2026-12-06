import createNextIntlPlugin from 'next-intl/plugin';

// Points next-intl at i18n/request.ts (language + messages).
const withNextIntl = createNextIntlPlugin('./i18n/request.ts');

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  transpilePackages: ['three'],
};

export default withNextIntl(nextConfig);
