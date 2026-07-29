"""Orchestrator: scan -> extract -> analyze -> plan. PRD 11.2, 13.1."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from ..classification import (corrections, duplicates, entities, image_routing,
                              naming, versions)
from ..classification.analyzer import analyze
from ..config import defaults
from ..config.settings import Settings
from ..extractors import dispatch, vision
from ..llm.client import LLMClient
from ..llm.schemas import AnalyzerInput
from ..planner import conflict_resolver, file_plan
from ..planner.file_plan import Plan, PlanItem
from ..rules import engine as rules_engine
from ..scanner import folder_scanner

Progress = Callable[[str, int, int], None]

MODE_RENAME_ONLY = "rename"
MODE_QUICK = "quick"
MODE_DEEP = "deep"


def _client(settings: Settings) -> Optional[LLMClient]:
    c = LLMClient(settings.llm)
    return c if c.available() else None


def build_plan(root: Path, settings: Settings, mode: str = MODE_QUICK,
               output_root: Optional[Path] = None,
               progress: Optional[Progress] = None) -> Plan:
    root = Path(root).resolve()
    out = Path(output_root).resolve() if output_root else root
    include_sub = settings.include_subfolders or mode == MODE_DEEP

    inv = folder_scanner.scan(root, settings.excluded_dirs(),
                              include_subfolders=include_sub)
    client = _client(settings)
    backend = settings.llm.backend
    model = (settings.llm.local_model if backend == "local"
             else settings.llm.url_model if backend == "url" else "")

    plan = Plan(root=str(root), output_root=str(out), mode=mode,
                created_at=datetime.now(timezone.utc).isoformat(),
                llm_backend=backend, llm_model=model)

    targets = inv.analyzable()
    total = len(targets)
    reserved: set[str] = set()

    # PRD 10.23 priority chain inputs, loaded once per run
    rules = rules_engine.load_rules()
    entity_map = entities.load_map()
    learned = corrections.learned_destinations()

    # advisory groupings (PRD 10.14, 10.15) - flags only, never auto-delete
    paths = [f.path for f in targets]
    dup_of: dict[str, str] = {}
    for g in duplicates.find_all(paths):
        keep = g.keep_newest
        for p in g.paths:
            if p != keep:
                dup_of[str(p)] = f"{g.kind} duplicate of {keep.name} ({g.detail})"
    ver_of: dict[str, str] = {}
    for vg in versions.find_groups(paths):
        for p in vg.paths:
            ver_of[str(p)] = vg.base

    for i, f in enumerate(targets, 1):
        if progress:
            progress(f.name, i, total)
        extracted = dispatch.extract(f.path, use_ocr=settings.use_ocr)
        is_image = f.ext in defaults.IMAGE_EXTS
        image_type = extracted.get("image_type")
        capture_date = extracted.get("capture_date", "")

        # Vision, on demand (PRD 10.6): only when cheaper signals left the image unclear.
        vision_desc = ""
        if (is_image and settings.use_vision and client is not None
                and image_routing.should_use_vision(
                    image_type or "unknown image",
                    ocr_text=extracted.get("ocr_text", ""),
                    ocr_ran=bool(extracted.get("ocr_engine")),
                    has_camera_exif=bool(capture_date))):
            vres = vision.describe(f.path, client)
            vision_desc = vres.get("description", "")
            if vres.get("image_type"):
                image_type = vres["image_type"]

        meta = {"width": extracted.get("width"), "height": extracted.get("height"),
                "image_type": image_type, "capture_date": capture_date,
                "extract_status": extracted.get("status")}
        inp = AnalyzerInput(
            filename=f.name, extension=f.ext,
            current_folder=str(f.path.parent.relative_to(root)) if f.path.parent != root else ".",
            metadata=meta,
            extracted_text=extracted.get("text", ""),
            ocr_text=extracted.get("ocr_text", ""),
            vision_description=vision_desc,
            document_type_hint=extracted.get("kind", ""),
        )
        out_analysis, engine = analyze(inp, client)

        suggested = naming.build_filename(out_analysis.title, f.ext,
                                          style=settings.naming_style)

        # rename-only mode keeps the file in place
        if mode == MODE_RENAME_ONLY:
            dest_folder_rel = str(f.path.parent.relative_to(out)) if _under(f.path.parent, out) else "."
            dest_dir = f.path.parent
        else:
            dest_folder_rel = out_analysis.destination or "Uncategorized"
            dest_dir = out / dest_folder_rel
            # Image Support routing (PRD 25, 26) overrides generic destination.
            if is_image and mode != MODE_RENAME_ONLY:
                if image_type == "photo" or out_analysis.document_type == "photo":
                    parent = f.path.parent
                    event = image_routing.photo_event(
                        project=out_analysis.project or "",
                        title=out_analysis.title,
                        folder_name="" if parent == root else parent.name)
                    dest_folder_rel = image_routing.photo_destination(capture_date, event)
                    suggested = image_routing.photo_filename(capture_date, event, f.ext)
                    out_analysis.category = "Media"
                    out_analysis.subcategory = "Photos"
                    out_analysis.document_type = "photo"
                elif image_type == "screenshot" or out_analysis.document_type == "screenshot":
                    sub = image_routing.screenshot_subfolder(
                        f"{inp.ocr_text} {vision_desc} {out_analysis.reason}",
                        out_analysis.document_type)
                    dest_folder_rel = f"Media/Screenshots/{sub}"
                    out_analysis.category = "Media"
                    out_analysis.document_type = "screenshot"
                    out_analysis.subcategory = sub
                dest_dir = out / dest_folder_rel

        # ---- PRD 10.23 priority chain, applied top-down ----
        rule_note = ""
        pinned = False
        if mode != MODE_RENAME_ONLY:
            # 4. learned correction (below rules, above the raw AI suggestion)
            learned_dest = corrections.suggest_destination(f.name, inp.extracted_text, learned)
            if learned_dest:
                dest_folder_rel = learned_dest
                rule_note = "learned from a previous correction"
            # 3. existing project/client memory
            for ent_type, ent_name in (("project", out_analysis.project),
                                       ("client", out_analysis.client)):
                if not ent_name:
                    continue
                pref = entities.preferred_folder(ent_name, entity_map)
                if pref:
                    dest_folder_rel = pref
                    rule_note = f"known {ent_type} '{ent_name}'"
                elif out_analysis.confidence >= settings.needs_review:
                    entities.remember(ent_type, ent_name, dest_folder_rel)
            # 1. user rule wins over everything above
            m = rules_engine.match(rules, filename=f.name, extension=f.ext,
                                   folder_path=f.path.parent,
                                   text=f"{inp.extracted_text} {inp.ocr_text}")
            if m:
                if m.pin:
                    pinned = True
                    rule_note = f"pinned by rule '{m.rule_name}'"
                elif m.destination:
                    dest_folder_rel = m.destination
                    rule_note = f"user rule '{m.rule_name}'"
            dest_dir = f.path.parent if pinned else out / dest_folder_rel
            if pinned:
                dest_folder_rel = (str(f.path.parent.relative_to(out))
                                   if _under(f.path.parent, out) else ".")

        final_name = conflict_resolver.resolve(dest_dir, suggested, reserved)
        dest_path = dest_dir / final_name

        changed = (final_name != f.name) or (dest_dir.resolve() != f.path.parent.resolve())
        status = file_plan.decide_status(out_analysis.confidence, settings.auto_ready,
                                        settings.needs_review, changed)

        # a user rule is an explicit instruction - trust it over model confidence
        if rule_note.startswith("user rule") and changed:
            status = file_plan.AUTO_READY

        # sensitive docs: never auto-ready unless very high confidence (PRD 27)
        if out_analysis.document_type == "identity document" and out_analysis.confidence < 0.97:
            status = file_plan.NEEDS_REVIEW

        item = PlanItem(
            source_path=str(f.path), current_name=f.name, suggested_name=final_name,
            current_folder=inp.current_folder, destination_folder=dest_folder_rel,
            dest_path=str(dest_path), category=out_analysis.category,
            subcategory=out_analysis.subcategory, document_type=out_analysis.document_type,
            confidence=out_analysis.confidence, reason=out_analysis.reason,
            engine=engine, status=status,
            selected=(status == file_plan.AUTO_READY),
            original_suggested_name=final_name, original_destination=dest_folder_rel,
            duplicate_of=dup_of.get(str(f.path), ""),
            version_group=ver_of.get(str(f.path), ""),
        )
        notes = [n for n in (rule_note, item.duplicate_of) if n]
        if item.version_group:
            notes.append(f"version family '{item.version_group}'")
        item.note = " | ".join(notes)
        # duplicates and version families always get a human look (PRD 10.14, 10.15)
        if item.duplicate_of and item.status == file_plan.AUTO_READY:
            item.status = file_plan.NEEDS_REVIEW
            item.selected = False
        if f.detection.mismatch:
            item.status = file_plan.FLAGGED
            item.selected = False
            item.note = " | ".join(n for n in (f.detection.note, item.note) if n)
        plan.items.append(item)

    return plan


def build_folder_plan(root: Path, settings: Settings, max_depth: int = 2):
    """Folder similarity / merge plan for Deep Organize. PRD 10.12, 10.13."""
    from ..planner import folder_plan
    return folder_plan.build(Path(root), settings.excluded_dirs(), max_depth=max_depth)


def scan_paths(root: Path, settings: Settings, include_subfolders: bool = True) -> list[Path]:
    inv = folder_scanner.scan(Path(root), settings.excluded_dirs(),
                              include_subfolders=include_subfolders)
    return [f.path for f in inv.analyzable()]


def _under(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False
