"""Strict request models (SDD 7.1, layer 2).

Every request body is validated here before any SQL runs (Req 6.4.2). The models mirror the
schemas in api/openapi.yaml: unknown fields are rejected, numbers must be JSON numbers (never
strings or booleans) and finite, and every failure names the offending field.
"""
from __future__ import annotations

import re
import uuid
from typing import Annotated, Any, Optional

from pydantic import (
    BaseModel, BeforeValidator, ConfigDict, Field, ValidationError, create_model, field_validator,
)

from .errors import ValidationFailed
from .features import AT_MOST_ONE, FEATURE_ORDER, NON_NEGATIVE

STRICT = ConfigDict(strict=True, extra="forbid")

USER_ID_MAX = 2_147_483_647           # INT in MySQL, int32 in the contract
STROKE_ID_MAX = 9_223_372_036_854_775_807
EPOCH_MS_MAX = 253_402_300_799_999    # 9999-12-31T23:59:59.999Z, the last value DATETIME can hold
FLOAT32_MAX = 3.4028234663852886e38   # touch_points.x/y/pressure/size/orientation are FLOAT
USE_CASE_PATTERN = r"^[a-z][a-z0-9-]{1,31}$"


def _integral(value: Any) -> Any:
    """JSON Schema treats 1.0 as an integer, and the app sends Java doubles (0.0), so accept a
    float with no fractional part. Booleans are not integers."""
    if isinstance(value, bool):
        raise ValueError("must be an integer, not a boolean")
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


JsonInt = Annotated[int, BeforeValidator(_integral)]
Finite = Annotated[float, Field(allow_inf_nan=False)]
Float32 = Annotated[float, Field(allow_inf_nan=False, ge=-FLOAT32_MAX, le=FLOAT32_MAX)]
UserIdValue = Annotated[JsonInt, Field(ge=1, le=USER_ID_MAX)]
EpochMillis = Annotated[JsonInt, Field(ge=0, le=EPOCH_MS_MAX)]
UseCaseName = Annotated[str, Field(pattern=USE_CASE_PATTERN)]


def _feature_field(name: str) -> tuple[Any, Any]:
    if name == "phoneOrientation":
        return Annotated[JsonInt, Field(ge=0, le=3)], ...
    return Annotated[float, Field(allow_inf_nan=False,
                                  ge=0 if name in NON_NEGATIVE else None,
                                  le=1 if name in AT_MOST_ONE else None)], ...


FeatureVector = create_model(
    "FeatureVector",
    __config__=STRICT,
    **{name: _feature_field(name) for name in FEATURE_ORDER},
)


class UserRegistration(BaseModel):
    model_config = STRICT
    userId: UserIdValue


class TouchPoint(BaseModel):
    model_config = STRICT
    x: Float32
    y: Float32
    t: Annotated[float, Field(allow_inf_nan=False, ge=0)]
    pressure: Float32
    size: Float32
    orientation: Float32


class StrokeInput(BaseModel):
    model_config = STRICT
    clientStrokeId: uuid.UUID
    useCase: UseCaseName
    startTime: EpochMillis
    endTime: EpochMillis
    deviceModel: Optional[Annotated[str, Field(max_length=64)]] = None
    sessionTag: Optional[Annotated[str, Field(min_length=1, max_length=64)]] = None
    swiperLabel: Optional[Annotated[str, Field(min_length=1, max_length=64)]] = None
    features: FeatureVector  # type: ignore[valid-type]
    points: Annotated[list[TouchPoint], Field(min_length=4, max_length=10_000)]

    @field_validator("deviceModel", "sessionTag", "swiperLabel", mode="before")
    @classmethod
    def _no_null_device_model(cls, value: Any) -> Any:
        # The contract types these as strings: omit them rather than send null.
        if value is None:
            raise ValueError("must be a string; omit the field instead of sending null")
        return value

    @field_validator("endTime")
    @classmethod
    def _end_after_start(cls, value: int, info) -> int:
        start = info.data.get("startTime")
        if start is not None and value < start:
            raise ValueError("must be greater than or equal to startTime")
        return value


class LockReport(BaseModel):
    """A session lock and the strokes in its window (D13)."""
    model_config = STRICT
    clientLockId: uuid.UUID
    sessionTag: Annotated[str, Field(min_length=1, max_length=64)]
    k: Annotated[JsonInt, Field(ge=1, le=50)]
    n: Annotated[JsonInt, Field(ge=1, le=50)]
    lockedAt: EpochMillis
    clientStrokeIds: Annotated[list[uuid.UUID], Field(min_length=1, max_length=50)]

    @field_validator("n")
    @classmethod
    def _n_at_least_k(cls, value: int, info) -> int:
        k = info.data.get("k")
        if k is not None and k > value:
            raise ValueError("must be greater than or equal to k")
        return value

    @field_validator("clientStrokeIds")
    @classmethod
    def _unique(cls, value: list) -> list:
        if len(set(value)) != len(value):
            raise ValueError("must not repeat a stroke ID")
        return value


class AuthenticationRequest(BaseModel):
    model_config = STRICT
    features: FeatureVector  # type: ignore[valid-type]
    clientStrokeId: Optional[uuid.UUID] = None
    sessionTag: Optional[Annotated[str, Field(max_length=64)]] = None
    clientSequence: Optional[Annotated[JsonInt, Field(ge=0, le=STROKE_ID_MAX)]] = None
    swiperLabel: Optional[Annotated[str, Field(max_length=64)]] = None


# ---------------------------------------------------------------- parsing helpers

def field_path(loc: tuple) -> str:
    """('features', 'startX') -> 'features.startX'; () -> 'body'."""
    return ".".join(str(part) for part in loc) if loc else "body"


def parse_body(model: type[BaseModel], raw: bytes) -> BaseModel:
    """Validate a JSON request body, or raise ValidationFailed naming the first bad field."""
    try:
        return model.model_validate_json(raw or b"")
    except ValidationError as exc:
        err = exc.errors(include_url=False)[0]
        field = field_path(err["loc"])
        message = "request body must be a JSON object" if err["type"] in ("json_invalid", "model_type") \
            else err["msg"]
        raise ValidationFailed(f"{field}: {message}", field=field) from None


_POSITIVE_INT = re.compile(r"[1-9][0-9]{0,18}")


def parse_positive_id(raw: str, field: str, maximum: int) -> int:
    """Path IDs: digits only, no sign, no leading zero, within range (Req 9.3.3)."""
    if not _POSITIVE_INT.fullmatch(raw) or int(raw) > maximum:
        raise ValidationFailed(f"{field}: must be a positive integer up to {maximum}", field=field)
    return int(raw)


def parse_bool(raw: Optional[str], field: str) -> bool:
    if raw is None:
        return False
    if raw in ("true", "false"):
        return raw == "true"
    raise ValidationFailed(f"{field}: must be true or false", field=field)


def parse_use_case(raw: Optional[str], field: str = "useCase") -> Optional[str]:
    if raw is None:
        return None
    if not re.fullmatch(USE_CASE_PATTERN, raw):
        raise ValidationFailed(f"{field}: not a valid use case name", field=field)
    return raw
