import type { Alert, AlertInput, Availability, ChatAnswer, DateRange, FacilityGroup, Filters, Status, VisitSummary } from "./types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    const text = await res.text();
    let detail = text;
    try {
      // FastAPI 오류는 {"detail": "..."} 형태다. 검증 오류면 detail이 배열이다.
      const body = JSON.parse(text);
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // JSON이 아니면 본문을 그대로 쓴다.
    }
    throw new Error(detail || `${res.status}`);
  }
  return (res.status === 204 ? undefined : res.json()) as Promise<T>;
}

export function fetchCourts() {
  return request<FacilityGroup[]>("/api/courts");
}

export function fetchStatus() {
  return request<Status>("/api/status");
}

export function fetchAvailability(range: DateRange, f: Filters, onlyAvailable = f.onlyAvailable) {
  const params = new URLSearchParams({
    date_from: range.from,
    date_to: range.to,
    only_available: String(onlyAvailable),
    day_type: f.dayType,
  });
  f.facilities.forEach((name) => params.append("facility", name));
  return request<Availability>(`/api/availability?${params}`);
}

/** 화면을 처음 열 때 한 번 부른다. 서버가 하루 단위로 같은 방문자를 한 번만 센다. */
export function recordVisit() {
  return request<VisitSummary>("/api/visits", { method: "POST" });
}

export function fetchPushPublicKey() {
  return request<{ public_key: string }>("/api/push/public-key");
}

export function fetchAlerts(tokens: string[]) {
  const params = new URLSearchParams();
  tokens.forEach((t) => params.append("token", t));
  return request<Alert[]>(`/api/alerts?${params}`);
}

export function createAlert(input: AlertInput) {
  return request<Alert>("/api/alerts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export function deleteAlert(token: string) {
  return request<void>(`/api/alerts/${encodeURIComponent(token)}`, { method: "DELETE" });
}

export function askChat(message: string) {
  return request<ChatAnswer>("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message }),
  });
}
