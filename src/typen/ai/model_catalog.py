"""
Catalogue of the optional on-device models Typen can download.

Every file is pinned by SHA-256, so a model is only ever used when its bytes match what
was reviewed. Nothing here is downloaded automatically: the user starts a download from
Settings (or `typen models install`), and it goes straight to the model host over HTTPS.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

KIND_GEC_ONNX: Final[str] = "gec-onnx"
KIND_LLM_GGUF: Final[str] = "llm-gguf"

_HF: Final[str] = "https://huggingface.co"


@dataclass(frozen=True, slots=True)
class ModelFile:
    name: str
    url: str
    sha256: str
    size: int


@dataclass(frozen=True, slots=True)
class ModelSpec:
    model_id: str
    kind: str
    title: str
    description: str
    license: str
    files: tuple[ModelFile, ...]
    min_ram_mb: int = 0

    @property
    def total_bytes(self) -> int:
        return sum(f.size for f in self.files)


CATALOG: Final[dict[str, ModelSpec]] = {
    spec.model_id: spec
    for spec in (
        ModelSpec(
            model_id="gec-t5-mini-int8",
            kind=KIND_GEC_ONNX,
            title="Grammar corrector (T5-mini, int8)",
            description=(
                "A small encoder-decoder model trained for English grammar correction. "
                "Runs with ONNX Runtime on the CPU and powers the rewrite shortcut and "
                "pause-pill suggestions."
            ),
            license="MIT",
            min_ram_mb=2048,
            files=(
                ModelFile(
                    "encoder_model_quantized.onnx",
                    f"{_HF}/visheratin/t5-efficient-mini-grammar-correction/resolve/main/encoder_model_quantized.onnx",
                    "67bb9f9b0db9a50eca338e6297a15b30c73042b3292b42b113c10df882140a24",
                    20_343_833,
                ),
                ModelFile(
                    "init_decoder_model_quantized.onnx",
                    f"{_HF}/visheratin/t5-efficient-mini-grammar-correction/resolve/main/init_decoder_model_quantized.onnx",
                    "d11979f42ce0aaad68e6b59a5583632968dbe1bfebab713467c0dc2b5f079fe9",
                    36_073_701,
                ),
                ModelFile(
                    "tokenizer.json",
                    f"{_HF}/visheratin/t5-efficient-mini-grammar-correction/resolve/main/tokenizer.json",
                    "d7af4599a1914d04aaf44839418757f40ccca4c78033edeba369484978378335",
                    2_422_164,
                ),
            ),
        ),
        ModelSpec(
            model_id="llm-qwen2.5-0.5b-q4",
            kind=KIND_LLM_GGUF,
            title="Qwen2.5 0.5B Instruct (Q4_K_M)",
            description=(
                "A compact instruction-tuned language model for whole-sentence rewrites. "
                "Needs the optional llama.cpp runtime and runs in a background worker."
            ),
            license="Apache-2.0",
            min_ram_mb=4096,
            files=(
                ModelFile(
                    "qwen2.5-0.5b-instruct-q4_k_m.gguf",
                    f"{_HF}/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf",
                    "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db",
                    491_400_032,
                ),
            ),
        ),
        ModelSpec(
            model_id="llm-qwen2.5-1.5b-q4",
            kind=KIND_LLM_GGUF,
            title="Qwen2.5 1.5B Instruct (Q4_K_M)",
            description=(
                "A larger rewrite model for machines with plenty of memory: noticeably better "
                "phrasing, slower first token."
            ),
            license="Apache-2.0",
            min_ram_mb=12288,
            files=(
                ModelFile(
                    "qwen2.5-1.5b-instruct-q4_k_m.gguf",
                    f"{_HF}/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf",
                    "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
                    1_117_320_736,
                ),
            ),
        ),
    )
}

DEFAULT_GEC_MODEL_ID: Final[str] = "gec-t5-mini-int8"


def spec_for(model_id: str) -> ModelSpec | None:
    return CATALOG.get(model_id)


def recommended_llm_id(total_ram_mb: int) -> str | None:
    """The largest LLM that comfortably fits, or None on small machines."""
    best: ModelSpec | None = None
    for spec in CATALOG.values():
        if spec.kind == KIND_LLM_GGUF and spec.min_ram_mb <= total_ram_mb:
            if best is None or spec.min_ram_mb > best.min_ram_mb:
                best = spec
    return best.model_id if best else None
