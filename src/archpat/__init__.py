"""Architecture synthesis, with explicit evidence and bounded search."""
from .code2schema_adapter import (
    AsIsModuleBoundary,
    AsIsOperationBoundary,
    AsIsSchemaContract,
    Code2SchemaBundle,
    diff_as_is_to_ir,
    import_as_is_bundles,
)
from .forge_adapter import (
    ForgeCatalogAdapter,
    ForgeCatalogEntry,
    ForgeCatalogSnapshot,
    ForgeReuseAdapter,
    ForgeReuseEntry,
    ForgeReuseIndexSnapshot,
    ForgeSnapshotAdapter,
    ForgeSnapshotFile,
    ForgeSnapshotRecord,
)
from .models import ArchitectureGraph, StorySpec, SynthesisResult
from .profile_adapters import NlUriDslProfileAdapter, PolycellProfileAdapter
from .synthesis import synthesize
from .temporal_adapter import (
    AutodoReceipt,
    UritimePlanResult,
    UritimePlanStep,
    UrtResolution,
    bind_autodo_receipt,
    build_uritime_plan,
    replay_autodo_receipts,
)
from .uribus import (
    advise_synthesis_via_uribus,
    synthesize_with_uribus_advisory,
    uribus_loopback_origin,
)
from .validation import validate_graph

__version__ = "0.1.0"
__all__ = [
    "ArchitectureGraph",
    "AsIsModuleBoundary",
    "AsIsOperationBoundary",
    "AsIsSchemaContract",
    "AutodoReceipt",
    "Code2SchemaBundle",
    "ForgeCatalogAdapter",
    "ForgeCatalogEntry",
    "ForgeCatalogSnapshot",
    "ForgeReuseAdapter",
    "ForgeReuseEntry",
    "ForgeReuseIndexSnapshot",
    "ForgeSnapshotAdapter",
    "ForgeSnapshotFile",
    "ForgeSnapshotRecord",
    "NlUriDslProfileAdapter",
    "PolycellProfileAdapter",
    "StorySpec",
    "SynthesisResult",
    "UritimePlanResult",
    "UritimePlanStep",
    "UrtResolution",
    "advise_synthesis_via_uribus",
    "bind_autodo_receipt",
    "build_uritime_plan",
    "diff_as_is_to_ir",
    "import_as_is_bundles",
    "replay_autodo_receipts",
    "synthesize",
    "synthesize_with_uribus_advisory",
    "uribus_loopback_origin",
    "validate_graph",
]

