# PROGRESS — Local AI File Organizer

State file for AI handoff. Any model reads this first to resume work.
Rule: **update this file every time a step finishes.** Move item from
`What Right Now Do` → `What Done` and pull next from `What Should Do`.

Legend: `[ ]` todo · `[~]` in progress · `[x]` done · `[!]` blocked.

Source of truth spec: [docs/PRD.md](docs/PRD.md). Run guide: [README.md](README.md).
Knowledge graph: `graphify-out/` (run `/graphify` to rebuild).

---

## Project State

### Snapshot
- **Phase:** MVP complete, running on a real model, and packaged. Milestones 1–6 done, PRD
  functional spec (§10) implemented, CLI **and** PySide6 desktop GUI (`organizer gui`),
  PyInstaller bundle + Inno Setup installer in `packaging/`.
- **Model:** Ollama installed, `qwen3:4b` pulled and verified end-to-end (~15 s/file on CPU).
- **OCR:** Windows built-in engine active (no binary, offline). `organizer ocr` to check.
- **GPU:** RTX 3050 (4 GB) **works via Ollama's Vulkan backend** — 4.5x faster than CPU.
  Needs `OLLAMA_LLM_LIBRARY=vulkan` set for Ollama; see Blocked below.
- **GPU:** RTX 3050 Laptop (4 GB VRAM) detected. `ORGANIZER_NUM_GPU=-1` offloads to GPU;
  `organizer gpu` verifies actual placement. `qwen3:4b` (~2.6 GB) fits fully.
- **Usable now:** `scan → analyze → apply → undo` works end-to-end, tested.
- **LLM backends:** both wired + tested against a mock server —
  1. **local** (Ollama `/api/chat`) · 2. **url** (OpenAI-compatible `/v1/chat/completions`) ·
  plus `none` heuristic fallback (offline, zero setup).
- **Config:** `.env` at project root (python-dotenv, stdlib fallback). No settings.json.
- **Env:** `.venv/` + `requirements.txt` (python-dotenv required; pymupdf/python-docx/pillow etc. recommended).
- **Repo:** `app/` package (28 modules), `tests/test_smoke.py` (13 tests passing), `pyproject.toml`,
  `README.md`, `CLAUDE.md`, `.env.example`, `.gitignore`.
- **Last updated:** 2026-07-28.

### Decisions Locked (from PRD §38)
- Windows first · organize in place with preview · preserve doc language + English taxonomy.
- Auto rename OFF · auto move OFF · delete NEVER automatic · folder depth max 3.
- Low confidence → leave unchanged · SQLite history · full-session undo.
- Core principle: **AI proposes, user approves, Python executes.**

---

## What Right Now Do

### Active task
- [ ] Nothing in progress. **PRD MVP scope (§29.1) is complete**, verified against a real local
  model (qwen3:4b via Ollama) and shipped as a packaged Windows app: CLI + desktop GUI, both
  LLM backends, OCR, vision, GPU, folder merges, duplicates/versions, rules, undo, installer.

### Blocked / needs the user
- [!] **GPU works, but Ollama must be told to use Vulkan.** Run once, then restart Ollama:
  ```
  setx OLLAMA_LLM_LIBRARY vulkan
  ```
  Why: Ollama 0.32.5 correctly detects the RTX 3050 (compute 8.6, cuda_v12, driver 12.3) and
  still crashes when loading a model — `CUDA error: device kernel image is invalid` inside
  `ggml_cuda_kernel_can_use_pdl`. Its CUDA build assumes newer kernels than driver **546.12**
  provides. The bundled Vulkan runner drives the same card fine.
  Verified: 3 files in **17 s on GPU (76% of the model in VRAM) vs 77 s on CPU — 4.5x**.
  `.env` is set to `ORGANIZER_NUM_GPU=-1`; `organizer gpu` detects this exact failure and
  prints the fix. Updating the NVIDIA driver restores the CUDA path instead.
