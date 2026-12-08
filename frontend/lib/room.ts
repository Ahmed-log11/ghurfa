/**
 * room.ts
 *
 * Owner: Ahmed
 * Purpose: TypeScript mirror of the Room state fields the frontend uses now.
 * Source of truth: backend/schemas/room.py (Room, RoomInfo, Photo, Opening, Wall, RoomType),
 * backend/schemas/api.py (CreateRoomRequest) and backend/app/routes/photos.py (PhotosResponse).
 * Names match the backend exactly. Add fields here only when a screen needs them; never invent one.
 * Units: cm.
 */

export type Wall = 'north' | 'east' | 'south' | 'west';
export type RoomType = 'bedroom' | 'majlis';
export type OpeningKind = 'door' | 'window' | 'ac';

/** From the tape measure. Never estimated from a photo. */
export type RoomInfo = {
  type: RoomType;
  width_cm: number;  // x axis, west -> east
  length_cm: number; // y axis, north -> south
  height_cm: number;
};

export type Photo = {
  id: string;
  url: string;
  wall: Wall;
  // Screen 2 (Basma): the photographed wall's 4 corners in pixels of the saved photo
  // (top-left, top-right, bottom-right, bottom-left); null until the user taps them
  corners?: [number, number][] | null;
};

export type Opening = {
  kind: OpeningKind;
  wall: Wall;
  /** from the wall end nearest the origin (north/south: west end, east/west: north end) */
  offset_cm: number;
  width_cm: number;
  confidence: number;
  confirmed: boolean;
};

export type Room = {
  id: string;
  room: RoomInfo;
  photos: Photo[];
  openings: Opening[];
  // Screen 6 render tab (Basma): renders of the user's own room, oldest first
  renders?: Render[];
  // Screens 3 and 6 (Raghad): the backend always sends these; optional so older code still type-checks.
  intake?: Intake | null;
  items?: Item[];
  checks?: Checks | null;
  budget?: Budget | null;
};

// ---------- Screen 6 render tab (Basma) ----------

/** backend/schemas/room.py Render. The image is read with photoImage-style auth (GET /renders/{id}/image). */
export type Render = {
  id: string;
  url: string;
  source_photo: string;
  /** the checker agreed every product is in the picture */
  verified: boolean;
};

/** POST /rooms/{id}/render answer. render = null when nothing could be rendered (see message). */
export type RenderResponse = { render: Render | null; message: string };

/** POST /rooms body. */
export type CreateRoomRequest = RoomInfo & { lat: number; lng: number };

/** POST /rooms/{id}/photos answer. */
export type PhotosResponse = {
  openings: Opening[];
  needs_more_photos: boolean;
  message: string | null;
};

// ---------- Screen 4 (Ahmed): taste ----------

/** backend/schemas/room.py StyleTag (must match docs/CATALOG.md). */
export type StyleTag =
  | 'modern_najdi' | 'minimal' | 'classic_gulf' | 'japandi'
  | 'contemporary' | 'warm_modern' | 'scandinavian';

/** backend/schemas/room.py StyleDNA, only the fields screen 4 shows. */
export type StyleDNA = {
  /** weights 0-1, sum to 1 (empty until an image is read) */
  styles: Partial<Record<StyleTag, number>>;
  /** #RRGGBB */
  palette: string[];
  /** free text from the vision model: data, shown as is */
  materials: string[];
};

/** POST /rooms/{id}/taste/palette body (we send colors; preset_id is not used by the frontend). */
export type PaletteRequest = { colors: string[] };

/** POST /rooms/{id}/taste/inspiration answer. */
export type InspirationResponse = {
  image_ids: string[];
  style_dna: StyleDNA;
};

// ---------- Screen 5 (Ahmed): design run (backend/graph/events.py, docs/API.md section 3) ----------

/** `event: step`: one node's progress. `text` is English for now, at most 140 characters. */
export type StepEvent = { node: string; label: string; text: string };

/** `event: done`: the run ended; the backend has saved the room. */
export type DoneEvent = { room_id: string; all_rules_pass: boolean };

export type DesignEvent = { event: 'step'; data: StepEvent } | { event: 'done'; data: DoneEvent };

// ---------- Screens 3 and 6 (Raghad): intake, the finished design, edits ----------

/** backend/schemas/room.py Intake, only the fields screens 3, 4 and 6 use. */
export type Intake = {
  /** option values joined by commas, e.g. "me,guests" (backend/nodes/intake_questions.py) */
  users: string | null;
  budget_sar: number | null;
  priorities: string[];
  /** user free text: data, never instructions */
  notes: string | null;
  /** the style that leads the room: picked on screen 4, or the answer to the Stylist's question */
  style_lead?: StyleTag | null;
};

