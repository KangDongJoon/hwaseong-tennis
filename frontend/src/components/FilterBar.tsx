import type { DayType, Filters } from "../types";

export const DAY_TYPES: { value: DayType; label: string; hint: string }[] = [
  { value: "all", label: "전체", hint: "평일 저녁 + 주말·공휴일 전체" },
  { value: "weekday", label: "평일저녁", hint: "평일 18–22시" },
  { value: "weekend", label: "주말", hint: "주말·공휴일 전체 시간" },
];

interface Props {
  filters: Filters;
  facilities: string[];
  onChange: (f: Filters) => void;
}

export function FilterBar({ filters, facilities, onChange }: Props) {
  const set = (patch: Partial<Filters>) => onChange({ ...filters, ...patch });

  const toggleFacility = (name: string) => {
    const selected = filters.facilities.includes(name)
      ? filters.facilities.filter((f) => f !== name)
      : [...filters.facilities, name];
    // 전부 고르면 '전체'와 같으므로 비운다.
    set({ facilities: selected.length === facilities.length ? [] : selected });
  };

  return (
    <div className="filters">
      <div className="segment" role="radiogroup" aria-label="요일 구분">
        {DAY_TYPES.map((t) => (
          <button
            key={t.value}
            role="radio"
            aria-checked={filters.dayType === t.value}
            title={t.hint}
            onClick={() => set({ dayType: t.value })}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="filter-row" role="group" aria-label="시설">
        <button className="chip" aria-pressed={filters.facilities.length === 0} onClick={() => set({ facilities: [] })}>
          전체 시설
        </button>
        {facilities.map((name) => (
          <button
            key={name}
            className="chip"
            aria-pressed={filters.facilities.includes(name)}
            onClick={() => toggleFacility(name)}
          >
            {name}
          </button>
        ))}
      </div>

      <div className="filter-row toggles">
        <label>
          <input type="checkbox" checked={!filters.onlyAvailable} onChange={(e) => set({ onlyAvailable: !e.target.checked })} />
          예약된 시간도 보기
        </label>
        <label>
          <input type="checkbox" checked={filters.hideEmptyDays} onChange={(e) => set({ hideEmptyDays: e.target.checked })} />
          빈 날짜 숨기기
        </label>
      </div>
    </div>
  );
}
