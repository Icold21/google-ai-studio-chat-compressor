"""Tiny built-in localization layer.

English strings double as translation keys; :data:`RU` maps them to Russian.
The language is global for the process because it affects both the UI and the
exported archive (PDF/Markdown protocol labels).
"""

from __future__ import annotations

LANGUAGES = {"en": "English", "ru": "Русский"}
DEFAULT_LANGUAGE = "en"

_current = DEFAULT_LANGUAGE


def available_languages() -> dict[str, str]:
    return dict(LANGUAGES)


def normalize_language(value: str | None) -> str:
    value = (value or "").strip().lower()
    return value if value in LANGUAGES else DEFAULT_LANGUAGE


def set_language(value: str | None) -> str:
    global _current
    _current = normalize_language(value)
    return _current


def get_language() -> str:
    return _current


def t(key: str, **kwargs) -> str:
    """Translate ``key`` into the active language."""
    template = RU.get(key, key) if _current == "ru" else key
    if kwargs:
        try:
            return template.format(**kwargs)
        except (KeyError, IndexError):
            return template
    return template


# ---------------------------------------------------------------------------
# Plurals
# ---------------------------------------------------------------------------

_ATTACHMENT_FORMS = {
    "image": {
        "en": ("image", "images"),
        "ru": ("изображение", "изображения", "изображений"),
    },
    "document": {
        "en": ("document", "documents"),
        "ru": ("документ", "документа", "документов"),
    },
    "audio": {
        "en": ("audio file", "audio files"),
        "ru": ("аудиофайл", "аудиофайла", "аудиофайлов"),
    },
    "video": {
        "en": ("video", "videos"),
        "ru": ("видео", "видео", "видео"),
    },
    "file": {
        "en": ("file", "files"),
        "ru": ("файл", "файла", "файлов"),
    },
}


def plural_ru(count: int, forms: tuple[str, str, str]) -> str:
    count = abs(count)
    if count % 10 == 1 and count % 100 != 11:
        return forms[0]
    if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        return forms[1]
    return forms[2]


def attachment_phrase(kind: str, count: int) -> str:
    forms = _ATTACHMENT_FORMS.get(kind, _ATTACHMENT_FORMS["file"])
    if _current == "ru":
        ru_forms = forms["ru"]
        return f"{count} {plural_ru(count, ru_forms)}"
    en_forms = forms["en"]
    return f"{count} {en_forms[0] if count == 1 else en_forms[1]}"


# ---------------------------------------------------------------------------
# Russian dictionary
# ---------------------------------------------------------------------------

