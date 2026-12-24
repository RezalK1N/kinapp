import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { AccountForm, NegativeList } from "./Pgs";
import { fmtAgo } from "../format";
import {
  errorCode, errorText, eur, find, newKey, norm, parseAmount, pgSub, post, useCaisse, useKeys, usePoll,
  type Catalog, type Pg, type PgFull, type Product, type Ticket,
} from "./lib";
import { Empty, Modal, Money, PgSearch, Suggest } from "./ui";

type CartLine = { id: string; product: Product; quantity: number; price: string };
type Done = { ticket: Ticket; account: Pg };
type Option = { product: Product; quantity: number } | { amount: string };

const priceOf = (p: Product) => p.quote ?? p.price;

export default function Till() {
  const { entity, pgs, updatePg, say, can } = useCaisse();
  const [params, setParams] = useSearchParams();
  const pg = pgs.find((p) => p.id === Number(params.get("pg"))) ?? null;
  const [cart, setCart] = useState<CartLine[]>([]);
  const [consumer, setConsumer] = useState<Pg | null>(null);
  const [later, setLater] = useState(false);
  const [q, setQ] = useState("");
  const [category, setCategory] = useState(0);
  const [modal, setModal] = useState<null | { kind: string; value?: string; product?: Product; quantity?: number }>(null);
  const [busy, setBusy] = useState(false);
  const [bourse, setBourse] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const key = useRef(newKey());
  // Pendant une Bourse, les cours bougent à chaque vente : on relit la carte plus souvent.
  const catalog = usePoll<Catalog>(`produits?entity=${entity.id}`, bourse ? 4000 : 30_000);
  const history = usePoll<{ items: Ticket[] }>(pg ? `operations?account=${pg.id}` : `operations?entity=${entity.id}`, 5000);
  // Les articles au-dessus de son degré ne se vendent pas : on ne les propose pas.
  const products = useMemo(() => (catalog.data?.products ?? []).filter((p) => p.level <= entity.level), [catalog.data, entity.level]);
  useEffect(() => setBourse(products.some((p) => p.quote)), [catalog.data]);

  // Panier : un nouveau contenu = une nouvelle opération. Renvoyer le même ne débite pas deux fois.
  useEffect(() => { key.current = newKey(); }, [cart, pg?.id, consumer, later]);
  useEffect(() => { setCart([]); setConsumer(null); setLater(false); setQ(""); input.current?.focus(); }, [pg?.id]);
  // Le curseur revient dans la saisie quand une fenêtre se ferme : tout s'enchaîne sans souris.
  useEffect(() => { if (!modal) input.current?.focus(); }, [modal]);
  // Les cours relus remplacent ceux du panier : le total affiché est toujours celui qui sera débité.
  useEffect(() => {
    setCart((c) => {
      const next = c.map((l) => {
        const p = products.find((x) => x.id === l.product.id);
        const price = p && priceOf(p);
        return p && price && price !== l.price ? { ...l, product: p, price } : l;
      });
      return next.some((l, i) => l !== c[i]) ? next : c;
    });
  }, [catalog.data]);

  const total = useMemo(() => cart.reduce((s, l) => s + Math.round(Number(l.price) * 100) * l.quantity, 0) / 100, [cart]);
  const choose = (p: Pg | null) => setParams(p ? { pg: String(p.id) } : {});

  function add(product: Product, quantity = 1, price = priceOf(product)) {
    if (!price) return setModal({ kind: "price", product, quantity });
    setCart((c) => {
      const same = c.find((l) => l.product.id === product.id && l.price === price);
      return same ? c.map((l) => (l === same ? { ...l, quantity: l.quantity + quantity } : l)) : [...c, { id: newKey(), product, quantity, price }];
    });
    setQ("");
    input.current?.focus();
  }

  // « 3 b1 » ou « 3x pinte » = trois ; un nombre seul = rechargement.
  const many = /^(\d{1,3})\s*(?:[x*]\s*|\s)(.*\S)/i.exec(q);
  const amount = parseAmount(q);
  const matches = find(products, many ? many[2] : q, (p) => norm(`${p.code} ${p.name}`), 8);
  const exact = matches.findIndex((p) => p.code && norm(p.code) === norm(many ? many[2] : q).trim());
  if (exact > 0) matches.unshift(...matches.splice(exact, 1));
  const options: Option[] = [
    ...(amount && can("topup") ? [{ amount }] : []),
    ...matches.map((product) => ({ product, quantity: many ? Number(many[1]) : 1 })),
  ];

  function finish(r: Done, message: string) {
    updatePg(r.account);
    say(message);
    history.reload();
    setModal(null);
    key.current = newKey();
    input.current?.focus();
  }

  async function debit(payer = pg, pour = consumer) {
    if (!payer || !cart.length || busy) return;
    setBusy(true);
    try {
      const r = await post<Done>("debucquer", {
        key: key.current, account: payer.id, entity: entity.id, consumer: pour?.id, deliver: later,
        items: cart.map((l) => ({ product: l.product.id, quantity: l.quantity, price: l.price })),
      });
      setCart([]);
      setConsumer(null);
      setLater(false);
      finish(r, `${eur(total)} débucqués à ${payer.name}. Nouveau solde : ${eur(r.account.balance)}`);
      catalog.reload();
    } catch (e) {
      const code = errorCode(e);
      if (code === "price" || code === "product") catalog.reload();
      // Comme l'ancien site : pas assez sur le compte, on propose de débucquer sur un autre.
      if (code === "negative" && modal?.kind !== "payer") setModal({ kind: "payer", value: errorText(e) });
      else say(errorText(e), true);
    } finally {
      setBusy(false);
    }
  }

  async function cancel(t: Ticket) {
    const r = await post<Done>(`operations/${t.id}/annuler`);
    catalog.reload();
    finish(r, `Annulé. ${r.account.name} : ${eur(r.account.balance)}`);
  }
  const last = history.data?.items.find((t) => !t.cancelled && t.kind !== "cancel" && t.can_cancel);
  const open = (kind: string, ok: unknown = pg) => (ok ? () => setModal({ kind }) : undefined);

  useKeys({
    "ctrl+i": () => input.current?.focus(),
    "alt+enter": () => void debit(),
    "alt+backspace": () => setCart((c) => c.slice(0, -1)),
    "alt+c": open("topup", pg && can("topup") && entity.can_write),
    "alt+e": open("edit", pg && can("accounts")),
    "alt+k": last && (() => setModal({ kind: "cancel" })),
    "alt+n": open("negats", true),
    escape: () => (q ? setQ("") : cart.length ? setCart([]) : choose(null)),
  });

  const shown = products.filter((p) => !category || p.category === category);
  const canSell = entity.can_write && can("debit");

  return (
    <div className="ks-till">
      <section className="ks-center" aria-label="Débucquage">
        {!pg ? (
          <div className="ks-pick">
            <h1>Qui débucquer ?</h1>
            <PgSearch key="pick" autoFocus onPick={choose} />
          </div>
        ) : (
          <>
            <div className={`ks-pg${Number(pg.balance) < 0 ? " neg" : ""}`}>
              <div className="ks-grow">
                <h1>{pg.name}</h1>
                <p className="muted">{pgSub(pg)}</p>
              </div>
              <div className="ks-balance">{eur(pg.balance)}</div>
              <button type="button" className="btn ghost sm" onClick={() => choose(null)} title="Échap">Changer</button>
            </div>
            <Note pg={pg} />
            {!pg.debitable && <p className="ks-alert">Ce PG n'est pas débucquable.</p>}
            <Suggest<Option> inputRef={input} value={q} onChange={setQ} options={options} autoFocus label="Produit ou montant (Ctrl+I)"
              placeholder={can("topup") ? "Code ou produit, « 3 pinte », ou montant à recharger" : "Code ou produit, « 3 pinte »"}
              keyOf={(o) => ("amount" in o ? "amount" : o.product.id)}
              onPick={(o) => ("amount" in o ? setModal({ kind: "topup", value: o.amount }) : canSell && add(o.product, o.quantity))}
              render={(o) => ("amount" in o ? <span className="ks-grow">Recharger de <b>{eur(o.amount)}</b></span> : (
                <><span className="ks-grow">{o.quantity > 1 && `${o.quantity} × `}{o.product.name} {o.product.code && <span className="ks-tag">{o.product.code}</span>}</span>
                  <Stock p={o.product} /><span className="ks-money">{eur(priceOf(o.product))}</span></>
              ))} />

            {cart.length > 0 && (
              <div className="ks-cart">
                <ul>
                  {cart.map((l) => (
                    <li key={l.id}>
                      <span className="ks-grow">{l.product.name} <span className="muted small">{eur(l.price)}</span></span>
                      <span className="ks-qty">
                        <button type="button" aria-label={`Un ${l.product.name} de moins`}
                          onClick={() => setCart((c) => c.flatMap((x) => (x !== l ? [x] : x.quantity > 1 ? [{ ...x, quantity: x.quantity - 1 }] : [])))}>−</button>
                        <span>{l.quantity}</span>
                        <button type="button" aria-label={`Un ${l.product.name} de plus`}
                          onClick={() => setCart((c) => c.map((x) => (x === l ? { ...x, quantity: x.quantity + 1 } : x)))}>+</button>
                      </span>
                      <span className="ks-money">{eur(Number(l.price) * l.quantity)}</span>
                      <button type="button" className="ks-x" aria-label={`Retirer ${l.product.name}`} onClick={() => setCart((c) => c.filter((x) => x !== l))}>×</button>
                    </li>
                  ))}
                </ul>
                <div className="ks-cart-opts">
                  <label className="check"><input type="checkbox" checked={later} onChange={(e) => setLater(e.target.checked)} />À servir plus tard</label>
                  {consumer
                    ? <span className="small">Payé pour <b>{consumer.name}</b> <button type="button" className="link" onClick={() => setConsumer(null)}>retirer</button></span>
                    : <button type="button" className="link" onClick={() => setModal({ kind: "consumer" })}>Payer pour un autre PG</button>}
                </div>
                <button type="button" className="btn ks-pay" disabled={busy || !canSell || !pg.debitable} onClick={() => debit()}>
                  {busy ? "…" : <>Débiter {eur(total)} <kbd>Alt Entrée</kbd></>}
                </button>
                <p className="muted small">Solde après : <Money value={(Number(pg.balance) - total).toFixed(2)} /></p>
              </div>
            )}

            <div className="ks-cats" role="group" aria-label="Catégories">
              <button type="button" aria-pressed={!category} onClick={() => setCategory(0)}>Tout</button>
              {catalog.data?.categories.filter((c) => c.count > 0).map((c) => (
                <button type="button" key={c.id} aria-pressed={category === c.id} onClick={() => setCategory(c.id)}>
                  {c.color && <i style={{ background: c.color }} />}{c.name}
                </button>
              ))}
            </div>
            <div className="ks-grid">
              {shown.slice(0, category ? 200 : 48).map((p) => (
                <button type="button" key={p.id} disabled={!canSell} onClick={() => add(p)}>
                  <span>{p.name}</span>
                  <span className="ks-grid-foot"><b>{eur(priceOf(p))}</b><Stock p={p} /></span>
                </button>
              ))}
            </div>
            {!category && shown.length > 48 && <p className="muted small">{shown.length - 48} autres produits : choisis une catégorie ou tape un nom.</p>}
            {catalog.data && !products.length && <Empty>Aucun produit à la carte ici.</Empty>}
            {catalog.error && <p className="error">{catalog.error}</p>}
          </>
        )}
      </section>

      <aside className="ks-actions" aria-label="Actions">
        {can("topup") && <Action label="Recharger" keys="Alt C" onClick={open("topup", pg && entity.can_write)} />}
        <Action label="Annuler la dernière" keys="Alt K" onClick={last && (() => setModal({ kind: "cancel" }))} />
        {can("gift") && <Action label="Donner du solde" onClick={open("gift", pg && entity.can_write)} />}
        {can("adjust") && <Action label="Corriger le solde" onClick={open("adjust", pg && entity.can_write)} />}
        <Action label="Modifier ou bloquer" keys="Alt E" onClick={open("edit", pg && can("accounts"))} />
        <Action label="ChronoPlax" onClick={open("chrono", pg && can("debit"))} />
        {pg ? <Link className="ks-action" to={`/caisse/pg/${pg.id}`}>Fiche complète</Link> : <Action label="Fiche complète" />}
        <Action label="Négat's" keys="Alt N" onClick={open("negats", true)} />
      </aside>

      <section className="ks-history" aria-label="Historique">
        <h2 className="h-small">{pg ? `Historique de ${pg.name}` : `Historique ${entity.name}`}</h2>
        <TicketList items={history.data?.items} hidePg={!!pg} onPick={(id) => setParams({ pg: String(id) })} onCancel={(t) => setModal({ kind: "cancel", value: t.id })} />
        {history.error && <p className="error small">{history.error}</p>}
      </section>

      {modal?.kind === "topup" && pg && <TopUp pg={pg} amount={modal.value} close={() => setModal(null)} done={(r) => { setQ(""); finish(r, `${pg.name} rechargé. Nouveau solde : ${eur(r.account.balance)}`); }} />}
      {modal?.kind === "adjust" && pg && <Adjust pg={pg} close={() => setModal(null)} done={(r) => finish(r, `Solde corrigé : ${eur(r.account.balance)}`)} />}
      {modal?.kind === "gift" && pg && <Gift pg={pg} close={() => setModal(null)} done={(r) => finish(r, `Don fait. ${pg.name} : ${eur(r.account.balance)}`)} />}
      {modal?.kind === "chrono" && pg && <Chrono pg={pg} close={() => setModal(null)} done={(a) => { updatePg(a); say(`Nouveau meilleur temps de ${a.name} : ${a.chrono} s`); setModal(null); }} />}
      {modal?.kind === "edit" && pg && <AccountForm id={pg.id} close={() => setModal(null)} done={(a) => { updatePg(a); say("Fiche enregistrée."); setModal(null); }} />}
      {modal?.kind === "negats" && <Modal title="PG en négat's" onClose={() => setModal(null)} wide><NegativeList onPick={(p) => { setModal(null); choose(p); }} /></Modal>}
      {modal?.kind === "consumer" && (
        <Modal title="Payer pour qui ?" onClose={() => setModal(null)}>
          <PgSearch autoFocus skip={pg ? [pg.id] : []} onPick={(p) => { setConsumer(p); setModal(null); }} />
        </Modal>
      )}
      {modal?.kind === "payer" && pg && (
        <Modal title="Pas assez de brouzoufs" onClose={() => setModal(null)}>
          <p>{modal.value}</p>
          <p>Débucquer ces {eur(total)} sur le compte d'un autre PG :</p>
          <PgSearch autoFocus skip={[pg.id]} onPick={(p) => { setModal(null); void debit(p, pg); }} />
        </Modal>
      )}
      {modal?.kind === "price" && modal.product && (
        <PriceModal product={modal.product} close={() => setModal(null)} done={(price) => { setModal(null); add(modal.product!, modal.quantity, price); }} />
      )}
      {modal?.kind === "cancel" && (() => {
        const t = modal.value ? history.data?.items.find((x) => x.id === modal.value) : last;
        return t && (
          <Modal title="Annuler cette opération ?" action="Annuler l'opération" danger onClose={() => setModal(null)} onSubmit={() => cancel(t)}>
            <p><b>{t.account.name}</b> : {t.label}, {eur(t.amount)}, {fmtAgo(t.date)}.</p>
            <p className="muted small">Le solde et le stock sont remis comme avant. L'opération reste visible dans l'historique, barrée.</p>
          </Modal>
        );
      })()}
    </div>
  );
}

const Action = ({ label, keys, onClick }: { label: string; keys?: string; onClick?: (() => void) | null | false }) => (
  <button type="button" className="ks-action" disabled={!onClick} onClick={onClick || undefined}>{label}{keys && <kbd>{keys}</kbd>}</button>
);

const Stock = ({ p }: { p: Product }) =>
  p.stock === null ? null : <span className={`ks-tag${p.stock <= p.low_stock ? " bad" : ""}`}>{p.stock === 0 ? "rupture" : `${p.stock} en stock`}</span>;

function Note({ pg }: { pg: Pg }) {
  const { data } = usePoll<PgFull>(`pg/${pg.id}`);
  return data?.note ? <p className="ks-alert">{data.note}</p> : null;
}

export function TicketList({ items, hidePg, onPick, onCancel }: {
  items?: Ticket[]; hidePg?: boolean; onPick?: (pg: number) => void; onCancel?: (t: Ticket) => void;
}) {
  if (!items) return <Empty>Chargement…</Empty>;
  if (!items.length) return <Empty>Aucune opération.</Empty>;
  return (
    <ul className="ks-tickets">
      {items.map((t) => (
        <li key={t.id} className={t.cancelled ? "off" : ""} style={t.color ? { borderLeftColor: t.color } : undefined}>
          <div className="ks-grow">
            {!hidePg && <button type="button" className="ks-name" onClick={() => onPick?.(t.account.id)}>{t.account.name}</button>}
            <span className="ks-what">{t.label}{t.reason && ` · ${t.reason}`}</span>
            <span className="muted small" title={new Date(t.date).toLocaleString("fr-FR")}>{fmtAgo(t.date)}, {t.operator}{t.cancelled && ", annulé"}</span>
          </div>
          <div className="ks-ticket-end">
            <Money value={t.amount} plus />
            {onCancel && t.can_cancel && <button type="button" className="link small" onClick={() => onCancel(t)}>Annuler</button>}
          </div>
        </li>
      ))}
    </ul>
  );
}

// --- Fenêtres --------------------------------------------------------------------------

/** Clé gardée tant que la fenêtre est ouverte : revalider après une coupure ne crédite pas deux fois. */
function useKeyFor(...deps: unknown[]) {
  const key = useRef(newKey());
  const first = useRef(true);
  useEffect(() => {
    if (first.current) first.current = false;
    else key.current = newKey();
  }, deps);
  return key;
}

const AmountInput = ({ value, onChange, label = "Montant (€)" }: { value: string; onChange: (v: string) => void; label?: string }) => (
  <label>{label}<input className="ks-amount" inputMode="decimal" autoFocus required value={value} onChange={(e) => onChange(e.target.value)} placeholder="0,00" /></label>
);

function TopUp({ pg, amount: initial = "", close, done }: { pg: Pg; amount?: string; close: () => void; done: (r: Done) => void }) {
  const { entity, session } = useCaisse();
  const [text, setText] = useState(initial.replace(".", ","));
  const [method, setMethod] = useState("cash");
  const key = useKeyFor(text, method);
  const amount = parseAmount(text);
  return (
    <Modal title={`Recharger ${pg.name}`} action={amount ? `Recharger ${eur(amount)}` : "Recharger"} disabled={!amount} onClose={close}
      onSubmit={async () => done(await post<Done>("recharger", { key: key.current, account: pg.id, entity: entity.id, amount, method }))}>
      <AmountInput value={text} onChange={setText} />
      <fieldset className="ks-radios">
        <legend>Moyen de paiement</legend>
        {session.methods.map((m) => (
          <label key={m.key} className="check"><input type="radio" name="method" checked={method === m.key} onChange={() => setMethod(m.key)} />{m.label}</label>
        ))}
      </fieldset>
      {amount && <p className="muted">Solde après : <Money value={(Number(pg.balance) + Number(amount)).toFixed(2)} /></p>}
    </Modal>
  );
}

function Adjust({ pg, close, done }: { pg: Pg; close: () => void; done: (r: Done) => void }) {
  const { entity } = useCaisse();
  const [text, setText] = useState("");
  const [reason, setReason] = useState("");
  const [minus, setMinus] = useState(false);
  const key = useKeyFor(text, reason, minus);
  const amount = parseAmount(text);
  return (
    <Modal title={`Corriger le solde de ${pg.name}`} action="Corriger" disabled={!amount || !reason.trim()} onClose={close}
      onSubmit={async () => done(await post<Done>("corriger", { key: key.current, account: pg.id, entity: entity.id, amount: `${minus ? "-" : ""}${amount}`, reason }))}>
      <div className="seg"><button type="button" className={minus ? "" : "on"} onClick={() => setMinus(false)}>Ajouter</button>
        <button type="button" className={minus ? "on" : ""} onClick={() => setMinus(true)}>Retirer</button></div>
      <AmountInput value={text} onChange={setText} />
      <label>Motif (obligatoire)<input required maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
    </Modal>
  );
}

function Gift({ pg, close, done }: { pg: Pg; close: () => void; done: (r: Done) => void }) {
  const { entity, reloadPgs } = useCaisse();
  const [to, setTo] = useState<Pg | null>(null);
  const [text, setText] = useState("");
  const key = useKeyFor(text, to);
  const amount = parseAmount(text);
  return (
    <Modal title={`Don de ${pg.name}`} action="Donner" disabled={!amount || !to} onClose={close}
      onSubmit={async () => { done(await post<Done>("don", { key: key.current, account: pg.id, to: to!.id, entity: entity.id, amount })); reloadPgs(); }}>
      {to ? <p>À <b>{to.name}</b> <button type="button" className="link" onClick={() => setTo(null)}>changer</button></p>
        : <PgSearch autoFocus label="Donner à" placeholder="À qui ?" skip={[pg.id]} onPick={setTo} />}
      {to && <AmountInput value={text} onChange={setText} />}
      <p className="muted small">{pg.name} a {eur(pg.balance)}. Un don ne peut pas mettre en négat's.</p>
    </Modal>
  );
}

function Chrono({ pg, close, done }: { pg: Pg; close: () => void; done: (a: Pg) => void }) {
  const [text, setText] = useState("");
  return (
    <Modal title={`ChronoPlax de ${pg.name}`} action="Enregistrer" disabled={!parseAmount(text)} onClose={close}
      onSubmit={async () => done(await post<Pg>(`pg/${pg.id}/chrono`, { seconds: parseAmount(text) }))}>
      {pg.chrono && <p>Meilleur temps actuel : {pg.chrono.replace(".", ",")} s</p>}
      <AmountInput value={text} onChange={setText} label="Temps (secondes)" />
    </Modal>
  );
}

function PriceModal({ product, close, done }: { product: Product; close: () => void; done: (price: string) => void }) {
  const [text, setText] = useState("");
  const price = parseAmount(text);
  return (
    <Modal title={product.name} action="Ajouter au panier" disabled={!price} onClose={close} onSubmit={async () => done(price!)}>
      <AmountInput value={text} onChange={setText} label="Prix (€)" />
    </Modal>
  );
}
