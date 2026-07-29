"""Smoke tests for the core pipeline. Run: python -m pytest -q  (or python tests/test_smoke.py)"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.classification import naming
from app.config import defaults
from app.config.settings import Settings
from app.core import engine
from app.llm import parser
from app.planner import file_plan, validator


def _sample(tmp: Path) -> Path:
    d = tmp / "messy"
    d.mkdir()
    (d / "invoice-final.txt").write_text("INVOICE No 2026-07 Railway total 250000", encoding="utf-8")
    (d / "kontrak kerja.txt").write_text("PERJANJIAN KONTRAK KERJA pihak pertama", encoding="utf-8")
    (d / "notes.txt").write_text("milk eggs grocery", encoding="utf-8")
    (d / "empty.txt").write_text("", encoding="utf-8")
    return d


def test_naming_sanitize():
    assert naming.build_filename("cv new final v3", ".pdf") == "Cv.pdf"
    out = naming.build_filename('bad:name?<x>', ".txt")
    assert not any(c in out for c in defaults.ILLEGAL_NAME_CHARS)
    assert naming.build_filename("CON", ".txt").lower().startswith("con file")


def test_parser_repairs():
    assert parser.parse_json('```json\n{"a":1}\n```') == {"a": 1}
    assert parser.parse_json('noise {"a": 2} tail') == {"a": 2}
    assert parser.parse_json("not json") is None


def test_plan_and_validate(tmp_path):
    src = _sample(tmp_path)
    s = Settings()                      # backend 'none' -> heuristic
    plan = engine.build_plan(src, s, mode="quick")
    names = {it.current_name for it in plan.items}
    assert "invoice-final.txt" in names
    assert "empty.txt" not in names     # empty skipped
    # heuristic invoice -> Finance/Invoices
    inv = next(it for it in plan.items if it.current_name == "invoice-final.txt")
    assert inv.category == "Finance"
    # everything low-confidence -> nothing auto-selected
    assert all(not it.selected for it in plan.items)
    # select + validate produces no path-escape errors
    for it in plan.items:
        it.selected = True
    problems = validator.validate(plan)
    for errs in problems.values():
        assert "destination escapes output scope" not in errs


def test_conflict_no_overwrite(tmp_path):
    from app.planner.conflict_resolver import resolve
    d = tmp_path
    (d / "a.txt").write_text("x", encoding="utf-8")
    reserved: set[str] = set()
    first = resolve(d, "a.txt", reserved)     # exists -> bumped
    assert first == "a 2.txt"
    second = resolve(d, "a.txt", reserved)    # reserved -> bumped again
    assert second == "a 3.txt"


def test_image_routing():
    from app.classification import image_routing as ir
    assert ir.screenshot_subfolder("Error 400 redirect_uri_mismatch") == "Errors"
    assert ir.screenshot_subfolder("payment received Rp 250000") == "Payments"
    assert ir.screenshot_subfolder("whatsapp chat message") == "Conversations"
    assert ir.photo_destination("2026-07-21", "RIOT Jogja") == "Media/Photos/2026/2026-07 RIOT Jogja"
    assert ir.photo_destination("") == "Media/Photos/Unknown Date"
    assert ir.photo_filename("2026-07-21", "RIOT Jogja", ".jpg") == "2026-07-21 RIOT Jogja.jpg"


def test_photo_event_and_vision_trigger():
    from app.classification import image_routing as ir
    # an entity beats the folder, a meaningful folder beats the title
    assert ir.photo_event(project="RIOT Jogja", folder_name="DCIM") == "RIOT Jogja"
    assert ir.photo_event(title="Img 8829", folder_name="RIOT Jogja 2026") == "RIOT Jogja 2026"
    # generic or date-like folders are never events
    assert ir.photo_event(title="IMG 8829", folder_name="DCIM") == ""
    assert ir.photo_event(title="IMG 8829", folder_name="2026-07-21") == ""
    assert ir.photo_event(title="Wedding Reception", folder_name="Downloads") == "Wedding Reception"

    # vision only when cheaper signals were not enough
    assert ir.should_use_vision("photo") is False
    assert ir.should_use_vision("unknown image") is True
    assert ir.should_use_vision("screenshot", ocr_ran=False) is True
    good = "Error 400 redirect uri mismatch google oauth request failed expo login screen here"
    assert ir.should_use_vision("screenshot", ocr_text=good, ocr_ran=True) is False
    assert ir.should_use_vision("screenshot", ocr_text="x", ocr_ran=True) is True


def test_folder_similarity(tmp_path):
    from app.planner import folder_plan as fp
    for d in ("kerja", "Work", "works", "kuliah", "kampus"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "f.txt").write_text("x", encoding="utf-8")
    plan = fp.build(tmp_path, set())
    recs = {m.recommended: {p.name for p in m.folders} for m in plan.merges}
    assert recs["Work"] == {"kerja", "Work", "works"}      # PRD 34.4
    assert recs["Academic"] == {"kuliah", "kampus"}


def test_duplicates_and_versions(tmp_path):
    from app.classification import duplicates as dup, versions as ver
    (tmp_path / "a.txt").write_text("SAME CONTENT HERE", encoding="utf-8")
    (tmp_path / "a copy.txt").write_text("SAME CONTENT HERE", encoding="utf-8")
    (tmp_path / "proposal.docx").write_text("p", encoding="utf-8")
    (tmp_path / "proposal-final.docx").write_text("pf", encoding="utf-8")
    paths = list(tmp_path.iterdir())
    exact = [g for g in dup.find_exact(paths) if g.kind == "exact"]
    assert exact and len(exact[0].paths) == 2
    groups = {g.base: g for g in ver.find_groups(paths)}
    assert "Proposal" in groups and len(groups["Proposal"].paths) == 2


def test_folder_merge_move_plan(tmp_path):
    from app.planner import folder_plan as fp
    for d, files in {"kerja": ["a.txt"], "Work": ["b.txt"], "works": ["c.txt"]}.items():
        (tmp_path / d).mkdir()
        for f in files:
            (tmp_path / d / f).write_text("x", encoding="utf-8")
    (tmp_path / "kerja" / "sub").mkdir()
    (tmp_path / "kerja" / "sub" / "n.txt").write_text("n", encoding="utf-8")

    plan = fp.build(tmp_path, set())
    move = fp.to_move_plan(plan, tmp_path)
    moves = [i for i in move.items if i.document_type != "rmdir"]
    rmdirs = [i for i in move.items if i.document_type == "rmdir"]
    # files from kerja/works move into Work; Work's own file stays put
    assert {i.current_name for i in moves} == {"a.txt", "c.txt", "n.txt"}
    # nested structure preserved
    nested = next(i for i in moves if i.current_name == "n.txt")
    assert Path(nested.dest_path).parent.name == "sub"
    # deepest-first so a parent is removed after its children
    depths = [len(Path(i.source_path).parts) for i in rmdirs]
    assert depths == sorted(depths, reverse=True)


def test_gpu_options_sent_to_ollama():
    """num_gpu must reach Ollama - it is what puts the model on the GPU."""
    import json
    from app.config.settings import LLMConfig
    from app.llm.client import LLMClient

    captured = {}

    class FakeClient(LLMClient):
        def _post(self, url, body, headers):
            captured.update(body)
            return {"message": {"content": "OK"}}

    cfg = LLMConfig(backend="local", local_model="qwen3:4b", num_gpu=-1, keep_alive="5m")
    assert FakeClient(cfg).chat("s", "u") == "OK"
    assert captured["options"]["num_gpu"] == -1
    assert captured["keep_alive"] == "5m"
    assert captured["model"] == "qwen3:4b"


def test_ocr_module_degrades():
    """OCR must never raise when no engine is installed - it returns ("", "")."""
    from app.extractors import ocr
    assert isinstance(ocr.available_engines(), list)
    text, engine = ocr.run(Path("does-not-exist.png"))
    assert text == "" and engine == ""
    assert ocr.quality("") == 0.0
    assert ocr.quality("Error 400 redirect uri mismatch in the OAuth flow") > 0


def test_ocr_reads_real_text(tmp_path):
    """When an engine IS available it must actually read text. PRD 34.3."""
    from app.extractors import ocr
    if not ocr.available_engines():
        return                                  # no engine on this machine - skip
    try:
        from PIL import Image, ImageDraw, ImageFont
        font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 34)
    except Exception:
        return                                  # no Pillow / no font - skip
    img = Image.new("RGB", (1000, 140), "white")
    ImageDraw.Draw(img).text((40, 45), "Error 400 redirect_uri_mismatch",
                             fill="black", font=font)
    p = tmp_path / "Screenshot_oauth.png"
    img.save(p)

    text, engine = ocr.run(p)
    assert engine, "an engine was reported available but produced nothing"
    assert "400" in text and "rror" in text
    from app.classification import image_routing as ir
    assert ir.screenshot_subfolder(text) == "Errors"


def test_gui_imports_without_display():
    """The UI layer must import cleanly (no window is created)."""
    try:
        import PySide6  # noqa: F401
    except ImportError:
        return                      # GUI extra not installed - skip
    from app.ui import main_window, workers
    assert hasattr(main_window, "MainWindow")
    assert hasattr(workers, "AnalyzeWorker")


def test_rules_priority(tmp_path):
    from app.rules import engine as re_
    rules = [
        {"rule_name": "cv", "condition_type": "filename_contains",
         "condition_value": "cv", "destination": "Personal/Career"},
        {"rule_name": "pin", "condition_type": "never_move",
         "condition_value": "active", "destination": ""},
    ]
    m = re_.match(rules, filename="my-cv.pdf", extension=".pdf",
                  folder_path=tmp_path, text="")
    assert m and m.destination == "Personal/Career"
    m2 = re_.match(rules, filename="x.pdf", extension=".pdf",
                   folder_path=tmp_path / "Active", text="")
    assert m2 and m2.pin


if __name__ == "__main__":
    import tempfile
    test_naming_sanitize()
    test_parser_repairs()
    test_image_routing()
    test_gpu_options_sent_to_ollama()
    test_ocr_module_degrades()
    test_gui_imports_without_display()
    test_photo_event_and_vision_trigger()
    for fn in (test_folder_similarity, test_duplicates_and_versions,
               test_folder_merge_move_plan, test_rules_priority,
               test_ocr_reads_real_text):
        with tempfile.TemporaryDirectory() as t:
            fn(Path(t))
    with tempfile.TemporaryDirectory() as t:
        test_plan_and_validate(Path(t))
    with tempfile.TemporaryDirectory() as t:
        test_conflict_no_overwrite(Path(t))
    print("all smoke tests passed")
