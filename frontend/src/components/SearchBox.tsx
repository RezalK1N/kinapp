import Icon from "./Icon";

/** Champ de recherche avec sa loupe, le même sur toutes les pages. */
export default function SearchBox({ value, onChange, placeholder, label = placeholder }: {
  value: string; onChange: (v: string) => void; placeholder: string; label?: string;
}) {
  return (
    <div className="cherche">
      <Icon name="search" size={18} />
      <input type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder}
        aria-label={label} autoComplete="off" enterKeyHint="search" />
    </div>
  );
}
