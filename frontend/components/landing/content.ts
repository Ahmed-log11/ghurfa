// Landing data: ids, prices and images. All text lives in messages/{ar,en}.json under "landing".
// PRICES: sample numbers for the demo only. Before showing this publicly,
// replace them with real products and prices from data/catalog (rule: prices come from the store).

/** Names: landing.products.<id> */
export const PRODUCTS = [
  { id: 'bed', price: 4900 },
  { id: 'wardrobe', price: 3750 },
  { id: 'armchair', price: 1690 },
  { id: 'nightstand', price: 550 },
  { id: 'rug', price: 1450 },
  { id: 'pendant', price: 640 },
  { id: 'plant', price: 320 },
] as const;

export const SAMPLE_TOTAL = PRODUCTS.reduce((s, p) => s + p.price, 0) + 550; // two nightstands

/** Hero furniture images. Cutouts live in public/landing/hero (see scripts/README.md). Alt text: landing.heroAlt.<id> */
export const HERO_PIECES = [
  { id: 'side-table', src: '/landing/hero/side-table.webp' },
  { id: 'floor-lamp', src: '/landing/hero/floor-lamp.webp' },
  { id: 'armchair', src: '/landing/hero/armchair.webp' },
  { id: 'sofa', src: '/landing/hero/sofa.webp' },
] as const;

/** Result gallery: generated illustrations and Unsplash photos (Clay Banks), not our products: never show prices next to them. Names: landing.roomNames.<id> */
export const ROOMS = [
  // ready: false shows "Coming soon" without requesting a file that isn't there yet
  { id: 'bedroom', src: '/landing/rooms/bedroom.webp', ready: true },
  { id: 'majlis', src: '/landing/rooms/majlis.webp', ready: false },
  { id: 'living', src: '/landing/rooms/living.webp', ready: true },
  { id: 'kids', src: '/landing/rooms/kids.webp', ready: false },
] as const;
