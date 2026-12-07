# Taste screen (screen 4): redesign brief

This part is handed over from Ahmed. It is yours to finish: the frontend of screen 4 and, where the
brief needs it, the taste backend (`backend/tools/taste.py`, `backend/app/routes/taste.py`).
Read `CLAUDE.md` and `docs/FRONTEND_WIRING.md` first: the same rules apply (branch per person,
add-only in shared files, all text in `ar.json` / `en.json`, Arabic in فصحى, no git merge to `main`).

---

## 1. What exists today

**Frontend** (`frontend/components/design/steps/StepTaste.tsx`)
- 4 fixed palettes of 4 colours (`PALETTES` in `frontend/components/design/state.ts`: Warm sand,
  Calm olive, White & oak, Night blue). Picking one saves it at once.
- Inspiration images: upload up to 10, read by the backend, with a "Reading your images…" banner.
- A reading card on the side: the user's top styles with percentages, materials, palette swatches.
- A Pinterest **link** field exists but is hidden (`SHOW_PIN_LINKS = false`): no backend for links.

**Backend** (routes in `backend/app/routes/taste.py`)
| Route | Does |
| --- | --- |
| `POST /rooms/{id}/taste/palette` | `{"colors": ["#RRGGBB", ...]}` (1–8 colours) or `{"preset_id": ...}` → Style DNA |
| `POST /rooms/{id}/taste/inspiration` | multipart `images` (max 10, 10 MB each) → Style DNA |
| `POST /rooms/{id}/taste/pick` | this-or-that pick: **a mock**, accepted and ignored |
| `GET /rooms/{id}/taste` | the current Style DNA |

**Style DNA** (`backend/schemas/room.py`) and where each part goes:
| Field | Comes from | Used by |
| --- | --- | --- |
| `palette` | the user's palette (wins over image colours) | the Stylist agent reads it |
| `warmth` 0–1 | computed from the palette colours (`palette_warmth` in `taste.py`), 70% palette + 30% images | matching's palette score (only if outside 0.4–0.6) and the Stylist |
| `styles` | the vision model reading the images (7 tags: modern_najdi, classic_gulf, minimal, japandi, contemporary, warm_modern, scandinavian) | matching's taste score, the Stylist, the style question |
| `materials` | the vision model | matching's wood-tone score (must stay English) |
| `embedding_id` | CLIP vector of the images | matching's CLIP score |

The Style DNA is the team's contract: **don't change its fields** without agreeing with the team.
Everything below fits in the fields as they are.

---

## 2. What to build

### 2.1 The colour game (4 rounds)
Replace the 4 fixed palettes with a short game that narrows down the user's colour:
1. **Round 1:** 4 broad colour families (e.g. warm neutrals, greens, blues, earth / terracotta).
2. **Round 2:** 4 new colours related to the round-1 pick.
3. **Round 3:** 4 colours closer still to the round-2 pick.
4. **Round 4:** 4 shades of the same colour (e.g. four greens, light to deep).

Each round: the user taps one option. Show the round number (1 of 4), and let them go back a round
or start again.

**Suggested approach (yours to change):**
- Work in HSL. Round 2: hue ± 20–30° around the pick. Round 3: hue ± 8–10° with different saturation.
  Round 4: the same hue, 4 lightness steps.
- Write it as one pure, deterministic function in the frontend (e.g. `frontend/lib/palette.ts`):
  same picks → same options. No LLM and no backend call per round.
- **Decide what the final palette is.** Recommended: the round-4 shade as the main colour, plus a
  lighter and a darker step of it and one neutral, so the palette has contrast (4 colours). The four
  round winners alone would be four close colours.
- Send it **once**, at the end, with `POST /taste/palette {"colors": [...]}`. The backend computes
  `warmth` from it; nothing else changes.
- On reload, `GET /taste` returns the saved palette: show it as the result, with "change" to replay.

### 2.2 Custom colour
If none of the options fit: a colour picker (`<input type="color">`) plus a `#RRGGBB` text field.
Validate the format, allow up to 8 colours, and send them the same way.

### 2.3 Vibes
The vibe options shown today are too few and too weak: **you decide the new set.**
- Keep them few and visual (an image or a mood per option), in Arabic and English.
- For a vibe to change the design, it has to reach the Style DNA. The cleanest way: map each vibe to
  the 7 style tags (e.g. "Calm and natural" → japandi 0.6, minimal 0.4) and save it through
  `POST /taste/pick`, which is a mock today: make it real in `backend/tools/taste.py` (combine the
  picks with the image styles into `styles`). Add a test in `backend/tests/test_taste.py`.
- If there is no time for the backend part, a vibe that changes nothing should not be shown.

### 2.4 Pinterest
- **Images:** check that uploading works on the live site (Vercel → Railway): the reading card
  should show styles and materials a few seconds after the upload. Locally it works (Claude reads
  the styles). If the card stays empty, check `GHURFA_VISION_MODEL` on Railway
  (`anthropic:claude-sonnet-5-5`) and the Railway logs.
- **Links:** no backend exists, and Pinterest blocks most automatic fetching. Recommended: keep the
  link field hidden and say "upload screenshots" in the UI. Only build links if everything else is
  done.

---

## 3. Done means
- The 4-round game, a custom colour, and the new vibes work on a real room, in Arabic and English.
- The final palette is saved once and comes back after a reload.
- Vibes either reach `styles` (through `/taste/pick`) or are not shown.
- Image upload checked on the live site.
- `cd frontend; npx tsc --noEmit; npm run build` pass, and
  `python -m pytest backend/tests/test_taste.py -q --timeout=60` passes.
- Mock rooms (`isMockRoom`) still work.

## 4. How to run and test
See `docs/FRONTEND_WIRING.md` → "How to run it locally". Create a room, go to step 4, and watch the
Network tab: one `POST /taste/palette` at the end of the game (not one per round), and
`GET /taste` after a reload.

Questions about how the Style DNA feeds the Stylist and matching: ask Ahmed.
