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
      <h1>À servir</h1>
      <p className="muted">La liste de ce qui est déjà payé mais pas encore donné, par exemple les croques qui cuisent en biffute. Elle s'affiche sur l'écran de ceux qui préparent.</p>
      <ol className="ks-steps muted">
        <li>À la caisse, quelqu'un paie un croque : son nom arrive ici tout seul.</li>
        <li>En biffute, on prépare en suivant la liste, du plus ancien au plus récent.</li>
        <li>Quand c'est donné, on touche son nom : il sort de la liste. Ça ne débite rien de plus.</li>
      </ol>
      {orders.error && <p className="error">{orders.error}</p>}
      {orders.data?.length === 0 && <Empty>Rien à servir. Pour qu'un produit arrive ici, coche « Se prépare en biffute » sur sa catégorie (onglet Produits), ou « À servir plus tard » dans le panier.</Empty>}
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
