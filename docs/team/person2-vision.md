# Person 2 — Vision

**Role:** the app's eyes. Reads the room from photos, produces the realistic render, and turns product photos into 3D models.

## You own
### 1. Opening detection
- [ ] Collect data: public Roboflow datasets (doors, windows, AC units) + our own room photos, labelled in Roboflow
- [ ] Fine-tune YOLO; report mAP@0.5 before and after fine-tuning
- [ ] Map detections to walls: `{"kind": "door", "wall": "south", "offset_cm": 40, "width_cm": 90, "confidence": 0.97}`
- [ ] Confidence rule: below the threshold → ask the user for another photo (max 3 asks)

### 2. Room scout node
- [ ] Wrap detection as a LangGraph node using the template
- [ ] Writes `openings`; emits events like "Door on the south wall, window on the east wall"

### 3. Render
- [ ] Render of the user's own photo with the chosen products placed in it (masks from the layout, product photos as references)
- [ ] Fallback: realistic render from the 3D scene (depth-guided)
- [ ] Check loop: does the render match the layout? If not, regenerate (max 3 tries)
- [ ] Writes `renders`

### 4. Product → 3D pipeline
- [ ] Background removal → TRELLIS.2 → GLB file
- [ ] Scale each model so its bounding box matches the catalog W × D × H exactly
- [ ] CLIP similarity check against the product photo; flag low scores for manual review
- [ ] Fallback for bad models: second photo angle, paid API, or a sized box with the product image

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
| `ml/vision/train_yolo.ipynb` | YOLO fine-tuning and mAP evaluation |
| `backend/tools/detection.py` | Run the detector, map detections to walls |
| `backend/nodes/room_scout.py` | Room scout node (confidence rule, events) |
| `backend/tools/render.py` | Render in the user's photo, fallback render, render check |
| `backend/nodes/render.py` | Render node with the check-and-retry loop |
| `ml/vision/product_to_3d.py` | Product photos → GLB at real size → quality score |
| `backend/app/routes/photos.py` | Photos, openings and render endpoints |
| `backend/tests/test_room_scout.py`, `test_render.py` | Your tests |

## Files are a starting point, not a rule
The files listed here are a suggested starting structure. You can **add, rename, split or delete files in your own area** whenever it makes sense: no need to ask.

Ask first (in the team chat or a pull request) before changing anything **shared**:
- `backend/schemas/room.py` (the Room state) or `docs/API.md` (the API contract)
- `backend/graph/` (the graph, guardrails, events)
- another person's files

If you change your files, update the "Your files" table above so the docs stay true.

## Screens you wire
- 1 Room setup (dimensions, photos)
- 2 Confirm openings (plan view, drag to adjust)
- Render tab on screen 6

## Reads / writes in Room state
- Reads: `room`, `photos`, `items`
- Writes: `openings`, `renders`

## Depends on
- Ahmed: Room state schema, node template, mock data
- Person 4: item positions (for the render)
- Shared catalog: product photos and dimensions (for 3D)

## Done means
- Detector with a reported mAP and a confidence threshold that triggers "add a photo"
- Openings land correctly in the Room state and show on screen 2
- A render of a real team room with real products in it
- Every catalog product has a GLB at real size, with a quality score

## Privacy
- Ask for photos without people, or blur faces before processing
