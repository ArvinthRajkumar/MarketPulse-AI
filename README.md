# MarketPulse AI

WhatsApp-native AI inventory assistant for Indian kirana store owners. Owners send voice or text messages in Tamil, Hindi, Telugu, Kannada, or English - the bot understands, records, and replies in the same language. No app download needed.

---

## Project Structure

```
MarketPulse AI/
├── app/
│   ├── core/
│   │   └── config.py             ← Env vars, Groq client, startup validation
│   ├── services/
│   │   ├── message_processor.py  ← Main routing brain (LLM classify + extract)
│   │   ├── message_understanding.py ← Language detection + reply-language parsing
│   │   ├── formatters.py         ← Response text in 5 languages
│   │   ├── audio_utils.py        ← Download, validate, transcribe voice notes
│   │   ├── whatsapp_utils.py     ← Send messages/buttons, HMAC verification
│   │   ├── alert_service.py      ← Low-stock alerts + loan offer buttons
│   │   └── forecast_service.py   ← Reorder suggestions (Prophet + avg-consumption fallback)
│   ├── storage/
│   │   ├── database.py           ← All PostgreSQL queries, schema, event sourcing
│   │   └── state_store.py        ← Pending clarification/confirmation state (DB-backed)
│   ├── middleware/
│   │   └── rate_limiter.py       ← Per-phone sliding-window rate limit (Postgres-backed)
│   ├── catalog/
│   │   └── item_normalizer.py    ← ~240-item product catalog, fuzzy matching
│   ├── utils/
│   │   ├── input_utils.py        ← Sanitize input/output, prompt-injection detection
│   │   └── language_utils.py     ← Script-based language heuristics
│   └── server.py                 ← FastAPI app + all HTTP endpoints
├── migrations/
│   ├── 001_fix_event_type_constraint_add_stores.sql
│   └── 002_security_hardening.sql
├── scripts/
│   ├── admin_tools.py            ← CLI: clear/show/seed/users/reset-all
│   └── demo.py                   ← Interactive terminal demo (local dev)
├── tests/                        ← unit tests + real-Postgres integration tests
├── .github/
│   ├── workflows/deploy-lambda.yml ← CI: test + audit → build → deploy
│   └── dependabot.yml            ← Weekly pip + actions updates
├── lambda_handler.py             ← AWS Lambda entry point (Mangum)
├── main.py                       ← Local dev entry point (uvicorn)
├── requirements.txt
└── .env.example
```

---

## Stack

| Layer | Choice |
|---|---|
| WhatsApp API | Meta Cloud API (`graph.facebook.com/v22.0`) |
| LLM | Groq - `qwen/qwen3.8-27b` (configurable via `GROQ_MODEL`; check accuracy with `python tests/eval/run_eval.py` before switching) |
| Speech-to-text | Sarvam AI - `saarika:v2.5` (configurable via `SARVAM_MODEL`) |
| Forecasting | Facebook Prophet (optional) → average-consumption fallback |
| Backend | FastAPI (async) + Mangum for Lambda |
| Database | Supabase PostgreSQL (ap-south-1 / Mumbai) |
| Compute | AWS Lambda (`marketpulse-ai`, Python 3.12, ap-south-1) |
| Item matching | rapidfuzz against ~240-item catalog |

---

## Quick Start (Local)

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Fill in the required values
```

**Required** (`config.py:validate_runtime_config`): `DATABASE_URL`, `GROQ_API_KEY`, `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `VERIFY_TOKEN`.

**Optional but commonly needed**: `SARVAM_API_KEY` (voice notes), `TEST_API_KEY` (enables `/test`), `ALERTS_API_KEY` (enables `/internal/low-stock-alerts`).

Get `WHATSAPP_APP_SECRET` from **Meta Developer Console → App Settings → Basic → App Secret**.

### 3. Run locally

```bash
uvicorn main:app --reload --port 8000
```

### 4. Expose webhook during development

```bash
ngrok http 8000
```

Set the webhook URL in Meta Developer Console to `https://your-ngrok-url/webhook`.

### 5. Interactive demo terminal

```bash
python scripts/demo.py
```

Type messages like a kirana owner would. Prefix with `voice:<url>` to test audio.

---

## Admin CLI

Requires `ADMIN_MODE=true` and `ADMIN_PHONE` in `.env`. All single-store commands operate only on the admin phone number.

```bash
ADMIN_MODE=true python -m scripts.admin_tools show       --phone +91XXXXXXXXXX
ADMIN_MODE=true python -m scripts.admin_tools seed       --phone +91XXXXXXXXXX
ADMIN_MODE=true python -m scripts.admin_tools clear      --phone +91XXXXXXXXXX
ADMIN_MODE=true python -m scripts.admin_tools users
ADMIN_MODE=true python -m scripts.admin_tools reset-all
```

---

## Production - AWS Lambda

### Architecture

```
WhatsApp → API Gateway → Lambda (marketpulse-ai, ap-south-1)
                                ↓
                   FastAPI via Mangum (base path /prod)
                         ↙        ↓         ↘
                  Supabase    Groq API   Sarvam API
                 (Postgres)    (LLM)      (STT)
```

