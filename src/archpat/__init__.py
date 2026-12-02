"""Architecture synthesis, with explicit evidence and bounded search."""
from .models import ArchitectureGraph, StorySpec, SynthesisResult
from .synthesis import synthesize
from .uribus import advise_synthesis_via_uribus, synthesize_with_uribus_advisory, uribus_loopback_origin
from .validation import validate_graph

__version__ = "0.1.0"
__all__ = [
    "ArchitectureGraph",
    "StorySpec",
    "SynthesisResult",
    "advise_synthesis_via_uribus",
    "synthesize",
    "synthesize_with_uribus_advisory",
    "uribus_loopback_origin",
    "validate_graph",
]

