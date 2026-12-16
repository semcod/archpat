"""Public rendering behavior for the two Mermaid views."""
import unittest
from typing import get_args

from archpat.exporters import mermaid
from archpat.models import Edge, EdgeKind
from archpat.synthesis import build_graph
from test_core import make_story


class MermaidVisibilityTests(unittest.TestCase):
    def setUp(self):
        self.graph = build_graph(make_story(), "modular_monolith")
        first, second = self.graph.nodes[:2]
        self.graph.edges = [
            Edge(id=f"e{i}", source=first.id, target=second.id, kind=kind)
            for i, kind in enumerate(get_args(EdgeKind))
        ]

    def test_flow_keeps_operational_edges_in_input_order(self):
        arrows = [line for line in mermaid(self.graph).splitlines() if "-->" in line]
        self.assertEqual(arrows, [
            f'  n0 -->|"{kind}"| n1'
            for kind in ("invoke", "command", "query", "event", "read", "write", "temporal", "propose")
        ])

    def test_missing_endpoints_are_skipped_in_both_views(self):
        for kind in ("depends_on", "command"):
            for field in ("source", "target"):
                edge = next(edge for edge in self.graph.edges if edge.kind == kind)
                self.graph.edges.append(edge.model_copy(update={field: "absent"}))
        dependencies = mermaid(self.graph, view="dependencies")
        self.assertEqual([line for line in dependencies.splitlines() if "-->" in line],
                         ['  n0 -->|"depends_on"| n1'])
        self.assertEqual(mermaid(self.graph).count('-->|"command"|'), 1)

    def test_invalid_view_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "view must be flow or dependencies"):
            mermaid(self.graph, view="other")
