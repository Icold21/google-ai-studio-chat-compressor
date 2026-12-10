# Google AI Studio Chat Compressor

When a Gemini chat in Google AI Studio fills its context window, the conversation is over. The window is full, new messages are rejected, and there is no button that says "continue elsewhere".

The chat itself is not lost. Google AI Studio keeps a copy on Google Drive as plain JSON, so the whole dialogue can be rebuilt in a new session. The problem is size: mine was 1.53 million tokens, and pasting that by hand makes no sense.

This is a small tool I wrote for that case. It reads the JSON, keeps my messages, and does something reasonable with the model's answers: replaces them with placeholders, condenses them into short cards using a local model, or leaves everything as it is. The result is a PDF or a Markdown file that can be attached to a new chat.

On my own archive the PDF came out at 207,201 tokens across 370 pages, about seven times smaller than the original. The new session continued the conversation mid-thought.

![The GUI](docs/screenshot-gui-light.png)

Three things it does:

- compresses a chat into an archive you can attach to a new session, in PDF or Markdown;
- optionally summarises each answer with a local model through [Ollama](https://ollama.com/), so code and facts survive;
- keeps everything on your machine. Nothing is uploaded anywhere.

## How it works

1. Download the chat JSON from Google Drive: `My Drive → Google AI Studio → <chat name>`. For chats from other services, put the messages into the same shape using [`template.json`](template.json).
2. The parser reads `chunkedPrompt.chunks`, merges text chunks with their attachments by `createTime`, and builds pairs of "my message → model answer". Text is taken from the `text` field as is, without rebuilding or deduplicating.
3. Each answer is handled according to the mode: replaced with a `[RESPONSE]` placeholder, summarised into a four-part card, or kept in full.
4. The last few turns (two by default) are moved to the end of the archive untouched, together with the raw `thinking` blocks. That is the anchor for continuing the dialogue.
5. The archive is written to PDF (ReportLab) or Markdown (semantic tags for Obsidian and for prompting).

Token counts come from each chunk's `tokenCount`, so the numbers match what AI Studio shows. If you converted a chat yourself, fill `tokenCount` in, otherwise the statistics and the compression ratio will read zero.

## The JSON template

The input is the Google AI Studio chat object. [`template.json`](template.json) is an empty one with the same keys a real export has: `runSettings`, `systemInstruction` and `chunkedPrompt`. Every value is blank, and `chunks` contains one skeleton per chunk type (my message, model answer, reasoning block, attachment). Fill in what you need, delete the rest, and the chat is processed like a native export.

That is also how chats from ChatGPT, Claude, Telegram, Discord or a plain text log get in: convert once, then use the same pipeline.

**Top level**

| Field | Required | What it is |
| --- | --- | --- |
| `runSettings` | no | generation settings; `model` ends up in the archive header |
| `systemInstruction` | no | the original system prompt as `{"parts": [{"text": "..."}]}`; `{}` means there was none |
| `chunkedPrompt.chunks` | yes | the ordered list of messages |
| `chunkedPrompt.pendingInputs` | no | present in real exports, ignored by the parser |

**One chunk is one message or one reasoning block**

| Field | Required | What it is |
| --- | --- | --- |
| `text` | yes, unless it is an attachment | the message text the archive is built from |
| `role` | recommended | `user` or `model`; `assistant`, `human`, `bot`, `gemini` also work |
| `createTime` | recommended | ISO-8601 timestamp; used for the timeline and for merging chunk groups |
| `tokenCount` | recommended | tokens in this message; feeds the statistics and the ratio |
| `isThought` | no | `true` marks a reasoning block, shown as `thinking` |
| `parts` | no | fallback text source, supports `{"text": "...", "thought": true}` |
| `driveImage`, `driveDocument`, `driveAudio`, `driveVideo`, `driveFile` | no | attachment markers; the files themselves are never downloaded |

A minimal filled example:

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

A few things that are easy to get wrong:

- keep chunks in chronological order, the parser walks the list from top to bottom;
- attachments of one message must share its `createTime`, they get merged into it;
- without `tokenCount` the archive still builds, but the statistics show zero (a rough estimate is 2.5 characters per token);
- `role` and `createTime` can be omitted, then the chunk is treated as a user message with no date;
- a bare array of chunks, or an object with a `messages`, `history`, `contents`, `prompts` or `chunks` array, is also accepted.

`template.json` has no messages, so the tool says "no turns" until you fill it. The test suite checks the key set and that the object parses once values are added.

## Installation

Python 3.10 or newer.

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

If you only need the command line, `pip install reportlab` is enough. `requirements.txt` adds PyQt6 and tqdm for the GUI and the progress bar.

## Desktop app

```bash
python app.py
```

or

```bash
python -m chat_compressor --gui
```

The window has a file picker with drag & drop and a live stats panel (turns, tokens, period, size), the three modes, Ollama settings with a **Check** button, participant names, archive title, the number of finale turns, output paths and the cache path. There is a progress bar, a log, a **Cancel build** button and a button that opens the output folder. Language (English / Russian) and theme (light / dark) switch on the fly and are remembered between launches.

Once a build starts, the parameters are locked: the run uses the settings captured at the moment you press **Build archive**.

<p align="center">
  <img src="docs/screenshot-gui-dark.png" alt="Dark theme" width="820">
</p>

## Command line

```bash
# statistics only, no build
python -m chat_compressor --stats -i chat.json

# standard mode: PDF and Markdown
python -m chat_compressor -i chat.json -o archive.pdf --formats pdf,md \
    --user-name "Ivan" --assistant-name "Neural friend"

# extended mode through Ollama
python -m chat_compressor -i chat.json -o archive.pdf --mode extended \
    --model qwen3.5:4b --num-ctx 8192 --num-predict 600

# raw mode: the whole dialogue, no compression
python -m chat_compressor -i chat.json -o archive.md --mode raw --formats md
```

| Flag | What it does |
| --- | --- |
| `-i, --input` | chat JSON file |
| `-o, --output` | base output path, the format follows the extension |
| `--formats pdf,md` | which files to build |
| `--mode standard\|extended\|raw` | compression mode |
| `--finale N` | how many trailing turns stay uncut (`0` disables the final block) |
| `--cache PATH` | where summaries are cached |
| `--no-cache` | ignore the cache |
| `--no-system-instruction` | leave the original system prompt out of the archive |
| `--utc` | print UTC instead of local time |
| `--lang en\|ru` | language of messages and of the archive |
| `--stats` | print statistics and exit |
| `--list-models` | list models installed in Ollama |
| `--think` | let the analyst model reason before answering |

Everything else: `python -m chat_compressor --help`.

## Modes

**Standard** replaces every answer with a `[RESPONSE]` placeholder. The archive keeps my messages, timestamps and the header, and builds in seconds without any model. This works because in a continuous conversation my next message already contains the reaction to the previous answer: agreement, objection, a joke, a thank you. The chain of requests carries enough signal to restore the thread. What it does not carry is code and formulas.

**Extended** sends each pair to a local model and stores a four-part card: thinking trajectory, summary, key quotes, intent. Slower (minutes on a few hundred messages), but technical details survive. Response budget is set by `--num-predict`, 600 tokens by default.

**Raw** writes everything as it was: my messages with timestamps, full answers, raw `thinking`, and the system instruction if it is enabled. No model, no cache, no placeholders. The finale setting is ignored here because the whole dialogue is already in the file.

## Extended mode and Ollama

```bash
ollama pull qwen3.5:4b
ollama serve
```

Then pick the extended mode in the GUI or add `--mode extended`.

Qwen is not a random choice. Small models tend to slip into role-play when they analyse an emotional conversation: instead of a report they start answering the user. I ran into this with `gemma3:4b` on the first tests. `qwen3.5:4b` (8k context) and `qwen2.5:3b` hold the "independent analyst" instruction much better.

Each turn becomes a card:

```text
1. Thinking trajectory: ...
2. Response summary: ...
3. Key quotes: ...
4. Model intent: ...
```

The headings stay in English while the body is written in the selected language. English service tags are shorter in tokens and give the reader model clear boundaries between protocol and content.

If a turn does not fit the context, it is trimmed from both ends. The **Allow the analyst model to think** checkbox appears only for models that advertise the `thinking` capability, such as `qwen3.5:4b`. When it is on, the response limit applies to the visible answer after the reasoning block: thinking gets its own budget and does not eat into the summary length.

## Archive formats

PDF uses Google's palette: blue blocks for my messages, green cards for analysis, a light blue final section. The header carries participants, model, period and turn count. Page numbers run through the whole document. Cyrillic, long lines and page breaks are handled, and there is no browser or LaTeX involved, just ReportLab.

![A PDF page](docs/screenshot-pdf-en.png)

Markdown uses the same structure with semantic tags (`[RESPONSE_SUMMARY • …]`, `[THINKING]`, `[MODEL_SELF_INSTRUCTION]`), plus an Obsidian callout that explains the layout. This is the version to drop into a knowledge base or attach as external context.

## The system prompt and the final message

The original system instruction and the closing `[MODEL_SELF_INSTRUCTION]` block are the strongest levers in the archive, and that is the problem. A model reading the file may follow those instructions instead of the actual conversation, inheriting a role, a tone or a set of rules the dialogue never established. Sometimes it starts "saving" the user or turns formal, because the manifest said so.

Both blocks can be removed:

- **Final turns** set to `0` (or `--finale 0`) drops the final self-message;
- **Include system instruction** off (or `--no-system-instruction`) keeps the original prompt out of the PDF and Markdown.

Keep them when transferring a persona is the whole point. Drop them when you want the new session to read the history and continue on its own; a plain chain of turns often does that better than any written manifesto.

## Standalone build

The GUI can be packed into a single binary, so the target machine needs neither Python nor PyQt6.

```bash
pip install -e ".[build]"
python build_installer.py --exe-only
```

The file lands in `dist/`: `ChatCompressor.exe` on Windows, `ChatCompressor` on Linux and macOS. Expect 50 to 120 MB, PyQt6 is heavy.

On Windows there is also a real installer:

```bash
winget install --id JRSoftware.InnoSetup -e
python build_installer.py
# -> dist/GoogleAIStudioChatCompressor-Setup-<version>.exe
```

It asks for a directory, copies the app, `LICENSE` and `README.md`, creates Desktop and Start Menu shortcuts, registers an uninstaller in "Apps & features", speaks English and Russian, and installs per-user by default (no UAC), with an option to install for everyone.

`build_installer.py` drives PyInstaller with [`ChatCompressor.spec`](ChatCompressor.spec) and Inno Setup with [`installer/ChatCompressor.iss`](installer/ChatCompressor.iss). The icon is generated from `chat_compressor/gui/assets/icon.svg`; `icon.ico` is committed for Windows.

## What is in the repo

```text
google-ai-studio-chat-compressor/
├── app.py                      # GUI launcher (double-click)
├── build_installer.py          # exe and Windows installer
├── ChatCompressor.spec         # PyInstaller recipe
├── installer/ChatCompressor.iss  # Inno Setup script
├── pyproject.toml              # package, dependencies, entry points
├── requirements.txt
├── template.json               # blank AI Studio-format chat
├── chat_compressor/
│   ├── models.py               # dataclasses
│   ├── parser.py               # JSON → turns and tokens
│   ├── cache.py                # hashed summary cache, atomic writes
│   ├── ollama.py               # stdlib client with streaming
│   ├── summarizer.py           # prompts, context budget, trimming
│   ├── pipeline.py             # parse → summarise → export
│   ├── i18n.py                 # English and Russian strings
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

How the compression numbers are calculated is described in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Privacy

Nothing leaves the machine. The extended mode talks only to `http://localhost:11434`. Attachments are not downloaded: the archive records their type and count, nothing more. `results/` and summary caches are in `.gitignore`, so personal archives do not end up in the repository.

## Limitations

- Standard mode loses unique code and formulas from answers. For technical conversations use extended mode.
- Raw mode keeps everything, so the PDF is as long as the chat. Expect tens of megabytes on very large dialogues.
- The input must be the AI Studio chat shape or its documented aliases. Other services need a one-time conversion through `template.json`.
- Attachments are not downloaded, only their identifiers are available in the JSON.
- Timestamps in the JSON are UTC and are converted to local time by default; `--utc` turns that off.
- "Total turns" counts user messages, so several chunks with attachments and the same `createTime` become one turn. That is why the number can be lower than the chunk count.
- A 500-page PDF takes a few seconds and memory proportional to the archive.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

The fixtures are synthetic, no personal data. The English demo used for the screenshots lives in `docs/demo_chat.json`.

## License

MIT. See [LICENSE](LICENSE).

## Citation

If you use the tool in your own work, a link back is enough. For anything formal:

```bibtex
@misc{google_ai_studio_chat_compressor2026,
  title  = {Google AI Studio Chat Compressor: compressing long LLM conversations into compact archives},
  author = {Ivan Kholodilo},
  year   = {2026},
  url    = {https://github.com/Icold21/google-ai-studio-chat-compressor}
}
```
