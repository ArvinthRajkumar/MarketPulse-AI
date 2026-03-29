# MarketPulse AI -- Claude Code Context

> WhatsApp-native AI inventory assistant for Indian kirana store owners.
> Every kirana owner gets an AI assistant in their WhatsApp -- no app download needed.

---

## Founder & Contact

- **Founder:** Arvinth (Chennai, Tamil Nadu)
- **Email:** marketpulseai.ra@gmail.com
- **Stage:** Phase 1 MVP -- targeting first 50 kirana stores in Chennai

---

## Product Vision

MarketPulse AI helps kirana store owners:
- Track inventory via WhatsApp voice/text in Tamil
- Get low-stock alerts and reorder suggestions
- Manage udhaar (credit) ledger per customer
- Scan bills via OCR for automatic stock updates
- Receive demand forecasts powered by ML

**Revenue model:** Store owners pay free or nominal fee. FMCG companies pay for anonymized demand intelligence.

---

## Tech Stack

| Layer | Technology |
|---|---|
| WhatsApp BSP | Gupshup |
| STT / TTS | Sarvam AI (Tamil-first) |
| AI Intent Engine | Claude API (`claude-sonnet-4-20250514`) |
| Bill OCR | Google Document AI |
| Forecasting (Phase 1) | Facebook Prophet |
| Forecasting (Phase 2) | LightGBM (~500 stores) |
| Forecasting (Phase 4) | Neural approaches (~50,000 stores) |
| Backend | FastAPI (async) |
| Database | PostgreSQL + Redis |
| Cloud | AWS ap-south-1 (Mumbai) |
| Admin Dashboard | Flutter + Riverpod |

---

## Database Architecture

```
events              -> Immutable, append-only. Source of truth.
inventory_state     -> Mutable. Derived from events.
udhaar_ledger       -> Credit tracking per customer per store.
stores              -> Store metadata and config.
```

### Critical Rules
- `store_id` is the **master isolation key** -- every single query must be scoped to it
- **Event sourcing pattern:** write to `events` first -> then update `inventory_state`
- All writes must be wrapped in **PostgreSQL transactions**
- **Never DELETE** records -- use `is_active = false` soft deletes
- Index on: `store_id`, `created_at`, `product_name`

---

## Key Files

```
/backend
  /app
    /api
      webhook.py              <- Gupshup incoming WhatsApp handler
    /services
      claude_service.py       <- Intent extraction via Claude API
      inventory_service.py    <- Stock CRUD operations
      sarvam_service.py       <- STT/TTS integration
      forecast_service.py     <- Prophet forecasting
    /middleware
      rate_limiter.py         <- Redis-based per-phone rate limiting
      input_sanitizer.py      <- Injection pattern detection
    /db
      events.py               <- Event sourcing writes
      inventory_state.py      <- State table operations
      udhaar.py               <- Credit ledger operations
    /models
      schemas.py              <- Pydantic v2 models
/flutter_dashboard
  /lib
    /providers                <- Riverpod state
    /repositories             <- API layer
    /screens
    /widgets
```

---

## Security Rules -- NON-NEGOTIABLE

These apply to every file you write. Check all before submitting code.

### Input Security
- [ ] Sanitize ALL WhatsApp input before it touches the Claude prompt
- [ ] Strip: HTML tags, JavaScript, SQL keywords, prompt injection patterns
- [ ] Input hard cap: **500 characters** before Claude call
- [ ] Reject messages containing: `"ignore previous"`, `"you are now"`, `"pretend"`, `"system:"`, `"act as"`

### API & Keys
- [ ] API keys in **environment variables only** -- never hardcoded, never in source
- [ ] Use AWS Secrets Manager in production
- [ ] All endpoints must be **authenticated**

### Endpoint Protection
- [ ] Rate limiting per `phone_number` via Redis (not global)
- [ ] Every endpoint: auth check -> rate limit -> input validation -> business logic -> sanitized response
- [ ] Claude output cap: **200 tokens max**

