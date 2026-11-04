import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { createAlert, deleteAlert, fetchAlerts } from "../api";
import { addDays } from "../format";
import { pushSupport, subscribePush } from "../push";
import type { Alert, ChatCondition, DateRange, DayType } from "../types";
import { DAY_TYPES } from "./FilterBar";

const TOKENS_KEY = "hwaseong-tennis:alert-tokens";

const SUPPORT_MESSAGE = {
  unsupported: "이 브라우저는 알림을 지원하지 않습니다. 크롬, 엣지, 사파리, 파이어폭스 최신 버전에서 열어 주세요.",
  "ios-home-screen": "아이폰은 공유 버튼 → '홈 화면에 추가'로 설치한 뒤, 홈 화면 아이콘으로 열어야 알림을 받을 수 있습니다.",
  denied: "이 사이트의 알림이 차단되어 있습니다. 브라우저 주소창의 사이트 설정에서 알림을 허용해 주세요.",
} as const;
// 백엔드 alerts.py의 MAX_DAYS_AHEAD, MAX_SPAN_DAYS와 같게 유지한다.
const MAX_DAYS_AHEAD = 62;
const MAX_SPAN_DAYS = 31;
const HOURS = Array.from({ length: 16 }, (_, i) => `${String(i + 6).padStart(2, "0")}:00`); // 06:00~21:00

function load(key: string, fallback: string): string {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

function save(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // 저장소를 쓸 수 없는 환경이면 무시한다.
  }
}

function loadTokens(): string[] {
  try {
    const parsed = JSON.parse(load(TOKENS_KEY, "[]"));
    return Array.isArray(parsed) ? parsed.filter((t) => typeof t === "string") : [];
  } catch {
    return [];
  }
}

interface Props {
  facilities: string[];
  today: string;
  range: DateRange; // 달력에서 고른 기간을 알림 기간의 기본값으로 쓴다.
  preset: { condition: ChatCondition; seq: number } | null; // 챗봇의 '알림 받기'. seq로 같은 조건도 다시 반영한다.
}

