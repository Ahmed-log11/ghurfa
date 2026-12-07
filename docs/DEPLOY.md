# Deploying Ghurfa

Owner: Ahmed
Purpose: where each part runs, every environment variable, the order to deploy in, and what in
the code will break or behave differently once deployed.

Prices and limits below were checked on 2026-12-05. Free tiers change often: re-check the
provider's pricing page before you rely on a number.

---

## 1. What we are deploying

| Part | What it is | Size / needs |
| --- | --- | --- |
| Frontend | Next.js 15 + React Three Fiber (`frontend/`) | Static + server components, no env vars read yet |
| Backend | FastAPI + LangGraph, `backend/Dockerfile` | Image ~2.5 GB (torch CPU + CLIP weights baked in). Needs **2 GB RAM** |
| Database | Postgres. pgvector is enabled by `init.sql` but no table uses it yet | Tiny: users, tokens, rooms (Room state as JSONB) |
| Files | Room photos (written by `POST /rooms/{id}/photos`). Renders and GLBs: not produced yet (render / product-to-3D are stubs) | Photos are JPEG, max 2048 px, a few hundred KB each |

### Why 2 GB RAM for the backend

`torch` + `transformers` import at ~300–400 MB, and CLIP ViT-B/32 (`openai/clip-vit-base-patch32`,
~150 M params, fp32) adds ~600 MB once the first inspiration image is embedded. With FastAPI,
LangGraph and a request in flight, expect **~1–1.5 GB peak**. These are estimates: check before
the demo with

```bash
docker compose up --build
# upload an inspiration image (POST /api/rooms/{id}/taste/inspiration), then:
docker stats
```

So any 512 MB free tier (Render Free, Railway Free) will be killed out of memory the first time
CLIP loads. Pick a plan with **at least 2 GB**.

---

## 2. Which service for each part

### Frontend: Vercel

Native Next.js host, free Hobby plan is enough for a demo. Nothing to compare.

### Backend: 3 options

| | **Railway, Hobby** (recommended) | **Google Cloud Run** | **Render, Standard** |
| --- | --- | --- | --- |
| Cost | $5/month minimum, includes $5 of usage; RAM is billed ~$10 per GB-month, so 2 GB always-on is roughly $20/month (beyond the included $5) | Free tier: 240,000 vCPU-seconds and 450,000 GiB-seconds per month; needs a billing account (card) | $25/month flat |
| Memory | Up to 48 GB per service; set what you need | Pick per service (use 2 GiB) | 2 GB, 1 CPU |
| Builds `backend/Dockerfile` | Yes (set `RAILWAY_DOCKERFILE_PATH`) | Yes (`gcloud run deploy --source .` or a pushed image) | Yes |
| Persistent disk for photos | **Yes, volumes** | No local disk (writes go to RAM and vanish). Needs a Cloud Storage volume mount | Yes, persistent disk on paid plans |
| Always on | Yes | Scales to zero unless `--min-instances=1` (then you pay for idle time) | Yes |
| Fits our code as it is today | **Yes**: one replica, local disk, in-memory state all work | Only with `--min-instances=1 --max-instances=1` and a storage mount; otherwise state and photos are lost | Yes |

**Recommendation: Railway Hobby.** The code keeps state in process memory and writes photos to
local disk (section 5). Railway gives one always-on container with a volume, so the app works
without code changes. Cloud Run is the free option, but scale-to-zero wipes the in-memory state
between a user's steps. Render Standard works too, at 5× the minimum cost.

Not recommended for tomorrow:
- **Render Free / Railway Free**: 512 MB RAM, CLIP will not fit.
- **Hugging Face Spaces (Docker)**: on paper 16 GB RAM free, but since mid-2026 many users report
  the free CPU tier needs a paid account, and the disk is not persistent. Too uncertain for a demo.

### Database: 3 options