- [!] **Remote Ollama `http://10.17.252.44:11434` is unreachable from here** (connection
  refused). If that host is up, set `ORGANIZER_LOCAL_BASE_URL=http://10.17.252.44:11434` and
  `ORGANIZER_LOCAL_MODEL=llama3:latest` — the `local` backend already speaks that protocol;
  use *List models* in Settings to confirm. Untested against the real host.

### Notes for next model
- **Local default model = `qwen3:4b`** (Qwen3 has no 3B tag; `qwen2.5:3b` is a 3B alt).
  Vision default `qwen2.5vl:3b`. Change in `.env`.
- CLI is the usable surface today. GUI (PySide6) not started — engine is UI-agnostic, so a GUI
  is a thin layer over `app.core.engine.build_plan` + `app.executor`.
- Test both LLM backends against REAL servers (`ollama pull qwen3:4b`; a real OpenAI-compatible
  key). So far verified against mock servers (text + vision, both backends).
- OCR needs the Tesseract binary + `pytesseract` (uncomment in requirements). Currently a hook.
- Thresholds (`auto_ready` 0.92 / `needs_review` 0.70) live in `.env` (ORGANIZER_AUTO_READY etc.).

---

## What Should Do

### Post-MVP ideas
- [ ] Signed installer (code-signing certificate) so SmartScreen stops warning.
- [ ] Trim the 325 MB bundle further (Qt plugin pruning).
- [ ] Watch folder (PRD §8.7) and semantic search (§30 phase 4) — both out of MVP scope.

### Executor follow-ups
- [ ] Dynamic project subfolder creation with the ≥3-file minimum (PRD §10.11).
- [ ] Folder *rename* as its own op (merge covers the common case today).

### Polish / nice-to-have
- [ ] `.rar`/`.7z` entry listing (needs external tool; filename-only today).
- [ ] Photo event detection — heuristic mode falls back to the filename for the event name.
- [ ] Watch folder (PRD §8.7) — explicitly out of MVP scope (§29.2).
- [ ] Semantic search / local RAG (PRD roadmap Phase 4) — out of MVP scope.

---

## What Done

### 2026-07-29 — M5 polish, GUI polish, packaging (MVP closed)
- [x] **Vision auto-trigger tuned** (`image_routing.should_use_vision`, PRD §10.6): vision now
  fires only when cheaper signals fall short — never for camera photos, always for unknown
  images, and for screenshots only when OCR did not run or came back low-quality
  (`ocr.quality() < 0.15`). Before it fired for every screenshot.
- [x] **Photo event detection** (`image_routing.photo_event`, PRD §25): event name comes from a
  recognised entity, else the containing folder when it actually names something
  ("RIOT Jogja"), else the model title. Generic folders (DCIM, Downloads, Camera Roll) and
  date-like folders are rejected, as are filename-ish titles ("IMG 8829") — a bare month is
  better than an invented event.
- [x] **OCR engines**: Windows OCR is live; PaddleOCR/Tesseract remain optional fallbacks.
- [x] **GUI batch edit**: highlight rows, pick or type a destination, apply to all at once;
  plus Tick/Untick highlighted.
- [x] **GUI Duplicates & Versions tab**: groups the flags analysis already computed; double-click
  jumps to that file in the Files tab. Advisory only — nothing is ever auto-deleted.
- [x] **Packaging** (PRD §31): `packaging/organizer.spec` (one-folder PyInstaller build with the
  winrt OCR bindings and lazily-imported PySide6 pulled in explicitly),
  `packaging/entry.py` (the package uses relative imports, so the frozen build needs a wrapper),
  `packaging/installer.iss` (per-user Inno Setup installer, no admin), and
  `packaging/build.py` (one command; smoke-tests the frozen exe before declaring success).
  Verified: 325 MB bundle, `ocr` / `gpu` / `scan` / `analyze` and the GUI all run from the exe.

