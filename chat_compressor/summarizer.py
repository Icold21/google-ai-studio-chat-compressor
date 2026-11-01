"""Подготовка промптов и вызов локальной модели-аналитика."""

from __future__ import annotations

import re
import threading

from .models import LayoutOptions, OllamaConfig, Turn
from .ollama import OllamaClient

PROMPT_VERSION = 3

# Для русского текста токенизатор Qwen тратит ~2.5 символа на токен.
# Берём с запасом, чтобы не упереться в обрезку контекста.
CHARS_PER_TOKEN = 2.5

SYSTEM_PROMPT_TEMPLATE = """\
Ты — независимый эксперт-аналитик. Твоя задача — составить объективное и ёмкое \
резюме ответа языковой модели («{assistant}») на реплику пользователя («{user}»).

ПРАВИЛА:
1. Пиши СТРОГО от третьего лица: «{user}», «{assistant}», «модель».
2. КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО писать от первого лица («я», «мне», «мы»), \
отвечать пользователю напрямую или отыгрывать роль собеседника.
3. Твой текст — профессиональный внешний мета-разбор диалога, а не продолжение беседы.
4. Не добавляй вводных фраз, извинений и markdown-разметки.

{finale_context}\
ФОРМАТ — КРИТИЧЕСКИ ВАЖЕН. Ответ состоит РОВНО из четырёх пунктов \
с заголовками дословно на английском:

1. Thinking trajectory: краткий анализ хода рассуждений модели, логических развилок и мотивов.
2. Response summary: суть того, что модель ответила пользователю — факты, решения, шаги.
3. Key quotes: 2–3 самые важные фразы, термины или метафоры.
4. Model intent: главный посыл, эмоциональный тон и психологическая цель ответа.

Ответ ДОЛЖЕН начинаться с «1. Thinking trajectory:» и не содержать текста \
до первого заголовка. Пиши по-русски, ёмко: 120–250 слов."""

FINALE_CONTEXT_TEMPLATE = """\
КОНТЕКСТ ФИНАЛА ДИАЛОГА (для понимания общей динамики отношений):
---
{context}
---

"""

USER_PROMPT_TEMPLATE = """\
ПРОАНАЛИЗИРУЙ СЛЕДУЮЩУЮ РЕПЛИКУ ДИАЛОГА:

[USER MESSAGE]:
{user}

[THINKING]:
{thinking}

[RESPONSE]:
{answer}"""

EMPTY_USER = "(сообщение без текста / медиавложение / системный триггер)"
EMPTY_THINKING = "(ход мысли не зафиксирован)"
EMPTY_ANSWER = "(текстовый ответ отсутствует)"

TRUNCATION_MARKER = "\n\n[… фрагмент сокращён, чтобы уложиться в контекст …]\n\n"


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return int(len(text) / CHARS_PER_TOKEN) + 1


def truncate_to_tokens(text: str, max_tokens: int) -> str:
    """Обрезает текст до бюджета, сохраняя начало и конец."""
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
    """Короткая выжимка финальных реплик — общий эмоциональный фон для аналитика."""
    if not turns:
        return ""
    lines: list[str] = []
    for index, turn in enumerate(turns, 1):
        user = (turn.user_text or EMPTY_USER).strip()[:snippet]
        answer = (turn.model_text or EMPTY_ANSWER).strip()[:snippet]
        lines.append(f"ФИНАЛ #{index} — {user}")
        lines.append(f"ФИНАЛ #{index} — ответ: {answer}")
        lines.append("")
    return FINALE_CONTEXT_TEMPLATE.format(context="\n".join(lines).strip())


def build_system_prompt(
    layout: LayoutOptions, finale_context: str = ""
) -> str:
    return SYSTEM_PROMPT_TEMPLATE.format(
        user=layout.user_name or "пользователь",
        assistant=layout.assistant_name or "ассистент",
        finale_context=finale_context,
    )


def build_user_prompt(turn: Turn, budget_tokens: int) -> str:
    """Собирает промпт реплики, укладывая её в доступный контекст."""
    user = (turn.user_text or "").strip() or EMPTY_USER
    thinking = (turn.model_thinking or "").strip() or EMPTY_THINKING
    answer = (turn.model_text or "").strip() or EMPTY_ANSWER

    reserved = estimate_tokens(USER_PROMPT_TEMPLATE)
    available = max(budget_tokens - reserved, 128)

    # Приоритет: ответ модели, затем сообщение пользователя, затем финкинг.
    answer_budget = int(available * 0.50)
    user_budget = int(available * 0.25)
    thinking_budget = available - answer_budget - user_budget

    return USER_PROMPT_TEMPLATE.format(
        user=truncate_to_tokens(user, user_budget),
        thinking=truncate_to_tokens(thinking, thinking_budget),
        answer=truncate_to_tokens(answer, answer_budget),
    )


def clean_summary(text: str) -> str:
    """Убирает возможные обёртки вроде ```text ... ``` и лишние пробелы."""
    cleaned = text.strip()
    cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


class Summarizer:
    """Генерирует саммари реплик через локальную модель Ollama."""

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
        # Оставляем место под ответ модели и системный промпт.
        self.budget_tokens = max(
            config.num_ctx - config.num_predict - estimate_tokens(self.system_prompt) - 128,
            256,
        )

    def content_hash(self, turn: Turn) -> str:
        from .cache import fingerprint

        return fingerprint(
            PROMPT_VERSION,
            self.config.model,
            self.layout.user_name,
            self.layout.assistant_name,
            turn.user_text,
            turn.model_thinking,
            turn.model_text,
        )

    def summarize(self, turn: Turn) -> str:
        prompt = build_user_prompt(turn, self.budget_tokens)
        summary = self.client.generate(
            prompt, self.system_prompt, cancel=self.cancel
        )
        return clean_summary(summary)
