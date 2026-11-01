from mangum import Mangum

from app.server import app, run_voice_task
from app.services.voice_jobs import VOICE_TASK

_http_handler = Mangum(app, api_gateway_base_path="/prod")


def handler(event, context):
    # Async voice-note invocations (see app/services/voice_jobs.py) carry a task
    # marker; everything else is an API Gateway request.
    if isinstance(event, dict) and event.get("task") == VOICE_TASK:
        return run_voice_task(event)
    return _http_handler(event, context)
