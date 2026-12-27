from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from modules.domain import ContactSnapshot, Scenario
from modules.network.cgr.loader import cp_load
from modules.network.cgr.exceptions import ContactPlanFormatError, ContactPlanValidationError
from modules.network.contact_plans import (
    ContactPlanFormat,
    ContactPlanReader,
    IonContactPlanError,
    IonContactPlanReader,
    JsonContactPlanReader,
    detect_contact_plan_format,
    get_contact_plan_reader,
    load_contact_plan,
)


class _FixtureReader(ContactPlanReader):
    format = ContactPlanFormat.JSON

    def parse(self, text: str) -> tuple[ContactSnapshot, ...]:
        return (ContactSnapshot(frm=1, to=2, start=0, end=10, rate=5, owlt=1),)


class ContactPlanReaderTests(unittest.TestCase):
    def test_json_preserves_subsecond_windows_and_owlt_through_both_loaders(self) -> None:
        record = {"start": 0.125, "end": 0.875, "from": 1, "to": 2,
                  "rate": 9600, "owlt": 0.00619152302346892}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "plan.json"
            path.write_text(json.dumps({"contacts": [record]}))
            for contact in (load_contact_plan(path)[0], cp_load(str(path))[0]):
                self.assertEqual(contact.start, record["start"])
                self.assertEqual(contact.end, record["end"])
                self.assertEqual(contact.owlt, record["owlt"])
                self.assertGreater(contact.owlt, 0)

    def test_nonfinite_contact_times_are_rejected_at_json_and_snapshot_boundaries(self) -> None:
        for field in ("start", "end", "owlt"):
            for value in (float("nan"), float("inf"), -float("inf")):
                record = {"start": 0, "end": 1, "from": 1, "to": 2, "rate": 9600, "owlt": 0.01}
                record[field] = value
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ContactPlanValidationError):
                        JsonContactPlanReader().parse(json.dumps([record]))
                    record["frm"] = record.pop("from")
                    with self.assertRaisesRegex(ValueError, "finite"):
                        ContactSnapshot(**record)

    def test_ion_errors_share_the_generic_validation_boundary(self) -> None:
        self.assertTrue(issubclass(IonContactPlanError, ContactPlanValidationError))
        self.assertTrue(issubclass(IonContactPlanError, ValueError))

    def test_json_reader_accepts_both_supported_document_shapes(self) -> None:
        record = '{"start": 0, "end": 10, "from": 1, "to": 2, "rate": 5}'
        expected = (ContactSnapshot(frm=1, to=2, start=0, end=10, rate=5),)
        self.assertEqual(JsonContactPlanReader().parse(f"[{record}]"), expected)
        self.assertEqual(JsonContactPlanReader().parse(f'{{"contacts": [{record}]}}'), expected)

    def test_auto_detection_loads_json_and_ion_text_files(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            json_path = root / "plan.data"
            ion_path = root / "plan.txt"
            json_path.write_text(
                '[{"start": 0, "end": 10, "from": 1, "to": 2, "rate": 5}]',
                encoding="utf-8",
            )
            ion_path.write_text(
                "# CPD export\na contact +0 +10 1 2 5\na range +0 +10 1 2 1\n",
                encoding="utf-8",
            )

            self.assertEqual(detect_contact_plan_format(json_path), ContactPlanFormat.JSON)
            self.assertEqual(detect_contact_plan_format(ion_path), ContactPlanFormat.ION)
            self.assertEqual(load_contact_plan(json_path)[0].owlt, 0)
            self.assertEqual(load_contact_plan(ion_path)[0].owlt, 1)

    def test_reader_can_be_selected_by_enum_string_or_instance(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "plan.txt"
            path.write_text(
                "a contact +0 +10 1 2 5\na range +0 +10 1 2 1",
                encoding="utf-8",
            )

            for selector in (
                ContactPlanFormat.ION,
                "ion",
                IonContactPlanReader(),
            ):
                with self.subTest(selector=selector):
                    self.assertEqual(load_contact_plan(path, reader=selector)[0].owlt, 1)

            self.assertIs(
                get_contact_plan_reader("ion"),
                get_contact_plan_reader(ContactPlanFormat.ION),
            )

    def test_scenario_accepts_an_ion_file_and_an_injected_reader(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            topology = root / "topology.json"
            topology.write_text('[{"id": 1, "nodes": [1, 2]}]', encoding="utf-8")
            ion = root / "plan.ion"
            ion.write_text(
                "a contact +0 +10 1 2 5\na range +0 +10 1 2 1",
                encoding="utf-8",
            )
            fixture = root / "fixture.any"
            fixture.write_text("ignored", encoding="utf-8")

            scenario = Scenario.from_files(topology_path=topology, contact_plan_path=ion)
            injected = Scenario.from_files(
                topology_path=topology,
                contact_plan_path=fixture,
                contact_plan_reader=_FixtureReader(),
            )

            self.assertEqual(scenario.contacts[0].owlt, 1)
            self.assertEqual(injected.contacts[0].rate, 5)

    def test_unknown_content_and_format_fail_explicitly(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "plan.txt"
            path.write_text("not a contact plan", encoding="utf-8")
            with self.assertRaises(ContactPlanFormatError):
                load_contact_plan(path)
            with self.assertRaisesRegex(ValueError, "unsupported contact-plan format"):
                load_contact_plan(path, reader="csv")


if __name__ == "__main__":
    unittest.main(verbosity=2)
