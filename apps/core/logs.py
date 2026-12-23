"""How log lines look: easy to read on your own computer, JSON on the live site."""

import json
import logging
import re
import time
import uuid
from contextvars import ContextVar

current_request = ContextVar("current_request", default=None)
LONG_NUMBER = re.compile(r"(?<![\w.:-])\+?\d[\d ]{5,}(\d{4})(?![\w-])")
logger = logging.getLogger("gainzfit.request")


class RequestFilter(logging.Filter):
    """Adds the request to each line and hides phone and card numbers."""

    def filter(self, record):
        details = current_request.get() or {}
        record.request_id = details.get("id", "-")
        record.user_id = details.get("user", "-")
        record.path = details.get("path", "-")
        message = record.getMessage()
        hidden = LONG_NUMBER.sub(r"…\1", message)
        if hidden != message:
            record.msg, record.args = hidden, ()
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object a line, for the log tools of the host."""

    def format(self, record):
        line = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "name": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
            "user_id": getattr(record, "user_id", "-"),
            "path": getattr(record, "path", "-"),
        }
        for name in ("status", "ms"):
            if hasattr(record, name):
                line[name] = getattr(record, name)
        if record.exc_info:
            line["error"] = self.formatException(record.exc_info)
        return json.dumps(line, ensure_ascii=False, default=str)


class RequestIdMiddleware:
    """Gives each request a number. It stands in the log and on the error page."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.id = uuid.uuid4().hex[:12]
        # The path without the part after "?", which can hold names and codes.
        details = {"id": request.id, "path": request.path, "user": "-"}
        token, start = current_request.set(details), time.monotonic()
        try:
            response = self.get_response(request)
            user = getattr(request, "user", None)
            details["user"] = getattr(user, "pk", None) or "-"
            spent = round((time.monotonic() - start) * 1000)
            logger.info(
                "%s %s",
                request.method,
                response.status_code,
                extra={"status": response.status_code, "ms": spent},
            )
        finally:
            current_request.reset(token)
        response["X-Request-ID"] = request.id
        return response
