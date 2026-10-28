import type { Slot } from "./types";

const KST_OFFSET = "+09:00";

/** 백엔드는 KST naive 시각("2026-10-27T20:09:54")을 보내므로 오프셋을 붙여 해석한다. */
export function parseKst(iso: string): Date {
  return new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + KST_OFFSET);
}

export function todayKst(now: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul" }).format(now);
}

export function addDays(ymd: string, n: number): string {
  const d = new Date(`${ymd}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

/** "YYYY-MM"에 n개월을 더한다. */
export function addMonths(ym: string, n: number): string {
  const [y, m] = ym.split("-").map(Number);
  const idx = y * 12 + (m - 1) + n;
  return `${Math.floor(idx / 12)}-${String((idx % 12) + 1).padStart(2, "0")}`;
}

export function monthEnd(ym: string): string {
  return addDays(`${addMonths(ym, 1)}-01`, -1);
}

/** 달력 칸 목록. 일요일 시작이며 앞쪽 빈칸은 null. */
export function calendarCells(ym: string): (string | null)[] {
  const first = `${ym}-01`;
  const lead = new Date(`${first}T00:00:00Z`).getUTCDay();
  const last = Number(monthEnd(ym).slice(8));
  const cells: (string | null)[] = Array(lead).fill(null);
  for (let d = 1; d <= last; d++) cells.push(`${ym}-${String(d).padStart(2, "0")}`);
  return cells;
}

export function shortDate(ymd: string): string {
  const [, m, d] = ymd.split("-").map(Number);
  return `${m}/${d}`;
}

export function timeAgo(iso: string, now: Date = new Date()): string {
  const min = Math.floor((now.getTime() - parseKst(iso).getTime()) / 60000);
  if (min < 1) return "방금 전";
  if (min < 60) return `${min}분 전`;
  const h = Math.floor(min / 60);
  return h < 24 ? `${h}시간 전` : `${Math.floor(h / 24)}일 전`;
}

export function dateLabel(ymd: string, weekday: string): string {
  const [, m, d] = ymd.split("-").map(Number);
  return `${m}월 ${d}일 (${weekday})`;
}

export interface OpenInfo {
  label: string; // "12월 예약"
  when: string; // "11월 27일 10:00"
  dday: number; // 0이면 오늘
}

export function openInfo(nextOpenIso: string, now: Date = new Date()): OpenInfo {
  const open = parseKst(nextOpenIso);
  const ymd = todayKst(open);
  const [, m, d] = ymd.split("-").map(Number);
  const targetMonth = (m % 12) + 1;
  const dayMs = 86400000;
  const dday = Math.round(
    (Date.parse(`${ymd}T00:00:00Z`) - Date.parse(`${todayKst(now)}T00:00:00Z`)) / dayMs,
  );
  const hhmm = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", hour12: false,
  }).format(open);
  return { label: `${targetMonth}월 예약`, when: `${m}월 ${d}일 ${hhmm}`, dday };
}

/** 같은 시작 시각의 슬롯끼리 묶는다. */
export function groupByTime(slots: Slot[]): { begin: string; end: string; slots: Slot[] }[] {
  const groups = new Map<string, { begin: string; end: string; slots: Slot[] }>();
  for (const s of slots) {
    const g = groups.get(s.begin) ?? { begin: s.begin, end: s.end, slots: [] };
    g.slots.push(s);
    groups.set(s.begin, g);
  }
  return [...groups.values()].sort((a, b) => a.begin.localeCompare(b.begin));
}

export const STATUS_LABEL: Record<Slot["status"], string> = {
  available: "예약가능",
  reserved: "예약완료",
  pending: "결제대기",
  hold: "보류",
  closed: "운영안함",
  unavailable: "불가",
};
