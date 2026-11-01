"""Экспорт архива в Markdown.

Формат рассчитан на Obsidian и на прямую подачу файла языковой модели:
метаданные и теги — на английском (жёсткие якоря внимания), содержимое — на
языке оригинала.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from ..errors import BuildCancelled
from ..models import ChatArchive, LayoutOptions, Turn
from ..parser import format_datetime

ProgressCallback = Callable[[int, int], None]


class MarkdownExporter:
    def __init__(self, layout: LayoutOptions) -> None:
        self.layout = layout

    def export(
        self,
        archive: ChatArchive,
        main_turns: list[Turn],
        finale_turns: list[Turn],
        summaries: dict[int, str],
        output_path: str | Path,
        *,
        progress: ProgressCallback | None = None,
        cancel: threading.Event | None = None,
    ) -> Path:
        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)

        lines: list[str] = []
        self._append_header(lines, archive)
        self._append_guide(lines)

        total_steps = max(len(main_turns) + len(finale_turns), 1)
        done = 0

        for number, turn in enumerate(main_turns, 1):
            if cancel is not None and cancel.is_set():
                raise BuildCancelled()
            self._append_turn(lines, turn, number, summaries)
            done += 1
            if progress:
                progress(done, total_steps)

        if finale_turns:
            lines.append("")
            lines.append("## [MODEL_SELF_INSTRUCTION]")
            lines.append("")
            lines.append(
                "> Финальные реплики диалога в исходном неотредактированном виде. "
                "Ход мысли сохранён полностью — это опора для продолжения разговора."
            )
            lines.append("")
            start = len(main_turns) + 1
            for offset, turn in enumerate(finale_turns):
                if cancel is not None and cancel.is_set():
                    raise BuildCancelled()
                self._append_finale_turn(lines, turn, start + offset)
                done += 1
                if progress:
                    progress(done, total_steps)
            lines.append("[/MODEL_SELF_INSTRUCTION]")

        output.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
        if progress:
            progress(total_steps, total_steps)
        return output

    # -- части документа ----------------------------------------------------

    def _append_header(self, lines: list[str], archive: ChatArchive) -> None:
        user = self.layout.user_name
        assistant = self.layout.assistant_name
        lines.append("---")
        lines.append(self.layout.title)
        lines.append("")
        lines.append(f"[Participants]: {user} & {assistant}")
        lines.append(f"[Model]: {archive.model}")
        if self.layout.is_extended:
            lines.append(f"[Analyst]: {self.layout.analyst_label}")
        lines.append(f"[First message]: {format_datetime(archive.start_time)}")
        lines.append(f"[Last message]: {format_datetime(archive.end_time)}")
        lines.append(f"[Total turns]: {archive.turn_count}")
        lines.append("---")
        lines.append("")

    def _append_guide(self, lines: list[str]) -> None:
        user_tag = self.layout.user_name.upper()
        if self.layout.is_extended:
            analyst = self.layout.analyst_label or "local model"
            lines.append(f"> [!info] Archive structure")
            lines.append(f"> • `[{user_tag}]` blocks — original user messages with exact timestamps.")
            lines.append(
                f"> • `[RESPONSE_SUMMARY • {analyst}]` blocks — 4-layer meta-analysis: "
                "thinking trajectory, response summary, key quotes, model intent."
            )
            lines.append(
                "> • Final section — the last turns rendered verbatim, including raw thinking."
            )
        else:
            lines.append("> [!info] Archive structure")
            lines.append(f"> • `[{user_tag}]` blocks — original user messages with exact timestamps.")
            lines.append(
                "> • `[RESPONSE]` — placeholder instead of the model's verbose answer. "
                "The meaning is carried by the chain of user requests."
            )
            lines.append(
                "> • Final section — the last turns rendered verbatim, including raw thinking."
            )
        lines.append("")
        lines.append("---")

    def _append_turn(
        self,
        lines: list[str],
        turn: Turn,
        number: int,
        summaries: dict[int, str],
    ) -> None:
        user_time = format_datetime(turn.user_time, style="short")
        lines.append("")
        lines.append(f"**[{user_time}] {self.layout.user_name}:**")
        lines.append("")
        lines.append(turn.user_text.strip() or "_(сообщение без текста / медиавложение)_")
        if turn.attachments_label:
            lines.append("")
            lines.append(f"_Вложения: {turn.attachments_label}_")
        lines.append("")

        model_time = format_datetime(turn.model_time or turn.user_time, style="short")

        if not self.layout.is_extended:
            lines.append(f"**[{model_time}] Model:** `[RESPONSE]`")
            if turn.error:
                lines.append("")
                lines.append(f"_Ошибка генерации: {turn.error}_")
            lines.append("")
            lines.append("---")
            return

        analyst = self.layout.analyst_label or "local model"
        lines.append(f"**[{model_time}] [RESPONSE_SUMMARY • {analyst}]**")
        lines.append("")
        summary = (summaries.get(number) or "").strip()
        if summary:
            lines.append(summary)
        elif turn.error:
            lines.append(f"_Ошибка генерации: {turn.error}_")
        else:
            lines.append("_(саммари для этой реплики не сформировано)_")
        lines.append("")
        lines.append("---")

    def _append_finale_turn(self, lines: list[str], turn: Turn, number: int) -> None:
        user_time = format_datetime(turn.user_time, style="short")
        model_time = format_datetime(turn.model_time or turn.user_time, style="short")

        lines.append("")
        lines.append(f"### Turn #{number} — [{user_time}] {self.layout.user_name}")
        lines.append("")
        lines.append(turn.user_text.strip() or "_(сообщение без текста / медиавложение)_")
        if turn.attachments_label:
            lines.append("")
            lines.append(f"_Вложения: {turn.attachments_label}_")
        lines.append("")
        lines.append(f"#### [{model_time}] [THINKING]")
        lines.append("")
        lines.append(turn.model_thinking.strip() or "_(ход мысли не зафиксирован)_")
        lines.append("")
        lines.append("#### [/THINKING]")
        lines.append("")
        lines.append(f"#### [{model_time}] [RESPONSE]")
        lines.append("")
        lines.append(turn.model_text.strip() or "_(ответ отсутствует)_")
        lines.append("")
