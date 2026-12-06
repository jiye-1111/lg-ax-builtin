"""FastAPI 백엔드 (기획 §6.1 api). 웹 정적 파일도 함께 서빙한다 (plan.md ADR-8)."""
from __future__ import annotations

import mimetypes
import os
import secrets
import time
from collections import defaultdict, deque
from functools import lru_cache
from typing import Annotated, Literal, Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from core import config
from core.decor import decor_items
from core import google_auth
from core.accounts import AuthError, Conflict, Forbidden, NeedInfo, is_approved_tech
from core.service import Invalid, NotFound, Service
from core.progress import job_id
from core.photoreal import Unavailable
from core.service_photoreal import TooMany
from recommender.finder import Conditions

WEB_DIR = config.ROOT / "apps" / "web"
# Windows 레지스트리에 따라 .js가 text/plain으로 잡히면 모듈 스크립트가 안 뜬다. 웹앱 매니페스트도 함께 지정.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("application/manifest+json", ".webmanifest")
MAX_UPLOAD = int(os.getenv("MAX_UPLOAD_MB", 200)) * 1024 * 1024


@lru_cache
def get_service() -> Service:
    return Service()


app = FastAPI(title="LG 빌트인 공간 설계 (시연)", version="0.1.0")


def cors_origins() -> list[str]:
    """웹을 다른 주소(Cloudflare Pages 등)에 올렸을 때 API를 불러도 되는 웹 주소. 쉼표로 구분, 비우면 CORS 안 씀."""
    return [o.strip().rstrip("/") for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]


@app.middleware("http")
async def _no_sniff(request, call_next):
    # 올린 파일을 브라우저가 내용으로 짐작해 다른 종류(HTML 등)로 열지 않게
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    return resp


@app.exception_handler(NotFound)
async def _nf(_, e):
    return JSONResponse({"detail": str(e).strip("'")}, status_code=404)


@app.exception_handler(Invalid)
async def _inv(_, e):
    return JSONResponse({"detail": str(e)}, status_code=422)


@app.exception_handler(KeyError)
async def _ke(_, e):
    return JSONResponse({"detail": f"찾을 수 없음: {e}"}, status_code=404)


@app.exception_handler(AuthError)
async def _auth(_, e):
    return JSONResponse({"detail": str(e) or "로그인이 필요합니다"}, status_code=401,
                        headers={"WWW-Authenticate": "Bearer"})


@app.exception_handler(Forbidden)
async def _forbidden(_, e):
    return JSONResponse({"detail": str(e) or "권한이 없습니다"}, status_code=403)


@app.exception_handler(Unavailable)
async def _unavail(_, e):
    return JSONResponse({"detail": str(e)}, status_code=503)


@app.exception_handler(TooMany)
async def _toomany(_, e):
    return JSONResponse({"detail": str(e)}, status_code=429)


@app.exception_handler(Conflict)
async def _conflict(_, e):
    return JSONResponse({"detail": str(e)}, status_code=409)


S = Depends(get_service)

from . import gate  # noqa: E402

gate.install(app, get_service)  # 집을 바꾸는 요청은 그 집 링크를 가진 사람만 (지예, 2026-12-04)

# CORS는 맨 마지막에 붙여 가장 바깥에 둔다: 문지기가 바로 돌려주는 403·429에도 CORS 헤더가 붙어야
# 웹(다른 사이트)에서 'Failed to fetch' 대신 그 문장이 보인다
if cors_origins():
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins(),
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["content-type", "authorization", "x-share-token"],
        max_age=600,
    )


# ---------- 로그인 ----------
# 웹(housetwin.pages.dev)과 API가 다른 사이트라서 쿠키 대신 Authorization: Bearer 토큰을 쓴다.
def _bearer(authorization: Optional[str]) -> Optional[str]:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


def optional_user(authorization: Optional[str] = Header(None), s: Service = S) -> Optional[dict]:
    return s.accounts.user_for_token(_bearer(authorization))


def current_user(u: Optional[dict] = Depends(optional_user)) -> dict:
    if u is None:
        raise AuthError("로그인이 필요합니다")
    return u


def technician_user(u: dict = Depends(current_user)) -> dict:
    if not is_approved_tech(u):
        raise Forbidden("승인된 기사 계정만 볼 수 있어요" if u["role"] == "technician" else "기사 전용 화면입니다")
    return u


def admin_user(u: dict = Depends(current_user)) -> dict:
    if u["role"] != "admin":
        raise Forbidden("관리자만 할 수 있어요")
    return u


ME, ME_OPT, TECH, ADMIN = Depends(current_user), Depends(optional_user), Depends(technician_user), Depends(admin_user)

# 비밀번호 대입 막기: 10분 동안 같은 이메일로 5번, 같은 IP에서 20번 틀리면 잠깐 막는다
# (강의실처럼 여러 명이 같은 공유기를 쓰면 IP가 같아서 IP 쪽은 넉넉하게)
LOGIN_WINDOW_S = 600
LOGIN_MAX_FAILS = {"e": 5, "ip": 20}
_fails: dict[str, deque] = defaultdict(deque)


def reset_login_limits() -> None:
    _fails.clear()


def _limited(keys: list[str]) -> bool:
    cut = time.monotonic() - LOGIN_WINDOW_S
    for k in keys:
        q = _fails[k]
        while q and q[0] < cut:
            q.popleft()
        if len(q) >= LOGIN_MAX_FAILS[k.split(":", 1)[0]]:
            return True
    return False


class SignupIn(BaseModel):
    model_config = {"extra": "forbid"}
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=40)
    role: str = Field(pattern=r"^(customer|technician)$")
    phone: Optional[str] = Field(None, max_length=30)
    center: Optional[str] = Field(None, max_length=60)
    employee_no: Optional[str] = Field(None, max_length=30)


class LoginIn(BaseModel):
    model_config = {"extra": "forbid"}
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class GoogleIn(BaseModel):
    model_config = {"extra": "forbid"}
    credential: str = Field(min_length=10, max_length=4096)
    role: str = Field("customer", pattern=r"^(customer|technician)$")
    phone: Optional[str] = Field(None, max_length=30)
    center: Optional[str] = Field(None, max_length=60)
    employee_no: Optional[str] = Field(None, max_length=30)


class TechStatusIn(BaseModel):
    model_config = {"extra": "forbid"}
    status: str = Field(pattern=r"^(pending|approved|suspended|rejected)$")


class ClaimIn(BaseModel):
    model_config = {"extra": "forbid"}
    share_token: str = Field(min_length=1, max_length=64)


class SaveIn(BaseModel):
    model_config = {"extra": "forbid"}
    kind: str = Field("manual", pattern=r"^(manual|auto)$")
    label: Optional[str] = Field(None, max_length=60)
    save_id: Optional[str] = Field(None, min_length=1, max_length=120, pattern=r"^[\w.\-]+$")  # 있으면 그 저장본에 덮어쓰기


@app.post("/api/auth/signup", status_code=201)
def signup(body: SignupIn, s: Service = S):
    try:
        token, user = s.accounts.signup(body.email, body.password, body.name, body.role, body.phone, body.center,
                                        body.employee_no)
    except (ValueError, TypeError) as e:
        raise HTTPException(422, str(e))
    return {"token": token, "user": user}


@app.post("/api/auth/login")
def login(body: LoginIn, request: Request, s: Service = S):
    keys = [f"e:{body.email.strip().lower()}", f"ip:{request.client.host if request.client else '-'}"]
    if _limited(keys):
        raise HTTPException(429, "로그인 시도가 너무 많아요. 10분 뒤에 다시 해 주세요")
    try:
        token, user = s.accounts.login(body.email, body.password)
    except AuthError:
        for k in keys:
            _fails[k].append(time.monotonic())
        raise
    return {"token": token, "user": user}


@app.get("/api/auth/google/config")
def google_config():
    """웹이 구글 버튼을 그릴 때 쓰는 클라이언트 ID(공개값). 없으면 버튼을 숨긴다."""
    return {"client_id": google_auth.client_id()}


@app.post("/api/auth/google")
async def google_login(body: GoogleIn, request: Request, s: Service = S):
    if not google_auth.client_id():
        raise HTTPException(503, "구글 로그인이 아직 설정되지 않았어요")
    keys = [f"ip:{request.client.host if request.client else '-'}"]
    if _limited(keys):
        raise HTTPException(429, "로그인 시도가 너무 많아요. 10분 뒤에 다시 해 주세요")
    try:
        g = await run_in_threadpool(google_auth.verify, body.credential)
    except google_auth.GoogleError as e:
        for k in keys:
            _fails[k].append(time.monotonic())
        raise AuthError(str(e))
    try:
        token, user = s.accounts.google_login(g, body.role, body.phone, body.center, body.employee_no)
    except NeedInfo as e:
        raise HTTPException(428, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"token": token, "user": user}


@app.post("/api/auth/logout", status_code=204)
def logout(authorization: Optional[str] = Header(None), s: Service = S):
    tok = _bearer(authorization)
    if tok:
        s.accounts.logout(tok)


@app.get("/api/auth/me")
def me(u: dict = ME):
    return u


@app.get("/api/me/projects")
def my_projects(u: dict = ME, s: Service = S):
    return s.my_projects(u)


@app.get("/api/admin/technicians")
def admin_technicians(_: dict = ADMIN, s: Service = S):
    return s.accounts.technicians()


@app.patch("/api/admin/technicians/{uid}")
def admin_set_technician(uid: str, body: TechStatusIn, _: dict = ADMIN, s: Service = S):
    return s.accounts.set_technician_status(uid, body.status)


@app.post("/api/projects/{pid}/claim")
def claim_project(pid: str, body: ClaimIn, u: dict = ME, s: Service = S):
    return s.claim_project(pid, u, body.share_token)


@app.get("/api/projects/{pid}/saves")
def list_saves(pid: str, u: dict = ME, s: Service = S):
    return s.list_saves(pid, u)


