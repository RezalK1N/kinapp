import { useEffect, useRef, useState } from "react";
import type { Answer, SurveyQuestion } from "../surveys";
import { maskTime, validTime } from "./DateTimeInput";

/** Une question et de quoi y répondre. `onChange(null)` : pas de réponse. */
export default function QuestionField({ q, n, value, onChange }: {
  q: SurveyQuestion; n: number; value: Answer | undefined; onChange: (v: Answer | null) => void;
}) {
  const id = `q${q.id}`;
  const slots = q.kind === "date" && q.options.length > 0;
  const many = q.kind === "multiple" || slots;
  const picked = Array.isArray(value) ? value : [];
  const hint = [q.kind === "multiple" && "plusieurs choix possibles", slots && "coche tout ce qui te va", q.kind === "rating" && "5 est la meilleure note", !q.required && "facultatif"].filter(Boolean).join(", ");

  const toggle = (option: number) => {
    const next = picked.includes(option) ? picked.filter((x) => x !== option) : [...picked, option];
    onChange(next.length ? next : null);
  };
  return (
    <section className="card sd-q" role="group" aria-labelledby={id}>
      <h2 id={id}>{n}. {q.title}{hint && <span className="muted small sd-hint">{hint}</span>}</h2>
      {q.kind === "single" && q.options.map((o) => (
        <label key={o.id} className="sd-opt">
          {/* Un clic sur le choix déjà fait l'enlève, si la question est facultative. */}
          <input type="radio" name={id} checked={value === o.id} onChange={() => onChange(o.id)}
            onClick={() => { if (value === o.id && !q.required) onChange(null); }} />
          <span>{o.label}</span>
        </label>
      ))}
      {many && q.options.map((o) => (
        <label key={o.id} className="sd-opt">
          <input type="checkbox" checked={picked.includes(o.id)} onChange={() => toggle(o.id)} /><span>{o.label}</span>
        </label>
      ))}
      {slots && (
        <label className="sd-opt">
          <input type="checkbox" checked={Array.isArray(value) && !value.length} onChange={(e) => onChange(e.target.checked ? [] : null)} />
          <span>Aucun créneau ne me va</span>
        </label>
      )}
      {q.kind === "rating" && (
        <div className="sd-rating">
          {[1, 2, 3, 4, 5].map((x) => (
            <button key={x} type="button" aria-pressed={value === x} onClick={() => onChange(value === x && !q.required ? null : x)}>{x}</button>
          ))}
        </div>
      )}
      {q.kind === "text" && (
        <textarea rows={3} maxLength={2000} aria-labelledby={id} value={typeof value === "string" ? value : ""} onChange={(e) => onChange(e.target.value || null)} />
      )}
      {q.kind === "date" && !slots && <FreeDate labelledBy={id} value={typeof value === "string" ? value : ""} onChange={onChange} />}
    </section>
  );
}

/** Une date, avec une heure si on veut (AAAA-MM-JJ[THH:MM]). */
function FreeDate({ labelledBy, value, onChange }: { labelledBy: string; value: string; onChange: (v: string | null) => void }) {
  const [day, setDay] = useState(value.slice(0, 10));
  const [time, setTime] = useState(value.slice(11));
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    ref.current?.setCustomValidity(!time || validTime(time) ? (time && !day ? "Choisis aussi la date" : "") : "Heure invalide (00:00 à 23:59)");
  }, [day, time]);
  const emit = (d: string, t: string) => onChange(d ? d + (validTime(t) ? `T${t}` : "") : null);
  return (
    <span className="dt-input">
      <input type="date" aria-labelledby={labelledBy} value={day} onChange={(e) => { setDay(e.target.value); emit(e.target.value, time); }} />
      <input ref={ref} inputMode="numeric" aria-label="Heure, facultative" placeholder="Heure" maxLength={5} autoComplete="off" value={time}
        onChange={(e) => { const t = maskTime(e.target.value); setTime(t); emit(day, t); }} />
    </span>
  );
}
