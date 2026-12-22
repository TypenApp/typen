"""
OS-Agnostic Core Autocorrection Engine.
Provides Layer 1 statistical spelling, contextual confusion-set resolution,
intelligent punctuation assistance, and automatic sentence capitalisation.
"""

from typen.core.engine import TypenEngine
from typen.core.models import (
    CorrectionCandidate,
    CorrectionDecision,
    CorrectionReason,
    EvaluationContext,
)

__all__ = [
    "TypenEngine",
    "CorrectionCandidate",
    "CorrectionDecision",
    "CorrectionReason",
    "EvaluationContext",
]