@app.post("/api/projects/{pid}/saves", status_code=201)
def save_project(pid: str, body: SaveIn, u: dict = ME, s: Service = S):
    return s.save_snapshot(pid, u, body.kind, body.label, body.save_id)


@app.post("/api/projects/{pid}/saves/{sid}/restore")
def restore_save(pid: str, sid: str, u: dict = ME, s: Service = S):
    return s.restore_save(pid, sid, u)


@app.delete("/api/projects/{pid}/saves/{sid}", status_code=204)
def delete_save(pid: str, sid: str, u: dict = ME, s: Service = S):
    s.delete_save(pid, sid, u)


# ---------- 입력 모델 ----------
class RequestIn(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    contact: str = Field(min_length=1, max_length=50)
    address: str = Field(min_length=1, max_length=200)
    preferred_at: Optional[str] = None


class MeasureIn(BaseModel):
    length_m: Optional[float] = None
    height_m: Optional[float] = None
    depth_m: Optional[float] = None
    by: str = "technician"
    confirm: bool = False  # 스캔과 30% 넘게 다를 때 '이 벽이 맞다'고 한 번 더 누른 것


class ZoneIn(BaseModel):
    purpose: str = Field(pattern=r"^[a-z_]{2,30}$")
    polygon_m: list[tuple[float, float]] = Field(min_length=3, max_length=64)
    wall_ids: Optional[list[str]] = None
    name: Optional[str] = None


class ZonePatch(BaseModel):
    purpose: Optional[str] = None
    polygon_m: Optional[list[tuple[float, float]]] = None
    wall_ids: Optional[list[str]] = None
    name: Optional[str] = None


class StyleIn(BaseModel):
    prompt: Optional[str] = None
    palette: Optional[list[str]] = None
    materials: Optional[list[str]] = None
    zone_id: Optional[str] = None


class MaterialIn(BaseModel):
    target: str
    hex_color: str
    finish: Optional[str] = None
    wall_id: Optional[str] = None


class PlaceIn(BaseModel):
    """zone_id를 주면 영역 안 자동 배치, center_xz를 주면 그 자리에 놓기."""
    model_config = {"extra": "forbid"}
    sku: str
    zone_id: Optional[str] = None
    center_xz: Optional[list[float]] = Field(None, min_length=2, max_length=2)
    yaw_rad: float = 0.0
    snap: bool = True
    color: Optional[str] = None
    size_m: Optional[list[float]] = Field(None, min_length=3, max_length=3, description="꾸미기 가구 크기 (m, 폭·높이·깊이)")
    base_m: Optional[float] = Field(None, ge=0, le=10, description="벽걸이 제품을 거는 높이 (바닥에서 밑면까지, m)")
    slot: bool = Field(True, description="빌트인을 가까운 장 줄에 끼워 넣기 (겹친 장은 칸을 내준다)")


class PoseIn(BaseModel):
    model_config = {"extra": "forbid"}
    sku: str
    center_xz: list[float] = Field(min_length=2, max_length=2)
    yaw_rad: float = 0.0
    snap: bool = True
    placement_id: Optional[str] = None
    size_m: Optional[list[float]] = Field(None, min_length=3, max_length=3, description="꾸미기 가구 크기 (m, 폭·높이·깊이)")
    base_m: Optional[float] = Field(None, ge=0, le=10, description="벽걸이 제품을 거는 높이 (바닥에서 밑면까지, m)")
    slot: bool = Field(True, description="빌트인을 가까운 장 줄에 끼워 넣기 (겹친 장은 칸을 내준다)")


class MoveIn(BaseModel):
    model_config = {"extra": "forbid"}
    center_xz: Optional[list[float]] = Field(None, min_length=2, max_length=2)
    yaw_rad: Optional[float] = None
    snap: bool = True
    color: Optional[str] = None
    sku: Optional[str] = Field(None, description="같은 모델의 다른 색·재질 SKU")
    hex: Optional[str] = Field(None, pattern=r"^(#[0-9A-Fa-f]{6})?$", description="꾸미기 가구 색. 빈 글자면 원래 색으로")
    top_hex: Optional[str] = Field(None, pattern=r"^(#[0-9A-Fa-f]{6})?$", description="상판 색 (상판이 있는 가구만). 빈 글자면 원래 상판으로")
    part: Optional[str] = Field(None, pattern=r"^[a-z_]{1,20}$", description="색을 바꿀 부위 (상판 top, 다리 leg 등). 없으면 대표 색")
    size_m: Optional[list[float]] = Field(None, min_length=3, max_length=3, description="꾸미기 가구 크기 (m, 폭·높이·깊이)")
    base_m: Optional[float] = Field(None, ge=0, le=10, description="벽걸이 제품을 거는 높이 (바닥에서 밑면까지, m)")
    slot: bool = Field(True, description="빌트인을 가까운 장 줄에 끼워 넣기 (겹친 장은 칸을 내준다)")
    check: Literal["path", "end", "off"] = Field("path", description="옮기는 길 검사: path 경로 전체, end 도착 자리만(화면이 이미 경로를 본 경우), off 안 봄(되돌리기)")


class SiteIn(BaseModel):
    model_config = {"extra": "forbid"}
    north_deg: Optional[float] = None
    region: Optional[str] = None
    address: Optional[str] = Field(default=None, max_length=200)
    auto_north: bool = False


class RouterIn(BaseModel):
    model_config = {"extra": "forbid"}
    center_xz: list[float] = Field(min_length=2, max_length=2)
    band: str = "5"
    yaw_rad: float | None = None
    channel_mhz: Optional[Literal[20, 40, 80, 160]] = None  # 생략하면 전에 정한 값 그대로
    enclosure: Optional[Literal["open", "cabinet", "metal"]] = None


class WallMaterialIn(BaseModel):
    model_config = {"extra": "forbid"}
    material: Optional[str] = Field(default=None, max_length=40)  # null이면 추정값으로 되돌린다


class HiddenIn(BaseModel):
    hidden: bool = True


class ObjectPoseIn(BaseModel):
    model_config = {"extra": "forbid"}
    center_xz: list[float] = Field(..., min_length=2, max_length=2)
    yaw_rad: float = 0.0


class HiddenManyIn(BaseModel):
    """object_ids가 없으면 스캔 가구 전부"""
    model_config = {"extra": "forbid"}
    hidden: bool = True
    object_ids: Optional[list[str]] = Field(None, max_length=500)


# ---------- 엔드포인트 ----------
@app.get("/api/health")
def health(s: Service = S):
    from worker.runner import blender_bin
    return {"ok": True, "blender": blender_bin(), "catalog_size": len(s.catalog.products),
            "catalog_demo_only": sum(p.demo_only for p in s.catalog.products)}


@app.post("/api/requests", status_code=201)
def create_request(body: RequestIn, s: Service = S):
    return s.create_request(body.name, body.contact, body.address, body.preferred_at)


@app.get("/api/requests")
def list_requests(_: dict = TECH, s: Service = S):
    """고객 이름·연락처·주소가 있어서 승인된 기사와 관리자만 본다."""
    return s.list_requests()


@app.post("/api/projects", status_code=201)
async def upload_scan(file: UploadFile = File(...), request_id: Optional[str] = Form(None),
                      scanned_by: str = Form("technician"), name: Optional[str] = Form(None),
                      job: Optional[str] = Form(None), u: Optional[dict] = ME_OPT, s: Service = S):
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "파일이 너무 큽니다")
    if not data:
        raise HTTPException(422, "빈 파일")
    # 변환하는 동안에도 화면이 /api/progress로 단계를 물을 수 있게 따로 돌린다
    return await _with_progress(s, job, s.create_project_from_usdz, data, file.filename or "room.usdz",
                                request_id or None, scanned_by, user=u, name=name)


async def _with_progress(s: Service, job: Optional[str], fn, *args, **kw):
    job = job_id(job)
    try:
        out = await run_in_threadpool(fn, *args, on_stage=lambda st: s.progress.set(job, st), **kw)
    except Exception:
        s.progress.set(job, "error")
        raise
    s.progress.set(job, "done")
    return out


@app.get("/api/progress/{job}")
def get_progress(job: str, s: Service = S):
    """3D로 만드는 중인 작업의 단계. 모르는 작업이면 stage가 null (아직 올리는 중일 수 있다)."""
    if not job_id(job):
        raise HTTPException(422, "작업 이름이 올바르지 않아요")
    return s.progress.get(job)


MAX_PLAN_UPLOAD = 20 * 1024 * 1024  # 도면 한 장. 이보다 크면 읽는 쪽에서 받지 않는다


@app.post("/api/projects/from-plan", status_code=201)
async def upload_plan_as_home(file: UploadFile = File(...), name: Optional[str] = Form(None),
                              job: Optional[str] = Form(None), u: Optional[dict] = ME_OPT, s: Service = S):
    """스캔 없이 도면만으로 집을 만든다."""
    data = await file.read()
    if len(data) > MAX_PLAN_UPLOAD:
        raise HTTPException(413, "도면 파일이 너무 커요. 20MB 아래로 올려 주세요")
    if not data:
        raise HTTPException(422, "빈 파일")
    return await _with_progress(s, job, s.create_project_from_plan, data, file.filename or "floorplan.png", user=u, name=name)


@app.get("/api/projects")
def list_projects(u: Optional[dict] = ME_OPT, s: Service = S):
    return s.visible_projects(u)


@app.delete("/api/projects/{pid}", status_code=204)
def delete_project(pid: str, t: Optional[str] = None, u: Optional[dict] = ME_OPT, s: Service = S):
    s.delete_project(pid, u, t)


