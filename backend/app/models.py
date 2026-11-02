from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

# 시각 컬럼은 모두 KST 기준 naive datetime으로 저장한다.


class Slot(Base):
    __tablename__ = "slots"

    court_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    begin: Mapped[str] = mapped_column(String(5), primary_key=True)  # "HH:MM"
    end: Mapped[str] = mapped_column(String(5))
    status: Mapped[str] = mapped_column(String(16))
    fetched_at: Mapped[datetime] = mapped_column(DateTime)


class FetchLog(Base):
    __tablename__ = "fetch_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    court_id: Mapped[int] = mapped_column(Integer, index=True)
    year_month: Mapped[str] = mapped_column(String(7))  # "YYYY-MM"
    ok: Mapped[bool] = mapped_column(Boolean)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class Alert(Base):
    """방문자가 등록한 빈 코트 알림 조건. 기간이 지나면 지운다."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token: Mapped[str] = mapped_column(String(32), unique=True, index=True)  # 등록자만 아는 관리용 키
    subscription_enc: Mapped[str] = mapped_column(Text)  # 웹 푸시 구독 정보(JSON) 암호문 (app.security)
    endpoint_hash: Mapped[str] = mapped_column(String(64), index=True)  # 같은 기기(endpoint)인지 비교하는 용도
    date_from: Mapped[date] = mapped_column(Date)
    date_to: Mapped[date] = mapped_column(Date, index=True)
    facilities: Mapped[str] = mapped_column(Text, default="")  # 쉼표 구분, 빈 문자열이면 전체
    day_type: Mapped[str] = mapped_column(String(8), default="all")  # all / weekday / weekend
    time_from: Mapped[str | None] = mapped_column(String(5), nullable=True)  # 슬롯 시작 시각 하한 "HH:MM"
    time_to: Mapped[str | None] = mapped_column(String(5), nullable=True)  # 슬롯 시작 시각 상한 (포함)
    notified: Mapped[str] = mapped_column(Text, default="")  # 마지막으로 알린 빈 슬롯 키("YYYY-MM-DD/court_id/begin") 쉼표 구분
    last_notified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # 마지막 발송 시각. 재알림 간격 계산용
    created_at: Mapped[datetime] = mapped_column(DateTime)


class Visit(Base):
    """하루 단위 고유 방문자. 원래 IP 대신 그날의 salt로 만든 해시만 저장한다 (app.visits)."""

    __tablename__ = "visits"
    __table_args__ = (UniqueConstraint("date", "visitor_hash", name="uq_visits_date_visitor"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[date] = mapped_column(Date)
    visitor_hash: Mapped[str] = mapped_column(String(64))
    views: Mapped[int] = mapped_column(Integer, default=1)  # 그날 이 방문자가 화면을 연 횟수
