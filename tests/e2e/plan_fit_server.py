"""도면에 맞추기 점검용 서버: AI 대신 정해 둔 도면 읽기 결과를 돌려준다. 시연에는 쓰지 않는다.

    uv run python tests/e2e/plan_fit_server.py [포트]       (다른 창)
    node tests/e2e/plan_fit.js http://localhost:포트 [스크린샷 폴더]

도면 그림(tests/e2e/out/plan_fit_plan.png)도 같은 벽으로 그려 둔다. 스캔(synthetic_room, 안쪽 5.2 × 3.6 m)은
이 도면의 왼쪽 아래 방이고, 도면은 그림 기준으로 90° 돌아가 있고 그 방 폭이 5.23 m다.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from worker.plan_room import PlanOpening, PlanRead, PlanWall

OUT = Path(__file__).parent / "out"
PX_PER_M, PAD = 60, 80


def plan_read() -> PlanRead:
    f = lambda x, y: (round((10 - y) * 1000), round(x * 1000))
    m = float(os.getenv("PLAN_ROOM_W", "5.23")) + 0.05  # PLAN_ROOM_W=5.5: 도면이 스캔보다 30 cm 넓다 (plan_diff.js)
    lines = [((-0.1, -0.1), (m + 3.95, -0.1), True), ((m + 3.95, -0.1), (m + 3.95, 7.0), True),
             ((m + 3.95, 7.0), (-0.1, 7.0), True), ((-0.1, 7.0), (-0.1, -0.1), True),
             ((m, -0.1), (m, 7.0), False), ((-0.1, 3.7), (m, 3.7), False), ((m, 2.8), (m + 3.95, 2.8), False)]
    walls = [PlanWall(x1=f(*a)[0], y1=f(*a)[1], x2=f(*b)[0], y2=f(*b)[1], exterior=e) for a, b, e in lines]
    return PlanRead(readable=True, scale_from="dimensions", walls=walls,
                    # 스캔 문(위 벽 x 0.6~1.5)은 도면에서 10 cm 옆, 아래 벽 창은 스캔이 놓쳤다
                    openings=[PlanOpening(type="door", wall=5, offset_mm=800, width_mm=900),
                              PlanOpening(type="window", wall=0, offset_mm=1100, width_mm=1500)])


def draw(read: PlanRead) -> bytes:
    xs = [v for w in read.walls for v in (w.x1, w.x2)]
    ys = [v for w in read.walls for v in (w.y1, w.y2)]
    x0, y0 = min(xs), min(ys)
    px = lambda x, y: (PAD + (x - x0) / 1000 * PX_PER_M, PAD + (y - y0) / 1000 * PX_PER_M)
    im = Image.new("RGB", (int((max(xs) - x0) / 1000 * PX_PER_M) + 2 * PAD, int((max(ys) - y0) / 1000 * PX_PER_M) + 2 * PAD), "white")
    d = ImageDraw.Draw(im)
    for w in read.walls:
        d.line([px(w.x1, w.y1), px(w.x2, w.y2)], fill=(30, 30, 30), width=int((0.2 if w.exterior else 0.1) * PX_PER_M))
    for o in read.openings:  # 문·창: 벽을 끊고 얇은 선
        w = read.walls[o.wall]
        L = ((w.x2 - w.x1) ** 2 + (w.y2 - w.y1) ** 2) ** 0.5
        ux, uy = (w.x2 - w.x1) / L, (w.y2 - w.y1) / L
        a = (w.x1 + ux * o.offset_mm, w.y1 + uy * o.offset_mm)
        b = (a[0] + ux * o.width_mm, a[1] + uy * o.width_mm)
        d.line([px(*a), px(*b)], fill="white", width=int(0.22 * PX_PER_M))
        d.line([px(*a), px(*b)], fill=(60, 60, 60), width=2)
    d.text((PAD, 24), "PLAN (test)", fill=(60, 60, 60))
    OUT.mkdir(exist_ok=True)
    path = OUT / "plan_fit_plan.png"
    im.save(path)
    return path.read_bytes()


if __name__ == "__main__":
    read = plan_read()
    draw(read)
    from core.service import Service
    Service.plan_reader = staticmethod(lambda data, content_type, name: read)
    import uvicorn
    uvicorn.run("api.main:app", host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else int(os.getenv("API_PORT", 8000)))
