from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, FiniteFloat, model_validator

Name = Annotated[str, Field(min_length=1, max_length=100)]
Metric = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,49}$")]


class EquipmentIn(BaseModel):
    name: Name
    kind: Annotated[str, Field(min_length=1, max_length=50)]
    location: Name


class EquipmentOut(EquipmentIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime


class ReadingIn(BaseModel):
    equipment_id: int
    metric: Metric
    value: FiniteFloat
    recorded_at: AwareDatetime | None = None


class ReadingBatch(BaseModel):
    readings: Annotated[list[ReadingIn], Field(min_length=1, max_length=1000)]


class ReadingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    metric: str
    value: float
    recorded_at: datetime


class IngestResult(BaseModel):
    accepted: int
    alerts_opened: int
    alerts_resolved: int


class RuleIn(BaseModel):
    metric: Metric
    condition: Literal["above", "below", "anomaly"]
    threshold: FiniteFloat
    consecutive: Annotated[int, Field(ge=1, le=20)] = 3

    @model_validator(mode="after")
    def anomaly_needs_positive_threshold(self):
        if self.condition == "anomaly" and self.threshold <= 0:
            raise ValueError("anomaly threshold is a number of standard deviations, so above 0")
        return self


class RuleOut(RuleIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    equipment_id: int


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rule_id: int
    equipment_id: int
    message: str
    opened_at: datetime
    resolved_at: datetime | None


class MetricSummary(BaseModel):
    metric: str
    count: int
    minimum: float
    maximum: float
    average: float
