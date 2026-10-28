import type { Day } from "../types";
import { STATUS_LABEL, dateLabel, groupByTime } from "../format";

export function DayCard({ day }: { day: Day }) {
  const groups = groupByTime(day.slots);
  const available = day.slots.filter((s) => s.status === "available").length;

  return (
    <section className={day.is_holiday ? "day weekend" : "day"}>
      <header className="day-head">
        <h2>{dateLabel(day.date, day.weekday)}</h2>
        {day.holiday_name && <span className="tag">{day.holiday_name}</span>}
        {day.is_open && <span className="day-count">{available > 0 ? `빈 코트 ${available}` : ""}</span>}
      </header>

      {!day.is_open ? (
        <p className="day-empty">아직 예약이 열리지 않았습니다</p>
      ) : groups.length === 0 ? (
        <p className="day-empty">조건에 맞는 빈 코트가 없습니다</p>
      ) : (
        <ul className="times">
          {groups.map((g) => (
            <li key={g.begin} className="time-row">
              <span className="time">
                {g.begin}–{g.end}
              </span>
              <span className="courts">
                {g.slots.map((s) =>
                  s.status === "available" ? (
                    <a
                      key={s.court_id}
                      className="court"
                      href={s.reserve_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      title={`${s.facility} ${s.court_no}번 코트 · 공식 사이트에서 예약`}
                    >
                      {s.facility} {s.court_no}
                    </a>
                  ) : (
                    <span key={s.court_id} className={`court taken ${s.status}`} title={STATUS_LABEL[s.status]}>
                      {s.facility} {s.court_no}
                    </span>
                  ),
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
