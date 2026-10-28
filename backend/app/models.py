from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text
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
