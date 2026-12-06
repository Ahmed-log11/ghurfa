// Front-end state of one room in the design flow.
// MOCK: openings, pieces and prices are samples until the backend routes exist
// (photo routes → openings, design route SSE → pieces, shopping routes → items).
// This is NOT the Room schema; when wiring the API, map from backend/schemas/room.py, don't change it here.
// Real backend data lives in `backendRoom` (types in lib/room.ts).

import type { Room, RoomType, Wall } from '@/lib/room';
// Screen 4 (Ahmed)
import type { StyleDNA } from '@/lib/room';
// Screen 2 (Basma)
import type { Opening as BackendOpening } from '@/lib/room';
// Screens 3 and 6 (Raghad)
import type { Category, Intake } from '@/lib/room';
// Screen 7 (Shaden)
import type { ShoppingList } from '@/lib/room';

/** Photo slot i on step 1 is this wall. */
export const WALLS: Wall[] = ['north', 'east', 'south', 'west'];

/** Room type chip i → backend RoomType; null = not supported by the backend yet ("Soon"). */
export const ROOM_TYPES: (RoomType | null)[] = ['bedroom', 'majlis', null, null, null];

export type Opening = { kind: 'door' | 'window' | 'ac'; conf: number; confirmed: boolean; box: [number, number, number, number] };

export type FlowState = {
  roomId: string;
  name: { ar: string; en: string };
  step: number;
  /** furthest step reached (7 = design finished once) */
  reached: number;
  view: boolean;
  type: number;
  /** width, length, height in cm — from the tape measure only */
  dims: [number, number, number];
  /** Previews, slot i = WALLS[i]. '' = on the backend but no preview (the API does not serve photos back). */
  photos: string[];
  /** Same index as photos: the File while it is not uploaded yet, null once on the backend (or a mock sample). */
  photoFiles: (File | null)[];
  /** The room as the backend last returned it (openings from the room scout included); null until created. */
  backendRoom: Room | null;
  openings: Opening[];
  who: number[];
  budget: number;
  prios: number[];
  prayer: boolean;
  palette: number;
  inspiration: string[];
  pinLinks: string[];
  work: number;
  // Screen 4 (Ahmed): taste, real rooms only (mock rooms keep using palette / inspiration above)
  /** the backend's Style DNA (GET /taste or the last POST answer); null = none yet */
  styleDna: StyleDNA | null;
  /** index in PALETTES saved on the backend; null = no palette picked yet (Continue needs one) */
  paletteSaved: number | null;
  /** a palette save or an inspiration upload is running: Continue waits */
  tasteBusy: boolean;
  // Screen 5 (Ahmed)
  /** POST /design is streaming: Back and the step rail are locked */
  designRunning: boolean;
  // Screen 2 (Basma): real rooms only (mock rooms keep using `openings` above)
  /** the user's edited list of openings, saved with PATCH /openings on Continue; null = not loaded yet */
  openingsDraft: BackendOpening[] | null;
  // Screen 7 (Shaden): shopping, real rooms only (mock rooms keep ITEMS / TOTAL)
  /** the last GET /shopping or swap answer; null = not loaded yet */
  shopping: ShoppingList | null;
};

export const PALETTES = [
  ['#E9DCC4', '#C9A97E', '#8C6B4A', '#3E3226'],
  ['#E4E6D6', '#A3B27C', '#5F6B45', '#2C3624'],
  ['#F6F4EF', '#DCCFB8', '#A98B63', '#4A3B2A'],
  ['#DCE3E8', '#8FA6B5', '#3E5566', '#1F2A33'],
];

// ---------- Screen 4 (Ahmed): taste ----------

/** POST /taste/inspiration takes at most 10 images (backend MAX_IMAGES). */
export const MAX_INSPIRATION = 10;

/** Which PALETTES entry the backend saved, or null. After a pick, style_dna.palette is exactly
 *  those colours; with images only it holds image colours, which match no entry. */
export function savedPaletteIndex(dna: StyleDNA | null): number | null {
  if (!dna) return null;
  const same = (p: string[]) => p.length === dna.palette.length && p.every((c, k) => c.toLowerCase() === dna.palette[k].toLowerCase());
  const i = PALETTES.findIndex(same);
  return i >= 0 ? i : null;
}

