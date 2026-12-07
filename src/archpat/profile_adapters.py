"""ARP-009: Ecosystem profile adapters for Polycell and nl-uri-dsl-llm."""

from __future__ import annotations

from typing import Any

from .ir_v2 import (
    NL_RFC3986_URI_RE,
    POLYCELL_CELL_URN_RE,
    POLYCELL_PROCESS_REF_RE,
    NlUriBinding,
    NodeV2,
    PolycellBinding,
    ProvenanceRecord,
)
from .models import Finding

_POLYCELL_CORE_KEYS = frozenset({"schema", "urn", "process_ref", "owner_lang", "effects", "examples"})
_POLYCELL_EFFECTS = frozenset({"pure", "read_data", "write_data", "local_write", "external", "credential_use"})
_NL_URI_CORE_KEYS = frozenset({"schema", "uri", "provenance_source", "summary"})


class PolycellProfileAdapter:
    """Import/export Polycell cell descriptors without silently dropping unsupported fields."""

    def import_cell(self, payload: dict[str, Any], node_v2: NodeV2) -> tuple[NodeV2, list[Finding]]:
        findings: list[Finding] = []
        urn = str(payload.get("urn") or "").strip()
        if not POLYCELL_CELL_URN_RE.fullmatch(urn):
            findings.append(
                Finding(
                    severity="error",
                    code="INVALID_POLYCELL_URN",
                    subject=node_v2.node.id,
                    message=f"Polycell URN must match ^urn:wm:cell:<ns>:<name>:v<N>$, got {urn!r}",
                )
            )
            return node_v2.model_copy(deep=True), findings

        process_ref = payload.get("process_ref")
        if process_ref is not None and not POLYCELL_PROCESS_REF_RE.fullmatch(str(process_ref)):
            findings.append(
                Finding(
                    severity="error",
                    code="INVALID_POLYCELL_PROCESS_REF",
                    subject=node_v2.node.id,
                    message=f"Polycell process_ref must start with poa://, got {process_ref!r}",
                )
            )
            return node_v2.model_copy(deep=True), findings

        raw_effects = list(payload.get("effects") or ["pure"])
        supported_effects: list[str] = []
        unsupported_effects: list[str] = []
        for eff in raw_effects:
            eff_str = str(eff)
            if eff_str in _POLYCELL_EFFECTS:
                supported_effects.append(eff_str)
            else:
                unsupported_effects.append(eff_str)

        extra_fields = {k: v for k, v in payload.items() if k not in _POLYCELL_CORE_KEYS}
        if unsupported_effects or extra_fields:
            findings.append(
                Finding(
                    severity="warning",
                    code="UNSUPPORTED_POLYCELL_SEMANTICS",
                    subject=node_v2.node.id,
                    message="Preserved unsupported Polycell semantics in extensions without execution authority.",
                )
            )

        updated = node_v2.model_copy(deep=True)
        updated.profiles.polycell = PolycellBinding(
            cell_urn=urn,
            process_ref=str(process_ref) if process_ref is not None else None,
            owner_lang=payload.get("owner_lang", "python") if payload.get("owner_lang") in {"python", "ts", "rust"} else "python",
            effects=supported_effects or ["pure"],
        )
        updated.profiles.extensions["polycell_preserved"] = {
            **extra_fields,
            **({"unsupported_effects": unsupported_effects} if unsupported_effects else {}),
            **({"examples": list(payload["examples"])} if isinstance(payload.get("examples"), list) else {}),
        }
        updated.provenance.append(
            ProvenanceRecord(
                source_kind="source_index",
                producer="archpat.profile.polycell/v1",
                evidence_level="contract_verified" if not findings else "source_verified",
                note=f"urn={urn}",
            )
        )
        return updated, findings

    def export_cell(self, node_v2: NodeV2) -> tuple[dict[str, Any], list[Finding]]:
        binding = node_v2.profiles.polycell
        if binding is None:
            return {}, [Finding(severity="error", code="MISSING_POLYCELL_BINDING", subject=node_v2.node.id, message="Node lacks PolycellBinding.")]
        preserved = dict(node_v2.profiles.extensions.get("polycell_preserved") or {})
        extra_effects = list(preserved.pop("unsupported_effects", []))
        examples = preserved.pop("examples", None)
        out: dict[str, Any] = {
            "schema": binding.cell_schema,
            "urn": binding.cell_urn,
            "owner_lang": binding.owner_lang,
            "effects": [*binding.effects, *extra_effects],
        }
        if binding.process_ref is not None:
            out["process_ref"] = binding.process_ref
        if examples is not None:
            out["examples"] = examples
        out.update(preserved)
        return out, []


