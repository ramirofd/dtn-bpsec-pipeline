"""Pluggable readers for external contact-plan formats."""

from .base import ContactPlanFormat, ContactPlanReader
from .ion_reader import (
    IonContactPlanError,
    IonContactPlanReader,
    convert_ion_contact_plan,
    parse_ion_contact_plan,
)
from .json_reader import JsonContactPlanReader
from .registry import (
    CONTACT_PLAN_READER_REGISTRY,
    DEFAULT_CONTACT_PLAN_READERS,
    detect_contact_plan_format,
    get_contact_plan_reader,
    load_contact_plan,
)
from .schema import ContactPlanDocument, ContactPlanEntry

__all__ = [
    "ContactPlanFormat",
    "ContactPlanReader",
    "ContactPlanEntry",
    "ContactPlanDocument",
    "JsonContactPlanReader",
    "IonContactPlanReader",
    "IonContactPlanError",
    "DEFAULT_CONTACT_PLAN_READERS",
    "CONTACT_PLAN_READER_REGISTRY",
    "detect_contact_plan_format",
    "get_contact_plan_reader",
    "load_contact_plan",
    "parse_ion_contact_plan",
    "convert_ion_contact_plan",
]
