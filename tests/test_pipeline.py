"""End to end on the simulated AWS: upload -> notification -> queue -> consumer -> table."""

from decimal import Decimal

from conftest import VALID_NOTE

from triage import consumer
from triage.store import DocumentStore


class FakeAI:
    """Takes the place of the paid extractor: scripted answers, and it counts the calls."""

    name = "fake"

    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer or {}, error, 0

    def extract(self, text):
        self.calls += 1
        if self.error:
            raise self.error
        return self.answer


def use_extractor(monkeypatch, world, extractor):
    monkeypatch.setattr(consumer, "get_triage", lambda: consumer.Triage(world.s3, world.store, extractor))


def test_happy_path(world):
    world.upload("nota março.txt", VALID_NOTE)  # space and accent: the key arrives URL-encoded
    world.run_trigger()

    [item] = world.items()
    assert item["status"] == "VALID"
    assert item["fields"]["valor_total"] == Decimal("1234.56")
    assert item["source_key"] == "incoming/nota março.txt"
    assert world.depth(world.queue_url) == world.depth(world.dlq_url) == 0


def test_invalid_document_is_stored_with_reasons_and_not_retried(world):
    world.upload("nota.txt", VALID_NOTE.replace("0001-81", "0001-99"))
    assert world.run_trigger() == 1

    [item] = world.items()
    assert item["status"] == "INVALID"
    assert item["reasons"] == ["cnpj: wrong check digits or format"]
    assert world.depth(world.dlq_url) == 0


def test_binary_and_oversized_files_are_invalid(world):
    world.upload("foto.txt", b"\xff\xd8\xff\xe0")
    world.upload("grande.txt", b"a" * (consumer.MAX_BYTES + 1))
    world.run_trigger()
    reasons = sorted(item["reasons"][0] for item in world.items())
    assert reasons == [f"file larger than {consumer.MAX_BYTES} bytes", "not a UTF-8 text file"]


def test_repeated_event_keeps_one_record_and_pays_once(world, monkeypatch):
    fake = FakeAI(answer={"numero": "1"})
    use_extractor(monkeypatch, world, fake)
    world.upload("nota.txt", VALID_NOTE)
    body = world.sqs.receive_message(QueueUrl=world.queue_url)["Messages"][0]["Body"]
    world.sqs.send_message(QueueUrl=world.queue_url, MessageBody=body)  # SQS delivering it again
    world.upload("copia.txt", VALID_NOTE)  # and the user sending the same file under another name
    world.run_trigger()

    assert len(world.items()) == 1
    assert fake.calls == 1


def test_two_workers_racing_store_one_record(world, monkeypatch):
    # Both checked before either wrote: only the conditional write can stop the second one.
    monkeypatch.setattr(DocumentStore, "exists", lambda self, document_id: False)
    world.upload("nota.txt", VALID_NOTE)
    triage = consumer.get_triage()
    outcomes = [triage.process(world.bucket, "incoming/nota.txt") for _ in range(2)]
    assert outcomes == ["VALID", "DUPLICATE"]
    assert len(world.items()) == 1


def test_persistent_failure_reaches_the_dead_letter_queue(world, monkeypatch):
    fake = FakeAI(error=TimeoutError("model unavailable"))
    use_extractor(monkeypatch, world, fake)
    world.upload("nota.txt", VALID_NOTE)
    world.run_trigger()

    assert fake.calls == world.max_receives
    assert world.items() == []
    assert world.depth(world.queue_url) == 0
    assert world.depth(world.dlq_url) == 1


def test_one_bad_message_does_not_hold_the_rest_of_the_batch(world):
    world.sqs.send_message(QueueUrl=world.queue_url, MessageBody="not json")
    world.upload("nota.txt", VALID_NOTE)
    world.run_trigger()
    assert [item["status"] for item in world.items()] == ["VALID"]
    assert world.depth(world.dlq_url) == 1


def test_s3_test_event_is_ignored(world):
    body = '{"Service":"Amazon S3","Event":"s3:TestEvent","Bucket":"b"}'
    world.sqs.send_message(QueueUrl=world.queue_url, MessageBody=body)
    assert world.run_trigger() == 1
    assert world.depth(world.dlq_url) == 0


def test_document_content_never_reaches_the_log(world, caplog):
    world.upload("nota.txt", VALID_NOTE)
    world.run_trigger()
    log = "\n".join(str(vars(record)) for record in caplog.records)
    assert "document processed" in log
    assert "Oficina" not in log and "11222333000181" not in log
