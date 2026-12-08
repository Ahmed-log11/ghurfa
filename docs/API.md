# API and Room state

Base URL (local): `http://localhost:8000/api`
All requests and responses are JSON unless noted. All lengths are in **centimetres**, all prices in **SAR**.

---

## 1. Room state (the shared contract)

Every node reads this object and writes **only its own fields**. It is a Pydantic model in `backend/schemas/room.py`.

```json
{
  "id": "room_01",
  "room": {
    "type": "bedroom",
    "width_cm": 420,
    "length_cm": 380,
    "height_cm": 300,
    "qibla_deg": 247
  },
  "photos": [
    {"id": "ph_1", "url": "/uploads/room_01/ph_1.jpg", "wall": "north", "corners": null}
  ],
  "openings": [
    {"kind": "door", "wall": "south", "offset_cm": 40, "width_cm": 90, "confidence": 0.97, "confirmed": true},
    {"kind": "window", "wall": "east", "offset_cm": 120, "width_cm": 150, "confidence": 0.93, "confirmed": true},
    {"kind": "ac", "wall": "north", "offset_cm": 300, "width_cm": 100, "confidence": 0.64, "confirmed": false}
  ],
  "intake": {
    "users": "couple",
    "budget_sar": 15000,
    "keep_items": [],
    "prayer_area": true,
    "majlis_layout": null,
    "guest_count": null,
    "priorities": ["storage"],
    "notes": "free text from the user",
    "style_lead": null
  },
  "style_dna": {
    "styles": {"modern_najdi": 0.52, "warm_modern": 0.32, "classic_gulf": 0.16},
    "palette": ["#E8DCC8", "#B85C38", "#8A5A3C", "#3E3A33"],
    "materials": ["light oak", "linen", "brass"],
    "density": 0.38,
    "warmth": 0.72,
    "embedding_id": "emb_room_01"
  },
  "items": [
    {
      "product_id": "p_0142",
      "category": "bed",
      "x_cm": 210, "y_cm": 100, "rotation_deg": 0,
      "w_cm": 160, "d_cm": 200, "h_cm": 110,
      "price_sar": 4900,
      "reason": "Light oak matches the palette; fits 124 cm from the window wall"
    }
  ],
  "checks": {
    "all_rules_pass": true,
    "failed": [],
    "rules": [
      {"id": "walkway_min_60", "pass": true},
      {"id": "door_swing_clear", "pass": true},
      {"id": "bed_not_under_window", "pass": true},
      {"id": "prayer_faces_qibla", "pass": true}
    ]
  },
  "budget": {"total_sar": 14480, "limit_sar": 15000, "suggestions": []},
  "renders": [{"id": "r_1", "url": "/renders/room_01/r_1.png", "source_photo": "ph_1", "verified": true}]
}
```

### Who writes what
| Field | Written by |
| --- | --- |
| `room`, `photos` | Room setup screen (Person 2 wires it) |
| `openings` | Room scout node (Person 2); user confirms on screen 2 |
| `style_dna` | Taste tools (Ahmed) |
| `intake` | Coordinator (Person 4) |
| `items` (selection) | Stylist (Shaden) |
| `items` (positions), `checks` | Solver (Person 4) |
| `budget` | Budget tool (Shaden) |
| `renders` | Render node (Person 2) |

### `budget.suggestions`
Written by the Budget tool. Each entry is one cheaper swap; every number is from the catalog.
The list is empty unless the room is over the budget or at 90% of it or more (with plenty of
budget left, or no budget, there is nothing to save for).

```json
{
  "product_id": "p_0003", "item_indexes": [1, 2], "category": "nightstand",
  "alternative_id": "p_3015", "alternative_name": "Oak nightstand small",
  "alternative_url": "https://www.abyat.com/...", "alternative_image_url": "https://...jpg",
  "price_sar": 349, "alternative_price_sar": 199,
  "saving_sar": 300, "shared_styles": ["japandi"], "fit": "smaller",
  "reason": "Same japandi style, 300 SAR less for 2 items, no bigger than the current one"
}
```

