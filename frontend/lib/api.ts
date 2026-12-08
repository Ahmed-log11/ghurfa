/**
 * api.ts
 *
 * Owner: Ahmed
 * Purpose: the one helper every screen uses to call the Ghurfa API (docs/API.md).
 * - Base URL: NEXT_PUBLIC_API_URL (default http://localhost:8000/api).
 * - Sends the saved token as `Authorization: Bearer <token>`.
 * - Turns {"error": {"code", "message"}} (docs/API.md section 4) into an ApiError
 *   whose text(lang) gives the user a message in Arabic or English.
 */

import type { CreateRoomRequest, PhotosResponse, Room, Wall } from './room';
// Screen 4 (Ahmed)
import type { InspirationResponse, PaletteRequest, StyleDNA } from './room';
// Screen 5 (Ahmed)
import type { DesignEvent, DoneEvent, StepEvent } from './room';
// Screen 2 and screen 6 render tab (Basma)
import type { Opening, Photo, RenderResponse } from './room';
// Screens 3 and 6 (Raghad)
import type { ConfirmResponse, EditResponse, IntakeAnswers, IntakeResponse, ItemActionResponse } from './room';
// Screen 7 (Shaden)
import type { ShoppingList, SwapRequest, SwapResponse } from './room';

export type Lang = 'ar' | 'en';

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000/api').replace(/\/+$/, '');

// ---------- token (localStorage) ----------

const TOKEN_KEY = 'ghurfa.token';

/** The saved token, or null (also null on the server and where storage is blocked). */
export function getToken(): string | null {
  if (typeof window === 'undefined') return null;
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

/** Save the token, or remove it with null. */
export function setToken(token: string | null): void {
  if (typeof window === 'undefined') return;
  try {
    if (token) window.localStorage.setItem(TOKEN_KEY, token);
    else window.localStorage.removeItem(TOKEN_KEY);
  } catch {
    // storage blocked (private mode, etc.): the user just stays signed out
  }
}

// ---------- errors (docs/API.md section 4) ----------

export type ErrorCode =
  | 'invalid_dimensions'
  | 'invalid_image'
  | 'low_confidence'
  | 'no_fit'
  | 'over_budget'
  | 'off_topic'
  | 'room_not_found'
  | 'invalid_request'
  | 'unauthorized'
  | 'invalid_credentials'
  | 'email_taken'
  | 'invalid_google_token'
  | 'google_disabled'
  // client side only: no answer from the API, or an answer not in the API's error format
  | 'network'
  | 'unknown';

const MESSAGES: Record<ErrorCode, { ar: string; en: string }> = {
  invalid_dimensions: { ar: 'مقاس الغرفة خارج الحدود المسموحة', en: 'The room size is out of range' },
  invalid_image: { ar: 'الملف مو صورة، أو حجمه كبير', en: 'That file is not an image, or it is too large' },
  low_confidence: { ar: 'نحتاج صور أكثر للغرفة', en: 'We need more photos of the room' },
  no_fit: { ar: 'ما لقينا ترتيب يناسب مساحة الغرفة', en: 'We could not find a layout that fits the room' },
  over_budget: { ar: 'ما فيه مجموعة قطع تناسب الميزانية', en: 'No set of pieces fits the budget' },
  off_topic: { ar: 'أقدر أساعدك في تصميم غرفتك بس', en: 'I can only help with designing your room' },
  room_not_found: { ar: 'ما لقينا هذي الغرفة', en: 'We could not find that room' },
  invalid_request: { ar: 'فيه بيانات ناقصة أو غير صحيحة', en: 'Some details are missing or not valid' },
  unauthorized: { ar: 'انتهت الجلسة، سجّل دخول من جديد', en: 'Your session has ended. Sign in again' },
  invalid_credentials: { ar: 'الإيميل أو كلمة المرور غير صحيحة', en: 'Wrong email or password' },
  email_taken: { ar: 'فيه حساب بهذا الإيميل. سجّل دخول بدال', en: 'An account with this email already exists. Sign in instead' },
  invalid_google_token: { ar: 'تعذّر التحقق من حساب Google. حاول مرة أخرى', en: 'We could not verify your Google account. Try again' },
  google_disabled: { ar: 'تسجيل الدخول عبر Google غير متاح حاليًا', en: 'Google sign-in is not available right now' },
  network: { ar: 'ما قدرنا نوصل للخادم. تأكد من الاتصال وجرّب مرة ثانية', en: 'Could not reach the server. Check your connection and try again' },
  unknown: { ar: 'صار خطأ. جرّب مرة ثانية', en: 'Something went wrong. Try again' },
};

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: ErrorCode,
    /** The API's own English message, for logs; show users text(lang) instead. */
    readonly serverMessage: string,
  ) {
    super(serverMessage || code);
    this.name = 'ApiError';
  }

  /** The message to show the user, in their language. */
  text(lang: Lang): string {
    return MESSAGES[this.code][lang];
  }
}

