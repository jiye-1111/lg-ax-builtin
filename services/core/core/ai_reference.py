"""레퍼런스 사진 분석 모델 (docs/builtin-layout/PLAN.md Phase 5). 일반 대화(하우니)와 따로 둔다.

- 하우니 대화는 지금 규칙(정규식) 해석이라 이미지를 볼 수 없다. 그래서 사진 분석은 이 모듈이 따로 맡고, 모델은 .env로 바꾼다:
  REF_AI_PROVIDER (claude|openai, 비우면 키가 있는 쪽), REF_AI_MODEL (Claude), REF_AI_OPENAI_MODEL (OpenAI), REF_AI_TIMEOUT_S.
- 키는 서버 .env에만 있다. 웹에 키를 보내지 않는다. 구독 로그인 토큰으로 부르지 않는다 (CLAUDE.md).
- 결과는 recommender.style_ref.ReferenceAnalysis 스키마로만 받는다(구조화 출력 + 다시 검증). 치수·모델명·좌표는 스키마에 없어 받을 수 없다.
- 키가 없거나 실패하면 RefAIUnavailable / RefAIFailed. 기본 제공 레퍼런스(미리 분석한 JSON)와 규칙 추천은 이와 상관없이 돈다.
"""
from __future__ import annotations

import base64
import logging
import os

from recommender.style_ref import ReferenceAnalysis, validate

log = logging.getLogger(__name__)
PROMPT_VERSION = "ref-v1"
SYSTEM = """주방 인테리어 사진 한 장을 보고 구조적 특징을 스키마에 맞춰 적는다. 한국어로 짧게.
- 보이는 것만 적는다. 안 보이거나 확실하지 않으면 null / unknown으로 두고 unknownFields에 이름을 넣는다.
- 레이아웃은 사진에 보이는 벽 구성으로 고른다. 하나로 정할 수 없으면 alternatives에 가설을 넣고 confidence를 낮춘다.
- 치수, 제품 모델명, 급배수 위치, 설치 규격은 적지 않는다 (스키마에도 없다).
- 색은 사진에서 본 대표색을 #rrggbb로. 재질 종류(wood/matte/gloss/mirror/glass/stone)는 보이는 대로.
- referenceId는 주어진 값을, title은 특징을 한 줄로."""


class RefAIUnavailable(RuntimeError):
    pass


class RefAIFailed(RuntimeError):
    pass


def provider() -> str | None:
    has = {"claude": bool(os.getenv("ANTHROPIC_API_KEY")), "openai": bool(os.getenv("OPENAI_API_KEY"))}
    want = (os.getenv("REF_AI_PROVIDER") or "").strip().lower()
    if want in has and has[want]:
        return want
    return "claude" if has["claude"] else "openai" if has["openai"] else None


def status() -> dict:
    """화면에 보여 줄 분석 모델 상태 (키 값은 내보내지 않는다)."""
    p = provider()
    model = (os.getenv("REF_AI_MODEL") or "claude-opus-5-5") if p == "claude" else (os.getenv("REF_AI_OPENAI_MODEL") or "gpt-5-mini") if p else None
    return {"available": p is not None, "provider": p, "model": model, "prompt_version": PROMPT_VERSION, "chat_can_see_images": False,
            "note": "하우니 대화는 규칙 해석이라 사진을 볼 수 없어 사진 분석 모델을 따로 써요"}


def analyze(data: bytes, mime: str, ref_id: str, client=None) -> ReferenceAnalysis:
    p = "claude" if client is not None else provider()
    if p is None:
        raise RefAIUnavailable("사진 분석 모델이 설정되지 않았어요 (서버 .env에 API 키 필요). 기본 레퍼런스는 그대로 쓸 수 있어요")
    st = status()
    model = st["model"] or "claude-opus-5-5"
    b64 = base64.b64encode(data).decode()
    user = f"referenceId: {ref_id}"
    try:
        if p == "openai":
            import openai
            oc = openai.OpenAI(timeout=float(os.getenv("REF_AI_TIMEOUT_S", 60)), max_retries=1)
            r = oc.chat.completions.parse(model=model, response_format=ReferenceAnalysis, messages=[
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": [{"type": "text", "text": user}, {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}]}])
            out = r.choices[0].message.parsed
        else:
            if client is None:
                import anthropic
                client = anthropic.Anthropic(timeout=float(os.getenv("REF_AI_TIMEOUT_S", 60)), max_retries=1)
            r = client.beta.messages.parse(model=model, max_tokens=3000, system=SYSTEM, output_format=ReferenceAnalysis,
                                           messages=[{"role": "user", "content": [
                                               {"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}},
                                               {"type": "text", "text": user}]}])
            out = getattr(r, "parsed_output", None)
    except Exception as e:
        log.warning("레퍼런스 분석 실패: %s", e)
        raise RefAIFailed("사진을 분석하지 못했어요. 기본 레퍼런스나 규칙 추천은 그대로 쓸 수 있어요") from None
    if out is None:
        raise RefAIFailed("분석 결과가 비어 있어요")
    data = out.model_dump()
    data["referenceId"] = ref_id
    data["analyzed_by"] = {"source": "사진 분석", "model": model, "prompt_version": PROMPT_VERSION, "photo_checked": True}
    return validate(data)  # 다시 검증한 것만 넘긴다
