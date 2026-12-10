import json
import logging
import sys
import time
import uuid
from datetime import UTC, datetime

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

ERROR_OUTCOMES = {"upstream_error", "incomplete_extraction", "internal_error"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(
            {
                "ts": datetime.fromtimestamp(record.created, UTC).isoformat(
                    timespec="milliseconds"
                ),
                "level": record.levelname.lower(),
                "event": record.getMessage(),
                **getattr(record, "fields", {}),
            }
        )


logger = logging.getLogger("flaxmor")
logger.setLevel(logging.INFO)
logger.propagate = False
_stdout = logging.StreamHandler(sys.stdout)
_stdout.setFormatter(JsonFormatter())
logger.addHandler(_stdout)


class RequestLogMiddleware:
    """Writes one JSON line per request. Routes add fields through `request.state.log`."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == "/health":
            await self.app(scope, receive, send)
            return

        request_id = Headers(scope=scope).get("x-request-id") or uuid.uuid4().hex
        fields = {"request_id": request_id, "method": scope["method"], "path": scope["path"]}
        scope.setdefault("state", {})["log"] = fields
        start = time.perf_counter()

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                fields["status"] = message["status"]
                MutableHeaders(scope=message).append("x-request-id", request_id)
            elif message["type"] == "http.response.body" and not message.get("more_body", False):
                fields.setdefault("outcome", "completed")
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            fields.setdefault("status", 500)
            fields.setdefault("outcome", "internal_error")
            raise
        finally:
            # Returning without the last body chunk means the client left mid-response.
            fields.setdefault("outcome", "client_disconnected")
            fields["duration_ms"] = round((time.perf_counter() - start) * 1000)
            level = logging.ERROR if fields["outcome"] in ERROR_OUTCOMES else logging.INFO
            logger.log(level, "request", extra={"fields": fields})
