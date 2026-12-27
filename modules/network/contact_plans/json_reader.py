"""Reader for the repository's canonical JSON contact-plan formats."""

from __future__ import annotations

import json

from modules.domain import ContactSnapshot
from modules.network.cgr.exceptions import ContactPlanFormatError

from .base import ContactPlanFormat, ContactPlanReader
from .schema import parse_contact_plan_payload


class JsonContactPlanReader(ContactPlanReader):
    format = ContactPlanFormat.JSON

    def parse(self, text: str) -> tuple[ContactSnapshot, ...]:
        try:
            payload = json.loads(text.lstrip("\ufeff"))
        except json.JSONDecodeError as exc:
            raise ContactPlanFormatError(f"Invalid contact plan JSON: {exc}") from exc
        return tuple(entry.to_snapshot() for entry in parse_contact_plan_payload(payload))
