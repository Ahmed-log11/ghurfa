<p align="center">
  <img src="frontend/app/icon.png" alt="LamH logo" width="120" />
</p>

<h1 align="center">LamH · لمح</h1>

<p align="center">
  <b>An AI interior designer for Saudi homes.</b><br/>
  From just a room, to your room.
</p>

<p align="center">
  <a href="https://ghurfa-flax.vercel.app"><b>Live demo</b></a> ·
  <a href="https://drive.google.com/file/d/1DUOjPoqMQVKMTTHNIhVF8Da_8Sas-8aY/view"><b>Demo video</b></a> ·
  Tuwaiq Academy capstone, December 2026
</p>

<p align="center">
  <a href="https://drive.google.com/file/d/1DUOjPoqMQVKMTTHNIhVF8Da_8Sas-8aY/view">
    <img src="docs/media/lamh-demo-preview.gif" alt="LamH demo: taste, 3D room, render on your own walls, shopping list" width="720" />
  </a>
  <br/>
  <sub>Click the preview to watch the full one-minute demo.</sub>
</p>

---

## What it does

You measure your room, take a few photos and show us your taste. A team of AI agents and deterministic tools then designs the room with **real furniture from Saudi stores that actually fits**, shows it in 3D and as a realistic render on your own walls, and hands you a priced shopping list.

The app walks you through seven steps:

1. **Room:** width, length and height from a tape measure.
2. **Doors and windows:** detected from your photos and placed on the right wall.
3. **Questions:** who uses the room and what it needs (guests, storage, prayer spot).
4. **Taste:** pick colour palettes and upload Pinterest-style inspiration.
5. **Team at work:** the agents design the room live, step by step.
6. **Your room:** a true-size 3D room you can walk around, plus a photoreal render of your own room.
7. **Shopping:** every piece with its store, link and price, within your budget.

## What makes it different

- **Fit is guaranteed.** Every size comes from the tape measure, the store catalog or the layout solver. The LLM never guesses a dimension or a price.
- **Built for Saudi rooms.** Majlis layouts, a prayer spot facing the qibla, guest seating.
- **Taste, not templates.** Palette picks and inspiration images become one Style DNA that drives product choice.
- **Real products.** A catalog of 2,170 products from Home Centre, IKEA, Ashley and ABYAT, each with real size, price and store link.
- **Nothing changes without you.** Ask for "cheaper" or "cozier" and you see the change and approve it first.

## How it works

```
Room setup + photos ──► Room scout: YOLO opening detection
        │
        ▼
Coordinator agent: intake questions
        │
        ▼
Taste: palette + inspiration ──► Style DNA (CLIP + vision model)
        │
        ▼
Stylist agent: product matching ──► Solver: layout in cm ──► Render on the user's photo
        ▲                                    │                          │
        └──── "need a bench under 160 cm" ◄──┘                          ▼
                                                     Budget + shopping list
```

Every step is a node in one **LangGraph** graph, and all nodes share one **Room state** (see [`docs/API.md`](docs/API.md)). Each node may write only its own fields of that state. If a layout does not fit, the graph sends it back to the Stylist until the Solver is satisfied.

| Part | What it does |
| --- | --- |
| **Room scout** | Fine-tuned YOLO finds doors, windows and AC units in the user's photos and maps each one to its wall, offset and width. Below 0.75 confidence it asks for another photo. |
| **Coordinator agent** | Runs the conversation, asks the intake questions, resolves Solver vs Stylist conflicts and handles edits with confirm-before-change. |
| **Taste** | Turns palette picks and inspiration images into a Style DNA: CLIP embeddings plus a vision model's reading of styles, colours and materials. |
| **Stylist agent** | Shortlists catalog products by room type, fit, budget and Style DNA, then picks a set that works together and explains each choice. |
| **Solver** | Places furniture in centimetres against design rules: 60 cm walkways, door swing clear, headboard on a solid wall, prayer spot facing the qibla, 5 cm safety margin. |
| **Budget** | Totals the design and offers cheaper pieces in the same style that fit the same space. |
| **Render** | Places the chosen products, at their real size, into the user's own room photo, then an image model makes it photoreal and a check loop confirms every product is in it. |
| **Product to 3D** | Turns product photos into GLB models scaled to the catalog's exact W × D × H, with a sized photo box as fallback. |
| **Guardrails** | Checks every number an LLM writes against the catalog and the Room state, treats uploaded content as data, validates schemas and limits retries. |

