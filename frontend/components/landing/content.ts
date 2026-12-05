// All landing copy, in Arabic and English.
// PRICES: sample numbers for the demo only. Before showing this publicly,
// replace them with real products and prices from data/catalog (rule: prices come from the store).

export type Lang = 'ar' | 'en';

export const PRODUCTS = [
  { id: 'bed', price: 4900, ar: 'سرير خشب 160', en: 'Oak bed 160' },
  { id: 'wardrobe', price: 3750, ar: 'دولاب', en: 'Wardrobe' },
  { id: 'armchair', price: 1690, ar: 'كرسي مخمل', en: 'Velvet armchair' },
  { id: 'nightstand', price: 550, ar: 'كومودينة', en: 'Nightstand' },
  { id: 'rug', price: 1450, ar: 'سجادة صوف', en: 'Wool rug' },
  { id: 'pendant', price: 640, ar: 'إضاءة معلقة', en: 'Pendant light' },
  { id: 'plant', price: 320, ar: 'نبتة', en: 'Floor plant' },
] as const;

export const SAMPLE_TOTAL = PRODUCTS.reduce((s, p) => s + p.price, 0) + 550; // two nightstands

/** Hero furniture images. Cutouts live in public/landing/hero (see scripts/README.md). */
export const HERO_PIECES = [
  { id: 'side-table', src: '/landing/hero/side-table.webp', alt: { ar: 'طاولة جانبية من خشب الجوز', en: 'Walnut side table' } },
  { id: 'floor-lamp', src: '/landing/hero/floor-lamp.webp', alt: { ar: 'إضاءة أرضية', en: 'Floor lamp' } },
  { id: 'armchair', src: '/landing/hero/armchair.webp', alt: { ar: 'كرسي بوكليه', en: 'Bouclé armchair' } },
  { id: 'sofa', src: '/landing/hero/sofa.webp', alt: { ar: 'كنبة بوكليه منحنية', en: 'Curved bouclé sofa' } },
] as const;

/** Result gallery: generated illustrations and Unsplash photos (Clay Banks), not our products: never show prices next to them. */
export const ROOMS = [
  // ready: false shows "Coming soon" without requesting a file that isn't there yet
  { id: 'bedroom', src: '/landing/rooms/bedroom.webp', ar: 'غرفة نوم', en: 'Bedroom', ready: true },
  { id: 'majlis', src: '/landing/rooms/majlis.webp', ar: 'مجلس', en: 'Majlis', ready: false },
  { id: 'living', src: '/landing/rooms/living.webp', ar: 'صالة', en: 'Living room', ready: true },
  { id: 'kids', src: '/landing/rooms/kids.webp', ar: 'غرفة أطفال', en: "Kids' room", ready: false },
] as const;

