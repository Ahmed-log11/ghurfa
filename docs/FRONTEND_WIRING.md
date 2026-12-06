# Wiring the design flow to the backend

Screens 1–7 in `frontend/components/design/` were built on mock data. This guide is how each of
us connects our screens to the real API, in parallel, without breaking each other's work.

**Screen 1 (`StepRoom`) is done and is the example to copy.** Read it before you start.

---

## Who wires what

| Screen | File | Owner | Backend routes |
| --- | --- | --- | --- |
| 1 Room | `steps/StepRoom.tsx` | Ahmed | `POST /rooms`, `GET /rooms/{id}`, `POST /rooms/{id}/photos` **(done)** |
| 2 Doors & windows | `steps/StepOpenings.tsx` | Basma | `PATCH /rooms/{id}/openings`, `PATCH /rooms/{id}/photos/{photo_id}/corners` |
| 3 Questions | `steps/StepQuestions.tsx` | Raghad | `POST /rooms/{id}/intake` |
| 4 Taste | `steps/StepTaste.tsx` | Ahmed | `POST /rooms/{id}/taste/palette`, `POST /rooms/{id}/taste/inspiration`, `GET /rooms/{id}/taste` |
| 5 Team at work | `steps/StepWork.tsx` | Ahmed | `POST /rooms/{id}/design` (SSE stream) |
| 6 Your room | `steps/StepResult.tsx` | Raghad (plan, 3D, edit chat), Basma (render tab) | `GET /rooms/{id}`, `POST /rooms/{id}/edit`, `POST /rooms/{id}/edit/confirm`, `POST /rooms/{id}/render`, `GET /products/{id}/model` |
| 7 Shopping | `steps/StepShopping.tsx` | Shaden | `GET /rooms/{id}/shopping`, `POST /rooms/{id}/shopping/swap` |

The request and response shapes are in `docs/API.md`, `backend/schemas/api.py` and
`backend/schemas/room.py`. Open `http://localhost:8000/docs` to try any route by hand.

---

## The pattern (from screen 1)

1. **Types:** `frontend/lib/room.ts` mirrors the backend models. Add only the fields your screen
   needs, with the backend's exact names. Never invent a field. If the backend doesn't have
   what you need, stop and ask: the Room state is the team's contract.
2. **API calls:** one small function per route in `frontend/lib/api.ts`, using the `api()`
   helper (it adds the sign-in token and turns error bodies into `ApiError`).
3. **State:** the backend's Room lives in `st.backendRoom` (`state.ts`). Read from it; after a
   call that changes the room, put the new data back into it.
4. **Mock rooms keep working:** `isMockRoom()` is true for the sample rooms (`bedroom`, `living`,
   `majlis`). For those, keep the mock behaviour. Only real rooms (`room_…`) call the API.
5. **Saving on Continue:** like `saveStep1()` in `DesignFlow.tsx`: busy state on the button, no
   double submit, inputs locked while saving, errors shown with `errorText(err, lang)`.
6. **Text:** every visible string goes in `frontend/messages/ar.json` and `en.json`, never inline.
   Arabic is Modern Standard Arabic (فصحى).
7. **Never change** the backend files of another person to make your screen work. Ask them.

## Shared files: how not to clash

`DesignFlow.tsx`, `state.ts`, `lib/api.ts`, `lib/room.ts` and the two message files are shared.

- **Add, don't edit:** add your own fields, functions and message keys. Don't rename, move or
  reformat what is already there.
- Put your additions in one block with a comment naming the screen, e.g. `// Screen 7 (Shaden)`.
- Each step's save logic goes in its own function in `DesignFlow.tsx` (like `saveStep1`).
- Ahmed resolves conflicts when merging.

## Known gaps (don't build around them, just handle them)

- **No YOLO yet:** `POST /photos` returns no openings. Screen 2 must let the user add doors,
  windows and AC by hand ("Missed something? Add it"), then confirm them with `PATCH /openings`.
- **Photos and renders are not served to the browser** (`/uploads/…` and `/renders/…` are 404).
  Basma is adding owner-checked routes; see `claude/open-issues.md` in the project. Until then
  screen 6 can't show the render image.
- **`POST /design` is SSE on POST:** the browser's `EventSource` only does GET, so read the
  stream with `fetch` and a stream reader.
- **No route to change a room's size or delete a photo:** step 1 locks them once saved.
- The 3D model route `GET /products/{id}/model` works without sign-in and falls back to a sized box.

---

## How to run it locally

Terminal 1, backend (from the repo root). The `DATABASE_URL` line keeps your data in `dev.db`
between restarts (it is in `.gitignore`); set it only in this terminal, never run pytest here:

```powershell
$env:DATABASE_URL="sqlite:///./dev.db"
uvicorn backend.app.main:app --reload
```

Terminal 2, frontend:

```powershell
cd frontend
npm run dev
```

Open `http://localhost:3000/signin`, sign up, then `/design?room=new`. Keep the browser's DevTools
**Network** tab open: every Continue should show your route with a 2xx answer.

Run the servers yourself in the VS Code terminal. Don't ask Claude Code to run them: they never
stop, and it will wait on them.

## Git

```powershell
git switch main
git pull
git switch -c <name>/wire-screen-<n>
```

When your screen works: `cd frontend; npx tsc --noEmit; npm run build`, then push your branch and
tell Ahmed. Don't merge into `main` yourself.

---

## Prompt for Claude Code

Copy this into Claude Code in VS Code, and fill in the two lines in angle brackets:

```
We are wiring the design flow's screen <N and name> to the real backend.
Read CLAUDE.md and docs/FRONTEND_WIRING.md first, and follow both.

Screen 1 (frontend/components/design/steps/StepRoom.tsx, saveStep1 in DesignFlow.tsx,
frontend/lib/room.ts, the room functions in frontend/lib/api.ts) is the finished example:
use the same pattern.

My screen: <file, and the backend routes from the table in docs/FRONTEND_WIRING.md>.
Read those backend routes and their models in backend/schemas/ before writing anything.

Do the whole screen in one go, in this order: types in lib/room.ts, API functions in
lib/api.ts, state fields in state.ts, the save logic in DesignFlow.tsx, the screen's UI.
Before each file, say in one line what you change and why. Shared files: add only, inside a
block commented with the screen's name; never rename or reformat existing code.
Keep the mock rooms (isMockRoom) working. All text in ar.json and en.json, Arabic in فصحى.

When done: run only `cd frontend; npx tsc --noEmit`, list what changed, list anything the
backend is missing for this screen, and tell me how to test it by hand.
```
