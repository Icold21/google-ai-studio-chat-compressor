# Google AI Studio Chat Compressor

**Built around the Google AI Studio chat format: turn a long conversation into a tidy PDF or Markdown archive without losing the thread of the dialogue.**

Google AI Studio stores every conversation on Google Drive as a structured JSON, and that object is the input format this tool is built for. When Gemini's context window fills up, the chat has to be moved to a new session. Copying megabytes of verbose answers by hand makes no sense: in a continuous conversation, the user's requests already carry a compressed summary of the previous answers. This tool extracts that chain, optionally condenses every model response with a local LLM through [Ollama](https://ollama.com/), and produces a compact, readable archive. Chats from other platforms can be converted to the same JSON with [`template.json`](template.json) — the pipeline stays exactly the same.

![GUI](docs/screenshot-gui-light.png)

- **Fast:** the standard mode builds an archive in seconds and needs no external models.
- **Deep:** the extended mode turns every response into a four-layer meta-summary (thinking trajectory, facts, quotes, intent).
- **Lossless:** the raw mode keeps the whole dialogue verbatim — a plain readable copy of the chat.
- **Format-first, not vendor-locked:** the input is the Google AI Studio chat JSON; ChatGPT, Claude, Telegram and custom logs can be converted to it with the bundled template.
- **Two formats:** PDF for reading and uploading to Gemini, Markdown for Obsidian and knowledge bases.
- **Local:** nothing is uploaded anywhere; the extended mode only talks to `localhost`.
- **Resumable:** summaries are cached after every turn, so an interrupted run continues where it stopped.
- **Measurable:** every build reports the estimated archive size and compression ratio.
- **Bilingual:** English and Russian UI; the archive protocol labels follow the selected language.
- **Two skins:** light and dark themes.
- **Bias-aware:** the system prompt and the final self-message can be excluded — they steer a reader model far more than the dialogue itself.
- **GUI and CLI:** both are thin shells over the same pipeline.

## Contents

- [How it works](#how-it-works)
- [Any chat: the JSON template](#any-chat-the-json-template)
- [Installation](#installation)
- [Desktop app](#desktop-app)
- [Command line](#command-line)
- [Raw mode](#raw-mode)
- [Extended mode and Ollama](#extended-mode-and-ollama)
- [Archive formats](#archive-formats)
- [Standalone executable](#standalone-executable)
- [Project structure](#project-structure)
- [Privacy](#privacy)
- [Limitations](#limitations)
- [Development and tests](#development-and-tests)
- [Citation](#citation)

## How it works

1. **Get the chat file.** For AI Studio, download the JSON from Google Drive: `My Drive → Google AI Studio → <chat name>`. For any other platform, put the messages into the same object using [`template.json`](template.json).
2. **Parse.** The parser reads `chunkedPrompt.chunks`, merges text chunks with attachments by `createTime`, and builds pairs of "user message → model response". Text comes from the canonical `text` field — no rebuilding from `parts` and no "smart" deduplication, so the archive stays verbatim.
3. **Compress.**
   - *Standard mode* replaces responses with a `[RESPONSE]` placeholder. The meaning is reconstructed from the chain of requests.
   - *Extended mode* sends every pair to a local model and stores a four-item card.
   - *Raw mode* renders the whole dialogue as is: user messages, full model responses and raw `thinking`, with no summarisation or placeholders.
4. **Finale.** The last `N` turns (2 by default) go to a separate section uncut, together with raw `thinking`. This is the assistant's message to itself, an anchor for continuing the conversation. Raw mode skips this split because every turn is already included.
5. **Export.** PDF is built with ReportLab in Google's palette; Markdown uses semantic tags for Obsidian and prompting.

Token counters come from each chunk's `tokenCount`, so the statistics match the AI Studio interface. A converted chat needs `tokenCount` filled in for the statistics and the compression ratio to be meaningful.

## Any chat: the JSON template

The input format is the Google AI Studio chat object, and the tool is built around it. [`template.json`](template.json) in the repository root is a blank version of that object, with exactly the same keys Google AI Studio stores on Google Drive: `runSettings`, `systemInstruction` and `chunkedPrompt`. Every value is empty (`""`, `0`, `false`, `[]`, `{}`), and `chunks` holds one blank skeleton per standard chunk type: user message, model answer, reasoning block and attachment. Fill in the values, delete the skeletons you do not need — and the conversation is processed like a native AI Studio export. Standard, extended and raw modes, PDF/Markdown, statistics and the compression ratio all work the same way.

That means you can bring a chat from ChatGPT, Claude, Telegram, Discord, a custom app or a plain text log: convert it once into this object and use the tool as usual.

**Top level (the same keys as a real export)**

| Field | Required | Purpose |
| --- | --- | --- |
| `runSettings` | optional | generation settings; `model` is shown in the archive header |
| `systemInstruction` | optional | original system prompt as `{"parts": [{"text": "..."}]}`; an empty `{}` means there is none |
| `chunkedPrompt.chunks` | yes | ordered list of messages — the only structurally required part |
| `chunkedPrompt.pendingInputs` | optional | present in real exports, ignored by the parser; may stay empty |

**One chunk = one message or one reasoning block**

| Field | Required | Purpose |
| --- | --- | --- |
| `text` | yes, unless the chunk is an attachment | canonical message text; the archive is built from it |
| `role` | recommended | `user` or `model`; aliases such as `assistant`, `human`, `bot`, `gemini` are recognised |
| `createTime` | recommended | ISO-8601 timestamp (`2026-01-01T10:00:00.000Z`); used for the archive timeline and for merging chunk groups |
| `tokenCount` | recommended | per-message token count; feeds the statistics and the compression ratio |
| `isThought` | optional | `true` marks a reasoning block, rendered as `thinking` in raw and extended modes |
| `parts` | optional | fallback text source; supports `{"text": "...", "thought": true}` |
| `driveImage`, `driveDocument`, `driveAudio`, `driveVideo`, `driveFile` | optional | attachment markers; files are never downloaded |

**Filling the empty object**

```json
{
  "runSettings": {
    "temperature": 1.0,
    "model": "models/gemini-3.1-pro-preview",
    "topP": 0.95,
    "topK": 64,
    "maxOutputTokens": 65536
  },
  "systemInstruction": {},
  "chunkedPrompt": {
    "chunks": [
      {
        "text": "Hello!",
        "role": "user",
        "tokenCount": 3,
        "createTime": "2026-01-01T10:00:00.000Z"
      },
      {
        "text": "Hi! How can I help?",
        "role": "model",
        "tokenCount": 6,
        "createTime": "2026-01-01T10:00:02.000Z"
      }
    ],
    "pendingInputs": []
  }
}
```

**Conversion tips**

- Keep chunks in chronological order: the parser walks the list from top to bottom.
- Attachments that belong to one message must share its `createTime`; they are merged into it automatically.
- Without `tokenCount`, the archive still builds, but the token statistics and the compression ratio show `0` — fill the field with your own estimate (roughly 2.5 characters per token) if you want them.
- `role` and `createTime` can be omitted: a chunk without `role` is treated as a user message, and a missing timestamp simply leaves that message undated.
- A bare JSON array of chunks, or an object with a `messages`, `history`, `contents`, `prompts` or `chunks` array, is also accepted — useful when adapting an existing export without rewriting its top level.

`template.json` keeps the keys of a real export but has no filled messages, so the tool reports "no turns" until you fill the blanks. The test suite checks the standard key set and that the object parses as soon as values are added.

## Installation

Python 3.10+ is required.

```bash
git clone https://github.com/Icold21/google-ai-studio-chat-compressor.git
cd google-ai-studio-chat-compressor

python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux / macOS:
source .venv/bin/activate

pip install -r requirements.txt
```

For the CLI alone, `pip install reportlab` is enough; the full `requirements.txt` also brings PyQt6 and tqdm.

## Desktop app

```bash
python app.py
```

or:

```bash
python -m chat_compressor --gui
```

What the window offers:

- chat JSON selection or drag & drop, with a live stats panel (turns, tokens, period, file size);
- standard, extended and raw modes;
- Ollama settings: URL, model with a "Check" button, context, temperature, response limit;
- participant names, archive title, number of finale turns;
- PDF and/or Markdown output, output path and cache path;
- progress, log, an explicit **Cancel build** button and "open folder";
- language switch (English / Русский) and theme switch (light / dark) — both persisted.

Build parameters and the language switch are locked while a build is running; the current run uses the settings captured at the moment you press **Build archive**.

Settings are remembered between launches.

<p align="center">
  <img src="docs/screenshot-gui-dark.png" alt="Dark theme" width="820">
</p>

## Command line

```bash
# File statistics only — no build
python -m chat_compressor --stats -i chat.json

# Standard mode: PDF and Markdown
python -m chat_compressor -i chat.json -o archive.pdf --formats pdf,md \
    --user-name "Ivan" --assistant-name "Neural friend"

# Extended mode through Ollama
python -m chat_compressor -i chat.json -o archive.pdf --mode extended \
    --model qwen3.5:4b --num-ctx 8192 --num-predict 600

# Raw mode: the full dialogue verbatim, no compression
python -m chat_compressor -i chat.json -o archive.md --mode raw --formats md
```

Useful flags:

| Flag | Purpose |
| --- | --- |
| `-i, --input` | chat JSON file (required) |
| `-o, --output` | base output path; the format follows the extension |
| `--formats pdf,md` | which files to build |
| `--mode standard\|extended\|raw` | compression mode |
| `--finale N` | number of trailing turns kept uncut (`0` disables the final message) |
| `--cache PATH` | summary cache location |
| `--no-cache` | ignore the cache |
| `--no-system-instruction` | omit the original system prompt from the archive |
| `--utc` | show UTC instead of local time |
| `--lang en\|ru` | language of messages and of the archive |
| `--stats` | print file statistics only |
| `--list-models` | list models installed in Ollama |
| `--think` | let the analyst model reason before answering |

Full reference: `python -m chat_compressor --help`.

## Raw mode

Sometimes no compression is needed at all — you just want a tidy, readable copy of the conversation. Raw mode renders every turn in order:

- user messages with exact timestamps;
- the model's full responses, verbatim;
- the raw `thinking` block when it was recorded;
- the system instruction, if **Include system instruction** is on.

No Ollama, no cache, no placeholders. The finale setting is ignored because the whole dialogue is already included. This is the mode to pick for a plain PDF/Markdown export, an archive for a knowledge base, or a quick look at a chat without running a local model.

## Extended mode and Ollama

```bash
ollama pull qwen3.5:4b
ollama serve
```

Then pick the extended mode in the GUI or add `--mode extended`.

Why Qwen: compact models tend to slip into role-play when analysing an emotional dialogue and start answering the user instead of writing a report. Qwen holds the "independent analyst" instruction noticeably better. Tested options: `qwen3.5:4b` (8k context) and `qwen2.5:3b`.

Every turn becomes a card:

```text
1. Thinking trajectory: ...
2. Response summary: ...
3. Key quotes: ...
4. Model intent: ...
```

Structural headings stay in English, while the body is written in the selected language. This gives the reader model hard attention anchors and keeps the token overhead of markup low.

If a turn does not fit into the context, it is trimmed with both the head and the tail preserved. The analyst response budget is set by `--num-predict` (600 tokens by default).

The **Allow the analyst model to think** checkbox is enabled only when the selected model advertises the `thinking` capability (for example, `qwen3.5:4b`). When it is on, the response limit applies to the visible answer *after* the thinking prefix: a separate reasoning budget is reserved, so thinking does not eat the summary length.

## Archive formats

### PDF

- Google palette: blue user blocks, green analysis cards, a light-blue final section;
- a header with participants, dialogue model, period and turn count;
- continuous page numbering and a footer;
- correct Cyrillic, long-line wrapping and page breaks;
- built with ReportLab, no browser or LaTeX required.

![PDF sample](docs/screenshot-pdf-en.png)

### Markdown

- metadata in the header and semantic tags such as `[RESPONSE_SUMMARY • …]`, `[THINKING]`, `[MODEL_SELF_INSTRUCTION]`;
- an Obsidian callout with the archive structure;
- ready to be attached to a model as external context.

## Protocol bias: the system prompt and the final message

The original system instruction and the final `[MODEL_SELF_INSTRUCTION]` block are powerful steering tools — and that is exactly the risk. A reader model may follow those explicit instructions instead of the natural dynamics of the conversation, inheriting a role, tone or set of rules that the dialogue itself never established.

For many archives the neutral chain of turns works better on its own. The tool lets you exclude both:

- set **Final turns** to `0` (or use `--finale 0`) — the final self-message is not added;
- uncheck **Include system instruction** (or use `--no-system-instruction`) — the original system prompt is not printed into the PDF or Markdown.

Keep them when transferring a role, style or persona is the main goal; drop them when you want the new session to read the history without being pushed into a pre-written character.

## Standalone executable

The GUI can be packaged into a single self-contained binary: no Python, PyQt6 or other dependencies on the target machine.

```bash
pip install -e ".[build]"
python build_installer.py --exe-only
```

The result lands in `dist/`:

- Windows: `dist/ChatCompressor.exe`
- Linux / macOS: `dist/ChatCompressor`

On Windows you can also build a real installer:

```bash
winget install --id JRSoftware.InnoSetup -e
python build_installer.py
# -> dist/GoogleAIStudioChatCompressor-Setup-<version>.exe
```

The installer asks for the installation directory, copies the application, `LICENSE` and `README.md` there, creates Desktop and Start Menu shortcuts and registers an uninstaller in "Apps & features". It supports English and Russian wizard languages and installs per-user by default (no UAC), with an option to install for all users.

`build_installer.py` uses PyInstaller with [`ChatCompressor.spec`](ChatCompressor.spec) and Inno Setup with [`installer/ChatCompressor.iss`](installer/ChatCompressor.iss). The icon is generated from `chat_compressor/gui/assets/icon.svg`; `icon.ico` is committed for Windows. Expect a 50–120 MB binary depending on the platform: PyQt6 is embedded.

## Project structure

```text
google-ai-studio-chat-compressor/
├── app.py                      # GUI launcher (double-click)
├── build_installer.py          # exe + Windows installer builder
├── ChatCompressor.spec         # PyInstaller recipe
├── installer/ChatCompressor.iss  # Inno Setup script
├── pyproject.toml              # package, dependencies, entry points
├── requirements.txt
├── template.json               # blank AI Studio-format chat for any platform
├── chat_compressor/
│   ├── models.py               # domain dataclasses
│   ├── parser.py               # AI Studio JSON → turns and tokens
│   ├── cache.py                # hashed summary cache with atomic writes
│   ├── ollama.py               # stdlib Ollama client with streaming
│   ├── summarizer.py           # prompts, context budget, trimming
│   ├── pipeline.py             # parse → summarise → export
│   ├── i18n.py                 # English/Russian strings
│   ├── cli.py                  # command line
│   ├── exporters/
│   │   ├── pdf.py              # ReportLab
│   │   ├── markdown.py         # Obsidian-friendly Markdown
│   │   └── common.py
│   └── gui/
│       ├── app.py              # main window
│       ├── worker.py           # background QThread tasks
│       └── style.py            # light and dark themes
├── docs/
├── tests/
│   └── fixtures/sample_chat.json
└── .github/workflows/ci.yml
```

More about the internals: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Privacy

- The tool never uploads data anywhere.
- The extended mode only contacts the local Ollama server (`http://localhost:11434`).
- Attachments are not downloaded: the archive records only their type and count.
- `results/`, summary caches and personal PDFs are excluded from the repository by `.gitignore`.

## Limitations

- The standard mode loses unique code and formulas from model responses; use the extended mode for technical conversations.
- The raw mode keeps everything, so a long chat produces a long PDF — that is the point, but expect tens of megabytes for very large dialogues.
- The input must follow the Google AI Studio chat shape (or its documented aliases); chats from other services need a one-time conversion with `template.json`.
- Attachments are not downloaded: the JSON only carries their type and identifiers (Google Drive file ids in AI Studio exports).
- Timestamps in the JSON are UTC. By default the tool converts them to local time (`--utc` disables this).
- "Total turns" counts user messages: several chunks with attachments and the same `createTime` are merged into one message. This is why the number can be lower than the raw chunk count.
- A 500-page PDF takes a few seconds to build and memory proportional to the archive size.

## Development and tests

```bash
pip install -e ".[dev]"
pytest
```

The tests use a synthetic chat from `tests/fixtures/` — no personal data. The English demo used for the screenshots and PDF preview lives in `docs/demo_chat.json`.

## License

MIT. See [LICENSE](LICENSE).

## Citation

If you use this tool in your work or writing, please cite it:

```bibtex
@misc{google_ai_studio_chat_compressor2026,
  title  = {Google AI Studio Chat Compressor: compressing long LLM conversations into compact archives},
  author = {Ivan Kholodilo},
  year   = {2026},
  url    = {https://github.com/Icold21/google-ai-studio-chat-compressor}
}
```
