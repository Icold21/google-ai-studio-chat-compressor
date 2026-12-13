"""Prompt construction and calls to the local analyst model."""

from __future__ import annotations

import re
import threading

from .i18n import get_language
from .models import LayoutOptions, OllamaConfig, Turn
from .ollama import OllamaClient

PROMPT_VERSION = 5

# Qwen's tokenizer spends roughly 2.5 characters per token on Russian and a bit
# more on English. The estimate is deliberately conservative.
CHARS_PER_TOKEN = 2.5

SYSTEM_PROMPT_TEMPLATE = """\
You are an independent expert analyst. Your job is to produce an objective, \
compact summary of the language model's response ("{assistant}") to the user's \
message ("{user}").

RULES:
1. Always write in the third person: "{user}", "{assistant}", "the model".
2. Never write in the first person ("I", "we"), never answer the user directly \
and never role-play the conversation.
3. Your text is an external meta-review, not a continuation of the dialogue.
4. Do not add preambles, apologies or Markdown formatting.
5. LANGUAGE IS STRICT: every sentence of the analysis must be written in \
{language}. Never mix languages. The ONLY English words allowed in the whole \
answer are the four mandatory headings below; after each heading, the body \
text continues in {language}. Quoting the dialogue is allowed, but the frame \
around each quote must still be in {language}.

{finale_context}\
OUTPUT FORMAT — CRITICAL. The answer contains exactly four items with these \
headings, verbatim in English (only the headings are English; the text after \
each heading is in {language}):

1. Thinking trajectory: a brief analysis of the model's reasoning, its forks and motives.
2. Response summary: the essence of what the model told the user — facts, decisions, steps.
3. Key quotes: 2–3 of the most important phrases, terms or metaphors.
4. Model intent: the main message, emotional tone and psychological goal of the response.

The answer MUST start with "1. Thinking trajectory:" and contain no text before \
it. Write in {language}. Keep it concise: 120–250 words."""

FINALE_CONTEXT_TEMPLATE = """\
FINALE CONTEXT (to understand the overall dynamics of the relationship):
---
{context}
---

"""

USER_PROMPT_TEMPLATE = """\
ANALYZE THE FOLLOWING DIALOGUE TURN:

[USER MESSAGE]:
{user}

[THINKING]:
{thinking}

[RESPONSE]:
{answer}"""

EMPTY_USER = "(message without text / media attachment)"
EMPTY_THINKING = "(thinking was not recorded)"
EMPTY_ANSWER = "(no textual response)"

TRUNCATION_MARKER = "\n\n[… fragment truncated to fit the context …]\n\n"

_OUTPUT_LANGUAGES = {"en": "English", "ru": "Russian"}


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return int(len(text) / CHARS_PER_TOKEN) + 1


def truncate_to_tokens(text: str, max_tokens: int) -> str:
    """Trim text to a token budget, keeping both the head and the tail."""
    if max_tokens <= 0:
        return ""
    limit = int(max_tokens * CHARS_PER_TOKEN)
    if len(text) <= limit:
        return text

    head_len = int(limit * 0.6)
    tail_len = max(limit - head_len - len(TRUNCATION_MARKER), 0)
    head = text[:head_len].rstrip()
    tail = text[-tail_len:].lstrip() if tail_len else ""
    return f"{head}{TRUNCATION_MARKER}{tail}" if tail else f"{head}{TRUNCATION_MARKER}"


def build_finale_context(turns: list[Turn], snippet: int = 350) -> str:
    """Short digest of the final turns — the emotional background for the analyst."""
    if not turns:
        return ""
    lines: list[str] = []
    for index, turn in enumerate(turns, 1):
        user = (turn.user_text or EMPTY_USER).strip()[:snippet]
        answer = (turn.model_text or EMPTY_ANSWER).strip()[:snippet]
        lines.append(f"FINALE #{index} — {user}")
        lines.append(f"FINALE #{index} — response: {answer}")
        lines.append("")
    return FINALE_CONTEXT_TEMPLATE.format(context="\n".join(lines).strip())


def build_system_prompt(layout: LayoutOptions, finale_context: str = "") -> str:
    return SYSTEM_PROMPT_TEMPLATE.format(
        user=layout.user_name or "the user",
        assistant=layout.assistant_name or "the assistant",
        finale_context=finale_context,
        language=_OUTPUT_LANGUAGES.get(get_language(), "English"),
    )


def build_user_prompt(turn: Turn, budget_tokens: int) -> str:
    """Build a turn prompt that fits into the available context."""
    user = (turn.user_text or "").strip() or EMPTY_USER
    thinking = (turn.model_thinking or "").strip() or EMPTY_THINKING
    answer = (turn.model_text or "").strip() or EMPTY_ANSWER

    reserved = estimate_tokens(USER_PROMPT_TEMPLATE)
    available = max(budget_tokens - reserved, 128)

    # Priority: model response, then user message, then thinking.
    answer_budget = int(available * 0.50)
    user_budget = int(available * 0.25)
    thinking_budget = available - answer_budget - user_budget

    return USER_PROMPT_TEMPLATE.format(
        user=truncate_to_tokens(user, user_budget),
        thinking=truncate_to_tokens(thinking, thinking_budget),
        answer=truncate_to_tokens(answer, answer_budget),
    )


def clean_summary(text: str) -> str:
    """Remove accidental code fences and extra whitespace."""
    cleaned = text.strip()
    cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


class Summarizer:
    """Generates per-turn summaries with a local Ollama model."""

    def __init__(
        self,
        config: OllamaConfig,
        layout: LayoutOptions,
        *,
        finale_context: str = "",
        cancel: threading.Event | None = None,
        client: OllamaClient | None = None,
    ) -> None:
        self.config = config
        self.layout = layout
        self.cancel = cancel
        self.client = client or OllamaClient(config)
        self.system_prompt = build_system_prompt(layout, finale_context)
        # Reserve room for the model's answer and the system prompt. When
        # thinking is enabled an extra budget is reserved for the reasoning
        # prefix, so it does not squeeze the visible response.
        generation_budget = config.num_predict
        if config.think:
            generation_budget += max(0, config.thinking_budget)
        self.budget_tokens = max(
            config.num_ctx - generation_budget - estimate_tokens(self.system_prompt) - 128,
            256,
        )

    def content_hash(self, turn: Turn) -> str:
        from .cache import fingerprint

        return fingerprint(
            PROMPT_VERSION,
            get_language(),
            self.config.model,
            self.layout.user_name,
            self.layout.assistant_name,
            turn.user_text,
            turn.model_thinking,
            turn.model_text,
        )

    def summarize(self, turn: Turn) -> str:
        prompt = build_user_prompt(turn, self.budget_tokens)
        summary = self.client.generate(prompt, self.system_prompt, cancel=self.cancel)
        return clean_summary(summary)
