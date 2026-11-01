"""조회 화면을 띄워 둔 방문자를 흉내 내는 부하 테스트.

프론트엔드(App.tsx)와 같은 순서로 요청한다.
- 처음 열 때: 코트 목록, 상태, 선택 기간 목록(7일), 달력(이번 달 남은 날)
- 이후 POLL_SEC마다: 상태 + 목록 + 달력 (실제 화면은 60초)

POLL_SEC를 줄이면 같은 사용자 수로 더 센 부하를 줄 수 있다.
"""

import os
import calendar
from datetime import datetime, timedelta, timezone

from locust import HttpUser, constant, task

KST = timezone(timedelta(hours=9))
POLL_SEC = float(os.getenv("POLL_SEC", "60"))


def kst_ranges() -> tuple[dict, dict]:
    today = datetime.now(KST).date()
    last_day = calendar.monthrange(today.year, today.month)[1]
    common = {"only_available": "true", "day_type": "all"}
    list_range = {"date_from": today.isoformat(), "date_to": (today + timedelta(days=6)).isoformat(), **common}
    cal_range = {"date_from": today.isoformat(), "date_to": today.replace(day=last_day).isoformat(), **common}
    return list_range, cal_range


class Visitor(HttpUser):
    wait_time = constant(POLL_SEC)

    def on_start(self):
        self.list_range, self.cal_range = kst_ranges()
        self.client.get("/api/courts")
        self.poll()

    @task
    def poll(self):
        self.client.get("/api/status")
        self.client.get("/api/availability", params=self.list_range, name="/api/availability [목록]")
        self.client.get("/api/availability", params=self.cal_range, name="/api/availability [달력]")
