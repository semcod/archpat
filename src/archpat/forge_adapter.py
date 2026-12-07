"""ARP-006: Versioned adapters for Forge public Catalog, SnapshotStore, and ReuseIndex contracts."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import Field, field_validator

from .ir_v2 import (
    FORGE_OPERATION_URI_RE,
    SHA256_RE,
    ForgeBinding,
    NodeV2,
    ProvenanceRecord,
)
from .models import Model, ReuseEvidence


class ForgeCatalogEntry(Model):
    process_uri: str
    contract_version: str = Field(min_length=1, max_length=64)
    capability: str = Field(min_length=1, max_length=128)
    effect: Literal["read", "write", "pure", "external"] = "read"
    input_schema: str = Field(min_length=1, max_length=128)
    output_schema: str = Field(min_length=1, max_length=128)
    project_urn: str | None = None

    @field_validator("process_uri")
    @classmethod
    def check_process_uri(cls, value: str) -> str:
        if not FORGE_OPERATION_URI_RE.fullmatch(value):
            raise ValueError(f"Invalid Forge process_uri: {value!r}")
        return value


class ForgeCatalogSnapshot(Model):
    schema_version: Literal["forge.catalog/v1"] = "forge.catalog/v1"
    repository: str = Field(min_length=1, max_length=128)
    revision: str = Field(min_length=1, max_length=64)
    entries: list[ForgeCatalogEntry] = Field(default_factory=list)


class ForgeSnapshotFile(Model):
    path: str = Field(min_length=1, max_length=512)
    sha256: str

    @field_validator("sha256")
    @classmethod
    def check_digest(cls, value: str) -> str:
        if not SHA256_RE.fullmatch(value):
            raise ValueError("sha256 must be a 64-char lowercase hex digest")
        return value


class ForgeSnapshotRecord(Model):
    schema_version: Literal["forge.snapshot/v1"] = "forge.snapshot/v1"
    snapshot_id: str
    repository: str = Field(min_length=1, max_length=128)
    revision: str = Field(min_length=1, max_length=64)
    tree_sha256: str
    files: list[ForgeSnapshotFile] = Field(default_factory=list)

    @field_validator("snapshot_id", "tree_sha256")
    @classmethod
    def check_sha256(cls, value: str) -> str:
        if not SHA256_RE.fullmatch(value):
            raise ValueError("snapshot digests must be 64-char lowercase hex strings")
        return value


class ForgeReuseEntry(Model):
    repository: str = Field(min_length=1, max_length=128)
    revision: str = Field(min_length=1, max_length=64)
    path: str = Field(min_length=1, max_length=512)
    capability: str = Field(min_length=1, max_length=128)
    symbols: list[str] = Field(default_factory=list)
    source_sha256: str
    status: Literal["indexed_only", "source_seen", "contract_verified"] = "source_seen"

    @field_validator("source_sha256")
    @classmethod
    def check_source_sha(cls, value: str) -> str:
        if not SHA256_RE.fullmatch(value):
            raise ValueError("source_sha256 must be a 64-char lowercase hex digest")
        return value


class ForgeReuseIndexSnapshot(Model):
    schema_version: Literal["forge.reuse-index/v1"] = "forge.reuse-index/v1"
    repository: str = Field(min_length=1, max_length=128)
    revision: str = Field(min_length=1, max_length=64)
    entries: list[ForgeReuseEntry] = Field(default_factory=list)


def _canonical_digest(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class ForgeCatalogAdapter:
    """Resolve versioned Forge Catalog contracts against ArchPat nodes without guessing runtime consent."""

    def __init__(self, catalog: ForgeCatalogSnapshot) -> None:
        self.catalog = catalog
        self._by_capability: dict[str, list[ForgeCatalogEntry]] = {}
        for entry in catalog.entries:
            self._by_capability.setdefault(entry.capability, []).append(entry)

    def bind_node(self, node_v2: NodeV2, snapshot_id: str | None = None) -> NodeV2:
        candidates = sorted(self._by_capability.get(node_v2.node.capability, []), key=lambda item: item.process_uri)
        updated = node_v2.model_copy(deep=True)
        if not candidates:
            return updated
        chosen = candidates[0]
        updated.profiles.forge = ForgeBinding(
            process_uri=chosen.process_uri,
            project_urn=chosen.project_urn,
            snapshot_id=snapshot_id,
            qualification_authority="decision_only",
        )
        updated.node.process_uri = chosen.process_uri
        updated.provenance.append(
            ProvenanceRecord(
                source_kind="source_index",
                producer=f"forge.catalog@{self.catalog.revision}",
                evidence_level="source_verified",
                revision=self.catalog.revision,
                note=f"Matched contract_version={chosen.contract_version} schema={self.catalog.schema_version}",
            )
        )
        return updated


class ForgeSnapshotAdapter:
    """Produce deterministic, revision-bound evidence sets from a public Forge SnapshotStore record."""

    def analyze_snapshot(
        self,
        snapshot: ForgeSnapshotRecord,
        reuse_index: ForgeReuseIndexSnapshot | None = None,
    ) -> dict[str, Any]:
        files_norm = [
            {"path": item.path, "sha256": item.sha256}
            for item in sorted(snapshot.files, key=lambda item: (item.path, item.sha256))
        ]
        matched_reuse: list[dict[str, Any]] = []
        if reuse_index is not None:
            file_hashes = {item.path: item.sha256 for item in snapshot.files}
            for entry in sorted(reuse_index.entries, key=lambda item: (item.capability, item.path)):
                if (
                    entry.repository == snapshot.repository
                    and entry.revision == snapshot.revision
                    and file_hashes.get(entry.path) == entry.source_sha256
                ):
                    matched_reuse.append(
                        {
                            "path": entry.path,
                            "capability": entry.capability,
                            "source_sha256": entry.source_sha256,
                            "symbols": list(entry.symbols),
                            "status": entry.status,
                            "revision": entry.revision,
                        }
                    )

        core = {
            "schema_version": "archpat.forge-evidence/v1",
            "snapshot_schema": snapshot.schema_version,
            "repository": snapshot.repository,
            "revision": snapshot.revision,
            "snapshot_id": snapshot.snapshot_id,
            "tree_sha256": snapshot.tree_sha256,
            "files": files_norm,
            "reuse_matches": matched_reuse,
        }
        return {**core, "evidence_sha256": _canonical_digest(core), "execution_ready": False}


class ForgeReuseAdapter:
    """Match reuse candidates and invalidate prior matches whenever repository revision or source digest changes."""

    def extract_evidence(self, reuse_index: ForgeReuseIndexSnapshot, capability: str) -> list[ReuseEvidence]:
        out: list[ReuseEvidence] = []
        for entry in sorted(reuse_index.entries, key=lambda item: item.path):
            if entry.capability != capability:
                continue
            out.append(
                ReuseEvidence(
                    project=entry.repository,
                    path=entry.path,
                    symbols=list(entry.symbols),
                    source_sha256=entry.source_sha256,
                    status=entry.status,
                    note=f"Matched from {reuse_index.schema_version}@{entry.revision}",
                )
            )
        return out

    def invalidate_on_revision_change(
        self,
        previous_evidence: dict[str, Any],
        current_snapshot: ForgeSnapshotRecord,
    ) -> dict[str, Any]:
        prev_rev = str(previous_evidence.get("revision") or "")
        current_files = {item.path: item.sha256 for item in current_snapshot.files}
        revision_changed = prev_rev != current_snapshot.revision

        retained: list[dict[str, Any]] = []
        invalidated: list[dict[str, Any]] = []
        for item in previous_evidence.get("reuse_matches") or []:
            path = str(item.get("path") or "")
            prev_sha = str(item.get("source_sha256") or "")
            cur_sha = current_files.get(path)
            if not revision_changed and cur_sha == prev_sha:
                retained.append(dict(item))
            else:
                reason = "revision_changed" if cur_sha == prev_sha else ("file_removed" if cur_sha is None else "source_sha_changed")
                invalidated.append(
                    {
                        "path": path,
                        "capability": item.get("capability"),
                        "previous_sha256": prev_sha,
                        "current_sha256": cur_sha,
                        "reason": reason,
                        "stale": True,
                    }
                )
        return {
            "schema_version": "archpat.forge-invalidation/v1",
            "repository": current_snapshot.repository,
            "previous_revision": prev_rev,
            "current_revision": current_snapshot.revision,
            "stale": revision_changed or bool(invalidated),
            "retained": retained,
            "invalidated": invalidated,
        }