| Field | Meaning |
| --- | --- |
| `product_id` | Current product |
| `item_indexes` | Positions in `items` it replaces (identical items are swapped together) |
| `category` | Same for both products |
| `alternative_id` | Suggested product |
| `alternative_name`, `alternative_url`, `alternative_image_url` | Catalog name, store page and main image of the suggested product |
| `price_sar`, `alternative_price_sar` | Price of one current / one alternative product |
| `saving_sar` | Saving for all `item_indexes` together |
| `shared_styles` | Style tags both products carry (at least one) |
| `fit` | `smaller` (no bigger in width and depth) or `solver` (layout re-solved, all rules pass) |
| `reason` | One-line text from a template, not an LLM |

Owned items (`intake.keep_items`) are never swapped and not counted in `total_sar`.

### Coordinates
- Origin (0, 0) is the **north-west corner** of the room, seen from above.
- `x` runs west → east along `room.width_cm`; `y` runs north → south along `room.length_cm`.
- An item's `x_cm` / `y_cm` is the **centre** of its footprint. `x_cm`, `y_cm` and `rotation_deg` are `null` until the Solver places the item.
- `rotation_deg` is clockwise, seen from above. At `0` the item's width runs along `x` and its depth along `y`.
- An opening's `offset_cm` is measured from the wall end nearest the origin: north and south walls from the west end, east and west walls from the north end.

### Allowed values
| Field | Values |
| --- | --- |
| `room.type` | `bedroom`, `majlis` |
| `photos[].wall`, `openings[].wall` | `north`, `east`, `south`, `west` |
| `openings[].kind` | `door`, `window`, `ac` |
| `items[].category` | `bed`, `wardrobe`, `nightstand`, `sofa`, `table`, `rug`, `lighting`, `decor`, `desk_chair`, `prayer_mat`, `tv_unit`, `desk` (same as `docs/CATALOG.md`). `tv_unit` is the TV stand; the TV itself is not a catalog product |
| `style_dna.styles` keys | `modern_najdi`, `minimal`, `classic_gulf`, `japandi`, `contemporary`, `warm_modern`, `scandinavian` (same as catalog `style_tags`); weights sum to 1 |
| `intake.style_lead` | One of the style tags, or `null`. The style the user picks on screen 4, or their answer to the Stylist's `style_lead` question (section 3) |

---

## 2. Endpoints

### Accounts
| Method | Path | Does | Owner |
| --- | --- | --- | --- |
| `POST` | `/auth/signup` | Create an account; returns a token | Ahmed |
| `POST` | `/auth/signin` | Sign in; returns a token | Ahmed |
| `POST` | `/auth/google` | Sign in or sign up with a Google ID token; returns a token | Ahmed |
| `GET` | `/auth/me` | The signed-in user | Ahmed |
| `POST` | `/auth/signout` | Revoke the token used for this call (`204`, no body) | Ahmed |

Send the token on every call that needs a user: `Authorization: Bearer <token>`. Tokens last 30 days.
Passwords are stored hashed (scrypt); the API never returns them.

`POST /auth/signup` request (`email` is trimmed and lower-cased; `password` 8–128 characters):
```json
{"name": "Ahmed", "email": "ahmed@example.com", "password": "at least 8 chars"}
```
`POST /auth/signin` request:
```json
{"email": "ahmed@example.com", "password": "at least 8 chars"}
```
Response of both (`201` for signup, `200` for signin):
```json
{
  "token": "x7Gq...",
  "token_type": "bearer",
  "user": {"id": "usr_3f9c1a2b4d5e6f70", "name": "Ahmed", "email": "ahmed@example.com", "created_at": "2026-12-03T12:00:00Z"}
}
```
`GET /auth/me` response: the `user` object above.

A wrong email and a wrong password give the same `invalid_credentials` error, so the API does not reveal which emails have accounts at sign-in.

