import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { fmtAgo } from "../format";
import { PasteNames } from "./Group";
import { errorText, eur, newKey, parseAmount, post, useCaisse, usePoll, type Guest, type Meal, type Pg } from "./lib";
import { Empty, Modal, Money, PgSearch } from "./ui";

const people = (n: number) => `${n} inscrit${n > 1 ? "s" : ""}`;
const state = (m: Meal) => (m.cancelled ? "remboursé" : m.status === "closed" ? "débité" : "abandonné");

/** Repas : le trésorier ouvre, on inscrit pendant le repas, le trésorier clôture et tout le monde est débité. */
export default function Meals() {
  const { entity, can } = useCaisse();
  const navigate = useNavigate();
  const [add, setAdd] = useState(false);
  const meals = usePoll<Meal[]>(`repas?entity=${entity.id}`, 10_000);
  const open = meals.data?.filter((m) => m.status === "open") ?? [];
  const past = meals.data?.filter((m) => m.status !== "open") ?? [];
  return (
    <>
      <div className="ks-title"><h1>Repas</h1>{can("treasury") && <button className="btn sm" onClick={() => setAdd(true)}>Ouvrir un repas</button>}</div>
      <p className="muted">Un trésorier ouvre le repas avec le montant à répartir. Pendant le repas, on inscrit ceux qui mangent. Personne n'est débité avant que le trésorier clôture.</p>
      {meals.error && <p className="error">{meals.error}</p>}
      {meals.data && !open.length && <Empty>Aucun repas ouvert à {entity.name}.</Empty>}
      <div className="ks-cards">
        {open.map((m) => (
          <Link key={m.id} to={`/caisse/repas/${m.id}`} className="card ks-meal">
            <h2>{m.title}</h2>
            <span>{eur(m.total)} à répartir, {people(m.count)}</span>
            <span className="muted small">Ouvert {fmtAgo(m.created_at)} par {m.created_by}</span>
          </Link>
        ))}
      </div>
      {past.length > 0 && (
        <>
          <h2>Repas terminés</h2>
          <ul className="ks-tickets">
            {past.map((m) => (
              <li key={m.id} className={m.status === "closed" && !m.cancelled ? "" : "off"}>
                <div className="ks-grow"><Link className="ks-name" to={`/caisse/repas/${m.id}`}>{m.title}</Link>
                  <span className="muted small">{people(m.count)}, {state(m)}, {fmtAgo(m.closed_at!)} par {m.closed_by}</span></div>
                <span className="ks-money">{eur(m.total)}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {add && <MealForm close={() => setAdd(false)} done={(m) => navigate(`/caisse/repas/${m.id}`)} />}
    </>
  );
}

function MealForm({ meal, close, done }: { meal?: Meal; close: () => void; done: (m: Meal) => void }) {
  const { entity } = useCaisse();
  const key = useRef(newKey());
  const [title, setTitle] = useState(meal?.title ?? "");
  const [total, setTotal] = useState(meal?.total.replace(".", ",") ?? "");
  const [min, setMin] = useState(meal?.min_balance.replace(".", ",") ?? "");
  return (
    <Modal title={meal ? "Modifier le repas" : "Ouvrir un repas"} action={meal ? "Enregistrer" : "Ouvrir"} disabled={!title.trim() || !parseAmount(total)} onClose={close}
      onSubmit={async () => {
        const json = { title, total: parseAmount(total), min_balance: min.trim() || "0" };
        done(meal ? await api<Meal>(`caisse/repas/${meal.id}`, { method: "PATCH", json }) : await post<Meal>("repas", { ...json, key: key.current, entity: entity.id }));
      }}>
      <label>Nom du repas<input autoFocus required maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Raclette" /></label>
      <label>Montant total à répartir (€)<input required inputMode="decimal" value={total} onChange={(e) => setTotal(e.target.value)} placeholder="0,00" />
        <span className="muted small">Il peut encore changer jusqu'à la clôture.</span></label>
      <label>Solde minimum pour participer (€)<input inputMode="decimal" value={min} onChange={(e) => setMin(e.target.value)} placeholder="0,00" />
        <span className="muted small">En dessous, seul un trésorier peut inscrire la personne.</span></label>
    </Modal>
  );
}

export function MealPage() {
  const { id } = useParams();
  const { can, say, reloadPgs, updatePg, pgs } = useCaisse();
  const poll = usePoll<Meal>(`repas/${id}`, 5000);
  const [meal, setMeal] = useState<Meal | null>(null);
  const [modal, setModal] = useState<"" | "edit" | "close" | "drop" | "refund">("");
  useEffect(() => setMeal(poll.data), [poll.data]);
  if (!meal) return poll.error ? <p className="error">{poll.error}</p> : <Empty>Chargement…</Empty>;

  const treasurer = can("treasury");
  const guests = meal.guests ?? [];
  const open = meal.status === "open";
  const after = (g: Guest) => Number(g.balance) - Number(g.share);
  const negative = guests.filter((g) => after(g) < 0);
  const done = (m: Meal, message: string) => { setMeal(m); setModal(""); reloadPgs(); poll.reload(); say(message); };

  function add(found: Pg[]) {
    post<Meal>(`repas/${meal!.id}/inscrits`, { accounts: found.map((p) => p.id) })
      .then((m) => { setMeal(m); say(found.length === 1 ? `${found[0].name} est inscrit.` : `${found.length} PG inscrits.`); })
      .catch((e) => say(errorText(e), true));
  }
  const remove = (g: Guest) => api<Meal>(`caisse/repas/${meal.id}/inscrits/${g.id}`, { method: "DELETE" })
    .then((m) => { setMeal(m); say(`${g.name} est retiré.`); }).catch((e) => say(errorText(e), true));

  return (
    <>
      <p><Link to="/caisse/repas">‹ Tous les repas</Link></p>
      <div className="ks-title"><h1>{meal.title}</h1>
        {open && treasurer && <><button className="btn ghost sm" onClick={() => setModal("edit")}>Modifier</button><button className="link danger" onClick={() => setModal("drop")}>Abandonner</button></>}
        {!open && <span className="ks-tag">{state(meal)}</span>}</div>
      <div className="ks-stats">
        <div><span className="muted small">À répartir</span><b>{eur(meal.total)}</b></div>
        <div><span className="muted small">Inscrits</span><b>{guests.length}</b></div>
        <div><span className="muted small">Part de chacun</span><b>{guests.length ? eur(guests[guests.length - 1].share) : "à venir"}</b></div>
        <div><span className="muted small">Solde minimum</span><b>{Number(meal.min_balance) ? eur(meal.min_balance) : "aucun"}</b></div>
      </div>
      {open && (can("debit") || treasurer) && (
        <div className="form">
          <PgSearch autoFocus placeholder="Inscrire un PG" label="Inscrire un PG" skip={guests.map((g) => g.id)} onPick={(p) => add([p])} />
          <PasteNames onAdd={add} />
        </div>
      )}
      {!guests.length && <Empty>Personne n'est inscrit pour l'instant.</Empty>}
      <ul className="ks-people">
        {guests.map((g) => (
          <li key={g.id}>
            <span className="ks-grow"><b>{g.name}</b> <span className="muted small">{[g.fams, g.proms].filter(Boolean).join(" · ")}</span>
              {open && Number(g.balance) < Number(meal.min_balance) && <span className="ks-tag bad">sous le minimum</span>}
              {open && !g.debitable && <span className="ks-tag bad">bloqué</span>}
              <span className="muted small ks-by">par {g.added_by}</span></span>
            <span className="ks-ticket-end"><Money value={(-Number(g.share)).toFixed(2)} />{open && <span className="small muted">reste <Money value={after(g).toFixed(2)} /></span>}</span>
            {g.can_remove && <button type="button" className="ks-x" aria-label={`Retirer ${g.name}`} onClick={() => remove(g)}>×</button>}
          </li>
        ))}
      </ul>
      {open && treasurer && <button className="btn ks-pay" disabled={!guests.length} onClick={() => setModal("close")}>Clôturer et débiter {people(guests.length)}</button>}
      {open && !treasurer && <p className="muted small">Un trésorier clôturera le repas : c'est là que chacun sera débité.</p>}
      {meal.status === "closed" && !meal.cancelled && treasurer && <button className="link danger" onClick={() => setModal("refund")}>Annuler ce repas et rembourser tout le monde</button>}

      {modal === "edit" && <MealForm meal={meal} close={() => setModal("")} done={(m) => done(m, "Repas modifié.")} />}
      {modal === "close" && (
        <Modal title="Clôturer le repas ?" action={`Débiter ${eur(meal.total)}`} onClose={() => setModal("")} onSubmit={async () => {
          const m = await post<Meal>(`repas/${meal.id}/cloturer`, { guests: guests.map((g) => g.id), total: meal.total });
          for (const g of m.guests ?? []) {
            const pg = pgs.find((p) => p.id === g.id);
            if (pg) updatePg({ ...pg, balance: g.balance });
          }
          done(m, `Repas clôturé : ${people(guests.length)}, ${eur(meal.total)} au total.`);
        }}>
          <p>{eur(meal.total)} répartis entre {people(guests.length)}, soit {eur(guests[guests.length - 1]?.share ?? 0)} chacun. Tout le monde est débité maintenant.</p>
          {negative.length > 0 && <p className="ks-alert">Passent en négat's : {negative.map((g) => g.name).join(", ")}.</p>}
        </Modal>
      )}
      {modal === "drop" && (
        <Modal title="Abandonner ce repas ?" danger action="Abandonner" onClose={() => setModal("")} onSubmit={async () => done(await api<Meal>(`caisse/repas/${meal.id}`, { method: "DELETE" }), "Repas abandonné, personne n'est débité.")}>
          <p>Personne n'est débité, et plus personne ne peut s'y inscrire.</p>
        </Modal>
      )}
      {modal === "refund" && (
        <Modal title="Rembourser tout le monde ?" danger action="Rembourser" onClose={() => setModal("")} onSubmit={async () => {
          await post(`lots/${meal.id}/annuler`);
          done({ ...meal, cancelled: true }, "Repas annulé, tout le monde est remboursé.");
        }}><p>{people(guests.length)}, {eur(meal.total)} au total. L'opération reste visible dans l'historique, barrée.</p></Modal>
      )}
    </>
  );
}
