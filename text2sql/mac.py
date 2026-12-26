"""Apple GPU inference and local conversion of the pinned Qwen checkpoint."""

import json
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from . import MODEL_ID, MODEL_REVISION
from .data import ROOT, digest, write_json
from .inference import clean_sql
from .prompts import messages

BASE = ROOT / "models" / "qwen-mac-8bit"
IDENTITY = {"model": MODEL_ID, "revision": MODEL_REVISION, "bits": 8, "group_size": 64}


def require_gpu():
    import mlx.core as mx

    if not mx.metal.is_available():
        raise RuntimeError("Apple Metal GPU is unavailable. Run on Apple Silicon.")
    mx.set_default_device(mx.gpu)
    return mx.device_info()["device_name"]


def ensure_base():
    """Convert once, publishing only a complete model directory."""
    if not BASE.exists():
        from huggingface_hub import snapshot_download
        from mlx_lm.convert import convert

        snapshot = snapshot_download(
            MODEL_ID, revision=MODEL_REVISION, local_files_only=True
        )
        BASE.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=BASE.parent) as tmp:
            target = Path(tmp) / "converted"
            convert(snapshot, str(target), quantize=True, q_bits=8, q_group_size=64)
            write_json(target / "source.json", IDENTITY)
            target.rename(BASE)
    quantization = json.loads((BASE / "config.json").read_text())["quantization"]
    if quantization["bits"] != 8 or quantization["group_size"] != 64:
        raise ValueError("Expected the 8-bit MLX base with groups of 64.")
    if json.loads((BASE / "source.json").read_text()) != IDENTITY:
        raise ValueError("The local MLX model does not match the pinned Qwen revision.")


class MacPredictor:
    def __init__(self, adapter=None):
        device = require_gpu()
        ensure_base()
        from mlx_lm import load

        self.metadata = {
            **IDENTITY,
            "device": device,
            "backend": "mlx-metal",
            "quantized": True,
            "packages": {
                p: version(p) for p in ("mlx", "mlx-lm", "transformers", "sqlglot")
            },
            "generation": {
                "max_new_tokens": 256,
                "do_sample": False,
                "max_context": 4096,
            },
            "adapter": str(adapter) if adapter else None,
        }
        if adapter:
            run = json.loads((Path(adapter) / "run.json").read_text())
            checksum = digest(Path(adapter) / "adapters.safetensors")
            if run["base"] != IDENTITY or run["adapter_sha256"] != checksum:
                raise ValueError("Check the adapter weights and base model revision.")
            self.metadata["adapter_sha256"] = checksum
        self.model, self.tokenizer = load(
            str(BASE), adapter_path=str(adapter) if adapter else None
        )
        if adapter:
            import mlx.core as mx
            from mlx.utils import tree_flatten

            active = dict(tree_flatten(self.model.parameters()))
            saved = mx.load(str(Path(adapter) / "adapters.safetensors"))
            keys = {k for k in active if ".lora_" in k}
            if (
                not keys
                or keys != saved.keys()
                or not all(mx.array_equal(active[k], saved[k]).item() for k in keys)
            ):
                raise ValueError(
                    "The loaded LoRA layers do not match the saved adapter."
                )
        self.model.eval()

    def predict(self, question, schema, prune=False, max_new_tokens=256):
        from mlx_lm import generate

        prompt = self.tokenizer.apply_chat_template(
            messages(question, schema, prune), tokenize=True, add_generation_prompt=True
        )
        if len(prompt) + max_new_tokens > 4096:
            raise ValueError("Question and schema exceed the 4096-token budget.")
        result = generate(
            self.model,
            self.tokenizer,
            prompt=prompt,
            max_tokens=max_new_tokens,
            verbose=False,
        )
        return clean_sql(result)
