"""Runs the model for the website.

One background thread owns the model, because it can only do one thing at a time.
The fine-tuned LoRA writes the SQL. With the LoRA switched off, the same model is the original
Qwen, which completes follow-up questions and puts results into words.
"""

import os
import queue
import re
import sys
import threading
import traceback
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [p for p in (str(ROOT), str(ROOT / "training")) if p not in sys.path]

from prompt import encode  # noqa: E402

MODEL = ROOT / "models/qwen3.5-4b-mlx-4bit"
LORA = ROOT / "models/qwen3.5-4b-jobs-lora-2"

FOLLOW_UP = """You complete follow-up questions about a database. You get the earlier questions and a new message.
- If the new message refers to something earlier (it, their, those, only, what about, compare, same, an unfinished sentence), rewrite it as one full question that keeps every earlier condition that still applies.
- If the new message compares things (compare, versus, with), ask for the figure of each one separately: end with "for each city", "for each product" and so on.
- If the new message makes sense alone, repeat it exactly.
- Never answer the question. Never add conditions nobody mentioned. Reply with the question only.

Example
Earlier: 1. How many orders are there? 2. Show only the orders from Delhi
New: What is their average price?
Full question: What is the average price of the orders from Delhi?

Example
Earlier: 1. What is the average price of the orders from Delhi?
New: compare that with Pune
Full question: What is the average price of the orders from Delhi and from Pune, for each city?

Example
Earlier: 1. How many orders came from Delhi?
New: and Pune?
Full question: How many orders came from Pune?

Example
Earlier: nothing
New: Compare Delhi and Pune by average price
Full question: What is the average price in Delhi and in Pune, for each city?

Example
Earlier: 1. Which 5 products sell the most?
New: How many customers do we have?
Full question: How many customers do we have?"""

IN_WORDS = """You explain a database result to a business owner in one short, plain sentence (two at most).
- State the answer to the question first. Use only names and numbers from the result, written exactly as shown.
- No advice, no guesses about reasons, no calculations of your own, no mention of SQL, rows or tables."""


FITS = """You check if a question fits a database. First name what the question asks about, then what one row of the tables is, then decide.
Reply in one line: asks about <thing and facts>; rows are <thing>; YES or NO.
NO only if the thing or a needed fact is not recorded in any column. Different words, other languages and spelling mistakes are fine. A greeting or general chat is NO."""

POINTS_BACK = re.compile(
    r"\b(it|its|they|them|their|theirs|those|these|this|that|he|she|his|her|same|instead|only|just|ones?|also|too|else|"
    r"above|previous|earlier|first one|last one|now|again|unhe|unka|unki|unke|inka|inki|iska|iski|aur|sirf)\b"
    r"|^(now )?(compare|versus|vs)\.? (it|them|that|this|those|these|with|to|against)\b|^(versus|vs)\b"
    r"|^(and|or|but|what about|how about|by|for|in|from|with|without|sort|order|group|split|break)\b"
    r"|(?<!are )(?<!is )(?<!were )(?<!was )\bthere\b", re.I)
STARTS = re.compile(r"^(how|what|which|who|when|where|list|show|give|count|find|name|tell|is|are|do|does|did)\b", re.I)


def points_back(message, things=()):
    """True if a message may need the earlier questions to make sense.

    A few words such as 'Germany' do. A short message that names one of the things (tables) doesn't.
    """
    if POINTS_BACK.search(message):
        return True
    named = any(re.search(rf"\b{re.escape(t.lower().rstrip('s'))}", message.lower()) for t in things)
    return len(message.split()) < 6 and not STARTS.search(message) and not named


def current_topic(earlier):
    """The questions since the last one that made sense alone. Older ones belong to another topic.

    earlier is a list of (what was typed, the full question).
    """
    start = 0
    for i, (typed, full) in enumerate(earlier):
        if typed == full:
            start = i
    return [full for _, full in earlier[start:]]


def keeps_words(message, full):
    """False if a rewritten question lost what the user typed."""
    small = {"what", "about", "with", "only", "show", "them", "their", "those", "these", "that", "this", "ones", "same", "compare", "versus",
             "instead", "just", "also", "top", "first", "last", "from", "and", "the", "for", "how", "then", "now", "but", "give", "list", "please", "sort", "each"}
    words = [w for w in re.findall(r"\w+", message.lower()) if (len(w) > 2 or w.isdigit()) and w not in small]
    if not words:
        return True
    kept = sum((w if w.isdigit() else w[:4]) in full.lower() for w in words)
    return kept >= 0.6 * len(words)