export const copy = {
  ar: {
    brandAr: 'غرفة',
    brandEn: 'Ghurfa',
    nav: { how: 'كيف يشتغل', rooms: 'غرف', rules: 'قواعدنا', lang: 'EN', cta: 'صمّم غرفتي' },
    hero: {
      eyebrow: 'مصمّم داخلي بالذكاء الاصطناعي',
      title: 'من غرفة عادية… لغرفة تشبهك.',
      accent: 'تشبهك',
      body: 'قِس غرفتك، وورّنا ذوقك، وخذ تصميم 3D بأثاث حقيقي من متاجر سعودية.',
      cta: 'صمّم غرفتي',
      hint: 'انزل وشوف وين رايح الأثاث',
    },
    journey: 'كل قطعة لها مكان.',
    howEyebrow: 'كيف يشتغل',
    steps: [
      { n: '01', title: 'غرفة فاضية، بمقاساتها.', body: 'العرض والطول والارتفاع من المتر، وصورك تحدد الأبواب والشبابيك. ما نخمّن أي مقاس من صورة.' },
      { n: '02', title: 'أول القطع، في مكانها.', body: 'أثاث حقيقي من متاجر سعودية، بمقاسات الكتالوج. ونتأكد من كل ممر وكل باب.' },
      { n: '03', title: 'غرفة كاملة، على ذوقك.', body: 'ألوانك وصورك من Pinterest تكمّل التصميم، وتطلع لك قائمة مشتريات بأسعار المتجر.', totalLabel: 'المجموع · أسعار تجريبية' },
    ],
    roomsEyebrow: 'غرف من غرفة',
    roomsTitle: 'كل غرفة، بذوق صاحبها.',
    roomsNote: 'صورة للإلهام',
    roomsSoon: 'قريباً',
    checks: { walk: '60 سم ✓', wardrobe: '90 سم ✓', door: 'الباب يفتح ✓' },
    detect: { window: 'شباك', door: 'باب', ac: 'مكيف' },
    dims: { w: '420 سم', d: '380 سم', h: '270 سم' },
    rulesTitle: 'قواعد ما نكسرها',
    rulesHeading: 'ذكاء اصطناعي يعرف وش ما يخمّنه.',
    rules: [
      { k: 'سم', t: 'المقاسات من المتر، مو من الصورة', b: 'مقاس الغرفة منك، ومقاس المنتج من كتالوج المتجر، ونخلي 5 سم هامش في كل مسافة.' },
      { k: 'ر.س', t: 'الأسعار من المتجر', b: 'الذكاء الاصطناعي ما يكتب سعر من عنده. كل منتج له رابط للمتجر اللي يبيعه.' },
      { k: 'تمام؟', t: 'ما يتغير شي بدونك', b: 'اطلب أرخص أو أدفى أو تخزين أكثر. تشوف التغيير وتوافق عليه قبل.' },
    ],
    finalTitle: 'جيب المتر.',
    finalBody: 'خمس خطوات، وغرفتك جاهزة للشراء.',
    footer: 'غرفة · مشروع تخرج أكاديمية طويق',
    credit: 'صور: Clay Banks على Unsplash',
    bandEyebrow: 'غرفتك الجاية',
    sar: 'ر.س',
  },
  en: {
    brandAr: 'غرفة',
    brandEn: 'Ghurfa',
    nav: { how: 'How it works', rooms: 'Rooms', rules: 'Our rules', lang: 'عربي', cta: 'Design my room' },
    hero: {
      eyebrow: 'AI interior designer',
      title: 'From just a room, to your room.',
      accent: 'your',
      body: 'Measure it, show us your taste, and get a 3D design with real furniture from Saudi stores.',
      cta: 'Design my room',
      hint: 'Scroll to see where it all goes',
    },
    journey: 'Every piece has its place.',
    howEyebrow: 'How it works',
    steps: [
      { n: '01', title: 'An empty room, in its real size.', body: 'Width, length and height from your tape; your photos mark the doors and windows. We never guess a size from a photo.' },
      { n: '02', title: 'The first pieces, where they fit.', body: 'Real furniture from Saudi stores, at catalog sizes, with every walkway and door checked.' },
      { n: '03', title: 'A finished room, in your taste.', body: 'Your colours and Pinterest saves complete the design, with a shopping list at store prices.', totalLabel: 'Total · sample prices' },
    ],
    roomsEyebrow: 'Rooms by Ghurfa',
    roomsTitle: 'Every room, in its owner’s taste.',
    roomsNote: 'For inspiration',
    roomsSoon: 'Coming soon',
    checks: { walk: '60 cm ✓', wardrobe: '90 cm ✓', door: 'Door swing ✓' },
    detect: { window: 'Window', door: 'Door', ac: 'AC' },
    dims: { w: '420 cm', d: '380 cm', h: '270 cm' },
    rulesTitle: "Rules we don't break",
    rulesHeading: 'An AI that knows what not to guess.',
    rules: [
      { k: 'cm', t: 'Sizes come from a tape, not a photo', b: 'Your room size comes from you, product sizes from the store catalog, with a 5 cm margin on every gap.' },
      { k: 'SAR', t: 'Prices come from the store', b: 'The AI never writes a price itself. Every item links to the store that sells it.' },
      { k: 'OK?', t: 'Nothing changes without you', b: 'Ask for cheaper, cozier or more storage. You see the change and approve it first.' },
    ],
    finalTitle: 'Grab a tape measure.',
    finalBody: 'Five steps, and your room is ready to buy.',
    footer: 'Ghurfa · Tuwaiq Academy capstone',
    credit: 'Photos: Clay Banks on Unsplash',
    bandEyebrow: 'Your next room',
    sar: 'SAR',
  },
};

export type Copy = (typeof copy)['ar'];