`POST /auth/google` request: the ID token ("credential") that Google Identity Services gives the
frontend (`https://accounts.google.com/gsi/client`, no redirect):
```json
{"credential": "eyJhbGciOiJSUzI1NiIs..."}
```
The backend checks it with google-auth (signature, expiry, issuer, audience = `GOOGLE_CLIENT_ID`)
and requires `email_verified`. It then finds the user by lower-case email, or creates one (name from
the token, else the part of the email before `@`). Response: `200`, the same body as signin.
- An existing email + password account gets signed in to the same account and keeps its password.
- A Google-created account has no password: password sign-in always fails for it.
- Errors: `401 invalid_google_token` (bad or expired token, wrong audience, email not verified),
  `503 google_disabled` (`GOOGLE_CLIENT_ID` not set), `422 invalid_request` (no `credential`).

### Rooms
A room belongs to the user who created it. The owner is kept in the database (`rooms.user_id`), **not** in the Room state.

| Method | Path | Does | Owner |
| --- | --- | --- | --- |
| `POST` | `/rooms` | Create a room from type and dimensions (signed in; the room is yours) | Ahmed |
| `GET` | `/rooms` | List your saved rooms, most recently changed first (signed in) | Ahmed |
| `GET` | `/rooms/{id}` | Get the full Room state (signed in; your room only, else `404 room_not_found`) | Ahmed |
| `DELETE` | `/rooms/{id}` | Delete your room and its photos and renders (`204`, no body) | Ahmed |
| `POST` | `/rooms/{id}/photos` | Upload photos (multipart); runs opening detection | Person 2 |
| `PATCH` | `/rooms/{id}/photos/{photo_id}/corners` | User taps the photographed wall's 4 corners (for the render camera) | Person 2 |
| `PATCH` | `/rooms/{id}/openings` | User confirms or moves openings | Person 2 |

`POST /rooms` request:
```json
{"type": "bedroom", "width_cm": 420, "length_cm": 380, "height_cm": 300, "lat": 24.71, "lng": 46.67}
```
Response: the new Room state (`qibla_deg` computed from lat/lng).

`GET /rooms` response:
```json
[
  {"id": "room_8c41d0e2a7b3f915", "type": "bedroom", "width_cm": 420, "length_cm": 380,
   "step": 4, "total_sar": null, "cover_render_id": null,
   "created_at": "2026-12-03T12:00:00Z", "updated_at": "2026-12-03T12:30:00Z"}
]
```
- `step` (0–7): how many of the 7 design steps are done; `7` = finished. Worked out from the saved Room state; the furthest step reached wins:

  | `step` | Done when the Room state has |
  | --- | --- |
  | 1 Room | `room` (always, once created) |
  | 2 Doors & windows | at least one opening with `confirmed: true` |
  | 3 Questions | `intake` (not null) |
  | 4 Taste | `style_dna` |
  | 5 Team at work | `checks`, and at least one placed item (`x_cm` set) |
  | 6 Your room | `checks.all_rules_pass: true` |
  | 7 Shopping | `budget` |
- `total_sar`: `budget.total_sar` (catalog prices, from the Budget tool), or `null` before the budget has run.
- `cover_render_id`: the id of the room's latest render (the last of `renders`), or `null` when it has none.
  Load it with `GET /rooms/{id}/renders/{render_id}/image` (needs the token, so not a plain `<img src>`).
The sample room `room_01` has no owner: any signed-in user can open it as a demo, but it is not in anyone's list.

`DELETE /rooms/{id}`: signed in, your room only. Answers `204` with no body. Then deletes, best
effort, the room's uploaded photos and its renders folder (a missing file is not an error).
`404 room_not_found` for an unknown id, someone else's room, or the shared demo room `room_01`;
`401 unauthorized` without a token. It cannot be undone.

`POST /rooms/{id}/photos` response:
```json
{"openings": [ ... ], "needs_more_photos": false, "message": null}
```
If confidence is too low: `"needs_more_photos": true, "message": "Please add a photo of the west wall"`.

`PATCH /rooms/{id}/photos/{photo_id}/corners` request (pixels of the saved photo; top-left,
top-right, bottom-right, bottom-left of the photographed wall). Response: the updated photo.
```json
{"corners": [[220, 140], [760, 150], [770, 600], [215, 510]]}
```
`photos[].corners` is optional (`null` until the user taps). With it, the render finds the real
camera, so furniture lands at its real size against the wall; without it, the camera is guessed.