### 2026-07-29 — Real model working + GUI polish
- [x] **qwen3:4b verified end-to-end** (Ollama installed locally, model pulled). Fixing what
  the first real run exposed — none of this showed up against mock servers:
  - **Empty replies.** qwen3 is a reasoning model: the whole `num_predict` budget went into
    thinking and `content` came back empty, so every file silently fell back to the heuristic.
    Fix: send `think: false`, raise `max_tokens` to 800, and surface the cause instead of
    swallowing it. `<think>` blocks are also stripped in the parser.
  - **Prose around the JSON.** Now `format: "json"` (Ollama) / `response_format`
    (OpenAI-compatible), each with a fallback for servers that reject it.
  - **Invented destinations** (`Work/Resume`, `Legal`). `coerce()` now rebuilds any destination
    that is not inside the taxonomy, and the prompt sends the annotated tree, not a bare list.
  - **Textual confidence** ("High", "90%") parsed instead of becoming 0.0.
  - **Safety rule** (`DOC_TYPE_HOME`): an unambiguous `document_type` overrules a mismatched
    category. qwen3:4b filed a railway invoice under `Work/Contracts`; now `Finance/Invoices`.
  - **Entity memory bug**: a client's preferred folder was learned from whatever folder the
    first sighting landed in (`Work/Contracts`), then dragged every later file there. Now only
    an entity's *own* folder (`Work/Projects/Scanvas`) is remembered — PRD §10.24.
  - Result on real files: CV → `Personal/Career`, service agreement → `Work/Contracts`,
    railway invoice → `Finance/Invoices`. All at 0.95 via the LLM.
- [x] **GUI polish** (PRD §12.1, §12.4, §10.17, §10.23):
  - Home: *Organize Downloads* shortcut, recent-folders list (`app/ui/recent.py`), paste-a-path.
  - Progress: **Pause/Resume**, pausing between files so none is left half-processed.
  - Review: search box + status/ticked filters; **preview pane** showing the extracted text and
    an image thumbnail for the selected row, plus *Open containing folder*.
  - New **Rules and memory** screen: add/delete user rules and project/client entries in the UI.
  - Settings: *List models* pulls the model list from the Ollama server (works for a remote
    host); labels now say "Ollama" rather than "local" since the URL may be remote.
- [x] Clearer failure messages: a `CUDA error` from the model server now explains it is a driver
  mismatch and points at `ORGANIZER_NUM_GPU=0`.
- [x] **GPU actually enabled** (`app/core/gpu.py::backend_trouble`): traced the CUDA crash to
  `ggml_cuda_kernel_can_use_pdl` in Ollama's cuda_v12 build — the GPU was detected correctly
  all along, only the CUDA kernels were too new for driver 546.12. Ollama's bundled **Vulkan**
  runner drives the same card: **17 s vs 77 s for 3 files (4.5x)**, 76% of qwen3:4b in VRAM,
  ~18 tok/s. `organizer gpu` now reads Ollama's log, recognises this failure and prints the
  `setx OLLAMA_LLM_LIBRARY vulkan` fix instead of just blaming the driver.

### 2026-07-28 — GUI + real OCR (closes the M5 gap)
- [x] **PySide6 desktop UI** (PRD §12, §22): `app/ui/main_window.py` + `workers.py`,
  launched with `organizer gui`. Six screens — Home / Inventory / Progress / Review /
  Summary / Settings. Thin layer over `core.engine`; the UI never touches the filesystem.
  - Review = editable table (tick rows, edit name + destination inline); edits feed the
    correction learner. Folder Structure tab finds and merges similar folders.
  - Every long operation on a QThread, analysis cancellable, UI stays responsive (§19.2).
  - Accessibility: keyboard shortcuts, tooltips, status shown by symbol not colour (§22.3).
  - Settings page writes the same `.env` the CLI reads.
  - Verified headless (offscreen): scan → analyze → edit → apply → undo restores exactly;
    folder merge in the GUI handles name conflicts (`f.txt` / `f 2.txt`) with no overwrite.
