import { useState } from "react";
import { fmtAgo } from "../format";
import { errorText, post, useCaisse, usePoll } from "./lib";
import { Empty, Modal } from "./ui";

type Order = { id: number; ticket: string; date: string; product: string; remaining: number; for: string; can_cancel: boolean };

/** File de la biffute : payé, pas encore servi. Rangé par produit, le plus ancien d'abord. */
export default function Kitchen() {
  const { entity, say } = useCaisse();
  const orders = usePoll<Order[]>(`livraisons?entity=${entity.id}`, 5000);
  const [cancel, setCancel] = useState<Order | null>(null);
  const groups = new Map<string, Order[]>();
  for (const o of orders.data ?? []) groups.set(o.product, [...(groups.get(o.product) ?? []), o]);
  const serve = (o: Order) => post(`livraisons/${o.id}`).then(orders.reload).catch((e) => say(errorText(e), true));
  return (
    <>
      <h1>Biffute</h1>
      <p className="muted">Commandes payées à servir. Touche un nom quand c'est servi.</p>
      {orders.error && <p className="error">{orders.error}</p>}
      {orders.data?.length === 0 && <Empty>Rien à servir. Les catégories « se prépare en biffute » et les paniers « à servir plus tard » arrivent ici.</Empty>}
      <div className="ks-cards">
        {[...groups].map(([product, list]) => (
          <section key={product} className="card">
            <h2>{product} <span className="ks-tag">{list.reduce((s, o) => s + o.remaining, 0)}</span></h2>
            <ul className="ks-orders">
              {list.map((o) => (
                <li key={o.id}>
                  <button type="button" className="btn" onClick={() => serve(o)}>{o.remaining > 1 && `${o.remaining} × `}{o.for}</button>
                  <span className="muted small ks-grow">{fmtAgo(o.date)}</span>
                  {o.can_cancel && <button type="button" className="link danger" onClick={() => setCancel(o)}>Annuler</button>}
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
      {cancel && (
        <Modal title="Annuler cette commande ?" danger action="Annuler et rembourser" onClose={() => setCancel(null)}
          onSubmit={async () => { await post(`operations/${cancel.ticket}/annuler`); setCancel(null); orders.reload(); say("Commande annulée et remboursée."); }}>
          <p>{cancel.product} pour {cancel.for}. Tout le débucquage est remboursé, y compris ce qui a été payé avec.</p>
        </Modal>
      )}
    </>
  );
}
