"""A simulated AWS (moto) wired like infra/app, plus a stand-in for the SQS -> Lambda trigger.

moto runs inside the test process: no account, no network, no Docker. It simulates S3, its
notifications, SQS with redrive and DynamoDB. The trigger is the one piece written here,
because moto would need Docker to run a Lambda.
"""

import json
from types import SimpleNamespace

import boto3
import pytest
from infra_reader import app_resource, redrive_max_receive_count
from moto import mock_aws

from triage import api, consumer
from triage.store import DocumentStore

VALID_NOTE = """NOTA DE SERVIÇO
Número: 2026-0042
Emitente: Oficina Exemplo Ltda
CNPJ: 11.222.333/0001-81
Data de emissão: 15/12/2025
Valor total: R$ 1.234,56
"""

CONTEXT = SimpleNamespace(
    function_name="test",
    memory_limit_in_mb=256,
    invoked_function_arn="arn:aws:lambda:us-east-1:123456789012:function:test",
    aws_request_id="00000000-0000-0000-0000-000000000000",
    get_remaining_time_in_millis=lambda: 30_000,
)


class World:
    """The simulated stack, with the few operations the tests need."""

    def __init__(self) -> None:
        self.s3 = boto3.client("s3")
        self.sqs = boto3.client("sqs")
        self.bucket = "triage-docs-incoming-test"
        self.dlq_url = self.sqs.create_queue(QueueName="dead-letter")["QueueUrl"]
        redrive = {"deadLetterTargetArn": self._arn(self.dlq_url), "maxReceiveCount": self.max_receives}
        self.queue_url = self.sqs.create_queue(
            QueueName="documents",
            # Zero, so a failed message comes back at once instead of after three minutes.
            Attributes={"RedrivePolicy": json.dumps(redrive), "VisibilityTimeout": "0"},
        )["QueueUrl"]
        self.s3.create_bucket(Bucket=self.bucket)
        self.s3.put_bucket_notification_configuration(
            Bucket=self.bucket,
            NotificationConfiguration={
                "QueueConfigurations": [
                    {
                        "QueueArn": self._arn(self.queue_url),
                        "Events": ["s3:ObjectCreated:*"],
                        "Filter": {"Key": {"FilterRules": [{"Name": "prefix", "Value": "incoming/"}]}},
                    }
                ]
            },
        )
        self.table = self._create_table()
        self.store = DocumentStore(self.table)

    max_receives = redrive_max_receive_count()

    def _arn(self, url: str) -> str:
        return self.sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])["Attributes"][
            "QueueArn"
        ]

    def _create_table(self):
        spec = app_resource("aws_dynamodb_table", "documents")
        index = spec["global_secondary_index"][0]
        return boto3.resource("dynamodb").create_table(
            TableName="documents",
            BillingMode=spec["billing_mode"],
            KeySchema=[{"AttributeName": spec["hash_key"], "KeyType": "HASH"}],
            AttributeDefinitions=[
                {"AttributeName": a["name"], "AttributeType": a["type"]} for a in spec["attribute"]
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": index["name"],
                    "KeySchema": [
                        {"AttributeName": k["attribute_name"], "KeyType": k["key_type"]}
                        for k in index["key_schema"]
                    ],
                    "Projection": {"ProjectionType": index["projection_type"]},
                }
            ],
        )

    def upload(self, name: str, content: str | bytes) -> None:
        body = content.encode() if isinstance(content, str) else content
        self.s3.put_object(Bucket=self.bucket, Key=f"incoming/{name}", Body=body)

    def items(self) -> list[dict]:
        return self.table.scan()["Items"]

    def depth(self, url: str) -> int:
        name = "ApproximateNumberOfMessages"
        return int(self.sqs.get_queue_attributes(QueueUrl=url, AttributeNames=[name])["Attributes"][name])

    def run_trigger(self) -> int:
        """What Lambda's event source mapping does: receive, invoke, delete what did not fail.

        Returns how many times the function was invoked.
        """
        for invocations in range(50):
            batch = self.sqs.receive_message(QueueUrl=self.queue_url, MaxNumberOfMessages=10).get("Messages")
            if not batch:
                return invocations
            event = {
                "Records": [
                    {
                        "messageId": m["MessageId"],
                        "receiptHandle": m["ReceiptHandle"],
                        "body": m["Body"],
                        "eventSource": "aws:sqs",
                    }
                    for m in batch
                ]
            }
            try:
                response = consumer.handler(event, CONTEXT)
                failed = {f["itemIdentifier"] for f in response["batchItemFailures"]}
            except Exception:  # an exception fails the whole batch, as in Lambda
                failed = {m["MessageId"] for m in batch}
            for message in batch:
                if message["MessageId"] not in failed:
                    self.sqs.delete_message(QueueUrl=self.queue_url, ReceiptHandle=message["ReceiptHandle"])
        raise AssertionError("the queue never drained")


@pytest.fixture
def world(monkeypatch):
    # Made-up credentials: even with a bug here, no test could reach a real account.
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.setenv(name, "testing")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("TABLE_NAME", "documents")
    monkeypatch.setenv("EXTRACTOR", "rules")
    consumer.get_triage.cache_clear()
    api.get_store.cache_clear()
    with mock_aws():
        yield World()