class Cancelled(Exception):
    """The user stopped the question."""


class ModelUnavailable(Exception):
    """The model files are missing or didn't load."""


class Engine:
    def __init__(self):
        self.state = "loading"  # loading, ready or failed
        self.error = ""
        self._jobs = queue.Queue()
        self._model = self._tokenizer = None
        self._layers = []
        threading.Thread(target=self._work, daemon=True, name="model").start()

    # ---- jobs ----
    def submit(self, work):
        """Run work() on the model's thread, after the jobs before it."""
        if self.state == "failed":
            raise ModelUnavailable(self.error)
        self._jobs.put(work)
        return self._jobs.qsize()

    def _work(self):
        try:
            self._load()
            self.state = "ready"
        except Exception as problem:  # the website still works without the model, except for asking
            traceback.print_exc()
            self.error = str(problem) if isinstance(problem, ModelUnavailable) else "The AI model didn't load. Restart the app and check the terminal."
            self.state = "failed"
        while True:
            work = self._jobs.get()
            try:
                work()
            except Exception:  # each job reports its own errors; this only keeps the thread alive
                traceback.print_exc()

    def _load(self):
        for needed in (MODEL, LORA):
            if not needed.exists():
                raise ModelUnavailable(f"The AI model is missing. It should be in models/{needed.name}.")
        from mlx_lm import load

        self._model, self._tokenizer = load(str(MODEL), adapter_path=str(LORA))
        self._layers = [(m, m.scale) for _, m in self._model.named_modules() if hasattr(m, "lora_a")]

    # ---- writing, only to be called from inside a job ----
    def _generate(self, tokens, lora, most, on_text=None, cancelled=None):
        from mlx_lm import stream_generate

        if self.state == "failed":
            raise ModelUnavailable(self.error)
        for layer, scale in self._layers:
            layer.scale = scale if lora else 0.0
        text = ""
        for part in stream_generate(self._model, self._tokenizer, tokens, max_tokens=most):
            if cancelled is not None and cancelled.is_set():
                raise Cancelled
            text += part.text
            if on_text and part.text:
                on_text(part.text)
        return text.strip()

    def write_sql(self, question, tables, previous=None, on_text=None, cancelled=None):
        """The fine-tuned model writes SQL, with the same prompt it was trained on."""
        if self._tokenizer is None:
            raise ModelUnavailable(self.error)
        tokens = encode(self._tokenizer, question, tables, previous)
        text = self._generate(tokens, True, 400, on_text, cancelled)
        return re.sub(r"^```\w*\s*|\s*```$", "", text).strip()

    def _chat(self, system, user, most, cancelled):
        if self._tokenizer is None:
            raise ModelUnavailable(self.error)
        text = self._tokenizer.apply_chat_template(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            add_generation_prompt=True, enable_thinking=False, tokenize=False,
        )
        return self._generate(self._tokenizer.encode(text, add_special_tokens=False), False, most, None, cancelled)

    def complete_question(self, earlier, message, things=(), cancelled=None):
        """Turn 'What about Japan?' into a full question. earlier is a list of (typed, full)."""
        follows = bool(earlier) and points_back(message, things)
        if not follows and not re.match(r"compare\b", message, re.I):  # "for each" makes better SQL than "compare"
            return message
        listed = " ".join(f"{i}. {q}" for i, q in enumerate(current_topic(earlier)[-4:], 1)) if follows else "nothing"
        text = self._chat(FOLLOW_UP, f"Earlier: {listed}\nNew: {message}\nFull question:", 90, cancelled)
        text = text.splitlines()[0].strip().strip('"') if text else ""
        text = re.sub(r"^Full question:\s*", "", text)
        return text if 3 <= len(text) <= 400 and keeps_words(message, text) else message

    def fits(self, question, tables, cancelled=None):
        """Can the tables answer this? Returns (yes or no, what one row is).

        On 15 questions the jobs data can't answer it caught all, and it doubted 6 of 60 that it can.
        So a 'no' is shown as a doubt that the user can overrule.
        """
        text = self._chat(FITS, f"Tables:\n{tables}\n\nQuestion: {question}", 70, cancelled)
        rows = re.search(r"rows are ([^;]{3,60});", text)
        return not re.search(r"\bNO\W*$", text), re.sub(r"[<>*`]", "", rows[1]).strip() if rows else ""

    def in_words(self, question, table, cancelled=None):
        """Put a small result into words. The caller checks the numbers."""
        return self._chat(IN_WORDS, f"Question: {question}\nResult:\n{table}\nAnswer:", 90, cancelled)
