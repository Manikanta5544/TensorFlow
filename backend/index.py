"""Vercel entrypoint.

Vercel's Python runtime looks for an ``app`` object in ``index.py``.

If the real application cannot be imported (a bad environment variable, a
missing dependency) Vercel would only show an opaque ``500
FUNCTION_INVOCATION_FAILED``. Instead this module serves a tiny fallback ASGI
app that answers 503 with a *safe* diagnosis: exception type, the names of
invalid settings, or the missing module. Never values, so no secret can leak.
Written as raw ASGI so it still works when FastAPI itself is what is missing.
"""

import contextlib
import json
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logger = logging.getLogger("tensorflow.entrypoint")


def _safe_diagnosis(exc: BaseException) -> dict:
    info: dict = {"error": type(exc).__name__}
    errors = getattr(exc, "errors", None)
    if callable(errors):  # pydantic ValidationError: report field names and kinds only
        with contextlib.suppress(Exception):  # a diagnostic must never raise
            info["invalid_settings"] = [
                {"field": ".".join(str(p) for p in e.get("loc", ())), "problem": e.get("type")}
                for e in errors()
            ]
    elif isinstance(exc, ImportError):
        info["detail"] = str(exc)[:200]
    return info


def _fallback_app(exc: BaseException):
    diagnosis = _safe_diagnosis(exc)
    logger.error("application_failed_to_start %s", json.dumps(diagnosis))
    body = json.dumps({"status": "misconfigured", **diagnosis}).encode()

    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        if scope["type"] == "http":
            await send(
                {
                    "type": "http.response.start",
                    "status": 503,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})

    return app


try:
    from src.main import app
except Exception as exc:  # noqa: BLE001 - deliberately broad, see module docstring
    app = _fallback_app(exc)

__all__ = ["app"]
