"""A small web service. Replace the greeting with your own code."""

import logging

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("service")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/", response_class=PlainTextResponse)
def greeting() -> str:
    log.info("Serving the greeting")
    # tests/check.sh expects this exact text.
    return "Hello, World!"


@app.get("/healthz", response_class=PlainTextResponse)
def health() -> str:
    return "Healthy"
