# CLAUDE.md — Local AI File Organizer

Project guide for AI coding sessions. Read this + [PROGRESS.md](PROGRESS.md) before working.

## What this is

Local-first desktop file organizer. **AI proposes, user approves, Python executes.** The LLM
only suggests a name and folder; all rename/move/undo run through predictable Python. Main
analysis stays on the machine. Full spec: [docs/PRD.md](docs/PRD.md). Status: [PROGRESS.md](PROGRESS.md).

## Golden rules (do not break)

1. The LLM never touches the filesystem. It returns JSON only. File ops live in `app/executor/`.
2. Nothing changes until `apply`. `analyze` only writes a plan. Every apply must be undoable.
3. Never overwrite. Conflicts get a suffix (`app/planner/conflict_resolver.py`).
4. Validate every plan before execution (`app/planner/validator.py`): scope, traversal,
   reserved names, path length.
5. Low confidence → leave unchanged. Identity docs never auto-apply below 0.97.
   Duplicates and version families are flagged, never auto-deleted (PRD 10.14, 10.15).
6. Core stays stdlib. Only `python-dotenv` is required. Extractors degrade gracefully when
   their optional lib is missing — keep it that way.

## Setup

```bash
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt   # Windows
# source .venv/bin/activate && pip install -r requirements.txt  # POSIX
cp .env.example .env        # then edit .env
```

## Config = `.env` only

All configuration lives in `.env` at the project root (gitignored). No settings.json.
`app/config/settings.py::Settings.load()` reads it via `python-dotenv` (stdlib fallback built in).
Keys are in `.env.example`. Edit `.env` directly, or use `organizer config ...` which writes `.env`.

GPU: `ORGANIZER_NUM_GPU=-1` (default) tells Ollama to offload as many layers as VRAM allows;
`0` forces CPU. It is passed as `options.num_gpu` in `app/llm/client.py` — if you touch that
request body, keep `num_gpu` and `keep_alive` in it. `app/core/gpu.py` reports hardware
(`nvidia-smi`) and real placement (Ollama `/api/ps`); `organizer gpu` prints both. The GPU only
affects the `local` backend — the app's own file work is pure CPU/IO.

Two LLM backends (the core requirement) — `local` means the **Ollama protocol**, not localhost;
its base URL may point at another machine:
- `ORGANIZER_LLM_BACKEND=local` → Ollama `/api/chat` (`ORGANIZER_LOCAL_*`, default `qwen3:4b`;
  vision `qwen2.5vl:3b`). Requests send `format: "json"` and `think: false` — without both,
  reasoning models like qwen3 spend the whole `num_predict` budget thinking and return empty
  content. Keep them.
- `ORGANIZER_LLM_BACKEND=url` → OpenAI-compatible `/v1/chat/completions` (`ORGANIZER_URL_*`)
- `none` → offline heuristic classifier (`app/llm/fallback.py`), low confidence, safe.

## Run

```bash
.venv\Scripts\python.exe -m app.main scan    <folder>
.venv\Scripts\python.exe -m app.main analyze <folder> --mode quick   # writes plan, no changes
.venv\Scripts\python.exe -m app.main preview
.venv\Scripts\python.exe -m app.main apply   --yes
.venv\Scripts\python.exe -m app.main undo    --yes
.venv\Scripts\python.exe -m app.main llm     test

.venv\Scripts\python.exe -m app.main gui          # desktop UI
.venv\Scripts\python.exe -m app.main gpu          # GPU + model placement
.venv\Scripts\python.exe -m app.main ocr [image]  # OCR engines / test one image

# analysis-only tools (report unless --apply)
.venv\Scripts\python.exe -m app.main folders    <folder> --tree
.venv\Scripts\python.exe -m app.main folders    <folder> --apply --yes
.venv\Scripts\python.exe -m app.main duplicates <folder>
.venv\Scripts\python.exe -m app.main versions   <folder>
# rules + memory
.venv\Scripts\python.exe -m app.main rules    list
.venv\Scripts\python.exe -m app.main entities list
```