| | **Neon Free** (recommended) | **Supabase Free** | **Railway Postgres** |
| --- | --- | --- | --- |
| Storage | 1 GB per project | 500 MB | Billed by usage from the Hobby credit |
| pgvector | Yes, `CREATE EXTENSION vector` | Yes | Use the pgvector template |
| Sleep | Compute suspends after 5 min idle, wakes in a few hundred ms | Project pauses after ~1 week of low activity | No |
| Card needed | No | No | Comes with Railway |

**Recommendation: Neon.** Free, no card, pgvector, and independent of where the backend runs (so
switching backend host later does not move the data). The 5-minute suspend only adds a short
delay to the first request after idle; `pool_pre_ping=True` in `store.py` already handles
dropped connections.

### Files (photos now; renders and GLBs later): 3 options

| | **Railway volume** (recommended for tomorrow) | **Cloudflare R2** (recommended next) | **Supabase Storage** |
| --- | --- | --- | --- |
| Free | Billed from the Hobby credit (small for a few GB) | 10 GB-month storage, 1 M writes, 10 M reads per month, **no egress fees** | 1 GB, 50 MB max file |
| Code changes | **None**: mount at `/app/data/uploads` | Yes: `photos.py` and `room_scout.photo_path` must upload/read via the S3 API | Same as R2 |
| Serves files to the browser | No (nothing serves `/uploads/*`, see 5.3) | Yes, public bucket URL or signed URLs | Yes |

**For tomorrow:** Railway volume, because it needs no code. **Next:** move photos, renders and GLBs
to R2. GLBs can be several MB each, and R2's free egress matters once the 3D view loads them in
the browser.

---

## 3. Environment variables

### Backend (Railway → service → Variables)

| Variable | Required | Value | Read in |
| --- | --- | --- | --- |
| `DATABASE_URL` | **Yes** | Neon connection string, e.g. `postgresql://USER:PASS@ep-xxx.REGION.aws.neon.tech/ghurfa?sslmode=require` | `backend/app/store.py` |
| `GHURFA_ENV` | **Yes** | `production`. With it, the API refuses to start without `DATABASE_URL` | `backend/app/store.py` (`check_config`) |
| `ANTHROPIC_API_KEY` | **Yes** for real agents | Team key | `graph/graph.py`, `nodes/stylist_agent.py`, `nodes/coordinator_agent.py` |
| `GHURFA_LLM_MODEL` | No | `claude-sonnet-5-5` (default) | `nodes/stylist_agent.py` |
| `COORDINATOR_MODEL` | No | `claude-sonnet-5-5` (default) | `nodes/coordinator_agent.py` |
| `COORDINATOR_EFFORT` | No | `medium` (default) | `nodes/coordinator_agent.py` |
| `GHURFA_CATALOG` | No | Unset = `data/catalog/products.csv` | `tools/catalog.py` |
| `GHURFA_UPLOADS_DIR` | No | Set in the Dockerfile to `/app/data/uploads`; mount the volume there | `nodes/room_scout.py` |
| `GHURFA_VISION_MODEL` | Recommended | `anthropic:claude-sonnet-5-5` (needs `ANTHROPIC_API_KEY`). Unset = CLIP only, no style reading (5.8) | `ml/taste/style_dna.py` |
| `GHURFA_ASSIST_MODEL` | No | `anthropic:claude-sonnet-5-5` (default; needs `ANTHROPIC_API_KEY`). No key = canned replies per screen | `app/routes/assist.py` |
| `GHURFA_YOLO_WEIGHTS` | No | **Leave unset** (see 5.7) | `nodes/room_scout.py` |
| `RAILWAY_DOCKERFILE_PATH` | Railway only | `backend/Dockerfile` | Railway build |
| `PORT` | Set by the host | Do not set it yourself | Dockerfile `CMD` |
| `HF_HOME` | Set in the Dockerfile | `/app/.cache/huggingface` | transformers |
| `FRONTEND_ORIGINS` | **Yes** | Comma-separated origins allowed by CORS, e.g. `https://ghurfa.vercel.app` (default `http://localhost:3000`) | `backend/app/main.py` |
| `FRONTEND_ORIGIN_REGEX` | No | Extra origins as a regex, e.g. Vercel previews: `^https://ghurfa-.*\.vercel\.app$` (unset = none) | `backend/app/main.py` |
| `GOOGLE_CLIENT_ID` | No | Google OAuth client ID (Web application). Unset = `POST /auth/google` answers `503 google_disabled` | `backend/app/routes/auth.py` |

