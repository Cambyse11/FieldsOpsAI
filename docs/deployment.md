# Deployment & Operations

> Status: **Phases 7–8.** The Docker Compose stack below was built and run locally (Docker
> 29.9, 8 CPUs, 8 GB for the VM). No cloud deployment has been made. The production
> guidance is a checklist for whoever deploys it, not a description of a running system.
> Phase 8 checked the README path from a fresh clone: `docker compose --profile demo up`
> on an empty volume migrated, seeded and served the app in about 2 minutes, with the
> models overlay and without Debian updates because of the local proxy.

## 1. Topology

```mermaid
flowchart LR
    U[Browser] -- HTTPS --> E[Edge proxy<br/>TLS, sets X-Forwarded-For<br/>not provided]
    E -- HTTP --> F[frontend<br/>Next.js standalone :3000]
    F -- /api/* proxy --> B[backend<br/>FastAPI / uvicorn :8000]
    B --> D[(db<br/>PostgreSQL 18 + pgvector)]
    M[migrate<br/>one-shot] --> D
    S[seed<br/>one-shot, demo profile] --> D
```

- **frontend** is the only service a browser talks to. It serves the pages and proxies
  `/api/*` to the backend, so cookies stay first-party and CORS stays closed (ADR-0009).
- **backend** and **db** do not need to be reachable from outside. Compose publishes their
  ports on `127.0.0.1` only, for local debugging; do not publish them in production.
- **migrate** runs `alembic upgrade head` and exits. The backend starts only once it has
  succeeded.
- **seed** loads the synthetic dataset (seed 42) when the database is empty. It runs
  only with the `demo` profile, and it refuses to run with `ENVIRONMENT=production`.
- The **edge proxy** (TLS termination) is not part of the repository: Caddy, nginx, a
  cloud load balancer, or none for local use.

## 2. Running the stack

```bash
cp .env.example .env     # set POSTGRES_PASSWORD, JWT_SECRET, SEED_USER_PASSWORD
docker compose --profile demo up -d --build   # → http://localhost:3000
docker compose ps                             # migrate and seed: "exited (0)"
docker compose logs -f backend
docker compose down                           # add -v to delete the database volume
```

Without `--profile demo` the database is migrated but empty: there is no user to sign in
with. Creating the first administrator by hand is not scripted yet.

`.env` is read by the backend containers (`env_file`). Compose overrides:

| Variable | Value in the containers | Why |
|---|---|---|
| `DATABASE_URL` | `…@db:5432/…`, built from `POSTGRES_*` | The container reaches the `db` service, not `127.0.0.1` |
| `EMBEDDING_MODEL_PATH`, `RERANKER_MODEL_PATH` | empty | Host folders do not exist in the container; models download into the `model-cache` volume |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` (overridable) | See section 4 |

Compose-only variables: `FRONTEND_PORT` (default 3000), `BACKEND_PORT` (8000),
`POSTGRES_PORT` (5432), `OS_SECURITY_UPDATES` (true), `MODELS_DIR`
(`./.cache/models`).

### Filtered networks

On networks that inspect TLS (corporate proxies), the containers may fail to download
the models (Hugging Face CDN) or the Debian updates applied at build time.

Each model is a folder with its ONNX file, `config.json` and the tokenizer files:

- `bge-small-en-v1.5`: FastEmbed's ONNX export of `BAAI/bge-small-en-v1.5`, with
  `model_optimized.onnx`;
- `ms-marco-MiniLM-L-6-v2`: the `Xenova/ms-marco-MiniLM-L-6-v2` repository, with
  `onnx/model.onnx`.

Place both folders in `.cache/models/` or in the folder that `MODELS_DIR` points to. You
can download them from a network that allows it, or copy the snapshot folders from a
FastEmbed cache filled by an earlier run. For runs outside Docker, set
`EMBEDDING_MODEL_PATH` and `RERANKER_MODEL_PATH` to those folders.

```bash
# use the model folders from the host
docker compose -f docker-compose.yml -f docker-compose.models.yml --profile demo up -d --build
# build without Debian updates (image scans then report the base image's open CVEs)
OS_SECURITY_UPDATES=false docker compose build
```

## 3. Images

| | backend | frontend |
|---|---|---|
| Base | `python:3.14.10-slim-trixie` | `node:24.22.1-trixie-slim` |
| Build | `uv sync --locked --no-dev` (lockfile only) | `npm ci --ignore-scripts`, `next build` (standalone output) |
| Removed from the runtime image | pip | npm, npx, corepack, yarn |
| User | `app` (system user) | `node` |
| Size (local build) | 839 MB (ONNX Runtime, model clients) | 393 MB |

Both containers run with a read-only root filesystem (`tmpfs` for `/tmp` and the Next.js
cache), `no-new-privileges` and all Linux capabilities dropped. The backend listens with
`--no-server-header` and a 65 s keep-alive (longer than the Next.js proxy's idle
connections: shorter values caused `ECONNRESET` under load).

`BACKEND_URL` is a **build** argument of the frontend image: the `/api` rewrite is
compiled into the standalone server.

## 4. Production checklist

Configuration:

- [ ] `ENVIRONMENT=production`. The backend then refuses a placeholder or short
      `JWT_SECRET`, logs JSON and hides `/api/docs` and the OpenAPI schema.
- [ ] `JWT_SECRET`: random, ≥ 32 characters (`python -c "import secrets;
      print(secrets.token_urlsafe(48))"`), stored in a secret manager, not in a file
      in the image.
