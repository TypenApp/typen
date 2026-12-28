"""
On-device grammar-error-correction model (T5-mini exported to ONNX, int8).

Greedy decoding runs the quantised encoder once and the (cache-free) decoder step by step;
for sentence-length input that is a few hundred milliseconds on a laptop CPU. `onnxruntime`
and `tokenizers` are optional extras: when they are missing `load()` raises `ModelUnavailable`
and the manager reports the model as unavailable rather than pretending it loaded.
"""

from __future__ import annotations

import difflib
import logging
import re
import sys
from pathlib import Path
from typing import Any, Final

log = logging.getLogger(__name__)

MAX_INPUT_TOKENS: Final[int] = 160
MAX_NEW_TOKENS: Final[int] = 160
_ENCODER: Final[str] = "encoder_model_quantized.onnx"
_DECODER: Final[str] = "init_decoder_model_quantized.onnx"
_TOKENIZER: Final[str] = "tokenizer.json"
_DIGITS_RE: Final[re.Pattern[str]] = re.compile(r"\d+")


class ModelUnavailable(RuntimeError):
    """The model cannot run on this machine (missing runtime, files or memory)."""


def _providers(ort: Any) -> list[str]:
    available = set(ort.get_available_providers())
    chosen = [p for p in ("DmlExecutionProvider", "CoreMLExecutionProvider") if p in available]
    chosen.append("CPUExecutionProvider")
    return chosen


def is_safe_correction(original: str, corrected: str) -> bool:
    """
    Conservative gate for model output: grammar fixes change a few words, they do not
    rewrite the sentence, drop or invent numbers, or change its length wildly.
    """
    orig, corr = original.strip(), corrected.strip()
    if not corr or corr == orig:
        return False
    if not 0.6 <= len(corr) / max(1, len(orig)) <= 1.6:
        return False
    if _DIGITS_RE.findall(orig) != _DIGITS_RE.findall(corr):
        return False
    # Spelling-level fixes barely change the characters even in a short sentence...
    if difflib.SequenceMatcher(None, orig, corr, autojunk=False).ratio() >= 0.85:
        return True
    # ...otherwise most words must survive untouched.
    ow, cw = orig.split(), corr.split()
    return difflib.SequenceMatcher(None, ow, cw, autojunk=False).ratio() >= 0.55


class OnnxGecModel:
    def __init__(self, session_encoder: Any, session_decoder: Any, tokenizer: Any) -> None:
        self._enc = session_encoder
        self._dec = session_decoder
        self._tok = tokenizer

    @classmethod
    def load(cls, model_dir: Path) -> OnnxGecModel:
        for name in (_ENCODER, _DECODER, _TOKENIZER):
            if not (model_dir / name).exists():
                raise ModelUnavailable(f"model file missing: {name}")
        try:
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise ModelUnavailable(
                "ONNX Runtime isn't available in this copy of Typen"
                if getattr(sys, "frozen", False)
                else "ONNX Runtime / tokenizers are not installed (pip install 'typen[local-ai]')"
            ) from exc
        try:
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2
            providers = _providers(ort)
            enc = ort.InferenceSession(str(model_dir / _ENCODER), sess_options=opts, providers=providers)
            dec = ort.InferenceSession(str(model_dir / _DECODER), sess_options=opts, providers=providers)
            tok: Any = Tokenizer.from_file(str(model_dir / _TOKENIZER))
            if not hasattr(tok, "encode") and hasattr(tok, "compile"):
                tok = tok.compile()  # tokenizers >= 1.0 splits encoding into a compiled tokenizer
        except Exception as exc:
            raise ModelUnavailable(f"could not start the grammar model: {exc}") from exc
        return cls(enc, dec, tok)

    def correct(self, text: str) -> str:
        """Return the model's corrected version of `text` (may equal the input)."""
        import numpy as np

        stripped = text.strip()
        if not stripped:
            return text
        ids = self._tok.encode(stripped).ids[:MAX_INPUT_TOKENS]
        if not ids or ids[-1] != 1:
            ids = [*ids[:-1], 1] if len(ids) >= MAX_INPUT_TOKENS else [*ids, 1]
        input_ids = np.array([ids], dtype=np.int64)
        mask = np.ones_like(input_ids)
        (hidden,) = self._enc.run(None, {"input_ids": input_ids, "attention_mask": mask})
        out: list[int] = [0]  # decoder start token (pad)
        for _ in range(MAX_NEW_TOKENS):
            logits = self._dec.run(
                ["logits"],
                {
                    "input_ids": np.array([out], dtype=np.int64),
                    "encoder_attention_mask": mask,
                    "encoder_hidden_states": hidden,
                },
            )[0]
            nxt = int(np.argmax(logits[0, -1]))
            if nxt == 1:  # </s>
                break
            out.append(nxt)
        decoded = self._tok.decode(out[1:], skip_special_tokens=True)
        lead = text[: len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()) :]
        return f"{lead}{decoded}{trail}"

    def _ids(self, text: str) -> list[int]:
        ids = list(self._tok.encode(text.strip()).ids[:MAX_INPUT_TOKENS])
        if not ids or ids[-1] != 1:
            ids = [*ids[:-1], 1] if len(ids) >= MAX_INPUT_TOKENS else [*ids, 1]
        return ids

    def score_targets(self, source: str, targets: list[str]) -> list[float]:
        """
        Log-probability of producing each of `targets` as the correction of `source`. Comparing
        the score of `source` itself with a variant tells how strongly the model wants that edit.
        """
        import numpy as np

        input_ids = np.array([self._ids(source)], dtype=np.int64)
        mask = np.ones_like(input_ids)
        (hidden,) = self._enc.run(None, {"input_ids": input_ids, "attention_mask": mask})
        scores: list[float] = []
        for target in targets:
            tgt = self._ids(target)
            logits = self._dec.run(
                ["logits"],
                {
                    "input_ids": np.array([[0, *tgt[:-1]]], dtype=np.int64),
                    "encoder_attention_mask": mask,
                    "encoder_hidden_states": hidden,
                },
            )[0][0].astype(np.float64)
            logits -= logits.max(axis=-1, keepdims=True)
            log_probs = logits - np.log(np.exp(logits).sum(axis=-1, keepdims=True))
            scores.append(float(log_probs[np.arange(len(tgt)), tgt].sum()))
        return scores
