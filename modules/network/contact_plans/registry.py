"""Reader registry and format resolution for contact-plan sources."""

from __future__ import annotations

from pathlib import Path
from types import MappingProxyType

from modules.domain import ContactSnapshot
from modules.network.cgr.exceptions import ContactPlanFormatError

from .base import ContactPlanFormat, ContactPlanReader
from .ion_reader import IonContactPlanReader
from .json_reader import JsonContactPlanReader


DEFAULT_CONTACT_PLAN_READERS = (
    JsonContactPlanReader(),
    IonContactPlanReader(),
)

CONTACT_PLAN_READER_REGISTRY = MappingProxyType({
    reader.format: reader for reader in DEFAULT_CONTACT_PLAN_READERS
})


def detect_contact_plan_format(path: str | Path) -> ContactPlanFormat:
    source = Path(path).expanduser()
    suffix = source.suffix.lower()
    if suffix == ".json":
        return ContactPlanFormat.JSON
    if suffix == ".ion":
        return ContactPlanFormat.ION

    text = source.read_text(encoding="utf-8-sig")
    stripped = text.lstrip()
    if stripped.startswith(("[", "{")):
        return ContactPlanFormat.JSON
    for raw in text.splitlines():
        fields = raw.split("#", 1)[0].split()
        if not fields:
            continue
        if fields[0] == "@" or fields[:2] in (["a", "contact"], ["a", "range"]):
            return ContactPlanFormat.ION
        break
    raise ContactPlanFormatError(
        f"Could not detect contact-plan format for {source}; select a reader explicitly"
    )


def get_contact_plan_reader(
    reader: ContactPlanReader | ContactPlanFormat | str | None,
    *,
    path: str | Path | None = None,
) -> ContactPlanReader:
    if isinstance(reader, ContactPlanReader):
        return reader
    if reader is None:
        if path is None:
            raise ValueError("path is required when the contact-plan reader is not specified")
        plan_format = detect_contact_plan_format(path)
    elif isinstance(reader, ContactPlanFormat):
        plan_format = reader
    elif isinstance(reader, str):
        try:
            plan_format = ContactPlanFormat[reader.strip().upper()]
        except KeyError as exc:
            raise ValueError(f"unsupported contact-plan format: {reader!r}") from exc
    else:
        raise TypeError("reader must be a ContactPlanReader, ContactPlanFormat, string, or None")
    return CONTACT_PLAN_READER_REGISTRY[plan_format]


def load_contact_plan(
    path: str | Path,
    *,
    reader: ContactPlanReader | ContactPlanFormat | str | None = None,
) -> tuple[ContactSnapshot, ...]:
    """Load a contact plan with an injected, named, or auto-detected reader."""
    return get_contact_plan_reader(reader, path=path).read(path)
