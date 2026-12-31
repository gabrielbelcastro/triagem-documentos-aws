"""Validation rules. Pure functions: no AWS, no clock, no network.

Whatever extracted the fields (regular expressions or a language model), they go through the
same rules here before anything is stored.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

FIELDS = ("numero", "emitente", "cnpj", "data_emissao", "valor_total")

VALID = "VALID"
INVALID = "INVALID"

# No invoice gets near it, and DynamoDB refuses numbers with more than 38 digits.
MAX_AMOUNT = Decimal("999999999999.99")

_CNPJ_WEIGHTS = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)


@dataclass
class Verdict:
    status: str
    fields: dict[str, str | Decimal] = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)


def is_valid_cnpj(cnpj: str) -> bool:
    """Check digits of a CNPJ, including the alphanumeric format issued since July 2026.

    Each character is worth its ASCII code minus 48, so digits keep their usual value.
    """
    if not re.fullmatch(r"[0-9A-Z]{12}[0-9]{2}", cnpj) or len(set(cnpj)) == 1:
        return False
    for size in (12, 13):
        weights = _CNPJ_WEIGHTS[-size:]
        total = sum((ord(c) - 48) * w for c, w in zip(cnpj[:size], weights, strict=True))
        rest = total % 11
        if int(cnpj[size]) != (0 if rest < 2 else 11 - rest):
            return False
    return True


def parse_brl(text: str) -> Decimal | None:
    """'R$ 1.234,56' -> Decimal('1234.56'); None when it is not a Brazilian amount."""
    match = re.fullmatch(r"(?:R\$\s*)?(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{2}))?", text.strip())
    if not match:
        return None
    try:
        return Decimal(match[1].replace(".", "") + "." + (match[2] or "00"))
    except InvalidOperation:  # pragma: no cover - the pattern only lets digits through
        return None


def parse_date(text: str) -> date | None:
    try:
        return datetime.strptime(text.strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def validate(raw: dict[str, str | None], today: date) -> Verdict:
    """Turn raw strings into typed fields, listing every problem found (not just the first)."""
    values = {name: (raw.get(name) or "").strip() for name in FIELDS}
    reasons = [f"missing field: {name}" for name in FIELDS if not values[name]]
    fields: dict[str, str | Decimal] = {n: values[n] for n in ("numero", "emitente") if values[n]}

    if values["cnpj"]:
        cnpj = re.sub(r"[.\-/\s]", "", values["cnpj"]).upper()
        if is_valid_cnpj(cnpj):
            fields["cnpj"] = cnpj
        else:
            reasons.append("cnpj: wrong check digits or format")

    if values["data_emissao"]:
        issued = parse_date(values["data_emissao"])
        if issued is None:
            reasons.append("data_emissao: not a dd/mm/yyyy date")
        elif issued > today:
            reasons.append("data_emissao: in the future")
        else:
            fields["data_emissao"] = issued.isoformat()

    if values["valor_total"]:
        amount = parse_brl(values["valor_total"])
        if amount is None:
            reasons.append("valor_total: not an amount in reais")
        elif amount <= 0:
            reasons.append("valor_total: must be greater than zero")
        elif amount > MAX_AMOUNT:
            reasons.append("valor_total: too large to be real")
        else:
            fields["valor_total"] = amount

    return Verdict(INVALID if reasons else VALID, fields, reasons)
