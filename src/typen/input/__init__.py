"""
Real-Time Input State Machine, Bounded Undo Transaction Ledger,
Caret-Invalidating Word Buffer, and Suffix-Diff Replacement Planner.
"""

from typen.input.diff_planner import ReplacementPlan, SuffixDiffPlanner
from typen.input.ports import (
    FocusContext,
    FocusInspectorPort,
    KeyAction,
    KeyEvent,
    TextInjectorPort,
)
from typen.input.session_state import InputSessionManager
from typen.input.transaction_ledger import ActiveTransaction, TransactionLedger
from typen.input.word_buffer import ActiveWordBuffer, BufferState, ContextRingBuffer

__all__ = [
    "ActiveTransaction",
    "ActiveWordBuffer",
    "BufferState",
    "ContextRingBuffer",
    "FocusContext",
    "FocusInspectorPort",
    "InputSessionManager",
    "KeyAction",
    "KeyEvent",
    "ReplacementPlan",
    "SuffixDiffPlanner",
    "TextInjectorPort",
    "TransactionLedger",
]
