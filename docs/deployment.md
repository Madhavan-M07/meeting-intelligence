# Deployment (free)

The app runs on free tiers: the backend and the frontend on [Render](https://render.com), Postgres with
pgvector on [Neon](https://neon.com), answers from the Gemini free tier. Both services are declared in
[`render.yaml`](../render.yaml).

**Live:** frontend https://meeting-intelligence-web-zx2m.onrender.com · backend
https://meeting-intelligence-api-c15g.onrender.com (`/docs` for the API, `/health/ready` for the database check).

| Part | Where | Free-tier limits that matter |
|---|---|---|
| Backend (FastAPI, Docker) | Render web service, `free` plan | 512 MB RAM, 0.1 CPU; sleeps after 15 min without requests, the next request waits about a minute |
| Frontend (static build) | Render static site | none that matter here |
| Postgres + pgvector | Neon free plan | small storage (enough for many meetings); compute scales to zero when idle |
| Language model | Gemini API free tier | per-minute and per-day request limits; no local model in the cloud, so answers fail with 503 once the quota is used up |

Measured: the backend uses ~140 MB idle and ~330 MB while indexing a meeting. Voice upload needs Gemini:
the local Whisper fallback (ADR 0011) would load another model and exceed 512 MB.

## Steps

1. **Code on GitHub.** Push this repository to GitHub (a private repository works).
2. **Database.** Create a Neon project in **AWS US East 2 (Ohio)**, the region of the backend in
   `render.yaml`. Copy its connection string, then change it for the app:
   - use the **direct** connection (host without `-pooler`): the pooled one breaks asyncpg's prepared statements;
   - `postgresql://` → `postgresql+asyncpg://`;
   - replace the query string (`?sslmode=require&channel_binding=require`) with `?ssl=require`.

   Result: `postgresql+asyncpg://USER:PASSWORD@ep-xxx.REGION.aws.neon.tech/neondb?ssl=require`.
   The tables (and the `vector` extension) are created by the migrations when the backend starts.
3. **Render.** New → Blueprint → pick the repository. Render reads `render.yaml` and asks for
   `DATABASE_URL` (step 2) and `GEMINI_API_KEY` (free key from [Google AI Studio](https://aistudio.google.com/apikey)).
4. **Check the two URLs.** If Render gave a service a different name than in `render.yaml`, update
   `CORS_ORIGINS` (backend) and `VITE_API_BASE_URL` (frontend) and deploy again.
5. **Try it.** Open `https://<api>/health/ready` (`"db": "ok"`), then the site; upload a file from
   `data/sample-transcripts/`.

## How it starts

The backend image runs `alembic upgrade head`, then serves on the `PORT` the host sets. Migrating at
startup is fine for one instance; with several instances, run the migration as a separate release step.
The frontend is built with `VITE_API_BASE_URL` pointing at the backend; without it (local development)
it calls the same origin, which Vite proxies.