- **Runtime:** Python 3.12, x86_64
- **Region:** ap-south-1 (Mumbai)
- **DB:** Supabase PostgreSQL (ap-south-1)
- **Deps strategy:** dependencies live in a Lambda Layer (`marketpulse-ai-deps`) keyed by `sha256(requirements.txt)`. App code ships as a thin ~100KB zip on every push.

### Database tables (9, all in `public` schema)

| Table | Purpose |
|---|---|
| `events` | Append-only event log - source of truth |
| `inventory_state` | Current stock per item per store (projection of events) |
| `udhaar` | Credit ledger per customer per store |
| `stores` | Store metadata (`store_id` = WhatsApp number) |
| `pending_clarifications` | In-progress item disambiguation state |
| `pending_confirmations` | Awaiting owner "Confirm" tap |
| `processed_messages` | WhatsApp `message_id` dedup log |
| `rate_limit_log` | Per-phone sliding-window rate-limit log |
| `loan_consent_clicks` | Low-stock-alert / working-capital button taps |

### CI/CD - GitHub Actions

[.github/workflows/deploy-lambda.yml](.github/workflows/deploy-lambda.yml) runs on every push to `main`, every PR targeting `main`, and `workflow_dispatch`:

1. **`test` job** - installs deps (with pip cache), starts a `postgres:16` service, runs the unit and DB integration tests under `coverage`.
2. **`security` job** (parallel, blocks deploy) - `pip-audit` scans dependencies for CVEs.
3. **`deploy` job** (push/dispatch only, after `test` and `security`) -
   - Resolves the deps Lambda Layer by `sha256(requirements.txt)`. Hits cache or publishes a new layer version.
   - Builds an app-only zip (`lambda_handler.py` + `app/`).
   - Updates function code + layer ARN, and merges GitHub secrets into the existing Lambda environment (variables set by hand on the function are kept; empty secrets never overwrite a set value).
   - Verifies deployment by sending an API Gateway `GET /health` event; fails the job unless the app returns 200.

PR runs and superseded branch runs cancel themselves via `concurrency`. Main-branch deploys never cancel.

[.github/dependabot.yml](.github/dependabot.yml) opens weekly grouped PRs for pip + GitHub Actions updates.

#### Required GitHub Secrets

| Secret | Description |
|---|---|
| `AWS_ACCESS_KEY_ID` | IAM user with Lambda update permissions |
| `AWS_SECRET_ACCESS_KEY` | IAM secret |
| `AWS_REGION` | `ap-south-1` |
| `GROQ_API_KEY` | Groq API key |
| `GROQ_MODELS` | Ordered, comma-separated Groq model fallback chain (secret or repo variable), e.g. `qwen/qwen3.8-27b,openai/gpt-oss-120b`. The deploy fails if neither this, `GROQ_MODEL`, nor the function's current env yields a model |
| `WHATSAPP_TOKEN` | Meta WhatsApp Cloud API bearer token |
| `WHATSAPP_PHONE_NUMBER_ID` | WhatsApp Business phone number ID |
| `WHATSAPP_APP_SECRET` | Meta App Secret - **required**; missing value causes all webhooks to be rejected |
| `VERIFY_TOKEN` | Webhook verification token |
| `DATABASE_URL` | PostgreSQL connection string |
| `SARVAM_API_KEY` | Sarvam AI key for voice transcription |
| `TEST_API_KEY` | API key for `/test` endpoint |
| `ALERTS_API_KEY` | API key for `/internal/low-stock-alerts` |
| `RESTOCK_LOAN_AMOUNT` | Optional, defaults to `10000` |
| `WORKING_CAPITAL_LOAN_AMOUNT` | Optional, defaults to `50000` |
| `LOAN_WAITLIST_URL` | Required only when `LOAN_FEATURE_ENABLED=true` (cold start fails without it); no placeholder fallback |

Loan prompts (low-stock loan button, post-restock working capital offer, waitlist reply) are off unless the Lambda env var `LOAN_FEATURE_ENABLED=true` is set. With it off, low-stock alerts are plain text and old loan buttons get the generic reply.

### Lambda runtime notes

- `WHATSAPP_APP_SECRET` **must** be set - the app rejects all webhooks if it's missing (no bypass path).
- Six critical env vars are validated at cold start (`config.py:validate_runtime_config`). Missing any one causes a fast `RuntimeError` before the first request is handled.
- Voice notes do not run in the webhook request. The webhook reserves the message id, re-invokes the same Lambda asynchronously (`InvocationType=Event`, see `app/services/voice_jobs.py`) and returns 200 at once; the async invocation downloads, transcribes, runs the pipeline and replies, with the full Lambda timeout instead of API Gateway's 29 s. AWS setup this needs (outside the repo):
  - execution role: `lambda:InvokeFunction` on the function's own ARN
  - function timeout: at least 60 s
  - async retries: 0 (the deploy sets this; the worker sends its own error reply)

  If the async invoke fails (for example the permission is missing) the webhook logs an error and processes the voice note inline as before. Set `VOICE_PROCESSING=inline` to force inline. Locally (uvicorn) voice is always inline.