- [ ] Strong `POSTGRES_PASSWORD`. The application role should not be a superuser: the
      Compose `db` service uses the image's superuser for simplicity.
- [ ] HTTPS at the edge. Cookies are `Secure` (`COOKIE_SECURE` defaults to true), and
      browsers only accept them over plain HTTP on `localhost`.
- [ ] Client addresses. The Next.js proxy forwards the client's `X-Forwarded-For` as
      received and does not add one. Behind an edge proxy that sets it, set
      `FORWARDED_ALLOW_IPS` to the frontend's address so the per-IP login limit sees real
      clients. Without an edge proxy, leave the default: everyone then shares the
      frontend's address for that limit. The per-account limit still applies, and
      trusting a client-supplied header would let anyone bypass the per-IP limit.
- [ ] Do not publish the `backend` and `db` ports.
- [ ] `OTEL_CAPTURE_CONTENT=false` (the default) once real data is involved.
- [ ] LLM provider: key in a secret store, the `LLM_*PRICE*` variables set for cost
      estimates, and a provider-side spending limit.
- [ ] No `demo` profile: the synthetic users have a shared password.

Constraints:

- **One backend instance.** Rate limits are in memory, and so is the run manager that
  streams and resumes agent runs. Agent state is checkpointed in PostgreSQL, but several
  replicas would need a shared limiter and run routing (future work).
- **Model files.** The first search or seed downloads about 150 MB into `model-cache`.
  Pre-load the volume, or mount the models (`docker-compose.models.yml`), to start
  offline.

## 5. Operations

| Need | How |
|---|---|
| Liveness / readiness | `GET /api/v1/health/live` (process), `GET /api/v1/health/ready` (database). Both images have a `HEALTHCHECK` |
| Migrations | Automatic on `up` (the `migrate` service). Roll back with `docker compose run --rm migrate alembic downgrade -1` |
| Backups | `docker compose exec db pg_dump -U fieldops -Fc fieldops > fieldops.dump`. Not automated |
| Logs | stdout (JSON in production). Traces: OTLP / Langfuse, see ADR-0008 |
| Run metrics | `/observability` in the UI, `GET /api/v1/observability/metrics` |
| Reload the demo data | `docker compose run --rm seed python -m fieldops.synthetic.seed --reset` |

## 6. Load test

