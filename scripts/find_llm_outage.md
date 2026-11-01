# Finding the LLM outage window in CloudWatch Logs Insights

Use these to measure the Groq model retirement outage from real logs. Do not
fill in dates by hand: query 1 gives the window, the others use it.

- Log group: `/aws/lambda/marketpulse-ai` (region `ap-south-1`)
- Time range: set the console range to the last 30 days (or pass
  `--start-time`/`--end-time` to the CLI, see the end of this file)
- `@timestamp` and `datefloor()` are UTC. India is UTC+5:30, so a "day" below
  runs 05:30 to 05:30 IST.

## What the broken code logged

Before the fallback chain, each failed Groq call logged one of these lines,
with the Groq error text after the colon (`Error code: 404 ... model_not_found`):

| Log line prefix | Call |
|---|---|
| `Message understanding fallback used:` | understanding call (older deployments) |
| `Groq classify error:` | classify, once per business message |
| `Groq fallback reply error:` | fallback reply (older deployments) |
| `Groq extract error` | extraction |

Every business message that reached the LLM made a classify call, so
classify 404 lines are the best proxy for affected messages.

## 1. First and last occurrence of the 404 (last 30 days)

```
fields @timestamp, @message
| filter @message like /Error code: 404/
    and (@message like /model_not_found/ or @message like /does not exist/ or @message like /decommissioned/)
| stats min(@timestamp) as first_seen_utc,
        max(@timestamp) as last_seen_utc,
        count(*) as error_lines
```

`first_seen_utc` is when the outage started showing up; `last_seen_utc` is
the last failure before the fix (or "now" if it is still happening).

## 2. First and last day, one row per day with errors

```
fields @timestamp
| filter @message like /Error code: 404/
    and (@message like /model_not_found/ or @message like /does not exist/ or @message like /decommissioned/)
| stats count(*) as error_lines by datefloor(@timestamp, 1d) as day_utc
| sort day_utc asc
```

The first and last rows are the first and last day of the outage.

## 3. Affected messages per day

```
fields @timestamp, @requestId
| filter @message like /Groq classify error/ and @message like /Error code: 404/
| stats count(*) as classify_404s,
        count_distinct(@requestId) as affected_invocations
  by datefloor(@timestamp, 1d) as day_utc
| sort day_utc asc
```

- `classify_404s`: one per business message that hit the dead model.
- `affected_invocations`: Lambda invocations with at least one such line.
  One webhook usually carries one message, so the two should be close; a
  larger `classify_404s` means Meta batched several messages per delivery.
- `count_distinct` is approximate at high cardinality; `classify_404s` is
  exact.

## 4. Which stores were affected

The 404 lines do not include the sender, but the per-message log line does
(`from=` in the old format, `store_id=` after the audit). Run this over the
window from query 1:

```
fields @timestamp, @message
| filter @message like /msg_type=/
| parse @message /(?:from|store_id)=(?<store>\d+)/
| filter ispresent(store)
| stats count(*) as messages, min(@timestamp) as first_utc, max(@timestamp) as last_utc by store
| sort messages desc
```

Every store that messaged during the window was affected, because every
classify call failed. Voice notes and button taps are included in
`messages`; greetings were also misanswered before the greeting fix.

## 5. After the fix: model availability alarms

```
fields @timestamp, @message
| filter @message like /LLM_MODEL_UNAVAILABLE/ or @message like /LLM_ALL_MODELS_FAILED/
| parse @message /(?<token>LLM_MODEL_UNAVAILABLE|LLM_ALL_MODELS_FAILED) model=(?<model>\S+)/
| stats count(*) as lines by token, model, datefloor(@timestamp, 1h) as hour_utc
| sort hour_utc desc
```

`LLM_ALL_MODELS_FAILED` lines are messages whose owner got the honest
"assistant is having trouble, not saved" reply.

## Running a query from the CLI

```bash
START=$(date -u -d '30 days ago' +%s)   # macOS: date -u -v-30d +%s
END=$(date -u +%s)
QUERY_ID=$(aws logs start-query --region ap-south-1 \
  --log-group-name /aws/lambda/marketpulse-ai \
  --start-time "$START" --end-time "$END" \
  --query-string 'fields @timestamp | filter @message like /Error code: 404/ | stats count(*) by datefloor(@timestamp, 1d)' \
  --query queryId --output text)
sleep 10
aws logs get-query-results --region ap-south-1 --query-id "$QUERY_ID"
```

Logs older than the log group's retention setting are gone; if the group
keeps fewer than 30 days, the queries only cover what is retained.