@app.get("/api/projects/{pid}")
def get_project(pid: str, t: Optional[str] = None, u: Optional[dict] = ME_OPT, s: Service = S):
    """고객 링크 토큰은 이미 이 집에 들어올 수 있는 사람(링크를 가진 사람, 주인, 승인된 기사, 관리자)에게만 보인다.
    집 번호는 p_001, p_002…로 이어져서, 아무에게나 보이면 남의 집을 가져가거나 지울 수 있다.
    승인된 기사는 기사 화면 목록(/api/projects)에서 이미 모든 집의 링크를 보므로 여기서도 같게 둔다."""
    p = s.project_view(pid)
    has_link = bool(t) and secrets.compare_digest(str(t), str(p.get("share_token") or ""))
    mine = is_approved_tech(u) or (bool(u) and u["user_id"] in (p.get("owner_id"), p.get("technician_id")))
    if not (has_link or mine):
        p = {k: v for k, v in p.items() if k not in ("share_token", "customer_url")}
    return p


@app.get("/api/projects/{pid}/version")
def get_version(pid: str, s: Service = S):
    """웹이 폴링: 채팅(MCP)에서 상태가 바뀌면 version이 오른다."""
    return {"version": s.get_project(pid)["version"]}


@app.get("/api/projects/{pid}/room")
def get_room(pid: str, s: Service = S):
    return s.get_room(pid).model_dump()


@app.put("/api/projects/{pid}/walls/{wid}/measured")
def set_measured(pid: str, wid: str, body: MeasureIn, u: Optional[dict] = ME_OPT, s: Service = S):
    # '기사 실측'은 승인된 기사만 적을 수 있다 (기사 실측은 판정 여유를 더 좁게 쓴다)
    by = body.by if body.by != "technician" or is_approved_tech(u) else "customer"  # 관리자도 포함
    return s.set_measurement(pid, wid, body.length_m, body.height_m, body.depth_m, by, confirm=body.confirm)


@app.delete("/api/projects/{pid}/walls/{wid}/measured")
def clear_measured(pid: str, wid: str, s: Service = S):
    return s.clear_measurement(pid, wid)


@app.get("/api/projects/{pid}/zones")
def list_zones(pid: str, s: Service = S):
    return s.list_zones(pid)


@app.post("/api/projects/{pid}/zones", status_code=201)
def create_zone(pid: str, body: ZoneIn, s: Service = S):
    return s.create_zone(pid, body.purpose, body.polygon_m, body.wall_ids, body.name)


@app.patch("/api/projects/{pid}/zones/{zid}")
def patch_zone(pid: str, zid: str, body: ZonePatch, s: Service = S):
    return s.update_zone(pid, zid, **body.model_dump())


@app.delete("/api/projects/{pid}/zones/{zid}", status_code=204)
def delete_zone(pid: str, zid: str, s: Service = S):
    s.delete_zone(pid, zid)


@app.put("/api/projects/{pid}/style")
def set_style(pid: str, body: StyleIn, s: Service = S):
    return s.set_style(pid, body.prompt, body.palette, body.materials, body.zone_id)


class FinishIn(BaseModel):
    finish_id: str = Field(min_length=1, max_length=64)
    tone: Optional[str] = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    room_id: Optional[str] = Field(default=None, max_length=32)


class AiStyleIn(BaseModel):
    prompt: str = Field(max_length=500)
    zone_id: Optional[str] = None
    apply_finishes: bool = True


@app.get("/api/finishes")
def finishes(s: Service = S):
    return {"finishes": [f.model_dump() for f in s.finishes]}


@app.post("/api/projects/{pid}/finishes")
def apply_finish(pid: str, body: FinishIn, s: Service = S):
    return s.apply_finish(pid, body.finish_id, body.tone, body.room_id)


@app.get("/api/projects/{pid}/rooms")
def list_rooms(pid: str, s: Service = S):
    return s.rooms(pid)


@app.post("/api/projects/{pid}/style/ai")
def ai_style(pid: str, body: AiStyleIn, s: Service = S):
    return s.ai_style(pid, body.prompt, body.zone_id, body.apply_finishes)


class CombosIn(BaseModel):
    categories: list[str] = Field(default_factory=list, max_length=6)
    budget: Optional[int] = Field(default=None, ge=100_000, le=100_000_000)
    prompt: str = Field(default="", max_length=500)
    zone_id: Optional[str] = None


@app.post("/api/projects/{pid}/combos")
def make_combos(pid: str, body: CombosIn, s: Service = S):
    return s.make_combos(pid, body.categories, body.budget, body.prompt, body.zone_id)


class LifeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    people: Optional[int] = Field(None, ge=1, le=12)
    baby: bool = False
    lots_of_food: bool = False
    kimchi: Optional[Literal["none", "small", "lots"]] = None
    dual_income: bool = False
    pet: bool = False


class AssistIn(BaseModel):
    prompt: str = Field("", max_length=500)
    image: Optional[str] = Field(None, max_length=7_500_000)  # 하우니에 붙인 사진 (data URL, 5MB 안). 저장하지 않는다
    # 생활 이야기로 고른 가전으로 이어서 배치 추천할 때
    categories: Optional[list[Literal["refrigerator", "kimchi_refrigerator", "washer", "washer_dryer", "dishwasher",
                                      "air_purifier", "dryer"]]] = Field(None, max_length=6)
    life: Optional[LifeIn] = None  # 그때 읽은 생활 사실 (용량 범위를 조합에서도 지키려고)
    budget: Optional[int] = Field(None, ge=100_000, le=100_000_000)  # 생활에 맞는 가전을 고를 때 지킬 LG 가전 합계


@app.post("/api/projects/{pid}/assist")
def assist(pid: str, body: AssistIn, s: Service = S):
    return s.assist(pid, body.prompt, body.image, body.categories, body.life.model_dump() if body.life else None, body.budget)


@app.delete("/api/projects/{pid}/combos/applied")
def clear_combo(pid: str, s: Service = S):
    return s.clear_combo(pid)


@app.post("/api/projects/{pid}/combos/{combo_id}/apply")
def apply_combo(pid: str, combo_id: str, s: Service = S):
    return s.apply_combo(pid, combo_id)


@app.get("/api/projects/{pid}/addons")
def addons(pid: str, s: Service = S):
    return s.addons(pid)


@app.post("/api/projects/{pid}/addons/{addon_id}/apply")
def apply_addon(pid: str, addon_id: str, s: Service = S):
    return s.apply_addon(pid, addon_id)


@app.post("/api/projects/{pid}/materials")
def apply_material(pid: str, body: MaterialIn, s: Service = S):
    return s.apply_material(pid, body.target, body.hex_color, body.finish, body.wall_id)


@app.post("/api/projects/{pid}/placements")
def place(pid: str, body: PlaceIn, s: Service = S):
    if body.center_xz is not None:
        return s.place_at(pid, body.sku, body.center_xz, body.yaw_rad, body.snap, body.color, size_m=body.size_m, base_m=body.base_m, slot=body.slot)
    if body.zone_id is None:
        raise HTTPException(422, "zone_id 또는 center_xz가 필요합니다")
    return s.place_product(pid, body.zone_id, body.sku, body.color)


class AutoPlaceIn(BaseModel):
    model_config = {"extra": "forbid"}
    sku: str
    color: Optional[str] = None
    size_m: Optional[list[float]] = Field(None, min_length=3, max_length=3, description="꾸미기 가구 크기 (m, 폭·높이·깊이)")


@app.post("/api/projects/{pid}/auto-place")
def auto_place(pid: str, body: AutoPlaceIn, s: Service = S):
    return s.auto_place(pid, body.sku, body.color, body.size_m)


@app.post("/api/projects/{pid}/placements/{plid}/copy")
def copy_placement(pid: str, plid: str, s: Service = S):
    return s.copy_placement(pid, plid)


@app.get("/api/decor")
def decor_list():
    """공간 꾸미기 라이브러리 (일반 가구·수납·소품·가벽, 모양만)."""
    return {"items": decor_items()}


# ---- 빌트인 주방 맞춤장 (docs/specs/builtin-kitchen.md) ----
CabKind = Literal["fridge", "dishwasher", "sink", "drawer", "base", "wall", "pantry", "tall", "glass_wall", "glass_tall", "low", "low_wall",
                  "corner", "island_storage", "tvwall", "oven_tall", "cooktop_base", "hood_cab", "counter", "filler", "end_panel"]
Mm = Annotated[float, Field(ge=0, le=4000)]


class MmBox(BaseModel):
    model_config = {"extra": "forbid"}
    w: Optional[Mm] = None
    h: Optional[Mm] = None
    d: Optional[Mm] = None


class CabParts(BaseModel):
    model_config = {"extra": "forbid"}
    side_l: Optional[Mm] = None
    side_r: Optional[Mm] = None
    back: Optional[Mm] = None
    counter: Optional[Mm] = None
    filler_l: Optional[Mm] = None
    filler_r: Optional[Mm] = None
    end_l: Optional[Mm] = None
    end_r: Optional[Mm] = None
    upper_h: Optional[Mm] = None
    toe_kick: Optional[Mm] = None
    toe_recess: Optional[Mm] = None
    shelves: Optional[int] = Field(None, ge=0, le=8)
    drawers: Optional[int] = Field(None, ge=0, le=6)
    doors: Optional[int] = Field(None, ge=0, le=4)
    kick_across: Optional[bool] = None
    bowl: Optional[bool] = None
    style: Optional[Literal["door", "drawer", "open", "pullout", "flap", "homecafe"]] = None
    hinge: Optional[Literal["l", "r"]] = None
    niche_y: Optional[Mm] = None
    niche_h: Optional[Mm] = None
    leg_b: Optional[Mm] = None
    corner: Optional[Literal["l", "r"]] = None
    door_leg: Optional[Literal["a", "b"]] = None
    overhang: Optional[Mm] = None
    storage: Optional[Literal["front", "back", "both"]] = None
    attach_wall: Optional[bool] = None
    side_w: Optional[Mm] = None
    media_h: Optional[Mm] = None
    cable: Optional[bool] = None
    vent: Optional[Mm] = None
    cutout_w: Optional[Mm] = None
    cutout_d: Optional[Mm] = None


