"""도면 읽기: 그림을 AI에 넘기는 모양과 실패했을 때 하는 말."""
from types import SimpleNamespace

import pytest

from core.plan_read import PlanReadError, read_plan
from worker.plan_room import PlanRead, PlanWall

PLAN = PlanRead(readable=True, scale_from="dimensions", walls=[PlanWall(x1=0, y1=0, x2=3000, y2=0)])


class FakeOpenAI:
    def __init__(self, parsed=PLAN, refusal=None, boom=False):
        self.sent, self._parsed, self._refusal, self._boom = None, parsed, refusal, boom
        self.chat = SimpleNamespace(completions=SimpleNamespace(parse=self._parse))

    def _parse(self, **kw):
        if self._boom:
            raise RuntimeError("timeout")
        self.sent = kw
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=self._parsed, refusal=self._refusal))])


class FakeClaude:
    def __init__(self):
        self.sent = None
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **kw):
        self.sent = kw
        return SimpleNamespace(stop_reason="end_turn", parsed_output=PLAN)


def test_image_goes_to_openai_as_a_data_url():
    c = FakeOpenAI()
    assert read_plan(b"\x89PNG", "image/png", "a.png", client=c, provider="openai") == PLAN
    part = c.sent["messages"][1]["content"][0]
    assert part["type"] == "image_url" and part["image_url"]["url"].startswith("data:image/png;base64,")
    assert c.sent["response_format"] is PlanRead


def test_pdf_goes_as_a_file():
    c = FakeOpenAI()
    read_plan(b"%PDF", "application/pdf", "집.pdf", client=c, provider="openai")
    part = c.sent["messages"][1]["content"][0]
    assert part["type"] == "file" and part["file"]["filename"] == "집.pdf"
    k = FakeClaude()
    read_plan(b"%PDF", "application/pdf", "집.pdf", client=k, provider="claude")
    assert k.sent["messages"][0]["content"][0]["type"] == "document"


def test_image_goes_to_claude_as_base64():
    k = FakeClaude()
    assert read_plan(b"\xff\xd8", "image/jpeg", client=k, provider="claude") == PLAN
    src = k.sent["messages"][0]["content"][0]["source"]
    assert src["media_type"] == "image/jpeg" and src["type"] == "base64"


@pytest.mark.parametrize("client", [FakeOpenAI(boom=True), FakeOpenAI(parsed=None), FakeOpenAI(refusal="no")])
def test_failures_become_a_plain_message(client):
    with pytest.raises(PlanReadError) as e:
        read_plan(b"x", "image/png", client=client, provider="openai")
    assert "도면" in str(e.value) and "timeout" not in str(e.value)


def test_without_a_key_it_says_to_use_a_scan(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(PlanReadError, match="스캔"):
        read_plan(b"x", "image/png")


# ---- 한 번 더 보기: 읽은 결과를 그림으로 다시 그려 도면과 같이 보여 주고, 빠진 것을 채운 결과를 받는다 ----
def box(w=6000, d=4000, **kw):
    pts = [(0, 0), (w, 0), (w, d), (0, d)]
    return PlanRead(readable=True, scale_from="dimensions",
                    walls=[PlanWall(x1=a[0], y1=a[1], x2=b[0], y2=b[1]) for a, b in zip(pts, pts[1:] + pts[:1])], **kw)


class TwoAnswers:
    """첫 번째는 처음 읽은 것, 두 번째는 다시 보고 고친 것"""

    def __init__(self, first, second):
        self.calls, self._answers = [], [first, second]
        self.chat = SimpleNamespace(completions=SimpleNamespace(parse=self._parse))

    def _parse(self, **kw):
        self.calls.append(kw)
        a = self._answers[len(self.calls) - 1]
        if isinstance(a, Exception):
            raise a
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=a, refusal=None))])


@pytest.fixture
def review(monkeypatch):
    monkeypatch.setenv("PLAN_AI_REVIEW", "1")


def test_second_look_gets_the_plan_the_sketch_and_the_first_reading(review):
    from worker.plan_room import PlanOpening

    better = box(openings=[PlanOpening(type="window", wall=0, offset_mm=1000, width_mm=1500)])
    c = TwoAnswers(box(), better)
    assert read_plan(b"\x89PNG", "image/png", "a.png", client=c, provider="openai") == better
    parts = c.calls[1]["messages"][1]["content"]
    assert [p["type"] for p in parts] == ["image_url", "image_url", "text"]
    assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert '"walls"' in parts[2]["text"]


