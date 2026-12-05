"""flowreel shot new, list, show, set, unset, layer: on a project of one geometry tag."""
import pytest

from flowreel.scene.shot import load

from cli_harness import Shell
from tag_fixture import tag_project


@pytest.fixture
def sh(tmp_path, monkeypatch):
    tag_project(tmp_path, "g")
    monkeypatch.chdir(tmp_path)
    return Shell(tmp_path / "store")


def ok(sh, line):
    status, out, err = sh.run(line)
    assert status == 0, err
    return out


def test_new_list_show(sh, tmp_path):
    ok(sh, "shot new wake --layers outline,body")
    shot = load(tmp_path / "shots" / "wake.yml")
    assert shot.source[1] == "g" and [x.name for x in shot.layers] == ["outline", "body"]
    assert "wake" in ok(sh, "shot list") and "[outline, body]" in ok(sh, "shot list")
    out = ok(sh, "shot show wake")
    assert "antialias: ssaa  (default)" in out and "background: black\n" in out
    assert "  1  body" in out
    assert "Using shot" in ok(sh, "use shot:shots/wake.yml; shot show")


def test_new_refuses_to_overwrite_and_unknown_things(sh):
    ok(sh, "shot new wake")
    for line, words in (("shot new wake", "exists"),
                        ("shot new b --source nope", "nope"),
                        ("shot new c --layers wings", "unknown layer type"),
                        ("shot new ../d", "plain file name"),
                        ("shot show nothing", "no shot")):
        status, _, err = sh.run(line)
        assert status and words in err, (line, err)


def test_set_and_unset(sh, tmp_path):
    ok(sh, "shot new wake --layers outline,body")
    path = tmp_path / "shots" / "wake.yml"
    ok(sh, "shot set wake background=white time.frames=10 'size=[320, 180]'")
    shot = load(path)
    assert shot.background == "white" and shot.size == (320, 180)
    ok(sh, "use shot:shots/wake.yml; shot set background=#101418 layers.outline.width=3")
    assert load(path).background == "#101418" and "# drawn bottom first" in path.read_text()
    ok(sh, "shot unset wake background")
    assert load(path).background == "black" and "background" not in path.read_text()


def test_a_bad_change_leaves_the_file(sh, tmp_path):
    ok(sh, "shot new wake")
    path = tmp_path / "shots" / "wake.yml"
    before = path.read_text()
    for line, words in (("shot set wake background=white antialias=lots", "antialias"),
                        ("shot set wake colour", "KEY=VALUE"),
                        ("shot set background=white", "which shot"),
                        ("shot unset wake lights", "no key")):
        status, _, err = sh.run(line)
        assert status and words in err, (line, err)
    assert path.read_text() == before


def kinds(path):
    return [layer.name for layer in load(path).layers]


def test_layers(sh, tmp_path):
    ok(sh, "shot new wake --layers body")
    path = tmp_path / "shots" / "wake.yml"
    ok(sh, "shot layer add wake outline width=2 'colour=#8899aa'")
    ok(sh, "shot layer add wake outline --at 0")
    assert kinds(path) == ["outline", "body", "outline"]
    assert "outline:2" in ok(sh, "shot layer list wake")
    ok(sh, "shot layer set wake outline:2 width=5")
    assert "width: 5" in path.read_text()
    ok(sh, "shot layer unset wake outline:2 width")
    ok(sh, "shot layer move wake body first")
    assert kinds(path) == ["body", "outline", "outline"]
    ok(sh, "use shot:shots/wake.yml; shot layer remove outline:1; shot layer move body last")
    assert kinds(path) == ["outline", "body"]
    assert "outline" in ok(sh, "shot layer types") and "width:" in ok(sh, "shot layer types outline")


def test_layer_errors_leave_the_file(sh, tmp_path):
    ok(sh, "shot new wake --layers body")
    path = tmp_path / "shots" / "wake.yml"
    before = path.read_text()
    for line, words in (("shot layer add wake wings", "wings"),
                        ("shot layer add wake outline widht=2", "did you mean 'width'"),
                        ("shot layer remove wake body", "at least 1"),
                        ("shot layer set wake iso level=1", "there are: body"),
                        ("shot layer move wake body middle", "not a position"),
                        ("shot layer remove wake", "expected LAYER"),
                        ("shot layer types wings", "unknown layer type")):
        status, _, err = sh.run(line)
        assert status and words in err, (line, err)
    assert path.read_text() == before