FinishId = Annotated[str, Field(pattern=r"^[a-z_]{2,30}$")]


class CabFinish(BaseModel):
    model_config = {"extra": "forbid"}
    front: Optional[FinishId] = None
    body: Optional[FinishId] = None
    top: Optional[FinishId] = None
    handle: Optional[FinishId] = None


def _clean(m: Optional[BaseModel]) -> Optional[dict]:
    return None if m is None else m.model_dump(exclude_none=True)


class CabinetIn(BaseModel):
    model_config = {"extra": "forbid"}
    kind: CabKind
    mode: Literal["new", "existing"] = "new"
    sku: Optional[str] = Field(None, max_length=40, description="넣을 LG 가전 (냉장고장·식기세척기 자리)")
    center_xz: Optional[list[float]] = Field(None, min_length=2, max_length=2, description="없으면 알맞은 자리에")
    yaw_rad: float = 0.0
    outer_mm: Optional[MmBox] = None
    measured_mm: Optional[MmBox] = Field(None, description="기존 장 안쪽 실측값 (mm)")
    parts: Optional[CabParts] = None
    finish: Optional[CabFinish] = None
    glass: Optional[Literal["clear", "bronze", "smoke", "ribbed"]] = None


class CabinetPatch(BaseModel):
    model_config = {"extra": "forbid"}
    mode: Optional[Literal["new", "existing"]] = None
    outer_mm: Optional[MmBox] = None
    measured_mm: Optional[MmBox] = None
    parts: Optional[CabParts] = None
    finish: Optional[CabFinish] = None
    glass: Optional[Literal["clear", "bronze", "smoke", "ribbed"]] = None
    base_mm: Optional[Mm] = None


class CabApplianceIn(BaseModel):
    model_config = {"extra": "forbid"}
    sku: Optional[str] = Field(None, max_length=40, description="없으면 가전을 뺀다")
    resize: bool = Field(False, description="새 장 설계에서 이 모델의 공식 권장 안쪽 치수로 다시 맞추기")


class CabFinishAll(BaseModel):
    model_config = {"extra": "forbid"}
    ids: list[str] = Field(min_length=1, max_length=50)
    part: Literal["front", "body", "top", "handle", "glass"]
    finish: FinishId


@app.get("/api/cabinet/kinds")
def cabinet_kinds(s: Service = S):
    return s.cabinet_kinds()


@app.post("/api/projects/{pid}/cabinets")
def add_cabinet(pid: str, body: CabinetIn, s: Service = S):
    measured = body.measured_mm.model_dump() if body.measured_mm else None
    return s.add_cabinet(pid, body.kind, body.mode, body.sku, body.center_xz, body.yaw_rad, _clean(body.outer_mm), measured,
                         _clean(body.parts), _clean(body.finish), body.glass)


@app.patch("/api/projects/{pid}/cabinets/{plid}")
def patch_cabinet(pid: str, plid: str, body: CabinetPatch, s: Service = S):
    patch = {"mode": body.mode, "outer_mm": _clean(body.outer_mm), "parts": _clean(body.parts), "finish": _clean(body.finish),
             "glass": body.glass, "base_mm": body.base_mm,
             "measured_mm": body.measured_mm.model_dump(exclude_unset=True) if body.measured_mm else None}
    return s.set_cabinet(pid, plid, patch)


# ---- 인덕션 설치 조건과 후드 (docs/specs/cooktop-hood.md) ----
class SiteValueIn(BaseModel):
    model_config = {"extra": "forbid"}
    mm: float = Field(ge=0, le=5000)
    origin: Literal["measured", "scan", "design", "mock"] = Field(description="값이 어디서 왔는지: 실측·스캔·설계값·모의 입력")


class SiteAnswerIn(BaseModel):
    model_config = {"extra": "forbid"}
    state: Literal["ok", "bad", "recirc"]
    origin: Literal["measured", "mock"]


class CooktopValuesIn(BaseModel):
    model_config = {"extra": "forbid"}
    cutout_w: Optional[SiteValueIn] = None
    cutout_d: Optional[SiteValueIn] = None
    depth_below_top: Optional[SiteValueIn] = None
    countertop_t: Optional[SiteValueIn] = None
    bottom_to_support: Optional[SiteValueIn] = None
    bottom_to_below: Optional[SiteValueIn] = None
    hood_gap: Optional[SiteValueIn] = None


class HoodChecksIn(BaseModel):
    model_config = {"extra": "forbid"}
    support: Optional[SiteAnswerIn] = None
    duct: Optional[SiteAnswerIn] = None
    power: Optional[SiteAnswerIn] = None


class CooktopInstallIn(BaseModel):
    """준 것만 바꾼다. null을 주면 그 값을 지운다."""
    model_config = {"extra": "forbid"}
    config: Optional[Literal["built_in", "freestanding_case", "built_in_case"]] = None
    case_model: Optional[str] = Field(None, pattern=r"^[A-Z0-9]{4,12}$")
    below: Optional[Literal["none", "oven", "dishwasher", "other"]] = None
    hood_need: Optional[Literal["required", "optional"]] = Field(None, description="후드가 꼭 필요한지. null이면 '확인 필요'")
    hood_need_basis: Optional[Literal["site", "official"]] = None
    hood_plan: Optional[Literal["new", "none"]] = Field(None, description="new: 후드를 달 계획, none: 달지 않음")
    hood_kind: Optional[Literal["wall", "island"]] = Field(None, description="후보 후드 방식: 벽부형·천장형")
    values: Optional[CooktopValuesIn] = None
    hood_checks: Optional[HoodChecksIn] = None


class HoodAddIn(BaseModel):
    model_config = {"extra": "forbid"}
    use: Optional[str] = Field(None, description="이미 놓여 있는 후드의 배치 id. 없으면 후보 자리에 새로 놓는다")


@app.patch("/api/projects/{pid}/cooktops/{plid}/install")
def patch_cooktop_install(pid: str, plid: str, body: CooktopInstallIn, s: Service = S):
    ch = body.model_dump(exclude_unset=True)
    for k in ("config", "hood_plan", "hood_kind"):
        if k in ch and ch[k] is None:
            raise HTTPException(422, f"{k}는 비울 수 없어요")
    if any((v or {}).get("state") == "recirc" for k, v in (ch.get("hood_checks") or {}).items() if k != "duct"):
        raise HTTPException(422, "순환식은 배기 경로에만 고를 수 있어요")
    return s.cooktop_install(pid, plid, ch)


@app.post("/api/projects/{pid}/cooktops/{plid}/hood")
def add_cooktop_hood(pid: str, plid: str, body: HoodAddIn, s: Service = S):
    return s.hood_add(pid, plid, body.use)


@app.put("/api/projects/{pid}/cabinets/{plid}/appliance")
def cabinet_appliance(pid: str, plid: str, body: CabApplianceIn, s: Service = S):
    return s.set_cabinet_appliance(pid, plid, body.sku, body.resize)


@app.post("/api/projects/{pid}/cabinets/finish")
def cabinet_finish(pid: str, body: CabFinishAll, s: Service = S):
    return s.cabinet_finish(pid, body.ids, body.part, body.finish)


class RunApp(BaseModel):
    model_config = {"extra": "forbid"}
    id: Optional[str] = Field(None, max_length=40, description="이미 놓은 가전을 이 장에 연결 (새로 만들지 않음)")
    sku: Optional[str] = Field(None, max_length=40, description="이 모델을 장에 새로 넣기")
    owned_id: Optional[str] = Field(None, min_length=1, max_length=40, description="sku와 같은 모델로 등록된 우리 집 보유품 재사용")


class RunModule(BaseModel):
    model_config = {"extra": "forbid"}
    id: Optional[str] = Field(None, max_length=40, description="이 세트에 이미 있는 장 (없으면 새 장)")
    preset: Optional[str] = Field(None, pattern=r"^[a-z0-9_]{2,40}$")
    kind: Optional[CabKind] = None
    gap_mm: float = Field(0, ge=0, le=20000, allow_inf_nan=False, description="모듈 사이 간격. 하우니가 만든 긴 벽의 상부장 시작 간격도 허용")
    outer_mm: Optional[MmBox] = None
    parts: Optional[CabParts] = None
    finish: Optional[CabFinish] = None
    glass: Optional[Literal["clear", "bronze", "smoke", "ribbed"]] = None
    base_mm: Optional[Mm] = None
    mode: Optional[Literal["new", "existing"]] = None
    measured_mm: Optional[MmBox] = None
    drawing_mm: Optional[MmBox] = Field(None, description="기존 장 안쪽: 도면에서 읽은 값 (실측과 따로 둠)")
    scanned_mm: Optional[MmBox] = Field(None, description="기존 장 안쪽: 스캔에서 잰 값 (실측과 따로 둠)")
    dims_by: Optional[Literal["user"]] = None
    app: Optional[RunApp] = None
    s_mm: Optional[float] = Field(None, ge=-2000, le=20000, description="정면도 왼쪽 끝에서 이 장 왼쪽 면까지 (absolute일 때). 없으면 빈 자리를 제안")
    fill: Optional[bool] = Field(None, description="천장까지 마감판 (키큰장·상부장, 기본 켬)")
    over: Optional[str] = Field(None, max_length=40, description="이 냉장고(놓인 것) 위에 수납장 자리를 잡는다")


class RunRows(BaseModel):
    model_config = {"extra": "forbid"}
    base: list[RunModule] = Field(default_factory=list, max_length=30)
    wall: list[RunModule] = Field(default_factory=list, max_length=30)


class RunStart(BaseModel):
    model_config = {"extra": "forbid"}
    base: float = Field(0, ge=-2000, le=20000)
    wall: float = Field(0, ge=-2000, le=20000)