- Text and button timeouts are sized for the API Gateway 29 s limit: Groq 6 s with 1 retry, DB pool checkout 5 s. Sarvam is capped at 12 s.
- LLM calls per message: greeting 0, unknown or query 1 (classify), stock/udhaar write 2 (classify + JSON-mode extract).
- Prophet is `import`-guarded; if the wheel isn't in the layer, forecasting falls back to average-consumption logic.

---

## API Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/webhook` | `hub.verify_token` query param vs `VERIFY_TOKEN` | Meta webhook verification handshake |
| `POST` | `/webhook` | HMAC-SHA256 (`X-Hub-Signature-256`) vs `WHATSAPP_APP_SECRET` | Receive WhatsApp messages (text, audio, interactive button) |
| `POST` | `/test` | `ENABLE_TEST_ENDPOINT=true` + `X-API-Key` vs `TEST_API_KEY` + `from_number` in `TEST_ALLOWED_NUMBERS` (disabled otherwise) | Dev/test entry - runs the full message pipeline without WhatsApp |
| `POST` | `/internal/low-stock-alerts` | `X-API-Key` vs `ALERTS_API_KEY` (endpoint disabled if unset) | Trigger a low-stock alert scan + dispatch |
| `POST` | `/internal/inventory-fragments` | `X-API-Key` vs `ALERTS_API_KEY` (endpoint disabled if unset) | Admin report of inventory rows that never matched a catalog item |
| `GET` | `/health` | None | Liveness probe + DB connectivity check |

---

## Monitoring and alarms

`scripts/setup_alarms.sh` creates the CloudWatch alarms as code (region `ap-south-1`, idempotent, safe to re-run):

```bash
./scripts/setup_alarms.sh you@example.com            # FUNCTION_NAME=... to override marketpulse-ai
```

It creates an SNS topic `marketpulse-ai-alerts` with an email subscription (click the confirmation email AWS sends), and these alarms, each over 5 minutes:

| Alarm | Fires when |
|---|---|
| `marketpulse-ai-errors` | Lambda `Errors` > 0 |
| `marketpulse-ai-duration-p95` | Lambda `Duration` p95 > 20 s |
| `marketpulse-ai-throttles` | Lambda `Throttles` > 0 |
| `marketpulse-ai-LLM_MODEL_UNAVAILABLE` | a log line contains `LLM_MODEL_UNAVAILABLE` (a Groq model is retired or was skipped: update `GROQ_MODELS`) |
| `marketpulse-ai-LLM_ALL_MODELS_FAILED` | a log line contains `LLM_ALL_MODELS_FAILED` (no model answered; owners are getting the outage reply) |
| `marketpulse-ai-WHATSAPP_SEND_BLOCKED` | a log line contains `WhatsApp send BLOCKED` (CRITICAL Meta error: billing, account lock, expired token) |

IAM permissions for whoever runs it:

```json
{
  "Effect": "Allow",
  "Action": [
    "sns:CreateTopic", "sns:Subscribe", "sns:ListSubscriptionsByTopic",
    "cloudwatch:PutMetricAlarm",
    "logs:DescribeLogGroups", "logs:CreateLogGroup", "logs:PutMetricFilter"
  ],
  "Resource": "*"
}
```

`scripts/find_llm_outage.md` has the Logs Insights queries for sizing an LLM outage after the fact.

---

## Database migrations

```bash
# 001 - Fix event_type CHECK constraint, add stores table
psql "$DATABASE_URL" -f migrations/001_fix_event_type_constraint_add_stores.sql

# 002 - Revoke anon/authenticated EXECUTE on rls_auto_enable; index FK columns
psql "$DATABASE_URL" -f migrations/002_security_hardening.sql
```

Both migrations are idempotent and safe to re-run.

---

## Testing

```bash
python -m unittest discover -s tests -t . -v
```

Run from the repo root with `-t .` so `tests/__init__.py` loads: it swaps in an offline DNS resolver, so the suite never makes network lookups.

Unit tests cover webhook routing, HMAC, greetings, message processing, language detection, formatting, rate limiting, audio validation, alerts, forecasting and the state store. `tests/test_database_integration.py` runs against a real PostgreSQL and is skipped unless `TEST_DATABASE_URL` points at a disposable database:

```bash
TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/marketpulse_test python -m unittest discover -s tests -t .
```

CI runs both with coverage tracking; the coverage threshold is non-blocking (set in `.github/workflows/deploy-lambda.yml`).

---

## Phase awareness

| Phase | Trigger | ML approach |
|---|---|---|
| **Phase 1 (current)** | 0 – 500 stores | Rules engine + Facebook Prophet |
| Phase 2 | ~500 stores | LightGBM |
| Phase 3 | ~5,000 stores | Ensemble methods |
| Phase 4 | ~50,000 stores | Neural approaches |

Do not over-engineer for Phase 2+ unless explicitly scoped.
