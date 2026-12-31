"""Reads infra/app/*.tf so the tests use the deployed values instead of a second copy of them."""

import re
from functools import cache
from pathlib import Path
from typing import Any

import hcl2

ROOT = Path(__file__).parent.parent
APP = ROOT / "infra" / "app"


def _clean(value: Any) -> Any:
    """Drop the quotes and markers python-hcl2 keeps around names and strings."""
    if isinstance(value, dict):
        return {_clean(k): _clean(v) for k, v in value.items() if not k.startswith("__")}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, str):
        return value.removeprefix('"').removesuffix('"')
    return value


@cache
def app_blocks(kind: str) -> dict[tuple[str, str], dict[str, Any]]:
    """{(type, name): body} for every resource or data block of the application stack."""
    found = {}
    for path in APP.glob("*.tf"):
        for block in _clean(hcl2.loads(path.read_text(encoding="utf-8"))).get(kind, []):
            for block_type, named in block.items():
                for name, body in named.items():
                    found[block_type, name] = body
    return found


def app_resource(block_type: str, name: str) -> dict[str, Any]:
    return app_blocks("resource")[block_type, name]


def redrive_max_receive_count() -> int:
    policy = app_resource("aws_sqs_queue", "documents")["redrive_policy"]
    return int(re.search(r"maxReceiveCount\s*=\s*(\d+)", policy)[1])