### Frontend (Vercel → Project → Settings → Environment Variables)

| Variable | Required | Value |
| --- | --- | --- |
| `NEXT_PUBLIC_API_URL` | **Yes** | Backend URL **including `/api`**, no trailing slash, e.g. `https://ghurfa-api.up.railway.app/api`. Read by `frontend/lib/api.ts` (default `http://localhost:8000/api`) |
| `NEXT_PUBLIC_GOOGLE_CLIENT_ID` | No | The same client ID as `GOOGLE_CLIENT_ID`. Unset = no Google button on `/signin`. Read at build time: redeploy after changing it | `frontend/components/auth/Auth.tsx` |

**Google sign-in origins.** Google only shows a working button on the exact origins listed under
"Authorized JavaScript origins" for the client ID (Google Cloud Console → APIs & Services →
Credentials). Add `http://localhost:3000` and the Vercel production URL (e.g.
`https://ghurfa.vercel.app`). Vercel preview URLs change on every deploy and are not listed, so the
Google button will not work there; email sign-in still does.

### Local only (docker compose)

`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` (default `ghurfa`). `docker-compose.yml` now
loads `.env` into the API container (`env_file`), so `ANTHROPIC_API_KEY` reaches the agents
locally too; its own `DATABASE_URL` still overrides the one in `.env`.

All of the above is in `.env.example`.

---

## 4. Deploy order

Database first (the backend needs its URL), then backend (the frontend needs its URL), then frontend.

### Step 1: Database (Neon)

1. Create a Neon project named `ghurfa` in the region closest to the backend (both in the same
   region; for Railway EU/US, pick the matching Neon region).
2. Copy the connection string (Dashboard → Connect). Keep `?sslmode=require`.
3. In the Neon SQL editor run:
   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   ```
   `backend/db/init.sql` only runs inside the local Docker volume, never on a managed database.
   No table uses `vector` yet, but run it now so the embeddings work later.
4. Do **not** create tables by hand: `store.init_db()` creates `users`, `auth_tokens` and `rooms`
   and seeds the demo room `room_01` on the first request.

### Step 2: Backend (Railway)

1. Test the production image locally first:
   ```bash
   docker build -f backend/Dockerfile -t ghurfa-api .
   docker run --rm -p 8000:8000 --env-file .env -e PORT=8000 ghurfa-api
   # http://localhost:8000/api/health  ->  {"status":"ok"}
   ```
   (Put the Neon `DATABASE_URL` in `.env` for this test, so you also test the real DB.)
2. Railway → New Project → Deploy from GitHub repo → pick the repo. Root directory: repo root
   (the Dockerfile copies `backend/`, `data/` and `ml/` from the root).
3. Variables: everything marked **Yes** in section 3, plus `RAILWAY_DOCKERFILE_PATH=backend/Dockerfile`.
4. Settings → Resources: memory limit **2 GB**. Replicas: **1** (section 5.4).
5. Add a **Volume**, mount path `/app/data/uploads`.
6. Settings → Networking → Generate Domain. Note the URL (e.g. `https://ghurfa-api.up.railway.app`).
7. Check:
   - `GET /api/health` → `{"status":"ok"}`
   - `/docs` opens
   - Sign up through `/docs`, then `GET /api/rooms` with the token → `[]`
   - Logs show no `DATABASE_URL not set: using in-memory SQLite` warning (if they do, step 3 is wrong)
   - Upload one inspiration image: the first call is slower (CLIP loads into RAM), later ones are fast. Check memory in Railway metrics.
   - Run one design (`POST /api/rooms/room_01/design`) and watch the SSE stream end with `done`.

### Step 3: Frontend (Vercel)

