"""저장본 이름 뒤 조사 (apps/web/js/josa.js). ‘테스트용’로 → ‘테스트용’으로처럼 받침에 맞춘다."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JS = ROOT / "apps/web/js/josa.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node 없음")


def josa(cases):
    code = f"""
import {{ josa }} from {json.dumps(JS.as_uri())};
console.log(JSON.stringify({json.dumps(cases)}.map(([w, p]) => josa(w, p))));
"""
    r = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(r.stdout)


def test_follows_final_consonant():
    assert josa([["테스트용", "으로"], ["화이트 주방", "으로"], ["주방 1안", "으로"], ["다크 주방 2", "으로"]]) == ["으로", "으로", "으로", "로"]
    # ㄹ 받침은 '로' (서울로), 숫자 1·7·8도 ㄹ
    assert josa([["거실 타일", "으로"], ["저장 1", "으로"], ["저장 3", "으로"]]) == ["로", "로", "으로"]
    assert josa([["테스트용", "을"], ["저장 2", "을"], ["저장 1", "을"]]) == ["을", "를", "을"]
    assert josa([["테스트용", "은"], ["화이트", "은"]]) == ["은", "는"]


def test_unknown_ending_uses_both_forms():
    assert josa([["Plan B", "을"], ["Kitchen", "으로"]]) == ["을(를)", "(으)로"]
