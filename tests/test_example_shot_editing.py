"""examples/shot_editing/run.sh: a shot made and changed with commands only."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from flowreel.scene.shot import load

RUN = Path(__file__).parent.parent / "examples" / "shot_editing" / "run.sh"


@pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX shell")
def test_example_makes_and_previews_a_shot(tmp_path):
    env = {**os.environ, "FLOWREEL": f"{sys.executable} -m flowreel"}
    done = subprocess.run(["sh", str(RUN), str(tmp_path / "ex")], capture_output=True,
                          text=True, timeout=600, env=env, cwd=tmp_path)
    if done.returncode != 0 and ("OpenGL" in done.stderr or "EGL" in done.stderr):
        pytest.skip("off-screen rendering is not available")
    assert done.returncode == 0, done.stderr[-2000:]
    shot = load(tmp_path / "ex" / "shots" / "cylinder.yml")
    assert [layer.name for layer in shot.layers] == ["outline", "geometry"]
    assert shot.size == (640, 360)
    assert len(list((tmp_path / "ex" / "frames").glob("cylinder@*/*.png"))) == 3
