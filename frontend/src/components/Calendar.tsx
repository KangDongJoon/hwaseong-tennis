import { useState } from "react";
import type { DateRange, Day } from "../types";
import { addMonths, calendarCells } from "../format";

const WEEK = ["일", "월", "화", "수", "목", "금", "토"];

interface Props {
  month: string; // YYYY-MM
  minMonth: string;
  maxMonth: string;
  today: string;
  range: DateRange;
  days: Map<string, Day>; // 보이는 달의 조회 결과 (요일 구분에 맞지 않는 날은 없음)
  loading: boolean;
  onMonthChange: (ym: string) => void;
  onSelect: (range: DateRange) => void;
}

export function Calendar({ month, minMonth, maxMonth, today, range, days, loading, onMonthChange, onSelect }: Props) {
  // 첫 클릭으로 시작일을 잡고, 두 번째 클릭으로 기간을 완성한다.
  const [anchor, setAnchor] = useState<string | null>(null);
  const [y, m] = month.split("-").map(Number);

  const pick = (date: string) => {
    if (!anchor) {
      setAnchor(date);
      onSelect({ from: date, to: date });
      return;
    }
    onSelect(anchor <= date ? { from: anchor, to: date } : { from: date, to: anchor });
    setAnchor(null);
  };

  return (
    <div className="calendar">
      <div className="cal-head">
        <button
          className="cal-nav"
          aria-label="이전 달"
          disabled={month <= minMonth}
          onClick={() => onMonthChange(addMonths(month, -1))}
        >
          ‹
        </button>
        <strong>
          {y}년 {m}월
        </strong>
        <button
          className="cal-nav"
          aria-label="다음 달"
          disabled={month >= maxMonth}
          onClick={() => onMonthChange(addMonths(month, 1))}
        >
          ›
        </button>
      </div>

      <div className={loading ? "cal-grid dim" : "cal-grid"} role="grid">
        {WEEK.map((w, i) => (
          <div key={w} className={`cal-week ${i === 0 ? "sun" : i === 6 ? "sat" : ""}`}>
            {w}
          </div>
        ))}
        {calendarCells(month).map((date, i) => {
          if (!date) return <div key={`blank-${i}`} />;
          const day = days.get(date);
          const past = date < today;
          const dow = i % 7;
          const inRange = date >= range.from && date <= range.to;
          const cls = [
            "cal-day",
            past && "past",
            !day && !past && "muted",
            inRange && "in-range",
            (date === range.from || date === range.to) && "edge",
            date === today && "today",
            (dow === 0 || day?.holiday_name) && "sun",
            dow === 6 && "sat",
          ]
            .filter(Boolean)
            .join(" ");

          return (
            <button
              key={date}
              className={cls}
              disabled={past}
              onClick={() => pick(date)}
              aria-pressed={inRange}
              title={day?.holiday_name ?? undefined}
            >
              <span className="cal-num">{Number(date.slice(8))}</span>
              <span className="cal-count">
                {past || !day ? "" : !day.is_open ? "미오픈" : day.slots.length > 0 ? day.slots.length : "·"}
              </span>
            </button>
          );
        })}
      </div>

      <p className="cal-hint">
        {anchor ? "끝 날짜를 누르세요 (같은 날을 누르면 하루만)" : "날짜를 누르면 하루, 두 번 누르면 기간을 선택합니다"}
      </p>
    </div>
  );
}
