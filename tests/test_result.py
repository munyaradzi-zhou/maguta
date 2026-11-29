from datetime import date

import pytest
from pydantic import ValidationError

from maguta.core import Period, Result


def _result(**overrides: object) -> Result:
    fields: dict[str, object] = {
        "indicator": "price.maize_grain.retail",
        "value": 0.42,
        "unit": "USD/kg",
        "period": Period(start=date(2026, 3, 1), end=date(2026, 3, 31)),
        "location": "ZW1001",
        "method": "test@1",
        "inputs": ("snp_0123456789abcdef",),
    }
    fields.update(overrides)
    return Result.model_validate(fields)


def test_output_id_is_deterministic() -> None:
    assert _result().output_id == _result().output_id


def test_output_id_has_prefix_and_length() -> None:
    oid = _result().output_id
    assert oid.startswith("res_")
    assert len(oid) == len("res_") + 16


@pytest.mark.parametrize(
    "override",
    [
        {"value": 0.43},
        {"unit": "ZWG/kg"},
        {"location": "ZW1002"},
        {"method": "test@2"},
        {"inputs": ("snp_ffffffffffffffff",)},
        {"period": Period(start=date(2026, 4, 1), end=date(2026, 4, 30))},
    ],
)
def test_output_id_changes_with_any_field(override: dict[str, object]) -> None:
    assert _result(**override).output_id != _result().output_id


def test_result_is_immutable() -> None:
    result = _result()
    with pytest.raises(ValidationError):
        result.value = 1.0  # type: ignore[misc]


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_values_rejected(bad: float) -> None:
    with pytest.raises(ValidationError, match="finite"):
        _result(value=bad)


@pytest.mark.parametrize("pcode", ["zw10", "Zimbabwe", "ZW-10", ""])
def test_invalid_pcode_rejected(pcode: str) -> None:
    with pytest.raises(ValidationError):
        _result(location=pcode)


def test_inputs_required() -> None:
    with pytest.raises(ValidationError):
        _result(inputs=())


def test_unknown_fields_rejected() -> None:
    with pytest.raises(ValidationError):
        _result(confidence=0.9)


def test_period_order_enforced() -> None:
    with pytest.raises(ValidationError, match="precedes"):
        Period(start=date(2026, 3, 31), end=date(2026, 3, 1))


def test_output_id_survives_json_round_trip() -> None:
    original = _result()
    payload = original.model_dump(mode="json", exclude={"output_id"})
    assert Result.model_validate(payload).output_id == original.output_id