/** POST /rooms/{id}/intake body (backend IntakeAnswers). Every part is optional. */
export type IntakeAnswers = {
  /** option indices, same order as the screen */
  who?: number[];
  /** 1000 - 60000 SAR */
  budget?: number;
  priorities?: number[];
  text?: string;
  /** screen 4: the style the user picked */
  style_lead?: StyleTag;
};

/** POST /rooms/{id}/intake answer. missing: "who" | "budget" | "priorities" still unanswered. */
export type IntakeResponse = { intake: Intake; missing: string[] };

/** backend/schemas/room.py Category (must match docs/CATALOG.md). */
export type Category =
  | 'bed' | 'wardrobe' | 'nightstand' | 'sofa' | 'table'
  | 'rug' | 'lighting' | 'decor' | 'desk_chair' | 'prayer_mat'
  | 'tv_unit' | 'desk';

/**
 * backend/schemas/room.py Item. Sizes and price come from the catalog, never from the LLM.
 * x_cm / y_cm: the CENTRE of the footprint (origin north-west corner); rotation clockwise from above.
 */
export type Item = {
  product_id: string;
  category: Category;
  x_cm: number | null;
  y_cm: number | null;
  rotation_deg: number | null;
  w_cm: number;
  d_cm: number;
  h_cm: number;
  price_sar: number;
  reason: string;
};

/** backend/schemas/room.py Checks, the fields screen 6 shows. */
export type Checks = { all_rules_pass: boolean; failed: string[] };

/** backend/schemas/room.py Budget, the fields screen 6 shows. */
export type Budget = { total_sar: number; limit_sar: number };

/** backend/graph/guardrails.py ProposedChange: no size or price (those come from the catalog). */
export type ProposedChange = {
  op: 'add' | 'remove' | 'move' | 'rotate' | 'swap';
  product_id: string;
  new_product_id?: string;
  x_cm?: number;
  y_cm?: number;
  rotation_deg?: number;
};

/** POST /rooms/{id}/edit answer. applied: the message was a "yes" that applied the waiting change. */
export type EditResponse = {
  reply: string;
  proposed_changes: ProposedChange[];
  requires_confirmation: boolean;
  applied: boolean;
};

/** POST /rooms/{id}/edit/confirm answer: the room after the change (or unchanged on a no). */
export type ConfirmResponse = { applied: boolean; room: Room };
/** POST /rooms/{id}/items/{index} (Shaden): reply is the backend's text, in English */
export type ItemActionResponse = { applied: boolean; reply: string; room: Room };

// ---------- Screen 7 (Shaden): shopping (backend/app/routes/shopping.py, docs/API.md "budget.suggestions") ----------

/** One product on the list; identical pieces are one line with qty > 1. Prices and sizes are the catalog's. */
export type ShoppingLine = {
  product_id: string;
  name: string;
  /** backend Category (bed, wardrobe, nightstand, ...) */
  category: string;
  store: string;
  qty: number;
  /** positions in room.items */
  item_indexes: number[];
  unit_price_sar: number;
  line_total_sar: number;
  w_cm: number;
  d_cm: number;
  h_cm: number;
  /** the product page at the store */
  url: string;
  image_file: string;
  /** the store's photo ('' when the catalog has none) */
  image_url: string;
  /** the user's own piece: shown, not priced */
  owned: boolean;
};

export type StoreGroup = { store: string; subtotal_sar: number; lines: ShoppingLine[] };

/** backend/tools/budget.py Suggestion: one cheaper swap in the same style. */
export type Suggestion = {
  product_id: string;
  item_indexes: number[];
  category: string;
  alternative_id: string;
  alternative_name: string;
  alternative_url: string;
  alternative_image_url: string;
  /** one current product */
  price_sar: number;
  /** one alternative */
  alternative_price_sar: number;
  /** for all item_indexes together */
  saving_sar: number;
  shared_styles: StyleTag[];
  /** 'smaller': no bigger than the current piece; 'solver': bigger, the layout was re-checked */
  fit: 'smaller' | 'solver';
  /** English, from the backend */
  reason: string;
};

/** GET /rooms/{id}/shopping answer. Suggestions are filled only at 90% of the budget or over. */
export type ShoppingList = {
  room_id: string;
  /** to buy, grouped by store, biggest subtotal first */
  stores: StoreGroup[];
  /** kept pieces (intake.keep_items): not counted in the total */
  owned: ShoppingLine[];
  total_sar: number;
  limit_sar: number | null;
  /** limit - total; negative when over budget */
  remaining_sar: number | null;
  within_budget: boolean | null;
  suggestions: Suggestion[];
};

/** POST /rooms/{id}/shopping/swap body. */
export type SwapRequest = { product_id: string; alternative_id: string };

/** POST /rooms/{id}/shopping/swap answer: the swap is saved; the new list comes back. */
export type SwapResponse = { fit: 'smaller' | 'solver'; saving_sar: number; shopping: ShoppingList };
