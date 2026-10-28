import type { Availability, DateRange, FacilityGroup, Filters, Status } from "./types";

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json() as Promise<T>;
}

export function fetchCourts() {
  return getJson<FacilityGroup[]>("/api/courts");
}

export function fetchStatus() {
  return getJson<Status>("/api/status");
}

export function fetchAvailability(range: DateRange, f: Filters, onlyAvailable = f.onlyAvailable) {
  const params = new URLSearchParams({
    date_from: range.from,
    date_to: range.to,
    only_available: String(onlyAvailable),
    day_type: f.dayType,
  });
  f.facilities.forEach((name) => params.append("facility", name));
  return getJson<Availability>(`/api/availability?${params}`);
}
