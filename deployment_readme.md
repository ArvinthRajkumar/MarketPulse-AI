# MarketPulse AI - Deployment Guide & Rationale

This document explains **how MarketPulse AI is deployed**, **why each piece was chosen**, and **what alternatives were considered and rejected**. It is meant for anyone who needs to understand the production setup end-to-end - or replace a piece of it later without re-discovering the trade-offs.

---

## 1. High-level architecture

```
WhatsApp user
     │  voice / text / button tap
     ▼
Meta WhatsApp Cloud API
     │  webhook POST  (HMAC-SHA256 signed)
     ▼
API Gateway (ap-south-1, base path /prod)
     │
     ▼
AWS Lambda - marketpulse-ai
     │  FastAPI app wrapped by Mangum
     │  Python 3.12, x86_64
     │  Deps via Lambda Layer (marketpulse-ai-deps)
     ├──► Supabase PostgreSQL (ap-south-1)   ← events, inventory_state, udhaar, ...
     ├──► Groq API                            ← LLM intent classify + extract
     └──► Sarvam AI                           ← Tamil-first speech-to-text
```

Everything runs in **ap-south-1 (Mumbai)** so the round-trip stays close to the kirana owners in Chennai and to the DB.

---

## 2. Compute - AWS Lambda

### What we run

- Function name: `marketpulse-ai`
- Runtime: Python 3.12, architecture x86_64
- Entry point: [lambda_handler.py](lambda_handler.py)
  ```python
  from mangum import Mangum
  from app.server import app
  handler = Mangum(app, api_gateway_base_path="/prod")
  ```
- The same FastAPI app object that runs locally under `uvicorn` is wrapped by Mangum so it can serve API Gateway events without any code branching.

### Why Lambda

| Reason | Detail |
|---|---|
| **Zero idle cost** | Phase 1 target is the first 50 stores in Chennai. Even at 1,000 messages/day per store, total invocations are well within Lambda's free tier. Paying for an always-on EC2 box would be pure waste at this stage. |
| **Scales to zero, scales out automatically** | A single owner sending a flurry of voice notes during evening peak doesn't need capacity planning. Lambda spins up concurrent executions on demand. |
| **No server to patch** | Solo founder. Every hour spent on OS patches, nginx tuning, or systemd is an hour not building product. |
| **Cheap blast radius for mistakes** | A bad deploy rolls back with `aws lambda update-function-code` pointing at the previous zip. No fleet to drain. |
| **Native fit with API Gateway** | WhatsApp expects a public HTTPS endpoint with a valid cert. API Gateway + Lambda gives us that for free, with throttling and request size limits baked in. |

### Alternatives considered

| Option | Why rejected |
|---|---|
| **EC2 (single t3.small)** | ~$15/month idle just to wait for traffic. Need to manage TLS, OS updates, supervisord, log rotation. Doesn't auto-scale during voice-note spikes. |
| **ECS Fargate** | Fargate has no scale-to-zero (minimum 1 task). Cold-start protection from Lambda is enough for our latency budget. Fargate makes sense once we have steady traffic - flagged as a Phase 2 migration trigger. |
| **AWS App Runner** | More expensive than Lambda at low traffic, still pays for idle. Buys nothing over Lambda for our request profile (short-lived HTTP). |
| **Render / Railway / Fly.io** | Operationally simple, but adds another vendor and a less mature India region story. We already need AWS for Lambda's tight integration with API Gateway, Secrets Manager (Phase 2), and CloudWatch logs. |
| **Self-hosted (DigitalOcean droplet, etc.)** | Cheapest by sticker price, most expensive by founder-hours. Hard pass at this stage. |
| **Kubernetes (EKS)** | Vastly more machinery than 50 stores justify. Would be malpractice for Phase 1. |

### Known limits we live with

- API Gateway has a hard **29-second** request timeout. Timeouts in code are sized to stay inside this (Sarvam 12 s, Groq 6 s with 1 retry, DB pool checkout 5 s). Voice notes, the only path that could approach it, already run outside the request: the webhook async-invokes the same function (see README, Lambda runtime notes). We chose a self-invoke over SQS because it needs no new infrastructure beyond one IAM permission; move to SQS when we need buffering or replay at higher volume.
- Lambda cold starts are ~600 ms with our layer. Acceptable for WhatsApp - humans wait seconds for replies anyway. Not acceptable if we ever expose a live API to a UI; revisit then.