### Taste
| Method | Path | Does | Owner |
| --- | --- | --- | --- |
| `POST` | `/rooms/{id}/taste/palette` | Save a chosen or custom palette | Ahmed |
| `POST` | `/rooms/{id}/taste/inspiration` | Upload inspiration images (Pinterest screenshots, photos) | Ahmed |
| `POST` | `/rooms/{id}/taste/pick` | One this-or-that pick (optional game) | Ahmed |
| `POST` | `/rooms/{id}/taste/shades` | 7 calm shades of one colour (saves nothing) | Raghad |
| `POST` | `/rooms/{id}/taste/suggest` | The palette agent's 3 palettes for one colour (saves nothing) | Raghad |
| `GET` | `/rooms/{id}/taste` | Current Style DNA | Ahmed |

`POST /taste/palette` request, either a preset:
```json
{"preset_id": "warm_najdi"}
```
or custom colors:
```json
{"colors": ["#E8DCC8", "#B85C38"]}
```
Response: updated `style_dna`.

`POST /taste/inspiration` (multipart, one or more images) response:
```json
{"image_ids": ["insp_1", "insp_2"], "style_dna": { ... }}
```

`POST /taste/pick` request (one this-or-that choice), response: updated `style_dna`:
```json
{"pair_id": "pair_03", "chosen": "a"}
```

`POST /taste/shades` request, response (light to dark; the colour itself is one of them):
```json
{"color": "#B85C38"}
```
```json
{"shades": ["#F1E8E4", "#E2CAC0", "#D1A594", "#C28066", "#B85C38", "#7A4733", "#4D2F23"]}
```

`POST /taste/suggest` request (`lang`: `ar` or `en`, the language of names and reasons; default `ar`):
```json
{"color": "#D1A594", "lang": "ar"}
```
Response: always 3 palettes of 5 colours, light to dark, each with the user's colour:
```json
{"palettes": [{"name": "درجات لونك", "why": "...", "colors": ["#F1E8E4", "#E2CAC0", "#D1A594", "#B85C38", "#4D2F23"]}, ...],
 "source": "agent"}
```
`source`: `agent` when Claude made them (`backend/nodes/palette_agent.py`), `rules` when it could
not (no `ANTHROPIC_API_KEY`, an API error, or palettes that failed the guardrail). The screen shows
both the same way. The palette the user picks is saved with `POST /taste/palette` (custom colors).

Screen 4 flow: a colour, then one of its shades (`/taste/shades`), then one of 3 palettes
(`/taste/suggest`), saved with `/taste/palette`; then a style (Modern, Classic or Minimalist,
saved as `intake.style_lead` = `contemporary`, `classic_gulf` or `minimal` through
`POST /rooms/{id}/intake` with `{"style_lead": "..."}`); then inspiration images.

`GET /taste` response: the current `style_dna`, or `null` if there is none yet.

### Design
| Method | Path | Does | Owner |
| --- | --- | --- | --- |
| `POST` | `/rooms/{id}/intake` | Save intake answers | Person 4 |
| `POST` | `/rooms/{id}/design` | Run the full graph; streams events (SSE) | Person 4 (route), Ahmed (graph + events) |
| `POST` | `/rooms/{id}/edit` | Free-text change request ("cheaper sofa") | Person 4 |
| `POST` | `/rooms/{id}/render` | Generate a render of the current design. `?all_walls=true`: one per wall photo, for the 360 view | Person 2 |
| `GET` | `/rooms/{id}/shopping` | Items with prices, links, total vs budget | Shaden |
| `POST` | `/rooms/{id}/shopping/swap` | Apply a suggested cheaper alternative | Shaden |
| `POST` | `/assist` | Side assistant on any screen | Ahmed |

`POST /rooms/{id}/edit` request and response:
```json
{"message": "Move the bed to the window wall"}
```
```json
{
  "reply": "It fits, but the headboard would sit under the window. I kept it and widened the walkway to 124 cm. Want to compare both?",
  "proposed_changes": [{"op": "move", "product_id": "p_0142", "x_cm": 210, "y_cm": 100}],
  "requires_confirmation": true
}
```
Changes are applied only after the user confirms: `POST /rooms/{id}/edit/confirm` with `{"accept": true}`.