1. Vercel → Add New Project → import the repo.
2. **Root Directory: `frontend`**. Framework preset: Next.js (auto). Build `next build`, default output.
3. Environment variable `NEXT_PUBLIC_API_URL` = the Railway URL from step 2.6 **plus `/api`**
   (e.g. `https://ghurfa-api.up.railway.app/api`).
4. Deploy, open the URL, click through landing → sign-in → design flow on desktop and phone.

### Step 4: After both are up

1. On Railway, set `FRONTEND_ORIGINS` to the Vercel URL (and `FRONTEND_ORIGIN_REGEX` if you want
   preview deploys to work), then redeploy. Without it the browser blocks every call from the Vercel site.
2. Share the Vercel URL, not the Railway one.

### Cloud Run variant (if you choose it over Railway)

```bash
gcloud run deploy ghurfa-api --source . \
  --region me-central1 --memory 2Gi --cpu 1 \
  --min-instances 1 --max-instances 1 --timeout 900 \
  --set-env-vars ANTHROPIC_API_KEY=...,DATABASE_URL=...
```

`--source .` builds with the root `Dockerfile` by default, so either pass a Cloud Build config that
points at `backend/Dockerfile` or build and push the image yourself and deploy with `--image`.
`--min-instances 1 --max-instances 1` keeps one warm container so in-memory state survives;
`--timeout 900` gives long design streams room. Photos still vanish without a Cloud Storage volume
mount at `/app/data/uploads`.

---

## 5. Known issues: what breaks or changes when deployed

Each item says whose file it is. 5.1 is partly fixed and 5.2 is fixed (accounts work, Dec 6).

### 5.1 The frontend is only partly connected to the backend

Connected: sign-in / sign-up (`components/auth/Auth.tsx`), the session and `RequireSignIn`
(`components/nav/session.ts`), the profile with the user's real rooms (`components/profile/Profile.tsx`)
and sign-out in the nav (`components/nav/SiteNav.tsx`), all through `frontend/lib/api.ts`, which reads
`NEXT_PUBLIC_API_URL`.

Still mock: the design flow screens (`components/design/*`, `components/app/mock.ts`), so a link to a
real room opens it as a new room, and the Pinterest step still has a TODO. Note `POST /rooms/{id}/design`
is an SSE stream on **POST**, so the browser's `EventSource` (GET only) cannot read it: the client needs
`fetch` + a stream reader. Owner: frontend (Claude writes it, team designs).

### 5.2 CORS (fixed)

`backend/app/main.py` adds `CORSMiddleware` with origins from `FRONTEND_ORIGINS` and
`FRONTEND_ORIGIN_REGEX` (section 3). The token travels in the `Authorization` header, so
`allow_credentials` is off. Remember to set `FRONTEND_ORIGINS` on Railway (step 4.1). Owner: Ahmed (`main.py`).

### 5.3 Photos are written to local disk, and nothing serves them

`routes/photos.py` writes to `GHURFA_UPLOADS_DIR` (`room_scout.photo_path`) and stores
`url="/uploads/{room}/{photo}.jpg"` in the Room state. Two problems:
- **No route or `StaticFiles` mount serves `/uploads/*`**, so that URL is a 404 for the browser,
  locally and in production. The frontend cannot show the user's own photos back.
- Without a volume, every redeploy or restart deletes the files while the Room state still points at
  them, and render (when built) will fail to find its source photo.
The Railway volume fixes the second problem only. The real fix is object storage (R2) and a public
or signed URL in `Photo.url`. Owner: Person 2 (`photos.py`, `room_scout.py`). Changing what
`Photo.url` holds touches the Room schema contract (`docs/API.md`), so agree on it first.

### 5.4 State kept in process memory (forces 1 replica, 1 worker, no scale to zero)

| What | File | Owner | Lost on restart means |
| --- | --- | --- | --- |
| Taste sessions: palette, inspiration readings, **CLIP embeddings** (`_sessions`) | `backend/tools/taste.py` | Ahmed | `get_taste_embedding` returns None, so taste matching runs without the user's inspiration |
| Pending change waiting for the user's yes/no (`gate`) | `backend/graph/guardrails.py` | Ahmed | The confirm step forgets the proposal |
| Coordinator conversation history (`_history`) | `backend/nodes/coordinator_agent.py` | Person 4 | The assistant forgets the chat |

