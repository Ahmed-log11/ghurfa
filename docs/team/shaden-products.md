# Shaden — Products

**Role:** turns the user's taste into real products that fit, look good together and stay on budget.

## You own
### 1. Product matching (tool)
- [x] Embed every catalog product with CLIP (image + text), using the same model as the taste side: `CLIP_MODEL_ID` in `ml/taste/style_dna.py` (`openai/clip-vit-base-patch32`), or the vectors won't be comparable. The user's taste vector comes from `get_taste_embedding(style_dna.embedding_id)`
- [ ] Filter in this order: right room type (catalog `room_type` matches `room.type`, or `both`), fits the room (size limits from the Solver), within budget, close to the Style DNA
- [ ] Score the whole room together, so items match each other, not just the user
- [ ] Return a ranked shortlist per category (bed, wardrobe, rug, ...)

### 2. Stylist agent (real agent)
- [ ] Wrap matching as an agent node using the template
- [ ] Picks products and explains why ("light oak matches the sofa")
- [ ] Asks a clarifying question when the Style DNA is contradictory
- [ ] Answers Coordinator requests like "need a bench under 160 cm, same style"
- [ ] Writes `items` (selection, with `reason`)

### 3. Budget (tool)
- [ ] Total vs limit
- [ ] Cheaper alternatives in the same style that fit the same space
- [ ] Writes `budget`
- [ ] Define the shape of `budget.suggestions` in `docs/API.md` (it is open in `room.py` for now)

### 4. Optional, only if time: preference model
- [ ] Pairwise model trained on users' picks (CLIP embeddings → logistic regression or LightGBM)
- [ ] Report accuracy on held-out picks vs a random baseline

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
| `ml/products/embed_catalog.py` | CLIP vectors for every catalog product (image angles averaged + text) in `data/catalog/clip_embeddings.json/.f16`; run `python -m ml.products.embed_catalog` after catalog changes (images in `data/catalog/images`, from the team Drive; not committed) |
| `backend/tools/catalog.py` | Load and validate the catalog CSV (switch file with `GHURFA_CATALOG` or `use_catalog`) |
| `backend/tools/matching.py` | Fit + budget + taste + whole-room matching |
| `backend/nodes/stylist.py` | Stylist node: picks, fit requests, failed-layout retries, style question, code fallback (Claude comes from `graph.py` when `ANTHROPIC_API_KEY` is set) |
| `backend/nodes/stylist_agent.py` | LLM loop with the guardrail; `ClaudeAgent` (Anthropic SDK, model from `GHURFA_LLM_MODEL`, key from `.env`) |
| `backend/tools/selection.py` | Room plan, selection check (guardrail), fallback picker, fit-request answers, taste conflict |
| `backend/prompts/stylist.md` | Stylist system prompt |
| `backend/tools/budget.py` | Total vs limit, cheaper alternatives |
| `backend/nodes/budget.py` | Budget node: writes `budget` after the Solver (no LLM) |
| `backend/app/routes/shopping.py` | Shopping list and swap endpoints |
| `ml/products/preference_model.ipynb` | Optional preference model |
| `backend/tests/test_stylist.py`, `test_matching.py`, `test_budget.py`, `test_budget_node.py`, `test_shopping.py`, `test_embed_catalog.py` | Your tests |

## Files are a starting point, not a rule
The files listed here are a suggested starting structure. You can **add, rename, split or delete files in your own area** whenever it makes sense: no need to ask.

Ask first (in the team chat or a pull request) before changing anything **shared**:
- `backend/schemas/room.py` (the Room state) or `docs/API.md` (the API contract)
- `backend/graph/` (the graph, guardrails, events)
- another person's files

If you change your files, update the "Your files" table above so the docs stay true.

## Screens you wire
- 7 Shopping list and budget

## Reads / writes in Room state
- Reads: `room`, `style_dna`, `intake`, `checks`
- Writes: `items` (selection), `budget`

## Depends on
- Ahmed: Room state schema, node template, mock data, Style DNA
- Person 4: size limits and "doesn't fit" requests from the Solver
- Shared catalog

## Done means
- For the mock room, the Stylist returns a full, coherent product set within budget
- Every selected item has a one-line reason
- Swap suggestions keep the style and the fit
- Prices in replies always match the catalog