class RunKitchen(BaseModel):
    model_config = {"extra": "forbid"}
    scope: Optional[Literal["full", "edit", "fridge"]] = Field(None, description="설계 범위: 주방 전체 / 기존 주방 수정 / 냉장고장만")
    keep_sink: Optional[bool] = Field(None, description="기존 주방 수정: 다른 곳 싱크대를 그대로 둠")
    ceiling_mm: Optional[float] = Field(None, ge=1800, le=4000, description="확인한 천장 높이")


class RunMove(BaseModel):
    model_config = {"extra": "forbid"}
    id: str = Field(max_length=40, description="옮길 냉장고 (장은 따라가지 않는다)")
    s_mm: float = Field(ge=-2000, le=20000, description="냉장고 본체 왼쪽 면의 정면도 자리")


class RunIn(BaseModel):
    model_config = {"extra": "forbid"}
    run_id: Optional[str] = Field(None, max_length=40)
    wall_id: str = Field(max_length=40)
    room: Optional[Literal["kitchen", "living", "storage"]] = None
    start_mm: RunStart = Field(default_factory=RunStart)
    rows: RunRows = Field(default_factory=RunRows)
    align: bool = Field(False, description="하부 장 상판 높이를 다리 높이로 맞추기 (가전 매입부는 그대로)")
    anchor_app: Optional[str] = Field(None, max_length=40, description="이 가전(이미 놓은 것)이 있던 자리에 가전 장 가운데를 맞춰 세트 시작 위치를 정함")
    align_front: bool = Field(False, description="새로 설계하는 옆 키큰장·하부장 깊이를 가전 장 앞면에 맞추기 (기존 장은 그대로)")
    absolute: bool = Field(False, description="모듈 자리를 s_mm 절대값으로 (옆 장을 고쳐도 밀리지 않음)")
    kitchen: Optional[RunKitchen] = None
    moves: list[RunMove] = Field(default_factory=list, max_length=10)


def _run_spec(body: RunIn) -> dict:
    d = body.model_dump(exclude_none=True)
    for t in ("base", "wall"):  # app을 빼는 요청(null)은 그대로 넘긴다
        for m, src in zip(d["rows"][t], getattr(body.rows, t)):
            if "app" in src.model_fields_set and src.app is None:
                m["app"] = None
    return d


@app.get("/api/cabinet/presets")
def cabinet_presets(s: Service = S):
    return s.cabinet_presets()


@app.post("/api/projects/{pid}/runs/preview")
def preview_run(pid: str, body: RunIn, s: Service = S):
    return s.preview_run(pid, _run_spec(body))


@app.post("/api/projects/{pid}/runs")
def confirm_run(pid: str, body: RunIn, s: Service = S):
    return s.confirm_run(pid, _run_spec(body))


@app.get("/api/projects/{pid}/runs/{rid}")
def get_run(pid: str, rid: str, s: Service = S):
    return s.get_run(pid, rid)


@app.delete("/api/projects/{pid}/runs/{rid}")
def delete_run(pid: str, rid: str, s: Service = S):
    return s.delete_run(pid, rid)


# ---------- 빌트인 설계안 (벽 자동 채움 · 가전 교체 재조정, docs/builtin-layout/PLAN.md) ----------
class AsmAppIn(BaseModel):
    model_config = {"extra": "forbid"}
    sku: Optional[str] = Field(None, max_length=40)
    recommended: bool = False


class AsmAppsIn(BaseModel):
    model_config = {"extra": "forbid"}
    fridges: list[AsmAppIn] = Field(default_factory=list, max_length=3)
    dishwasher: Optional[AsmAppIn] = None
    cooktop: Optional[AsmAppIn] = None


class AutofillIn(BaseModel):
    model_config = {"extra": "forbid"}
    wall_id: str = Field(max_length=40)
    tall_side: Optional[Literal["l", "r"]] = None
    apps: Optional[AsmAppsIn] = None


class SwapIn(BaseModel):
    model_config = {"extra": "forbid"}
    run_id: str = Field(max_length=40)
    slot_id: str = Field(max_length=60)
    sku: str = Field(max_length=40)


@app.get("/api/projects/{pid}/assembly")
def get_assembly(pid: str, s: Service = S):
    return {"assembly": s.get_assembly(pid)}


@app.post("/api/projects/{pid}/assembly/autofill/preview")
def preview_autofill(pid: str, body: AutofillIn, s: Service = S):
    return s.assembly_autofill(pid, body.model_dump(), commit=False)


@app.post("/api/projects/{pid}/assembly/autofill")
def confirm_autofill(pid: str, body: AutofillIn, s: Service = S):
    return s.assembly_autofill(pid, body.model_dump(), commit=True)


class CandWallIn(BaseModel):
    model_config = {"extra": "forbid"}
    wall_id: str = Field(max_length=40)
    roles: list[Literal["tall", "sink", "dishwasher", "cooktop"]] = Field(max_length=4)
    tall_side: Optional[Literal["l", "r"]] = None
    corner: dict[Literal["l", "r"], float] = Field(default_factory=dict)
    reserve: dict[Literal["l", "r"], float] = Field(default_factory=dict)
    lead: bool = False


class PeninsulaIn(BaseModel):
    model_config = {"extra": "forbid"}
    side: Literal["l", "r"]
    len: float = Field(ge=600, le=3000)


class CandSpecIn(BaseModel):
    model_config = {"extra": "forbid"}
    layout: Literal["straight", "l", "u", "galley", "island", "peninsula"]
    walls: list[CandWallIn] = Field(min_length=1, max_length=3)
    island: bool = False
    peninsula: Optional[PeninsulaIn] = None
    pantry: bool = False
    dropped: list[Literal["dishwasher"]] = Field(default_factory=list)
    aisle_mm: Optional[float] = None
    scope: Optional[Literal["kitchen", "wall"]] = None  # 범위 → 벽 → 가전 흐름: 쓰는 벽의 세트만 바꾸고 범위를 같이 저장
    reference: Optional[dict] = None
    clear_objects: list[str] = Field(default_factory=list, max_length=100)  # 적용할 때 숨길 스캔 가구 (주방 영역 '치우기')


class CandApplyIn(BaseModel):
    model_config = {"extra": "forbid"}
    spec: CandSpecIn
    apps: Optional[AsmAppsIn] = None


class CandsIn(BaseModel):
    model_config = {"extra": "forbid"}
    apps: Optional[AsmAppsIn] = None


@app.post("/api/projects/{pid}/assembly/candidates")
def assembly_candidates(pid: str, body: CandsIn, s: Service = S):
    return s.assembly_candidates(pid, body.apps.model_dump() if body.apps else None)


class PlansIn(BaseModel):
    model_config = {"extra": "forbid"}
    scope: Literal["kitchen", "wall"]
    wall_id: str = Field(max_length=40)
    skus: list[str] = Field(default_factory=list, max_length=12)
    walls: Optional[list[str]] = Field(None, max_length=40)  # 주방 전체에서 쓸 벽 (없으면 자동)
    clear: list[str] = Field(default_factory=list, max_length=100)  # 치우고 계산할 스캔 가구


@app.post("/api/projects/{pid}/assembly/plans")
def assembly_plans(pid: str, body: PlansIn, s: Service = S):
    """범위·벽·고른 가전으로 배치안 (저장 안 함). 미리보기·적용은 candidates/preview·apply에 카드의 spec·apps를 그대로."""
    try:
        return s.assembly_plans(pid, body.scope, body.wall_id, body.skus, body.walls, body.clear)
    except NotFound:
        raise
    except KeyError:
        raise HTTPException(404, f"벽 없음: {body.wall_id}")


@app.post("/api/projects/{pid}/assembly/candidates/preview")
def preview_candidate(pid: str, body: CandApplyIn, s: Service = S):
    return s.assembly_apply_candidate(pid, body.spec.model_dump(exclude_none=True), body.apps.model_dump() if body.apps else None, commit=False)


@app.post("/api/projects/{pid}/assembly/candidates/apply")
def apply_candidate(pid: str, body: CandApplyIn, s: Service = S):
    return s.assembly_apply_candidate(pid, body.spec.model_dump(exclude_none=True), body.apps.model_dump() if body.apps else None, commit=True)


class AsmModuleIn(BaseModel):
    model_config = {"extra": "forbid"}
    run_id: str = Field(max_length=40)
    placement_id: str = Field(max_length=40)
    action: Literal["resize", "replace", "delete", "lock", "unlock"]
    w: Optional[float] = Field(None, ge=100, le=3000)
    preset: Optional[str] = Field(None, max_length=40)
    mode: Optional[Literal["gap", "expand", "storage"]] = None


class AsmFinishIn(BaseModel):
    model_config = {"extra": "forbid"}
    front: Optional[str] = Field(None, max_length=40)
    body: Optional[str] = Field(None, max_length=40)
    top: Optional[str] = Field(None, max_length=40)
    handle: Optional[str] = Field(None, max_length=40)


class RefApplyIn(BaseModel):
    model_config = {"extra": "forbid"}
    reference_id: Optional[str] = Field(None, max_length=40)
    analysis: Optional[dict] = None


@app.get("/api/references")
def list_references(s: Service = S):
    return s.references()


@app.post("/api/references/analyze")
async def analyze_reference(file: UploadFile = File(...), s: Service = S):
    data = await file.read()
    if not data or len(data) > 10 * 1024 * 1024:
        raise HTTPException(422, "사진은 10MB 아래로 올려 주세요")
    mime = file.content_type if file.content_type in ("image/jpeg", "image/png", "image/webp") else "image/jpeg"
    return await run_in_threadpool(s.analyze_reference, data, mime, "upload")


@app.post("/api/projects/{pid}/assembly/reference/preview")
def preview_reference(pid: str, body: RefApplyIn, s: Service = S):
    return s.assembly_reference(pid, body.reference_id, body.analysis, commit=False)


