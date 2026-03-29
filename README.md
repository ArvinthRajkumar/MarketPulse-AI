# MarketPulse AI

WhatsApp-native AI business partner for small Indian Kirana store owners.

## Setup

### 1. Prerequisites

- Python 3.10+
- PostgreSQL running locally or remotely
- Meta WhatsApp Cloud API account with webhook configured
- Groq API key

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment

Copy `.env.example` or edit `.env` with your credentials:

```
GROQ_API_KEY=your_groq_api_key
WHATSAPP_TOKEN=your_whatsapp_token
WHATSAPP_PHONE_NUMBER_ID=your_phone_number_id
VERIFY_TOKEN=marketpulse123
DATABASE_URL=postgresql://user:password@localhost:5432/marketpulse
```

### 4. Create the database

```bash
createdb marketpulse
```

The `events` table is created automatically on startup.

### 5. Run the server

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

For development with auto-reload:

```bash
uvicorn main:app --reload --port 8000
```

### 6. Expose to WhatsApp (development)

Use ngrok to expose your local server:

```bash
ngrok http 8000
```

Set the webhook URL in Meta Developer Console to:
```
https://your-ngrok-url/webhook
```

## API Endpoints

| Method | Path       | Description                     |
|--------|------------|---------------------------------|
| GET    | `/webhook` | Meta webhook verification       |
| POST   | `/webhook` | Receive WhatsApp messages       |
| POST   | `/test`    | Local test endpoint             |
| GET    | `/health`  | Health check                    |
