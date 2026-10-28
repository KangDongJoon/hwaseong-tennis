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
