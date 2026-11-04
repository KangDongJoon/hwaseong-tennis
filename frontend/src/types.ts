export type SlotStatus = "available" | "reserved" | "pending" | "hold" | "closed" | "unavailable";

export interface Slot {
  court_id: number;
  facility: string;
  court_no: number;
  begin: string;
  end: string;
  status: SlotStatus;
  reserve_url: string;
}

export interface Day {
  date: string;
  weekday: string;
  is_holiday: boolean;
  holiday_name: string | null;
  is_open: boolean;
  slots: Slot[];
}

export interface Availability {
  updated_at: string | null;
  days: Day[];
}

export interface FacilityGroup {
  facility: string;
  courts: { id: number; court_no: number; name: string }[];
}

export interface Status {
  now: string;
  last_success_at: string | null;
  delayed: boolean;
  collecting: boolean;
  interval_min: number;
  next_open_at: string;
}

export type DayType = "all" | "weekday" | "weekend";

export interface Filters {
  facilities: string[]; // 비어 있으면 전체
  dayType: DayType;
  onlyAvailable: boolean;
  hideEmptyDays: boolean;
}

export interface DateRange {
  from: string; // YYYY-MM-DD
  to: string;
}

/** 브라우저 PushSubscription.toJSON()과 같은 모양. */
export interface PushSubscriptionInput {
  endpoint: string;
  keys: { p256dh: string; auth: string };
}

export interface AlertInput {
  subscription: PushSubscriptionInput;
  date_from: string;
  date_to: string;
  facilities: string[]; // 비어 있으면 전체
  day_type: DayType;
  time_from: string | null; // 슬롯 시작 시각 범위 "HH:MM" (양 끝 포함)
  time_to: string | null;
}

export interface Alert extends Omit<AlertInput, "subscription"> {
  token: string;
  label: string; // 서버가 만든 조건 요약
  created_at: string;
}

export interface VisitSummary {
  today: number; // 오늘 고유 방문자
  total: number; // 날마다 센 고유 방문자의 합
}

/** 챗봇이 해석한 조건. 알림 등록 조건과 같은 모양이다. */
export interface ChatCondition {
  date_from: string;
  date_to: string;
  facilities: string[];
  day_type: DayType;
  time_from: string | null;
  time_to: string | null;
  label: string;
}

export interface ChatSlot extends Slot {
  date: string;
  weekday: string;
}

export interface ChatAnswer {
  understood: boolean;
  reply: string;
  condition: ChatCondition | null;
  slots: ChatSlot[]; // 앞에서부터 최대 30건
  total: number;
  notes: string[];
  examples: string[];
  source: "rule" | "llm" | null;
}
