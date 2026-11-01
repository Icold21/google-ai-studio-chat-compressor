"""Графический интерфейс PyQt6."""

from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtCore import QSettings, Qt, QTimer, QUrl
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

from ..models import BuildResult, LayoutOptions, OllamaConfig
from ..pipeline import BuildConfig
from .style import is_dark_palette, stylesheet
from .worker import BuildThread, OllamaProbeThread, ProbeThread, describe_archive

APP_TITLE = "Google AI Studio Chat Compressor"
ORG = "Icold21"
APP_KEY = "GoogleAIStudioChatCompressor"


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.resize(1040, 960)
        self.setMinimumSize(880, 720)
        self.setAcceptDrops(True)

        self._settings = QSettings(ORG, APP_KEY)
        self._thread: BuildThread | None = None
        self._probe: ProbeThread | None = None
        self._ollama_probe: OllamaProbeThread | None = None
        self._last_result: BuildResult | None = None
        self._last_output_dir: Path | None = None
        self._auto_output = ""

        self._probe_timer = QTimer(self)
        self._probe_timer.setSingleShot(True)
        self._probe_timer.setInterval(350)
        self._probe_timer.timeout.connect(self._probe_input)

        self._build_ui()
        self._restore_settings()
        self._update_mode()
        self._install_shortcuts()

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        central = QWidget(self)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(20, 14, 20, 12)
        outer.setSpacing(8)

        title = QLabel("Google AI Studio Chat Compressor")
        title.setObjectName("title")
        subtitle = QLabel(
            "Сжимает длинный диалог в аккуратный PDF или Markdown, "
            "сохраняя смысловую линию и характер общения."
        )
        subtitle.setObjectName("subtitle")
        subtitle.setWordWrap(True)
        outer.addWidget(title)
        outer.addWidget(subtitle)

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
        self.status = QLabel("Готов к работе")
        self.status.setObjectName("status")
        outer.addWidget(self.progress)
        outer.addWidget(self.status)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        self.log.setFixedHeight(90)
        self.log.setPlaceholderText("Здесь появится журнал сборки…")
        outer.addWidget(self.log)

        buttons = QHBoxLayout()
        self.open_folder_btn = QPushButton("Открыть папку")
        self.open_folder_btn.setEnabled(False)
        self.open_folder_btn.clicked.connect(self._open_folder)
        self.cancel_btn = QPushButton("Остановить")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_build)
        self.start_btn = QPushButton("Собрать архив")
        self.start_btn.setObjectName("primary")
        self.start_btn.clicked.connect(self._start_build)
        buttons.addWidget(self.open_folder_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.start_btn)
        outer.addLayout(buttons)

        self.setCentralWidget(central)

    def _file_group(self) -> QGroupBox:
        group = QGroupBox("1. Файл чата")
        layout = QVBoxLayout(group)
        row = QHBoxLayout()
        self.input_edit = QLineEdit()
        self.input_edit.setPlaceholderText(
            "JSON из Google Диска: Мой диск → Google AI Studio → <название чата>"
        )
        browse = QPushButton("Обзор…")
        browse.clicked.connect(self._browse_input)
        row.addWidget(self.input_edit, 1)
        row.addWidget(browse)
        layout.addLayout(row)

        self.info_label = QLabel("Файл ещё не выбран. Можно перетащить JSON прямо в окно.")
        self.info_label.setObjectName("info")
        self.info_label.setWordWrap(True)
        layout.addWidget(self.info_label)
        return group

    def _mode_group(self) -> QGroupBox:
        group = QGroupBox("2. Режим сжатия")
        layout = QVBoxLayout(group)

        self.radio_standard = QRadioButton("Стандартный — мгновенно, без сторонних моделей")
        self.radio_extended = QRadioButton("Расширенный — мета-саммари через локальную Ollama")
        self.radio_standard.setChecked(True)
        self.mode_group = QButtonGroup(self)
        self.mode_group.addButton(self.radio_standard)
        self.mode_group.addButton(self.radio_extended)
        layout.addWidget(self.radio_standard)
        layout.addWidget(self.radio_extended)

        self.mode_hint = QLabel()
        self.mode_hint.setObjectName("hint")
        self.mode_hint.setWordWrap(True)
        layout.addWidget(self.mode_hint)

        self.ollama_box = QWidget()
        grid = QGridLayout(self.ollama_box)
        grid.setContentsMargins(0, 8, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        grid.addWidget(QLabel("Адрес Ollama"), 0, 0)
        self.ollama_url = QLineEdit("http://localhost:11434")
        grid.addWidget(self.ollama_url, 0, 1, 1, 2)

        grid.addWidget(QLabel("Модель"), 0, 3)
        model_row = QHBoxLayout()
        self.ollama_model = QComboBox()
        self.ollama_model.setEditable(True)
        self.ollama_model.setMinimumWidth(130)
        self.ollama_model.setToolTip("Модель должна быть скачана заранее: ollama pull <модель>")
        self.ollama_model.addItem("qwen3.5:4b")
        self.refresh_models_btn = QPushButton("Проверить")
        self.refresh_models_btn.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.refresh_models_btn.clicked.connect(self._check_ollama)
        model_row.addWidget(self.ollama_model, 1)
        model_row.addWidget(self.refresh_models_btn)
        model_widget = QWidget()
        model_widget.setLayout(model_row)
        grid.addWidget(model_widget, 0, 4, 1, 2)

        grid.addWidget(QLabel("Контекст"), 1, 0)
        self.num_ctx = QSpinBox()
        self.num_ctx.setRange(1024, 131072)
        self.num_ctx.setSingleStep(1024)
        self.num_ctx.setValue(8192)
        grid.addWidget(self.num_ctx, 1, 1)

        grid.addWidget(QLabel("Температура"), 1, 2)
        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0.0, 2.0)
        self.temperature.setSingleStep(0.05)
        self.temperature.setDecimals(2)
        self.temperature.setValue(0.2)
        grid.addWidget(self.temperature, 1, 3)

        grid.addWidget(QLabel("Лимит ответа"), 1, 4)
        self.num_predict = QSpinBox()
        self.num_predict.setRange(64, 8192)
        self.num_predict.setSingleStep(50)
        self.num_predict.setValue(600)
        self.num_predict.setToolTip(
            "Сколько токенов максимум может занять одна карточка мета-анализа."
        )
        grid.addWidget(self.num_predict, 1, 5)

        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        grid.setColumnStretch(5, 1)
        grid.setColumnMinimumWidth(0, 110)
        grid.setColumnMinimumWidth(2, 95)
        grid.setColumnMinimumWidth(4, 100)
        layout.addWidget(self.ollama_box)
        return group

    def _archive_group(self) -> QGroupBox:
        group = QGroupBox("3. Параметры архива")
        grid = QGridLayout(group)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)

        grid.addWidget(QLabel("Имя пользователя"), 0, 0)
        self.user_name = QLineEdit()
        self.user_name.setPlaceholderText("Например, Иван")
        grid.addWidget(self.user_name, 0, 1)

        grid.addWidget(QLabel("Имя ассистента"), 0, 2)
        self.assistant_name = QLineEdit()
        self.assistant_name.setPlaceholderText("Например, Нейро-друг")
        grid.addWidget(self.assistant_name, 0, 3)

        grid.addWidget(QLabel("Заголовок архива"), 1, 0)
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("По умолчанию — имя файла чата")
        grid.addWidget(self.title_edit, 1, 1)

        grid.addWidget(QLabel("Финальных реплик"), 1, 2)
        self.finale_spin = QSpinBox()
        self.finale_spin.setRange(0, 20)
        self.finale_spin.setValue(2)
        self.finale_spin.setToolTip(
            "Сколько последних реплик вынести в финальный блок без сжатия — "
            "вместе с сырым thinking."
        )
        grid.addWidget(self.finale_spin, 1, 3)

        formats_row = QHBoxLayout()
        formats_row.addWidget(QLabel("Форматы:"))
        self.pdf_check = QCheckBox("PDF")
        self.pdf_check.setChecked(True)
        self.md_check = QCheckBox("Markdown")
        formats_row.addWidget(self.pdf_check)
        formats_row.addWidget(self.md_check)
        formats_row.addStretch(1)
        grid.addLayout(formats_row, 2, 0, 1, 4)

        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        grid.setColumnMinimumWidth(0, 135)
        grid.setColumnMinimumWidth(2, 125)
        return group

    def _output_group(self) -> QGroupBox:
        group = QGroupBox("4. Результат")
        grid = QGridLayout(group)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        grid.addWidget(QLabel("Файл вывода"), 0, 0)
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Например, C:\\chats\\archive.pdf")
        output_browse = QPushButton("Обзор…")
        output_browse.clicked.connect(self._browse_output)
        grid.addWidget(self.output_edit, 0, 1)
        grid.addWidget(output_browse, 0, 2)

        grid.addWidget(QLabel("Кэш саммари"), 1, 0)
        self.cache_edit = QLineEdit()
        self.cache_edit.setPlaceholderText("Рядом с результатом, *_summaries_cache.json")
        cache_browse = QPushButton("Обзор…")
        cache_browse.clicked.connect(self._browse_cache)
        grid.addWidget(self.cache_edit, 1, 1)
        grid.addWidget(cache_browse, 1, 2)

        self.use_cache = QCheckBox("Использовать кэш и продолжать прерванную сборку")
        self.use_cache.setChecked(True)
        grid.addWidget(self.use_cache, 2, 0, 1, 3)

        grid.setColumnStretch(1, 1)
        return group

    def _install_shortcuts(self) -> None:
        for sequence in (QKeySequence.StandardKey.Open,):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(self._browse_input)
        for sequence in ("Ctrl+Return", "Ctrl+Enter"):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(self._start_build)

    # ------------------------------------------------------------- настройки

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

        extended = s.value("extended", False, type=bool)
        (self.radio_extended if extended else self.radio_standard).setChecked(True)
        self.pdf_check.setChecked(s.value("format_pdf", True, type=bool))
        self.md_check.setChecked(s.value("format_md", False, type=bool))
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
        s.setValue("format_pdf", self.pdf_check.isChecked())
        s.setValue("format_md", self.md_check.isChecked())
        s.sync()

    # ------------------------------------------------------------- действия

    def _browse_input(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Выберите JSON-файл чата", self.input_edit.text() or str(Path.home()),
            "JSON чата (*.json);;Все файлы (*.*)",
        )
        if path:
            self.input_edit.setText(path)

    def _browse_output(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Куда сохранить архив",
            self.output_edit.text() or str(Path.home() / "archive.pdf"),
            "PDF (*.pdf);;Markdown (*.md)",
        )
        if not path:
            return
        self.output_edit.setText(path)
        if path.lower().endswith(".md"):
            self.md_check.setChecked(True)
        elif path.lower().endswith(".pdf"):
            self.pdf_check.setChecked(True)

    def _browse_cache(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Файл кэша саммари",
            self.cache_edit.text() or str(Path.home() / "summaries_cache.json"),
            "JSON (*.json)",
        )
        if path:
            self.cache_edit.setText(path)

    def _schedule_probe(self) -> None:
        self._probe_timer.start()

    def _probe_input(self) -> None:
        raw = self.input_edit.text().strip()
        if not raw:
            self.info_label.setText("Файл ещё не выбран.")
            return
        path = Path(raw).expanduser()
        if not path.is_file():
            self.info_label.setText("Файл не найден. Проверьте путь.")
            return

        self.info_label.setText("Читаю файл…")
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
        self.info_label.setText(f"<span style='color:#C5221F'>{message}</span>")

    def _check_ollama(self) -> None:
        if self._ollama_probe is not None and self._ollama_probe.isRunning():
            return
        self.refresh_models_btn.setEnabled(False)
        self.refresh_models_btn.setText("Проверяю…")
        thread = OllamaProbeThread(self.ollama_url.text().strip() or "http://localhost:11434")
        self._ollama_probe = thread
        thread.resolved.connect(self._on_ollama_checked)
        thread.finished.connect(self._reset_ollama_button)
        thread.start()

    def _on_ollama_checked(self, available: bool, models: list, error: str) -> None:
        if not available:
            QMessageBox.warning(
                self,
                "Ollama недоступна",
                f"{error}\n\nЗапустите сервер командой `ollama serve` "
                "или выберите стандартный режим.",
            )
            return
        current = self.ollama_model.currentText().strip()
        self.ollama_model.clear()
        self.ollama_model.addItems(models or [current or "qwen3.5:4b"])
        if current:
            self.ollama_model.setCurrentText(current)
        if error:
            QMessageBox.warning(self, "Ollama", error)
        else:
            QMessageBox.information(
                self,
                "Ollama на связи",
                "Доступные модели:\n" + ("\n".join(models) if models else "список пуст"),
            )

    def _reset_ollama_button(self) -> None:
        self.refresh_models_btn.setEnabled(True)
        self.refresh_models_btn.setText("Проверить")

    def _update_mode(self) -> None:
        extended = self.radio_extended.isChecked()
        # В стандартном режиме панель Ollama не нужна и только отнимает высоту.
        self.ollama_box.setVisible(extended)
        if extended:
            self.mode_hint.setText(
                "Каждый ответ модели сжимается локальной LLM до карточки из четырёх слоёв. "
                "Долго на больших чатах, зато сохраняет факты и цитаты."
            )
        else:
            self.mode_hint.setText(
                "Ответы заменяются заглушками [RESPONSE]; архив собирается за секунды. "
                "Подходит для нарративных и менторских диалогов."
            )

    # -------------------------------------------------------------- сборка

    def _collect_config(self) -> BuildConfig:
        raw = self.input_edit.text().strip()
        if not raw:
            raise ValueError("Выберите JSON-файл чата.")
        input_path = Path(raw).expanduser()
        if not input_path.is_file():
            raise ValueError(f"Файл не найден: {input_path}")

        formats = []
        if self.pdf_check.isChecked():
            formats.append("pdf")
        if self.md_check.isChecked():
            formats.append("md")
        if not formats:
            raise ValueError("Выберите хотя бы один формат: PDF или Markdown.")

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
            raise ValueError(f"Не удалось создать папку для результата: {exc}") from exc
        if output_path.exists() and output_path.resolve() == input_path.resolve():
            raise ValueError("Путь вывода совпадает с исходным файлом чата.")

        user_name = self.user_name.text().strip() or "Пользователь"
        assistant_name = self.assistant_name.text().strip() or "Ассистент"
        title = self.title_edit.text().strip() or input_path.stem.replace("_", " ")

        mode = "extended" if self.radio_extended.isChecked() else "standard"
        model = self.ollama_model.currentText().strip()
        if mode == "extended" and not model:
            raise ValueError("Укажите модель Ollama для расширенного режима.")

        ollama = OllamaConfig(
            url=self.ollama_url.text().strip() or "http://localhost:11434",
            model=model or "qwen3.5:4b",
            num_ctx=self.num_ctx.value(),
            temperature=self.temperature.value(),
            num_predict=self.num_predict.value(),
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
            ),
            ollama=ollama,
            finale_turns=self.finale_spin.value(),
            cache_path=cache_path,
            use_cache=self.use_cache.isChecked(),
        )

    def _start_build(self) -> None:
        if self._thread is not None and self._thread.isRunning():
            return
        try:
            config = self._collect_config()
        except ValueError as exc:
            QMessageBox.warning(self, "Проверьте параметры", str(exc))
            return

        self._save_settings()
        self._set_busy(True)
        self.progress.setValue(0)
        self.status.setText("Запускаю сборку…")
        self.log.appendPlainText("-" * 60)
        self.log.appendPlainText(f"Режим: {config.layout.mode} • форматы: {', '.join(config.formats)}")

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
            self.status.setText("Останавливаю после текущей реплики…")

    def _set_busy(self, busy: bool) -> None:
        self.start_btn.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy)
        self.open_folder_btn.setEnabled(not busy and self._last_output_dir is not None)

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
        self.status.setText("Готово")
        files = "\n".join(str(path) for path in result.outputs)
        details = [
            f"Реплик: {result.archive.turn_count}",
            f"Время: {result.duration_seconds:.1f} с",
        ]
        if result.generated_summaries or result.cached_summaries:
            details.append(
                f"Саммари: {result.generated_summaries} новых, "
                f"{result.cached_summaries} из кэша"
            )
        if result.failed_summaries:
            details.append(f"Не удалось: {len(result.failed_summaries)} реплик")
        QMessageBox.information(
            self,
            "Архив готов",
            f"{files}\n\n" + "\n".join(details),
        )

    def _on_failure(self, message: str) -> None:
        self.status.setText("Ошибка")
        QMessageBox.critical(self, "Не удалось собрать архив", message)

    def _on_cancelled(self) -> None:
        self.status.setText("Отменено — готовые саммари сохранены в кэш")
        self.log.appendPlainText("Сборка отменена пользователем.")

    def _on_thread_finished(self) -> None:
        self._set_busy(False)
        self._thread = None

    def _open_folder(self) -> None:
        if self._last_output_dir is None:
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._last_output_dir)))

    # ---------------------------------------------------------------- события

    def dragEnterEvent(self, event) -> None:  # noqa: N802 - API Qt
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith(".json"):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802 - API Qt
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(".json"):
                self.input_edit.setText(path)
                event.acceptProposedAction()
                return
        event.ignore()

    def closeEvent(self, event) -> None:  # noqa: N802 - API Qt
        if self._thread is not None and self._thread.isRunning():
            answer = QMessageBox.question(
                self,
                "Сборка ещё идёт",
                "Остановить сборку и закрыть окно?",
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
    app.setStyleSheet(stylesheet(is_dark_palette(app.palette())))

    icon_path = Path(__file__).parent / "assets" / "icon.svg"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    window = MainWindow()
    window.show()
    return app.exec()

