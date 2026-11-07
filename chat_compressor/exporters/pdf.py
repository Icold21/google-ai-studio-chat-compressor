"""PDF archive builder based on ReportLab.

The palette follows Google's visual language: blue blocks for the user, green
cards for the meta-analysis, a light-blue final section. All names and captions
come from :class:`LayoutOptions` and the active language, so nothing personal is
hard-coded.
"""

from __future__ import annotations

import functools
import os
import threading
from pathlib import Path
from typing import Callable

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ..errors import BuildCancelled
from ..i18n import t
from ..models import ChatArchive, LayoutOptions, Turn
from ..parser import format_datetime
from .common import escape_xml, iter_paragraph_lines, safe_text

ProgressCallback = Callable[[int, int], None]

PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN = 36
CONTENT_WIDTH = PAGE_WIDTH - MARGIN * 2

BLUE = colors.HexColor("#1A73E8")
BLUE_DARK = colors.HexColor("#174EA6")
BLUE_LIGHT = colors.HexColor("#E8F0FE")
BLUE_BORDER = colors.HexColor("#AECBFA")
GREEN = colors.HexColor("#137333")
TEXT = colors.HexColor("#202124")
MUTED = colors.HexColor("#5F6368")
LIGHT_TEXT = colors.HexColor("#9AA0A6")
BORDER = colors.HexColor("#DADCE0")
SURFACE = colors.HexColor("#F8F9FA")
GUIDE_BG = colors.HexColor("#F1F3F4")

FONT_NAME = "GASC-Sans"

_FONT_CANDIDATES = (
    # Windows
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\calibri.ttf",
    # macOS
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial.ttf",
    # Linux
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
)


def register_cyrillic_font() -> str:
    """Register a font with Cyrillic support and return its name."""
    if FONT_NAME in pdfmetrics.getRegisteredFontNames():
        return FONT_NAME
    for candidate in _FONT_CANDIDATES:
        if os.path.exists(candidate):
            try:
                pdfmetrics.registerFont(TTFont(FONT_NAME, candidate))
                return FONT_NAME
            except Exception:  # noqa: BLE001 - try the next font
                continue
    return "Helvetica"


class NumberedCanvas:
    """Canvas wrapper that adds page numbers and a footer."""

    def __new__(cls, *args, **kwargs):  # pragma: no cover - thin wrapper
        from reportlab.pdfgen import canvas as _canvas

        footer_text = kwargs.pop("footer_text", "")
        font_name = kwargs.pop("font_name", FONT_NAME)

        class _Canvas(_canvas.Canvas):
            def __init__(self, *canvas_args, **canvas_kwargs):
                super().__init__(*canvas_args, **canvas_kwargs)
                self._saved_page_states: list[dict] = []

            def showPage(self):  # noqa: N802 - ReportLab API
                self._saved_page_states.append(dict(self.__dict__))
                self._startPage()

            def save(self):
                total = len(self._saved_page_states)
                for state in self._saved_page_states:
                    self.__dict__.update(state)
                    self._draw_footer(total)
                    _canvas.Canvas.showPage(self)
                _canvas.Canvas.save(self)

            def _draw_footer(self, total: int):
                self.saveState()
                self.setFont(font_name, 8)
                self.setFillColor(MUTED)
                self.setStrokeColor(BORDER)
                self.setLineWidth(0.5)
                self.line(MARGIN, 32, PAGE_WIDTH - MARGIN, 32)
                self.drawString(MARGIN, 20, safe_text(footer_text))
                self.drawRightString(
                    PAGE_WIDTH - MARGIN,
                    20,
                    t("Page {page} of {total}", page=self._pageNumber, total=total),
                )
                self.restoreState()

        return _Canvas(*args, **kwargs)


