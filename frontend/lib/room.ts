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