---

## 3. Region - ap-south-1 (Mumbai)

Chosen because:
- **Users are in Chennai.** Mumbai is the lowest-latency AWS region for India.
- **Supabase is in ap-south-1.** Keeping DB and compute in the same region avoids ~30–100 ms cross-region round-trip on every query, which adds up across multiple DB calls per message.
- **Data residency.** Indian user data stays on Indian infrastructure. Avoids future headaches with DPDP Act compliance.

**Not chosen:**
- `us-east-1` - cheaper for some services, but adds ~250 ms RTT to every Supabase call. Death by a thousand cuts on a multi-call request.
- `ap-southeast-1` (Singapore) - closer than US but still worse than Mumbai for Indian users.

---

## 4. FastAPI + Mangum adapter

### Why this combination

- **FastAPI** is already used for the app. Async-native, Pydantic v2 models, type-checked request/response - same code runs in local dev (`uvicorn main:app`) and in Lambda.
- **Mangum** is the de-facto ASGI-to-Lambda adapter. ~200 LOC of glue around API Gateway event translation. The `api_gateway_base_path="/prod"` strips the stage prefix so app routes (`/webhook`, `/health`, etc.) match.

### Alternatives considered

| Option | Why rejected |
|---|---|
| **AWS Lambda Web Adapter** | Run the app as a normal HTTP server inside Lambda. Works, but adds a sidecar process and another moving piece. Mangum is simpler for an ASGI app. |
| **Native handler (no framework)** | We'd lose Pydantic validation, dependency injection, OpenAPI docs, and the ability to run identically under `uvicorn`. The framework is paying for itself. |
| **Chalice / Zappa** | Both are AWS-Lambda-first frameworks. Switching costs the FastAPI ecosystem and ties us harder to Lambda. We deliberately want the option to lift-and-shift to Fargate later - keeping vanilla FastAPI keeps that door open. |
| **Flask + Lambda** | Sync-only by default. Async Groq + httpx calls would have to be wrapped in a worker pool. FastAPI is strictly better for this workload. |

---

## 5. Dependencies - Lambda Layer strategy

### What it does

Dependencies live in a separate Lambda Layer named `marketpulse-ai-deps`. The CI workflow:

1. Computes `sha256(requirements.txt)` and takes the first 12 hex chars as the cache key.
2. Looks for an existing layer version whose description matches that hash.
3. If found → reuses the existing layer ARN.
4. If not → builds a fresh layer (`pip install -t layer/python --platform manylinux2014_x86_64 --only-binary=:all:`), zips it, publishes a new layer version with the hash as its description.
5. The app-only zip (`lambda_handler.py` + `app/`) is built and shipped on every push.
6. `update-function-configuration --layers <ARN>` attaches the resolved layer.

### Why split deps into a layer

- **App-only zip is ~100 KB.** A full bundle (app + deps) is ~20+ MB. Uploading 20 MB on every code change is slow and burns CI minutes.
- **Layer rarely changes.** Most pushes touch `app/` only. `requirements.txt` changes maybe once a month. Without the layer, every push re-uploads the same 20 MB of pinned wheels.
- **Layer is content-addressed by hash.** No accidental reuse of stale deps - change `requirements.txt`, get a new layer automatically. No manual layer version bumping.
- **50 MB Lambda direct-upload limit.** A bundled zip with Prophet (if/when added) blows past this. Layers + S3 are the standard escape hatch.

### Alternatives considered

| Option | Why rejected |
|---|---|
| **Single bundled zip every deploy** | Slow, wasteful, and quickly bumps against the 50 MB direct-upload limit when we add Prophet/numpy. |
| **Container image deploy** | Up to 10 GB image size and works fine, but you trade fast `update-function-code` for ECR push + image scan + Lambda image cold-start (slower than zip cold-start). Worth it once the dependency tree is too big for layers - not yet. |
| **Pin deps inside the layer manually** | Removed the hash-keyed automation. Inevitably leads to "wait, why does prod have an older `httpx` than `requirements.txt` says?" drift. |
| **No layer, ship deps inside the function** | Same problem as bundled zip, just less obvious. |