export type Item = {
  name: { ar: string; en: string };
  /** catalog W × D × H in cm (sample) */
  size: [number, number, number];
  price: number;
  store: string;
  color: string;
  /** placement from the solver, cm from the room's top-left corner; rotated = width runs along y */
  at: [number, number];
  rotated?: boolean;
  flat?: boolean;
  qty?: number;
};

// Placed inside a 420 × 380 cm room.
export const ITEMS: Item[] = [
  { name: { ar: 'سرير مزدوج', en: 'Double bed' }, size: [160, 200, 95], price: 3450, store: 'IKEA', color: '#B8916A', at: [130, 10] },
  { name: { ar: 'طاولة سرير', en: 'Nightstand' }, size: [45, 40, 55], price: 390, store: 'Home Centre', color: '#8C6B4A', at: [80, 10], qty: 2 },
  { name: { ar: 'خزانة ملابس ببابين', en: '2-door wardrobe' }, size: [100, 58, 201], price: 2100, store: 'IKEA', color: '#E6DCC4', at: [5, 120], rotated: true },
  { name: { ar: 'مكتب', en: 'Desk' }, size: [120, 60, 75], price: 1250, store: 'Home Centre', color: '#C9A97E', at: [355, 150], rotated: true },
  { name: { ar: 'كرسي مخملي', en: 'Velvet armchair' }, size: [72, 78, 80], price: 1890, store: 'Abyat', color: '#B8924A', at: [265, 290] },
  { name: { ar: 'سجادة', en: 'Rug' }, size: [160, 230, 1], price: 980, store: 'Abyat', color: '#8F9C6A', at: [130, 140], flat: true },
  { name: { ar: 'مصباح أرضي', en: 'Floor lamp' }, size: [30, 30, 160], price: 420, store: 'Home Centre', color: '#3E3226', at: [345, 340] },
];

/** Second nightstand sits on the other side of the bed. */
export const EXTRA_PLACEMENTS: { of: number; at: [number, number] }[] = [{ of: 1, at: [295, 10] }];

/** Prayer spot, kept clear (not a product). */
export const PRAYER_SPOT = { at: [55, 250] as [number, number], size: [70, 120] as [number, number] };

export const PLAN_ROOM: [number, number] = [420, 380];

export const itemTotal = (it: Item) => it.price * (it.qty ?? 1);
export const TOTAL = ITEMS.reduce((a, it) => a + itemTotal(it), 0);

/** footprint on the plan: x, y, w, d in cm */
export function footprints() {
  const fp = (it: Item, at: [number, number]) => {
    const [w, d] = it.rotated ? [it.size[1], it.size[0]] : [it.size[0], it.size[1]];
    return { x: at[0], y: at[1], w, d, h: it.size[2], color: it.color, flat: !!it.flat };
  };
  return [
    ...ITEMS.map((it) => fp(it, it.at)),
    ...EXTRA_PLACEMENTS.map((e) => fp(ITEMS[e.of], e.at)),
  ];
}

const MOCK_OPENINGS: Opening[] = [
  { kind: 'door', conf: 0.97, confirmed: true, box: [61, 10, 24, 66] },
  { kind: 'window', conf: 0.93, confirmed: true, box: [9, 20, 28, 46] },
  { kind: 'ac', conf: 0.64, confirmed: false, box: [29, 6, 26, 13] },
];

const ROOMS: Record<string, { name: { ar: string; en: string }; type: number; dims: [number, number, number]; reached: number }> = {
  bedroom: { name: { ar: 'غرفة النوم', en: 'Bedroom' }, type: 0, dims: [420, 380, 300], reached: 4 },
  living: { name: { ar: 'غرفة المعيشة', en: 'Living room' }, type: 2, dims: [520, 460, 320], reached: 7 },
  majlis: { name: { ar: 'المجلس', en: 'Majlis' }, type: 1, dims: [600, 450, 320], reached: 7 },
};

/** The sample rooms (?room=bedroom|living|majlis) and 'new' never touch the backend. */
export const isMockRoom = (roomId: string | null) => !roomId || roomId === 'new' || roomId in ROOMS;

export const TYPE_NAMES: Record<RoomType, { ar: string; en: string }> = {
  bedroom: { ar: 'غرفة النوم', en: 'Bedroom' },
  majlis: { ar: 'المجلس', en: 'Majlis' },
};

