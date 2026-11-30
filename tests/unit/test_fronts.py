"""옆 장 손잡이 자리: 서버 계산(recommender.fronts)이 3D 그림(apps/web/js/cabinet.js layout)과 같은지 견준다."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from recommender.cabinet import normalize
from recommender.fronts import handles

ROOT = Path(__file__).resolve().parents[2]
CASES = [
    {"kind": "tall", "outer_mm": {"w": 600, "h": 2200, "d": 720}},
    {"kind": "tall", "outer_mm": {"w": 600, "h": 2200, "d": 600}, "parts": {"hinge": "l"}},
    {"kind": "tall", "outer_mm": {"w": 800, "h": 2200, "d": 600}, "parts": {"doors": 0}},
    {"kind": "tall", "outer_mm": {"w": 600, "h": 2200, "d": 600}, "parts": {"style": "pullout"}},
    {"kind": "base", "outer_mm": {"w": 600, "h": 910, "d": 600}, "parts": {"style": "drawer"}},
    {"kind": "base", "outer_mm": {"w": 400, "h": 910, "d": 600}, "parts": {"filler_l": 40}},
    {"kind": "glass_tall", "outer_mm": {"w": 600, "h": 2080, "d": 400}},
    {"kind": "sink", "outer_mm": {"w": 800, "h": 910, "d": 600}},
    {"kind": "drawer", "outer_mm": {"w": 600, "h": 850, "d": 600}},
    {"kind": "pantry", "outer_mm": {"w": 600, "h": 2100, "d": 600}},
    {"kind": "tall", "outer_mm": {"w": 600, "h": 2200, "d": 600}, "finish": {"handle": "push"}},
]
JS = """
import { layout } from "%s";
const cases = JSON.parse(process.argv[2]);
console.log(JSON.stringify(cases.map((c) => {
  const L = layout(c).parts;
  const hs = L.filter((p) => p.role === "handle").map((p) => [p.box[0], p.box[3]]);
  const fr = L.filter((p) => p.role === "front" || p.role === "frame").map((p) => p.box[5]);
  return { hs, z: fr.length ? Math.max(...fr) : null };
})));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node가 없어요")
def test_handle_positions_match_3d_drawing(tmp_path):
    cfgs = [normalize(c) for c in CASES]
    js = tmp_path / "h.mjs"
    js.write_text(JS % (ROOT / "apps/web/js/cabinet.js").as_uri(), encoding="utf-8")
    got = json.loads(subprocess.run(["node", str(js), json.dumps(cfgs)], capture_output=True, text=True, check=True).stdout)
    for cfg, g in zip(cfgs, got):
        mine = handles(cfg)
        assert mine["known"]
        want = sorted({(round(a, 1), round(b, 1)) for a, b in g["hs"]})
        assert sorted({(h["x0"], h["x1"]) for h in mine["handles"]}) == want, cfg["kind"]
        if g["z"] is not None:
            assert mine["z"] == pytest.approx(g["z"], abs=0.5), cfg["kind"]
