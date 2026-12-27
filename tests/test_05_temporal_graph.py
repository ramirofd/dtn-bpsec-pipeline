from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from modules.domain import ContactSnapshot
from modules.network.temporal_graph import plot_temporal_graph, _resolve_contact_plan
from tests.builders import make_contact, make_topology


class TemporalGraphInputTests(unittest.TestCase):
    def test_mapping_input_preserves_subsecond_contacts(self) -> None:
        contact = _resolve_contact_plan([
            {"from": 1, "to": 2, "start": 0.125, "end": 0.875, "rate": 9600, "owlt": 0.006},
        ])[0]
        self.assertEqual((contact.start, contact.end, contact.owlt), (0.125, 0.875, 0.006))


@unittest.skipUnless(importlib.util.find_spec("teneto") is not None, "teneto is not installed")
class TemporalGraphPlotTests(unittest.TestCase):
    def test_plot_temporal_graph_returns_figure_and_saves_png(self) -> None:
        topology = make_topology({1: (1, 2), 2: (3,)})
        contact_plan = [
            make_contact(1, 2, start=0, end=10),
            make_contact(2, 3, start=10, end=20),
        ]

        with tempfile.TemporaryDirectory() as tmp_dir:
            output_path = Path(tmp_dir) / "temporal_graph.png"
            fig, ax = plot_temporal_graph(
                topology=topology,
                contact_plan=contact_plan,
                title="Notebook Plot",
                output_path=output_path,
            )

            self.assertEqual(ax.get_title(), "Notebook Plot")
            self.assertTrue(output_path.exists())
            self.assertEqual([tick.get_text() for tick in ax.get_yticklabels()[:3]], ["1", "2", "3"])
            plt.close(fig)

    def test_plot_accepts_canonical_contact_snapshots(self) -> None:
        topology = make_topology({1: (1, 2)})
        contacts = (
            ContactSnapshot(frm=1, to=2, start=0, end=10, rate=5, owlt=1),
        )

        fig, ax = plot_temporal_graph(topology=topology, contact_plan=contacts)

        self.assertEqual([tick.get_text() for tick in ax.get_yticklabels()[:2]], ["1", "2"])
        plt.close(fig)


if __name__ == "__main__":
    unittest.main(verbosity=2)