/** State for a room loaded from the backend (GET /rooms/{id}). Later steps still use the mock fields. */
export function stateFromRoom(room: Room, step: number | null): FlowState {
  const reached = Math.min(Math.max(step ?? 1, 1), 7);
  // Slots are filled in wall order, so the uploaded walls are a prefix: north, east, ...
  let slots = 0;
  while (slots < WALLS.length && room.photos.some((p) => p.wall === WALLS[slots])) slots++;
  return {
    ...initialState(null, null),
    roomId: room.id,
    name: TYPE_NAMES[room.room.type],
    step: reached,
    reached,
    type: ROOM_TYPES.indexOf(room.room.type),
    dims: [room.room.width_cm, room.room.length_cm, room.room.height_cm],
    photos: Array(slots).fill(''),
    photoFiles: Array(slots).fill(null),
    backendRoom: room,
    ...intakeFields(room.intake), // Screen 3 (Raghad)
  };
}

export function initialState(roomId: string | null, step: number | null): FlowState {
  const known = roomId ? ROOMS[roomId] : undefined;
  const reached = known ? known.reached : 1;
  const s = Math.min(Math.max(step ?? reached, 1), reached);
  const photos = known ? ['/landing/rooms/bedroom.webp', '/landing/rooms/living.webp'] : [];
  return {
    roomId: known ? roomId! : 'new',
    name: known ? known.name : { ar: 'غرفة جديدة', en: 'New room' },
    step: s,
    reached,
    view: false,
    type: known ? known.type : 0,
    dims: known ? known.dims : [420, 380, 300],
    photos,
    photoFiles: photos.map(() => null),
    backendRoom: null,
    openings: MOCK_OPENINGS.map((o) => ({ ...o, confirmed: known ? (reached > 2 || o.confirmed) : o.confirmed })),
    who: [1],
    budget: 15000,
    prios: [0],
    prayer: true,
    palette: 1,
    inspiration: known ? ['/landing/rooms/living.webp', '/landing/band/cozy-room.webp'] : [],
    pinLinks: [],
    // Screen 4 (Ahmed)
    styleDna: null,
    paletteSaved: null,
    tasteBusy: false,
    // Screen 5 (Ahmed)
    designRunning: false,
    // Screen 2 (Basma)
    openingsDraft: null,
    // Screen 7 (Shaden)
    shopping: null,
    work: reached >= 6 ? 5 : 0,
  };
}

export const money = (n: number, lang: 'ar' | 'en') => `${n.toLocaleString('en-US')} ${lang === 'ar' ? 'ر.س' : 'SAR'}`;

// ---------- Screen 3 (Raghad): intake questions ----------

/** Option values, same order as the chips (backend/nodes/intake_questions.py QUESTIONS). */
export const WHO_VALUES = ['me', 'couple', 'kids', 'guests'] as const;
export const PRIO_VALUES = ['storage', 'cozy', 'work_desk', 'lighting', 'space'] as const;

/** The saved intake → the screen's taps. Unanswered parts keep the screen's defaults. */
export function intakeFields(intake: Intake | null | undefined): Partial<FlowState> {
  if (!intake) return {};
  const idx = (values: readonly string[], picked: string[]) =>
    picked.map((v) => values.indexOf(v)).filter((i) => i >= 0);
  const out: Partial<FlowState> = {};
  const who = idx(WHO_VALUES, intake.users ? intake.users.split(',') : []);
  if (who.length) out.who = who;
  const prios = idx(PRIO_VALUES, intake.priorities);
  if (prios.length) out.prios = prios;
  if (intake.budget_sar != null) out.budget = intake.budget_sar;
  return out;
}

// ---------- Screen 6 (Raghad): the real design ----------

/** Colour of a piece on the plan and in 3D (the catalog has no colour field). */
export const CATEGORY_COLORS: Record<Category, string> = {
  bed: '#B8916A', wardrobe: '#E6DCC4', nightstand: '#8C6B4A', sofa: '#B8924A', table: '#C9A97E',
  rug: '#8F9C6A', lighting: '#3E3226', decor: '#A3B27C', desk_chair: '#5F6B45', prayer_mat: '#C9A45C',
  tv_unit: '#4A3B2A', desk: '#C9A97E',
};
