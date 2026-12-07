"""ARP-008: Idempotent as-is importer for code2schema and Deconnected boundary descriptions."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, field_validator

from .ir_v2 import SHA256_RE, ArchitectureIRv2, EdgeV2, NodeV2, ProvenanceRecord
from .models import Edge, Model, Node, ReuseEvidence, StorySpec
from .views_coverage import as_is_to_be_delta


class AsIsSchemaContract(Model):
    schema_name: str = Field(min_length=1, max_length=128)
    schema_version: str = Field(min_length=1, max_length=64)
    schema_format: Literal["jsonschema", "openapi", "protobuf", "deconnected"] = "jsonschema"
    digest_sha256: str | None = None

    @field_validator("digest_sha256")
    @classmethod
    def check_digest(cls, value: str | None) -> str | None:
        if value is not None and not SHA256_RE.fullmatch(value):
            raise ValueError("digest_sha256 must be a 64-char lowercase hex digest")
        return value


class AsIsOperationBoundary(Model):
    id: str = Field(pattern=r"^[a-z][a-z0-9_.-]{0,79}$")
    kind: Literal["command", "query"]
    capability: str = Field(min_length=1, max_length=128)
    inference_basis: Literal["declared", "heuristic"] = "heuristic"
    runtime_observed: bool = False
    schemas: list[AsIsSchemaContract] = Field(default_factory=list)


class AsIsModuleBoundary(Model):
    module_id: str = Field(pattern=r"^[a-z][a-z0-9_.-]{0,79}$")
    path: str = Field(min_length=1, max_length=512)
    source_sha256: str
    owner: str = Field(min_length=1, max_length=128)
    capability: str = Field(min_length=1, max_length=128)
    operations: list[AsIsOperationBoundary] = Field(default_factory=list)
    depends_on_modules: list[str] = Field(default_factory=list)
    runtime_observed: bool = False

    @field_validator("source_sha256")
    @classmethod
    def check_source_sha(cls, value: str) -> str:
        if not SHA256_RE.fullmatch(value):
            raise ValueError("source_sha256 must be a 64-char lowercase hex digest")
        return value


class Code2SchemaBundle(Model):
    schema_version: str = Field(min_length=1, max_length=64)
    extractor: Literal["code2schema", "deconnected"] = "code2schema"
    extractor_version: str = Field(min_length=1, max_length=64)
    repository: str = Field(min_length=1, max_length=128)
    revision: str = Field(min_length=1, max_length=64)
    modules: list[AsIsModuleBoundary] = Field(default_factory=list)


def _canonical_node_id(raw: str) -> str:
    cleaned = raw.lower().replace("/", "_").replace("-", "_").replace(":", "_")
    if not cleaned or not cleaned[0].isalpha():
        cleaned = "n_" + cleaned
    return cleaned[:127]


def import_as_is_bundles(
    bundles: list[Code2SchemaBundle],
    story: StorySpec,
) -> ArchitectureIRv2:
    """Import one or more code2schema / Deconnected bundles into ArchitectureIRv2 without duplicate entities."""
    seen_sources: set[tuple[str, str, str, str]] = set()
    nodes_by_id: dict[str, NodeV2] = {}
    edges_by_id: dict[str, EdgeV2] = {}
    ir_prov: list[ProvenanceRecord] = []

    for bundle in bundles:
        ir_prov.append(
            ProvenanceRecord(
                source_kind="source_index",
                producer=f"{bundle.extractor}@{bundle.extractor_version}",
                evidence_level="source_verified",
                revision=bundle.revision,
                note=f"bundle_schema={bundle.schema_version} repo={bundle.repository}",
            )
        )
        for mod in sorted(bundle.modules, key=lambda item: item.path):
            dedupe_key = (bundle.repository, bundle.revision, mod.path, mod.source_sha256)
            if dedupe_key in seen_sources:
                continue
            seen_sources.add(dedupe_key)

            mod_nid = _canonical_node_id(mod.module_id)
            if mod_nid not in nodes_by_id:
                nodes_by_id[mod_nid] = NodeV2(
                    node=Node(
                        id=mod_nid,
                        label=mod.path,
                        role="adapter",
                        capability=mod.capability,
                        owner=mod.owner,
                        process_group="as_is",
                        story_ids=[story.id],
                        reuse=[
                            ReuseEvidence(
                                project=bundle.repository,
                                path=mod.path,
                                source_sha256=mod.source_sha256,
                                status="source_seen",
                                note=f"{bundle.extractor}@{bundle.extractor_version} ({bundle.schema_version})",
                            )
                        ],
                        properties={
                            "as_is": True,
                            "bundle_schema_version": bundle.schema_version,
                            "runtime_observed": mod.runtime_observed,
                            "absence_means_unused": False,
                        },
                    ),
                    evidence_level="source_verified",
                    provenance=[
                        ProvenanceRecord(
                            source_kind="source_index",
                            producer=f"{bundle.extractor}@{bundle.extractor_version}",
                            evidence_level="source_verified",
                            revision=bundle.revision,
                            content_sha256=mod.source_sha256,
                            note=f"module={mod.path}",
                        )
                    ],
                )

            for op in mod.operations:
                op_nid = _canonical_node_id(f"{mod.module_id}_{op.id}")
                is_hypothesis = op.inference_basis == "heuristic"
                schemas_dump = [s.model_dump(mode="json") for s in op.schemas]
                if op_nid not in nodes_by_id:
                    nodes_by_id[op_nid] = NodeV2(
                        node=Node(
                            id=op_nid,
                            label=op.id,
                            role="command_handler" if op.kind == "command" else "query_handler",
                            capability=op.capability,
                            owner=mod.owner,
                            process_group="as_is",
                            story_ids=[story.id],
                            operation_id=op.id,
                            properties={
                                "as_is": True,
                                "hypothesis": is_hypothesis,
                                "inference_basis": op.inference_basis,
                                "runtime_observed": op.runtime_observed,
                                "absence_means_unused": False,
                                "schemas": schemas_dump,
                            },
                        ),
                        evidence_level="proposed" if is_hypothesis else "source_verified",
                        provenance=[
                            ProvenanceRecord(
                                source_kind="llm_inference" if is_hypothesis else "source_index",
                                producer=f"{bundle.extractor}@{bundle.extractor_version}",
                                evidence_level="proposed" if is_hypothesis else "source_verified",
                                revision=bundle.revision,
                                content_sha256=mod.source_sha256,
                                note=f"hypothesis={is_hypothesis} schemas={[s.schema_version for s in op.schemas]}",
                            )
                        ],
                    )
                edge_id = _canonical_node_id(f"e_{op_nid}_{mod_nid}")
                if edge_id not in edges_by_id:
                    edges_by_id[edge_id] = EdgeV2(
                        edge=Edge(id=edge_id, source=op_nid, target=mod_nid, kind="invoke", operation_id=op.id),
                        evidence_level="proposed" if is_hypothesis else "source_verified",
                    )

            for dep in mod.depends_on_modules:
                dep_nid = _canonical_node_id(dep)
                dep_edge_id = _canonical_node_id(f"e_{mod_nid}_dep_{dep_nid}")
                if dep_edge_id not in edges_by_id:
                    edges_by_id[dep_edge_id] = EdgeV2(
                        edge=Edge(id=dep_edge_id, source=mod_nid, target=dep_nid, kind="depends_on"),
                        evidence_level="source_verified",
                    )

    return ArchitectureIRv2(
        migrated_from="native_v2",
        id=_canonical_node_id(f"as_is_{story.id}"),
        variant="modular_monolith",
        story=story,
        patterns=["cqrs", "ports_adapters"],
        nodes=[nodes_by_id[k] for k in sorted(nodes_by_id)],
        edges=[edges_by_id[k] for k in sorted(edges_by_id)],
        provenance=ir_prov,
        extensions={
            "as_is_dedupe_sources": len(seen_sources),
            "runtime_absence_proves_unused": False,
        },
    )


def diff_as_is_to_ir(
    bundles: list[Code2SchemaBundle],
    target: ArchitectureIRv2,
) -> dict[str, Any]:
    """Compare deduplicated code2schema/Deconnected imports against target ArchitectureIRv2."""
    imported_ir = import_as_is_bundles(bundles, target.story)
    inventories = [
        {
            "project": b.repository,
            "sha256": b.modules[0].source_sha256 if b.modules else None,
            "modules": [
                {
                    "path": m.path,
                    "symbols": [m.capability, *(op.capability for op in m.operations)],
                }
                for m in b.modules
            ],
        }
        for b in bundles
    ]
    delta = as_is_to_be_delta(target, inventories)
    delta["imported_ir_nodes"] = len(imported_ir.nodes)
    delta["imported_hypotheses"] = sum(1 for n in imported_ir.nodes if n.node.properties.get("hypothesis") is True)
    delta["schema_versions_preserved"] = sorted(
        {
            s.get("schema_version")
            for n in imported_ir.nodes
            for s in n.node.properties.get("schemas", [])
            if isinstance(s, dict) and s.get("schema_version")
        }
    )
    return delta