- [x] **OCR actually works now** (PRD §10.4, §13.4) — this was a real M5 gap, not polish:
  the old code was a `pytesseract` stub with no engine installed, so OCR never ran.
  `app/extractors/ocr.py` now tries `windows` (WinRT, built into Windows, no binary and no
  model download) → `tesseract` → `paddle`, with grayscale + upscale preprocessing.
  - `winsdk` has no Python 3.13 wheel (it hung building from source); the split
    `winrt-Windows.*` packages do, and are what `requirements.txt` now pins.
  - Verified end-to-end: rendered screenshot → text read verbatim → routed to
    `Media/Screenshots/Errors`. PRD §34.3 acceptance met.
  - `organizer ocr [image]` reports engines / tests one image.
  - OCR text on a no-camera image now also promotes `unknown image` → `screenshot` (§10.5).
- [x] Tests: 13 passing (added OCR degrade, OCR reads real text, GUI imports).

### 2026-07-28 — Folder-merge execution + GPU
- [x] **`organizer folders --apply`** (PRD §10.13, §10.20): `folder_plan.to_move_plan()`
  converts a merge into a file-level Plan, so it reuses the existing validator, executor,
  transaction log and undo — no separate code path.
  - Subfolder structure preserved (`kerja/sub/n.txt` → `Work/sub/n.txt`).
  - Emptied folders removed deepest-first (`rmdir` op); executor re-checks emptiness at
    deletion time; never recursive-deletes.
  - Undo recreates removed folders. Verified: merge → exact original tree restored.
  - `--keep-empty` leaves source folders; `--yes` skips confirmation.
- [x] **GPU support** (PRD §19, §20.3): `ORGANIZER_NUM_GPU` (-1 offload / 0 CPU) and
  `ORGANIZER_KEEP_ALIVE` passed as Ollama `options.num_gpu` + `keep_alive`.
- [x] `app/core/gpu.py` + **`organizer gpu`**: hardware via `nvidia-smi`, real model placement
  via Ollama `/api/ps` (reports actual GPU/CPU split, not the requested one).
  `llm test` also prints placement. Verified on RTX 3050 Laptop (4 GB VRAM).
- [x] Tests: 10 passing (added folder-merge move plan + GPU-options-reach-Ollama).

### 2026-07-28 — Milestone 6 + remaining PRD functionality
- [x] **Folder similarity + merge** (`app/planner/folder_plan.py`, PRD §10.12–10.13):
  multilingual synonym table (id/en) + string similarity, empty-folder detection,
  before/after tree. `organizer folders <dir> --tree`.
  Acceptance §34.4 verified: `kerja`/`Work`/`works` → **Work**; `kuliah`/`kampus` → **Academic**.
- [x] **Duplicate detection** (`app/classification/duplicates.py`, PRD §10.14): SHA-256 exact
  (size pre-filter), near-dup via normalized filename + perceptual hash for images.
  `organizer duplicates`. Detection only — never deletes.
- [x] **Version detection** (`app/classification/versions.py`, PRD §10.15): groups
  `proposal / -final / -v2` → suggests Draft/Revision N/Final. `organizer versions`.
- [x] **User rules engine** (`app/rules/engine.py`, PRD §10.23, §15): conditions
  `filename_contains | content_contains | extension_is | folder_is | never_move`.
  `organizer rules add|list|remove`. A user rule overrides model confidence.
- [x] **Project/client memory** (`app/classification/entities.py`, PRD §10.24):
  aliases + preferred folder, auto-learned during analyze. `organizer entities add|list`.
- [x] **Learning from corrections** (`app/classification/corrections.py`, PRD §10.25):
  `apply` records name/destination edits; later runs reuse them (no fine-tuning).
  Verified end-to-end: edited dest → next analyze routed there automatically.
- [x] **Priority chain wired into engine** (PRD §10.23): user rule > safety > entity memory >
  learned correction > AI > taxonomy. Duplicates/versions downgrade auto-ready to needs-review.
