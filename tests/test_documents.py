from datetime import date
from decimal import Decimal

import pytest

from triage.documents import INVALID, VALID, is_valid_cnpj, parse_brl, validate

TODAY = date(2026, 12, 31)
GOOD = {
    "numero": "2026-0042",
    "emitente": "Oficina Exemplo Ltda",
    "cnpj": "11.222.333/0001-81",
    "data_emissao": "15/12/2026",
    "valor_total": "R$ 1.234,56",
}


def test_valid_document_gets_typed_fields():
    verdict = validate(GOOD, TODAY)
    assert verdict.status == VALID and verdict.reasons == []
    assert verdict.fields == {
        "numero": "2026-0042",
        "emitente": "Oficina Exemplo Ltda",
        "cnpj": "11222333000181",
        "data_emissao": "2026-12-15",
        "valor_total": Decimal("1234.56"),
    }


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("emitente", None, "missing field: emitente"),
        ("cnpj", "11.222.333/0001-99", "cnpj: wrong check digits or format"),
        ("data_emissao", "31/02/2026", "data_emissao: not a dd/mm/yyyy date"),
        ("data_emissao", "01/01/2027", "data_emissao: in the future"),
        ("valor_total", "1,234.56", "valor_total: not an amount in reais"),
        ("valor_total", "R$ 0,00", "valor_total: must be greater than zero"),
        ("valor_total", "9" * 39, "valor_total: too large to be real"),
    ],
)
def test_each_rule_reports_its_reason(field, value, reason):
    verdict = validate({**GOOD, field: value}, TODAY)
    assert verdict.status == INVALID
    assert verdict.reasons == [reason]


def test_every_problem_is_listed_at_once():
    assert len(validate({}, TODAY).reasons) == 5


@pytest.mark.parametrize(
    ("cnpj", "expected"),
    [
        ("11222333000181", True),
        ("12ABC34501DE35", True),  # example of the alphanumeric format
        ("12ABC34501DE36", False),
        ("00000000000000", False),
        ("1122233300018", False),
        ("1122233300018X", False),
    ],
)
def test_cnpj_check_digits(cnpj, expected):
    assert is_valid_cnpj(cnpj) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("R$ 1.234,56", Decimal("1234.56")),
        ("1234,56", Decimal("1234.56")),
        ("R$ 10", Decimal("10.00")),
        ("1.23,00", None),
        ("-5,00", None),
    ],
)
def test_brazilian_amounts(text, expected):
    assert parse_brl(text) == expected
