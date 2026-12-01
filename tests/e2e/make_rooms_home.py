# 걸어 보기 점검용 집: 거실 + 방 두 개, 칸막이 벽에 문 둘. 도면 읽기(AI) 없이 바로 만든다.
#   STORAGE_DIR=./storage uv run python tests/e2e/make_rooms_home.py   → "p_xxx 토큰" 출력
from worker.plan_room import PlanRead, PlanWall, PlanOpening
from core.service import Service
W = lambda a,b,c,d,e=True: PlanWall(x1=a,y1=b,x2=c,y2=d,exterior=e)
# 8 m x 6 m: 거실(왼쪽 5 m) + 방 두 개(오른쪽 위·아래)
walls = [W(0,0,8000,0), W(8000,0,8000,6000), W(8000,6000,0,6000), W(0,6000,0,0),
         W(5000,0,5000,6000,False), W(5000,3000,8000,3000,False)]
ops = [PlanOpening(type="door", wall=4, offset_mm=1000, width_mm=900),
       PlanOpening(type="door", wall=4, offset_mm=4200, width_mm=900),
       PlanOpening(type="window", wall=0, offset_mm=1500, width_mm=2000),
       PlanOpening(type="door", wall=3, offset_mm=2000, width_mm=900)]
plan = PlanRead(readable=True, scale_from="dimensions", walls=walls, openings=ops)
s = Service()
p = s.create_project_from_plan(b"x", "two-rooms.png", name="방 세 개", reader=lambda *a: plan)
print(p["project_id"], p.get("share_token"))