/** Any thrown value → a message for the user. */
export function errorText(err: unknown, lang: Lang): string {
  return (err instanceof ApiError ? err : new ApiError(0, 'unknown', '')).text(lang);
}

// ---------- the helper ----------

type Options = {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  /** A plain object is sent as JSON; FormData is sent as multipart (photo uploads). */
  body?: unknown;
  signal?: AbortSignal;
};

/**
 * Call the API. `path` starts with "/", e.g. api<User>('/auth/me').
 * Resolves with the JSON body (undefined for 204), or throws ApiError.
 */
export async function api<T>(path: string, { method = 'GET', body, signal }: Options = {}): Promise<T> {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  let payload: BodyInit | undefined;
  if (body instanceof FormData) {
    payload = body; // the browser sets the multipart boundary itself
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  }

  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { method, headers, body: payload, signal });
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e;
    throw new ApiError(0, 'network', String(e));
  }

  if (res.status === 204) return undefined as T;
  const data: unknown = await res.json().catch(() => null);

  if (!res.ok) {
    const err = (data as { error?: { code?: string; message?: string } } | null)?.error;
    const code = err?.code && err.code in MESSAGES ? (err.code as ErrorCode) : 'unknown';
    if (code === 'unauthorized') setToken(null); // expired or revoked: forget it
    throw new ApiError(res.status, code, err?.message ?? res.statusText);
  }
  return data as T;
}

// ---------- accounts (docs/API.md "Accounts" and "Rooms") ----------

export type User = { id: string; name: string; email: string; created_at: string };
export type AuthResponse = { token: string; token_type: 'bearer'; user: User };
export type RoomSummary = {
  id: string;
  type: 'bedroom' | 'majlis';
  width_cm: number;
  length_cm: number;
  /** Design steps done, 0-7 (7 = finished). */
  step: number;
  /** budget.total_sar once the Budget tool has run, else null. */
  total_sar: number | null;
  /** Id of the room's latest render (load it with renderImageUrl), else null. */
  cover_render_id: string | null;
  created_at: string;
  updated_at: string;
};

// ---------- rooms and photos (docs/API.md "Rooms", "Photos") ----------

/** POST /rooms → the new Room (201). Sizes out of range → ApiError 'invalid_dimensions'. */
export function createRoom(body: CreateRoomRequest): Promise<Room> {
  return api<Room>('/rooms', { method: 'POST', body });
}

