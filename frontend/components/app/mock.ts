// MOCK data for the app screens until the backend has accounts and a rooms list
// (needs user_id on the Room + list/auth endpoints, see docs/API.md).
// Prices here are SAMPLES for the design only, not catalog prices.

export type Bi = { ar: string; en: string };

export type RoomSummary = {
  id: string;
  name: Bi;
  img: string;
  /** width × length in cm, from the tape measure */
  dims: [number, number];
  /** how many of the 7 steps are done (7 = finished) */
  step: number;
  total?: number;
  items?: number;
  stores?: number;
};

export const MOCK_PROFILE = {
  initial: 'أ',
  name: { ar: 'أحمد', en: 'Ahmed' },
  email: 'name@example.com',
  city: { ar: 'الرياض', en: 'Riyadh' },
  since: { ar: 'معنا من ديسمبر ٢٠٢٦', en: 'Member since December 2026' },
};

export const MOCK_ROOMS: RoomSummary[] = [
  { id: 'bedroom', name: { ar: 'غرفة النوم', en: 'Bedroom' }, img: '/landing/rooms/bedroom.webp', dims: [420, 380], step: 3 },
  { id: 'living', name: { ar: 'الصالة', en: 'Living room' }, img: '/landing/rooms/living.webp', dims: [520, 460], step: 7, total: 18450, items: 9, stores: 3 },
  { id: 'majlis', name: { ar: 'المجلس', en: 'Majlis' }, img: '/landing/band/cozy-room.webp', dims: [600, 450], step: 7, total: 12300, items: 7, stores: 2 },
];

export const sar = (n: number, lang: 'ar' | 'en') => `${n.toLocaleString('en-US')} ${lang === 'ar' ? 'ر.س' : 'SAR'}`;