export function AlertPanel({ facilities, today, range, preset }: Props) {
  const [tokens, setTokens] = useState<string[]>(loadTokens);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [support, setSupport] = useState(pushSupport);
  const [dateFrom, setDateFrom] = useState(range.from);
  const [dateTo, setDateTo] = useState(range.to);
  const [dayType, setDayType] = useState<DayType>("all");
  const [timeFrom, setTimeFrom] = useState("");
  const [timeTo, setTimeTo] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const panelRef = useRef<HTMLElement>(null);

  // 챗봇이 찾은 조건을 채우고 패널로 이동한다. 등록은 사용자가 조건을 보고 직접 누른다.
  useEffect(() => {
    if (!preset) return;
    const c = preset.condition;
    setDateFrom(c.date_from);
    setDateTo(c.date_to);
    setDayType(c.day_type);
    setTimeFrom(c.time_from ?? "");
    setTimeTo(c.time_to ?? "");
    setSelected(c.facilities);
    setMessage({ ok: true, text: `챗봇 조건을 채웠습니다: ${c.label}. 확인 후 '이 기기로 알림 받기'를 눌러 주세요.` });
    panelRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [preset]);

  // 달력에서 다른 기간을 고르면 알림 기간도 따라간다.
  useEffect(() => {
    setDateFrom(range.from);
    setDateTo(range.to);
  }, [range]);

  useEffect(() => {
    save(TOKENS_KEY, JSON.stringify(tokens));
  }, [tokens]);

  useEffect(() => {
    if (tokens.length === 0) {
      setAlerts([]);
      return;
    }
    fetchAlerts(tokens)
      .then((list) => {
        setAlerts(list);
        // 날짜가 지나 서버에서 지워진 알림의 토큰은 정리한다.
        const alive = new Set(list.map((a) => a.token));
        if (tokens.some((t) => !alive.has(t))) setTokens(tokens.filter((t) => alive.has(t)));
      })
      .catch(() => {});
  }, [tokens]);

  const toggle = (name: string) =>
    setSelected((cur) => (cur.includes(name) ? cur.filter((f) => f !== name) : [...cur, name]));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      const subscription = await subscribePush();
      const alert = await createAlert({
        subscription,
        date_from: dateFrom,
        date_to: dateTo < dateFrom ? dateFrom : dateTo,
        facilities: selected,
        day_type: dayType,
        time_from: timeFrom || null,
        time_to: timeTo || null,
      });
      setTokens((cur) => [...cur, alert.token]);
      setMessage({ ok: true, text: "등록했습니다. 이 기기에 확인 알림이 왔는지 보세요." });
    } catch (err) {
      setMessage({ ok: false, text: err instanceof Error ? err.message : String(err) });
    }
    setSupport(pushSupport()); // 권한 요청에서 '차단'을 눌렀을 수 있다.
    setBusy(false);
  };

  const remove = async (token: string) => {
    try {
      await deleteAlert(token);
    } catch {
      // 이미 지워진 알림이면 목록에서만 뺀다.
    }
    setTokens((cur) => cur.filter((t) => t !== token));
  };

  return (
    <section className="alert-panel" ref={panelRef}>
      <h2>빈자리 알림</h2>
      <p className="alert-hint">
        조건에 맞는 빈 코트가 생기면 이 기기로 알림을 보내 드립니다. 기본 시간대 규칙(평일 18시 이후, 주말·공휴일
        전체) 안에서 시작 시각으로 더 좁힐 수 있습니다.
      </p>
      <p className="alert-hint">
        휴대폰은 브라우저를 꺼도 알림이 옵니다. PC는 브라우저가 실행 중일 때 옵니다. 30분 안에 전달하지 못한 알림은
        버려집니다. 기기마다 따로 등록해 주세요.
      </p>
      {support !== "ok" && (
        <p className="alert-msg" role="status">
          {SUPPORT_MESSAGE[support]}
        </p>
      )}

      <form onSubmit={submit} className="alert-form">
        <div className="alert-dates">
          <label>
            시작일
            <input
              type="date"
              required
              min={today}
              max={addDays(today, MAX_DAYS_AHEAD)}
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
            />
          </label>
          <label>
            종료일
            <input
              type="date"
              required
              min={dateFrom}
              max={addDays(dateFrom, MAX_SPAN_DAYS - 1)}
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
            />
          </label>
        </div>

        <div className="segment" role="radiogroup" aria-label="알림 요일 구분">
          {DAY_TYPES.map((t) => (
            <button
              type="button"
              key={t.value}
              role="radio"
              aria-checked={dayType === t.value}
              title={t.hint}
              onClick={() => setDayType(t.value)}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="alert-dates">
          <label>
            시작 시각부터
            <select value={timeFrom} onChange={(e) => setTimeFrom(e.target.value)}>
              <option value="">제한 없음</option>
              {HOURS.map((h) => (
                <option key={h} value={h}>
                  {h}
                </option>
              ))}
            </select>
          </label>
          <label>
            시작 시각까지
            <select value={timeTo} onChange={(e) => setTimeTo(e.target.value)}>
              <option value="">제한 없음</option>
              {HOURS.filter((h) => !timeFrom || h >= timeFrom).map((h) => (
                <option key={h} value={h}>
                  {h}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="filter-row wrap" role="group" aria-label="알림 시설">
          <button
            type="button"
            className="chip"
            aria-pressed={selected.length === 0}
            onClick={() => setSelected([])}
          >
            전체 시설
          </button>
          {facilities.map((name) => (
            <button
              type="button"
              key={name}
              className="chip"
              aria-pressed={selected.includes(name)}
              onClick={() => toggle(name)}
            >
              {name}
            </button>
          ))}
        </div>

        <button type="submit" className="alert-submit" disabled={busy || support !== "ok"}>
          {busy ? "등록 중…" : "이 기기로 알림 받기"}
        </button>
        {message && (
          <p className={message.ok ? "alert-msg ok" : "alert-msg"} role="status">
            {message.text}
          </p>
        )}
      </form>

      {alerts.length > 0 && (
        <ul className="alert-list">
          {alerts.map((a) => (
            <li key={a.token}>
              <span>{a.label}</span>
              <button type="button" onClick={() => remove(a.token)} aria-label={`${a.label} 알림 삭제`}>
                삭제
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
