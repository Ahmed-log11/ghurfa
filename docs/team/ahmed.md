# Ahmed — Structure, backend and taste

**Role:** builds the skeleton everyone plugs into, owns taste input, and reviews all pull requests.

## You own
### 1. LangGraph structure (first priority)
- [x] Room state as Pydantic models (`backend/schemas/room.py`), matching `docs/API.md`
- [x] Node template: one working example node others copy (inputs, outputs, prompt location, tools, event emitting)
- [x] Tool registry: one way to declare a tool (name, description, input/output schema) so agents can call it
- [ ] The graph: order of nodes, when control returns to the Coordinator, error paths
- [ ] Event streaming to screen 5 (SSE `step` / `done` events). Event models done (`events.py`); graph streaming still to do. Raghad's `/design` route sends them
- [ ] Guardrails layer: number check against catalog and state, confirm-before-change, injection handling, schema validation, retry limits
- [ ] Assist mode: `/assist` endpoint, same Coordinator with screen context and per-screen tools

### 2. Backend
- [x] FastAPI app, routes from `docs/API.md` (stubs first, returning mock data)
- [x] Docker Compose: API + Postgres (pgvector)
- [x] Mock data: `data/rooms/sample_room.json` and 10 mock products, so others can start immediately

### 3. Taste input
- [ ] Palette picker: curated presets + custom colors → `style_dna.palette`, `warmth`
- [ ] Inspiration upload: images → CLIP embeddings + vision-model description of style, colors, materials
- [ ] Combine palette + inspiration (+ optional game picks) into one Style DNA
- [ ] Optional, only if time: this-or-that game

### 4. Review
- [ ] Review every PR with the checklist below

## Your files
| File | What goes in it |
| --- | --- |
| `backend/schemas/room.py` | Room state Pydantic models (the shared contract) |
| `backend/schemas/api.py` | API request and response models |
| `backend/graph/state.py` | LangGraph state wrapper; helpers so nodes update only their fields |
| `backend/graph/graph.py` | The graph: node order, routing, error paths |
| `backend/graph/guardrails.py` | Number check, confirm-before-change, injection, schema, retry limits, off-topic |
| `backend/graph/events.py` | `step` / `done` events for screen 5 |
| `backend/nodes/_template.py` | Example node everyone copies |
| `backend/tools/registry.py` | How tools are declared |
| `backend/tools/taste.py` | Palette, inspiration, combining into Style DNA |
| `ml/taste/style_dna.py` | CLIP + vision-model extraction from inspiration images |
| `backend/app/main.py` | FastAPI entry point |
| `backend/app/routes/rooms.py` | `POST /rooms`, `GET /rooms/{id}` |
| `backend/app/routes/taste.py` | Taste endpoints |
| `backend/app/routes/assist.py` | `POST /assist` |
| `docker-compose.yml`, `backend/Dockerfile` | API + Postgres containers |
| `data/rooms/sample_room.json` | Mock room (fill from the example in `docs/API.md`) |
| `data/catalog/mock_products.csv` | 10 mock products |
| `backend/tests/test_taste.py`, `test_guardrails.py`, `test_graph_end_to_end.py` | Your tests |
| `backend/app/errors.py` | Error format and error codes |
| `backend/app/store.py` | Temporary in-memory room store (until Postgres) |
| `backend/db/init.sql` | Enables the pgvector extension |
| `backend/requirements.txt`, `.dockerignore` | Python dependencies, Docker build excludes |
| `backend/tests/test_events.py`, `test_registry.py` | Tests for events and the tool registry |
| `backend/graph/prompts.py`, `backend/prompts/*.md` | Loading node prompts; user text wrapped as data |
| `backend/tests/test_state.py`, `test_template.py` | Tests for field ownership and the example node |

## Files are a starting point, not a rule
The files listed here are a suggested starting structure. You can **add, rename, split or delete files in your own area** whenever it makes sense: no need to ask.

Ask first (in the team chat or a pull request) before changing anything **shared**:
- `backend/schemas/room.py` (the Room state) or `docs/API.md` (the API contract)
- `backend/graph/` (the graph, guardrails, events)
- another person's files

If you change your files, update the "Your files" table above so the docs stay true.

## Screens you wire
- 3 Taste
- 5 The team at work

## Reads / writes in Room state
- Writes: `style_dna`
- Reads: everything (the graph passes state between nodes)

## Depends on
- Nobody to start. Schema, node template and mock data are shipped, so the team is unblocked.

## Done means
- One mock room runs through the whole graph end to end and streams events
- Style DNA is produced from a palette and from 3+ inspiration images
- Guardrails test set: tricky inputs (off-topic, invented price, injected text in an image, impossible size) handled correctly, with the pass rate reported

## PR review checklist
- [ ] Node writes only its own fields in the Room state
- [ ] Every price or size comes from a tool, never from the LLM
- [ ] Loops have a retry limit
- [ ] Output passes schema validation
- [ ] Emits at least one `step` event for screen 5
- [ ] Has a test that runs on the mock data
