"""Automated anonymization boundary (Phase 4 resolved open question 4).

Any OpenRouter call that narrates a user's own financial data (goal-gap
health checks, future co-pilot queries) must build its payload as a subclass
of `AnonymizedPayload` rather than a raw dict — `ai_client.complete_anonymized_json`
only accepts this type. This is deliberately stricter than code-review
discipline: constructing a payload with a `Decimal` field or a PAN/email-
shaped string raises at construction time, before anything reaches the
network.

This does not apply to document-extraction calls (e.g. the eCAS AI fallback
parser) that legitimately need to see redacted statement text — those keep
using `ai_client.complete_json` with a plain string.
"""

import re
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, model_validator

_PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
_EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


class AnonymizationError(ValueError):
    pass


def _check_value(field_path: str, value: object) -> None:
    if isinstance(value, Decimal):
        raise AnonymizationError(
            f"{field_path}: raw Decimal values are not allowed in an AnonymizedPayload — "
            "convert to a percentage/ratio float before sending it to the AI layer"
        )
    if isinstance(value, str):
        if _PAN_RE.search(value) or _EMAIL_RE.search(value):
            raise AnonymizationError(f"{field_path}: looks like a PAN or email address — not allowed in an AnonymizedPayload")
    elif isinstance(value, dict):
        for k, v in value.items():
            _check_value(f"{field_path}.{k}", v)
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            _check_value(f"{field_path}[{i}]", v)


class AnonymizedPayload(BaseModel):
    """Base class for any payload sent to the AI layer about a user's own
    portfolio. Subclasses declare only percentage/ratio/enum/label fields."""

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _enforce_boundary(self) -> "AnonymizedPayload":
        for field_name, value in self.__dict__.items():
            _check_value(field_name, value)
        return self
