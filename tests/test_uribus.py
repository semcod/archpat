"""Protocol and boundary tests for the opt-in loopback UriBus D1 advisory bridge."""

from __future__ import annotations

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import threading
import unittest
from unittest.mock import patch

from archpat import (
    advise_synthesis_via_uribus,
    synthesize,
    synthesize_with_uribus_advisory,
    uribus_loopback_origin,
)


STORY = {
    "id": "archive-story",
    "title": "Archiwizacja raportu",
    "actor": "operator",
    "goal": "Zarchiwizować raport po zakończeniu importu.",
    "acceptance_criteria": ["Archiwum ma przypisany identyfikator danych."],
    "operations": [
        {
            "id": "archive-report",
            "name": "Archiwizuj raport",
            "kind": "command",
            "capability": "archive",
            "aggregate": "report",
            "input_urns": ["urn:report:input"],
            "output_urns": ["urn:report:archive"],
            "temporal": {"text": "po zakończeniu importu", "resolution_status": "unresolved", "owner": "uritime"},
        }
    ],
}


@contextmanager
def uribus_stub(responses):
    """Serve queued (status, body_dict_or_bytes, extra_headers) tuples on 127.0.0.1."""
    requests = []
    queue = list(responses)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, _format, *args):
            pass

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            requests.append({"path": self.path, "headers": dict(self.headers), "body": json.loads(raw)})
            status, payload, headers = queue.pop(0) if queue else (500, {"ok": False}, {})
            body = payload if isinstance(payload, (bytes, bytearray)) else json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


