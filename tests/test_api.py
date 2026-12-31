import json

import pytest
from conftest import CONTEXT, VALID_NOTE

from triage import api


def get(path, **params):
    event = {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "headers": {},
        "queryStringParameters": params or None,
        "requestContext": {"http": {"method": "GET", "path": path}, "stage": "$default"},
    }
    response = api.handler(event, CONTEXT)
    return response["statusCode"], json.loads(response["body"])


@pytest.fixture
def loaded(world):
    world.upload("boa.txt", VALID_NOTE)
    world.upload("ruim.txt", "Número: 1")
    world.run_trigger()
    return world


def test_lists_by_status_and_reads_by_id(loaded):
    code, body = get("/documents", status="valid")
    assert code == 200
    [document] = body["documents"]
    assert document["fields"]["valor_total"] == "1234.56"  # text, not a float
    assert get(f"/documents/{document['document_id']}") == (200, document)


def test_newest_first_and_limited(world):
    for number in range(3):
        world.upload(f"{number}.txt", f"Número: {number}")
        world.run_trigger()
    _, body = get("/documents", status="INVALID", limit="2")
    assert [d["fields"]["numero"] for d in body["documents"]] == ["2", "1"]


def test_unknown_id_is_404(world):
    assert get("/documents/nope")[0] == 404


@pytest.mark.parametrize(
    "params", [{}, {"status": "ALL"}, {"status": "VALID", "limit": "0"}, {"status": "VALID", "limit": "x"}]
)
def test_bad_parameters_are_400(world, params):
    assert get("/documents", **params)[0] == 400
