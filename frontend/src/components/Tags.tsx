import { useState } from "react";
import type { Tag, TagList } from "../api";
import { useMe } from "../auth";
import { useApi } from "../hooks";
import { matches } from "../text";
import { isDark } from "./Cert";
import SearchBox from "./SearchBox";

export const ASSO = "asso-"; // clé du tag d'une association : « asso-elec »

/** Un tag, avec le point de couleur de sa boquette. */
export function TagChip({ tag, on, onClick, remove }: { tag: Tag; on?: boolean; onClick?: () => void; remove?: boolean }) {
  const body = (
    <>
      {tag.key.startsWith(ASSO) && <i style={{ background: tag.color, outline: isDark(tag.color) ? "1px solid #fff" : undefined }} aria-hidden="true" />}
      {tag.label}{remove && <span aria-hidden="true"> ×</span>}
    </>
  );
  if (!onClick) return <span className="tag">{body}</span>;
  return (
    <button type="button" className="tag" aria-pressed={remove ? undefined : !!on} aria-label={remove ? `Retirer ${tag.label}` : undefined} onClick={onClick}>
      {body}
    </button>
  );
}

/** Choisir des tags : les sujets d'abord, puis les boquettes (les miennes, et celles qu'on cherche). */
export function TagPicker({ list, value, onChange, max }: {
  list: TagList; value: string[]; onChange: (keys: string[]) => void; max?: number;
}) {
  const me = useMe();
  const [q, setQ] = useState("");
  const full = max !== undefined && value.length >= max;
  const toggle = (key: string) => {
    if (value.includes(key)) onChange(value.filter((k) => k !== key));
    else if (!full) onChange([...value, key]);
  };
  const mine = new Set(me.associations.map((a) => ASSO + a.key));
  const topics = list.topics.filter((t) => matches(q, t.label) || value.includes(t.key));
  const found = list.associations.filter((t) => value.includes(t.key) || (q.trim() ? matches(q, t.label) : max === undefined || mine.has(t.key)));
  const chips = (tags: Tag[]) => tags.map((t) => <TagChip key={t.key} tag={t} on={value.includes(t.key)} onClick={() => toggle(t.key)} />);
  return (
    <div className="tag-picker">
      <SearchBox value={q} onChange={setQ} placeholder="Chercher un tag ou une boquette" />
      {topics.length > 0 && <div className="tags">{chips(topics)}</div>}
      {found.length > 0 && <div className="tags">{chips(found)}</div>}
      {q.trim() && !topics.length && !found.length && <p className="muted small">Aucun tag à ce nom.</p>}
      {full && <p className="muted small">{max} tags au plus.</p>}
    </div>
  );
}

export const useTagList = () => useApi<TagList>("tags").data;
