"""DynamoDB access: write once, read by id, list by status."""

from __future__ import annotations

from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

STATUS_INDEX = "status-processed_at-index"


class DocumentStore:
    def __init__(self, table: Any) -> None:
        self._table = table

    def exists(self, document_id: str) -> bool:
        response = self._table.get_item(
            Key={"document_id": document_id}, ConsistentRead=True, ProjectionExpression="document_id"
        )
        return "Item" in response

    def put_once(self, item: dict[str, Any]) -> bool:
        """Store the item unless its id is already there. DynamoDB decides, so two workers racing
        on the same document still produce one record. Returns False for a duplicate."""
        try:
            self._table.put_item(Item=item, ConditionExpression="attribute_not_exists(document_id)")
        except ClientError as error:
            if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise
        return True

    def get(self, document_id: str) -> dict[str, Any] | None:
        return self._table.get_item(Key={"document_id": document_id}).get("Item")

    def list_by_status(self, status: str, limit: int) -> list[dict[str, Any]]:
        """Newest first. The index is eventually consistent."""
        return self._table.query(
            IndexName=STATUS_INDEX,
            KeyConditionExpression=Key("status").eq(status),
            ScanIndexForward=False,
            Limit=limit,
        )["Items"]
