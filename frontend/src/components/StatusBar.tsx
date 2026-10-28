import type { Status } from "../types";
import { openInfo, timeAgo } from "../format";

export function StatusBar({ status, now }: { status: Status | null; now: Date }) {
  if (!status) return null;
  const open = openInfo(status.next_open_at, now);
  const soon = open.dday <= 3;

  return (
    <div className="status">
      <span className={status.delayed ? "status-updated delayed" : "status-updated"}>
        {status.last_success_at
          ? `${timeAgo(status.last_success_at, now)} 업데이트`
          : "아직 수집된 데이터가 없습니다"}
        {status.delayed && status.last_success_at && " · 갱신 지연 중"}
        {status.collecting && " · 갱신 중…"}
      </span>
      <span className={soon ? "status-open soon" : "status-open"}>
        {open.label} 오픈 {open.when}
        <b>{open.dday === 0 ? "오늘" : `D-${open.dday}`}</b>
      </span>
    </div>
  );
}
