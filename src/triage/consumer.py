"""Lambda fed by SQS: read the uploaded file, extract, validate, store.

Two kinds of problem, two paths:
- the document is bad (missing field, wrong check digit, not text): stored as INVALID with the
  reasons. Retrying would give the same answer, so the message is done.
- the processing failed (S3, DynamoDB or the extractor raised, or the message makes no sense):
  the exception marks only that message as failed; SQS redelivers it and, after
  ``maxReceiveCount`` attempts, moves it to the dead-letter queue.
"""

from __future__ import annotations

import hashlib
import os
from datetime import UTC, datetime
from functools import cache
from typing import Any
from urllib.parse import unquote_plus

import boto3
from aws_lambda_powertools import Logger
from aws_lambda_powertools.utilities.batch import BatchProcessor, EventType, process_partial_response
from aws_lambda_powertools.utilities.data_classes.sqs_event import SQSRecord

from triage.documents import INVALID, Verdict, validate
from triage.extractors import DEFAULT_MODEL, Extractor, build_extractor
from triage.store import DocumentStore

MAX_BYTES = 256 * 1024

logger = Logger(service="triage-consumer")
# With raise_on_entire_batch_failure on (the default), a batch where every message failed raises,
# so the Lambda Errors metric moves and the event source backs off.
processor = BatchProcessor(event_type=EventType.SQS)


class Triage:
    """The use case, with its collaborators passed in so tests can replace any of them."""

    def __init__(self, s3: Any, store: DocumentStore, extractor: Extractor) -> None:
        self._s3 = s3
        self._store = store
        self._extractor = extractor

    def process(self, bucket: str, key: str) -> str:
        """Returns VALID, INVALID or DUPLICATE."""
        response = self._s3.get_object(Bucket=bucket, Key=key)
        now = datetime.now(UTC)
        if response["ContentLength"] > MAX_BYTES:
            # Not worth downloading: identify it by name and ETag instead of by content.
            document_id = hashlib.sha256(f"{key}\n{response['ETag']}".encode()).hexdigest()
            verdict = Verdict(INVALID, reasons=[f"file larger than {MAX_BYTES} bytes"])
        else:
            content = response["Body"].read()
            # Same bytes, same id: covers SQS redelivery and the same file sent under another name.
            document_id = hashlib.sha256(content).hexdigest()
            # Saves a paid extraction in the common case. put_once below is what guarantees it.
            if self._store.exists(document_id):
                return "DUPLICATE"
            try:
                text = content.decode("utf-8-sig")
            except UnicodeDecodeError:
                verdict = Verdict(INVALID, reasons=["not a UTF-8 text file"])
            else:
                verdict = validate(self._extractor.extract(text), now.date())

        stored = self._store.put_once(
            {
                "document_id": document_id,
                "status": verdict.status,
                "reasons": verdict.reasons,
                "fields": verdict.fields,
                "source_key": key,
                "extractor": self._extractor.name,
                "processed_at": now.isoformat(timespec="milliseconds"),
            }
        )
        return verdict.status if stored else "DUPLICATE"


@cache
def get_triage() -> Triage:
    """Built on the first invocation and reused while the execution environment stays warm."""
    return Triage(
        s3=boto3.client("s3"),
        store=DocumentStore(boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])),
        extractor=build_extractor(
            os.environ.get("EXTRACTOR", "rules"), os.environ.get("BEDROCK_MODEL_ID", DEFAULT_MODEL)
        ),
    )


def handle_record(record: SQSRecord) -> None:
    body = record.json_body
    if body.get("Event") == "s3:TestEvent":  # S3 sends one when the notification is configured
        logger.info("ignoring the S3 test event")
        return
    for event in body["Records"]:
        bucket = event["s3"]["bucket"]["name"]
        key = unquote_plus(event["s3"]["object"]["key"])  # keys arrive URL-encoded
        outcome = get_triage().process(bucket, key)
        # The key and the outcome, never the content of the document.
        logger.info("document processed", extra={"source_key": key, "outcome": outcome})


@logger.inject_lambda_context
def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return process_partial_response(
        event=event, record_handler=handle_record, processor=processor, context=context
    )