def test_a_worse_second_look_is_thrown_away(review):
    first = box()
    for bad in (PlanRead(readable=False, scale_from="none"), box(w=600), box(w=12000),
                PlanRead(readable=True, scale_from="dimensions", walls=first.walls[:1]), RuntimeError("timeout"), None):
        c = TwoAnswers(first, bad)
        assert read_plan(b"x", "image/png", client=c, provider="openai") == first


def test_second_look_is_off_unless_the_server_turns_it_on(monkeypatch):
    monkeypatch.delenv("PLAN_AI_REVIEW", raising=False)
    c = TwoAnswers(box(), box(w=6100))
    assert read_plan(b"x", "image/png", client=c, provider="openai") == box() and len(c.calls) == 1


def test_unreadable_first_look_is_not_checked_again(review):
    c = TwoAnswers(PlanRead(readable=False, reason="사진이에요", scale_from="none"), box())
    assert read_plan(b"x", "image/png", client=c, provider="openai").readable is False and len(c.calls) == 1


def test_sketch_is_a_png_with_every_wall():
    from io import BytesIO

    from PIL import Image

    from core.plan_read import plan_sketch

    im = Image.open(BytesIO(plan_sketch(box())))
    assert im.format == "PNG" and min(im.size) >= 400
    assert im.convert("L").getextrema()[0] < 60  # 벽 선이 그려져 있다


def test_asking_about_the_scale_gets_a_go_ahead_and_one_more_try(monkeypatch):
    monkeypatch.delenv("PLAN_AI_TILES", raising=False)
    asks = PlanRead(readable=False, scale_from="none",
                    reason="치수 숫자가 보이지 않아요. 문 하나를 900mm로 가정해도 괜찮을지 확인해 주세요.")
    c = TwoAnswers(asks, box().model_copy(update={"scale_from": "door_width"}))
    out = read_plan(b"x", "application/pdf", client=c, provider="openai")
    assert out.readable and len(c.calls) == 2
    assert "900" in c.calls[1]["messages"][1]["content"][-1]["text"]


# ---- 빠르게: 되묻지 않게 처음부터 어림해도 된다고 말하고, 같은 도면은 다시 읽지 않는다 ----
def test_first_ask_already_says_go_ahead_with_door_width():
    c = FakeOpenAI()
    read_plan(b"\x89PNG", "image/png", "a.png", client=c, provider="openai")
    ask = c.sent["messages"][1]["content"][-1]["text"]
    assert "900" in ask and "되묻지" in ask


def test_same_plan_is_read_once(monkeypatch):
    from core import plan_read

    plan_read.READ_CACHE.clear()
    calls = []
    monkeypatch.setattr(plan_read, "read_plan", lambda data, *a, **k: calls.append(data) or box())
    first = plan_read.read_plan_cached(b"plan-a", "image/png", "a.png")
    again = plan_read.read_plan_cached(b"plan-a", "image/png", "다른이름.png")
    assert first == again == box() and calls == [b"plan-a"]
    again.walls.clear()  # 받은 쪽이 고쳐도 저장해 둔 것은 그대로
    assert plan_read.read_plan_cached(b"plan-a", "image/png").walls
    plan_read.read_plan_cached(b"plan-b", "image/png")
    assert calls == [b"plan-a", b"plan-b"]


def test_failed_or_unreadable_plans_are_not_kept(monkeypatch):
    from core import plan_read

    plan_read.READ_CACHE.clear()
    answers = [PlanReadError("멈췄어요"), PlanRead(readable=False, reason="사진", scale_from="none"), box()]

    def fake(*a, **k):
        x = answers.pop(0)
        if isinstance(x, Exception):
            raise x
        return x

    monkeypatch.setattr(plan_read, "read_plan", fake)
    with pytest.raises(PlanReadError):
        plan_read.read_plan_cached(b"p", "image/png")
    assert plan_read.read_plan_cached(b"p", "image/png").readable is False
    assert plan_read.read_plan_cached(b"p", "image/png") == box() and not answers


