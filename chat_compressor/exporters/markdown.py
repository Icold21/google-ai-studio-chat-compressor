"""Markdown export.

The layout targets Obsidian and direct prompting: metadata and structural tags
stay in English (hard attention anchors), while the payload keeps the original
language of the conversation.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from ..errors import BuildCancelled
from ..i18n import t
from ..models import ChatArchive, LayoutOptions, Turn
from ..parser import format_datetime

ProgressCallback = Callable[[int, int], None]


class MarkdownExporter:
    def __init__(self, layout: LayoutOptions) -> None:
        self.layout = layout

    def render(
        self,
        archive: ChatArchive,
        main_turns: list[Turn],
        finale_turns: list[Turn],
        summaries: dict[int, str],
        *,
        progress: ProgressCallback | None = None,
        cancel: threading.Event | None = None,
    ) -> str:
        """Build the Markdown text without writing it to disk."""
        lines: list[str] = []
        self._append_header(lines, archive)
        self._append_guide(lines)

        if archive.system_instruction and self.layout.include_system_instruction:
            lines.append("")
            lines.append("## [SYSTEM_INSTRUCTION]")
            lines.append("")
            lines.append(archive.system_instruction.strip())
            lines.append("")
            lines.append("[/SYSTEM_INSTRUCTION]")
            lines.append("")
            lines.append("---")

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
                t(
                    "> Final turns in their original, unedited form. "
                    "Thinking is preserved in full — it is the anchor for continuing the conversation."
                )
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

        if progress:
            progress(total_steps, total_steps)
        return "\n".join(lines).rstrip() + "\n"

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
        text = self.render(
            archive,
            main_turns,
            finale_turns,
            summaries,
            progress=progress,
            cancel=cancel,
        )
        output.write_text(text, encoding="utf-8")
        return output

    # -- document parts -----------------------------------------------------

    def _append_header(self, lines: list[str], archive: ChatArchive) -> None:
        lines.append("---")
        lines.append(self.layout.title)
        lines.append("")
        lines.append(
            f"[Participants]: {self.layout.user_name} & {self.layout.assistant_name}"
        )
        lines.append(f"[Model]: {archive.model}")
        if self.layout.is_extended:
            lines.append(f"[Analyst]: {self.layout.analyst_label}")
        lines.append(f"[First message]: {format_datetime(archive.start_time)}")
        lines.append(f"[Last message]: {format_datetime(archive.end_time)}")
        lines.append(f"[Total turns]: {archive.turn_count}")
        lines.append("---")
        lines.append("")

    def _append_guide(self, lines: list[str]) -> None:
        user = self.layout.user_name
        lines.append(t("> [!info] Archive structure"))
        lines.append(t("> • `[{user}]` blocks — original user messages with exact timestamps.", user=user))
        if self.layout.is_extended:
            analyst = self.layout.analyst_label or t("local model")
            lines.append(
                t(
                    "> • `[RESPONSE_SUMMARY • {analyst}]` blocks — four-layer meta-analysis: "
                    "thinking trajectory, response summary, key quotes, model intent.",
                    analyst=analyst,
                )
            )
        elif self.layout.is_raw:
            assistant = self.layout.assistant_name
            lines.append(
                t(
                    "> • `[{assistant}]` blocks — the model's full responses, rendered verbatim.",
                    assistant=assistant,
                )
            )
            lines.append(
                t("> • Thinking — the raw chain of thought, when it was recorded.")
            )
            lines.append(
                t(
                    "> • Nothing is summarised or replaced — a plain readable copy of the dialogue."
                )
            )
        else:
            lines.append(
                t(
                    "> • `[RESPONSE]` — placeholder instead of the model's verbose response. "
                    "The meaning is carried by the chain of user requests."
                )
            )
        if not self.layout.is_raw:
            lines.append(
                t("> • Final section — the last turns rendered verbatim, including raw thinking.")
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
        lines.append(
            turn.user_text.strip() or t("_(message without text / media attachment)_")
        )
        if turn.attachments_label:
            lines.append("")
            lines.append(t("_(attachments: {list})_", list=turn.attachments_label))
        lines.append("")

        model_time = format_datetime(turn.model_time or turn.user_time, style="short")

        if self.layout.is_raw:
            lines.append(f"**[{model_time}] {self.layout.assistant_name}:**")
            lines.append("")
            if turn.model_thinking.strip():
                lines.append(f"<details><summary>{t('Thinking')}</summary>")
                lines.append("")
                lines.append(turn.model_thinking.strip())
                lines.append("")
                lines.append("</details>")
                lines.append("")
            lines.append(turn.model_text.strip() or t("_(no response)_"))
            if turn.error:
                lines.append("")
                lines.append(t("_(generation error: {error})_", error=turn.error))
            lines.append("")
            lines.append("---")
            return

        if not self.layout.is_extended:
            lines.append(f"**[{model_time}] Model:** `[RESPONSE]`")
            if turn.error:
                lines.append("")
                lines.append(t("_(generation error: {error})_", error=turn.error))
            lines.append("")
            lines.append("---")
            return

        analyst = self.layout.analyst_label or t("local model")
        lines.append(f"**[{model_time}] [RESPONSE_SUMMARY • {analyst}]**")
        lines.append("")
        summary = (summaries.get(number) or "").strip()
        if summary:
            lines.append(summary)
        elif turn.error:
            lines.append(t("_(generation error: {error})_", error=turn.error))
        else:
            lines.append(t("_(no summary was generated for this turn)_"))
        lines.append("")
        lines.append("---")

    def _append_finale_turn(self, lines: list[str], turn: Turn, number: int) -> None:
        user_time = format_datetime(turn.user_time, style="short")
        model_time = format_datetime(turn.model_time or turn.user_time, style="short")

        lines.append("")
        lines.append(
            "### "
            + t(
                "Turn #{number} — [{time}] {user}",
                number=number,
                time=user_time,
                user=self.layout.user_name,
            )
        )
        lines.append("")
        lines.append(
            turn.user_text.strip() or t("_(message without text / media attachment)_")
        )
        if turn.attachments_label:
            lines.append("")
            lines.append(t("_(attachments: {list})_", list=turn.attachments_label))
        lines.append("")
        lines.append(f"#### [{model_time}] [THINKING]")
        lines.append("")
        lines.append(turn.model_thinking.strip() or t("_(thinking was not recorded)_"))
        lines.append("")
        lines.append("#### [/THINKING]")
        lines.append("")
        lines.append(f"#### [{model_time}] [RESPONSE]")
        lines.append("")
        lines.append(turn.model_text.strip() or t("_(no response)_"))
        lines.append("")
