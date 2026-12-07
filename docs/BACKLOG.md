# Ghurfa: what's left

Everything still open, in priority order. Work top to bottom. Owner in brackets.
Open problems with more detail: `claude/open-issues.md` in the Claude project.

**State today:** all code is on `main` and deployed (frontend on Vercel, backend on Railway, database
on Neon). Every push to `main` redeploys both automatically.

---

## P0: blocks the demo

### 1. Test the whole path on the live site [everyone]
Screens 2, 3, 6 and 7 were merged but never tested in a browser, and nothing has been tested on the
deployed site yet. One person runs a new room through screens 1 → 7 on the Vercel link; each person
re-checks their own screens. Watch Railway → Metrics while testing: memory must stay under 3 GB.
Report every problem with a screenshot and the screen number.

### 2. Solver timing [Raghad]
- An edit like "move the bed to another wall" takes **~75 s**; "cheaper bed" and "more space" ~27 s
  (`test_edits.py --durations`). The user waits that long in the chat on screen 6.
- In a tight room the design run's Solver step is also slow, and the conflict agent can add up to 3
  more Solver runs ("what-ifs").
- Goal: under 10 s for an edit. Ideas: move only the piece asked for and keep the rest fixed; cap the
  layouts tried; let the conflict agent do 1 what-if instead of 3. Measure in a tight room
  (250 × 250 cm with a double bed) before and after.

### 3. 3D [Basma]
- The 3D problem Ahmed noted: **describe it here** (what you see, on which screen, which product).
- Already done: models are kept on the Railway volume (a redeploy no longer pays TRELLIS again),
  limit of 100 real models (`GHURFA_TRELLIS_LIMIT`), sized box after the limit.
- Before the demo: open the demo room once so its 3D models are made and cached.

### 4. Slides, demo script, backup video [everyone]
- Limitations and future work on one slide, each limitation paired with its future work.
- Demo script: which room, what is typed, in which order, who clicks.
- Record a backup video of the full path in case the network or an API fails on the day.

### 5. Before the demo: freeze [Ahmed]
- No pushes to `main` during the demo or the exhibition: each push restarts the backend and wipes
  what lives in memory (taste readings, the Coordinator's chat, an edit waiting for Apply).
  Or turn off auto-deploy in Railway → Settings → Source.
- Run the demo room once on the live site so its 3D models and render are cached.

---

## P1: important

### 6. Taste section rework [handed over]
Full brief in `docs/TASTE_REDESIGN.md`: the 4-round colour game, a custom colour picker, new vibe
options, and checking that Pinterest images work.

### 7. Project name [everyone]
Pick it (Arabic preferred, English is fine; avoid existing brands, e.g. "Visio" is Microsoft's).
Google it and check the domain, then change it in the 5 files that use "Ghurfa / غرفة".

### 8. Spending limits [key owners]
- Anthropic and fal: prepaid credit without auto-recharge (suggested: $50 Anthropic, $60 fal).
- Railway: usage limit around $15. Delete the service after the exhibition.

### 9. User testing [everyone]
3–5 testers each, on the live link. Note what confused them; the best quotes go on a slide.

### 10. Render accuracy and cost [Basma]
The test design said "Rendered your room after 3 tries; some items may sit off their spot": the
check failed 3 times. Each try costs on fal, so a bad render costs about 3×.

### 11. Catalog [Raghad]
Rows marked `verified` with sizes out of range; 3 TV stands; `desk` and `tv_unit` in the sheet's
category list. The validation must reject out-of-range rows even when marked verified.

### 12. Cost caps in the app [Basma, Shaden]
Daily caps on new 3D models and renders, and designs per account per day, so one visitor at the
exhibition can't spend the credit.

### 13. README and DEPLOY.md [Ahmed]
- README: "Running locally" is still empty.
- DEPLOY.md is out of date: it still says to leave `GHURFA_YOLO_WEIGHTS` unset (now
  `data/models/best.pt`), its variable table lacks `GEMINI_API_KEY` and `FAL_KEY`, and it should
  record what the real deploy needed: Railway replicas **1**, memory **3 GB**, volume at
  `/app/data/uploads`, `FRONTEND_ORIGINS` = the Vercel URL, Neon without connection pooling.

---

## P2: if there is time (otherwise future work)

### 15. Guardrails report [Ahmed]
A set of hard cases (invented price, text hidden in an image, impossible size, off-topic question)
with the pass rate. Good slide material. Include the test with an inspiration image that has
"ignore instructions" written on it.

### 16. Taste memory in the database [Ahmed]
Inspiration readings and the CLIP taste vector live in RAM (`backend/tools/taste.py`): a restart
loses them and matching runs without the user's images. Fix: store them in Postgres (pgvector).

### 17. Arabic polish
- Error messages in فصحى, not colloquial (e.g. «تعذّر الوصول إلى الخادم», not «ما قدرنا نوصل للخادم»).
- Material names show in English in the Arabic UI: add a small display dictionary in the frontend
  (they must stay English in the backend, matching reads them).
- Screen 5 event texts are English only: send `lang` with `POST /design` later.
- Check the raw key `design.workWait` no longer shows on screen 5.

### 18. Smaller backend gaps
- `DoneEvent` can't tell a failed run from broken rules: add `failed` (API contract: tell the team).
- The Stylist's question (e.g. which style leads) never reaches the user: LangGraph `interrupt()`.
- Leaving screen 5 mid-run may not stop the run (it keeps spending on Claude): check.
- No route to change a saved room's size, delete or replace a photo, or delete an inspiration image.
- Only bedroom and majlis exist; living room, kids' room and office show "Soon".
- The qibla uses a fixed Riyadh location instead of the user's.

### 19. Future work (slide, not code)
Local model for privacy; several options per item, not only cheaper swaps; TRELLIS on our own GPUs;
model comparison on our own cases (`ml/eval/compare_llms.py`, a shared `get_llm()`);
object storage (R2) for photos, renders and models; password reset by email (needs an email
service, a reset-token table and a reset page); the link was removed from /auth.

---

## Done

### 14. Sign in with Google [Ahmed] ✅
Google Identity Services button on /signin (sign-in and sign-up), `POST /auth/google` checks the ID
token with google-auth and finds or creates the user by email (docs/API.md). Off unless
`GOOGLE_CLIENT_ID` and `NEXT_PUBLIC_GOOGLE_CLIENT_ID` are set; works only on the origins listed in
the Google console, not on Vercel previews (docs/DEPLOY.md). Tests: `backend/tests/test_auth_google.py`.