`loadtest/api-load.js` ([k6](https://grafana.com/docs/k6/)). It goes through the frontend
proxy, as a browser does. Three seeded users sign in once. Then two scenarios run:

- **reads**: ramps to 20 virtual users over 2 min 50 s. Each iteration requests five
  endpoints in parallel: equipment list, incident list, equipment detail, telemetry and
  interventions. A share of iterations (`SEARCH_SHARE`) also runs a document search
  (hybrid + rerank). Each user then waits 1 to 2 s.
- **agent**: `AGENT_PER_MIN` (default 6) agent runs per minute with the fake LLM, under
  the per-user run limit.

Thresholds: errors < 1 %, p95 under 500 ms for reads, 3 s for search and 15 s for an agent
run.

```bash
docker compose --profile demo up -d --build
export LOAD_USER_PASSWORD=...   # the SEED_USER_PASSWORD of the stack
docker run --rm --network fieldops_default -e LOAD_USER_PASSWORD \
  -v "$PWD/loadtest:/scripts:ro" grafana/k6:2.4.0 run /scripts/api-load.js
```

### Results (2026-12-04, laptop)

Setup:

- Every service and k6 ran on one laptop: 8 CPUs, Docker VM with 8 GB.
- Fake LLM; `bge-small-en-v1.5` embedder and `ms-marco-MiniLM-L-6-v2` reranker on CPU.
- Demo dataset (64 equipment, 32 documents).

p95 latencies:

| # | Setup | Search share | Req/s | Errors | Reads p95 | Search p95 | Agent run p95 |
|---|---|---|---|---|---|---|---|
| 1 | Reads only (no search, no agent) | 0 | 45.6 | 0 | **151 ms** | – | – |
| 2 | Initial: ONNX on every core, unbounded concurrency | 25 % | 27.4 | 0.02 % | 1.64 s | 4.66 s | 12.7 s |
| 3 | + 65 s keep-alive, ≤ 2 concurrent inferences | 25 % | 22.4 | 0 | 1.11 s | 11.8 s | 19.2 s |
| 4 | + 2 ONNX threads per model, ≤ 3 concurrent | 25 % | 23.5 | 0 | 520 ms | 11.4 s | 11.0 s |
| 5 | Same as 4 | 10 % | 37.5 | 0 | 533 ms | 3.10 s | 4.6 s |

What this shows:

- **The bottleneck is CPU inference**, not the database or the API. Reads alone stay
  around 150 ms at 45 req/s. As soon as searches run, every request slows down, because
  each ONNX inference uses every core.
- **Run 2 had the only errors:** one `ECONNRESET` between the Next.js proxy and uvicorn,
  a keep-alive race. The 65 s keep-alive removed it (0 errors in runs 3 to 5).
- **Bounding inference protects the other requests.** With threads per model and the
  concurrency bound (run 4), read p95 fell from 1.64 s to 520 ms. Searches then queue
  instead of competing for the CPU.
- **Search capacity** on this laptop is about **0.7 searches/s** at a 3 s p95 (run 5). At
  25 % of iterations the offered rate exceeds it, and search latency grows with the queue
  (runs 3 and 4).
- **Thresholds.** No mixed run met both the read and the search thresholds. They are kept
  as targets, not lowered to pass.

Not measured:

- **A real LLM provider.** Agent runs here use the fake provider, so their latency is
  dominated by retrieval. With a real model, provider latency and rate limits would
  dominate.
- **Separate machines and longer runs.** k6, Next.js, the API and PostgreSQL shared the
  same 8 CPUs, and each run was 3 minutes.

Configuration: `INFERENCE_THREADS` (empty = every core) and `INFERENCE_CONCURRENCY`
(default 2) set the ONNX threads per model and the number of concurrent model calls.
Run 4 used `INFERENCE_THREADS=2` and `INFERENCE_CONCURRENCY=3` on 8 CPUs. The defaults
are kept because the best values depend on the core count.

Ways to add capacity, none of them implemented:

- a reranker on a GPU or a hosted reranking API;
- reranking fewer candidates (30 now);
- caching query embeddings;
- moving inference to a separate worker that can scale on its own.
