"""Chat with Qwen3.5-4B in the terminal. Shows only the answers, not the thinking."""

import os
import readline  # noqa: F401  (lets you edit your question with the arrow keys)
import warnings
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_VERBOSITY"] = "error"
warnings.filterwarnings("ignore")

from mlx_lm import load, stream_generate  # noqa: E402
from mlx_lm.models.cache import make_prompt_cache  # noqa: E402
from mlx_lm.sample_utils import make_sampler  # noqa: E402

MODEL = Path(__file__).resolve().parent / "models/qwen3.5-4b-mlx-4bit"
SYSTEM = "You are a helpful assistant. Give clear, direct answers. Keep them short unless asked for detail."


def without_code_marks(parts):
    """Pass text through as it arrives, leaving out ``` lines."""
    line, held = "", True  # hold the start of each line until we know it isn't a ``` line
    for part in parts:
        for char in part:
            line += char
            if held and not "```".startswith(line.strip()[:3]):
                held = False
                yield line
            elif not held:
                yield char
            if char == "\n":
                if held and not line.strip():
                    yield line
                line, held = "", True
    if held and not line.strip().startswith("```"):
        yield line


def main():
    print("Loading the model...")
    model, tokenizer = load(str(MODEL))
    sampler = make_sampler(temp=0.7, top_p=0.8, top_k=20)
    print("Ready. Type 'new' for a fresh chat or 'q' to quit.")
    memory, link = None, ""  # link closes the previous answer before the next question

    while True:
        question = input("\nYou: ").strip()
        if question.lower() in ("q", "quit", "exit"):
            break
        if not question:
            continue
        if question.lower() == "new":
            memory, link = None, ""
            print("Started a fresh chat.")
            continue

        messages = [{"role": "user", "content": question}]
        if memory is None:
            memory = make_prompt_cache(model)
            messages.insert(0, {"role": "system", "content": SYSTEM})
        prompt = link + tokenizer.apply_chat_template(
            messages, add_generation_prompt=True, enable_thinking=False, tokenize=False
        )
        tokens = tokenizer.encode(prompt, add_special_tokens=False)

        print("\nQwen: ", end="", flush=True)
        link = "<|im_end|>\n"
        def answer():
            nonlocal link
            for part in stream_generate(
                model, tokenizer, tokens, max_tokens=2000, sampler=sampler, prompt_cache=memory
            ):
                yield part.text
                if part.finish_reason == "stop":
                    link = "\n"

        try:
            for text in without_code_marks(answer()):
                print(text, end="", flush=True)
        except KeyboardInterrupt:
            print(" [stopped]", end="")
        print()


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        pass
    print("\nBye!")
