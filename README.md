# Local AI File Organizer

Local-first desktop file organizer. **AI proposes, user approves, Python executes.**
AI only suggests names and folders — every rename/move/undo runs through predictable Python.
Main analysis stays on your machine.

Status: **MVP complete.** CLI + desktop GUI, both LLM backends working end-to-end, OCR,
vision, GPU support, folder-merge, duplicates/versions, rules, undo, packaged installer.

**Contents:** [Quick start](#quick-start) · [Configure with `.env`](#configure-with-env) ·
[Desktop UI](#desktop-ui) · [Usage (CLI)](#usage-cli) · [OCR](#ocr) · [GPU](#gpu) ·
[Safety](#safety) · [Building a standalone app](#building-a-standalone-app) ·
[Layout](#layout)

## Quick start

```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Register the `organizer` command (optional but recommended)
pip install -e .

# 4. Create your config
copy .env.example .env

# 5. Run it
organizer gui
```

Steps 3–4 are what most people hit trouble with:

- **`organizer : command not found`** — step 3 (`pip install -e .`) was skipped, or the venv
  isn't activated. It always works without installing anything, from anywhere in the repo:
  ```powershell
  python -m app.main gui
  ```
  (used as `organizer <command>` for brevity everywhere below — swap in `python -m app.main`
  if you skipped step 3).
- **No `.env` file** — the app still runs (falls back to an offline heuristic classifier), but
  step 4 is what lets you point it at a real model. See [Configure with `.env`](#configure-with-env).

Only `python-dotenv` is strictly required in `requirements.txt`; the rest are the recommended
document/image extractors and the PySide6 GUI.

## Configure with `.env`

All config lives in a `.env` file at the project root (gitignored) — created in Quick start
step 4 (`copy .env.example .env`). The organizer needs a model to classify files. Pick **one**
backend by editing `.env`
(or via `organizer config ...`, which writes `.env` for you):

### 1. Local LLM (Ollama)

```dotenv
ORGANIZER_LLM_BACKEND=local
ORGANIZER_LOCAL_BASE_URL=http://localhost:11434
ORGANIZER_LOCAL_MODEL=qwen3:4b
ORGANIZER_LOCAL_VISION_MODEL=qwen2.5vl:3b   # only if ORGANIZER_USE_VISION=true
```
```bash
# ollama pull qwen3:4b     (Qwen3 has no 3B tag; qwen2.5:3b is a 3B alternative)
organizer llm test
```

`local` means **the Ollama protocol** (`/api/chat`), not necessarily localhost — point
`ORGANIZER_LOCAL_BASE_URL` at any reachable Ollama server, e.g. `http://10.0.0.5:11434`.

Reasoning models (qwen3, deepseek-r1) are handled: `think` is switched off and replies are
constrained to JSON, so they cannot burn the whole token budget thinking. If you still see
*"model returned empty content"*, raise `ORGANIZER_MAX_TOKENS`.

### 2. URL LLM API (any OpenAI-compatible endpoint)

Works with OpenAI, OpenRouter, Groq, LM Studio, llama.cpp `--api`, etc.

```dotenv
ORGANIZER_LLM_BACKEND=url
ORGANIZER_URL_BASE_URL=https://api.openai.com/v1
ORGANIZER_URL_MODEL=gpt-4o-mini
ORGANIZER_URL_API_KEY=sk-...        # or env:OPENAI_API_KEY to indirect
```
```bash
organizer llm test
```

`ORGANIZER_URL_API_KEY=env:VAR` reads the key from another env var. If unset, `OPENAI_API_KEY`
is used as a fallback. Set the same values from the CLI:

```bash
organizer config --backend url --url-base-url https://api.openai.com/v1 \
  --url-model gpt-4o-mini --url-api-key env:OPENAI_API_KEY
```

With `ORGANIZER_LLM_BACKEND=none` the app still runs using a **heuristic classifier**
(keyword rules) — offline, zero setup, low-confidence so nothing auto-applies. Safe by default.

## Desktop UI

```bash
organizer gui
```

Seven screens: Home → Inventory → Analysis progress → Review → Summary → Settings →
Rules and memory.

- **Home** — folder picker with an *Organize Downloads* shortcut and a recent-folders list;
  live model + GPU status; mode and OCR/vision toggles.
- **Progress** — current file, **Pause/Resume** and Cancel. Pausing happens between files, so
  a file is never left half-processed.
- **Review** — where approval happens. The Files tab is an editable table: tick rows, edit the
  suggested name or destination inline, and your edits are both applied and remembered for
  future runs. Search and filter by status or ticked state. A preview pane shows exactly what
  the app read from the selected file (extracted text, plus a thumbnail for images) and can
  open its folder. The Folder Structure tab finds similar folders (`kerja`/`Work`/`works`)
  and merges them.
- **Rules and memory** — add user rules and project/client entries without the CLI.
- Status uses symbols (`[+]` auto-ready, `[?]` needs review, `[-]` unchanged, `[!]` flagged),
  never colour alone.

Analysis runs on a background thread, so the window stays responsive. Settings are written to
`.env`, the same file the CLI reads. *List models* fetches what your Ollama server actually has.

## Usage (CLI)

```bash
organizer scan    <folder>                 # inventory: counts, types, flagged files
organizer analyze <folder> --mode quick    # build a plan (NO files changed)
organizer preview                          # show the last plan
organizer apply   --yes                    # execute only the selected [x] items
organizer undo    --yes                    # roll back the last session
organizer history [--export FILE]          # past sessions, optional JSON export
```

### Analysis tools (suggestions only, nothing is changed)

```bash
organizer folders    <folder> --tree       # merge similar folders (kerja/Work/works)
organizer folders    <folder> --apply --yes  # actually perform the merge (undoable)
organizer duplicates <folder>              # exact (SHA-256) + near duplicates
organizer versions   <folder>              # version families (proposal / -final / -v2)
```

`folders --apply` turns the merge into ordinary file moves, so it runs through the same
validator, transaction log and `organizer undo` as everything else. Subfolder structure is
preserved, emptied folders are removed deepest-first, and undo recreates them.
Add `--keep-empty` to leave the source folders behind.

### Rules and memory

```bash
# force a destination whenever the filename contains "cv"
organizer rules add --name CV --if filename_contains --value cv --dest Personal/Career
# never move anything inside a folder named "Active Projects"
organizer rules add --name Pin --if never_move --value "active projects"
organizer rules list / remove --id <id>

organizer entities add --type project --name Scanvas --folder Work/Projects/Scanvas
organizer entities list
```

Conditions: `filename_contains`, `content_contains`, `extension_is`, `folder_is`, `never_move`.

Decision priority (PRD §10.23): **user rule → safety rule → project/client memory →
learned correction → AI recommendation → default taxonomy.**

When you edit a suggested name or destination before `apply`, the change is recorded and
reused on later runs — no model retraining involved.

Modes: `quick` (top level), `deep` (recurse subfolders), `rename` (rename in place, no move).
Add `--output <dir>` to organize into a separate folder instead of in place.

### Approve changes

`analyze` writes a plan to `%LOCALAPPDATA%\LocalAIFileOrganizer\last_plan.json`. Only items
marked `auto-ready` (confidence ≥ 0.92) start selected. To approve more:

- `organizer apply --all` — also selects `needs-review` items, or
- edit the plan JSON and set `"selected": true` on the items you want, then `organizer apply`.

Nothing is ever changed until you run `apply`. Every apply is reversible with `undo`.

## OCR

OCR reads text out of screenshots and scanned documents so they can be named by content.
It is **off by default** — enable it with `ORGANIZER_USE_OCR=true` or the checkbox on the
Home screen.

```bash
organizer ocr                    # which engines are usable
organizer ocr path/to/image.png  # OCR one image and show the text
```

Engines are tried in order and all are optional:

| Engine | Notes |
| --- | --- |
| `windows` | Built into Windows 10/11. Offline, no binary, no model download. **Default on Windows** — installed by `requirements.txt`. |
| `tesseract` | Needs `pytesseract` *and* the Tesseract binary on PATH. |
| `paddle` | PaddleOCR. Heavy; install only if you want it. |

With no engine installed nothing breaks — images fall back to metadata-only classification.

## GPU

The organizer itself does no GPU maths — the GPU accelerates the **model runtime**. With the
`local` backend, Ollama offloads transformer layers to the GPU automatically; this project
makes that explicit and verifiable.

```dotenv
ORGANIZER_NUM_GPU=-1      # -1 = offload as many layers as VRAM allows (default), 0 = force CPU
ORGANIZER_KEEP_ALIVE=5m   # keep the model resident so each file doesn't reload it
```

```bash
organizer gpu        # detected devices, VRAM, and whether the model is really on the GPU
organizer llm test   # also prints model placement after loading
```

`organizer gpu` reads `nvidia-smi` for the hardware and Ollama's `/api/ps` for placement, so it
reports what actually happened rather than what was requested:

```
GPU: NVIDIA - 1 device(s), 4096 MB total VRAM
  NVIDIA GeForce RTX 3050 Laptop GPU  4096 MB  driver 546.12
ORGANIZER_NUM_GPU=-1 (offload to GPU)   keep_alive=5m
Ollama loaded models (http://localhost:11434):
  qwen3:4b                    2600 MB   100% GPU
```

Fit matters: `qwen3:4b` quantized is ≈2.6 GB, so it fits a 4 GB card fully. If a model is larger
than free VRAM, Ollama splits it and `organizer gpu` shows the split (e.g. `70% GPU / 30% CPU`).
Pick a smaller model or quantization if you want full offload. With the `url` backend the GPU is
whatever the remote endpoint uses — these settings do nothing.

**If the GPU crashes the model server.** An error like
`CUDA error: device kernel image is invalid` means Ollama's CUDA build assumes newer kernels
than your NVIDIA driver provides — nothing to do with this app. Ollama detects the card fine
and still dies when it loads a model. You do **not** have to fall back to the CPU:

```bash
setx OLLAMA_LLM_LIBRARY vulkan
```

then restart Ollama. The Vulkan backend drives the same card and works on older drivers.
Measured on an RTX 3050 Laptop (4 GB, driver 546.12) with `qwen3:4b`:

| Backend | 3 files | per classification |
| --- | --- | --- |
| CPU (`ORGANIZER_NUM_GPU=0`) | 77 s | ~25 s |
| GPU via Vulkan | **17 s** | ~2.6 s (18 tok/s) |

`organizer gpu` reads Ollama's own log and tells you when this is what is happening, along
with the fix. Updating the NVIDIA driver also restores the CUDA path.

**`setx` doesn't affect Ollama until it restarts.** `setx` only writes the registry — every
process already running (including the Ollama tray app) keeps its old environment. After
running `setx OLLAMA_LLM_LIBRARY vulkan`:

1. Right-click the Ollama icon in the system tray → **Quit Ollama** (closing the window is not
   enough, it keeps running in the tray).
2. Reopen Ollama from the Start Menu. It re-reads the registry on a fresh launch.
3. Confirm with `organizer gpu` — the loaded model should show `76%+ GPU`, not `CPU only`.

If it still shows `CPU only`, check Task Manager for a leftover `ollama.exe` /
`ollama app.exe` process and end it before reopening.

## Safety

- No overwrite — name conflicts get a numeric/date suffix.
- Destinations validated to stay inside the target scope (no path traversal).
- Illegal names / reserved Windows names sanitized.
- Identity documents never auto-apply unless confidence ≥ 0.97.
- Duplicates and version families are flagged for review, **never deleted automatically**.
- Full transaction log in SQLite (`history.db`); `undo` reverses moves and removes created dirs.

## Building a standalone app

```bash
.venv\Scripts\python.exe -m pip install pyinstaller
.venv\Scripts\python.exe packaging/build.py              # bundle -> dist/LocalAIFileOrganizer/
.venv\Scripts\python.exe packaging/build.py --installer  # + Setup.exe (needs Inno Setup)
```

Produces a one-folder bundle (~325 MB, mostly Qt) with the Windows OCR bindings included, then
smoke-tests the frozen exe before reporting success. `packaging/installer.iss` builds a
per-user installer — no admin rights, since the app only writes to the folder you pick and
`%LOCALAPPDATA%\LocalAIFileOrganizer`. Install [Inno Setup](https://jrsoftware.org/isdl.php)
for the `--installer` step.

The bundled exe is the same CLI: `LocalAIFileOrganizer.exe scan <folder>`,
`LocalAIFileOrganizer.exe gui`, and so on.

## Layout

See [docs/PRD.md](docs/PRD.md) for the full spec, [PROGRESS.md](PROGRESS.md) for build status,
and [CLAUDE.md](CLAUDE.md) for the AI-session guide (incl. the graphify knowledge graph in
`graphify-out/`). Tests: `.venv\Scripts\python.exe tests\test_smoke.py`.

```
app/
  ui/             PySide6 desktop UI (main_window, workers)
  scanner/        folder scan + file-type detection
  extractors/     pdf, docx, text, image metadata, archive, vision, ocr
  llm/            client (local + url backends), prompts, schemas, parser, fallback
  classification/ analyzer, naming, image routing, entities, duplicates,
                  versions, corrections
  rules/          user rules engine
  planner/        file plan, folder plan (merge), conflict resolver, validator
  executor/       operation executor, rollback
  database/       SQLite sessions, operations, rules, entities, corrections
  core/engine.py  scan -> extract -> analyze -> plan
  main.py         CLI
```
