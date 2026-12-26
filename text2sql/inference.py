"""Lazy model loading supports unquantized Mac MPS/CPU and optional NVIDIA 4-bit."""

import re

from . import MODEL_ID, MODEL_REVISION
from .prompts import messages


def clean_sql(text):
    text = text.strip()
    fenced = re.fullmatch(r"```(?:sql|sqlite)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
    return fenced.group(1).strip() if fenced else text


def load_tokenizer(revision=MODEL_REVISION, local_only=False):
    """Prefer a cached path so Transformers can initialize without a Hub request."""
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import LocalEntryNotFoundError
    from transformers import AutoTokenizer

    try:
        source = snapshot_download(MODEL_ID, revision=revision, local_files_only=True)
        return AutoTokenizer.from_pretrained(source, local_files_only=True)
    except (OSError, LocalEntryNotFoundError):
        if local_only:
            raise
        return AutoTokenizer.from_pretrained(
            MODEL_ID, revision=revision, trust_remote_code=False
        )


class Predictor:
    def __init__(self, adapter=None, quantize=False, revision=MODEL_REVISION):
        import torch
        from transformers import AutoModelForCausalLM, BitsAndBytesConfig

        self.torch = torch
        self.device = (
            "cuda"
            if torch.cuda.is_available()
            else "mps"
            if torch.backends.mps.is_available()
            else "cpu"
        )
        if quantize and self.device != "cuda":
            raise ValueError(
                "--quantize requires NVIDIA CUDA. For 8-bit Apple GPU inference use --mac."
            )
        config = {
            "revision": revision,
            "trust_remote_code": False,
            "use_safetensors": True,
            "dtype": torch.float16 if self.device != "cpu" else torch.float32,
        }
        if quantize:
            config.update(
                device_map={"": "cuda:0"},
                quantization_config=BitsAndBytesConfig(
                    load_in_4bit=True,
                    bnb_4bit_quant_type="nf4",
                    bnb_4bit_use_double_quant=True,
                    bnb_4bit_compute_dtype=torch.float16,
                ),
            )
        self.tokenizer = load_tokenizer(revision)
        self.tokenizer.pad_token = self.tokenizer.eos_token
        self.model = AutoModelForCausalLM.from_pretrained(MODEL_ID, **config)
        if not quantize:
            self.model.to(self.device)
        if adapter:
            import json
            from pathlib import Path

            from peft import PeftModel

            run = Path(adapter) / "run.json"
            if run.exists() and json.loads(run.read_text()).get("revision") not in (
                None,
                getattr(self.model.config, "_commit_hash", None),
            ):
                raise ValueError("Adapter was trained on a different base revision")
            self.model = PeftModel.from_pretrained(
                self.model, adapter, is_trainable=False
            )
        self.model.eval()
        self.metadata = {
            "model": MODEL_ID,
            "revision": getattr(self.model.config, "_commit_hash", None),
            "device": self.device,
            "quantized": quantize,
            "adapter": str(adapter) if adapter else None,
        }

        from importlib.metadata import version

        self.metadata["packages"] = {
            p: version(p) for p in ("torch", "transformers", "peft", "sqlglot")
        }
        self.metadata["generation"] = {
            "max_new_tokens": 256,
            "do_sample": False,
            "max_context": 4096,
        }
        if adapter:
            from .data import digest

            self.metadata["adapter_sha256"] = digest(
                Path(adapter) / "adapter_model.safetensors"
            )

    def predict(self, question, schema, prune=False, max_new_tokens=256):
        prompt = self.tokenizer.apply_chat_template(
            messages(question, schema, prune),
            tokenize=False,
            add_generation_prompt=True,
        )
        inputs = self.tokenizer(
            prompt, return_tensors="pt", add_special_tokens=False
        ).to(self.device)
        if inputs["input_ids"].shape[1] + max_new_tokens > 4096:
            raise ValueError(
                "Prompt too long for configured 4096-token budget; enable schema pruning or shorten question"
            )
        with self.torch.inference_mode():
            output = self.model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                do_sample=False,
                pad_token_id=self.tokenizer.eos_token_id,
            )
        return clean_sql(
            self.tokenizer.decode(
                output[0, inputs["input_ids"].shape[1] :], skip_special_tokens=True
            )
        )


def load_predictor(adapter=None, quantize=False, mac=False):
    """Allow both native MLX and the original Transformers inference paths."""
    from pathlib import Path

    if mac or (adapter and (Path(adapter) / "adapters.safetensors").is_file()):
        if quantize:
            raise ValueError("MLX already uses an 8-bit base. Omit --quantize.")
        from .mac import MacPredictor

        return MacPredictor(adapter)
    return Predictor(adapter, quantize)
