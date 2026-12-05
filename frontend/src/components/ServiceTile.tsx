import { Link } from "react-router-dom";
import type { Service } from "../api";
import Icon from "./Icon";

export default function ServiceTile({ s }: { s: Service }) {
  const cls = `tile${s.restricted ? " priv" : ""}${s.coming_soon ? " soon" : ""}`;
  const body = (
    <>
      <Icon name={s.icon} />
      <div>
        <div className="tile-name">{s.name}</div>
        <div className="muted small">{s.coming_soon ? "bientôt" : s.subtitle}</div>
      </div>
    </>
  );
  if (s.coming_soon) return <div className={cls} aria-disabled="true">{body}</div>;
  // Une adresse qui commence par « / » est une page de Kinapp : même onglet.
  if (s.url.startsWith("/")) return <Link className={cls} to={s.url}>{body}</Link>;
  return (
    <a className={cls} href={s.url} target="_blank" rel="noopener noreferrer">
      {body}
    </a>
  );
}
