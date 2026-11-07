# Architecture

The tool is a four-stage pipeline. The CLI and the GUI contain no build logic: they assemble a `BuildConfig` and call the same `ChatCompressorPipeline`.

```text
chat JSON
   │
   ▼
parser.py ──► ChatArchive (Turn[], TokenStats)
   │
   ▼
pipeline.py ──► Summarizer (extended only) ──► cache.py
   │
   ▼
exporters/pdf.py  +  exporters/markdown.py
```

## Modules

| Module | Responsibility |
| --- | --- |
| `models.py` | `Attachment`, `Turn`, `ChatArchive`, `TokenStats`, `LayoutOptions`, `OllamaConfig`, `BuildResult`. Data only. |
| `parser.py` | JSON reading, role detection, chunk merging, extraction of text, thinking, attachments and `tokenCount`. |
| `cache.py` | Summary cache v2, content hashes, atomic writes via `os.replace`. |
| `ollama.py` | `/api/tags` and `/api/generate` client on `urllib`, streaming generation and cancellation. |
| `summarizer.py` | System prompt, user prompt, token estimation, trimming to `num_ctx`. |
| `pipeline.py` | Build scenario, progress, cancellation, error handling, exporter selection. |
| `i18n.py` | English source strings, Russian dictionary, attachment plurals, date templates. |
| `exporters/pdf.py` | ReportLab: styles, header, turn blocks, finale, page numbering. |
| `exporters/markdown.py` | Text archive with semantic tags. |
| `gui/` | PyQt6: window, background `QThread` tasks, light/dark themes. |

## Design decisions

### 1. Text comes from `text`, not from `parts`

An AI Studio chunk has both `text` and `parts` (a split into semantic segments). Rebuilding the answer from `parts` with `"\n".join(...)` adds line breaks that were not there, and de-duplicating identical segments removes legitimate repetitions. The parser uses `text` as the canonical source; `parts` is only used to separate thinking from the answer in mixed chunks.

On a real archive the old approach inflated the total response length by roughly 12,000 characters.

### 2. Attachments are merged by `createTime`

Google AI Studio splits one message into several chunks: text, images, documents. They share the same `createTime` but look like separate messages to a naive parser. Without merging, the archive contains empty attachment-only turns. The rule: consecutive chunks of the same role, with the same timestamp and the same `isThought` flag are joined.

### 3. Token statistics come from `tokenCount`

Every chunk carries `tokenCount`. Summing it by role gives the same input/output numbers the AI Studio UI shows. That lets the app display the real scale of the conversation before the build.

### 4. The cache is content-addressed

Summaries are the slowest stage. The cache lives next to the result and is written after every successful turn:

```json
{
  "version": 2,
  "prompt_version": 4,
  "model": "qwen3.5:4b",
  "turns": {
    "1": {"hash": "a81845cfb86d5b2a", "summary": "1. Thinking trajectory: ..."}
  }
}
```

The hash is computed from the prompt version, language, model and the text of the pair. If the chat changes, stale summaries are not reused. Generation errors are never cached. The legacy flat format `{"1": "..."}` is still readable.

### 5. Prompt: English scaffolding, native content

The four layer headings are fixed in English (`Thinking trajectory`, `Response summary`, `Key quotes`, `Model intent`). They act as hard anchors for the analyst model and keep markup cheap. The body is written in the language selected in the app.

The format is repeated at the end of the system prompt: small models follow the instruction that sits closest to generation much more reliably.

### 6. Thinking is off by default

Recent Ollama models (for example `qwen3.5:4b`) support a reasoning mode. If it is not disabled, the whole `num_predict` budget goes into `thinking` and `response` stays empty. The client explicitly sends `think: false`; `--think` turns reasoning back on. The GUI enables the checkbox only when `/api/show` reports the `thinking` capability for the selected model.

When thinking is on, `num_predict` applies to the visible answer after the thinking prefix. The client requests an extra reasoning budget (`thinking_budget`, 2048 tokens by default), streams the response and stops once the answer itself reaches `num_predict`; the summarizer reserves that extra budget when it computes the prompt size.

### 7. Cancellation and progress

Generation is read as a stream of NDJSON lines. A `threading.Event` is checked between lines, so the "Stop" button reacts almost immediately instead of waiting for the model to finish a paragraph. The GUI receives progress through Qt signals from a worker thread.

### 8. PDF robustness

- A Cyrillic-capable font is looked up among system fonts (Segoe UI, Arial, DejaVu, Liberation, Noto).
- All user text is escaped before it reaches `Paragraph`.
- A long system instruction is split across table rows so it can never trigger `LayoutError` on one unbreakable cell.
- Page numbering is implemented with a deferred `NumberedCanvas`.

### 9. Localization and themes

`i18n.py` uses English strings as keys and keeps a Russian dictionary. The language is global for the process because it affects both the UI and the archive protocol labels. `set_language()` is called at startup and whenever the selector changes; the build pipeline also receives the language in `BuildConfig` so a library user gets deterministic output.

The GUI keeps a registry of translatable widgets and re-applies texts on language change. Themes are applied at the application level: a QPalette (for popups) plus a stylesheet generated from the palette dictionary. Checkbox indicators use two SVG assets so the check mark stays readable on both backgrounds.

### 10. Protocol bias is explicit

The system instruction and the final `[MODEL_SELF_INSTRUCTION]` block are not neutral: they can override the tone and role that the dialogue has built. Both are therefore optional. `LayoutOptions.include_system_instruction` drops the system prompt from the PDF and Markdown output, and `finale_turns = 0` removes the final message. The GUI exposes both controls and the README explains when to use them.

### 11. Raw mode bypasses the compression stages

`LayoutOptions.is_raw` is a third mode next to standard and extended. The pipeline keeps every turn in the main list, skips the finale split and never calls the summarizer or the cache. The exporters receive the same `(archive, main_turns, finale_turns, summaries)` contract, so raw mode is just another branch in the turn renderer: user text, full model response and raw thinking, with no placeholders. That keeps the CLI, the GUI and both exporters on a single code path.

### 12. The compression ratio is estimated from the Markdown representation

After the summaries are ready, the pipeline renders the Markdown text in memory and estimates its token count with the same `2.5 chars/token` heuristic used for context budgeting. This includes metadata, protocol labels, system instruction, placeholders or summaries, and the finale. The ratio is `source_tokens / archive_tokens`, where `source_tokens` comes from the exact `tokenCount` values in the AI Studio JSON. Rendering Markdown even when only PDF is requested keeps the metric format-independent; the prefix `≈` in the UI signals that the archive side is an estimate, not a tokenizer measurement. Raw mode is the exception: the content is preserved, so the ratio is `1.0` by definition and the protocol formatting is not counted as compression.

## Extension points

- **New export format:** add a class with an `export(...)` method and wire it into `pipeline.run`.
- **Another local model:** just pass `--model`; the Ollama protocol is the same.
- **Another chat source:** replace `parser.load_chat` while keeping the `ChatArchive` contract.
- **Custom prompt:** edit `SYSTEM_PROMPT_TEMPLATE` and bump `PROMPT_VERSION` so the cache is invalidated.
- **Another UI language:** add a dictionary to `i18n.py` and one entry to `LANGUAGES`.
