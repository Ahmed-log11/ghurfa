# Person 2 — Vision

**Role:** the app's eyes. Reads the room from photos, produces the realistic render, and turns product photos into 3D models.

## You own
### 1. Opening detection
- [x] Collect data: 294 Saudi room photos from Aqar labelled in Roboflow (`ghurfa-openings` v1) + a public AC dataset
- [x] Fine-tune YOLO; report mAP@0.5 before and after fine-tuning: **0.443 → 0.853** on the test split (door 0.714, window 0.854, AC 0.992). Weights `best.pt` are not in git (`data/models/`, set `GHURFA_YOLO_WEIGHTS`)
- [x] Map detections to walls: `{"kind": "door", "wall": "south", "offset_cm": 40, "width_cm": 90, "confidence": 0.97}`. With the wall corners from screen 2 the camera is known, so a box lands on the wall it is really on (side walls too) at its real width
- [x] Confidence rule: below the threshold (0.75) → ask the user for another photo (max 3 asks)

### 2. Room scout node
- [x] Wrap detection as a LangGraph node using the template
- [x] Writes `openings`; emits events like "Door on the south wall, window on the east wall"

### 3. Render
- [x] Render of the user's own photo with the chosen products placed in it: camera from the wall corners, 3D models (or front photos) drawn at their real size with the product's colours and the room's light, then an image model (Nano Banana on fal.ai) makes it realistic
- [x] Fallback: if the image model fails, the pasted image (3D scene drawn into the photo) is returned
- [x] Check loop: Gemini checks every product is in the render; if not, regenerate (max 3 tries)
- [x] Writes `renders`

### 4. Product → 3D pipeline
- [x] Background removal → TRELLIS.2 → GLB file (Gemini picks the best photo for 3D and the straight front photo for the box)
- [x] Scale each model so its bounding box matches the catalog W × D × H exactly
- [ ] CLIP similarity check against the product photo; flag low scores for manual review (not done yet)
- [x] Fallback for bad models: a sized box with the product's front photo (free, instant). Real models are made only for products in a design, once per product, up to `GHURFA_TRELLIS_LIMIT` (default 100)

## Start here
1. Copy `backend/nodes/_template.py` to your node file and follow the 6 steps at its top.
2. Add your node id and the Room fields it writes to `FIELD_OWNERS` in `backend/graph/state.py` (shared file: through a PR).
3. Declare tools with `@tool(...)` from `backend/tools/registry.py`. LLM prompts go in `backend/prompts/<node>.md`.
4. Test against `data/rooms/sample_room.json` and `data/catalog/mock_products.csv` (copy `backend/tests/test_template.py`).
5. Every route that takes a `room_id` must check the owner: add `user: User = Depends(current_user)` (from `backend/app/routes/auth.py`) and load the room with `store.get_room_for_user(room_id, user.id)`, never `store.get_room`. See `backend/app/routes/taste.py`.
6. Your node's module and function name must match `NODE_PATHS` in `backend/graph/graph.py`. If you name it differently, update that table in your PR.

## Your files
| File | What goes in it |
| --- | --- |
| `ml/vision/train_yolo.ipynb` | YOLO fine-tuning and mAP evaluation (run in Colab) |
| `backend/tools/detection.py` | Run the detector, map detections to walls (with the corner camera when there is one) |
| `backend/nodes/room_scout.py` | Room scout node (confidence rule, events) |
| `backend/tools/render.py` | Camera (guessed or from the wall corners), pasting products, image model, render check |
| `backend/tools/render3d.py` | Draws the 3D models into the photo: product colours, room light, floor and wall shadows |
| `backend/nodes/render.py` | Render node with the check-and-retry loop |
| `ml/vision/product_to_3d.py` | Product photos → GLB at real size (TRELLIS or box), Gemini photo pick |
| `ml/vision/try_render.py` | Try the render on one photo from the terminal (`--pick` to click the corners) |
| `backend/app/routes/photos.py` | Photos, photo image, wall corners, openings, render and render image endpoints |
| `backend/app/routes/models3d.py` | `GET`/`POST /products/{id}/model` (box or real model, limit) |
| `frontend/components/design/steps/StepOpeningsLive.tsx` | Screen 2 for real rooms |
| `frontend/components/design/steps/RenderTab.tsx` | Screen 6 render tab for real rooms |
| `backend/tests/test_room_scout.py`, `test_detection_camera.py`, `test_photos.py`, `test_render.py`, `test_render3d.py`, `test_product_3d.py` | Your tests |

## Files are a starting point, not a rule
The files listed here are a suggested starting structure. You can **add, rename, split or delete files in your own area** whenever it makes sense: no need to ask.

Ask first (in the team chat or a pull request) before changing anything **shared**:
- `backend/schemas/room.py` (the Room state) or `docs/API.md` (the API contract)
- `backend/graph/` (the graph, guardrails, events)
- another person's files

If you change your files, update the "Your files" table above so the docs stay true.

## Screens you wire
- 1 Room setup (dimensions, photos): wired by Ahmed
- [x] 2 Confirm openings: wall corners with a magnifier, openings list to fix, delete or add (`StepOpeningsLive.tsx`)
- [x] Render tab on screen 6: the first render starts by itself (`RenderTab.tsx`)

## Reads / writes in Room state
- Reads: `room`, `photos`, `items`
- Writes: `openings`, `renders`

## Depends on
- Ahmed: Room state schema, node template, mock data
- Person 4: item positions (for the render)
- Shared catalog: product photos and dimensions (for 3D)

## Done means
- [x] Detector with a reported mAP and a confidence threshold that triggers "add a photo"
- [x] Openings land correctly in the Room state and show on screen 2
- [ ] A render of a real team room with real products in it (tested on estate photos; needs a team room with its real size)
- [ ] Every catalog product has a GLB at real size, with a quality score (every product gets a sized box; real models on demand, no quality score yet)

## Privacy
- Ask for photos without people, or blur faces before processing
