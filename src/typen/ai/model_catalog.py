"""
Catalogue of the on-device models Typen can use.

Every file is pinned by SHA-256, so a model is only ever used when its bytes match what
was reviewed. The models in `BUNDLED_MODEL_IDS` ship inside the app (fetched and checked at
build time by packaging/fetch_models.py). Nothing else is downloaded automatically: the user
starts a download from Settings (or `typen models install`), and it goes straight to the model
host over HTTPS.
"""

from __future__ import annotations

import platform
import sys
from dataclasses import dataclass
from typing import Final

KIND_GEC_ONNX: Final[str] = "gec-onnx"
KIND_LLM_GGUF: Final[str] = "llm-gguf"

_HF: Final[str] = "https://huggingface.co"
_LLAMA_CPP: Final[str] = "https://github.com/ggml-org/llama.cpp/releases/download/b13745"


@dataclass(frozen=True, slots=True)
class ModelFile:
    name: str
    url: str
    sha256: str
    size: int
    extract: bool = False  # an archive unpacked into `<model folder>/runtime` once verified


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


# llama.cpp's own CPU build (MIT) for this platform: `llama-server` picks the best kernels for the CPU
# at run time. Prebuilt llama-cpp-python wheels can crash with an illegal instruction on older CPUs.
_LLAMA_RUNTIMES: Final[dict[tuple[str, str], tuple[str, str, int]]] = {
    ("win32", "x64"): (
        "llama-b13745-bin-win-cpu-x64.zip",
        "ec33fc51826cd7018d0924495725f660a043458fa7b2576edbc400caf131c48d", 27_795_454,
    ),
    ("win32", "arm64"): (
        "llama-b13745-bin-win-cpu-arm64.zip",
        "153c90a7fc4fbb798febb25d24f631d307b8bbc5fabe019bb314abdd43cacfc4", 15_615_250,
    ),
    ("linux", "x64"): (
        "llama-b13745-bin-ubuntu-x64.tar.gz",
        "faa70f6bcc7fbe3c4682aa8a584fe9a5d77d3f43d37617eb3d7c8652f7d423a3", 24_848_743,
    ),
    ("linux", "arm64"): (
        "llama-b13745-bin-ubuntu-arm64.tar.gz",
        "6fc2caa1d8289c32a6ff44dc546b7a1303665b187116af87b972335fd0043889", 20_280_119,
    ),
    ("darwin", "arm64"): (
        "llama-b13745-bin-macos-arm64.tar.gz",
        "baee27ebe8ab3154a9687c8c144a1661f340d0df2d501818086ab82204e095e4", 17_927_277,
    ),
}


def llama_runtime_file(system: str | None = None, machine: str | None = None) -> ModelFile | None:
    """The llama.cpp runtime download for this platform (None where llama.cpp publishes none)."""
    system = system or ("linux" if sys.platform.startswith("linux") else sys.platform)
    arch = (machine or platform.machine()).lower()
    arch = {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64"}.get(arch, arch)
    entry = _LLAMA_RUNTIMES.get((system, arch))
    if entry is None:
        return None
    name, sha, size = entry
    return ModelFile(name, f"{_LLAMA_CPP}/{name}", sha, size, extract=True)


_RUNTIME = llama_runtime_file()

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
            model_id="llm-qwen2.5-1.5b-q4",
            kind=KIND_LLM_GGUF,
            title="Accuracy boost (Qwen2.5 1.5B)",
            description=(
                "A larger on-device model that also checks each sentence when you pause and catches "
                "more: pronouns ('my wife and I'), comparisons, mixed-up words ('board' / 'bored'). "
                "Its fixes are underlined, never applied on their own. About half a second per "
                "sentence and 1.5 GB of memory while loaded; includes the llama.cpp runtime."
            ),
            license="Apache-2.0 (model), MIT (llama.cpp)",
            min_ram_mb=8192,
            files=(
                ModelFile(
                    "qwen2.5-1.5b-instruct-q4_k_m.gguf",
                    f"{_HF}/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf",
                    "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
                    1_117_320_736,
                ),
                *((_RUNTIME,) if _RUNTIME is not None else ()),
            ),
        ),
    )
}

DEFAULT_GEC_MODEL_ID: Final[str] = "gec-t5-mini-int8"
BUNDLED_MODEL_IDS: Final[tuple[str, ...]] = (DEFAULT_GEC_MODEL_ID,)
# Models Typen no longer offers; a leftover download is deleted (Qwen 0.5B: no fix the 1.5B misses).
RETIRED_MODEL_IDS: Final[tuple[str, ...]] = ("llm-qwen2.5-0.5b-q4",)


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