class PdfExporter:
    def __init__(self, layout: LayoutOptions) -> None:
        self.layout = layout
        self.font = register_cyrillic_font()

    # -- styles -------------------------------------------------------------

    def _styles(self) -> dict[str, ParagraphStyle]:
        f = self.font
        return {
            "title": ParagraphStyle(
                "GascTitle",
                fontName=f,
                fontSize=16,
                leading=21,
                textColor=BLUE,
                spaceAfter=3,
            ),
            "subtitle": ParagraphStyle(
                "GascSubtitle",
                fontName=f,
                fontSize=9,
                leading=13,
                textColor=MUTED,
                spaceAfter=6,
            ),
            "meta_label": ParagraphStyle(
                "GascMetaLabel", fontName=f, fontSize=8.5, leading=11, textColor=MUTED
            ),
            "meta_value": ParagraphStyle(
                "GascMetaValue", fontName=f, fontSize=8.5, leading=11, textColor=TEXT
            ),
            "guide": ParagraphStyle(
                "GascGuide",
                fontName=f,
                fontSize=8,
                leading=11.5,
                textColor=colors.HexColor("#3C4043"),
            ),
            "user_header": ParagraphStyle(
                "GascUserHeader",
                fontName=f,
                fontSize=9.5,
                leading=13,
                textColor=BLUE,
                spaceBefore=4,
                spaceAfter=3,
                keepWithNext=True,
            ),
            "user_body": ParagraphStyle(
                "GascUserBody",
                fontName=f,
                fontSize=9,
                leading=13.5,
                textColor=TEXT,
                leftIndent=8,
                spaceAfter=2,
            ),
            "assistant_header": ParagraphStyle(
                "GascAssistantHeader",
                fontName=f,
                fontSize=9.5,
                leading=13,
                textColor=GREEN,
                spaceBefore=4,
                spaceAfter=3,
                keepWithNext=True,
            ),
            "summary_header": ParagraphStyle(
                "GascSummaryHeader",
                fontName=f,
                fontSize=9,
                leading=12.5,
                textColor=GREEN,
                leftIndent=8,
                spaceBefore=3,
                spaceAfter=2,
                keepWithNext=True,
            ),
            "summary_desc": ParagraphStyle(
                "GascSummaryDesc",
                fontName=f,
                fontSize=7.5,
                leading=9.5,
                textColor=MUTED,
                leftIndent=8,
                spaceAfter=4,
                keepWithNext=True,
            ),
            "summary_body": ParagraphStyle(
                "GascSummaryBody",
                fontName=f,
                fontSize=8.5,
                leading=12,
                textColor=colors.HexColor("#3C4043"),
                leftIndent=14,
                spaceAfter=2,
            ),
            "placeholder": ParagraphStyle(
                "GascPlaceholder",
                fontName=f,
                fontSize=8.5,
                leading=12,
                textColor=LIGHT_TEXT,
                leftIndent=8,
                spaceAfter=4,
            ),
            "finale_title": ParagraphStyle(
                "GascFinaleTitle",
                fontName=f,
                fontSize=13,
                leading=17,
                textColor=BLUE_DARK,
                alignment=1,
                spaceAfter=3,
            ),
            "finale_label": ParagraphStyle(
                "GascFinaleLabel",
                fontName=f,
                fontSize=9.5,
                leading=13,
                textColor=colors.HexColor("#185ABC"),
                spaceBefore=6,
                spaceAfter=3,
                keepWithNext=True,
            ),
            "finale_thought": ParagraphStyle(
                "GascFinaleThought",
                fontName=f,
                fontSize=8.5,
                leading=12.5,
                textColor=MUTED,
                leftIndent=10,
                spaceAfter=2,
            ),
        }

    # -- building blocks ----------------------------------------------------

    def _meta_table(self, archive: ChatArchive, styles: dict) -> Table:
        label, value = styles["meta_label"], styles["meta_value"]
        analyst_label = self.layout.analyst_label or t("local model")
        mode_value = (
            analyst_label
            if self.layout.is_extended
            else t("Raw")
            if self.layout.is_raw
            else t("Standard")
        )
        rows = [
            [
                Paragraph(f"<b>{t('Participants:')}</b>", label),
                Paragraph(
                    escape_xml(f"{self.layout.user_name} & {self.layout.assistant_name}"),
                    value,
                ),
                Paragraph(f"<b>{t('Dialogue model:')}</b>", label),
                Paragraph(escape_xml(archive.model), value),
            ],
            [
                Paragraph(f"<b>{t('First message:')}</b>", label),
                Paragraph(format_datetime(archive.start_time), value),
                Paragraph(
                    f"<b>{t('Analyst:') if self.layout.is_extended else t('Mode:')}</b>",
                    label,
                ),
                Paragraph(
                    escape_xml(mode_value),
                    value,
                ),
            ],
            [
                Paragraph(f"<b>{t('Last message:')}</b>", label),
                Paragraph(format_datetime(archive.end_time), value),
                Paragraph(f"<b>{t('Total turns:')}</b>", label),
                Paragraph(str(archive.turn_count), value),
            ],
        ]
        table = Table(
            rows,
            colWidths=[
                CONTENT_WIDTH * 0.18,
                CONTENT_WIDTH * 0.32,
                CONTENT_WIDTH * 0.18,
                CONTENT_WIDTH * 0.32,
            ],
        )
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), SURFACE),
                    ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E8EAED")),
                    ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ]
            )
        )
        return table

    def _guide_table(self, styles: dict) -> Table:
        user = escape_xml(self.layout.user_name)
        if self.layout.is_extended:
            analyst = escape_xml(self.layout.analyst_label or t("local model"))
            bullets = [
                t(
                    "• Blue blocks [{user}]: original user messages with exact date and time.",
                    user=user,
                ),
                t(
                    "• Green blocks [RESPONSE_SUMMARY • {analyst}]: objective meta-analysis — "
                    "thinking trajectory, facts, quotes and the model's intent. "
                    "Generated by a local model acting as an independent observer.",
                    analyst=analyst,
                ),
                t("• Final section: the last turns rendered verbatim, including raw thinking."),
            ]
        elif self.layout.is_raw:
            assistant = escape_xml(self.layout.assistant_name)
            bullets = [
                t(
                    "• Blue blocks [{user}]: original user messages with exact date and time.",
                    user=user,
                ),
                t(
                    "• Green blocks [{assistant}]: the model's full responses, rendered verbatim.",
                    assistant=assistant,
                ),
                t("• Thinking: the raw chain of thought, when it was recorded."),
                t("• Nothing is summarised or replaced — a plain readable copy of the dialogue."),
            ]
        else:
            bullets = [
                t(
                    "• Blue blocks [{user}]: original user messages with exact date and time.",
                    user=user,
                ),
                t(
                    "• Grey blocks [RESPONSE]: placeholders instead of the model's responses — "
                    "the meaning is carried by the chain of user requests."
                ),
                t("• Final section: the last turns rendered verbatim, including raw thinking."),
            ]

        table = Table(
            [
                [Paragraph(f"<b>{t('ARCHIVE STRUCTURE:')}</b>", styles["meta_label"])],
                [Paragraph("<br/>".join(bullets), styles["guide"])],
            ],
            colWidths=[CONTENT_WIDTH],
        )
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), GUIDE_BG),
                    ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        return table

    def _system_instruction_box(self, text: str, styles: dict) -> Table:
        # Split a long instruction across table rows so it can break between
        # pages and never triggers LayoutError on a single huge cell.
        chunks = [text[i : i + 1200] for i in range(0, len(text), 1200)] or [""]
        data = [
            [
                Paragraph(
                    f"<b>{t('System instruction / assistant persona:')}</b>",
                    styles["meta_label"],
                )
            ]
        ]
        data.extend(
            [[Paragraph(escape_xml(chunk).replace("\n", "<br/>"), styles["guide"])]]
            for chunk in chunks
        )
        table = Table(data, colWidths=[CONTENT_WIDTH])
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#EEF3FD")),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#D2E3FC")),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        return table

    def _text_lines(self, text: str, style: ParagraphStyle, story: list) -> None:
        for line in iter_paragraph_lines(text):
            if line:
                story.append(Paragraph(escape_xml(line), style))
            else:
                story.append(Spacer(1, 2))

    # -- assembly -----------------------------------------------------------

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

        styles = self._styles()
        doc = SimpleDocTemplate(
            str(output),
            pagesize=A4,
            rightMargin=MARGIN,
            leftMargin=MARGIN,
            topMargin=MARGIN,
            bottomMargin=48,
            title=self.layout.title,
            author=self.layout.user_name,
            subject=t("Archive of a dialogue with a language model"),
        )

        story: list = []
        story.append(Paragraph(escape_xml(self.layout.title), styles["title"]))
        if self.layout.subtitle:
            story.append(Paragraph(escape_xml(self.layout.subtitle), styles["subtitle"]))
        story.append(Spacer(1, 6))
        story.append(self._meta_table(archive, styles))
        story.append(Spacer(1, 6))
        story.append(self._guide_table(styles))
        story.append(Spacer(1, 6))

        if archive.system_instruction and self.layout.include_system_instruction:
            story.append(self._system_instruction_box(archive.system_instruction, styles))
            story.append(Spacer(1, 6))

        story.append(HRFlowable(width="100%", thickness=1, color=BLUE, spaceAfter=10))

        total_steps = len(main_turns) + len(finale_turns) + 1
        done = 0
        for number, turn in enumerate(main_turns, 1):
            if cancel is not None and cancel.is_set():
                raise BuildCancelled()
            self._append_turn(story, turn, number, summaries, styles)
            done += 1
            if progress:
                progress(done, total_steps)

        if finale_turns:
            story.append(PageBreak())
            story.append(Spacer(1, 6))
            self._append_finale_header(story, styles)
            start_number = len(main_turns) + 1
            for offset, turn in enumerate(finale_turns):
                if cancel is not None and cancel.is_set():
                    raise BuildCancelled()
                self._append_finale_turn(story, turn, start_number + offset, styles)
                done += 1
                if progress:
                    progress(done, total_steps)

        make_canvas = functools.partial(
            NumberedCanvas,
            footer_text=(
                f"{self.layout.title} • "
                f"{self.layout.user_name} & {self.layout.assistant_name}"
            ),
            font_name=self.font,
        )
        doc.build(story, canvasmaker=make_canvas)
        if progress:
            progress(total_steps, total_steps)
        return output

    def _append_turn(
        self,
        story: list,
        turn: Turn,
        number: int,
        summaries: dict[int, str],
        styles: dict,
    ) -> None:
        user_time = format_datetime(turn.user_time, style="short") if turn.user_time else ""
        stamp = f" &nbsp;•&nbsp; <i>{escape_xml(user_time)}</i>" if user_time else ""

        story.append(
            Paragraph(
                f"<b>[ {escape_xml(self.layout.user_name)} ]</b>"
                f" &nbsp;•&nbsp; {t('Message #{number}', number=number)}{stamp}",
                styles["user_header"],
            )
        )

        if turn.user_text.strip():
            self._text_lines(turn.user_text, styles["user_body"], story)
        else:
            story.append(
                Paragraph(t("(message without text / media attachment)"), styles["placeholder"])
            )

        if turn.attachments_label:
            story.append(
                Paragraph(
                    f"<i>{t('Attachments: {list}', list=escape_xml(turn.attachments_label))}</i>",
                    styles["placeholder"],
                )
            )

        story.append(Spacer(1, 3))

        model_time = turn.model_time or turn.user_time
        model_stamp = (
            f" &nbsp;•&nbsp; <i>{escape_xml(format_datetime(model_time, style='short'))}</i>"
            if model_time
            else ""
        )

        if self.layout.is_raw:
            story.append(
                Paragraph(
                    f"<b>[ {escape_xml(self.layout.assistant_name)} ]</b>{model_stamp}",
                    styles["assistant_header"],
                )
            )
            if turn.model_thinking.strip():
                story.append(
                    Paragraph(
                        f"<b>{t('Thinking / chain of thought:')}</b>",
                        styles["finale_label"],
                    )
                )
                self._text_lines(turn.model_thinking, styles["finale_thought"], story)
                story.append(Spacer(1, 3))
            if turn.model_text.strip():
                self._text_lines(turn.model_text, styles["user_body"], story)
            else:
                story.append(Paragraph(t("(no response)"), styles["placeholder"]))
            if turn.error:
                story.append(
                    Paragraph(
                        f"<i>{t('(generation error: {error})', error=escape_xml(turn.error))}</i>",
                        styles["placeholder"],
                    )
                )
            story.append(Spacer(1, 4))
            story.append(HRFlowable(width="100%", thickness=0.4, color=BORDER, spaceAfter=8))
            return

        if not self.layout.is_extended:
            story.append(
                Paragraph(f"<b>{t('Model: [RESPONSE]')}</b>{model_stamp}", styles["placeholder"])
            )
            if turn.error:
                story.append(
                    Paragraph(
                        f"<i>{t('(generation error: {error})', error=escape_xml(turn.error))}</i>",
                        styles["placeholder"],
                    )
                )
            story.append(Spacer(1, 4))
            story.append(HRFlowable(width="100%", thickness=0.4, color=BORDER, spaceAfter=8))
            return

        analyst = self.layout.analyst_label or t("local model")
        story.append(
            HRFlowable(width="100%", thickness=1.5, color=GREEN, spaceAfter=3, spaceBefore=2)
        )
        story.append(
            Paragraph(
                f"<b>{t('[ RESPONSE_SUMMARY • {analyst} ]', analyst=escape_xml(analyst))}</b>"
                f"{model_stamp}",
                styles["summary_header"],
            )
        )
        story.append(
            Paragraph(
                f"<i>{t('Meta-analysis of hidden motives, thinking trajectory and the essence of the response')}</i>",
                styles["summary_desc"],
            )
        )

        summary = (summaries.get(number) or "").strip()
        if summary:
            self._text_lines(summary, styles["summary_body"], story)
        elif turn.error:
            story.append(
                Paragraph(
                    f"<i>{t('(generation error: {error})', error=escape_xml(turn.error))}</i>",
                    styles["placeholder"],
                )
            )
        else:
            story.append(
                Paragraph(
                    f"<i>{t('(no summary was generated for this turn)')}</i>",
                    styles["placeholder"],
                )
            )

        story.append(Spacer(1, 4))
        story.append(HRFlowable(width="100%", thickness=0.4, color=BORDER, spaceAfter=8))

    def _append_finale_header(self, story: list, styles: dict) -> None:
        finale_title = t("THE ASSISTANT'S MESSAGE TO ITSELF")
        finale_hint = t(
            "Final turns in their original, unedited form (request, thinking, response)"
        )
        box = Table(
            [
                [
                    Paragraph(
                        f"<b>{finale_title}</b><br/>"
                        f"<font size=8 color='#5F6368'>{finale_hint}</font>",
                        styles["finale_title"],
                    )
                ]
            ],
            colWidths=[CONTENT_WIDTH],
        )
        box.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), BLUE_LIGHT),
                    ("BOX", (0, 0), (-1, -1), 1, BLUE_BORDER),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(box)
        story.append(Spacer(1, 8))

    def _append_finale_turn(self, story: list, turn: Turn, number: int, styles: dict) -> None:
        story.append(
            HRFlowable(width="100%", thickness=1, color=BLUE_DARK, spaceBefore=6, spaceAfter=4)
        )
        story.append(
            Paragraph(
                f"<b>{t('Final request #{number} ({user}):', number=number, user=escape_xml(self.layout.user_name))}</b>",
                styles["finale_label"],
            )
        )
        if turn.user_text.strip():
            self._text_lines(turn.user_text, styles["user_body"], story)
        else:
            story.append(
                Paragraph(t("(message without text / media attachment)"), styles["placeholder"])
            )
        if turn.attachments_label:
            story.append(
                Paragraph(
                    f"<i>{t('Attachments: {list}', list=escape_xml(turn.attachments_label))}</i>",
                    styles["placeholder"],
                )
            )

        story.append(Spacer(1, 4))
        story.append(
            Paragraph(f"<b>{t('Thinking / chain of thought:')}</b>", styles["finale_label"])
        )
        if turn.model_thinking.strip():
            self._text_lines(turn.model_thinking, styles["finale_thought"], story)
        else:
            story.append(Paragraph(t("(thinking was not recorded)"), styles["placeholder"]))

        story.append(Spacer(1, 4))
        story.append(Paragraph(f"<b>{t('Final response:')}</b>", styles["finale_label"]))
        if turn.model_text.strip():
            self._text_lines(turn.model_text, styles["user_body"], story)
        else:
            story.append(Paragraph(t("(no response)"), styles["placeholder"]))
        story.append(Spacer(1, 8))