class TestUriBusAdvisory(unittest.TestCase):
    def test_loopback_origin_validation(self) -> None:
        self.assertEqual(uribus_loopback_origin("http://127.0.0.1:18799/"), "http://127.0.0.1:18799")
        self.assertEqual(uribus_loopback_origin("http://localhost:18799"), "http://localhost:18799")
        self.assertEqual(uribus_loopback_origin("http://[::1]:18799"), "http://[::1]:18799")

        for bad in (
            "https://example.com",
            "http://10.0.0.1:18799",
            "http://user:pass@127.0.0.1:18799",
            "http://127.0.0.1:18799/v1/uribus/call",
            "http://127.0.0.1:18799?x=1",
            "http://127.0.0.1:18799#frag",
            "http://127.0.0.1:18799\n",
        ):
            with self.assertRaises(ValueError, msg=bad):
                uribus_loopback_origin(bad)

    def test_advise_synthesis_via_uribus_typed_round_trip(self) -> None:
        synth = synthesize(STORY)
        envelope = {
            "schema": "uritime.uribus.call/v1",
            "ok": True,
            "status": "succeeded",
            "plan_event_id": "uribus-plan-111",
            "log_event_id": "uribus-log-222",
            "result": {
                "schema": "uritime.urtlog.decision/v1",
                "status": "proposed",
                "advisory_only": True,
                "execution_allowed": False,
                "answers": {"variant_choice": "worker_split", "fit_score": "4"},
                "probabilities": {
                    "variant_choice": {
                        "modular_monolith": 0.25,
                        "worker_split": 0.65,
                        "service_split": 0.10,
                    },
                    "fit_score": {"1": 0.05, "2": 0.05, "3": 0.15, "4": 0.55, "5": 0.20},
                },
                "selected_option": "worker_split",
                "confidence": 0.65,
                "decision_event_id": "d1-333",
            },
        }
        with uribus_stub([(200, envelope, {})]) as (base_url, requests):
            receipt = advise_synthesis_via_uribus(synth, uribus_url=base_url, timeout=12.0, caller="archpat-test")

        self.assertEqual(len(requests), 1)
        req = requests[0]
        self.assertEqual(req["path"], "/v1/uribus/call")
        self.assertEqual(req["headers"].get("X-Urtlog-Principal"), "archpat-test")
        self.assertEqual(req["body"]["uri"], "proc://uribus/decision/d1")
        self.assertEqual(req["body"]["arguments"]["model"], "d1:3b")
        self.assertEqual(req["body"]["arguments"]["timeout"], 10.0)
        q_types = {q["id"]: q["type"] for q in req["body"]["arguments"]["questions"]}
        self.assertEqual(q_types, {"variant_choice": "choice", "fit_score": "score"})

        self.assertEqual(receipt["status"], "advised")
        self.assertTrue(receipt["advisory_only"])
        self.assertFalse(receipt["execution_ready"])
        self.assertTrue(receipt["semantic_review_required"])
        self.assertEqual(receipt["advised_variant"], "worker_split")
        self.assertEqual(receipt["authoritative_selected_id"], "modular_monolith")
        self.assertFalse(receipt["agrees_with_deterministic"])
        self.assertEqual(receipt["fit_score"], "4")
        self.assertAlmostEqual(receipt["confidence"], 0.65)
        self.assertEqual(receipt["uribus_plan_event_id"], "uribus-plan-111")
        self.assertEqual(receipt["uribus_log_event_id"], "uribus-log-222")
        self.assertEqual(receipt["decision_event_id"], "d1-333")

    def test_rejects_infeasible_advised_variant_and_redirects(self) -> None:
        constrained_story = {**STORY, "constraints": {"max_processes": 2, "ram_budget_mb": 400}}
        synth = synthesize(constrained_story)
        # service_split is infeasible under max_processes=2 / ram_budget_mb=400
        bad_envelope = {
            "ok": True,
            "result": {
                "status": "proposed",
                "answers": {"variant_choice": "service_split"},
                "probabilities": {"variant_choice": {"service_split": 0.9}},
            },
        }
        with uribus_stub([(200, bad_envelope, {})]) as (base_url, _requests):
            with self.assertRaisesRegex(RuntimeError, "outside the locally validated feasible set"):
                advise_synthesis_via_uribus(synth, uribus_url=base_url)

        with uribus_stub([(302, {}, {"Location": "http://127.0.0.1:9999/v1/uribus/call"})]) as (base_url, _requests):
            with self.assertRaises(RuntimeError):
                advise_synthesis_via_uribus(synth, uribus_url=base_url)

    def test_zero_feasible_raises_before_http_and_wrapper_flags(self) -> None:
        impossible_story = {**STORY, "constraints": {"ram_budget_mb": 128}}
        impossible_synth = synthesize(impossible_story)
        with self.assertRaises(ValueError):
            advise_synthesis_via_uribus(impossible_synth, uribus_url="http://127.0.0.1:18799")

        # Default: disabled, zero HTTP calls
        out_disabled = synthesize_with_uribus_advisory(STORY)
        self.assertFalse(out_disabled["execution_ready"])
        self.assertEqual(out_disabled["uribus_advisory"]["status"], "disabled")
        self.assertEqual(out_disabled["synthesis"]["selected_id"], "modular_monolith")

        # Opt-in via env, fail-open on HTTP 503 preserves authoritative deterministic selection
        with uribus_stub([(503, {"error": "down"}, {})]) as (base_url, requests):
            with patch.dict(os.environ, {"ARCHPAT_URIBUS_ADVISORY": "1", "ARCHPAT_URIBUS_URL": base_url}):
                out_failed = synthesize_with_uribus_advisory(STORY)
        self.assertEqual(len(requests), 1)
        self.assertEqual(out_failed["synthesis"]["selected_id"], "modular_monolith")
        self.assertEqual(out_failed["uribus_advisory"]["status"], "unavailable")
        self.assertFalse(out_failed["uribus_advisory"]["execution_ready"])

        # Security boundary: non-loopback URL always fails closed with ValueError
        with self.assertRaises(ValueError):
            synthesize_with_uribus_advisory(STORY, uribus_url="https://remote.invalid", enable_uribus=True)


if __name__ == "__main__":
    unittest.main()
