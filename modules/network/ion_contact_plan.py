"""Backward-compatible ION contact-plan conversion facade and CLI.

New pipeline code should use :mod:`modules.network.contact_plans`. This module
keeps the historical imports and ``python -m`` conversion command working.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from modules.network.contact_plans.ion_reader import (
    IonContactPlanError,
    IonContactPlanReader,
    convert_ion_contact_plan,
    parse_ion_contact_plan,
)

__all__ = [
    "IonContactPlanError",
    "IonContactPlanReader",
    "convert_ion_contact_plan",
    "parse_ion_contact_plan",
]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert a static ION contact plan to the canonical JSON schema."
    )
    parser.add_argument("source", type=Path, help="ION contact-plan text file")
    parser.add_argument("destination", type=Path, help="Destination contact_plan.json")
    parser.add_argument(
        "--default-owlt",
        type=int,
        default=None,
        help="Explicit fallback for missing ranges",
    )
    args = parser.parse_args()
    try:
        contacts = convert_ion_contact_plan(
            args.source,
            args.destination,
            default_owlt=args.default_owlt,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    nodes = {entry[key] for entry in contacts for key in ("from", "to")}
    print(f"Saved {len(contacts)} contacts, {len(nodes)} nodes to {args.destination}")


if __name__ == "__main__":
    main()
