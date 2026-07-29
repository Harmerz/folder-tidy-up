"""CLI for Local AI File Organizer. AI proposes, user approves, Python executes.

Commands:
  organizer scan <folder>                 inventory only
  organizer analyze <folder> [--mode ..]  build plan -> saved plan.json (no changes)
  organizer preview                        show last plan table
  organizer apply [--all] [--yes]          execute selected items from last plan
  organizer undo                           roll back the last session
  organizer history                        list past sessions
  organizer llm show|test                  inspect / ping the LLM backend
  organizer config ...                     set LLM backend + options
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config.settings import Settings, app_data_dir, set_env_values
from .core import engine
from .database import repository as repo
from .executor import operation_executor, rollback
from .llm.client import LLMClient
from .planner import file_plan, validator
from .planner.file_plan import Plan

PLAN_PATH = app_data_dir() / "last_plan.json"


# ---------- helpers ----------
def _save_plan(plan: Plan) -> None:
    PLAN_PATH.write_text(json.dumps(plan.to_dict(), indent=2, ensure_ascii=False),
                         encoding="utf-8")


def _load_plan() -> Plan:
    if not PLAN_PATH.exists():
        sys.exit("No plan found. Run: organizer analyze <folder>")
    return Plan.from_dict(json.loads(PLAN_PATH.read_text(encoding="utf-8")))


def _fmt_conf(c: float) -> str:
    return f"{c:0.2f}"


def _print_plan(plan: Plan) -> None:
    if not plan.items:
        print("Plan is empty - no analyzable files found.")
        return
    engine_note = f"{plan.llm_backend}" + (f":{plan.llm_model}" if plan.llm_model else "")
    print(f"\nPlan for {plan.root}  (mode={plan.mode}, llm={engine_note})")
    print(f"output root: {plan.output_root}\n")
    hdr = f"{'sel':3} {'conf':4} {'status':13} {'current':28} {'->':2} {'suggested':28} dest"
    print(hdr)
    print("-" * len(hdr))
    for it in plan.items:
        sel = "[x]" if it.selected else "[ ]"
        print(f"{sel:3} {_fmt_conf(it.confidence):4} {it.status:13} "
              f"{it.current_name[:28]:28} -> {it.suggested_name[:28]:28} {it.destination_folder}")
        if it.note:
            print(f"{'':3} {'':4} {'':13} note: {it.note}")
    counts = {}
    for it in plan.items:
        counts[it.status] = counts.get(it.status, 0) + 1
    sel = sum(1 for it in plan.items if it.selected)
    print(f"\n{len(plan.items)} files | selected {sel} | " +
          " | ".join(f"{k}:{v}" for k, v in counts.items()))
    print(f"\nEdit selection in {PLAN_PATH}")
    print("Apply with:  organizer apply --yes    (only [x] items run)")


# ---------- commands ----------
def cmd_scan(args) -> None:
    from .scanner import folder_scanner
    s = Settings.load()
    inv = folder_scanner.scan(Path(args.folder), s.excluded_dirs(),
                              include_subfolders=args.subfolders)
    print(f"Folder: {inv.root}")
    print(f"Files: {inv.total_files} | size: {inv.total_size/1e6:.2f} MB")
    print("By extension:")
    for ext, n in sorted(inv.by_extension().items(), key=lambda x: -x[1]):
        print(f"  {ext:8} {n}")
    print(f"Analyzable: {len(inv.analyzable())} | flagged: {len(inv.flagged())} "
          f"| skipped dirs: {len(inv.skipped_dirs)}")
    for f in inv.flagged():
        print(f"  ! {f.name}: {f.detection.note or ('empty' if f.detection.empty else 'unreadable')}")


def cmd_analyze(args) -> None:
    s = Settings.load()
    if args.subfolders:
        s.include_subfolders = True
    out_root = Path(args.output) if args.output else None

    def prog(name, i, total):
        print(f"\r  analyzing {i}/{total}: {name[:40]:40}", end="", flush=True)

    plan = engine.build_plan(Path(args.folder), s, mode=args.mode,
                             output_root=out_root, progress=prog)
    print()
    _save_plan(plan)
    _print_plan(plan)
    if plan.llm_backend == "none":
        print("\nNote: LLM backend is 'none' -> heuristic classifier "
              "(low confidence). Configure a backend: organizer config --help")


def cmd_preview(args) -> None:
    _print_plan(_load_plan())


def cmd_apply(args) -> None:
    plan = _load_plan()
    if args.all:
        for it in plan.items:
            if it.status in (file_plan.AUTO_READY, file_plan.NEEDS_REVIEW):
                it.selected = True
    selected = [it for it in plan.items if it.selected]
    if not selected:
        sys.exit("Nothing selected. Use --all, or set \"selected\": true in the plan file.")

    problems = validator.validate(plan)
    if problems:
        print("Validation problems (these items will be skipped):")
        for src, errs in problems.items():
            print(f"  ! {Path(src).name}: {', '.join(errs)}")
        # deselect invalid
        bad = set(problems)
        for it in plan.items:
            if it.source_path in bad:
                it.selected = False
        selected = [it for it in plan.items if it.selected]
        if not selected:
            sys.exit("All selected items failed validation. Nothing to do.")

    print(f"\nAbout to apply {len(selected)} change(s). No overwrite, undo available.")
    if not args.yes:
        ans = input("Proceed? [y/N] ").strip().lower()
        if ans != "y":
            sys.exit("Cancelled.")

    # remember any edit the user made to our suggestion (PRD 10.25)
    from .classification import corrections
    learned = corrections.capture(selected)
    if learned:
        print(f"Recorded {learned} correction(s) - future runs will reuse them.")

    model = plan.llm_model
    res = operation_executor.execute(plan, model, plan.llm_backend)
    print(f"\nDone. session={res.session_id}")
    print(f"  renamed {res.renamed} | moved {res.moved} | folders {res.folders_created} "
          f"| skipped {res.skipped} | failed {res.failed}")
    for e in res.errors:
        print(f"  ! {e}")
    print("\nUndo with:  organizer undo")


def cmd_undo(args) -> None:
    sess = repo.latest_session()
    if not sess:
        sys.exit("No session to undo.")
    if sess["status"] == "reverted":
        sys.exit("Latest session already reverted.")
    print(f"Undoing session {sess['id']} ({sess['target_folder']})")
    if not args.yes:
        ans = input("Proceed? [y/N] ").strip().lower()
        if ans != "y":
            sys.exit("Cancelled.")
    res = rollback.undo_session(sess["id"])
    print(f"Restored {res.restored} | dirs removed {res.dirs_removed} "
          f"| dirs recreated {res.dirs_recreated} | skipped {res.skipped}")
    for e in res.errors:
        print(f"  ! {e}")


def cmd_history(args) -> None:
    rows = repo.all_sessions()
    if not rows:
        print("No history yet.")
        return
    if args.export:
        payload = [dict(r, operations=repo.session_operations(r["id"], only_completed=False))
                   for r in rows]
        Path(args.export).write_text(json.dumps(payload, indent=2, ensure_ascii=False),
                                     encoding="utf-8")
        print(f"Exported {len(rows)} session(s) -> {args.export}")
        return
    for r in rows:
        print(f"{r['started_at'][:19]}  {r['status']:20} {r['mode']:6} "
              f"files={r['total_files']:4} model={r['model_name'] or '-'}  {r['target_folder']}")


def cmd_folders(args) -> None:
    """Folder similarity + merge suggestions. PRD 10.12, 10.13."""
    from .planner import folder_plan as fp
    s = Settings.load()
    plan = engine.build_folder_plan(Path(args.folder), s, max_depth=args.depth)
    root = Path(plan.root)
    if not plan.merges and not plan.empty_folders:
        print("No folder merges suggested. Structure looks fine.")
    for m in plan.merges:
        print(f"\nmerge -> {m.recommended}   (confidence {m.confidence:.2f})")
        for f in m.folders:
            print(f"    {Path(f).relative_to(root)}")
        print(f"    reason: {m.reason}")
    if plan.empty_folders:
        print("\nempty folders (safe to remove):")
        for d in plan.empty_folders:
            print(f"    {Path(d).relative_to(root)}")
    if args.tree:
        before, after = fp.tree_preview(root, plan)
        print("\nBEFORE:")
        for line in before:
            print(f"    {line}")
        print("AFTER:")
        for line in after:
            print(f"    {line}")

    if not args.apply:
        print("\nSuggestions only - no folders were changed.")
        print("Run again with --apply to execute (undoable).")
        return

    move_plan = fp.to_move_plan(plan, root, remove_empty=not args.keep_empty)
    moves = [i for i in move_plan.items if i.document_type != "rmdir"]
    rmdirs = [i for i in move_plan.items if i.document_type == "rmdir"]
    if not moves and not rmdirs:
        sys.exit("Nothing to execute.")

    problems = validator.validate(move_plan)
    if problems:
        print("\nValidation problems (these will be skipped):")
        bad = set(problems)
        for src, errs in problems.items():
            print(f"  ! {Path(src).name}: {', '.join(errs)}")
        for it in move_plan.items:
            if it.source_path in bad:
                it.selected = False
        moves = [i for i in move_plan.items if i.selected and i.document_type != "rmdir"]

    print(f"\nAbout to move {len(moves)} file(s) and remove up to {len(rmdirs)} "
          f"empty folder(s). No overwrite, undo available.")
    if not args.yes:
        if input("Proceed? [y/N] ").strip().lower() != "y":
            sys.exit("Cancelled.")

    _save_plan(move_plan)
    res = operation_executor.execute(move_plan, "", "folder-similarity")
    print(f"\nDone. session={res.session_id}")
    print(f"  moved {res.moved} | folders created {res.folders_created} "
          f"| folders removed {res.folders_removed} | skipped {res.skipped} "
          f"| failed {res.failed}")
    for e in res.errors:
        print(f"  ! {e}")
    print("\nUndo with:  organizer undo")


def cmd_ocr(args) -> None:
    """Show which OCR engines are usable, or OCR one image. PRD 10.4."""
    from .extractors import ocr
    engines = ocr.available_engines()
    print("OCR engines available: " + (", ".join(engines) if engines else "none"))
    if not engines:
        print("  Windows OCR needs the winrt packages:\n"
              "    pip install winrt-Windows.Media.Ocr winrt-Windows.Graphics.Imaging \\\n"
              "                winrt-Windows.Storage winrt-Windows.Foundation.Collections\n"
              "  Or install Tesseract + pytesseract.")
    if not args.image:
        return
    p = Path(args.image)
    if not p.exists():
        sys.exit(f"No such image: {p}")
    text, used = ocr.run(p)
    if not used:
        sys.exit("No engine could read that image.")
    print(f"\nengine: {used}   quality: {ocr.quality(text):.2f}\n")
    print(text or "(no text found)")


def cmd_gui(args) -> None:
    """Launch the PySide6 desktop UI. PRD 12."""
    from .ui.app import run
    sys.exit(run())


def cmd_gpu(args) -> None:
    """Report GPU availability and whether the local model is actually on it."""
    from .core import gpu
    s = Settings.load()
    info = gpu.detect()
    if info.available:
        print(f"GPU: {info.vendor} - {len(info.devices)} device(s), "
              f"{info.total_vram_mb} MB total VRAM")
        for d in info.devices:
            print(f"  {d['name']}  {d['memory_mb']} MB  driver {d['driver']}")
    else:
        print("GPU: none detected")
        print(f"  {info.note}")
    if info.torch_cuda:
        print(f"  torch: {info.torch_cuda}")

    print(f"\nORGANIZER_NUM_GPU={s.llm.num_gpu} "
          f"({'offload to GPU' if s.llm.num_gpu != 0 else 'CPU only'})"
          f"   keep_alive={s.llm.keep_alive}")

    if s.llm.backend != "local":
        print(f"\nBackend is '{s.llm.backend}' - the GPU only affects the 'local' "
              f"(Ollama) backend.")
        return
    loaded = gpu.ollama_runtime(s.llm.local_base_url)
    if not loaded:
        print(f"\nOllama at {s.llm.local_base_url}: no model loaded right now "
              f"(or server unreachable). Run `organizer llm test` to load one.")
        trouble = gpu.backend_trouble()
        if trouble:
            print(f"\n{trouble}")
        return
    print(f"\nOllama loaded models ({s.llm.local_base_url}):")
    for m in loaded:
        mb = m["total_bytes"] / 1e6
        where = ("100% GPU" if m["gpu_percent"] >= 99
                 else "CPU only" if m["gpu_percent"] == 0
                 else f"{m['gpu_percent']}% GPU / {100 - m['gpu_percent']}% CPU")
        print(f"  {m['name']:24} {mb:7.0f} MB   {where}")

    trouble = gpu.backend_trouble()
    if trouble and any(m["gpu_percent"] == 0 for m in loaded):
        print(f"\n{trouble}")


def cmd_duplicates(args) -> None:
    """Duplicate detection. PRD 10.14. Detection only, never deletes."""
    from .classification import duplicates as dup
    s = Settings.load()
    paths = engine.scan_paths(Path(args.folder), s, include_subfolders=True)
    groups = dup.find_all(paths)
    if not groups:
        print(f"No duplicates found among {len(paths)} files.")
        return
    root = Path(args.folder).resolve()
    for g in groups:
        print(f"\n{g.kind} duplicate group ({g.detail})")
        keep = g.keep_newest
        for p in g.paths:
            tag = "keep (newest)" if p == keep else "duplicate"
            try:
                rel = p.relative_to(root)
            except ValueError:
                rel = p
            print(f"    {tag:14} {rel}")
    print(f"\n{len(groups)} group(s). Nothing was deleted - review manually.")


def cmd_versions(args) -> None:
    """Version-family detection. PRD 10.15."""
    from .classification import versions as ver
    s = Settings.load()
    paths = engine.scan_paths(Path(args.folder), s, include_subfolders=True)
    groups = ver.find_groups(paths)
    if not groups:
        print(f"No version families found among {len(paths)} files.")
        return
    root = Path(args.folder).resolve()
    for g in groups:
        print(f"\nversion family: {g.base}")
        for p in g.paths:
            try:
                rel = p.relative_to(root)
            except ValueError:
                rel = p
            print(f"    {str(rel):40} -> {g.labels[str(p)]}")
    print("\nSuggestions only - old versions are never deleted.")


def cmd_rules(args) -> None:
    """User rules. PRD 10.23."""
    from .rules.engine import CONDITION_TYPES
    if args.action == "list":
        rows = repo.list_rules(enabled_only=False)
        if not rows:
            print("No rules. Add one:\n"
                  "  organizer rules add --name CV --if filename_contains --value cv "
                  "--dest Personal/Career")
            return
        for r in rows:
            dest = r["destination"] or "(pin in place)"
            print(f"{r['id'][:8]}  p{r['priority']:<4} {r['rule_name'] or '-':16} "
                  f"{r['condition_type']}={r['condition_value']!r} -> {dest}")
        return
    if args.action == "add":
        if args.condition not in CONDITION_TYPES:
            sys.exit(f"--if must be one of: {', '.join(CONDITION_TYPES)}")
        if args.condition != "never_move" and not args.dest:
            sys.exit("--dest is required unless --if never_move")
        rid = repo.add_rule(args.name or args.condition, args.condition,
                            args.value or "", args.dest or "", args.priority)
        print(f"Added rule {rid[:8]}")
        return
    if args.action == "remove":
        if not args.id:
            sys.exit("--id required")
        n = repo.delete_rule(args.id)
        print(f"Removed {n} rule(s)." if n else "No rule matched that id.")


def cmd_entities(args) -> None:
    """Project / client memory. PRD 10.24."""
    if args.action == "list":
        rows = repo.list_entities(args.type or "")
        if not rows:
            print("No remembered entities yet. They are learned while analyzing.")
            return
        for r in rows:
            print(f"{r['entity_type']:8} {r['canonical_name']:24} -> "
                  f"{r['preferred_folder']:32} (seen {r['hits']}x)")
        return
    if args.action == "add":
        if not (args.name and args.folder):
            sys.exit("--name and --folder are required")
        repo.upsert_entity(args.type or "project", args.name, args.folder)
        print(f"Remembered {args.type or 'project'} '{args.name}' -> {args.folder}")


def cmd_llm(args) -> None:
    s = Settings.load()
    if args.action == "show":
        d = {k: v for k, v in vars(s.llm).items() if k != "url_api_key"}
        d["url_api_key"] = "***set***" if s.llm.url_api_key else ""
        print(json.dumps(d, indent=2))
        return
    if args.action == "test":
        c = LLMClient(s.llm)
        if not c.available():
            sys.exit("Backend is 'none'. Configure one first: organizer config --help")
        ok, msg = c.ping()
        print(("OK: " if ok else "FAIL: ") + msg)
        if ok and s.llm.backend == "local":
            from .core import gpu
            for m in gpu.ollama_runtime(s.llm.local_base_url):
                where = ("100% GPU" if m["gpu_percent"] >= 99
                         else "CPU only" if m["gpu_percent"] == 0
                         else f"{m['gpu_percent']}% GPU")
                print(f"     {m['name']} loaded - {where}")
        sys.exit(0 if ok else 1)


_CONFIG_ENV = {
    "backend": "ORGANIZER_LLM_BACKEND",
    "local_base_url": "ORGANIZER_LOCAL_BASE_URL",
    "local_model": "ORGANIZER_LOCAL_MODEL",
    "url_base_url": "ORGANIZER_URL_BASE_URL",
    "url_model": "ORGANIZER_URL_MODEL",
    "url_api_key": "ORGANIZER_URL_API_KEY",
    "naming_style": "ORGANIZER_NAMING_STYLE",
}


def cmd_config(args) -> None:
    updates: dict[str, str] = {}
    for attr, env_key in _CONFIG_ENV.items():
        val = getattr(args, attr, None)
        if val is not None:
            updates[env_key] = val
    if not updates:
        s = Settings.load()
        print("No changes. Writes to .env. Options:")
        print("  --backend local|url|none")
        print("  --local-base-url URL   --local-model NAME")
        print("  --url-base-url URL     --url-model NAME   --url-api-key KEY|env:VAR")
        print("  --naming-style title|sentence|date_first|context_first")
        print(f"\nCurrent backend: {s.llm.backend}")
        return
    p = set_env_values(updates)
    print(f"Saved -> {p}")
    if "ORGANIZER_LLM_BACKEND" in updates:
        print(f"backend now: {updates['ORGANIZER_LLM_BACKEND']}")


# ---------- parser ----------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="organizer",
                                description="Local AI File Organizer")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("scan", help="inventory a folder")
    sp.add_argument("folder")
    sp.add_argument("--subfolders", action="store_true")
    sp.set_defaults(func=cmd_scan)

    ap = sub.add_parser("analyze", help="build a change plan (no changes made)")
    ap.add_argument("folder")
    ap.add_argument("--mode", choices=["quick", "deep", "rename"], default="quick")
    ap.add_argument("--subfolders", action="store_true")
    ap.add_argument("--output", help="output root (default: organize in place)")
    ap.set_defaults(func=cmd_analyze)

    pv = sub.add_parser("preview", help="show the last plan")
    pv.set_defaults(func=cmd_preview)

    apl = sub.add_parser("apply", help="execute selected items from the last plan")
    apl.add_argument("--all", action="store_true",
                     help="select all auto-ready + needs-review items")
    apl.add_argument("--yes", action="store_true", help="skip confirmation")
    apl.set_defaults(func=cmd_apply)

    ud = sub.add_parser("undo", help="roll back the last session")
    ud.add_argument("--yes", action="store_true")
    ud.set_defaults(func=cmd_undo)

    hp = sub.add_parser("history", help="list past sessions")
    hp.add_argument("--export", metavar="FILE", help="write full history to a JSON file")
    hp.set_defaults(func=cmd_history)

    fp = sub.add_parser("folders", help="suggest (or apply) folder merges")
    fp.add_argument("folder")
    fp.add_argument("--depth", type=int, default=2)
    fp.add_argument("--tree", action="store_true", help="show before/after tree")
    fp.add_argument("--apply", action="store_true", help="execute the merge (undoable)")
    fp.add_argument("--keep-empty", action="store_true",
                    help="with --apply: do not remove emptied folders")
    fp.add_argument("--yes", action="store_true", help="skip confirmation")
    fp.set_defaults(func=cmd_folders)

    gp = sub.add_parser("gpu", help="show GPU status and model placement")
    gp.set_defaults(func=cmd_gpu)

    op = sub.add_parser("ocr", help="show OCR engines, or OCR one image")
    op.add_argument("image", nargs="?", help="optional image to run OCR on")
    op.set_defaults(func=cmd_ocr)

    up = sub.add_parser("gui", help="launch the desktop UI")
    up.set_defaults(func=cmd_gui)

    dp = sub.add_parser("duplicates", help="find duplicate files (never deletes)")
    dp.add_argument("folder")
    dp.set_defaults(func=cmd_duplicates)

    vp = sub.add_parser("versions", help="find likely version families")
    vp.add_argument("folder")
    vp.set_defaults(func=cmd_versions)

    rp = sub.add_parser("rules", help="manage user rules")
    rp.add_argument("action", choices=["list", "add", "remove"])
    rp.add_argument("--name")
    rp.add_argument("--if", dest="condition",
                    help="filename_contains|content_contains|extension_is|folder_is|never_move")
    rp.add_argument("--value")
    rp.add_argument("--dest")
    rp.add_argument("--priority", type=int, default=100)
    rp.add_argument("--id")
    rp.set_defaults(func=cmd_rules)

    ep = sub.add_parser("entities", help="project / client memory")
    ep.add_argument("action", choices=["list", "add"])
    ep.add_argument("--type", choices=["project", "client"])
    ep.add_argument("--name")
    ep.add_argument("--folder")
    ep.set_defaults(func=cmd_entities)

    lp = sub.add_parser("llm", help="inspect / test the LLM backend")
    lp.add_argument("action", choices=["show", "test"])
    lp.set_defaults(func=cmd_llm)

    cp = sub.add_parser("config", help="configure LLM backend and options")
    cp.add_argument("--backend", choices=["local", "url", "none"])
    cp.add_argument("--local-base-url", dest="local_base_url")
    cp.add_argument("--local-model", dest="local_model")
    cp.add_argument("--url-base-url", dest="url_base_url")
    cp.add_argument("--url-model", dest="url_model")
    cp.add_argument("--url-api-key", dest="url_api_key")
    cp.add_argument("--naming-style",
                    choices=["title", "sentence", "date_first", "context_first"])
    cp.set_defaults(func=cmd_config)
    return p


def main(argv=None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
