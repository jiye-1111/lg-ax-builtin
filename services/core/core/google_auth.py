"""구글 로그인 확인. 웹이 받은 구글 ID 토큰(credential)을 구글 tokeninfo로 확인한다.

tokeninfo가 서명·만료를 보고, 여기서는 받는 쪽(aud)이 우리 클라이언트 ID인지,
발급자가 구글인지, 이메일이 확인된 것인지 본다. 클라이언트 ID는 서버 .env의 GOOGLE_CLIENT_ID.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

TOKENINFO = "https://oauth2.googleapis.com/tokeninfo"
ISSUERS = ("accounts.google.com", "https://accounts.google.com")
TIMEOUT = 8


class GoogleError(Exception):
    """구글 토큰이 틀렸거나 확인을 못 함"""


def client_id() -> str | None:
    return os.getenv("GOOGLE_CLIENT_ID", "").strip() or None


def fetch_tokeninfo(credential: str) -> dict:
    url = TOKENINFO + "?" + urllib.parse.urlencode({"id_token": credential})
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise GoogleError("구글 로그인 정보가 맞지 않아요. 다시 시도해 주세요") from e
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise GoogleError("구글에 확인하지 못했어요. 잠시 뒤 다시 시도해 주세요") from e


def verify(credential: str) -> dict:
    """확인된 구글 계정 정보 {sub, email, name}. 틀리면 GoogleError."""
    cid = client_id()
    info = fetch_tokeninfo(credential)
    if not cid or info.get("aud") != cid:
        raise GoogleError("이 서비스용 구글 로그인이 아니에요")
    if info.get("iss") not in ISSUERS:
        raise GoogleError("구글이 발급한 로그인이 아니에요")
    if str(info.get("email_verified")).lower() != "true" or not info.get("email") or not info.get("sub"):
        raise GoogleError("구글에서 확인된 이메일이 없어요")
    email = info["email"].strip().lower()
    return {"sub": str(info["sub"]), "email": email, "name": (info.get("name") or email.split("@")[0]).strip()[:40]}