@app.post("/api/projects/{pid}/assembly/reference")
def apply_reference(pid: str, body: RefApplyIn, s: Service = S):
    return s.assembly_reference(pid, body.reference_id, body.analysis, commit=True)


@app.post("/api/projects/{pid}/assembly/module/preview")
def preview_asm_module(pid: str, body: AsmModuleIn, s: Service = S):
    return s.assembly_module(pid, body.model_dump(exclude_none=True), commit=False)


@app.post("/api/projects/{pid}/assembly/module")
def apply_asm_module(pid: str, body: AsmModuleIn, s: Service = S):
    return s.assembly_module(pid, body.model_dump(exclude_none=True), commit=True)


@app.post("/api/projects/{pid}/assembly/finish")
def asm_finish(pid: str, body: AsmFinishIn, s: Service = S):
    return s.assembly_finish(pid, body.model_dump(exclude_none=True))


@app.post("/api/projects/{pid}/assembly/undo")
def asm_undo(pid: str, s: Service = S):
    return s.assembly_undo(pid)


@app.post("/api/projects/{pid}/assembly/redo")
def asm_redo(pid: str, s: Service = S):
    return s.assembly_undo(pid, redo=True)


@app.post("/api/projects/{pid}/assembly/swap/preview")
def preview_swap(pid: str, body: SwapIn, s: Service = S):
    return s.assembly_swap(pid, body.run_id, body.slot_id, body.sku, commit=False)


@app.post("/api/projects/{pid}/assembly/swap")
def confirm_swap(pid: str, body: SwapIn, s: Service = S):
    return s.assembly_swap(pid, body.run_id, body.slot_id, body.sku, commit=True)


@app.put("/api/projects/{pid}/walls/{wid}/hidden")
def hide_wall(pid: str, wid: str, body: HiddenIn, s: Service = S):
    return s.set_wall_hidden(pid, wid, body.hidden)


class ObjectColorIn(BaseModel):
    model_config = {"extra": "forbid"}
    hex: Optional[str] = Field(None, pattern=r"^#[0-9A-Fa-f]{6}$", description="없으면 원래 색으로")
    part: Optional[str] = Field(None, pattern=r"^[a-z_]{1,20}$", description="색을 바꿀 부위 (상판 top, 다리 leg 등). 없으면 대표 색")


@app.put("/api/projects/{pid}/objects/{oid}/color")
def color_object(pid: str, oid: str, body: ObjectColorIn, s: Service = S):
    return s.set_object_color(pid, oid, body.hex, body.part)


@app.put("/api/projects/{pid}/openings/{oid}/hidden")
def hide_opening(pid: str, oid: str, body: HiddenIn, s: Service = S):
    return s.set_opening_hidden(pid, oid, body.hidden)


class OpeningSizeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    width_m: Optional[float] = Field(None, gt=0, le=10, description="폭 (m)")
    height_m: Optional[float] = Field(None, gt=0, le=5, description="높이 (m)")


@app.put("/api/projects/{pid}/openings/{oid}/size")
def size_opening(pid: str, oid: str, body: OpeningSizeIn, s: Service = S):
    return s.set_opening_size(pid, oid, body.width_m, body.height_m)


@app.post("/api/projects/{pid}/placements/{plid}/auto-align")
def auto_align(pid: str, plid: str, s: Service = S):
    return s.auto_align(pid, plid)


@app.post("/api/projects/{pid}/placements/{plid}/fit-gap")
def fit_gap(pid: str, plid: str, s: Service = S):
    return s.fit_gap(pid, plid)


class SuggestIn(BaseModel):
    model_config = {"extra": "forbid"}
    skus: list[str] = Field(max_length=60)
    limit: int = Field(default=3, ge=1, le=10)


@app.post("/api/projects/{pid}/suggest")
def suggest(pid: str, body: SuggestIn, s: Service = S):
    return s.suggest(pid, body.skus, body.limit)


@app.post("/api/projects/{pid}/pose-check")
def pose_check(pid: str, body: PoseIn, s: Service = S):
    return s.pose_check(pid, body.sku, body.center_xz, body.yaw_rad, body.snap, body.placement_id, body.size_m, body.base_m, body.slot)


@app.patch("/api/projects/{pid}/placements/{plid}")
def move(pid: str, plid: str, body: MoveIn, s: Service = S):
    check = {"path": True, "end": "end", "off": False}[body.check]
    return s.move_placement(pid, plid, body.center_xz, body.yaw_rad, body.snap, body.color, body.sku, body.size_m, body.hex, body.base_m, body.slot, body.top_hex, body.part, check)


class GroupIn(BaseModel):
    model_config = {"extra": "forbid"}
    ids: list[str] = Field(min_length=1, max_length=40, description="묶을 놓은 가구 placement_id (두 개 이상)")


class GroupMoveIn(BaseModel):
    model_config = {"extra": "forbid"}
    delta_xz: list[float] = Field(min_length=2, max_length=2, description="그룹 전체를 옮길 거리 (m, 평면 x·y)")
    check: Literal["path", "end"] = Field("path", description="path 경로 전체 검사, end 도착 자리만 (화면이 이미 경로를 본 경우)")


@app.post("/api/projects/{pid}/groups")
def create_group(pid: str, body: GroupIn, s: Service = S):
    return s.create_group(pid, body.ids)


@app.delete("/api/projects/{pid}/groups/{gid}")
def delete_group(pid: str, gid: str, s: Service = S):
    return s.ungroup(pid, gid)


@app.post("/api/projects/{pid}/groups/{gid}/move")
def move_group(pid: str, gid: str, body: GroupMoveIn, s: Service = S):
    return s.move_group(pid, gid, body.delta_xz, body.check == "end")


class MoveManyIn(GroupMoveIn):
    ids: list[str] = Field(min_length=1, max_length=40, description="같이 옮길 놓은 가구 placement_id (Ctrl·Shift로 고른 것)")


@app.post("/api/projects/{pid}/move-many")
def move_many(pid: str, body: MoveManyIn, s: Service = S):
    return s.move_many(pid, body.ids, body.delta_xz, body.check == "end")


class RestoreIn(BaseModel):
    model_config = {"extra": "forbid"}
    token: str = Field(min_length=3, max_length=20, pattern=r"^c_[0-9a-f]+$", description="모두 치우기 응답의 cleared.token")


@app.post("/api/projects/{pid}/furniture/clear")
def clear_furniture(pid: str, s: Service = S):
    return s.clear_furniture(pid)


@app.post("/api/projects/{pid}/furniture/restore")
def restore_furniture(pid: str, body: RestoreIn, s: Service = S):
    return s.restore_cleared(pid, body.token)


