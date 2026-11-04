import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { fetchAvailability, fetchCourts, fetchStatus, recordVisit } from "./api";
import { AlertPanel } from "./components/AlertPanel";
import { ChatPanel } from "./components/ChatPanel";
import { Calendar } from "./components/Calendar";
import { DayCard } from "./components/DayCard";
import { FilterBar } from "./components/FilterBar";
import { StatusBar } from "./components/StatusBar";
import { addDays, addMonths, dateLabel, monthEnd, shortDate, todayKst } from "./format";
import type { Availability, ChatCondition, DateRange, Day, Filters, Status, VisitSummary } from "./types";

const STORAGE_KEY = "hwaseong-tennis:filters";
const REFRESH_MS = 60_000;

const DEFAULT_FILTERS: Filters = {
  facilities: [],
  dayType: "all",
  onlyAvailable: true,
  hideEmptyDays: false,
};

function loadFilters(): Filters {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    return saved ? { ...DEFAULT_FILTERS, ...JSON.parse(saved) } : DEFAULT_FILTERS;
  } catch {
    return DEFAULT_FILTERS;
  }
}

/** 마지막 호출의 결과만 반영하는 비동기 로더. */
function useLatest<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const requestId = useRef(0);

  const run = useCallback(async () => {
    const id = ++requestId.current;
    setLoading(true);
    try {
      const result = await load();
      if (id !== requestId.current) return;
      setData(result);
      setError(null);
    } catch (e) {
      if (id !== requestId.current) return;
      setError(e instanceof Error ? e.message : String(e));
    }
    setLoading(false);
  }, [load]);

  return { data, error, loading, run };
}

export default function App() {
  const today = todayKst();
  const thisMonth = today.slice(0, 7);

  const [filters, setFilters] = useState<Filters>(loadFilters);
  const [range, setRange] = useState<DateRange>({ from: today, to: addDays(today, 6) });
  const [month, setMonth] = useState(thisMonth);
  const [facilities, setFacilities] = useState<string[]>([]);
  const [status, setStatus] = useState<Status | null>(null);
  const [now, setNow] = useState(() => new Date());
  const [visits, setVisits] = useState<VisitSummary | null>(null);
  const [alertPreset, setAlertPreset] = useState<{ condition: ChatCondition; seq: number } | null>(null);
  const presetAlert = useCallback(
    (condition: ChatCondition) => setAlertPreset((cur) => ({ condition, seq: (cur?.seq ?? 0) + 1 })),
    [],
  );

  useEffect(() => {
    fetchCourts()
      .then((groups) => setFacilities(groups.map((g) => g.facility)))
      .catch(() => {});
    // 방문은 화면을 열 때 한 번만 센다. 1분마다 하는 새로고침에는 넣지 않는다.
    recordVisit()
      .then(setVisits)
      .catch(() => {});
  }, []);

  // 선택 기간의 상세 목록
  const list = useLatest<Availability>(useCallback(() => fetchAvailability(range, filters), [range, filters]));

  // 달력 칸에 표시할 날짜별 빈 코트 수 (보이는 달 전체, 잔여만)
  const calRange = useMemo<DateRange>(
    () => ({ from: month === thisMonth ? today : `${month}-01`, to: monthEnd(month) }),
    [month, thisMonth, today],
  );
  const cal = useLatest<Availability>(
    useCallback(() => fetchAvailability(calRange, filters, true), [calRange, filters]),
  );

  const refreshStatus = useCallback(() => {
    fetchStatus()
      .then(setStatus)
      .catch(() => {});
    setNow(new Date());
  }, []);

  const { run: runList } = list;
  const { run: runCal } = cal;
  useEffect(() => {
    runList();
  }, [runList]);
  useEffect(() => {
    runCal();
  }, [runCal]);

  useEffect(() => {
    refreshStatus();
    const timer = setInterval(() => {
      refreshStatus();
      runList();
      runCal();
    }, REFRESH_MS);
    return () => clearInterval(timer);
  }, [refreshStatus, runList, runCal]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(filters));
    } catch {
      // 저장소를 쓸 수 없는 환경이면 무시한다.
    }
  }, [filters]);

  const calDays = useMemo(() => new Map<string, Day>((cal.data?.days ?? []).map((d) => [d.date, d])), [cal.data]);
  const days = (list.data?.days ?? []).filter((d) => !filters.hideEmptyDays || d.slots.length > 0);
  const totalAvailable = days.reduce((n, d) => n + d.slots.filter((s) => s.status === "available").length, 0);
  const fromDay = list.data?.days.find((d) => d.date === range.from);

  return (
    <div className="app">
      <header className="top">
        <h1>
          화성 테니스 빈코트 <span className="badge">비공식</span>
        </h1>
        <StatusBar status={status} now={now} />
      </header>

      <ChatPanel onAlert={presetAlert} />

      <FilterBar filters={filters} facilities={facilities} onChange={setFilters} />

      <div className="layout">
        <aside className="side">
          <Calendar
            month={month}
            minMonth={thisMonth}
            maxMonth={addMonths(thisMonth, 1)}
            today={today}
            range={range}
            days={calDays}
            loading={cal.loading}
            onMonthChange={setMonth}
            onSelect={setRange}
          />
          <AlertPanel facilities={facilities} today={today} range={range} preset={alertPreset} />
        </aside>

        <main>
          <div className="range-summary">
            <strong>
              {range.from === range.to
                ? dateLabel(range.from, fromDay?.weekday ?? "")
                : `${shortDate(range.from)} ~ ${shortDate(range.to)}`}
            </strong>
            {list.data && <span>빈 코트 {totalAvailable}</span>}
          </div>

          {list.error && (
            <div className="error" role="alert">
              데이터를 불러오지 못했습니다. 백엔드 서버가 켜져 있는지 확인해 주세요.
              <small>{list.error}</small>
            </div>
          )}
          {list.loading && !list.data && <p className="loading">불러오는 중…</p>}
          {list.data && days.length === 0 && <p className="loading">조건에 맞는 날짜가 없습니다.</p>}
          <div className={list.loading ? "days dim" : "days"}>
            {days.map((d) => (
              <DayCard key={d.date} day={d} />
            ))}
          </div>
        </main>
      </div>

      <footer className="foot">
        화성특례시 통합예약시스템의 공개 정보를 최대 5분 간격으로 모아 보여주는 비공식 서비스입니다.
        실제 예약 가능 여부와 예약은{" "}
        <a href="https://yeyak.hscity.go.kr" target="_blank" rel="noopener noreferrer">
          공식 사이트
        </a>
        에서 확인하세요.
        {visits && (
          <p className="visits">
            오늘 방문자 {visits.today.toLocaleString()}명 · 누적 {visits.total.toLocaleString()}명
          </p>
        )}
      </footer>
    </div>
  );
}