### Critical pip flags we pass

```bash
pip install -r requirements.txt -t layer/python \
  --platform manylinux2014_x86_64 \
  --implementation cp \
  --python-version 3.12 \
  --only-binary=:all:
```

- `--platform manylinux2014_x86_64` - Lambda runs on Amazon Linux 2 (x86_64). Without this, CI (Ubuntu) might pull source distributions that fail at runtime, or pull macOS wheels if a dev runs the same script.
- `--only-binary=:all:` - refuse to compile from source. Catches missing wheels in CI rather than at runtime.
- The build also runs `test -d layer/python/mangum` as a sanity check before publishing. Cheap and stops a broken layer from going live.

---

## 6. CI/CD - GitHub Actions

[.github/workflows/deploy-lambda.yml](.github/workflows/deploy-lambda.yml) runs on `push` to `main`, `pull_request` targeting `main`, and `workflow_dispatch`.

### Jobs

| Job | Runs on | Purpose |
|---|---|---|
| `test` | every push + PR | Installs pinned deps (pip cache by `requirements.txt`), runs all unit tests under `coverage`. **Blocks deploy on failure.** |
| `security` | every push + PR | `pip-audit --strict` against `requirements.txt`. **`continue-on-error: true`** - surfaces CVEs without blocking releases (a strict block here would freeze deploys every time upstream publishes an advisory). |
| `deploy` | `push` to main + `workflow_dispatch` only | Resolves the deps layer (cache or publish), builds app-only zip, updates code + env + layer, runs a smoke invoke. |

### Why GitHub Actions

- Repo is already on GitHub. Zero extra signup, zero extra billing.
- Free for public repos and generous for private (2,000 min/month). Phase 1 burn rate is well under that.
- First-class AWS integration via `aws-actions/configure-aws-credentials`.

### Alternatives considered

| Option | Why rejected |
|---|---|
| **AWS CodePipeline / CodeBuild** | More AWS-native, but the developer experience is materially worse than GitHub Actions. PR-driven workflow lives where the code lives. |
| **CircleCI / Buildkite** | Another vendor, another bill. No feature we need that Actions can't do. |
| **Manual `aws lambda update-function-code` from a laptop** | Worked for the very first deploy. Doesn't work the moment a second person is involved or a test needs to be the gate. Also no audit trail. |
| **Serverless Framework / SAM** | Both are reasonable. SAM in particular generates CloudFormation, which gives you reproducible infra. We chose to keep the deploy as plain `aws` CLI calls because the surface area is tiny (one function, one layer, one API Gateway) and CloudFormation drift becomes its own problem. If we add more Lambdas, revisit SAM/Terraform. |

### Concurrency rules

```yaml
concurrency:
  group: ${{ github.workflow }}-${{ github.ref == 'refs/heads/main' && github.sha || github.ref }}
  cancel-in-progress: ${{ github.ref != 'refs/heads/main' }}
```

- On feature branches / PRs: pushing a new commit **cancels** the in-progress run. Saves minutes.
- On `main`: each commit gets its own concurrency group keyed by SHA. **Deploys are never cancelled mid-flight** - cancelling a deploy halfway can leave Lambda code and config out of sync. Worth the extra minutes.

### Why deploy on every push to main

Phase 1, solo founder. Continuous deployment with tests as the gate is fine and removes a class of "we forgot to ship" failures. When the team grows or there are customers who depend on stability windows, swap this for a tag-based or environment-based deploy.

---

## 7. Secrets management

All secrets live in **GitHub Actions secrets** and are injected into Lambda's environment block on each deploy.

### Required secrets