### Data Isolation
- [ ] `store_id` scoped on **every** DB query
- [ ] Error messages to users: generic Tamil/Hindi text only -- never expose internals
- [ ] Never return raw exceptions, stack traces, or internal field names to client
- [ ] System prompt content: never expose to user or logs

### Logging
- [ ] Structured JSON logs on every request
- [ ] Always include `store_id` and `request_id` in log entries
- [ ] Never log raw user messages (PII risk)

---

## Allowed Claude Intents

Only these 10 intents are valid. Everything else -> UNKNOWN handler.

| Intent | Example |
|---|---|
| `ADD_STOCK` | "added 10 packets of Aashirvaad atta" |
| `CHECK_STOCK` | "how much sugar do we have?" |
| `LOW_STOCK_ALERT` | "what items are running low?" |
| `SALES_LOG` | "sold 5 Parle-G today" |
| `UDHAAR_ADD` | "Ravi took goods worth 200 on credit" |
| `UDHAAR_CHECK` | "how much does Ravi owe?" |
| `UDHAAR_SETTLE` | "Ravi paid 100" |
| `REORDER_SUGGEST` | "what should I order this week?" |
| `BILL_SCAN` | image upload -> OCR pipeline |
| `UNKNOWN` | anything else -> polite Tamil rejection |

---

## Coding Standards

### Python / FastAPI
- **Pydantic v2** for all request/response models
- **async/await** throughout -- zero blocking calls
- **python-dotenv** for environment variables
- Endpoint pattern: `auth -> rate_limit -> validate -> business_logic -> sanitized_response`
- All DB queries must include `store_id` as WHERE clause

### Flutter (Admin Dashboard)
- **Riverpod** for all state management
- **No business logic in widgets** -- use providers
- All API calls through repository layer
- Handle `loading`, `error`, and `empty` states explicitly -- never assume success
- **Null safety enforced** -- no `!` operator without an explicit null check comment

---

## Phase Awareness

| Phase | Trigger | ML Approach |
|---|---|---|
| **Phase 1 (NOW)** | 0-500 stores | Rules engine + Facebook Prophet |
| Phase 2 | ~500 stores | LightGBM |
| Phase 3 | ~5,000 stores | Ensemble methods |
| Phase 4 | ~50,000 stores | Neural approaches |

**Do NOT over-engineer for Phase 2+ unless explicitly asked.**
**Flag if a current decision will be painful to undo at Phase 2.**

---

## How to Work With Me

### When I give you a task:
1. Confirm understanding in **1-2 lines**
2. Flag **security or architectural concerns FIRST**
3. Write the code
4. Add a short **"What to test"** section at the end

### When you're unsure:
- Ask **ONE clarifying question** before writing code
- Never assume `store_id`, `phone_number`, or `product_name` formats

### When you find a bug:
1. Explain the **root cause** in plain English
2. Fix it
3. Explain what would have happened **in production** if it shipped

---

## Language Rules

- **Tamil first** -- all user-facing messages default to Tamil
- Switch to Hindi or English only if the user writes in that language
- WhatsApp responses: plain text only, no markdown, under 150 words
- Error messages to kirana owners: always in Tamil, always generic

### Tamil Error Templates
```
# Unknown intent
"மன்னிக்கவும், இந்த கோரிக்கையை என்னால் புரிந்துகொள்ள முடியவில்லை."

# System error
"தகவல் கிடைக்கவில்லை. சற்று நேரம் கழித்து முயற்சிக்கவும்."

# Rate limit
"சற்று நேரம் கழித்து மீண்டும் முயற்சிக்கவும்."
```

---

## Pre-Commit Checklist

Before marking any task complete, verify:

```
[ ] API keys in environment variables?
[ ] store_id scoped on every DB query?
[ ] User input sanitized before Claude call?
[ ] Claude output sanitized before WhatsApp response?
[ ] Errors caught and generic Tamil message returned?
[ ] Rate limiting applied on this endpoint?
[ ] Structured logs added with store_id + request_id?
[ ] Endpoint authenticated?
[ ] No raw stack traces exposed to client?
[ ] Event written before inventory_state updated?
```

---

*Last updated: March 2026 | MarketPulse AI -- Bharat ka AI dukaan assistant*