- [x] **History export** `organizer history --export FILE` (PRD §10.22).
- [x] DB tables `folder_rule`, `entity_memory`, `user_correction` (PRD §16.5–16.7).
- [x] Tests: 8 passing (added folder similarity, duplicates/versions, rules priority).

### 2026-07-28 — Milestone 5: Image Support
- [x] Local default model → **`qwen3:4b`** (text) + `qwen2.5vl:3b` (vision). `.env` + defaults updated.
- [x] Vision model wired both backends: `LLMClient.vision()` (Ollama `images:[b64]` + OpenAI
  `image_url` data URI), `app/extractors/vision.py`. Round-trip verified both backends.
- [x] EXIF capture-date extraction (`image_metadata._exif`) incl. Exif-IFD DateTimeOriginal.
- [x] Photo naming `YYYY-MM-DD Event.ext` + `Media/Photos/YEAR/YYYY-MM Event/` (PRD §25).
- [x] Screenshot content subfolders Errors/Payments/Conversations/References/Uncategorized
  from OCR+vision text (`app/classification/image_routing.py`, PRD §26).
- [x] Engine integration: on-demand vision for uncertain images, image routing overrides
  generic destination. Real photo+screenshot analyzed end-to-end; +1 smoke test (5 total pass).

### 2026-07-28 — Config + env + docs
- [x] Config moved to `.env` (`app/config/settings.py`): `load_dotenv`, `LLMConfig.from_env`,
  `set_env_values` writer. `organizer config` now writes `.env`. Verified.
- [x] `.venv` created + `requirements.txt` installed (python-dotenv, pymupdf, python-docx,
  charset-normalizer, pillow, exifread, imagehash). Real PDF extraction confirmed in venv.
- [x] `.env.example` + `.gitignore` (ignores `.env`, `.venv`, `*.db`, graphify internals).
- [x] `CLAUDE.md` written (golden rules, setup, `.env` config, architecture, **graphify** usage).
- [x] `README.md` updated (venv + `.env` + requirements flow).

### 2026-07-28 — MVP build
- [x] **M1 Scanner & Inventory:** `scanner/{folder_scanner,file_detector}.py`, exclusions,
  hidden/system/symlink skip, extension grouping, empty/flagged detection, `scan` CLI.
- [x] **M2 Document Understanding:** `extractors/{pdf,docx,text,archive_inspector,image_metadata,
  dispatch}.py` (graceful degrade w/o libs), `llm/{client,prompts,schemas,parser,fallback}.py`,
  Analyzer I/O contract (PRD §33).
- [x] **Dual LLM backend (user requirement):** `llm/client.py` — local Ollama + URL OpenAI-
  compatible, stdlib urllib, `env:` key indirection, `organizer llm show|test`, `organizer config`.
  Both verified against a mock server (correct classify + thresholds).
- [x] **M3 Rename Preview & Execution:** `planner/{file_plan,conflict_resolver,validator}.py`,
  `executor/{operation_executor,rollback}.py`, `database/{models,repository}.py` (SQLite),
  `preview/apply/undo/history` CLI. No-overwrite + full undo tested (files restored, dirs removed).
- [x] **M4 Folder Organization:** `classification/{taxonomy via defaults,naming,analyzer}.py`,
  standard taxonomy, destination suggestion, folder creation, conflict handling.
- [x] Basic image classification (screenshot/photo heuristic) + OCR hook (M5 start).
- [x] `pyproject.toml` (stdlib core + optional extras), `README.md`, `tests/test_smoke.py` (4 pass).
- [x] End-to-end verified: heuristic mode (safe, low-confidence) AND both LLM backends
  (auto-ready selection, correct taxonomy routing, apply, undo).

### 2026-07-28 — Planning
- [x] graphify installed + interpreter saved to `graphify-out/.graphify_python`.
- [x] PRD captured to [docs/PRD.md](docs/PRD.md) (all 40 sections).
- [x] Knowledge graph built (`graphify-out/`: 61 nodes, 7 communities).
