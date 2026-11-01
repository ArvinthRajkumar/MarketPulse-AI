"""Hand voice notes to a second, asynchronous invocation of this same Lambda.

The webhook must answer Meta quickly and API Gateway cuts requests at 29 s,
but download + Sarvam STT + two Groq calls can approach or pass that. The
webhook therefore re-invokes its own function with InvocationType="Event"
(returns in milliseconds) and responds 200; the async invocation, which has
the full Lambda timeout, does the voice work and sends the reply.

Requirements on AWS (not in this repo): the execution role needs
lambda:InvokeFunction on its own ARN, the function timeout should be at least
60 s, and async retries should be 0 (the worker already replies with an error
message itself; a retry would only duplicate replies). If the invoke fails
for any reason, the caller falls back to processing inline as before.
"""
from __future__ import annotations

import json
import os

from app.core.config import logger

VOICE_TASK = "marketpulse.voice_note"


def async_voice_enabled() -> bool:
    """On Lambda unless VOICE_PROCESSING=inline. Local uvicorn always runs inline."""
    return bool(os.getenv("AWS_LAMBDA_FUNCTION_NAME")) and os.getenv("VOICE_PROCESSING", "async").lower() != "inline"


def enqueue_voice_note(message: dict, request_id: str) -> bool:
    """Start the async worker invocation. False means: process inline."""
    if not async_voice_enabled():
        return False
    try:
        import boto3  # bundled with the Lambda Python runtime

        boto3.client("lambda").invoke(
            FunctionName=os.environ["AWS_LAMBDA_FUNCTION_NAME"],
            InvocationType="Event",
            Payload=json.dumps({"task": VOICE_TASK, "message": message, "request_id": request_id}).encode(),
        )
        return True
    except Exception as exc:
        logger.error("req=%s Async voice invoke failed, processing inline: %s", request_id, exc)
        return False
