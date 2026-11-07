"""PyQt6 desktop interface."""

from __future__ import annotations

import html
import sys
from pathlib import Path

from PyQt6.QtCore import QLocale, QSettings, Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..i18n import available_languages, get_language, set_language, t
from ..models import BuildResult, LayoutOptions, OllamaConfig
from ..pipeline import BuildConfig
from .style import apply_theme, is_dark_palette
from .worker import (
    BuildThread,
    OllamaProbeThread,
    ProbeThread,
    ThinkingProbeThread,
    describe_archive,
)

APP_TITLE = "Google AI Studio Chat Compressor"
ORG = "Icold21"
APP_KEY = "GoogleAIStudioChatCompressor"


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self._settings = QSettings(ORG, APP_KEY)
        self._static: list[tuple[QWidget, str, str]] = []

        set_language(self._settings.value("language", self._default_language(), type=str))
        self._dark = self._settings.value("theme", self._default_theme(), type=str) == "dark"

        self.setWindowTitle(APP_TITLE)
        self.resize(1040, 920)
        self.setMinimumSize(880, 700)
        self.setAcceptDrops(True)
        self._apply_theme()

        self._thread: BuildThread | None = None
        self._probe: ProbeThread | None = None
        self._ollama_probe: OllamaProbeThread | None = None
        self._thinking_probe: ThinkingProbeThread | None = None
        self._think_pref = False
        self._busy = False
        self._last_result: BuildResult | None = None
        self._last_output_dir: Path | None = None
        self._auto_output = ""

        self._probe_timer = QTimer(self)
        self._probe_timer.setSingleShot(True)
        self._probe_timer.setInterval(350)
        self._probe_timer.timeout.connect(self._probe_input)

        self._thinking_timer = QTimer(self)
        self._thinking_timer.setSingleShot(True)
        self._thinking_timer.setInterval(400)
        self._thinking_timer.timeout.connect(self._probe_thinking)

        self._build_ui()
        self._restore_settings()
        self._update_mode()
        self._install_shortcuts()

    # ------------------------------------------------------------- helpers

    @staticmethod
    def _default_language() -> str:
        return "ru" if QLocale.system().name().lower().startswith("ru") else "en"

    @staticmethod
    def _default_theme() -> str:
        app = QApplication.instance()
        if app is None:
            return "light"
        return "dark" if is_dark_palette(app.palette()) else "light"

    def _apply_theme(self) -> None:
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, self._dark)

    def _label(self, key: str, *, wrap: bool = False, obj: str | None = None) -> QLabel:
        label = QLabel(t(key))
        label.setWordWrap(wrap)
        if obj:
            label.setObjectName(obj)
        self._static.append((label, key, "text"))
        return label

    def _group(self, key: str) -> QGroupBox:
        group = QGroupBox(t(key))
        self._static.append((group, key, "title"))
        return group

    def _button(self, key: str, *, primary: bool = False, danger: bool = False) -> QPushButton:
        button = QPushButton(t(key))
        if primary:
            button.setObjectName("primary")
        if danger:
            button.setObjectName("danger")
        self._static.append((button, key, "text"))
        return button

    def _check(self, key: str) -> QCheckBox:
        box = QCheckBox(t(key))
        self._static.append((box, key, "text"))
        return box

    def _radio(self, key: str) -> QRadioButton:
        radio = QRadioButton(t(key))
        self._static.append((radio, key, "text"))
        return radio

    def _placeholder(self, widget: QLineEdit, key: str) -> None:
        widget.setPlaceholderText(t(key))
        self._static.append((widget, key, "placeholder"))

    def _tooltip(self, widget: QWidget, key: str) -> None:
        widget.setToolTip(t(key))
        self._static.append((widget, key, "tooltip"))

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        central = QWidget(self)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(20, 14, 20, 12)
        outer.setSpacing(7)

        header = QHBoxLayout()
        title_block = QVBoxLayout()
        title = QLabel(APP_TITLE)
        title.setObjectName("title")
        subtitle = self._label(
            "Compresses a long conversation into a tidy PDF or Markdown archive "
            "while keeping the thread of meaning and the tone of the dialogue.",
            wrap=True,
            obj="subtitle",
        )
        title_block.addWidget(title)
        title_block.addWidget(subtitle)
        header.addLayout(title_block, 1)

        controls = QHBoxLayout()
        controls.setSpacing(6)
        controls.addWidget(self._label("Language"))
        self.language_combo = QComboBox()
        for code, name in available_languages().items():
            self.language_combo.addItem(name, code)
        self.language_combo.setCurrentIndex(
            max(self.language_combo.findData(get_language()), 0)
        )
        self.language_combo.setFixedWidth(110)
        self.language_combo.currentIndexChanged.connect(self._on_language_changed)
        controls.addWidget(self.language_combo)
        controls.addSpacing(10)
        controls.addWidget(self._label("Theme"))
        self.theme_combo = QComboBox()
        self.theme_combo.addItems([t("Light"), t("Dark")])
        self.theme_combo.setCurrentIndex(1 if self._dark else 0)
        self.theme_combo.setFixedWidth(110)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        controls.addWidget(self.theme_combo)
        header.addLayout(controls)

        outer.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(10)

        layout.addWidget(self._file_group())
        layout.addWidget(self._mode_group())
        layout.addWidget(self._archive_group())
        layout.addWidget(self._output_group())
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        outer.addSpacing(4)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        self.status = self._label("Ready", obj="status")
        outer.addWidget(self.progress)
        outer.addWidget(self.status)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        self.log.setFixedHeight(64)
        outer.addWidget(self.log)

        buttons = QHBoxLayout()
        self.open_folder_btn = self._button("Open folder")
        self.open_folder_btn.setEnabled(False)
        self.open_folder_btn.clicked.connect(self._open_folder)
        self.cancel_btn = self._button("Cancel build", danger=True)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_build)
        self._tooltip(
            self.cancel_btn,
            "Stop the current build after the current turn",
        )
        self.start_btn = self._button("Build archive", primary=True)
        self.start_btn.clicked.connect(self._start_build)
        buttons.addWidget(self.open_folder_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.start_btn)
        outer.addLayout(buttons)

        self.setCentralWidget(central)

    def _file_group(self) -> QGroupBox:
        group = self._group("1. Chat file")
        layout = QVBoxLayout(group)
        row = QHBoxLayout()
        self.input_edit = QLineEdit()
        self._placeholder(
            self.input_edit,
            "JSON from Google Drive: My Drive → Google AI Studio → <chat name>",
        )
        browse = self._button("Browse…")
        browse.clicked.connect(self._browse_input)
        self.input_browse = browse
        row.addWidget(self.input_edit, 1)
        row.addWidget(browse)
        layout.addLayout(row)

        self.info_label = self._label(
            "No file selected. You can drag a JSON file into the window.",
            wrap=True,
            obj="info",
        )
        layout.addWidget(self.info_label)
        return group

    def _mode_group(self) -> QGroupBox:
        group = self._group("2. Compression mode")
        layout = QVBoxLayout(group)

        self.radio_standard = self._radio("Standard — instant, no external models")
        self.radio_extended = self._radio("Extended — meta-summaries via local Ollama")
        self.radio_raw = self._radio("Raw — full dialogue, no compression")
        self.radio_standard.setChecked(True)
        self.mode_group = QButtonGroup(self)
        self.mode_group.addButton(self.radio_standard)
        self.mode_group.addButton(self.radio_extended)
        self.mode_group.addButton(self.radio_raw)
        layout.addWidget(self.radio_standard)
        layout.addWidget(self.radio_extended)
        layout.addWidget(self.radio_raw)

        self.mode_hint = QLabel()
        self.mode_hint.setObjectName("hint")
        self.mode_hint.setWordWrap(True)
        layout.addWidget(self.mode_hint)

        self.ollama_box = QWidget()
        self.ollama_box.setObjectName("plain")
        grid = QGridLayout(self.ollama_box)
        grid.setContentsMargins(0, 6, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)

        grid.addWidget(self._label("Ollama URL"), 0, 0)
        self.ollama_url = QLineEdit("http://localhost:11434")
        grid.addWidget(self.ollama_url, 0, 1, 1, 2)

        grid.addWidget(self._label("Model"), 0, 3)
        model_row = QHBoxLayout()
        self.ollama_model = QComboBox()
        self.ollama_model.setEditable(True)
        self.ollama_model.setMinimumWidth(130)
        self._tooltip(self.ollama_model, "The model must be pulled beforehand: ollama pull <model>")
        self.ollama_model.addItem("qwen3.5:4b")
        self.refresh_models_btn = self._button("Check")
        self.refresh_models_btn.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.refresh_models_btn.clicked.connect(self._check_ollama)
        model_row.addWidget(self.ollama_model, 1)
        model_row.addWidget(self.refresh_models_btn)
        model_widget = QWidget()
        model_widget.setObjectName("plain")
        model_widget.setLayout(model_row)
        grid.addWidget(model_widget, 0, 4, 1, 2)

        grid.addWidget(self._label("Context"), 1, 0)
        self.num_ctx = QSpinBox()
        self.num_ctx.setRange(1024, 131072)
        self.num_ctx.setSingleStep(1024)
        self.num_ctx.setValue(8192)
        grid.addWidget(self.num_ctx, 1, 1)

        grid.addWidget(self._label("Temperature"), 1, 2)
        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0.0, 2.0)
        self.temperature.setSingleStep(0.05)
        self.temperature.setDecimals(2)
        self.temperature.setValue(0.2)
        grid.addWidget(self.temperature, 1, 3)

        grid.addWidget(self._label("Response limit"), 1, 4)
        self.num_predict = QSpinBox()
        self.num_predict.setRange(64, 8192)
        self.num_predict.setSingleStep(50)
        self.num_predict.setValue(600)
        self._tooltip(
            self.num_predict,
            "Maximum number of tokens one meta-analysis card may take.",
        )
        grid.addWidget(self.num_predict, 1, 5)

        self.think_check = self._check("Allow the analyst model to think")
        self.think_check.setEnabled(False)
        self.think_check.toggled.connect(self._remember_think)
        self._tooltip(
            self.think_check,
            "Thinking is available only for models that advertise the capability. "
            "When enabled, the response limit applies after the thinking prefix.",
        )
        grid.addWidget(self.think_check, 2, 0, 1, 6)

        self.ollama_model.currentTextChanged.connect(self._schedule_thinking_probe)
        self.ollama_url.editingFinished.connect(self._schedule_thinking_probe)

        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        grid.setColumnStretch(5, 1)
        grid.setColumnMinimumWidth(0, 110)
        grid.setColumnMinimumWidth(2, 95)
        grid.setColumnMinimumWidth(4, 100)
        layout.addWidget(self.ollama_box)
        return group

    def _archive_group(self) -> QGroupBox:
        group = self._group("3. Archive settings")
        grid = QGridLayout(group)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)

        grid.addWidget(self._label("User name"), 0, 0)
        self.user_name = QLineEdit()
        self._placeholder(self.user_name, "e.g. Alex")
        grid.addWidget(self.user_name, 0, 1)

        grid.addWidget(self._label("Assistant name"), 0, 2)
        self.assistant_name = QLineEdit()
        self._placeholder(self.assistant_name, "e.g. Assistant")
        grid.addWidget(self.assistant_name, 0, 3)

        grid.addWidget(self._label("Archive title"), 1, 0)
        self.title_edit = QLineEdit()
        self._placeholder(self.title_edit, "Defaults to the chat file name")
        grid.addWidget(self.title_edit, 1, 1)

        self.finale_label = self._label("Final turns")
        grid.addWidget(self.finale_label, 1, 2)
        self.finale_spin = QSpinBox()
        self.finale_spin.setRange(0, 20)
        self.finale_spin.setValue(2)
        self._tooltip(
            self.finale_spin,
            "How many trailing turns go to the final section verbatim, including raw thinking. "
            "0 disables the final message, which can strongly bias a reader model.",
        )
        grid.addWidget(self.finale_spin, 1, 3)

        formats_row = QHBoxLayout()
        formats_row.setSpacing(10)
        formats_row.addWidget(self._label("Formats:"))
        formats_row.addSpacing(2)
        self.pdf_check = self._check("PDF")
        self.pdf_check.setChecked(True)
        self.md_check = self._check("Markdown")
        formats_row.addWidget(self.pdf_check)
        formats_row.addSpacing(4)
        formats_row.addWidget(self.md_check)
        formats_row.addStretch(1)
        self.system_check = self._check("Include system instruction")
        self.system_check.setChecked(True)
        self._tooltip(
            self.system_check,
            "The system prompt and the final self-instruction can strongly steer a reader "
            "model. Consider excluding them and relying on the natural dynamics of the archive.",
        )
        formats_row.addWidget(self.system_check)
        grid.addLayout(formats_row, 2, 0, 1, 4)

        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        grid.setColumnMinimumWidth(0, 135)
        grid.setColumnMinimumWidth(2, 125)
        return group

    def _output_group(self) -> QGroupBox:
        group = self._group("4. Output")
        grid = QGridLayout(group)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        grid.addWidget(self._label("Output file"), 0, 0)
        self.output_edit = QLineEdit()
        self._placeholder(self.output_edit, "e.g. C:\\chats\\archive.pdf")
        output_browse = self._button("Browse…")
        output_browse.clicked.connect(self._browse_output)
        self.output_browse = output_browse
        grid.addWidget(self.output_edit, 0, 1)
        grid.addWidget(output_browse, 0, 2)

        self.cache_label = self._label("Summary cache")
        grid.addWidget(self.cache_label, 1, 0)
        self.cache_edit = QLineEdit()
        self._placeholder(self.cache_edit, "Next to the result, *_summaries_cache.json")
        cache_browse = self._button("Browse…")
        cache_browse.clicked.connect(self._browse_cache)
        self.cache_browse = cache_browse
        grid.addWidget(self.cache_edit, 1, 1)
        grid.addWidget(cache_browse, 1, 2)

        self.use_cache = self._check("Use cache and resume an interrupted build")
        self.use_cache.setChecked(True)
        grid.addWidget(self.use_cache, 2, 0, 1, 3)

        grid.setColumnStretch(1, 1)
        return group

    def _install_shortcuts(self) -> None:
        shortcut = QShortcut(QKeySequence(QKeySequence.StandardKey.Open), self)
        shortcut.activated.connect(self._browse_input)
        for sequence in ("Ctrl+Return", "Ctrl+Enter"):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(self._start_build)

    # ------------------------------------------------- localization / theme

    def _retranslate(self) -> None:
        for widget, key, kind in self._static:
            text = t(key)
            if kind == "text":
                widget.setText(text)
            elif kind == "title":
                widget.setTitle(text)
            elif kind == "placeholder":
                widget.setPlaceholderText(text)
            elif kind == "tooltip":
                widget.setToolTip(text)

        theme_index = self.theme_combo.currentIndex()
        self.theme_combo.blockSignals(True)
        self.theme_combo.setItemText(0, t("Light"))
        self.theme_combo.setItemText(1, t("Dark"))
        self.theme_combo.setCurrentIndex(theme_index)
        self.theme_combo.blockSignals(False)

        if self._thread is not None and self._thread.isRunning():
            return
        self.status.setText(t("Done") if self._last_result else t("Ready"))
        if self.input_edit.text().strip():
            self._probe_input()
        else:
            self.info_label.setText(
                t("No file selected. You can drag a JSON file into the window.")
            )
        if self.radio_extended.isChecked():
            self._schedule_thinking_probe()

    def _on_language_changed(self, index: int) -> None:
        code = self.language_combo.itemData(index) or "en"
        if code == get_language():
            return
        set_language(code)
        self._settings.setValue("language", code)
        self._retranslate()
        self._update_mode()

    def _on_theme_changed(self, index: int) -> None:
        self._dark = index == 1
        self._settings.setValue("theme", "dark" if self._dark else "light")
        self._apply_theme()

    # ------------------------------------------------------------- settings

    def _restore_settings(self) -> None:
        s = self._settings
        self.input_edit.setText(s.value("input", "", type=str))
        self.output_edit.setText(s.value("output", "", type=str))
        self.cache_edit.setText(s.value("cache", "", type=str))
        self.user_name.setText(s.value("user_name", "", type=str))
        self.assistant_name.setText(s.value("assistant_name", "", type=str))
        self.title_edit.setText(s.value("title", "", type=str))
        self.finale_spin.setValue(s.value("finale", 2, type=int))
        self.ollama_url.setText(s.value("ollama_url", "http://localhost:11434", type=str))
        self.ollama_model.setCurrentText(s.value("ollama_model", "qwen3.5:4b", type=str))
        self.num_ctx.setValue(s.value("num_ctx", 8192, type=int))
        self.temperature.setValue(s.value("temperature", 0.2, type=float))
        self.num_predict.setValue(s.value("num_predict", 600, type=int))

        mode = s.value("mode", "", type=str)
        if mode not in ("standard", "extended", "raw"):
            mode = "extended" if s.value("extended", False, type=bool) else "standard"
        {
            "standard": self.radio_standard,
            "extended": self.radio_extended,
            "raw": self.radio_raw,
        }[mode].setChecked(True)
        self.pdf_check.setChecked(s.value("format_pdf", True, type=bool))
        self.md_check.setChecked(s.value("format_md", False, type=bool))
        self.system_check.setChecked(s.value("system_instruction", True, type=bool))
        self._think_pref = s.value("think", False, type=bool)
        if not self.pdf_check.isChecked() and not self.md_check.isChecked():
            self.pdf_check.setChecked(True)

        self.radio_standard.toggled.connect(self._update_mode)
        self.input_edit.textChanged.connect(self._schedule_probe)
        if self.input_edit.text().strip():
            self._schedule_probe()

    def _save_settings(self) -> None:
        s = self._settings
        s.setValue("input", self.input_edit.text())
        s.setValue("output", self.output_edit.text())
        s.setValue("cache", self.cache_edit.text())
        s.setValue("user_name", self.user_name.text())
        s.setValue("assistant_name", self.assistant_name.text())
        s.setValue("title", self.title_edit.text())
        s.setValue("finale", self.finale_spin.value())
        s.setValue("ollama_url", self.ollama_url.text())
        s.setValue("ollama_model", self.ollama_model.currentText())
        s.setValue("num_ctx", self.num_ctx.value())
        s.setValue("temperature", self.temperature.value())
        s.setValue("num_predict", self.num_predict.value())
        s.setValue("extended", self.radio_extended.isChecked())
        s.setValue(
            "mode",
            "raw"
            if self.radio_raw.isChecked()
            else "extended"
            if self.radio_extended.isChecked()
            else "standard",
        )
        s.setValue("format_pdf", self.pdf_check.isChecked())
        s.setValue("format_md", self.md_check.isChecked())
        s.setValue("system_instruction", self.system_check.isChecked())
        s.setValue("think", self._think_pref)
        s.setValue("language", get_language())
        s.setValue("theme", "dark" if self._dark else "light")
        s.sync()

    # ------------------------------------------------------------- actions

    def _browse_input(self) -> None:
        if self._busy:
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            t("Choose a chat JSON file"),
            self.input_edit.text() or str(Path.home()),
            t("Chat JSON (*.json);;All files (*.*)"),
        )
        if path:
            self.input_edit.setText(path)

    def _browse_output(self) -> None:
        if self._busy:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            t("Where to save the archive"),
            self.output_edit.text() or str(Path.home() / "archive.pdf"),
            t("PDF (*.pdf);;Markdown (*.md)"),
        )
        if not path:
            return
        self.output_edit.setText(path)
        if path.lower().endswith(".md"):
            self.md_check.setChecked(True)
        elif path.lower().endswith(".pdf"):
            self.pdf_check.setChecked(True)

    def _browse_cache(self) -> None:
        if self._busy:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            t("Summary cache file"),
            self.cache_edit.text() or str(Path.home() / "summaries_cache.json"),
            t("JSON (*.json)"),
        )
        if path:
            self.cache_edit.setText(path)

    def _schedule_probe(self) -> None:
        self._probe_timer.start()

    def _probe_input(self) -> None:
        raw = self.input_edit.text().strip()
        if not raw:
            self.info_label.setText(t("No file selected."))
            return
        path = Path(raw).expanduser()
        if not path.is_file():
            self.info_label.setText(t("File not found. Check the path."))
            return

        self.info_label.setText(t("Reading file…"))
        thread = ProbeThread(str(path))
        self._probe = thread
        thread.probed.connect(lambda archive, p=path: self._on_probed(archive, p))
        thread.failed.connect(lambda message, p=path: self._on_probe_failed(message, p))
        thread.start()

    def _on_probed(self, archive, path: Path) -> None:
        if Path(self.input_edit.text().strip()) != path:
            return
        self.info_label.setText(describe_archive(archive))
        self.title_edit.setPlaceholderText(archive.title)

        stem = path.stem
        auto_output = str(path.with_name(f"{stem}_archive.pdf"))
        current = self.output_edit.text().strip()
        if not current or current == self._auto_output:
            self.output_edit.setText(auto_output)
            self._auto_output = auto_output
        if not self.cache_edit.text().strip():
            self.cache_edit.setText(str(path.with_name(f"{stem}_summaries_cache.json")))

    def _on_probe_failed(self, message: str, path: Path) -> None:
        if Path(self.input_edit.text().strip()) != path:
            return
        self.info_label.setText(
            f"<span style='color:#C5221F'>{html.escape(message)}</span>"
        )

    def _check_ollama(self) -> None:
        if self._ollama_probe is not None and self._ollama_probe.isRunning():
            return
        self.refresh_models_btn.setEnabled(False)
        self.refresh_models_btn.setText(t("Checking…"))
        thread = OllamaProbeThread(self.ollama_url.text().strip() or "http://localhost:11434")
        self._ollama_probe = thread
        thread.resolved.connect(self._on_ollama_checked)
        thread.finished.connect(self._reset_ollama_button)
        thread.start()

    def _on_ollama_checked(self, available: bool, models: list, error: str) -> None:
        if not available:
            QMessageBox.warning(
                self,
                t("Ollama is unavailable"),
                t("{error}\n\nStart the server with `ollama serve` or choose the standard mode.", error=error),
            )
            return
        current = self.ollama_model.currentText().strip()
        self.ollama_model.clear()
        self.ollama_model.addItems(models or [current or "qwen3.5:4b"])
        if current:
            self.ollama_model.setCurrentText(current)
        if error:
            QMessageBox.warning(self, t("Ollama is unavailable"), error)
        else:
            listing = "\n".join(models) if models else t("The list is empty")
            QMessageBox.information(
                self,
                t("Ollama is online"),
                t("Available models:\n{models}", models=listing),
            )
        self._schedule_thinking_probe()

    def _reset_ollama_button(self) -> None:
        self.refresh_models_btn.setText(t("Check"))
        self.refresh_models_btn.setEnabled(not self._busy)

    def _remember_think(self, checked: bool) -> None:
        if self.think_check.isEnabled():
            self._think_pref = checked

    def _schedule_thinking_probe(self, *args) -> None:
        if self._busy:
            return
        if not self.radio_extended.isChecked():
            self.think_check.setEnabled(False)
            return
        self._thinking_timer.start()

    def _probe_thinking(self) -> None:
        if self._thinking_probe is not None and self._thinking_probe.isRunning():
            return
        model = self.ollama_model.currentText().strip()
        if not model:
            self.think_check.setEnabled(False)
            self.think_check.setChecked(False)
            return
        self.think_check.setEnabled(False)
        self.think_check.setToolTip(t("Checking thinking support…"))
        thread = ThinkingProbeThread(
            self.ollama_url.text().strip() or "http://localhost:11434", model
        )
        self._thinking_probe = thread
        thread.resolved.connect(self._on_thinking_resolved)
        thread.start()

    def _on_thinking_resolved(self, supported: bool, message: str) -> None:
        self.think_check.setEnabled(supported and not self._busy)
        if supported:
            self.think_check.setChecked(self._think_pref)
            self.think_check.setToolTip(
                t(
                    "Thinking is available only for models that advertise the capability. "
                    "When enabled, the response limit applies after the thinking prefix."
                )
            )
        else:
            self.think_check.setChecked(False)
            self.think_check.setToolTip(
                message or t("This model does not support thinking.")
            )

    def _update_mode(self) -> None:
        extended = self.radio_extended.isChecked()
        raw = self.radio_raw.isChecked()
        # The Ollama panel is hidden outside the extended mode to keep the form compact.
        self.ollama_box.setVisible(extended)
        if extended:
            self.mode_hint.setText(
                t(
                    "Every model response is condensed by a local LLM into a four-layer card. "
                    "Slow on large chats, but preserves facts and quotes."
                )
            )
        elif raw:
            self.mode_hint.setText(
                t(
                    "The whole conversation is rendered verbatim: both sides, timestamps "
                    "and raw thinking. A plain readable copy — nothing is summarised or replaced."
                )
            )
        else:
            self.mode_hint.setText(
                t(
                    "Model responses are replaced with `[RESPONSE]` placeholders; "
                    "the archive is assembled in seconds. "
                    "Best for narrative and mentoring conversations."
                )
            )
        # The finale and the summary cache only make sense with compression.
        for widget in (
            self.finale_label,
            self.finale_spin,
            self.cache_label,
            self.cache_edit,
            self.cache_browse,
            self.use_cache,
        ):
            widget.setEnabled(not raw)
        self.finale_spin.setToolTip(
            t("Not used in raw mode — the whole dialogue is included.")
            if raw
            else t(
                "How many trailing turns go to the final section verbatim, including raw thinking. "
                "0 disables the final message, which can strongly bias a reader model."
            )
        )
        if extended:
            self._schedule_thinking_probe()
        else:
            self.think_check.setEnabled(False)

    # --------------------------------------------------------------- build

    def _collect_config(self) -> BuildConfig:
        raw = self.input_edit.text().strip()
        if not raw:
            raise ValueError(t("Select a chat JSON file."))
        input_path = Path(raw).expanduser()
        if not input_path.is_file():
            raise ValueError(t("File not found: {path}", path=input_path))

        formats = []
        if self.pdf_check.isChecked():
            formats.append("pdf")
        if self.md_check.isChecked():
            formats.append("md")
        if not formats:
            raise ValueError(t("Choose at least one format: PDF or Markdown."))

        output_raw = self.output_edit.text().strip()
        if output_raw:
            output_path = Path(output_raw).expanduser()
        else:
            output_path = input_path.with_name(f"{input_path.stem}_archive.pdf")
        if output_path.suffix.lower() not in (".pdf", ".md"):
            output_path = output_path.with_suffix(".pdf")
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ValueError(t("Could not create the output folder: {error}", error=exc)) from exc
        if output_path.exists() and output_path.resolve() == input_path.resolve():
            raise ValueError(t("The output path points to the source chat file."))

        user_name = self.user_name.text().strip() or t("User")
        assistant_name = self.assistant_name.text().strip() or t("Assistant")
        title = self.title_edit.text().strip() or input_path.stem.replace("_", " ")

        mode = (
            "raw"
            if self.radio_raw.isChecked()
            else "extended"
            if self.radio_extended.isChecked()
            else "standard"
        )
        model = self.ollama_model.currentText().strip()
        if mode == "extended" and not model:
            raise ValueError(t("Specify an Ollama model for the extended mode."))

        ollama = OllamaConfig(
            url=self.ollama_url.text().strip() or "http://localhost:11434",
            model=model or "qwen3.5:4b",
            num_ctx=self.num_ctx.value(),
            temperature=self.temperature.value(),
            num_predict=self.num_predict.value(),
            think=bool(self.think_check.isEnabled() and self.think_check.isChecked()),
        )
        cache_raw = self.cache_edit.text().strip()
        cache_path = Path(cache_raw).expanduser() if cache_raw else None

        return BuildConfig(
            input_path=input_path,
            output_path=output_path,
            formats=tuple(formats),
            layout=LayoutOptions(
                user_name=user_name,
                assistant_name=assistant_name,
                title=title,
                mode=mode,
                include_system_instruction=self.system_check.isChecked(),
            ),
            ollama=ollama,
            finale_turns=self.finale_spin.value(),
            cache_path=cache_path,
            use_cache=self.use_cache.isChecked(),
            language=get_language(),
        )

    def _start_build(self) -> None:
        if self._thread is not None and self._thread.isRunning():
            return
        try:
            config = self._collect_config()
        except ValueError as exc:
            QMessageBox.warning(self, t("Check the settings"), str(exc))
            return

        self._save_settings()
        self._set_busy(True)
        self.progress.setValue(0)
        self.status.setText(t("Starting build…"))
        self.log.appendPlainText("-" * 60)
        self.log.appendPlainText(
            t("Mode: {mode} • formats: {formats}", mode=config.mode, formats=", ".join(config.formats))
        )

        thread = BuildThread(config)
        self._thread = thread
        thread.progressed.connect(self._on_progress)
        thread.logged.connect(self._on_log)
        thread.succeeded.connect(self._on_success)
        thread.failed.connect(self._on_failure)
        thread.cancelled.connect(self._on_cancelled)
        thread.finished.connect(self._on_thread_finished)
        thread.start()

    def _cancel_build(self) -> None:
        if self._thread is not None and self._thread.isRunning():
            self._thread.cancel()
            self.cancel_btn.setEnabled(False)
            self.status.setText(t("Stopping after the current turn…"))

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.start_btn.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy)
        self.open_folder_btn.setEnabled(not busy and self._last_output_dir is not None)
        for widget in self._build_controls():
            widget.setEnabled(not busy)
        if busy:
            self.refresh_models_btn.setEnabled(False)
            self.think_check.setEnabled(False)
            return
        self._update_mode()
        if self._ollama_probe is not None and self._ollama_probe.isRunning():
            self.refresh_models_btn.setEnabled(False)
        if self._thinking_probe is not None and self._thinking_probe.isRunning():
            self.think_check.setEnabled(False)

    def _build_controls(self) -> list[QWidget]:
        """Widgets that describe the current build and are frozen while it runs."""
        return [
            self.input_edit,
            self.input_browse,
            self.radio_standard,
            self.radio_extended,
            self.radio_raw,
            self.ollama_url,
            self.ollama_model,
            self.refresh_models_btn,
            self.num_ctx,
            self.temperature,
            self.num_predict,
            self.think_check,
            self.user_name,
            self.assistant_name,
            self.title_edit,
            self.finale_spin,
            self.pdf_check,
            self.md_check,
            self.system_check,
            self.output_edit,
            self.output_browse,
            self.cache_edit,
            self.cache_browse,
            self.use_cache,
            self.language_combo,
        ]

    def _on_progress(self, percent: float, message: str) -> None:
        self.progress.setValue(int(percent))
        if message:
            self.status.setText(message)

    def _on_log(self, message: str) -> None:
        self.log.appendPlainText(message)

    def _on_success(self, result: BuildResult) -> None:
        self._last_result = result
        if result.outputs:
            self._last_output_dir = result.outputs[0].parent
            self.open_folder_btn.setEnabled(True)
        self.progress.setValue(100)
        if result.archive_tokens:
            self.status.setText(
                t("Done • compression ≈{ratio:.1f}×", ratio=result.compression_ratio)
            )
        else:
            self.status.setText(t("Done"))
        files = "\n".join(str(path) for path in result.outputs)
        details = [
            t("Turns: {turns}", turns=result.archive.turn_count),
            t("Time: {seconds:.1f} s", seconds=result.duration_seconds),
        ]
        if result.archive_tokens:
            details.append(
                t(
                    "Compression: {source:,} → ≈{archive:,} tokens ({ratio:.1f}×)",
                    source=result.source_tokens,
                    archive=result.archive_tokens,
                    ratio=result.compression_ratio,
                )
            )
        if result.generated_summaries or result.cached_summaries:
            details.append(
                t(
                    "Summaries: {generated} new, {cached} cached",
                    generated=result.generated_summaries,
                    cached=result.cached_summaries,
                )
            )
        if result.failed_summaries:
            details.append(t("Failed: {failed} turns", failed=len(result.failed_summaries)))
        QMessageBox.information(
            self,
            t("Archive is ready"),
            f"{files}\n\n" + "\n".join(details),
        )

    def _on_failure(self, message: str) -> None:
        self.status.setText(t("Error"))
        QMessageBox.critical(self, t("Build failed"), message)

    def _on_cancelled(self) -> None:
        self.status.setText(t("Cancelled — finished summaries are cached"))
        self.log.appendPlainText(t("Build cancelled."))

    def _on_thread_finished(self) -> None:
        self._set_busy(False)
        self._thread = None

    def _open_folder(self) -> None:
        if self._last_output_dir is None:
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._last_output_dir)))

    # -------------------------------------------------------------- events

    def dragEnterEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._busy:
            event.ignore()
            return
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith(".json"):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._busy:
            event.ignore()
            return
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(".json"):
                self.input_edit.setText(path)
                event.acceptProposedAction()
                return
        event.ignore()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._thread is not None and self._thread.isRunning():
            answer = QMessageBox.question(
                self,
                t("Build is still running"),
                t("Stop the build and close the window?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._thread.cancel()
            self._thread.wait(5000)
        self._save_settings()
        event.accept()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setOrganizationName(ORG)

    icon_path = Path(__file__).parent / "assets" / "icon.svg"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    window = MainWindow()
    window.show()
    return app.exec()
