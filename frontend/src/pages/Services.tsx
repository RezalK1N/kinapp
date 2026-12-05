import type { Service } from "../api";
import ServiceTile from "../components/ServiceTile";
import { useApi } from "../hooks";

export default function Services() {
  const { data, error } = useApi<Service[]>("services");
  return (
    <div className="page">
      <h1>Services</h1>
      {error && <p className="error">{error}</p>}
      <div className="tiles">{data?.map((s) => <ServiceTile key={s.id} s={s} />)}</div>
      <p className="muted small legend">
        <span className="lg priv" /> visible grâce à tes droits <span className="lg soon" /> bientôt
      </p>
    </div>
  );
}
