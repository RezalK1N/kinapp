import type { NewsDocument } from "../api";
import { fmtSize } from "../format";
import { isStandalone } from "../push";
import Icon from "./Icon";

/** Un PDF joint. Dans l'appli installée il n'y a pas d'onglet où l'ouvrir : on le télécharge. */
export default function DocLink({ d }: { d: NewsDocument }) {
  const open = isStandalone() ? { href: `${d.url}?dl=1`, download: d.name } : { href: d.url, target: "_blank", rel: "noopener noreferrer" };
  return (
    <a className="piece" {...open}>
      <Icon name="doc" size={24} />
      <span className="piece-name">{d.name}</span>
      <span className="muted small">PDF · {fmtSize(d.size)}</span>
    </a>
  );
}
