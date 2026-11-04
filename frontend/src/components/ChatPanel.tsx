import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { askChat } from "../api";
import type { ChatAnswer, ChatCondition } from "../types";

const PLACEHOLDER = "예: 이번 주말 저녁 왕배산";
const FIRST_EXAMPLES = ["이번 주말 저녁 왕배산", "내일 7시 이후", "다음 주 평일 저녁 중동"];

interface Turn {
  id: number;
  question: string;
  answer: ChatAnswer | null; // null이면 답을 기다리는 중
  error?: string;
}

interface Props {
  onAlert: (condition: ChatCondition) => void; // 알림 패널에 조건을 채운다.
}

export function ChatPanel({ onAlert }: Props) {
  const [text, setText] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const nextId = useRef(0);
  const logRef = useRef<HTMLDivElement>(null);
  const busy = turns.some((t) => t.answer === null && !t.error);

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
  }, [turns]);

  const ask = async (question: string) => {
    const q = question.trim();
    if (!q || busy) return;
    const id = nextId.current++;
    // 오래된 대화는 지워 화면이 길어지지 않게 한다.
    setTurns((cur) => [...cur.slice(-4), { id, question: q, answer: null }]);
    setText("");
    try {
      const answer = await askChat(q);
      setTurns((cur) => cur.map((t) => (t.id === id ? { ...t, answer } : t)));
    } catch (e) {
      const error = e instanceof Error ? e.message : String(e);
      setTurns((cur) => cur.map((t) => (t.id === id ? { ...t, error } : t)));
    }
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    ask(text);
  };

  return (
    <section className="chat" aria-label="문장으로 빈 코트 찾기">
      {turns.length > 0 && (
        <div className="chat-log" ref={logRef} aria-live="polite">
          {turns.map((t) => (
            <div key={t.id} className="chat-turn">
              <p className="chat-q">{t.question}</p>
              {t.error ? (
                <p className="chat-a error-text">{t.error}</p>
              ) : t.answer === null ? (
                <p className="chat-a muted">찾는 중…</p>
              ) : (
                <Answer answer={t.answer} onAlert={onAlert} onExample={ask} />
              )}
            </div>
          ))}
        </div>
      )}

      <form className="chat-form" onSubmit={submit}>
        <input
          value={text}
          maxLength={200}
          placeholder={PLACEHOLDER}
          aria-label="찾을 날짜·장소·시간"
          onChange={(e) => setText(e.target.value)}
        />
        <button type="submit" disabled={busy || !text.trim()}>
          찾기
        </button>
      </form>
      {turns.length === 0 && (
        <div className="chat-examples">
          {FIRST_EXAMPLES.map((ex) => (
            <button key={ex} type="button" className="chip" onClick={() => ask(ex)}>
              {ex}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

function Answer({
  answer,
  onAlert,
  onExample,
}: {
  answer: ChatAnswer;
  onAlert: (c: ChatCondition) => void;
  onExample: (q: string) => void;
}) {
  const { condition } = answer;
  return (
    <div className="chat-a">
      <p>{answer.reply}</p>
      {answer.notes.map((n) => (
        <p key={n} className="chat-note">
          {n}
        </p>
      ))}

      {answer.slots.length > 0 && (
        <ul className="chat-slots">
          {answer.slots.map((s) => (
            <li key={`${s.date}/${s.court_id}/${s.begin}`}>
              <a href={s.reserve_url} target="_blank" rel="noopener noreferrer" title="공식 사이트에서 예약">
                <span>
                  {Number(s.date.slice(5, 7))}/{Number(s.date.slice(8))}({s.weekday}) {s.begin}–{s.end}
                </span>
                <b>
                  {s.facility} {s.court_no}번
                </b>
              </a>
            </li>
          ))}
        </ul>
      )}
      {answer.total > answer.slots.length && (
        <p className="chat-note">외 {answer.total - answer.slots.length}건은 아래 목록에서 확인해 주세요.</p>
      )}

      {condition && (
        <button type="button" className="chat-alert" onClick={() => onAlert(condition)}>
          이 조건으로 알림 받기
        </button>
      )}

      {answer.examples.length > 0 && (
        <div className="chat-examples">
          {answer.examples.map((ex) => (
            <button key={ex} type="button" className="chip" onClick={() => onExample(ex)}>
              {ex}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