### Results

- **Opening detection:** mAP@0.5 went from **0.443 to 0.853** after fine-tuning on 294 labelled Saudi room photos (door 0.714, window 0.854, AC 0.992).
- **Catalog:** 2,170 real products across 11 categories, for majlis and bedroom.

## Tech stack

- **Agents and backend:** Python, LangGraph, LangChain, FastAPI, Pydantic, Anthropic Claude
- **Vision and ML:** YOLO (Ultralytics), Roboflow, CLIP, TRELLIS.2, fal.ai, Gemini
- **Frontend:** Next.js 15, React 19, React Three Fiber, next-intl (Arabic and English)
- **Data and deploy:** Postgres with pgvector, Docker, Vercel (frontend), Railway (backend)

## Team

| Member | Role |
| --- | --- |
| **Ahmed Alluqmani** ([@Ahmed-log11](https://github.com/Ahmed-log11)) | LangGraph architecture, backend and API, taste input (palettes, inspiration, Style DNA), guardrails, code review of every pull request |
| **Basma Almuntaser** ([@Basmaalmuntaser](https://github.com/Basmaalmuntaser)) | Vision: YOLO opening detection, room scout node, photoreal render, product-to-3D pipeline |
| **Shaden Alrshoud** ([@ShadenAlrshoud](https://github.com/ShadenAlrshoud)) | Products: CLIP product matching, Stylist agent, budget |
| **Raghad Alqahtani** ([@RaghadQi1](https://github.com/RaghadQi1)) | Space: layout solver and design rules, Coordinator agent, catalog quality |

All four of us collected the catalog, photographed rooms, ran user tests and designed the screens together. Each member's full scope is in [`docs/team/`](docs/team).

## Run it locally

**Python only (enough for nodes, tools and tests):**
```bash
python -m venv .venv
.venv\Scripts\activate            # Mac/Linux: source .venv/bin/activate
pip install -r backend/requirements.txt
pytest backend/tests
uvicorn backend.app.main:app --reload   # API at http://localhost:8000/docs
```

**Full stack (API + Postgres with pgvector):** copy `.env.example` to `.env`, fill in the keys, start Docker Desktop, then
```bash
docker compose up --build
```

**Frontend:**
```bash
cd frontend
npm install
npm run dev   # http://localhost:3000
```

Deployment, every environment variable and known limits are in [`docs/DEPLOY.md`](docs/DEPLOY.md).

## Repo layout

```
backend/
  app/            FastAPI app and routes
  graph/          LangGraph graph, shared state, routing, guardrails, events
  nodes/          one file per node (coordinator, stylist, solver, room_scout, render, ...)
  tools/          deterministic tools (solver, matching, budget, detection, render)
  schemas/        Pydantic models (Room state, API requests and responses)
  prompts/        one LLM prompt per node
  tests/
frontend/         Next.js app (7-step design flow, 3D viewer, landing page)
ml/
  vision/         YOLO training, render experiments, product-to-3D pipeline
  taste/          CLIP embeddings, Style DNA extraction
  products/       matching and preference model experiments
data/
  catalog/        products.csv, CLIP embeddings, seed 3D models
  rooms/          sample rooms for testing
docs/             API, catalog guide, deployment, team scopes
```

## How we built it

- **The Room state is the contract.** Each node reads and writes only its own part, and schema changes are agreed by the whole team.
- **Tool before agent.** Each tool was built and tested first, then wrapped as a node.
- **Numbers come from tools.** Prices, sizes and totals are never generated by an LLM.
- **One room end to end, early.** Integration first, polish later, with mock data so nobody waited on anyone.
- **One branch per person**, merged through reviewed pull requests.

---

<p align="center"><sub>LamH · لمح is the capstone project of the Tuwaiq Academy bootcamp, 2026.</sub></p>