(See [README.md](README.md#required-github-secrets) for the full table.) Six are required for cold-start; missing any one causes `validate_runtime_config()` to raise `RuntimeError` before serving a single request.

### Why GitHub Secrets + Lambda env vars (for now)

- **Zero new vendor.** Already needed GitHub for the repo.
- **Encrypted at rest in both places.** GitHub Actions secrets and Lambda env vars are both KMS-encrypted.
- **One source of truth.** Every deploy rewrites the Lambda env block from the workflow, so secrets can't drift between what the repo expects and what's actually configured.

### Why **not** AWS Secrets Manager yet

- Phase 1 has ~12 secrets, all of which are needed at cold-start. Pulling them from Secrets Manager on every cold-start costs an extra ~100–300 ms and an API call per cold-start.
- Secrets Manager is the right answer once we have **per-store secrets** (e.g., per-tenant WhatsApp tokens) or need **rotation without redeploy**. Flagged as a Phase 2 migration when the first stores onboard.

### Why **not** SSM Parameter Store

- Same trade-off as Secrets Manager but cheaper. We'd still pay a cold-start latency cost we don't currently need to pay. Will likely be the choice over Secrets Manager when we do migrate, since rotation isn't yet a strict requirement.

### Environment variable injection - implementation detail

Env vars are pushed to Lambda via `aws lambda update-function-configuration --environment`. The workflow builds the JSON with `jq -n --arg KEY "$VAL"` rather than string-interpolating into a JSON literal. This avoids a real class of bugs where a secret containing a `"`, `\`, or comma would corrupt the payload and silently break the deploy.

---

## 8. Database - Supabase PostgreSQL

### Why Supabase

| Reason | Detail |
|---|---|
| **Managed Postgres in ap-south-1** | Same region as Lambda. No cross-region latency. |
| **Generous free tier** | 500 MB DB + 2 GB bandwidth covers Phase 1 easily. |
| **Standard `postgresql://` connection string** | The app uses `psycopg[binary]` directly - there is no Supabase SDK lock-in. We could swap to RDS, Neon, or self-hosted Postgres with only a DSN change. |
| **Connection pooler included** | Lambda fan-out can easily overwhelm a raw Postgres `max_connections` of 100. Supabase's pgBouncer (transaction mode) handles this. |
| **Built-in dashboard** | Useful for hand-inspecting `events` rows during incidents without spinning up a SQL client. |

### Alternatives considered

| Option | Why rejected |
|---|---|
| **AWS RDS Postgres** | More expensive at idle (~$15/month for a t4g.micro). Worth it at scale, overkill at 50 stores. |
| **Aurora Serverless v2** | Auto-pause cold-start is too slow for our use case (multi-second). |
| **DynamoDB** | Wrong tool. We need joins (`udhaar` × `stores`), event-sourcing range queries, and ad-hoc admin queries. Forcing those into DynamoDB is masochism. |
| **Neon / PlanetScale** | Both fine. Supabase wins on India region + included dashboard. |
| **Self-hosted Postgres on the EC2 we're not running** | Hard pass - see compute section. |

### Schema migration story

Migrations are plain SQL files in [migrations/](migrations/), applied with `psql "$DATABASE_URL" -f`. Both existing migrations are idempotent. **No** Alembic, **no** Prisma, **no** Liquibase - at 2 migrations and a single contributor, raw SQL is clearer and there is nothing to learn. Revisit when migration count grows or when a second engineer joins.

---

## 9. WhatsApp side - Meta Cloud API (not a third-party BSP)

### Why Meta Cloud API directly

- **Free** for the first 1,000 conversations/month - Phase 1 sits comfortably inside this.
- **No middleman.** Going through a BSP (Gupshup, Twilio, AiSensy, etc.) adds 30–50% per message and another set of API quirks to learn.
- **Webhook signing with HMAC-SHA256.** Lets us authenticate requests cryptographically using `WHATSAPP_APP_SECRET` rather than IP allow-lists. Implemented in `whatsapp_utils.py`.

### Why **not** Gupshup (despite the original plan listing it)

Gupshup was in the original tech stack plan, but the implementation went directly to Meta Cloud API once we confirmed the free-tier ceiling was high enough for Phase 1. If we hit the conversation cap or need template-message workflows at scale, Gupshup / AiSensy become attractive again.

---

## 10. Observability

### What we have today

- **CloudWatch Logs** - every Lambda invocation logs structured JSON with `store_id`, `request_id`, intent, and timing. Free-tier retention is 5 days by default; long-term archival not yet enabled.
- **`/health` endpoint** - liveness + DB connectivity check. Used by manual checks; not yet wired to an external uptime monitor.

### What we deliberately don't have yet

| Thing | Why not yet |
|---|---|
| **Sentry / error tracking** | CloudWatch logs are searchable enough at Phase 1 volume. Adding Sentry adds a vendor and a startup-time import. Reconsider once we have customers complaining about errors we missed. |
| **Datadog / New Relic** | Massively overpriced for our stage. CloudWatch metrics are free and adequate. |
| **Dashboards** | Premature. We have ~0 dashboards we'd actually look at daily. |
| **PagerDuty** | No on-call rotation - solo founder, phone notifications from CloudWatch alarms is enough. |

When dashboards do become worth building, the first one is **"messages-per-minute by intent + p95 end-to-end latency"** - the single most useful business + tech health signal at this stage.

---

## 11. Dependency hygiene - Dependabot

[.github/dependabot.yml](.github/dependabot.yml) opens **weekly grouped PRs** for:

- `pip` updates against `requirements.txt`
- `github-actions` updates against workflow files

Grouped PRs (not one PR per package) keep review overhead manageable. Combined with the `security` job's `pip-audit` run on every push, this gives reasonable coverage without manual chasing of CVEs.

**Not used:** Snyk, Renovate - both more configurable but Dependabot is built into GitHub and adequate.

---

## 12. Rollback story

If a deploy goes bad:

```bash
# List recent versions
aws lambda list-versions-by-function --function-name marketpulse-ai

# Re-point the function to the previous code zip
aws lambda update-function-code \
  --function-name marketpulse-ai \
  --s3-bucket <previous-build-artifact-bucket> \
  --s3-key <previous-build-key>
```

In practice, the fastest rollback is to **revert the offending commit on `main`** and let the workflow redeploy. End-to-end is ~3 minutes.

**Not implemented (deliberately):**
- **Blue/green or canary via Lambda aliases + weighted routing.** Phase 1 traffic is low enough that a 30-second bad-deploy window during peak hours affects a handful of users at most. Will add aliases + `CodeDeploy` shifting when traffic justifies it.
- **Automatic rollback on alarm.** Same reasoning - not enough alarms yet to make this safe.

---

## 13. Cost snapshot (Phase 1, ~50 stores)

| Service | Expected monthly cost |
|---|---|
| AWS Lambda | $0 (well within free tier) |
| API Gateway | $0–$1 (1M REST API calls = $3.50; we're at ~3% of that) |
| CloudWatch Logs | $0–$2 |
| Supabase | $0 (free tier) |
| Groq API | usage-based; ~$5–15 at projected volume |
| Sarvam AI | usage-based; ~$2–10 |
| Meta WhatsApp Cloud API | $0 inside free conversation tier |
| GitHub Actions | $0 (under free minutes) |
| **Total** | **~$10–30 / month** |

This is the **whole point** of the chosen stack. Phase 1 has to be near-zero-cost to validate the product without burning runway.

---

## 14. What would change at Phase 2 (~500 stores)

| Concern | Phase 1 choice | Phase 2 likely change |
|---|---|---|
| Compute | Lambda | Still Lambda for webhook path; add Fargate or a Lambda worker for background jobs (Prophet retraining, low-stock alert sweeps). |
| Secrets | GitHub Actions → Lambda env | Move to SSM Parameter Store; per-tenant secrets become possible. |
| DB | Supabase free | Supabase Pro tier, enable point-in-time restore. |
| Observability | CloudWatch only | Add Sentry + a single Grafana board (latency + intent breakdown). |
| ML | Prophet | LightGBM. Already flagged in [README.md](README.md). |
| Forecast compute | Inline in request path | Async - background Lambda triggered by SQS, results cached. |
| Rollback | Manual revert | Lambda aliases + weighted canary on the hot endpoint. |

Each of these is **deferred deliberately, not forgotten**. The current setup is built to support all of them without a rewrite.

---

## 15. TL;DR

> Lambda + API Gateway + Mangum + Supabase + GitHub Actions, all in ap-south-1, with deps split into a hash-keyed Lambda Layer so app-only deploys are ~100 KB and ~30 seconds. Every choice optimises for **low idle cost, fast iteration, and a clean exit path** to bigger infrastructure when traffic justifies it.

If a future contributor disagrees with any of the choices above, the right move is to re-read the **"Alternatives considered"** column for that section - the trade-offs were explicit, not accidental.