class NlUriDslProfileAdapter:
    """Import/export wellmanifest/nl-uri-dsl-llm ProcessUri descriptors preserving unsupported fields."""

    def import_process_uri(self, payload: dict[str, Any], node_v2: NodeV2) -> tuple[NodeV2, list[Finding]]:
        findings: list[Finding] = []
        uri = str(payload.get("uri") or "").strip()
        if not uri or not NL_RFC3986_URI_RE.fullmatch(uri):
            findings.append(
                Finding(
                    severity="error",
                    code="INVALID_NL_PROCESS_URI",
                    subject=node_v2.node.id,
                    message=f"nl-uri-dsl-llm requires valid RFC 3986 uri, got {uri!r}",
                )
            )
            return node_v2.model_copy(deep=True), findings

        prov_src = payload.get("provenance_source", "direct_dsl")
        if prov_src not in {"nl_deterministic", "llm_gbnf", "direct_dsl"}:
            prov_src = "direct_dsl"
            findings.append(
                Finding(
                    severity="warning",
                    code="UNSUPPORTED_NL_URI_SEMANTICS",
                    subject=node_v2.node.id,
                    message=f"Unknown provenance_source {payload.get('provenance_source')!r}; preserved in extensions.",
                )
            )

        extra = {k: v for k, v in payload.items() if k not in _NL_URI_CORE_KEYS}
        if extra:
            findings.append(
                Finding(
                    severity="warning",
                    code="UNSUPPORTED_NL_URI_SEMANTICS",
                    subject=node_v2.node.id,
                    message=f"Preserved extra nl-uri-dsl-llm fields: {sorted(extra)}",
                )
            )

        updated = node_v2.model_copy(deep=True)
        updated.profiles.nl_uri = NlUriBinding(action_uri=uri, provenance_source=prov_src)
        updated.profiles.extensions["nl_uri_preserved"] = {
            **extra,
            **({"summary": payload["summary"]} if "summary" in payload else {}),
            **({"raw_provenance_source": payload["provenance_source"]} if "provenance_source" in payload else {}),
        }
        updated.provenance.append(
            ProvenanceRecord(
                source_kind="source_index",
                producer="archpat.profile.nl_uri_dsl/v1",
                evidence_level="contract_verified" if not findings else "source_verified",
                note=f"uri={uri}",
            )
        )
        return updated, findings

    def export_process_uri(self, node_v2: NodeV2) -> tuple[dict[str, Any], list[Finding]]:
        binding = node_v2.profiles.nl_uri
        if binding is None:
            return {}, [Finding(severity="error", code="MISSING_NL_URI_BINDING", subject=node_v2.node.id, message="Node lacks NlUriBinding.")]
        preserved = dict(node_v2.profiles.extensions.get("nl_uri_preserved") or {})
        raw_prov = preserved.pop("raw_provenance_source", None)
        out: dict[str, Any] = {
            "schema": "process-uri/v1",
            "uri": binding.action_uri,
            "provenance_source": raw_prov if raw_prov is not None else binding.provenance_source,
        }
        out.update(preserved)
        return out, []
