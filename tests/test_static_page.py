"""docs/index.html is the hosted click-through demo. It is generated, so it
goes stale silently whenever static/ or the pipeline changes. This rebuilds it
and fails if the committed copy differs (timestamps aside).

Fix a failure with:  python -m scripts.build_static
"""
import re
import subprocess
import sys

from app import store

STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?")


def test_static_demo_is_up_to_date(tmp_path):
    out = tmp_path / "index.html"
    subprocess.run([sys.executable, "-m", "scripts.build_static", str(out)], cwd=store.ROOT, check=True,
                   capture_output=True, env={"PATH": "", "RUNTIME_DIR": str(tmp_path / "rt")})
    fresh = STAMP.sub("T", out.read_text(encoding="utf-8"))
    committed = STAMP.sub("T", (store.ROOT / "docs" / "index.html").read_text(encoding="utf-8"))
    same = fresh == committed          # a bool: pytest would otherwise diff two 800 KB strings
    assert same, "docs/index.html is stale: run python -m scripts.build_static"
