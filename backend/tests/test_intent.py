"""Sketch → IntentSpec (DESIGN §8): placement from hits, the model only reads the meaning."""

from app.models.intent import Annotation, IntentAction
from app.vision import geometry
from app.vision.intent import SCHEMA, merge
from app.vision.mock_intent import mock_intent

PNG = "data:image/png;base64,AA=="
CAM = {"position": [300, -300, 300], "target": [0, 0, 40], "up": [0, 0, 1], "fov": 45,
       "viewport": {"width": 1280, "height": 720}}


def _hit(x, y, z, part, normal=(0, 0, 1)):
    return {"point": [x, y, z], "normal": list(normal), "part": part}


def _annotation(*callouts):
    views = [{"view_id": v, "camera": CAM, "base_png": PNG, "annotated_png": PNG}
             for v in ("front", "top")]
    return Annotation.model_validate({"views": views, "callouts": [
        {"id": i, "note": note, "strokes": [{"view_id": view, "kind": "circle",
                                             "pixels": [[0, 0]], "hits": hits}
                                            for view, hits in strokes]}
        for i, (note, strokes) in enumerate(callouts, 1)]})


EXISTING = {"chassis_base", "battery_holder", "pi_mount"}


def test_region_spans_all_views_of_a_callout():
    a = _annotation(("vents here", [("front", [_hit(0, -60, 20, "chassis_base", (0, -1, 0))]),
                                    ("top", [_hit(30, -55, 40, "chassis_base", (0, -1, 0)),
                                             _hit(5, -58, 25, "battery_holder", (0, -1, 0))])]))
    c = a.callouts[0]
    assert geometry.region(c).min == [0, -60, 20] and geometry.region(c).max == [30, -55, 40]
    assert geometry.hit_parts(c) == ["chassis_base", "battery_holder"]
    assert geometry.mean_normal(c) == [0, -1, 0]
    text = geometry.describe(c, a)
    assert "①" in text and "chassis_base (2 hits)" in text and "size [30, 5, 20]" in text


def test_merge_keeps_server_geometry_and_drops_unknown_parts():
    a = _annotation(("add a camera mast", [("front", [_hit(80, 0, 60, "pi_mount")])]),
                    ("thicker here", [("top", [_hit(0, 0, 10, "chassis_base")])]))
    data = {"summary": "mast and thicker floor", "open_questions": [], "callouts": [
        {"callout": 1, "action": "add_part", "feature": "mount",
         "shape_description": "mast 80 mm", "target_parts": ["pi_mount", "imaginary_part"],
         "new_part_id": "Camera-Mast"},
        {"callout": 2, "action": "resize", "feature": "other", "shape_description": "+2 mm",
         "target_parts": [], "new_part_id": None}]}
    spec = merge(data, a, EXISTING)
    one, two = spec.callouts
    assert one.new_part_id == "camera_mast" and one.target_parts == ["pi_mount"]
    assert one.region.min == [80, 0, 60] and one.hit_parts == ["pi_mount"]
    assert two.action is IntentAction.resize and two.target_parts == ["chassis_base"]
    assert not spec.open_questions


def test_merge_turns_an_existing_new_part_id_into_an_edit_and_asks_for_missing_callouts():
    a = _annotation(("bigger battery bay", [("top", [_hit(0, 0, 30, "battery_holder")])]),
                    ("?", [("front", [])]))
    data = {"summary": "s", "open_questions": [], "callouts": [
        {"callout": 1, "action": "add_part", "feature": "box", "shape_description": "",
         "target_parts": [], "new_part_id": "battery_holder"}]}
    spec = merge(data, a, EXISTING)
    assert spec.callouts[0].action is IntentAction.edit_part
    assert spec.callouts[0].target_parts == ["battery_holder"]
    assert len(spec.open_questions) == 2  # ② touches nothing, and the model skipped it
    assert all("②" in q for q in spec.open_questions)


def test_schema_is_strict():
    item = SCHEMA["properties"]["callouts"]["items"]
    assert set(item["required"]) == set(item["properties"])


def test_mock_reads_each_callout():
    a = _annotation(("Add a removable cover here", [("top", [_hit(0, 0, 50, "battery_holder")])]),
                    ("vent slots", [("front", [_hit(0, -60, 20, "chassis_base")])]),
                    ("move this forward", [("top", [_hit(70, 0, 50, "pi_mount")])]),
                    ("hmm", [("top", [_hit(0, 0, 0, "chassis_base")])]))
    spec = mock_intent("", a, EXISTING | {"top_cover"})
    cover, vents, move, unclear = spec.callouts
    assert cover.action is IntentAction.add_part and cover.new_part_id == "top_cover_2"
    assert cover.target_parts == ["battery_holder"]
    assert vents.action is IntentAction.edit_part and vents.target_parts == ["chassis_base"]
    assert move.action is IntentAction.move
    assert unclear.callout == 4 and spec.open_questions and "④" in spec.open_questions[0]


def test_workers_get_their_callouts_as_text():
    from types import SimpleNamespace

    from app.agents.orchestrator import Orchestrator

    a = _annotation(("Add a removable cover here", [("top", [_hit(0, 0, 50, "battery_holder")])]),
                    ("vent slots", [("front", [_hit(0, -60, 20, "chassis_base")])]))
    orch = SimpleNamespace(sketch=mock_intent("", a, EXISTING))
    cover = Orchestrator.sketch_text(orch, "top_cover")
    assert "①" in cover and "new part id: top_cover" in cover and "[0, 0, 50]" in cover
    assert "②" not in cover and "data:image" not in cover
    assert "②" in Orchestrator.sketch_text(orch, "chassis_base")
    assert Orchestrator.sketch_text(orch, "pi_mount") == ""
