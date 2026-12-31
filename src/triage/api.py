"""Lambda behind the HTTP API: read-only queries. Authentication (IAM) happens in API Gateway."""

from __future__ import annotations

import os
from functools import cache
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from aws_lambda_powertools.event_handler import APIGatewayHttpResolver
from aws_lambda_powertools.event_handler.exceptions import BadRequestError, NotFoundError

from triage.documents import INVALID, VALID
from triage.store import DocumentStore

MAX_LIMIT = 50

logger = Logger(service="triage-api")
app = APIGatewayHttpResolver()


@cache
def get_store() -> DocumentStore:
    return DocumentStore(boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"]))


def to_json(item: dict[str, Any]) -> dict[str, Any]:
    """DynamoDB numbers are Decimal; money goes out as a string so no cent is lost to a float."""
    fields = {name: str(value) for name, value in item["fields"].items()}
    return {**item, "fields": fields}


@app.get("/documents/<document_id>")
def get_document(document_id: str) -> dict[str, Any]:
    item = get_store().get(document_id)
    if item is None:
        raise NotFoundError("document not found")
    return to_json(item)


@app.get("/documents")
def list_documents() -> dict[str, Any]:
    params = app.current_event.query_string_parameters or {}
    status = params.get("status", "").upper()
    if status not in (VALID, INVALID):
        raise BadRequestError("status must be VALID or INVALID")
    limit = params.get("limit", "20")
    if not limit.isdecimal() or not 1 <= int(limit) <= MAX_LIMIT:
        raise BadRequestError(f"limit must be between 1 and {MAX_LIMIT}")
    return {"documents": [to_json(item) for item in get_store().list_by_status(status, int(limit))]}


@logger.inject_lambda_context
def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return app.resolve(event, context)
