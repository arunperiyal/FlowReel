"""``flowreel.edit``: changing YAML files while keeping what was written by hand."""
import pytest

from flowreel.edit import Document, EditError, kind_of, split
from flowreel.scene.errors import ConfigError
from flowreel.scene.shot import load

SHOT = """\
# the wake, seen from above
name: wake
source: bare          # a tag
time: {steps: [0, 100]}
camera: {view: main}
size: [640, 360]
background: black
layers:               # drawn bottom first
  - {type: slice, normal: z, position: 0, field: vorticity_z, range: [-2, 2]}   # the wake
  - {type: body, colour: '#c8ccd0'}                                             # the cylinder
"""


@pytest.fixture
def shot(tmp_path):
    path = tmp_path / "wake.yml"
    path.write_text(SHOT)
    return path


def test_unchanged_file_is_written_as_it_was(shot):
    doc = Document.open(shot)
    doc.save()
    assert doc.kind == "shot" and shot.read_text() == SHOT


def test_set_keeps_comments_and_other_lines(shot):
    doc = Document.open(shot)
    doc.set("background", "white")
    doc.set("time.steps", [20, 60])
    doc.set("layers.slice.colormap", "fire_ice")
    doc.save()
    text = shot.read_text()
    for kept in ("# the wake, seen from above", "# a tag", "# drawn bottom first",
                 "# the cylinder", "size: [640, 360]"):
        assert kept in text
    assert "time: {steps: [20, 60]}" in text and "background: white" in text
    loaded = load(shot)
    assert loaded.background == "white" and loaded.layers[0].raw is not None
    assert doc.get("layers[0].colormap") == "fire_ice" and doc.notes == []


def test_a_bad_value_leaves_the_file(shot):
    doc = Document.open(shot)
    doc.set("antialias", "lots")
    with pytest.raises(ConfigError, match=r"wake\.yml: antialias: 'lots' is not allowed"):
        doc.save()
    assert shot.read_text() == SHOT
    assert [p.name for p in shot.parent.iterdir()] == ["wake.yml"]


def test_a_broken_file_can_be_repaired_a_step_at_a_time(shot):
    shot.write_text(SHOT.replace("background: black", "antialias: lots"))
    doc = Document.open(shot)
    doc.set("name", "other")
    doc.save()
    assert "still does not load" in doc.notes[0]
    assert "name: other" in shot.read_text()


def test_words_yaml_would_read_as_other_types_are_quoted(shot):
    doc = Document.open(shot)
    for word in ("off", "yes", "null", "1_0", "a: b"):
        doc.set("name", word)
        doc.save()
        assert load(shot).name == word


def test_unset(shot):
    doc = Document.open(shot)
    doc.unset("background")
    doc.save()
    assert "background" not in shot.read_text()
    with pytest.raises(EditError, match="no key 'background'"):
        doc.unset("background")


def test_a_scalar_has_no_keys_under_it(shot):
    with pytest.raises(EditError, match="background is 'black'"):
        Document.open(shot).set("background.top", "white")


def test_add_move_copy_remove_items_with_their_comments(shot):
    doc = Document.open(shot)
    assert doc.add("layers", {"type": "outline", "bounds": "domain"}) == 2
    doc.move("layers.outline", 0)
    doc.save()
    lines = [line for line in shot.read_text().splitlines() if line.startswith("  - ")]
    assert lines[0].startswith("  - {type: outline")
    assert lines[1].endswith("# the wake") and lines[2].endswith("# the cylinder")
    assert doc.copy("layers.body") == 3
    with pytest.raises(EditError, match="say which, as body:1 to body:2"):
        doc.remove("layers.body")
    doc.remove("layers.body:2")
    doc.remove("layers.slice")
    doc.save()
    assert [layer.name for layer in load(shot).layers] == ["outline", "body"]


def test_unknown_item_lists_what_there_is(shot):
    with pytest.raises(EditError, match="there are: slice, body"):
        Document.open(shot).remove("layers.iso")


def test_include_is_overridden_in_the_including_file(tmp_path, shot):
    style = tmp_path / "style.yml"
    style.write_text("background: navy\nantialias: fxaa\n")
    shot.write_text("include: style.yml\n" + SHOT.replace("background: black\n", ""))
    doc = Document.open(shot)
    assert doc.get("background") == "navy"
    with pytest.raises(EditError, match="comes from an included file"):
        doc.unset("background")
    doc.set("background", "white")
    doc.save()
    assert "overrides" in doc.notes[0] and load(shot).background == "white"
    assert style.read_text().startswith("background: navy")
    doc.unset("background")
    assert doc.get("background") == "navy" and "now the value" in doc.notes[-1]


def test_names_address_scenes_and_boxes(tmp_path):
    path = tmp_path / "film.yml"
    path.write_text("""\
output: f.mp4
scenes:
  - name: opening
    seconds: 2
    layout:
      boxes:
        - {name: title, text: Hello}
""")
    doc = Document.open(path)
    assert doc.kind == "film"
    doc.set("scenes.opening.layout.boxes.title.at", [0, 1])
    doc.copy("scenes.opening", name="closing")
    doc.save()
    assert doc.get("scenes.closing.layout.boxes.title.at") == [0, 1]


def test_kinds_and_keys():
    assert split("layers[1].field") == ["layers", "1", "field"]
    assert kind_of({"boxes": []}) == "layout"
    assert kind_of({"type": "map", "times": [0]}) == "panel"
    with pytest.raises(EditError):
        kind_of({"name": "x"})


def test_removing_the_last_item_leaves_valid_yaml(shot):
    doc = Document.open(shot)
    doc.remove("layers.slice")
    doc.remove("layers.body")
    assert doc.get("layers") == []
    with pytest.raises(ConfigError, match="at least 1"):
        doc.save()
    assert shot.read_text() == SHOT
    doc.add("layers", {"type": "outline"})
    doc.save()
    assert [layer.name for layer in load(shot).layers] == ["outline"]
