# MarketPulse AI

WhatsApp-native AI business partner for small Indian kirana store owners.

## Setup

### 1. Prerequisites

- Python 3.12+
- PostgreSQL (Supabase or AWS RDS)
- Meta WhatsApp Cloud API account with webhook configured
- Groq API key
- Sarvam AI API key (for voice note transcription)

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment

Copy `.env.example` and fill in your credentials:

```env
GROQ_API_KEY=your_groq_api_key
WHATSAPP_TOKEN=your_whatsapp_token
WHATSAPP_PHONE_NUMBER_ID=your_phone_number_id
WHATSAPP_APP_SECRET=your_meta_app_secret
VERIFY_TOKEN=marketpulse123
DATABASE_URL=postgresql://user:password@host:5432/marketpulse
SARVAM_API_KEY=your_sarvam_key
TEST_API_KEY=any_secret_string
ALERTS_API_KEY=any_secret_string
```

Get `WHATSAPP_APP_SECRET` from **Meta Developer Console → App Settings → Basic → App Secret**.

### 4. Run locally

```bash
uvicorn app.server:app --reload --port 8000
```

### 5. Expose to WhatsApp during development

```bash
ngrok http 8000
```

Set the webhook URL in Meta Developer Console to:

```
https://your-ngrok-url/webhook
```

## Production — AWS Lambda

### Architecture

```
WhatsApp → API Gateway (tszmhnhy8l) → Lambda (marketpulse-ai) → FastAPI via Mangum
                                                                → PostgreSQL (Supabase)
                                                                → Groq API (LLM)
                                                                → Sarvam API (STT)
```

- **Runtime:** Python 3.12, 1024 MB RAM, 29s timeout
- **Adapter:** Mangum wraps FastAPI for Lambda, strips `/prod` base path
- **Region:** ap-south-1 (Mumbai)

### GitHub Actions CI/CD

Every push to `main` triggers the workflow at `.github/workflows/deploy-lambda.yml`:

1. **Test** — installs dependencies, runs all unit tests
2. **Deploy** — builds Linux zip package, uploads to Lambda, syncs env vars from secrets

#### Required GitHub Secrets

| Secret | Description |
|--------|-------------|
| `AWS_ACCESS_KEY_ID` | IAM user with Lambda update permissions |
| `AWS_SECRET_ACCESS_KEY` | IAM user secret key |
| `AWS_REGION` | `ap-south-1` |
| `GROQ_API_KEY` | Groq API key |
| `WHATSAPP_TOKEN` | Meta WhatsApp Cloud API bearer token |
| `WHATSAPP_PHONE_NUMBER_ID` | WhatsApp Business phone number ID |
| `WHATSAPP_APP_SECRET` | Meta App Secret (for webhook signature verification) |
| `VERIFY_TOKEN` | Webhook verification token |
| `DATABASE_URL` | PostgreSQL connection string |
| `SARVAM_API_KEY` | Sarvam AI API key |
| `TEST_API_KEY` | API key for `/test` endpoint |
| `ALERTS_API_KEY` | API key for `/internal/low-stock-alerts` endpoint |

### Manual deploy (without CI)

```bash
# Build
mkdir -p build
pip install -r requirements.txt -t build \
  --platform manylinux2014_x86_64 \
  --implementation cp --python-version 3.12 \
  --only-binary=:all:
cp lambda_handler.py build/
cp -r app build/

# Package
cd build && zip -r ../deploy.zip . -x '__pycache__/*' '*.pyc'

# Deploy
aws lambda update-function-code \
  --function-name marketpulse-ai \
  --zip-file fileb://deploy.zip \
  --region ap-south-1
```

### Important Lambda notes

- Voice-note processing can take longer than text. API Gateway has a 29s timeout — if voice traffic grows, move transcription to an async flow.
- `WHATSAPP_APP_SECRET` **must** be set or all incoming webhooks are rejected.
- Prophet forecasting is not included in the Lambda package (too large). It falls back to average consumption.

## API Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/webhook` | Verify token | Meta webhook verification |
| POST | `/webhook` | HMAC signature | Receive WhatsApp messages |
| POST | `/test` | `X-API-Key` | Test endpoint for development |
| POST | `/internal/low-stock-alerts` | `X-API-Key` | Trigger low-stock alerts |
| GET | `/health` | None | Health check |

## Testing

```bash
python -m unittest discover -s tests -v
```

80 tests covering webhook routing, message processing, language detection, formatting, rate limiting, audio validation, and alert flows.
