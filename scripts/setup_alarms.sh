#!/usr/bin/env bash
# Create (or update) CloudWatch alarms for the MarketPulse AI Lambda.
#
#   ./scripts/setup_alarms.sh you@example.com
#
# Idempotent: re-running updates the same topic, subscription, filters and
# alarms instead of creating duplicates. Region is ap-south-1; override the
# function name with FUNCTION_NAME=... if it is not marketpulse-ai.
#
# Creates:
#   - SNS topic marketpulse-ai-alerts with an email subscription (AWS sends a
#     confirmation email; alerts arrive only after you click it)
#   - Lambda alarms: Errors > 0, Duration p95 > 20 s, Throttles > 0 (5 min)
#   - Log metric filters + alarms on the app's stable log tokens:
#       LLM_MODEL_UNAVAILABLE   a Groq model returned 404/retired or was skipped
#       LLM_ALL_MODELS_FAILED   no model answered; owners get the outage reply
#       WhatsApp send BLOCKED   CRITICAL Meta send error (billing, account, token)
set -euo pipefail

ALERT_EMAIL="${1:-}"
if [ -z "$ALERT_EMAIL" ]; then
  echo "usage: $0 ALERT_EMAIL" >&2
  exit 2
fi

REGION="ap-south-1"
FUNCTION_NAME="${FUNCTION_NAME:-marketpulse-ai}"
TOPIC_NAME="marketpulse-ai-alerts"
LOG_GROUP="/aws/lambda/${FUNCTION_NAME}"
METRIC_NAMESPACE="MarketPulse"
AWS=(aws --region "$REGION")

echo "Region: $REGION  Function: $FUNCTION_NAME"

# SNS topic (create-topic returns the existing ARN if it already exists)
TOPIC_ARN=$("${AWS[@]}" sns create-topic --name "$TOPIC_NAME" --query TopicArn --output text)
echo "Topic: $TOPIC_ARN"

EXISTING=$("${AWS[@]}" sns list-subscriptions-by-topic --topic-arn "$TOPIC_ARN" \
  --query "Subscriptions[?Protocol=='email' && Endpoint=='${ALERT_EMAIL}'] | length(@)" --output text)
if [ "$EXISTING" = "0" ]; then
  "${AWS[@]}" sns subscribe --topic-arn "$TOPIC_ARN" --protocol email --notification-endpoint "$ALERT_EMAIL" >/dev/null
  echo "Subscribed $ALERT_EMAIL (confirm the email AWS sends)"
else
  echo "Subscription for $ALERT_EMAIL already exists"
fi

# Lambda metric alarms. put-metric-alarm overwrites an alarm with the same name.
lambda_alarm() {
  local name="$1" metric="$2" threshold="$3" stat_flag="$4" stat_value="$5" description="$6"
  "${AWS[@]}" cloudwatch put-metric-alarm \
    --alarm-name "$name" \
    --alarm-description "$description" \
    --namespace AWS/Lambda \
    --metric-name "$metric" \
    --dimensions "Name=FunctionName,Value=${FUNCTION_NAME}" \
    "$stat_flag" "$stat_value" \
    --period 300 \
    --evaluation-periods 1 \
    --threshold "$threshold" \
    --comparison-operator GreaterThanThreshold \
    --treat-missing-data notBreaching \
    --alarm-actions "$TOPIC_ARN" \
    --ok-actions "$TOPIC_ARN"
  echo "Alarm: $name"
}

lambda_alarm "${FUNCTION_NAME}-errors" Errors 0 --statistic Sum \
  "Lambda invocation errors in the last 5 minutes"
lambda_alarm "${FUNCTION_NAME}-duration-p95" Duration 20000 --extended-statistic p95 \
  "Lambda p95 duration above 20 s (API Gateway cuts requests at 29 s)"
lambda_alarm "${FUNCTION_NAME}-throttles" Throttles 0 --statistic Sum \
  "Lambda throttled invocations in the last 5 minutes"

# The log group only appears after the first invocation; create it so the
# metric filters can be attached before then.
if ! "${AWS[@]}" logs describe-log-groups --log-group-name-prefix "$LOG_GROUP" \
     --query "logGroups[?logGroupName=='${LOG_GROUP}'] | length(@)" --output text | grep -qx 1; then
  "${AWS[@]}" logs create-log-group --log-group-name "$LOG_GROUP"
  echo "Created log group $LOG_GROUP"
fi

# Log metric filter + alarm. put-metric-filter overwrites a filter with the same name.
log_alarm() {
  local token_name="$1" pattern="$2" description="$3"
  "${AWS[@]}" logs put-metric-filter \
    --log-group-name "$LOG_GROUP" \
    --filter-name "marketpulse-${token_name}" \
    --filter-pattern "$pattern" \
    --metric-transformations "metricName=${token_name},metricNamespace=${METRIC_NAMESPACE},metricValue=1,defaultValue=0"
  "${AWS[@]}" cloudwatch put-metric-alarm \
    --alarm-name "${FUNCTION_NAME}-${token_name}" \
    --alarm-description "$description" \
    --namespace "$METRIC_NAMESPACE" \
    --metric-name "$token_name" \
    --statistic Sum \
    --period 300 \
    --evaluation-periods 1 \
    --threshold 0 \
    --comparison-operator GreaterThanThreshold \
    --treat-missing-data notBreaching \
    --alarm-actions "$TOPIC_ARN" \
    --ok-actions "$TOPIC_ARN"
  echo "Filter + alarm: $token_name"
}

log_alarm LLM_MODEL_UNAVAILABLE '"LLM_MODEL_UNAVAILABLE"' \
  "A configured Groq model is retired or was skipped. Update GROQ_MODELS."
log_alarm LLM_ALL_MODELS_FAILED '"LLM_ALL_MODELS_FAILED"' \
  "No Groq model answered; owners are getting the outage reply."
log_alarm WHATSAPP_SEND_BLOCKED '"WhatsApp send BLOCKED"' \
  "Meta refused a send for billing, account or token reasons; no owner gets replies."

echo "Done. Alarms notify $TOPIC_ARN"
