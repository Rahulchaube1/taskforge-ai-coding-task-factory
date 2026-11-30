"""Specification, patch, and independent test synthesizers."""

from .autonomous_engine import (
    AutonomousSynthesisTrace,
    RepairAttemptLog,
    SpanRecord,
    autonomous_discover_candidates,
    autonomous_harden_tests_from_mutants,
    autonomous_synthesize_task,
)
from .patch_synthesizer import synthesize_patch
from .spec_builder import build_instruction_md
from .test_synthesizer import synthesize_tests

__all__ = [
    "AutonomousSynthesisTrace",
    "RepairAttemptLog",
    "SpanRecord",
    "autonomous_discover_candidates",
    "autonomous_harden_tests_from_mutants",
    "autonomous_synthesize_task",
    "build_instruction_md",
    "synthesize_patch",
    "synthesize_tests",
]