# ---- 하우니로 시작: 빌트인 주방 비교 (docs/specs/hauni-kitchen.md) ----
KitchenSlot = Literal["refrigerator", "kimchi", "cooktop", "dishwasher"]
Sku = Annotated[str, Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")]


class KitchenBriefIn(BaseModel):
    model_config = {"extra": "forbid"}
    need: list[KitchenSlot] = Field(max_length=4, description="새로 들일 품목")
    owned: list[Sku] = Field(default_factory=list, max_length=10, description="이미 가진 가전 (금액에 넣지 않음)")
    purpose: Optional[str] = Field(None, max_length=100)


class KitchenPicksIn(BaseModel):
    model_config = {"extra": "forbid"}
    slot: KitchenSlot
    skus: list[Sku] = Field(max_length=3, description="이 품목에서 비교할 모델 (같은 주방에 같이 넣지 않음)")
    qty: Optional[int] = Field(None, ge=1, le=2, description="같은 품목을 두 대 넣을 때만 2")
    reuse: Optional[dict[Sku, list[Annotated[str, Field(min_length=1, max_length=40)]]]] = Field(
        None, max_length=3, description="모델별 재사용할 우리 집 보유 가전 id. 빈 목록은 전량 새 구매")


class KitchenSayIn(BaseModel):
    model_config = {"extra": "forbid"}
    text: str = Field(min_length=1, max_length=500)


class KitchenLayoutIn(BaseModel):
    model_config = {"extra": "forbid"}
    layout: int = Field(0, ge=0, le=5)


@app.get("/api/projects/{pid}/kitchen")
def kitchen(pid: str, s: Service = S):
    return s.kitchen(pid)


@app.put("/api/projects/{pid}/kitchen/brief")
def kitchen_brief(pid: str, body: KitchenBriefIn, s: Service = S):
    return s.kitchen_brief(pid, body.need, body.owned, body.purpose)


@app.put("/api/projects/{pid}/kitchen/picks")
def kitchen_picks(pid: str, body: KitchenPicksIn, s: Service = S):
    return s.kitchen_picks(pid, body.slot, body.skus, body.qty, body.reuse)


@app.post("/api/projects/{pid}/kitchen/say")
def kitchen_say(pid: str, body: KitchenSayIn, s: Service = S):
    return s.kitchen_say(pid, body.text)


@app.post("/api/projects/{pid}/kitchen/cases")
def kitchen_cases(pid: str, s: Service = S):
    return s.kitchen_cases(pid)


@app.post("/api/projects/{pid}/kitchen/cases/{cid}/preview")
def kitchen_preview(pid: str, cid: str, body: KitchenLayoutIn, s: Service = S):
    return s.kitchen_preview(pid, cid, body.layout)


@app.post("/api/projects/{pid}/kitchen/cases/{cid}/apply")
def kitchen_apply(pid: str, cid: str, body: KitchenLayoutIn, s: Service = S):
    return s.kitchen_apply(pid, cid, body.layout)


@app.delete("/api/projects/{pid}/placements/{plid}")
def delete_placement(pid: str, plid: str, s: Service = S):
    return s.delete_placement(pid, plid)


@app.put("/api/projects/{pid}/site")
def set_site(pid: str, body: SiteIn, s: Service = S):
    return s.set_site(pid, body.north_deg, body.region, body.address, body.auto_north)


@app.get("/api/projects/{pid}/sim/daylight")
def daylight(pid: str, date: str, time: Optional[str] = None, heatmap: bool = True, path: bool = False, s: Service = S):
    return s.daylight(pid, date, time, heatmap, path)


@app.put("/api/projects/{pid}/router")
def set_router(pid: str, body: RouterIn, s: Service = S):
    return s.set_router(pid, body.center_xz, body.band, body.yaw_rad, body.channel_mhz, body.enclosure)


@app.put("/api/projects/{pid}/walls/{wid}/material")
def set_wall_material(pid: str, wid: str, body: WallMaterialIn, s: Service = S):
    return s.set_wall_material(pid, wid, body.material)


@app.get("/api/projects/{pid}/sim/wifi")
def wifi(pid: str, band: Optional[str] = None, s: Service = S):
    return s.wifi(pid, band)


@app.get("/api/projects/{pid}/sim/wifi/best")
def wifi_best(pid: str, band: str = "5", s: Service = S):
    if band not in ("2.4", "5", "6"):
        raise HTTPException(422, "band는 2.4, 5, 6")
    return s.wifi_best(pid, band)


class MarkIn(BaseModel):
    model_config = {"extra": "forbid"}
    center_xz: list[float] = Field(min_length=2, max_length=2)


@app.put("/api/projects/{pid}/marks/{name}")
def set_mark(pid: str, name: str, body: MarkIn, s: Service = S):
    return s.set_mark(pid, name, body.center_xz)


@app.delete("/api/projects/{pid}/marks/{name}")
def del_mark(pid: str, name: str, s: Service = S):
    return s.set_mark(pid, name, None)


@app.get("/api/projects/{pid}/life-check")
def life_check(pid: str, date: Optional[str] = None, s: Service = S):
    return s.life_check(pid, date)


@app.get("/api/projects/{pid}/sim/flow")
def flow(pid: str, s: Service = S):
    return s.flow(pid)


@app.get("/api/regions")
def regions():
    from sim.regions import REGIONS
    return REGIONS


@app.put("/api/projects/{pid}/objects/hidden")
def hide_objects(pid: str, body: HiddenManyIn, s: Service = S):
    return s.set_objects_hidden(pid, body.hidden, body.object_ids)


@app.put("/api/projects/{pid}/objects/{oid}/pose")
def move_object(pid: str, oid: str, body: ObjectPoseIn, s: Service = S):
    return s.move_object(pid, oid, body.center_xz, body.yaw_rad)


@app.delete("/api/projects/{pid}/objects/{oid}/pose")
def reset_object(pid: str, oid: str, s: Service = S):
    return s.reset_object(pid, oid)


class LockIn(BaseModel):
    model_config = {"extra": "forbid"}
    id: str = Field(min_length=1, max_length=64, description="놓은 물건 placement_id 또는 스캔 가구 object_id")
    locked: bool = True


@app.put("/api/projects/{pid}/locked")
def lock_item(pid: str, body: LockIn, s: Service = S):
    return s.set_locked(pid, body.id, body.locked)


@app.put("/api/projects/{pid}/objects/{oid}/hidden")
def hide_object(pid: str, oid: str, body: HiddenIn, s: Service = S):
    return s.set_object_hidden(pid, oid, body.hidden)


@app.delete("/api/projects/{pid}/placements/{zid}/{sku}")
def unplace(pid: str, zid: str, sku: str, s: Service = S):
    return s.remove_product(pid, zid, sku)


class RenderBody(BaseModel):
    date: Optional[str] = None  # 주면 채광과 같은 해로 렌더 (YYYY-MM-DD)
    time: Optional[str] = None  # HH:MM


@app.post("/api/projects/{pid}/render")
def render(pid: str, body: Optional[RenderBody] = None, s: Service = S):
    return s.render(pid, body.date if body else None, body.time if body else None)


Coord = Annotated[float, Field(ge=-1000, le=1000)]


class ViewCamera(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pos: Annotated[list[Coord], Field(min_length=3, max_length=3)]     # 웹 3D 좌표 (m, Y가 위)
    target: Annotated[list[Coord], Field(min_length=3, max_length=3)]
    fov: float = Field(ge=10, le=120)                                   # 세로 화각 (도)


class PhotoProduct(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: str = Field(pattern=r"^[A-Za-z0-9_.-]{2,40}$")
    box: Annotated[list[Annotated[float, Field(ge=0, le=1)]], Field(min_length=4, max_length=4)]  # 화면 자리 (0~1)


class PhotoObject(BaseModel):
    """화면에 보이는 물건 하나: 배치 id, 스캔 가구 'obj:<id>', 공유기 'router'"""
    model_config = ConfigDict(extra="forbid")
    ref: str = Field(pattern=r"^(router|obj:[A-Za-z0-9_-]{1,40}|[A-Za-z0-9_-]{1,40})$")
    box: Annotated[list[Annotated[float, Field(ge=0, le=1)]], Field(min_length=4, max_length=4)]  # 화면 자리 (0~1)


class PhotoDaylight(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    time: Optional[str] = Field(None, pattern=r"^\d{2}:\d{2}$")


class PhotorealIn(BaseModel):
    image: str = Field(max_length=12_000_000)  # 지금 3D 화면 (data URL)
    mask: str = Field(max_length=12_000_000)   # 같은 시점, LG 제품만 흰색
    spot: Optional[str] = Field(None, pattern=r"^[A-Za-z0-9_:-]{1,60}$")  # 둘러보기에서 들르는 곳 (곳마다 한 장씩 남긴다)
    camera: Optional[ViewCamera] = None  # 지금 시점. 이미지 AI를 못 쓸 때 서버의 Blender가 같은 자리에서 그린다
    products: Optional[list[PhotoProduct]] = Field(None, max_length=24)  # 화면에 보이는 LG 제품 (실제 사진을 참고로)
    daylight: Optional[PhotoDaylight] = None  # 채광 화면에서 고른 날짜·시각 (그 해로 비춘다)
    objects: Optional[list[PhotoObject]] = Field(None, max_length=120)  # 화면에 보이는 물건 전부 (이것만 그 자리에 그리게)
    frame: Optional[Annotated[list[Annotated[float, Field(ge=0, le=1)]], Field(min_length=4, max_length=4)]] = None  # 3:2 판 안의 화면 자리


@app.post("/api/projects/{pid}/photoreal")
def photoreal(pid: str, body: PhotorealIn, s: Service = S):
    return s.photoreal(pid, body.image, body.mask, body.spot, body.camera.model_dump() if body.camera else None,
                       [x.model_dump() for x in body.products] if body.products else None,
                       body.daylight.model_dump() if body.daylight else None,
                       [x.model_dump() for x in body.objects] if body.objects is not None else None, body.frame)


@app.get("/api/projects/{pid}/photoreal/spots")
def photoreal_spots(pid: str, s: Service = S):
    return s.photoreal_spots(pid)


@app.get("/api/projects/{pid}/photoreal/spots/{name}")
def photoreal_spot_file(pid: str, name: str, s: Service = S):
    p = s.photoreal_spot_path(pid, name)
    if p is None:
        raise HTTPException(404, "아직 생성되지 않음")
    return FileResponse(p, headers={"Cache-Control": "no-store"})


@app.get("/api/projects/{pid}/zones/{zid}/recommendations")
def recommend(pid: str, zid: str, category: Optional[str] = None, s: Service = S):
    return s.recommend(pid, zid, category)


@app.get("/api/projects/{pid}/results")
def results(pid: str, s: Service = S):
    return s.results(pid)


@app.post("/api/projects/{pid}/install-request", status_code=201)
def install_request(pid: str, body: RequestIn, s: Service = S):
    return s.create_install_request(pid, body.name, body.contact, body.address, body.preferred_at)


@app.get("/api/projects/{pid}/files/before.glb")
def before_file(pid: str, s: Service = S):
    return FileResponse(s.before_glb(pid), headers={"Cache-Control": "no-store"})


# ---- 우리 집 정보 · 보유 가전 · 설비 핀 (docs/specs/utility-pins.md) ----
class _Strict(BaseModel):
    model_config = {"extra": "forbid"}


class ApplianceIn(_Strict):
    category: str = Field(min_length=1, max_length=40)
    sku: Optional[str] = Field(default=None, max_length=40)


class SpaceIn(_Strict):
    on: bool = False
    sink: Literal["keep", "move", "unknown"] = "unknown"
    utility: Literal["existing", "consider", "unknown"] = "unknown"


class SpacesIn(_Strict):
    kitchen: Optional[SpaceIn] = None
    living: Optional[SpaceIn] = None
    veranda: Optional[SpaceIn] = None
    other: Optional[SpaceIn] = None


class HomeProfileIn(_Strict):
    people: Literal["1인", "2인", "3인", "4인 이상", "unknown"] = "unknown"
    owned: Optional[list[ApplianceIn]] = Field(default=None, max_length=30)
    planned: list[ApplianceIn] = Field(default_factory=list, max_length=30)
    remodel: Literal["none", "partial", "full", "unknown"] = "unknown"
    spaces: SpacesIn = Field(default_factory=SpacesIn)


XZ = Annotated[list[float], Field(min_length=2, max_length=2)]


class OwnedPlaceIn(_Strict):
    center_xz: XZ
    yaw_rad: float = 0.0
    wall_id: Optional[str] = Field(default=None, max_length=40)
    precision: Literal["exact", "approx"] = "exact"
    approx_label: Optional[str] = Field(default=None, max_length=40)
    source: Literal["user", "measured", "floorplan", "scan"] = "user"
    host_id: Optional[str] = Field(default=None, max_length=40, description="가구 칸에 넣었으면 그 가구 배치 id")
    space: Optional[Literal["kitchen", "living", "veranda", "other"]] = Field(default=None, description="온보딩 공간. 영역 안이면 영역 용도를 따른다")


class PlanPlaceIn(_Strict):
    center_xz: XZ
    yaw_rad: float = 0.0


class OwnedPatch(_Strict):
    place: Optional[OwnedPlaceIn] = None
    plan_place: Optional[PlanPlaceIn] = None
    keep: Optional[bool] = None


class RouteIn(_Strict):
    length_m: Optional[float] = Field(default=None, gt=0, le=30, description="직접 잰 실제 호스·배관 경로 길이 (m)")
    note: Optional[str] = Field(default=None, max_length=80)


class PinIn(_Strict):
    kind: Literal["power", "water", "drain"]
    status: Literal["existing", "estimated", "candidate"]
    source: Literal["user", "measured", "floorplan", "scan", "estimate"] = "user"
    xz: XZ
    wall_id: Optional[str] = Field(default=None, max_length=40)
    height_m: Optional[float] = Field(default=None, ge=0, le=3)
    route: Optional[RouteIn] = None
    conn_checked: bool = False
    for_id: Optional[str] = Field(default=None, max_length=40)
    from_pin: Optional[str] = Field(default=None, max_length=40)
    space: Optional[Literal["kitchen", "living", "veranda", "other"]] = Field(default=None, description="온보딩 공간. 영역 안이면 영역 용도를 따른다")


class PinPatch(_Strict):
    status: Optional[Literal["existing", "estimated", "candidate"]] = None
    confirm: bool = False
    xz: Optional[XZ] = None
    wall_id: Optional[str] = Field(default=None, max_length=40)
    height_m: Optional[float] = Field(default=None, ge=0, le=3)
    route: Optional[RouteIn] = None
    conn_checked: Optional[bool] = None
    for_id: Optional[str] = Field(default=None, max_length=40)
    space: Optional[Literal["kitchen", "living", "veranda", "other"]] = None


@app.get("/api/home/template")
def home_template(s: Service = S):
    return s.home_template()


@app.get("/api/projects/{pid}/home")
def home_get(pid: str, s: Service = S):
    return s.get_home(pid)


@app.put("/api/projects/{pid}/home/profile")
def home_profile(pid: str, body: HomeProfileIn, s: Service = S):
    return s.put_home_profile(pid, body.model_dump(exclude_none=True))


@app.post("/api/projects/{pid}/home/skip")
def home_skip(pid: str, s: Service = S):
    return s.skip_home(pid)


@app.patch("/api/projects/{pid}/owned/{oid}")
def owned_patch(pid: str, oid: str, body: OwnedPatch, s: Service = S):
    return s.patch_owned(pid, oid, body.model_dump(exclude_unset=True))


@app.post("/api/projects/{pid}/pins")
def pin_add(pid: str, body: PinIn, s: Service = S):
    return s.add_pin(pid, body.model_dump())


@app.patch("/api/projects/{pid}/pins/{pin_id}")
def pin_patch(pid: str, pin_id: str, body: PinPatch, s: Service = S):
    return s.patch_pin(pid, pin_id, body.model_dump(exclude_unset=True))


@app.delete("/api/projects/{pid}/pins/{pin_id}")
def pin_delete(pid: str, pin_id: str, s: Service = S):
    return s.delete_pin(pid, pin_id)


@app.get("/api/projects/{pid}/utility-check")
def utility_check(pid: str, s: Service = S):
    return s.utility_check(pid)


@app.get("/api/projects/{pid}/install-check")
def install_check(pid: str, s: Service = S):
    return s.install_check(pid)


@app.post("/api/projects/{pid}/floorplan", status_code=201)
async def upload_floorplan(pid: str, file: UploadFile = File(...), s: Service = S):
    data = await file.read()
    if len(data) > MAX_PLAN_UPLOAD:
        raise HTTPException(413, "도면 파일이 너무 커요. 20MB 아래로 올려 주세요")
    s.set_floorplan(pid, data, file.filename or "floorplan.png")
    return await run_in_threadpool(s.apply_floorplan, pid)  # 스캔한 집이면 도면 치수로 벽 길이를 맞춘다


class PlanPlaceIn(BaseModel):
    model_config = {"extra": "forbid"}
    auto: bool = False
    rot_deg: float | None = None
    scale: float | None = None
    tx: float | None = None
    ty: float | None = None


@app.get("/api/projects/{pid}/floorplan/place")
def get_floorplan_place(pid: str, s: Service = S):
    return s.floorplan_place(pid)


@app.put("/api/projects/{pid}/floorplan/place")
def put_floorplan_place(pid: str, body: PlanPlaceIn, s: Service = S):
    """스캔한 부분을 도면 위 어디에 놓을지: 사람이 놓은 자리 또는 auto=true면 코드가 다시 찾은 자리"""
    return s.set_floorplan_place(pid, body.rot_deg, body.scale, body.tx, body.ty, auto=body.auto)


class PlanChoiceIn(BaseModel):
    model_config = {"extra": "forbid"}
    key: str = Field(min_length=1, max_length=64)
    pick: Literal["scan", "plan"]


@app.put("/api/projects/{pid}/floorplan/choice")
def put_floorplan_choice(pid: str, body: PlanChoiceIn, s: Service = S):
    """도면과 다른 벽 하나를 스캔대로/도면대로"""
    return s.set_floorplan_choice(pid, body.key, body.pick)


@app.delete("/api/projects/{pid}/floorplan")
def delete_floorplan(pid: str, s: Service = S):
    return s.clear_floorplan(pid)


@app.get("/api/projects/{pid}/files/floorplan")
def floorplan_file(pid: str, s: Service = S):
    hit = s.floorplan_path(pid)
    if hit is None:
        raise HTTPException(404, "도면 없음")
    return FileResponse(hit[0], media_type=hit[1], headers={"Cache-Control": "no-store"})


@app.get("/api/projects/{pid}/files/{name}")
def project_file(pid: str, name: str, s: Service = S):
    allowed = {"scene.glb": "scene/scene.glb", "render.png": "scene/render.png", "photoreal.png": "scene/photoreal.png",
               "room.json": "scan/room.json"}
    if name not in allowed:
        raise HTTPException(404)
    p = s.pdir(pid) / allowed[name]
    if not p.exists():
        raise HTTPException(404, "아직 생성되지 않음")
    return FileResponse(p, headers={"Cache-Control": "no-store"})


def find_conditions(
    category: Optional[str] = None,
    use: Optional[str] = Query(None, description="공간 용도 (kitchen, living, ...)"),
    install: Optional[Literal["built_in", "freestanding"]] = None,
    capacity_min: Optional[float] = Query(None, ge=0, description="용량 L 이상"),
    capacity_max: Optional[float] = Query(None, ge=0, description="용량 L 이하"),
    color: Optional[Literal["화이트", "베이지", "실버·그레이", "블랙", "그린", "기타"]] = None,
    price_min: Optional[int] = Query(None, ge=0, description="원"),
    price_max: Optional[int] = Query(None, ge=0, description="원"),
    space_w: Optional[float] = Query(None, gt=0, le=20000, description="설치 공간 폭 mm"),
    space_h: Optional[float] = Query(None, gt=0, le=20000, description="설치 공간 높이 mm"),
    space_d: Optional[float] = Query(None, gt=0, le=20000, description="설치 공간 깊이 mm"),
    fits_only: bool = False,
    sort: Literal["recommended", "size", "price"] = "recommended",
    limit: Optional[int] = Query(None, ge=1, le=500),
) -> Conditions:
    return Conditions(category=category, zone=use, install=install, capacity_min=capacity_min, capacity_max=capacity_max,
                      color=color, price_min=price_min, price_max=price_max, space_w=space_w, space_h=space_h,
                      space_d=space_d, fits_only=fits_only, sort=sort, limit=limit)


@app.get("/api/catalog/find")
def catalog_find(cond: Conditions = Depends(find_conditions), s: Service = S):
    """조건(종류·용량·색상·가격·설치 공간)으로 제품 찾기. 판정과 순서는 서버가 계산한다."""
    return s.find(cond)


@app.get("/api/projects/{pid}/find")
def project_find(pid: str, zone_id: Optional[str] = None, cond: Conditions = Depends(find_conditions), s: Service = S):
    """같은 조건 찾기를 우리 집 기준으로: 공간 치수를 안 넣으면 그려 둔 영역에 들어가는지로 판정한다."""
    return s.find(cond, pid, zone_id)


@app.get("/api/catalog/families")
def catalog_families(s: Service = S):
    fams = s.catalog.families()
    for f in fams:
        for v in f["variants"]:
            v["benefit"] = s.benefit(v["sku"], v.get("price_krw"))
    return fams


@app.get("/api/catalog/benefits")
def catalog_benefits(s: Service = S):
    """할인 기준 시각·카드 결제일 할인 조건·안내 문구. 모델별 할인은 /api/catalog 각 제품의 benefit."""
    return s.benefits_meta()


@app.get("/api/catalog")
def catalog(category: Optional[str] = None, zone: Optional[str] = None, q: Optional[str] = None, s: Service = S):
    return [{**p.model_dump(), "benefit": s.benefit(p.sku, p.price_krw)} for p in s.catalog.search(category, zone, q)]


SAMPLES = {"synthetic_room.usdz", "apt_living_kitchen.usdz", "studio_living.usdz", "ugscan_2026-11-18.usdz"}


@app.get("/api/samples/{name}")
def sample_scan(name: str):
    if name not in SAMPLES:
        raise HTTPException(404)
    return FileResponse(config.ROOT / "data" / "samples" / name, filename=name)


if WEB_DIR.exists():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")


def run():
    import uvicorn
    uvicorn.run("api.main:app", host=os.getenv("API_HOST", "127.0.0.1"), port=int(os.getenv("API_PORT", 8000)))


if __name__ == "__main__":
    run()