def test_openai_thinks_low_by_default(monkeypatch):
    # medium은 실제 도면에서 90초를 넘겨 시간 초과가 났다. low는 20~56초에 치수가 같게 나왔다
    monkeypatch.delenv("PLAN_AI_OPENAI_EFFORT", raising=False)
    c = FakeOpenAI()
    read_plan(b"\x89PNG", "image/png", "a.png", client=c, provider="openai")
    assert c.sent.get("reasoning_effort", "low") == "low"


def test_a_timeout_is_not_tried_again(monkeypatch):
    # 시간 초과 뒤 한 번 더 기다리면 3분이 지나서야 실패를 알린다
    from core import plan_read

    made = {}

    class Client:
        def __init__(self, **kw):
            made.update(kw)
            self.chat = FakeOpenAI(boom=True).chat

    import openai
    monkeypatch.setattr(openai, "OpenAI", Client)
    with pytest.raises(PlanReadError):
        plan_read.read_plan(b"x", "image/png", provider="openai")
    assert made["max_retries"] == 0 and made["timeout"] == plan_read.TIMEOUT_S


def test_default_timeout_waits_long_enough_for_low(monkeypatch):
    # low도 56초까지 걸렸다. 서버 .env에 값이 없으면 120초를 기다린다 (테스트 PC의 .env 값과 상관없이)
    import importlib

    from core import plan_read

    monkeypatch.delenv("PLAN_AI_TIMEOUT_S", raising=False)
    try:
        assert importlib.reload(plan_read).TIMEOUT_S == 120
    finally:
        monkeypatch.undo()
        importlib.reload(plan_read)


@pytest.mark.parametrize("reason", ["실제 크기를 mm 단위로 정할 근거가 없어요", "문 하나를 기준으로 가정해도 될지 알려 주세요", "축척을 어림할 수 없어요"])
def test_other_ways_of_asking_about_size_also_get_a_go_ahead(monkeypatch, reason):
    # 서버에서 같은 도면을 다섯 번 읽었더니 두 번은 크기를 되묻는 말로 끝났다
    monkeypatch.delenv("PLAN_AI_TILES", raising=False)
    asks = PlanRead(readable=False, scale_from="none", reason=reason)
    c = TwoAnswers(asks, box().model_copy(update={"scale_from": "door_width"}))
    assert read_plan(b"x", "image/png", client=c, provider="openai").readable and len(c.calls) == 2


def test_giving_up_because_the_plan_is_complicated_gets_one_more_try(monkeypatch):
    # 서버에서 실제 도면을 low로 읽었을 때 "벽이 복잡하고 시작점이 명확하지 않아 좌표화하기 어렵다"며 손을 놓았다
    monkeypatch.delenv("PLAN_AI_TILES", raising=False)
    gave_up = PlanRead(readable=False, scale_from="dimensions",
                       reason="도면의 내부 벽과 문·창의 분할이 매우 복잡하고 일부 벽의 중심선 위치가 명확하지 않아 좌표화하기 어렵습니다.")
    c = TwoAnswers(gave_up, box())
    assert read_plan(b"x", "image/png", client=c, provider="openai").readable and len(c.calls) == 2
    assert "대략" in c.calls[1]["messages"][1]["content"][-1]["text"]


def test_complicated_plans_are_not_a_reason_to_stop():
    from core.plan_read import SYSTEM

    assert "복잡" in SYSTEM and "readable=false로 하지 않는다" in SYSTEM


@pytest.mark.parametrize("reason", ["평면도가 아닌 사진이라 벽 좌표를 정할 수 없습니다",
                                    "너무 흐려서 벽을 알아보기 어렵습니다",
                                    "이미지 크기가 작아 정확히 볼 수 없습니다",
                                    "제품 사진이라 도면이 아니에요"])
def test_not_a_plan_or_blurry_is_not_asked_again(monkeypatch, reason):
    # 다시 물으면 '어림해도 된다'는 말에 없는 벽을 지어내서 집을 만들어 버린다
    monkeypatch.delenv("PLAN_AI_TILES", raising=False)
    c = TwoAnswers(PlanRead(readable=False, scale_from="none", reason=reason), box())
    assert read_plan(b"x", "image/png", client=c, provider="openai").readable is False and len(c.calls) == 1