Tests: `.venv\Scripts\python.exe tests\test_smoke.py` (or `python -m pytest -q`).

Packaging: `.venv\Scripts\python.exe packaging/build.py [--installer]`. The frozen build
enters through `packaging/entry.py` because `app/` uses relative imports, and the spec lists
`winrt.*` + `PySide6.*` as hidden imports since both are imported lazily — if you add another
lazy import of a third-party package, add it there too or the bundle will break at runtime.

## Architecture (pipeline)

```
scanner  ->  extractors  ->  classification.analyzer  ->  planner  ->  executor
(inventory)  (text/ocr)      (LLM or heuristic)          (plan+validate) (move+log+undo)
```

`app/core/engine.py::build_plan()` is the orchestrator and is UI-agnostic — a future PySide6
GUI is a thin layer over it. Plan + history persist to `%LOCALAPPDATA%/LocalAIFileOrganizer/`
(SQLite `history.db`, `last_plan.json`).

Destination decision chain inside `build_plan` (PRD 10.23) — do not reorder:

```
user rule  >  safety rule  >  project/client memory  >  learned correction  >  AI  >  taxonomy
(rules/)      (validator)     (classification/         (classification/       (llm/)  (defaults)
                               entities.py)              corrections.py)
```

`app/ui/` is that thin layer: `workers.py` runs every long operation on a QThread, `main_window.py`
holds the seven screens, `recent.py` stores the recent-folder list. The UI must never call
`shutil`/`os` directly — it edits the plan and hands it to the executor, exactly like the CLI does.

`AnalyzerOutput.coerce()` is the guard between the model and the plan: it clamps confidence
(including "High"/"90%"), forces the destination back inside the taxonomy, and applies the
`DOC_TYPE_HOME` safety rule — an unambiguous `document_type` (invoice, receipt, resume,
identity) overrules a mismatched category, because small models name the type correctly while
picking the wrong branch. Never let a raw model destination reach a plan.

OCR (`app/extractors/ocr.py`) tries `windows` (WinRT, no binary) → `tesseract` → `paddle`. Each
engine is optional and failures fall through to the next; with none installed `run()` returns
`("", "")` and images degrade to metadata-only. Keep that contract — never let OCR raise.

Advisory analyses live beside it: `classification/duplicates.py` (SHA-256 + perceptual hash) and
`classification/versions.py` (version families) only ever report. `planner/folder_plan.py`
reports too, but `to_move_plan()` converts a merge into a normal file-level `Plan` so
`folders --apply` reuses the same validator, executor and rollback — folder merges are never a
separate code path. `rmdir` items are ordered deepest-first and the executor re-checks that a
directory is empty at the moment of deletion; undo recreates them.

## graphify (knowledge graph of this repo)

This repo carries a graphify knowledge graph in `graphify-out/`. Use it to answer questions
about the codebase/spec instead of re-reading everything.

- **Query the existing graph** (fast path — `graphify-out/graph.json` already exists):
  ```
  /graphify query "how does undo work"
  ```
  Ask natural-language questions; graphify traverses the graph. Do not rebuild for a question.
- **Rebuild after big changes** (new modules, spec edits):
  ```
  /graphify --update        # re-extract only changed files
  /graphify                 # full rebuild of current dir
  ```
- **Outputs** in `graphify-out/`: `graph.html` (interactive), `GRAPH_REPORT.md` (audit +
  god nodes + suggested questions), `graph.json` (raw). Internals (`.graphify_*`, `cache/`)
  are gitignored; keep `graph.json`, `GRAPH_REPORT.md`, `graph.html` if committing.
- The graph currently covers `docs/PRD.md` + `PROGRESS.md`. After code lands, run `/graphify`
  on `app/` to fold the implementation into the graph.

## Conventions

- Match surrounding style. Stdlib-first. Optional deps behind `try/except ImportError`.
- PRD section references in docstrings (e.g. `# PRD 10.19`) — keep them accurate.
- Update [PROGRESS.md](PROGRESS.md) every time a step finishes: move items between
  `What Right Now Do` / `What Should Do` / `What Done`.
