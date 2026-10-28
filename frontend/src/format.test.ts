import { describe, expect, it } from "vitest";
import {
  addDays, addMonths, calendarCells, dateLabel, groupByTime, monthEnd, openInfo, parseKst, timeAgo, todayKst,
} from "./format";
import type { Slot } from "./types";

const at = (iso: string) => new Date(iso);

describe("format", () => {
  it("parseKst는 오프셋 없는 시각을 KST로 해석한다", () => {
    expect(parseKst("2026-10-27T20:00:00").toISOString()).toBe("2026-10-27T11:00:00.000Z");
    expect(parseKst("2026-10-27T20:00:00+09:00").toISOString()).toBe("2026-10-27T11:00:00.000Z");
  });

  it("todayKst는 KST 기준 날짜를 돌려준다", () => {
    expect(todayKst(at("2026-10-27T15:30:00Z"))).toBe("2026-10-28");
  });

  it("addDays는 월을 넘긴다", () => {
    expect(addDays("2026-10-30", 3)).toBe("2026-11-02");
  });

  it("timeAgo", () => {
    const now = at("2026-10-27T11:15:00Z");
    expect(timeAgo("2026-10-27T20:14:40", now)).toBe("방금 전");
    expect(timeAgo("2026-10-27T20:05:00", now)).toBe("10분 전");
    expect(timeAgo("2026-10-27T17:00:00", now)).toBe("3시간 전");
  });

  it("addMonths와 monthEnd", () => {
    expect(addMonths("2026-12", 1)).toBe("2027-01");
    expect(addMonths("2026-01", -1)).toBe("2025-12");
    expect(monthEnd("2026-11")).toBe("2026-11-30");
    expect(monthEnd("2028-02")).toBe("2028-02-29");
  });

  it("calendarCells는 일요일 시작으로 앞쪽을 비운다", () => {
    const cells = calendarCells("2026-11"); // 11월 1일은 일요일
    expect(cells[0]).toBe("2026-11-01");
    expect(cells).toHaveLength(30);
    const dec = calendarCells("2026-12"); // 12월 1일은 화요일
    expect(dec.slice(0, 3)).toEqual([null, null, "2026-12-01"]);
  });

  it("dateLabel", () => {
    expect(dateLabel("2026-11-01", "일")).toBe("11월 1일 (일)");
  });

  it("openInfo는 오픈 대상 월과 D-day를 계산한다", () => {
    expect(openInfo("2026-11-27T10:00:00+09:00", at("2026-10-27T12:00:00Z"))).toEqual({
      label: "12월 예약", when: "11월 27일 10:00", dday: 31,
    });
    expect(openInfo("2026-12-27T10:00:00+09:00", at("2026-12-26T23:00:00Z")).label).toBe("1월 예약");
    expect(openInfo("2026-12-27T10:00:00+09:00", at("2026-12-26T23:00:00Z")).dday).toBe(0);
  });

  it("groupByTime은 시작 시각별로 묶고 정렬한다", () => {
    const s = (court_id: number, begin: string): Slot => ({
      court_id, facility: "중동", court_no: court_id, begin, end: "", status: "available", reserve_url: "",
    });
    const groups = groupByTime([s(1, "20:00"), s(2, "18:00"), s(3, "20:00")]);
    expect(groups.map((g) => [g.begin, g.slots.map((x) => x.court_id)])).toEqual([
      ["18:00", [2]],
      ["20:00", [1, 3]],
    ]);
  });
});
