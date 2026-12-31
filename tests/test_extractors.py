"""The Bedrock extractor runs against a stubbed client: no call leaves the machine, no cost."""

import json

import boto3
import pytest
from botocore.stub import ANY, Stubber

from triage.documents import FIELDS
from triage.extractors import DEFAULT_MODEL, BedrockExtractor, ExtractionError, RuleExtractor, build_extractor


def test_rules_read_labels_with_or_without_accents():
    text = "NUMERO: 7\nRazão Social: Loja: Centro\r\nCNPJ : 11.222.333/0001-81\nData emissao: 01/02/2026\n"
    assert RuleExtractor().extract(text) == {
        "numero": "7",
        "emitente": "Loja: Centro",
        "cnpj": "11.222.333/0001-81",
        "data_emissao": "01/02/2026",
        "valor_total": None,
    }


def test_rules_do_not_take_the_next_line_when_a_value_is_empty():
    assert RuleExtractor().extract("Emitente:\nCNPJ: 1")["emitente"] is None


@pytest.fixture
def bedrock():
    client = boto3.client(
        "bedrock-runtime",
        region_name="us-east-1",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    )
    with Stubber(client) as stubber:
        yield client, stubber


def reply(*blocks):
    return {
        "output": {"message": {"role": "assistant", "content": list(blocks)}},
        "stopReason": "end_turn",
        "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
        "metrics": {"latencyMs": 1},
    }


REQUEST = {
    "modelId": DEFAULT_MODEL,
    "messages": ANY,
    "inferenceConfig": ANY,
    "additionalModelRequestFields": {"thinking": {"type": "disabled"}},
}


def test_bedrock_answer_becomes_fields(bedrock):
    client, stubber = bedrock
    thinking = {"reasoningContent": {"reasoningText": {"text": "..."}}}
    answer = {"text": 'Here it is:\n```json\n{"numero": 42, "emitente": "Loja", "extra": "x"}\n```'}
    stubber.add_response("converse", reply(thinking, answer), REQUEST)
    fields = BedrockExtractor(client).extract("any text")
    assert set(fields) == set(FIELDS)
    assert (fields["numero"], fields["emitente"], fields["cnpj"]) == ("42", "Loja", None)


def test_bedrock_answer_without_json_is_a_processing_failure(bedrock):
    client, stubber = bedrock
    stubber.add_response("converse", reply({"text": "I cannot help with that."}), REQUEST)
    with pytest.raises(ExtractionError):
        BedrockExtractor(client).extract("any text")


def test_prompt_survives_braces_in_the_document(bedrock):
    client, stubber = bedrock
    stubber.add_response("converse", reply({"text": json.dumps({"numero": "1"})}), REQUEST)
    assert BedrockExtractor(client).extract("{numero} {}")["numero"] == "1"


def test_unknown_extractor_is_refused():
    with pytest.raises(ValueError, match="unknown extractor"):
        build_extractor("magic")