/** DELETE /rooms/{id} → nothing (204). The room, its photos and renders are gone; cannot be undone. */
export function deleteRoom(id: string): Promise<void> {
  return api<void>(`/rooms/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

/** GET /rooms/{id} → the Room, or ApiError 'room_not_found'. */
export function getRoom(id: string, signal?: AbortSignal): Promise<Room> {
  return api<Room>(`/rooms/${encodeURIComponent(id)}`, { signal });
}

/** POST /rooms/{id}/photos (multipart): one "images" + one "walls" field per photo, same order. */
export function uploadPhotos(id: string, files: File[], walls: Wall[]): Promise<PhotosResponse> {
  if (files.length !== walls.length) throw new Error('uploadPhotos: one wall per file');
  const form = new FormData();
  files.forEach((f) => form.append('images', f));
  walls.forEach((w) => form.append('walls', w));
  return api<PhotosResponse>(`/rooms/${encodeURIComponent(id)}/photos`, { method: 'POST', body: form });
}

// ---------- Screen 2 (Basma): openings and wall corners (docs/API.md "Photos") ----------

/** PATCH /rooms/{id}/openings → the saved list (every opening in it becomes confirmed). */
export function saveOpenings(id: string, openings: Opening[]): Promise<Opening[]> {
  return api<Opening[]>(`/rooms/${encodeURIComponent(id)}/openings`, { method: 'PATCH', body: { openings } });
}

/** PATCH /rooms/{id}/photos/{photo_id}/corners → the updated photo. Corners in pixels of the saved photo. */
export function saveCorners(id: string, photoId: string, corners: [number, number][]): Promise<Photo> {
  return api<Photo>(`/rooms/${encodeURIComponent(id)}/photos/${encodeURIComponent(photoId)}/corners`,
    { method: 'PATCH', body: { corners } });
}

/**
 * GET /rooms/{id}/photos/{photo_id}/image → an object URL for <img> (owner only, so it needs the
 * sign-in token, which an <img src> cannot send). Call URL.revokeObjectURL when done.
 */
export function photoImageUrl(id: string, photoId: string, signal?: AbortSignal): Promise<string> {
  return imageUrl(`/rooms/${encodeURIComponent(id)}/photos/${encodeURIComponent(photoId)}/image`, signal);
}

/** An owner-only image route → an object URL for <img> (an <img src> cannot send the sign-in token). */
async function imageUrl(path: string, signal?: AbortSignal): Promise<string> {
  const token = getToken();
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {}, signal });
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e;
    throw new ApiError(0, 'network', String(e));
  }
  if (!res.ok) throw new ApiError(res.status, res.status === 401 ? 'unauthorized' : 'unknown', res.statusText);
  return URL.createObjectURL(await res.blob());
}

// ---------- Screen 6 render tab (Basma) ----------

/** POST /rooms/{id}/render → a new render of the user's room (slow: up to a minute; costs one image). */
export function makeRender(id: string, allWalls = false): Promise<RenderResponse> {
  // Screen 6 render tab (Basma): allWalls = one realistic photo per photographed wall, for the 360 view
  return api<RenderResponse>(`/rooms/${encodeURIComponent(id)}/render${allWalls ? '?all_walls=true' : ''}`, { method: 'POST' });
}

/** Screen 6 walk-around 3D (Basma): GET /rooms/{id}/walls/{wall}/texture → the wall's own photo,
 *  straightened with its corners, as an object URL (revoke it when done). 404 = no photo with corners. */
export function wallTextureUrl(id: string, wall: Wall, signal?: AbortSignal): Promise<string> {
  return imageUrl(`/rooms/${encodeURIComponent(id)}/walls/${wall}/texture`, signal);
}

/** Screen 6 walk-around 3D (Basma): the camera a render was taken from (backend Camera: room point P cm ->
 *  R @ P + T, x right, y down, z forward; pixel u = cx + f x / z, v = cy + f y / z on a width x height photo),
 *  and the layout it shows ([product_id, x_cm, y_cm, rotation_deg], null = older render). */
export type RenderCamera = {
  R: number[][]; T: number[]; f: number; cx: number; cy: number; width: number; height: number;
  layout: [string, number, number, number][] | null;
  /** indexes in room.items of pieces this render leaves out (where the photographer stood, or a wardrobe right
   *  beside them): no product dot and no painting on them */
  hidden?: number[];
};

/** GET /rooms/{id}/renders/{render_id}/camera */
export function getRenderCamera(id: string, renderId: string, signal?: AbortSignal): Promise<RenderCamera> {
  return api<RenderCamera>(`/rooms/${encodeURIComponent(id)}/renders/${encodeURIComponent(renderId)}/camera`, { signal });
}

/** GET /rooms/{id}/renders/{render_id}/image → an object URL for <img>. Revoke it when done. */
export function renderImageUrl(id: string, renderId: string, signal?: AbortSignal): Promise<string> {
  return imageUrl(`/rooms/${encodeURIComponent(id)}/renders/${encodeURIComponent(renderId)}/image`, signal);
}

// ---------- Screen 4 (Ahmed): taste (docs/API.md "Taste") ----------

/** GET /rooms/{id}/taste → the Style DNA, or null before any palette or image. */
export function getTaste(id: string, signal?: AbortSignal): Promise<StyleDNA | null> {
  return api<StyleDNA | null>(`/rooms/${encodeURIComponent(id)}/taste`, { signal });
}

/** POST /rooms/{id}/taste/palette with the palette's own colours → the rebuilt Style DNA. */
export function savePalette(id: string, colors: string[]): Promise<StyleDNA> {
  const body: PaletteRequest = { colors };
  return api<StyleDNA>(`/rooms/${encodeURIComponent(id)}/taste/palette`, { method: 'POST', body });
}

/** One palette from the palette agent: a short name, why it suits the colour, 5 colours light to dark. */
export type SuggestedPalette = { name: string; why: string; colors: string[] };
/** source: 'agent' = Claude made them, 'rules' = colour rules (no Claude, or it failed). */
export type SuggestResponse = { palettes: SuggestedPalette[]; source: 'agent' | 'rules' };

/** POST /rooms/{id}/taste/shades → 7 shades of the colour, light to dark. Saves nothing. */
export function getShades(id: string, color: string, signal?: AbortSignal): Promise<string[]> {
  return api<{ shades: string[] }>(`/rooms/${encodeURIComponent(id)}/taste/shades`, { method: 'POST', body: { color }, signal })
    .then((r) => r.shades);
}

/** POST /rooms/{id}/taste/suggest → the palette agent's 3 palettes for this colour. Saves nothing; a few seconds. */
export function suggestPalettes(id: string, color: string, lang: 'ar' | 'en', signal?: AbortSignal): Promise<SuggestResponse> {
  return api<SuggestResponse>(`/rooms/${encodeURIComponent(id)}/taste/suggest`, { method: 'POST', body: { color, lang }, signal });
}

/** POST /rooms/{id}/taste/inspiration (multipart, one "images" field per file, at most 10). Slow: ~2-3 s per image. */
export function uploadInspiration(id: string, files: File[]): Promise<InspirationResponse> {
  const form = new FormData();
  files.forEach((f) => form.append('images', f));
  return api<InspirationResponse>(`/rooms/${encodeURIComponent(id)}/taste/inspiration`, { method: 'POST', body: form });
}

// ---------- Screen 5 (Ahmed): design run (docs/API.md section 3) ----------

/**
 * POST /rooms/{id}/design and read its Server-Sent Events (EventSource only does GET).
 * Calls onEvent for every `step` and for the `done` event, then resolves with the done data.
 * Throws ApiError: non-2xx before the stream (like api()), 'network' if the connection drops,
 * 'unknown' if the stream ends without `done`. An abort rethrows the AbortError.
 */
export async function runDesign(
  roomId: string,
  onEvent: (ev: DesignEvent) => void,
  signal?: AbortSignal,
): Promise<DoneEvent> {
  const headers: Record<string, string> = { Accept: 'text/event-stream' };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  let res: Response;
  try {
    res = await fetch(`${API_URL}/rooms/${encodeURIComponent(roomId)}/design`, { method: 'POST', headers, signal });
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e;
    throw new ApiError(0, 'network', String(e));
  }
  if (!res.ok || !res.body) {
    const data: unknown = await res.json().catch(() => null);
    const err = (data as { error?: { code?: string; message?: string } } | null)?.error;
    const code = err?.code && err.code in MESSAGES ? (err.code as ErrorCode) : 'unknown';
    if (code === 'unauthorized') setToken(null);
    throw new ApiError(res.status, code, err?.message ?? res.statusText);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    for (;;) {
      let chunk: ReadableStreamReadResult<Uint8Array>;
      try {
        chunk = await reader.read();
      } catch (e) {
        if (e instanceof DOMException && e.name === 'AbortError') throw e;
        throw new ApiError(0, 'network', String(e));
      }
      buffer += decoder.decode(chunk.value, { stream: !chunk.done }).replace(/\r\n?/g, '\n');
      // One SSE message per blank line; the last piece may be incomplete, so it waits for more.
      const blocks = buffer.split('\n\n');
      buffer = chunk.done ? '' : blocks.pop() ?? '';
      for (const block of blocks) {
        let event = 'message';
        const data: string[] = [];
        for (const line of block.split('\n')) {
          if (line.startsWith('event:')) event = line.slice(6).trim();
          else if (line.startsWith('data:')) data.push(line.slice(5).trimStart());
        }
        if ((event !== 'step' && event !== 'done') || data.length === 0) continue;
        let parsed: unknown;
        try {
          parsed = JSON.parse(data.join('\n'));
        } catch {
          continue; // a broken message is skipped, the run goes on
        }
        if (event === 'step') {
          onEvent({ event, data: parsed as StepEvent });
        } else {
          const done = parsed as DoneEvent;
          onEvent({ event: 'done', data: done });
          return done;
        }
      }
      if (chunk.done) break;
    }
  } finally {
    reader.cancel().catch(() => {}); // stop reading (also after done)
  }
  throw new ApiError(0, 'unknown', 'The design stream ended without a done event');
}

// ---------- Assist (Ahmed): side assistant (docs/API.md "Assist") ----------

/** Stable screen keys sent to /assist (backend/app/routes/assist.py SCREENS). */
export type AssistScreen = 'setup' | 'openings' | 'questions' | 'taste' | 'work' | 'result' | 'shopping' | 'profile';

/** POST /assist → the reply. Read-only help: it never changes the design. */
export async function assist(body: { screen: AssistScreen; message: string; room_id?: string }): Promise<string> {
  const res = await api<{ reply: string }>('/assist', { method: 'POST', body });
  return res.reply;
}

/** Revoke the token on the server (best effort), then forget it here. */
export async function signOut(): Promise<void> {
  try {
    if (getToken()) await api<void>('/auth/signout', { method: 'POST' });
  } catch {
    // already expired or server down: still sign out locally
  } finally {
    setToken(null);
  }
}

// ---------- Screens 3 and 6 (Raghad): intake, edits, 3D models ----------

/** POST /rooms/{id}/intake → the saved intake and the questions still unanswered. */
export function saveIntake(id: string, body: IntakeAnswers): Promise<IntakeResponse> {
  return api<IntakeResponse>(`/rooms/${encodeURIComponent(id)}/intake`, { method: 'POST', body });
}

/** POST /rooms/{id}/edit: one chat message. Nothing changes until confirmEdit (or a "yes" message). */
export function sendEdit(id: string, message: string): Promise<EditResponse> {
  return api<EditResponse>(`/rooms/${encodeURIComponent(id)}/edit`, { method: 'POST', body: { message } });
}

/** POST /rooms/{id}/edit/confirm: the user's yes (accept) or no to the change waiting. */
export function confirmEdit(id: string, accept: boolean): Promise<ConfirmResponse> {
  return api<ConfirmResponse>(`/rooms/${encodeURIComponent(id)}/edit/confirm`, { method: 'POST', body: { accept } });
}

/** POST /rooms/{id}/items/{index} (Shaden): Remove or Swap pressed on one piece. The click is the
 *  confirmation: saved right away when the design rules pass, else applied=false and the room as it was. */
export function itemAction(id: string, index: number, action: 'remove' | 'another'): Promise<ItemActionResponse> {
  return api<ItemActionResponse>(`/rooms/${encodeURIComponent(id)}/items/${index}`, { method: 'POST', body: { action } });
}

/** GET /products/{id}/model: a .glb at the catalog size (metres, centred, on the floor). No sign-in. */
export const productModelUrl = (productId: string) => `${API_URL}/products/${encodeURIComponent(productId)}/model`;

// Screen 6 3D models (Basma)
/** POST /products/{id}/model answer: kind "trellis" | "box" | null; upgrading = TRELLIS still running. */
export type ModelStatus = {
  product_id: string;
  kind: 'trellis' | 'box' | null;
  upgrading: boolean;
  limit_reached: boolean;
  message: string | null;
};

/** POST /products/{id}/model: starts the real TRELLIS model once (signed in). Safe to call again: it only reports. */
export function startProductModel(productId: string, signal?: AbortSignal): Promise<ModelStatus> {
  return api<ModelStatus>(`/products/${encodeURIComponent(productId)}/model`, { method: 'POST', signal });
}

// ---------- Screen 7 (Shaden): shopping (docs/API.md "Design": /rooms/{id}/shopping) ----------

/** GET /rooms/{id}/shopping → the priced list grouped by store, with cheaper swaps near the budget. */
export function getShopping(id: string, signal?: AbortSignal): Promise<ShoppingList> {
  return api<ShoppingList>(`/rooms/${encodeURIComponent(id)}/shopping`, { signal });
}

/**
 * POST /rooms/{id}/shopping/swap → saved right away (the click is the confirmation).
 * ApiError 'no_fit' (409): the alternative does not fit the layout; 'invalid_request' (422):
 * the swap breaks a rule (other style, not cheaper, a piece the user owns...).
 */
export function swapProduct(id: string, productId: string, alternativeId: string): Promise<SwapResponse> {
  const body: SwapRequest = { product_id: productId, alternative_id: alternativeId };
  return api<SwapResponse>(`/rooms/${encodeURIComponent(id)}/shopping/swap`, { method: 'POST', body });
}
