"""ARP-010: CQRS, Event Sourcing, and contract separation fitness catalog."""

from __future__ import annotations

from typing import Literal

import networkx as nx
from pydantic import Field

from .ir_v2 import ArchitectureIRv2, EdgeV2, NodeV2
from .models import ArchitectureGraph, Edge, Finding, Model, Node, ValidationReport
from .validation import validate_graph

FitnessSeverity = Literal["error", "warning"]


class FitnessRuleDefinition(Model):
    """Static definition of one architectural fitness function in the catalog."""

    rule_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    severity: FitnessSeverity = "error"


class FitnessRuleEvaluation(Model):
    """Evaluation outcome of one catalog rule on a target architecture."""

    rule_id: str
    passed: bool
    rationale: str
    findings: list[Finding] = Field(default_factory=list)


class FitnessCatalogReport(Model):
    """Complete ARP-010 catalog report for an architecture graph or IR v2."""

    graph_id: str
    acceptable: bool
    brokerless_model: bool
    rules: list[FitnessRuleEvaluation] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    base_validation: ValidationReport | None = None


FITNESS_RULE_CATALOG: tuple[FitnessRuleDefinition, ...] = (
    FitnessRuleDefinition(
        rule_id="FIT-CQRS-001",
        title="Query paths must never mutate domain state",
        rationale="Reads are side-effect-free; query handlers cannot write to stores or invoke command writers.",
    ),
    FitnessRuleDefinition(
        rule_id="FIT-CQRS-002",
        title="Single write authority per aggregate",
        rationale="Each aggregate_id must have at most one logical aggregate writer to preserve aggregate ordering.",
    ),
    FitnessRuleDefinition(
        rule_id="FIT-CQRS-003",
        title="Event store immutability, versioning, and aggregate ordering",
        rationale="Event sourcing requires append-only event stores, aggregate-only appends, and ordering keys.",
    ),
    FitnessRuleDefinition(
        rule_id="FIT-CQRS-004",
        title="Every projection must have a declared event source",
        rationale="Read models/projectors must be derivable from an upstream event_store or event stream.",
    ),
    FitnessRuleDefinition(
        rule_id="FIT-CQRS-005",
        title="At-least-once consumer idempotency and durable checkpoints",
        rationale="Projectors and at-least-once event paths must specify idempotency keys and replay safety.",
    ),
    FitnessRuleDefinition(
        rule_id="FIT-CQRS-006",
        title="Transactional outbox atomicity when outbox is used",
        rationale="Distributed event publication requires sharing local transaction group/store with event append.",
    ),
    FitnessRuleDefinition(
        rule_id="FIT-CQRS-007",
        title="Data contract existence and schema-vs-transport separation",
        rationale="Edges referencing data contracts must bind declared contracts distinct from transport encoding.",
    ),
)

_TRANSPORT_NAMES = frozenset({"http", "https", "grpc", "json", "tcp", "sse", "websocket", "in_process", "sql"})


def _as_nodes_and_edges(
    graph: ArchitectureGraph | ArchitectureIRv2,
) -> tuple[str, set[str], list[Node | NodeV2], list[Edge | EdgeV2], ValidationReport | None]:
    if isinstance(graph, ArchitectureGraph):
        return graph.id, set(graph.patterns), list(graph.nodes), list(graph.edges), validate_graph(graph)
    return graph.id, set(), list(graph.nodes), list(graph.edges), None


def _is_brokerless(patterns: set[str], nodes: list[Node | NodeV2], edges: list[Edge | EdgeV2]) -> bool:
    roles = {node.role for node in nodes}
    if "outbox" in patterns or "outbox" in roles or "relay" in roles:
        return False
    return not any(
        isinstance(edge, Edge) and edge.kind == "event" and edge.interface in {"broker", "kafka", "nats", "amqp"}
        for edge in edges
    )