RU: dict[str, str] = {
    # -- window chrome -----------------------------------------------------
    "Compresses a long conversation into a tidy PDF or Markdown archive while keeping the thread of meaning and the tone of the dialogue.": "Сжимает длинный диалог в аккуратный PDF или Markdown, сохраняя смысловую линию и характер общения.",
    "1. Chat file": "1. Файл чата",
    "2. Compression mode": "2. Режим сжатия",
    "3. Archive settings": "3. Параметры архива",
    "4. Output": "4. Результат",
    "JSON from Google Drive: My Drive → Google AI Studio → <chat name>": "JSON с Google Диска: Мой диск → Google AI Studio → <название чата>",
    "Browse…": "Обзор…",
    "No file selected. You can drag a JSON file into the window.": "Файл ещё не выбран. Можно перетащить JSON прямо в окно.",
    "No file selected.": "Файл ещё не выбран.",
    "Reading file…": "Читаю файл…",
    "File not found. Check the path.": "Файл не найден. Проверьте путь.",
    # -- mode ---------------------------------------------------------------
    "Standard — instant, no external models": "Стандартный — мгновенно, без сторонних моделей",
    "Extended — meta-summaries via local Ollama": "Расширенный — мета-саммари через локальную Ollama",
    "Raw — full dialogue, no compression": "Исходный — полный диалог без сжатия",
    "Model responses are replaced with `[RESPONSE]` placeholders; the archive is assembled in seconds. Best for narrative and mentoring conversations.": "Ответы заменяются заглушками [RESPONSE]; архив собирается за секунды. Подходит для нарративных и менторских диалогов.",
    "Every model response is condensed by a local LLM into a four-layer card. Slow on large chats, but preserves facts and quotes.": "Каждый ответ модели сжимается локальной LLM до карточки из четырёх слоёв. Долго на больших чатах, зато сохраняет факты и цитаты.",
    "The whole conversation is rendered verbatim: both sides, timestamps and raw thinking. A plain readable copy — nothing is summarised or replaced.": "Весь диалог выводится дословно: обе стороны, метки времени и сырой thinking. Просто читаемая копия — ничего не сжимается и не заменяется.",
    "Ollama URL": "Адрес Ollama",
    "Model": "Модель",
    "Check": "Проверить",
    "Checking…": "Проверяю…",
    "Context": "Контекст",
    "Temperature": "Температура",
    "Response limit": "Лимит ответа",
    "The model must be pulled beforehand: ollama pull <model>": "Модель должна быть скачана заранее: ollama pull <модель>",
    "Maximum number of tokens one meta-analysis card may take.": "Сколько токенов максимум может занять одна карточка мета-анализа.",
    "Allow the analyst model to think": "Разрешить модели-аналитику рассуждать (thinking)",
    "Thinking is available only for models that advertise the capability. When enabled, the response limit applies after the thinking prefix.": "Thinking доступен только у моделей, которые его поддерживают. Если включён, лимит ответа отсчитывается после префикса рассуждений.",
    "This model does not support thinking.": "Эта модель не поддерживает thinking.",
    "Checking thinking support…": "Проверяю поддержку thinking…",
    "Include system instruction": "Включать системную инструкцию",
    "The system prompt and the final self-instruction can strongly steer a reader model. Consider excluding them and relying on the natural dynamics of the archive.": "Системный промпт и финальное послание сильно смещают поведение модели-читателя. Попробуйте исключить их и опереться на естественную динамику архива.",
    "Model “{model}” does not support thinking. Disable it or choose a model with the thinking capability.": "Модель «{model}» не поддерживает thinking. Отключите его или выберите модель с поддержкой рассуждений.",
    # -- archive ------------------------------------------------------------
    "User name": "Имя пользователя",
    "Assistant name": "Имя ассистента",
    "Archive title": "Заголовок архива",
    "Final turns": "Финальных реплик",
    "Defaults to the chat file name": "По умолчанию — имя файла чата",
    "e.g. Alex": "Например, Иван",
    "e.g. Assistant": "Например, Нейро-друг",
    "How many trailing turns go to the final section verbatim, including raw thinking.": "Сколько последних реплик вынести в финальный блок без сжатия — вместе с сырым thinking.",
    "How many trailing turns go to the final section verbatim, including raw thinking. 0 disables the final message, which can strongly bias a reader model.": "Сколько последних реплик вынести в финальный блок без сжатия — вместе с сырым thinking. 0 отключает финальное послание, которое может сильно смещать поведение модели-читателя.",
    "Not used in raw mode — the whole dialogue is included.": "В исходном режиме не используется — в архив попадает весь диалог.",
    "Formats:": "Форматы:",
    # -- output -------------------------------------------------------------
    "Output file": "Файл вывода",
    "Summary cache": "Кэш саммари",
    "e.g. C:\\chats\\archive.pdf": "Например, C:\\chats\\archive.pdf",
    "Next to the result, *_summaries_cache.json": "Рядом с результатом, *_summaries_cache.json",
    "Use cache and resume an interrupted build": "Использовать кэш и продолжать прерванную сборку",
    # -- buttons / statuses -------------------------------------------------
    "Open folder": "Открыть папку",
    "Stop": "Остановить",
    "Cancel build": "Отменить сборку",
    "Stop the current build after the current turn": "Остановить текущую сборку после текущей реплики",
    "Build archive": "Собрать архив",
    "Ready": "Готов к работе",
    "Starting build…": "Запускаю сборку…",
    "Stopping after the current turn…": "Останавливаю после текущей реплики…",
    "Done": "Готово",
    "Done • compression ≈{ratio:.1f}×": "Готово • сжатие ≈{ratio:.1f}×",
    "Compression: {source:,} → ≈{archive:,} tokens ({ratio:.1f}×)": "Сжатие: {source:,} → ≈{archive:,} токенов ({ratio:.1f}×)",
    "Cancelled — finished summaries are cached": "Отменено — готовые саммари сохранены в кэш",
    "Error": "Ошибка",
    "Running…": "Сборка…",
    "Mode: {mode} • formats: {formats}": "Режим: {mode} · форматы: {formats}",
    "Turns: {turns}": "Реплик: {turns}",
    "Time: {seconds:.1f} s": "Время: {seconds:.1f} с",
    "Summaries: {generated} new, {cached} cached": "Саммари: {generated} новых, {cached} из кэша",
    "Failed: {failed} turns": "Не удалось: {failed} реплик",
    # -- dialogs ------------------------------------------------------------
    "Check the settings": "Проверьте параметры",
    "Ollama is unavailable": "Ollama недоступна",
    "{error}\n\nStart the server with `ollama serve` or choose the standard mode.": "{error}\n\nЗапустите сервер командой `ollama serve` или выберите стандартный режим.",
    "Ollama is online": "Ollama на связи",
    "Available models:\n{models}": "Доступные модели:\n{models}",
    "The list is empty": "Список пуст",
    "Build failed": "Не удалось собрать архив",
    "Archive is ready": "Архив готов",
    "Build is still running": "Сборка ещё идёт",
    "Stop the build and close the window?": "Остановить сборку и закрыть окно?",
    "Select a chat JSON file.": "Выберите JSON-файл чата.",
    "Choose at least one format: PDF or Markdown.": "Выберите хотя бы один формат: PDF или Markdown.",
    "Specify an Ollama model for the extended mode.": "Укажите модель Ollama для расширенного режима.",
    "File not found: {path}": "Файл не найден: {path}",
    "Could not create the output folder: {error}": "Не удалось создать папку для результата: {error}",
    "The output path points to the source chat file.": "Путь вывода совпадает с исходным файлом чата.",
    "Choose a chat JSON file": "Выберите JSON-файл чата",
    "Chat JSON (*.json);;All files (*.*)": "JSON чата (*.json);;Все файлы (*.*)",
    "Where to save the archive": "Куда сохранить архив",
    "PDF (*.pdf);;Markdown (*.md)": "PDF (*.pdf);;Markdown (*.md)",
    "Summary cache file": "Файл кэша саммари",
    "JSON (*.json)": "JSON (*.json)",
    # -- file info ----------------------------------------------------------
    "Turns:": "Реплик:",
    "Model:": "Модель:",
    "Tokens:": "Токены:",
    "input": "вход",
    "output": "выход",
    "thinking": "thinking",
    "Period:": "Период:",
    "System instruction:": "Системная инструкция:",
    "present": "есть",
    "File size:": "Размер файла:",
    # -- language / theme ---------------------------------------------------
    "Language": "Язык",
    "Theme": "Тема",
    "Light": "Светлая",
    "Dark": "Тёмная",
    # -- pipeline -----------------------------------------------------------
    "Reading chat: {path}": "Читаю чат: {path}",
    "Found {turns} turns • tokens: {total:,} (input {input:,} / output {output:,})": "Найдено реплик: {turns} • токенов: {total:,} (вход {input:,} / выход {output:,})",
    "Period: {start} — {end}": "Период: {start} — {end}",
    "File parsed": "Файл разобран",
    "All turns fell into the final block — the main part will be empty.": "Все реплики попали в финальный блок — основная часть останется пустой.",
    "Standard mode: model responses are replaced with placeholders.": "Стандартный режим: ответы модели заменяются заглушками.",
    "Raw mode: the whole dialogue is rendered verbatim.": "Исходный режим: весь диалог выводится дословно.",
    "Checking Ollama: {url}": "Проверяю Ollama: {url}",
    "Summary cache: {path} ({count} entries)": "Кэш саммари: {path} ({count} записей)",
    "Building {label}: {path}": "Собираю {label}: {path}",
    "Building {label}…": "Сборка {label}…",
    "Done in {seconds:.1f} s.": "Готово за {seconds:.1f} с.",
    "Summaries: {generated} new, {cached} cached, {failed} failed": "Саммари: новых {generated}, из кэша {cached}, ошибок {failed}",
    "Summaries are ready": "Саммари готовы",
    "Summaries {index} of {total} (cache)": "Саммари {index} из {total} (кэш)",
    "Summaries {index} of {total}…": "Саммари {index} из {total}…",
    "[{index}/{total}] Analyzing turn…": "[{index}/{total}] Анализирую реплику…",
    "[{index}/{total}] Error: {error}": "[{index}/{total}] Ошибка: {error}",
    "Parsing…": "Разбор файла…",
    "No output format selected.": "Не выбран ни один формат вывода.",
    "Unknown format: {formats}. Available: pdf, md.": "Неизвестный формат: {formats}. Доступно: pdf, md.",
    "Ollama is unavailable. Start the server (`ollama serve`) or switch to standard mode.": "Ollama недоступна. Запустите сервер (`ollama serve`) или включите стандартный режим без локальной модели.",
    "Model “{model}” was not found in Ollama. Install it with `ollama pull {model}`. Available models: {models}.": "Модель «{model}» не найдена в Ollama. Установите её командой `ollama pull {model}`. Доступные модели: {models}.",
    "{count} errors in a row — stopping. Last one: {error}": "{count} ошибок подряд — останавливаюсь. Последняя: {error}",
    "No summaries could be generated. Check the model and try again — the cache is empty, so an archive of placeholders would be meaningless.": "Ни одной выжимки получить не удалось. Проверьте модель и повторите запуск — кэш пуст, поэтому архив из заглушек был бы бессмысленным.",
    "The file contains no turns. Make sure it is a Google AI Studio JSON export.": "В файле не нашлось ни одной реплики. Проверьте, что это JSON из Google AI Studio.",
    # -- parser -------------------------------------------------------------
    "File not found: {path}": "Файл не найден: {path}",
    "This does not look like a Google AI Studio chat JSON: {message} (line {line})": "Файл не похож на JSON чата AI Studio: {message} (строка {line})",
    "The file is not UTF-8 encoded.": "Файл не в кодировке UTF-8.",
    "Could not read the file: {error}": "Не удалось прочитать файл: {error}",
    "Unknown chat file structure.": "Неизвестная структура файла чата.",
    "The file has no message list (expected chunkedPrompt.chunks).": "В файле нет списка сообщений (ожидался chunkedPrompt.chunks).",
    # -- ollama -------------------------------------------------------------
    "Ollama responded with HTTP {code}: {detail}": "Ollama ответила ошибкой {code}: {detail}",
    "No connection to Ollama at {url}. Make sure the server is running (`ollama serve`).": "Нет соединения с Ollama по адресу {url}. Проверьте, что сервер запущен (команда `ollama serve`).",
    "Ollama did not respond within {timeout:.0f} seconds.": "Ollama не ответила за {timeout:.0f} секунд.",
    "The model returned only reasoning (thinking) and an empty response. Disable thinking (it is off by default) or increase the response limit.": "Модель вернула только рассуждения (thinking) и пустой ответ. Отключите thinking (по умолчанию он выключен) или увеличьте лимит ответа.",
    "The model returned an empty response. Make sure it is installed: `ollama pull {model}`.": "Модель вернула пустой ответ. Проверьте, что она установлена: `ollama pull {model}`.",
    "Build cancelled.": "Сборка отменена.",
    "local model": "локальная модель",
    "Extended": "Расширенный",
    # -- exporters: defaults ------------------------------------------------
    "Conversation archive": "Архив общения",
    "User": "Пользователь",
    "Assistant": "Ассистент",
    # -- exporters: header --------------------------------------------------
    "Participants:": "Участники:",
    "Dialogue model:": "Модель диалога:",
    "First message:": "Первое сообщение:",
    "Analyst:": "Аналитик:",
    "Mode:": "Режим:",
    "Standard": "Стандартный",
    "Raw": "Без сжатия",
    "Thinking": "Рассуждения (thinking)",
    "Last message:": "Последнее сообщение:",
    "Total turns:": "Всего реплик:",
    "System instruction / assistant persona:": "Системная инструкция / личность ассистента:",
    # -- exporters: guide ---------------------------------------------------
    "ARCHIVE STRUCTURE:": "СТРУКТУРА АРХИВА:",
    "• Blue blocks [{user}]: original user messages with exact date and time.": "• Синие блоки [{user}]: исходные сообщения пользователя с точной датой и временем.",
    "• Green blocks [RESPONSE_SUMMARY • {analyst}]: objective meta-analysis — thinking trajectory, facts, quotes and the model's intent. Generated by a local model acting as an independent observer.": "• Зелёные блоки [RESPONSE_SUMMARY • {analyst}]: объективный мета-анализ — ход мысли (thinking), факты, цитаты и намерение модели. Сгенерировано локальной моделью в роли независимого наблюдателя.",
    "• Grey blocks [RESPONSE]: placeholders instead of the model's responses — the meaning is carried by the chain of user requests.": "• Серые блоки [RESPONSE]: заглушки вместо ответов модели — смысловой сигнал сохранён в цепочке запросов.",
    "• Green blocks [{assistant}]: the model's full responses, rendered verbatim.": "• Зелёные блоки [{assistant}]: полные ответы модели без изменений.",
    "• Thinking: the raw chain of thought, when it was recorded.": "• Thinking: сырая цепочка рассуждений, если она была записана.",
    "• Nothing is summarised or replaced — a plain readable copy of the dialogue.": "• Ничего не сжимается и не заменяется — просто читаемая копия диалога.",
    "• Final section: the last turns rendered verbatim, including raw thinking.": "• Финальный раздел: последние реплики в исходном виде, включая сырой thinking.",
    # -- exporters: turns ---------------------------------------------------
    "Message #{number}": "Сообщение #{number}",
    "(message without text / media attachment)": "(сообщение без текста / медиавложение)",
    "Attachments: {list}": "Вложения: {list}",
    "Model: [RESPONSE]": "Model: [RESPONSE]",
    "(generation error: {error})": "(ошибка генерации: {error})",
    "[ RESPONSE_SUMMARY • {analyst} ]": "[ RESPONSE_SUMMARY • {analyst} ]",
    "Meta-analysis of hidden motives, thinking trajectory and the essence of the response": "Мета-анализ скрытых мотивов, хода мысли (thinking) и сути ответа",
    "(no summary was generated for this turn)": "(саммари для этой реплики не сформировано)",
    "THE ASSISTANT'S MESSAGE TO ITSELF": "ПОСЛАНИЕ АССИСТЕНТА САМОМУ СЕБЕ",
    "Final turns in their original, unedited form (request, thinking, response)": "Финальные реплики диалога в исходном неотредактированном виде (запрос, thinking, ответ)",
    "Final request #{number} ({user}):": "Финальный запрос #{number} ({user}):",
    "Thinking / chain of thought:": "Цепочка мыслей / thinking:",
    "(thinking was not recorded)": "(ход мысли не зафиксирован)",
    "Final response:": "Итоговый ответ:",
    "(no response)": "(ответ отсутствует)",
    "Page {page} of {total}": "Страница {page} из {total}",
    "Archive of a dialogue with a language model": "Архив диалога с языковой моделью",
    # -- exporters: markdown ------------------------------------------------
    "> [!info] Archive structure": "> [!info] Структура архива",
    "> • `[{user}]` blocks — original user messages with exact timestamps.": "> • Блоки `[{user}]` — исходные сообщения пользователя с точными метками времени.",
    "> • `[RESPONSE_SUMMARY • {analyst}]` blocks — four-layer meta-analysis: thinking trajectory, response summary, key quotes, model intent.": "> • Блоки `[RESPONSE_SUMMARY • {analyst}]` — мета-анализ из четырёх слоёв: ход мысли, саммари ответа, ключевые цитаты, намерение модели.",
    "> • `[RESPONSE]` — placeholder instead of the model's verbose response. The meaning is carried by the chain of user requests.": "> • `[RESPONSE]` — заглушка вместо многословного ответа модели. Смысл несёт цепочка запросов пользователя.",
    "> • `[{assistant}]` blocks — the model's full responses, rendered verbatim.": "> • Блоки `[{assistant}]` — полные ответы модели без изменений.",
    "> • Thinking — the raw chain of thought, when it was recorded.": "> • Thinking — сырая цепочка рассуждений, если она была записана.",
    "> • Nothing is summarised or replaced — a plain readable copy of the dialogue.": "> • Ничего не сжимается и не заменяется — просто читаемая копия диалога.",
    "> • Final section — the last turns rendered verbatim, including raw thinking.": "> • Финальный раздел — последние реплики в исходном виде, включая сырой thinking.",
    "_{text}_": "_{text}_",
    "_(message without text / media attachment)_": "_(сообщение без текста / медиавложение)_",
    "_(attachments: {list})_": "_(вложения: {list})_",
    "_(generation error: {error})_": "_(ошибка генерации: {error})_",
    "_(no summary was generated for this turn)_": "_(саммари для этой реплики не сформировано)_",
    "Turn #{number} — [{time}] {user}": "Реплика #{number} — [{time}] {user}",
    "> Final turns in their original, unedited form. Thinking is preserved in full — it is the anchor for continuing the conversation.": "> Финальные реплики диалога в исходном неотредактированном виде. Ход мысли сохранён полностью — это опора для продолжения разговора.",
    "_(thinking was not recorded)_": "_(ход мысли не зафиксирован)_",
    "_(no response)_": "_(ответ отсутствует)_",
}

# Date/time templates are language-specific but not keyed by phrases.
DATE_LONG = {"en": "%d.%m.%Y at %H:%M:%S", "ru": "%d.%m.%Y в %H:%M:%S"}
DATE_SHORT = {"en": "%d.%m.%Y, %H:%M:%S", "ru": "%d.%m.%Y, %H:%M:%S"}
