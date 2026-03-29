# MarketPulse AI

WhatsApp-native AI business partner for small Indian kirana store owners.

## Setup

### 1. Prerequisites

- Python 3.10+
- PostgreSQL or Supabase Postgres
- Meta WhatsApp Cloud API account with webhook configured
- Groq API key

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment

Copy `.env.example` or edit `.env` with your credentials:

```env
GROQ_API_KEY=your_groq_api_key
WHATSAPP_TOKEN=your_whatsapp_token
WHATSAPP_PHONE_NUMBER_ID=your_phone_number_id
VERIFY_TOKEN=marketpulse123
DATABASE_URL=postgresql://user:password@host:5432/marketpulse
TEST_API_KEY=
```

### 4. Run locally

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

For development with auto-reload:

```bash
uvicorn main:app --reload --port 8000
```

### 5. Expose to WhatsApp during development

```bash
ngrok http 8000
```

Set the webhook URL in Meta Developer Console to:

```text
https://your-ngrok-url/webhook
```

## AWS Lambda + API Gateway

This project is now Lambda-ready.

### What changed

- FastAPI is exposed to Lambda through `Mangum` in [lambda_handler.py](/d:/Projects/MarketPulse/MarketPulse%20AI/lambda_handler.py)
- webhook deduplication, pending clarifications, and pending confirmations use Postgres instead of local JSON files
- [template.yaml](/d:/Projects/MarketPulse/MarketPulse%20AI/template.yaml) provides an AWS SAM deployment template for Lambda + HTTP API Gateway

### GitHub Actions auto-deploy

A ready workflow is included at [.github/workflows/deploy-lambda.yml](/d:/Projects/MarketPulse/MarketPulse%20AI/.github/workflows/deploy-lambda.yml).

Add these GitHub repository secrets before using it:

- `AWS_ACCESS_KEY_ID`
- `AWS_SECRET_ACCESS_KEY`
- `AWS_REGION`
- `AWS_LAMBDA_FUNCTION_NAME`

Recommended values for your current setup:

- `AWS_REGION`: `ap-south-1`
- `AWS_LAMBDA_FUNCTION_NAME`: `marketpulse-ai`

Behavior:

- runs tests on every push to `main`
- builds the Lambda zip on GitHub Actions
- updates the existing Lambda function automatically

### Deploy with AWS SAM

Build:

```bash
sam build
```

Deploy:

```bash
sam deploy --guided
```

Use these values when prompted:

- Handler: `lambda_handler.handler`
- Runtime: `python3.12`
- Timeout: `29`
- Memory: `1024`

Set these environment variables in Lambda:

- `GROQ_API_KEY`
- `WHATSAPP_TOKEN`
- `WHATSAPP_PHONE_NUMBER_ID`
- `VERIFY_TOKEN`
- `DATABASE_URL`
- `TEST_API_KEY` if you use `/test`

### Important Lambda note

Voice-note processing can take longer than plain text processing. API Gateway synchronous requests should stay under about 29 seconds, so if voice traffic grows, move transcription to an async flow later.

## API Endpoints

| Method | Path       | Description               |
|--------|------------|---------------------------|
| GET    | `/webhook` | Meta webhook verification |
| POST   | `/webhook` | Receive WhatsApp messages |
| POST   | `/test`    | Local test endpoint       |
| GET    | `/health`  | Health check              |