def evaluate_fitness_catalog(
    graph: ArchitectureGraph | ArchitectureIRv2,
    *,
    known_contracts: set[str] | None = None,
    require_contract_refs: bool = False,
) -> FitnessCatalogReport:
    """Evaluate ARP-010 CQRS, Event Sourcing, and contract separation rules."""
    graph_id, patterns, nodes_list, edges_list, base_report = _as_nodes_and_edges(graph)
    nodes = {node.id: node for node in nodes_list}
    rule_findings: dict[str, list[Finding]] = {rule.rule_id: [] for rule in FITNESS_RULE_CATALOG}

    def emit(rule_id: str, subject: str, message: str, severity: FitnessSeverity = "error") -> None:
        rule_findings[rule_id].append(Finding(code=rule_id, subject=subject, message=message, severity=severity))

    call_graph = nx.DiGraph()
    call_graph.add_nodes_from(nodes)
    event_flow = nx.DiGraph()
    event_flow.add_nodes_from(nodes)

    for edge in edges_list:
        if edge.source in nodes and edge.target in nodes:
            if edge.kind not in {"depends_on", "return", "temporal", "propose"}:
                call_graph.add_edge(edge.source, edge.target)
            if edge.kind in {"event", "write", "read"}:
                event_flow.add_edge(edge.source, edge.target)

        src = nodes.get(edge.source)
        tgt = nodes.get(edge.target)
        # FIT-CQRS-001: query -> mutation detection (direct & transitive)
        if src and src.role == "query_handler" and (
            edge.effect == "write"
            or edge.kind in {"write", "command"}
            or (tgt and tgt.role in {"command_handler", "aggregate", "outbox"})
        ):
            emit("FIT-CQRS-001", edge.id, f"Query handler {src.id!r} cannot write or trigger mutation target {edge.target!r}.")

        # FIT-CQRS-003: aggregate-only append to event store
        if edge.effect == "write" and tgt and tgt.role == "event_store" and src and src.role != "aggregate":
            emit("FIT-CQRS-003", edge.id, f"Only owning aggregates may append events; found {src.role!r} ({src.id}).")

        # FIT-CQRS-005: consumer idempotency
        if getattr(edge, "delivery", "at_most_once") == "at_least_once" and not getattr(edge, "idempotent", False):
            emit("FIT-CQRS-005", edge.id, "At-least-once event delivery requires consumer idempotency.")

        # FIT-CQRS-007: contract references and schema vs transport separation
        contract_refs = list(getattr(edge, "data_urns", []) or [])
        declared_contract = getattr(edge, "contract_ref", None)
        if isinstance(declared_contract, str) and declared_contract:
            contract_refs.append(declared_contract)
        encoding = str(getattr(edge, "encoding", "") or "").lower()
        iface = str(getattr(edge, "interface", "") or "").lower()
        for ref in contract_refs:
            if ref.lower() in _TRANSPORT_NAMES:
                emit("FIT-CQRS-007", edge.id, f"Data contract {ref!r} confuses transport format with domain schema.")
            if known_contracts is not None and ref not in known_contracts:
                emit("FIT-CQRS-007", edge.id, f"Edge references unknown/non-existent contract {ref!r}.")
        if (
            require_contract_refs
            and edge.kind in {"command", "query", "event"}
            and not contract_refs
            and encoding in _TRANSPORT_NAMES
            and iface
        ):
            emit("FIT-CQRS-007", edge.id, "Edge declares only transport/encoding without an explicit data contract.")

    # Transitive query -> writer check
    for node in nodes_list:
        if node.role == "query_handler" and node.id in call_graph:
            reachable = nx.descendants(call_graph, node.id)
            if any(nodes[nid].role in {"command_handler", "aggregate", "outbox", "projector"} for nid in reachable):
                emit("FIT-CQRS-001", node.id, f"Query handler {node.id!r} transitively reaches a write-path component.")

    # FIT-CQRS-002: aggregate single write owner
    aggregates: dict[str, list[Node | NodeV2]] = {}
    for node in nodes_list:
        if node.role == "aggregate":
            agg_id = node.aggregate_id or ""
            aggregates.setdefault(agg_id, []).append(node)
        if node.role == "event_store":
            if node.properties.get("append_only") is not True:
                emit("FIT-CQRS-003", node.id, "Event store must enforce append_only=True.")
            if node.properties.get("aggregate_ordering") is False:
                emit("FIT-CQRS-003", node.id, "Event store must preserve per-aggregate ordering.")
        if node.role == "projector" and (
            node.properties.get("replay_side_effect_free") is not True
            or node.properties.get("checkpoint_and_dedup") is not True
        ):
            emit("FIT-CQRS-005", node.id, "Projectors require replay_side_effect_free=True and checkpoint_and_dedup=True.")

    for agg_id, owners in aggregates.items():
        if not agg_id or len(owners) != 1:
            emit("FIT-CQRS-002", agg_id or graph_id, f"Aggregate boundary {agg_id!r} must have a single write owner (found {len(owners)}).")

    # FIT-CQRS-004: projection must have an event source (event_store or outbox upstream)
    event_sources = {n.id for n in nodes_list if n.role in {"event_store", "outbox"}}
    for node in nodes_list:
        if node.role == "read_model":
            incoming_projectors = [
                e.source
                for e in edges_list
                if e.target == node.id and e.kind == "write" and nodes.get(e.source) and nodes[e.source].role == "projector"
            ]
            if not incoming_projectors:
                emit("FIT-CQRS-004", node.id, f"Read model {node.id!r} has no owning projector writer.")
        if node.role == "projector":
            has_upstream_source = any(
                src_id in event_flow and nx.has_path(event_flow, src_id, node.id)
                for src_id in event_sources
            )
            if not has_upstream_source:
                emit("FIT-CQRS-004", node.id, f"Projector {node.id!r} has no upstream event_store or event stream source.")

    # FIT-CQRS-006: outbox atomicity when outbox is declared (optional for brokerless small models)
    if "outbox" in patterns or any(n.role == "outbox" for n in nodes_list):
        for agg_owners in aggregates.values():
            for owner in agg_owners:
                writes = [e for e in edges_list if e.source == owner.id and e.kind == "write"]
                es_tx = {getattr(e, "transaction_group", None) for e in writes if nodes.get(e.target) and nodes[e.target].role == "event_store"}
                ob_tx = {getattr(e, "transaction_group", None) for e in writes if nodes.get(e.target) and nodes[e.target].role == "outbox"}
                if not es_tx or None in es_tx or es_tx != ob_tx:
                    emit("FIT-CQRS-006", owner.id, "Aggregate event append and outbox write must share a single local transaction group.")

    # Merge any distinct structural errors from base_validation
    evaluations: list[FitnessRuleEvaluation] = []
    all_findings: list[Finding] = []
    for rule in FITNESS_RULE_CATALOG:
        found = rule_findings[rule.rule_id]
        evaluations.append(
            FitnessRuleEvaluation(
                rule_id=rule.rule_id,
                passed=not any(item.severity == "error" for item in found),
                rationale=rule.rationale,
                findings=found,
            )
        )
        all_findings.extend(found)

    base_errors = base_report.errors if base_report is not None else []
    error_count = sum(1 for item in all_findings if item.severity == "error")
    acceptable = error_count == 0 and len(base_errors) == 0

    return FitnessCatalogReport(
        graph_id=graph_id,
        acceptable=acceptable,
        brokerless_model=_is_brokerless(patterns, nodes_list, edges_list),
        rules=evaluations,
        findings=all_findings,
        base_validation=base_report,
    )


__all__ = [
    "FITNESS_RULE_CATALOG",
    "FitnessCatalogReport",
    "FitnessRuleDefinition",
    "FitnessRuleEvaluation",
    "evaluate_fitness_catalog",
]
