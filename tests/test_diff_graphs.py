"""Regression cases for the public graph comparison result."""
import unittest

from test_core import make_story

from archpat.analysis import diff_graphs
from archpat.synthesis import build_graph


class DiffGraphTests(unittest.TestCase):
    def setUp(self):
        self.graph = build_graph(make_story(), "modular_monolith")

    def test_reordering_is_not_a_change(self):
        before = self.graph
        after = before.model_copy(update={
            "nodes": before.nodes[::-1], "edges": before.edges[::-1],
        })
        result = diff_graphs(before, after)
        self.assertFalse(result["potentially_breaking"])
        for group in ("nodes", "edges"):
            self.assertEqual(result[group], {
                "added": [], "removed": [], "changed": [],
                "unchanged": sorted(item.id for item in getattr(before, group)),
            })

    def test_mixed_deltas_are_sorted_by_id_and_field(self):
        before = self.graph
        edited = [
            node.model_copy(update={"owner": node.owner + "-new", "label": node.label + "!"})
            for node in before.nodes[:2]
        ]
        nodes = [*reversed(edited), *before.nodes[4:]]
        nodes.extend(before.nodes[0].model_copy(update={"id": key}) for key in ("z-new", "a-new"))
        edge = before.edges[0]
        edges = [edge.model_copy(update={"idempotent": not edge.idempotent}), *before.edges[1:]]
        result = diff_graphs(before, before.model_copy(update={"nodes": nodes, "edges": edges}))
        self.assertTrue(result["potentially_breaking"])
        self.assertEqual(result["nodes"], {
            "added": ["a-new", "z-new"],
            "removed": sorted(node.id for node in before.nodes[2:4]),
            "changed": [{"id": key, "changed_fields": ["label", "owner"]}
                        for key in sorted(node.id for node in edited)],
            "unchanged": sorted(node.id for node in before.nodes[4:]),
        })
        self.assertEqual(result["edges"]["changed"], [
            {"id": edge.id, "changed_fields": ["idempotent"]},
        ])
        self.assertNotIn(edge.id, result["edges"]["unchanged"])
