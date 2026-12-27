"""Validation schema shared by contact-plan readers and legacy CGR loading."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, model_validator

from modules.domain import ContactSnapshot
from modules.network.cgr.exceptions import ContactPlanFormatError, ContactPlanValidationError


class ContactPlanEntry(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    # Seconds may be fractional; in particular, LEO propagation is subsecond.
    start: int | float = Field(allow_inf_nan=False)
    end: int | float = Field(allow_inf_nan=False)
    frm: int = Field(alias="from")
    to: int
    rate: int
    owlt: int | float = Field(default=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_business_rules(self) -> ContactPlanEntry:
        if self.end <= self.start:
            raise ValueError("'end' must be greater than 'start'")
        if self.rate <= 0:
            raise ValueError("'rate' must be greater than 0")
        if self.frm == self.to:
            raise ValueError("'from' and 'to' must be different")
        if self.owlt < 0:
            raise ValueError("'owlt' must be greater than or equal to 0")
        return self

    def to_snapshot(self) -> ContactSnapshot:
        return ContactSnapshot(
            frm=self.frm,
            to=self.to,
            start=self.start,
            end=self.end,
            rate=self.rate,
            owlt=self.owlt,
        )


class ContactPlanDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contacts: list[ContactPlanEntry]


def parse_contact_plan_payload(payload: Any) -> tuple[ContactPlanEntry, ...]:
    try:
        if isinstance(payload, dict):
            contacts = ContactPlanDocument.model_validate(payload).contacts
        elif isinstance(payload, list):
            contacts = TypeAdapter(list[ContactPlanEntry]).validate_python(payload)
        else:
            raise ContactPlanFormatError(
                "Invalid contact plan JSON format: expected a list or an object with 'contacts'."
            )
    except ValidationError as exc:
        raise ContactPlanValidationError(f"Invalid contact plan JSON: {exc}") from exc
    return tuple(contacts)
