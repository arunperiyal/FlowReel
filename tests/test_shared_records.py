"""Tasks of one render add to the same ``.keys.json`` and ``.views.json`` at once, as
the tasks of a Slurm job array do; none may fail or lose another's entries."""
import multiprocessing as mp

from flowreel.scene.atomic import merge_json, read_json
from flowreel.scene.frame_views import DrawnView, load_views, save_views
from flowreel.scene.keys import KEY_FILE, KeyStore
from flowreel.scene.views import View

TASKS, FRAMES = 6, 40


def _put_keys(folder, task):
    store = KeyStore(folder)             # each task opened the folder before the others wrote
    for i in range(FRAMES):
        store.put(f"frame_{task * FRAMES + i:05d}.png", f"key{task}-{i}")


def _put_views(folder, task):
    view = View((0, 0, 10), (0, 0, 0), (0, 1, 0), 30.0, False, 1.0)
    for i in range(FRAMES):
        save_views(folder, {f"frame_{task * FRAMES + i:05d}.png": DrawnView(view, (64, 36), None)})


def _run(target, folder):
    ctx = mp.get_context("spawn")
    procs = [ctx.Process(target=target, args=(str(folder), t)) for t in range(TASKS)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(60)
    return [p.exitcode for p in procs]


def test_tasks_keep_each_others_keys(tmp_path):
    assert _run(_put_keys, tmp_path) == [0] * TASKS
    keys = read_json(tmp_path / KEY_FILE)
    assert len(keys) == TASKS * FRAMES
    assert keys["frame_00123.png"] == "key3-3"
    assert not [p for p in tmp_path.iterdir() if p.suffix == ".tmp"]


def test_tasks_keep_each_others_views(tmp_path):
    assert _run(_put_views, tmp_path) == [0] * TASKS
    assert len(load_views(tmp_path)) == TASKS * FRAMES


def test_a_store_sees_what_others_wrote_after_it_opened(tmp_path):
    early = KeyStore(tmp_path)
    KeyStore(tmp_path).put("frame_00001.png", "b")
    early.put("frame_00000.png", "a")
    assert read_json(tmp_path / KEY_FILE) == {"frame_00000.png": "a", "frame_00001.png": "b"}
    assert early.fresh(tmp_path / "frame_00000.png", "a") is False    # no such file drawn here


def test_merge_json_replaces_a_name_and_survives_a_bad_file(tmp_path):
    path = tmp_path / "r.json"
    path.write_text("{not json")
    assert merge_json(path, {"a": 1}) == {"a": 1}
    assert merge_json(path, {"a": 2, "b": 3}) == {"a": 2, "b": 3}
