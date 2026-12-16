import createNextIntlPlugin from 'next-intl/plugin';

// Points next-intl at i18n/request.ts (language + messages).
const withNextIntl = createNextIntlPlugin('./i18n/request.ts');

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  transpilePackages: ['three'],
  // Short shareable link to the demo video.
  async redirects() {
    return [
      {
        source: '/demo',
        destination: 'https://drive.google.com/file/d/1DUOjPoqMQVKMTTHNIhVF8Da_8Sas-8aY/view',
        permanent: false,
      },
    ];
  },
};

export default withNextIntl(nextConfig);
