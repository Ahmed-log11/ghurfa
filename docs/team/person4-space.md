# Person 4 — Space

**Role:** places everything in the room correctly, in centimetres, and runs the main conversation with the user.

## You own
### 1. Solver (tool)
- [ ] Room geometry from the Room state (walls, door swing, window positions, qibla)
- [ ] Design rules, each a function returning pass/fail:
  - walkway at least 60 cm
  - door swing clear
  - bed headboard on a solid wall, not under the window
  - prayer spot faces the qibla, with clear space
  - TV at a sensible viewing distance (if present)
  - 5 cm safety margin on all fits
- [ ] Placement search: score candidate layouts by the rules, keep the best (e.g. simulated annealing)
- [ ] When an item cannot fit, return a clear request: "need a bench under 160 cm"
- [ ] Writes `items` (positions) and `checks`
- [ ] Measure: % of layouts passing all rules, vs letting an LLM place furniture alone

### 2. Coordinator agent (main agent)
- [ ] Intake questions from the fixed question set (tap-to-answer + free text), parsed into `intake`
- [ ] Runs the design flow through the graph Ahmed builds
- [ ] Resolves conflicts between the Solver and the Stylist
- [ ] Handles edits: "move the bed", "cheaper", "cozier" → proposes changes, waits for confirmation. Use `ProposedChange` and `ChangeGate` from `backend/graph/guardrails.py` (agree any change to that shape with Ahmed)

### 3. Catalog quality
- [ ] Owns `data/catalog/products.csv`: every product has W × D × H, price, link, category, store
- [ ] Validation script from `docs/CATALOG.md` section 6 (IDs in range, allowed values, size limits per category, every row has an image)
- [ ] Export the Google Sheet to `products.csv` (17 columns from `docs/CATALOG.md`)
- [ ] Spot-checks sizes and prices against the store pages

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
| `backend/tools/solver/rules.py` | Each design rule as a pass/fail function |
| `backend/tools/solver/placement.py` | Layout search, "does not fit" requests |
| `backend/nodes/coordinator.py` | Coordinator agent |
| `backend/nodes/intake_questions.py` | Fixed question set and parsing |
| `backend/app/routes/design.py` | Intake, design (SSE), edit and confirm endpoints. The SSE stream sends the `events` from Ahmed's graph (`backend/graph/events.py`) |
| `data/catalog/products.csv` | You own catalog quality |
| `backend/tests/test_solver.py`, `test_coordinator.py` | Your tests |

## Files are a starting point, not a rule
The files listed here are a suggested starting structure. You can **add, rename, split or delete files in your own area** whenever it makes sense: no need to ask.

Ask first (in the team chat or a pull request) before changing anything **shared**:
- `backend/schemas/room.py` (the Room state) or `docs/API.md` (the API contract)
- `backend/graph/` (the graph, guardrails, events)
- another person's files

If you change your files, update the "Your files" table above so the docs stay true.

## Screens you wire
- 3 Questions
- 6 Your room (3D view, plan with measurements, edit chat)

## Reads / writes in Room state
- Reads: everything
- Writes: `intake`, `items` (positions), `checks`

## Depends on
- Ahmed: Room state schema, node template, graph, mock data
- Person 2: openings
- Person 3: selected items

## Done means
- The mock room gets a layout where every rule passes, with measured gaps shown on the plan
- The Coordinator handles the intake and at least 5 kinds of edit requests correctly
- Catalog has no missing sizes or prices
