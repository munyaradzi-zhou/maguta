"""The ``Result`` contract: the only way a figure may enter a Maguta answer or brief.

Every number shown to a user must be a ``Result`` produced by deterministic code. Its
``output_id`` is derived from its content, so the same computation over the same inputs
always yields the same id. That property is what makes provenance replay checkable.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import date
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

# OCHA P-codes: ISO alpha 2 country code, then digits per admin level (ZW, ZW10, ZW1001).
PCODE_PATTERN = r"^[A-Z]{2}[0-9]*$"
OUTPUT_ID_PREFIX = "res_"
_ID_HEX_LEN = 16


class Period(BaseModel):
    """Closed date interval a figure refers to."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    start: date
    end: date

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.end < self.start:
            msg = f"period end {self.end} precedes start {self.start}"
            raise ValueError(msg)
        return self


class Result(BaseModel):
    """An immutable, self identifying computed figure."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    indicator: str = Field(
        min_length=1, description="Indicator key, e.g. 'price.maize_grain.retail'."
    )
    value: float
    unit: str = Field(
        min_length=1, description="Unit including currency where relevant, e.g. 'USD/kg'."
    )
    period: Period
    location: str = Field(pattern=PCODE_PATTERN, description="OCHA P-code.")
    method: str = Field(min_length=1, description="Producing function and version, e.g. 'alps@1'.")
    inputs: tuple[str, ...] = Field(
        min_length=1, description="Snapshot ids or output ids this figure was computed from."
    )

    @field_validator("value")
    @classmethod
    def _finite(cls, v: float) -> float:
        if not math.isfinite(v):
            msg = "value must be a finite number"
            raise ValueError(msg)
        return v

    @computed_field  # type: ignore[prop-decorator]
    @property
    def output_id(self) -> str:
        """Content derived id: sha256 over the canonical JSON of every other field."""
        payload = self.model_dump(mode="json", exclude={"output_id"})
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return OUTPUT_ID_PREFIX + digest[:_ID_HEX_LEN]
