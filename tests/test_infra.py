"""Contract between the code and the Terraform files: what breaks only after a deploy.

This reads the files; it does not replace `terraform validate`, which runs in CI.
"""

import importlib
import json
import re

from infra_reader import ROOT, app_blocks, app_resource


def test_handlers_exist():
    for name in ("consumer", "api"):
        module, function = app_resource("aws_lambda_function", name)["handler"].rsplit(".", 1)
        assert callable(getattr(importlib.import_module(module), function))


def test_every_environment_variable_the_code_reads_is_set():
    for name in ("consumer", "api"):
        source = (ROOT / "src" / "triage" / f"{name}.py").read_text(encoding="utf-8")
        read = set(re.findall(r'os\.environ(?:\.get\(|\[)"(\w+)"', source))
        assert read == set(app_resource("aws_lambda_function", name)["environment"][0]["variables"])


def test_queue_timing_follows_the_aws_recommendation():
    timeout = app_resource("aws_lambda_function", "consumer")["timeout"]
    assert app_resource("aws_sqs_queue", "documents")["visibility_timeout_seconds"] >= 6 * timeout


def test_partial_batch_responses_are_on():
    mapping = app_resource("aws_lambda_event_source_mapping", "documents")
    assert mapping["function_response_types"] == ["ReportBatchItemFailures"]


def test_no_route_is_public():
    routes = [body for (kind, _), body in app_blocks("resource").items() if kind == "aws_apigatewayv2_route"]
    assert routes and all(route["authorization_type"] == "AWS_IAM" for route in routes)


def test_function_roles_have_no_wildcards():
    for name in ("consumer", "api"):
        for statement in app_blocks("data")["aws_iam_policy_document", name]["statement"]:
            assert not any("*" in action for action in statement["actions"])
            assert "*" not in statement["resources"]


def as_list(value):
    return value if isinstance(value, list) else [value]


def test_deployer_policy_stays_inside_the_project():
    text = (ROOT / "infra" / "deployer-policy.json").read_text(encoding="utf-8")
    policy = json.loads(text)
    assert len(json.dumps(policy, separators=(",", ":"))) <= 10240  # limit of the inline policies of a role
    for statement in policy["Statement"]:
        actions = as_list(statement["Action"])
        assert not any(action.endswith(":*") for action in actions), statement["Sid"]
        if statement["Resource"] == "*":  # narrowed by a condition, or a plain listing call
            assert "Condition" in statement or actions == ["logs:DescribeLogGroups"], statement["Sid"]


def test_deployer_policy_and_application_use_the_same_region():
    policy = (ROOT / "infra" / "deployer-policy.json").read_text(encoding="utf-8")
    assert set(re.findall(r"[a-z]{2}-[a-z]+-\d", policy)) == {app_blocks("variable")["region", "default"]}


def test_deployer_cannot_edit_its_own_role():
    access = (ROOT / "infra" / "access" / "main.tf").read_text(encoding="utf-8")
    name = re.search(r'resource "aws_iam_role" "deployer" \{\s+name\s+= "([^"]+)"', access)[1]
    assert not name.startswith("triage-docs")