With 2 workers or 2 replicas, requests land on different processes that do not share this memory,
so the same user gets inconsistent answers. That is why the Dockerfile runs `--workers 1` and the
plan says 1 replica, always on. Moving these into Postgres (embeddings into a pgvector column)
removes the limit.

### 5.5 Missing `DATABASE_URL` silently falls back to SQLite in memory

`store.init_db()` only logs a warning and uses `sqlite://`. A typo in the variable name means the
site works until the next restart, then every account and room is gone. Check the logs after the
first deploy (step 2.7). Better: fail at startup when an env like `GHURFA_ENV=production` is set and
`DATABASE_URL` is not. Owner: Ahmed (`store.py`).

### 5.6 The shared demo room `room_01` is writable by every user

It is seeded with no owner, and `get_room_for_user` lets any signed-in user open it. Anyone who
runs a design or edits it changes it for everyone. Fine for a demo, worth knowing before you share
the link widely. Owner: Ahmed (`store.py`).

### 5.7 YOLO is not in the image

`ultralytics` is not in `requirements.txt` and there are no weights, so `default_detector()`
returns None and room scout says *"Detector not ready. Please mark doors and windows on the plan."*
The flow still works if users mark openings by hand. To enable it: add `ultralytics` (it pulls
`opencv`, so a larger image), bake the `.pt` into the image or volume, set `GHURFA_YOLO_WEIGHTS`.
Owner: Person 2.

### 5.8 `GHURFA_VISION_MODEL` (fixed)

`langchain-anthropic` is now in `requirements.txt`, so `GHURFA_VISION_MODEL=anthropic:claude-sonnet-5-5`
works with the same `ANTHROPIC_API_KEY`. Unset, inspiration still gets CLIP vectors but the Style DNA
has no styles or materials, so the Matching `taste` and `tone` scores are empty. To use Gemini instead,
add `langchain-google-genai` and set `google_genai:<model>`. Owner: Ahmed.

### 5.9 Stubs that are not deploy problems yet

- `/api/assist` returns fixed mock replies (`routes/assist.py`).
- Render (`nodes/render.py`, `tools/render.py`) and product-to-3D (`ml/vision/product_to_3d.py`) are
  stubs, so no renders or GLBs are produced. When they are built, they must write to object
  storage (5.3), not the container disk. TRELLIS.2 needs a GPU and should not run inside this API
  container.

### 5.10 Smaller things

- `pytest` and `httpx` are in `requirements.txt`, so they ship in the production image. Harmless,
  slightly bigger image.
- The catalog CSV is baked into the image (`COPY data/`): a catalog change needs a redeploy.
- `.env` is excluded by `.dockerignore`, so on a host all settings must come from the host's
  variables (the code's `load_dotenv` finds nothing there, which is correct).

---

## 6. What changed in the repo for deployment

| File | Change | Why |
| --- | --- | --- |
| `backend/Dockerfile` | `CMD` uses `${PORT:-8000}`, `--workers 1`, `--proxy-headers` | Hosts assign the port; one worker because of 5.4; correct client IPs and scheme behind the host's proxy |
| `backend/Dockerfile` | Downloads CLIP at build time, `HF_HOME=/app/.cache/huggingface` | Otherwise the first inspiration upload after every restart downloads ~600 MB |
| `backend/Dockerfile` | `GHURFA_UPLOADS_DIR=/app/data/uploads` + `mkdir` | A fixed path to mount the volume on |
| `docker-compose.yml` | `env_file: .env` (optional) on `api` | The API container never received `ANTHROPIC_API_KEY` locally |
| `.dockerignore` | `data/uploads`, `.snap_tmp*` | Keep local test photos and snapshot archives out of the image |
| `.env.example` | All variables, grouped, with notes | Single list for the team and the hosts |