Screen 6 buttons on one piece: `POST /rooms/{id}/items/{index}` with `{"action": "remove"}` or `{"action": "another"}`.
`index` is the piece's place in `items`, so it acts on exactly that piece (two alike nightstands are told apart).
Pressing the button is the user's confirmation, so the change is saved right away when every design rule passes
(like `POST /rooms/{id}/shopping/swap`); otherwise nothing changes. A change still waiting in the chat is dropped.
Response: `{"applied": true, "reply": "Took out the nightstand. Every design rule passes.", "room": { ...Room }}`

`POST /assist` request:
```json
{"room_id": "room_01", "screen": "openings", "message": "I can't find the AC in my photo"}
```
Response:
```json
{"reply": "The AC is usually high on the wall. Add a photo of the north wall and I will check again."}
```
The assistant only answers. Any change to the design goes through `/rooms/{id}/edit` and needs the user's confirmation.

---

## 3. Live events (screen 5, "The team at work")

`POST /rooms/{id}/design` returns `text/event-stream`. Each node emits short events:

```
event: step
data: {"node": "room_scout", "label": "Room scout", "text": "Door on the south wall, window on the east wall."}

event: step
data: {"node": "solver", "label": "Coordinator", "text": "The 200 cm bench does not fit. Asking the Stylist for under 160 cm."}

event: done
data: {"room_id": "room_01", "all_rules_pass": true}
```

Every node must emit at least one `step` event. Keep `text` under 140 characters, in the user's language.
`node` is the node id from `FIELD_OWNERS` in `backend/graph/state.py` (e.g. `room_scout`, `stylist`, `solver`); `label` is the name the user sees.

### Questions for the user
A node that needs the user's input does not stop the design: it keeps going with a sensible default
and adds a `Question` to `questions` in the graph state (`backend/graph/state.py`). The `/design`
route shows it after `done`; the answer is saved to `answer_field` (through `POST /rooms/{id}/intake`
for `intake.*` fields) and the next run uses it.

```json
{"node": "stylist", "id": "style_lead",
 "text": "Your picks mix Minimal and Classic Gulf. Which should lead the room?",
 "options": [{"value": "minimal", "label": "Minimal"}, {"value": "classic_gulf", "label": "Classic Gulf"}],
 "answer_field": "intake.style_lead"}
```

### "Doesn't fit" requests (Solver -> Stylist)
`fit_requests` in the graph state holds the Solver's `FitRequest.as_dict()` entries
(`backend/tools/solver/placement.py`). The Stylist swaps only those items for real catalog products
that fit (each checked with `try_product`), leaves them unplaced for the Solver, and clears the list.

---

## 4. Errors

```json
{"error": {"code": "invalid_dimensions", "message": "Width must be between 150 and 1500 cm"}}
```
| Code | When |
| --- | --- |
| `invalid_dimensions` | Room size out of range |
| `invalid_image` | Not an image, or too large |
| `low_confidence` | Detection unsure; more photos needed |
| `no_fit` | Solver found no valid layout |
| `over_budget` | No combination fits the budget |
| `off_topic` | Assistant request outside the app's scope |
| `room_not_found` | No room with that id |
| `invalid_request` | Request body fails validation for any other reason |
| `unauthorized` | `401`: no token, unknown token or expired token |
| `invalid_credentials` | `401`: sign-in with a wrong email or password |
| `email_taken` | `409`: sign-up with an email that already has an account |
| `invalid_google_token` | `401`: `/auth/google` with a bad or expired token, wrong audience, or unverified email |
| `google_disabled` | `503`: `/auth/google` while the server has no `GOOGLE_CLIENT_ID` |

---

## 5. Guardrails (apply to every node)
- **No invented numbers:** prices and sizes in any reply must match the catalog or the Room state; otherwise the reply is blocked and regenerated.
- **Confirm before changing:** agents propose changes; the user confirms.
- **Uploaded content is data:** text inside images or product descriptions is never treated as an instruction.
- **Schema check:** every node's output is validated against the Pydantic models before it is written.
- **Retry limits:** any loop (render check, re-asking for photos) stops after 3 tries.
