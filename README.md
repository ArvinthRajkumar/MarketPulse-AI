# MarketPulse AI

WhatsApp-native AI inventory assistant for Indian kirana store owners. Owners send voice or text messages in Tamil, Hindi, Telugu, Kannada, or English — the bot understands, records, and replies in the same language. No app download needed.

---

## Project Structure

```
MarketPulse AI/
├── app/
│   ├── core/
│   │   ├── config.py             ← Env vars, Groq client, startup validation
│   │   └── prompts.py            ← LLM system prompts (classify + extract)
│   ├── services/
│   │   ├── message_processor.py  ← Main routing brain
│   │   ├── message_understanding.py ← Language detection + reply-language parsing
│   │   ├── formatters.py         ← Response text in 5 languages
│   │   ├── audio_utils.py        ← Download, validate, transcribe voice notes
│   │   ├── whatsapp_utils.py     ← Send messages/buttons, HMAC verification
│   │   ├── alert_service.py      ← Low-stock alerts + loan offer buttons
│   │   └── forecast_service.py   ← Reorder suggestions (avg consumption / Prophet)
│   ├── storage/
│   │   ├── database.py           ← All PostgreSQL queries, schema, event sourcing
│   │   └── state_store.py        ← Pending clarification/confirmation state
│   ├── middleware/
│   │   └── rate_limiter.py       ← Per-phone sliding-window rate limit
│   ├── catalog/
│   │   └── item_normalizer.py    ← 644-item product catalog, fuzzy matching
│   └── utils/
│       ├── input_utils.py        ← Sanitize input/output, prompt-injection detection
│       └── language_utils.py     ← Script-based language heuristics
├── migrations/
│   └── 001_fix_event_type_constraint_add_stores.sql
├── scripts/
│   ├── admin_tools.py            ← CLI: clear/show/seed/users/reset-all
│   └── demo.py                   ← Interactive terminal demo (local dev)
├── tests/                        ← 80 unit tests
├── .github/workflows/
│   └── deploy-lambda.yml         ← CI: test → build → deploy to Lambda
├── lambda_handler.py             ← AWS Lambda entry point (Mangum)
├── main.py                       ← Local dev entry point (uvicorn)
├── requirements.txt
├── .env.example
└── CLAUDE.md                     ← Claude Code project context
```

---

## Quick Start (Local)

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Fill in all required values
```

Required vars: `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `DATABASE_URL`, `GROQ_API_KEY`, `SARVAM_API_KEY`.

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

Type messages like a kirana owner. Prefix with `voice:<url>` to test audio.

---

## Admin CLI

Requires `ADMIN_MODE=true` and `ADMIN_PHONE` in `.env`. All commands operate only on the admin phone number.

```bash
ADMIN_MODE=true python scripts/admin_tools.py show   --phone +91XXXXXXXXXX
ADMIN_MODE=true python scripts/admin_tools.py seed   --phone +91XXXXXXXXXX
ADMIN_MODE=true python scripts/admin_tools.py clear  --phone +91XXXXXXXXXX
ADMIN_MODE=true python scripts/admin_tools.py users
ADMIN_MODE=true python scripts/admin_tools.py reset-all
```

---

## Production — AWS Lambda

### Architecture

```
WhatsApp → API Gateway (tszmhnhy8l) → Lambda (marketpulse-ai, ap-south-1)
                                           ↓
                              FastAPI via Mangum (strips /prod)
                                    ↙        ↘         ↘
                            Supabase      Groq API   Sarvam API
                           (PostgreSQL)    (LLM)      (STT)
```

- **Runtime:** Python 3.12, 1024 MB RAM, 29 s timeout
- **Region:** ap-south-1 (Mumbai)
- **DB:** Supabase PostgreSQL (ap-south-1)

### Database tables

| Table | Purpose |
|---|---|
| `events` | Append-only event log — source of truth |
| `inventory_state` | Current stock per item per store |
| `udhaar` | Credit ledger per customer per store |
| `stores` | Store metadata (store_id = whatsapp number) |
| `pending_clarifications` | In-progress item disambiguation |
| `pending_confirmations` | Awaiting owner confirmation tap |
| `processed_messages` | Deduplication log |
| `rate_limit_log` | Sliding-window rate limit log |
| `loan_consent_clicks` | Loan offer button tap log |

### CI/CD — GitHub Actions

Every push to `main` runs `.github/workflows/deploy-lambda.yml`:

1. **Test** — installs deps, runs all 80 unit tests
2. **Deploy** — builds `manylinux2014_x86_64` zip, uploads to Lambda, syncs env vars from secrets

#### Required GitHub Secrets

| Secret | Description |
|---|---|
| `AWS_ACCESS_KEY_ID` | IAM user with Lambda update permissions |
| `AWS_SECRET_ACCESS_KEY` | IAM secret |
| `AWS_REGION` | `ap-south-1` |
| `GROQ_API_KEY` | Groq API key |
| `WHATSAPP_TOKEN` | Meta WhatsApp Cloud API bearer token |
| `WHATSAPP_PHONE_NUMBER_ID` | WhatsApp Business phone number ID |
| `WHATSAPP_APP_SECRET` | Meta App Secret — **required**, missing value causes all webhooks to be rejected |
| `VERIFY_TOKEN` | Webhook verification token |
| `DATABASE_URL` | PostgreSQL connection string |
| `SARVAM_API_KEY` | Sarvam AI key for voice transcription |
| `TEST_API_KEY` | API key for `/test` endpoint |
| `ALERTS_API_KEY` | API key for `/internal/low-stock-alerts` |

### Manual deploy (without CI)

```bash
mkdir -p build
pip install -r requirements.txt -t build \
  --platform manylinux2014_x86_64 \
  --implementation cp --python-version 3.12 \
  --only-binary=:all:
cp lambda_handler.py build/
cp -r app build/
cd build && zip -r ../deploy.zip . -x '__pycache__/*' '*.pyc'
aws lambda update-function-code \
  --function-name marketpulse-ai \
  --zip-file fileb://deploy.zip \
  --region ap-south-1
```

### Lambda notes

- `WHATSAPP_APP_SECRET` **must** be set — the app rejects all webhooks if it's missing (no bypass path).
- All six critical env vars are validated at cold start (`validate_runtime_config()`). Missing any one causes a fast `RuntimeError` before the first request is handled.
- Sarvam transcription timeout is capped at 25 s to stay within the API Gateway 29 s hard limit.
- Voice transcription + two Groq calls can approach the 29 s limit under slow network conditions. If voice traffic grows, move processing to a background queue.
- Prophet forecasting is excluded from the Lambda package (too large). Falls back to average-consumption reorder estimates.

---

## API Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/webhook` | Verify token | Meta webhook verification |
| `POST` | `/webhook` | HMAC-SHA256 signature | Receive WhatsApp messages |
| `POST` | `/test` | `X-API-Key` | Dev/test endpoint |
| `POST` | `/internal/low-stock-alerts` | `X-API-Key` | Trigger low-stock alert scan |
| `GET` | `/health` | None | Health check |

---

## Testing

```bash
python -m unittest discover -s tests -v
```

80 tests covering: webhook routing, HMAC verification, message processing, language detection, formatting, rate limiting, audio validation, alert flows, forecast service, state store.
