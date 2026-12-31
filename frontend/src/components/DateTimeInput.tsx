import { useEffect, useRef, useState } from "react";

/** Formate la saisie clavier en HH:MM (insère le « : » automatiquement). */
export function maskTime(raw: string): string {
  const d = raw.replace(/\D/g, "").slice(0, 4);
  return d.length > 2 ? `${d.slice(0, 2)}:${d.slice(2)}` : d;
}
export const validTime = (t: string) => /^([01]\d|2[0-3]):[0-5]\d$/.test(t);

/**
 * Date (sélecteur natif) + heure saisie au clavier (pavé numérique, HH:MM).
 * value / onChange au format "YYYY-MM-DDTHH:MM" (comme datetime-local), "" si vide.
 */
export default function DateTimeInput({ value, onChange, required, max }: {
  value: string; onChange: (v: string) => void; required?: boolean; max?: string;
}) {
  const [date, setDate] = useState(value.slice(0, 10));
  const [time, setTime] = useState(value.slice(11, 16));
  const timeRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    // Resynchronise si le parent change la valeur (ex. reset du formulaire).
    if (value !== (date && validTime(time) ? `${date}T${time}` : "")) {
      setDate(value.slice(0, 10));
      setTime(value.slice(11, 16));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);

  const emit = (d: string, t: string) => {
    const ok = !t || validTime(t);
    timeRef.current?.setCustomValidity(ok ? "" : "Heure invalide (00:00 à 23:59)");
    if (d && !t) timeRef.current?.setCustomValidity("Indique l'heure (HH:MM)");
    onChange(d && validTime(t) ? `${d}T${t}` : "");
  };

  return (
    <span className="dt-input">
      <input type="date" value={date} max={max?.slice(0, 10)} required={required}
        onChange={(e) => { setDate(e.target.value); emit(e.target.value, time); }} />
      <input ref={timeRef} type="text" inputMode="numeric" pattern="([01][0-9]|2[0-3]):[0-5][0-9]"
        placeholder="HH:MM" maxLength={5} autoComplete="off" value={time} required={required || !!date}
        onChange={(e) => { const t = maskTime(e.target.value); setTime(t); emit(date, t); }} />
    </span>
  );
}
