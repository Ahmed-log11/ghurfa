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
};

/** POST /rooms body. */
export type CreateRoomRequest = RoomInfo & { lat: number; lng: number };

/** POST /rooms/{id}/photos answer. */
export type PhotosResponse = {
  openings: Opening[];
  needs_more_photos: boolean;
  message: string | null;
};
