from dataclasses import dataclass


@dataclass(frozen=True)
class Court:
    id: int  # 통합예약시스템 stadiumIdx
    facility: str
    court_no: int

    @property
    def name(self) -> str:
        return f"{self.facility} {self.court_no}번"


COURTS: list[Court] = [
    Court(213, "돌모루", 8),
    Court(245, "중동", 1),
    Court(246, "중동", 2),
    Court(212, "금반저류지", 1),
    Court(243, "금반저류지", 2),
    Court(193, "여울공원", 1),
    Court(195, "여울공원", 2),
    Court(196, "여울공원", 3),
    Court(230, "왕배산", 1),
    Court(231, "왕배산", 2),
    Court(235, "왕배산", 5),
    Court(236, "왕배산", 6),
    Court(237, "왕배산", 7),
    Court(238, "왕배산", 8),
]

COURTS_BY_ID: dict[int, Court] = {c.id: c for c in COURTS}

FACILITIES: list[str] = list(dict.fromkeys(c.facility for c in COURTS))


def reserve_url(base_url: str, court_id: int) -> str:
    return f"{base_url}/1053/3026/stadiumDetail.do?stadiumIdx={court_id}"
