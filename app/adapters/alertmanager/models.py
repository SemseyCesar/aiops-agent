"""Alertmanager's standard webhook v4 wire format.

See https://prometheus.io/docs/alerting/latest/configuration/#webhook_config.
Unknown fields are ignored to allow additive changes within webhook version 4.
"""

import re
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, field_validator


AlertStatus = Literal["firing", "resolved"]
_RFC3339 = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?(?:[Zz]|[+-][0-9]{2}:[0-9]{2})"
)


class AlertmanagerAlert(BaseModel):
    status: AlertStatus
    labels: dict[str, str]
    annotations: dict[str, str]
    starts_at: AwareDatetime = Field(alias="startsAt")
    ends_at: AwareDatetime = Field(alias="endsAt")
    generator_url: str = Field(alias="generatorURL")
    fingerprint: str = Field(min_length=1)

    @field_validator("starts_at", "ends_at", mode="before")
    @classmethod
    def require_timestamp_string(cls, value: object) -> object:
        if not isinstance(value, str) or not _RFC3339.fullmatch(value):
            raise ValueError("Alert timestamps must be RFC3339 strings")
        return value


class AlertmanagerNotification(BaseModel):
    version: Literal["4"]
    group_key: str = Field(alias="groupKey", min_length=1)
    truncated_alerts: int = Field(alias="truncatedAlerts", ge=0, strict=True)
    status: AlertStatus
    receiver: str
    group_labels: dict[str, str] = Field(alias="groupLabels")
    common_labels: dict[str, str] = Field(alias="commonLabels")
    common_annotations: dict[str, str] = Field(alias="commonAnnotations")
    external_url: str = Field(alias="externalURL")
    alerts: list[AlertmanagerAlert]

