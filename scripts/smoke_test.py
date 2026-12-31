"""Checks the deployed stack on the real AWS. Run it after `terraform apply`:

    uv run python scripts/smoke_test.py          about 1 minute
    uv run python scripts/smoke_test.py --dlq    also waits for the dead-letter queue, about 15 minutes

Uses whatever AWS credentials the environment already has and prints none of them.
"""

import argparse
import hashlib
import json
import subprocess
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

ROOT = Path(__file__).parent.parent


def terraform_outputs() -> dict[str, str]:
    command = ["terraform", "-chdir=infra/app", "output", "-json"]
    raw = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True).stdout
    return {name: output["value"] for name, output in json.loads(raw).items()}


def signed_headers(session: boto3.Session, url: str, region: str) -> dict[str, str]:
    request = AWSRequest(method="GET", url=url)
    SigV4Auth(session.get_credentials().get_frozen_credentials(), "execute-api", region).add_auth(request)
    return dict(request.headers)


def get(url: str, headers: dict[str, str] | None = None) -> tuple[int, dict]:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=15) as reply:
            return reply.status, json.load(reply)
    except urllib.error.HTTPError as error:
        return error.code, {}


def wait_for(check, seconds: int, every: int = 3):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if result := check():
            return result
        time.sleep(every)
    raise SystemExit("FAILED: timed out. Look at the consumer log in CloudWatch.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dlq", action="store_true", help="also send a broken message and wait for the DLQ")
    args = parser.parse_args()

    out = terraform_outputs()
    session = boto3.Session(region_name=out["region"])
    s3, sqs = session.client("s3"), session.client("sqs")
    # A unique first line makes every run a new document.
    run = f"Teste {datetime.now(UTC).isoformat()}\n"

    def upload(sample: str, name: str) -> str:
        body = (run + (ROOT / "samples" / sample).read_text(encoding="utf-8")).encode()
        s3.put_object(Bucket=out["bucket"], Key=f"incoming/{name}", Body=body)
        return hashlib.sha256(body).hexdigest()

    def fetch(document_id: str) -> dict | None:
        url = f"{out['api_url']}/documents/{document_id}"
        status, body = get(url, signed_headers(session, url, out["region"]))
        if status not in (200, 404):
            raise SystemExit(f"FAILED: the API answered {status}")
        return body if status == 200 else None

    status, _ = get(f"{out['api_url']}/documents/any")
    assert status == 403, f"an unsigned call must get 403, got {status}"
    print("ok  the API refuses an unsigned call")

    valid_id = upload("nota-valida.txt", "smoke-valid.txt")
    invalid_id = upload("nota-invalida.txt", "smoke-invalid.txt")
    first = wait_for(lambda: fetch(valid_id), 60)
    assert first["status"] == "VALID", first
    print("ok  valid document stored:", first["fields"])
    invalid = wait_for(lambda: fetch(invalid_id), 60)
    assert invalid["status"] == "INVALID", invalid
    print("ok  invalid document stored:", invalid["reasons"])

    upload("nota-valida.txt", "smoke-valid-copy.txt")
    time.sleep(20)  # a duplicate leaves no trace in the table, so give it time to be processed
    assert fetch(valid_id) == first, "the repeated document changed the record"
    print("ok  the same content under another name did not change the record")

    if args.dlq:
        name = "ApproximateNumberOfMessages"

        def dead_letters() -> int:
            reply = sqs.get_queue_attributes(QueueUrl=out["dead_letter_queue_url"], AttributeNames=[name])
            return int(reply["Attributes"][name])

        before = dead_letters()  # an older message in there must not count as this one
        sqs.send_message(QueueUrl=out["queue_url"], MessageBody="not json: smoke test")
        print("..  broken message sent; 5 attempts, 3 minutes apart")
        wait_for(lambda: dead_letters() > before, 25 * 60, every=30)
        print("ok  the message is in the dead-letter queue; the alarm email should arrive in minutes")


if __name__ == "__main__":
    main()
