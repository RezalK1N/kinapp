import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { api, type NotifLevel, type RightLevel } from "../api";
import { useAuth, useMe } from "../auth";
import { canAdminister } from "./Services";
import Avatar from "../components/Avatar";
import Band from "../components/Band";
import MyBoolss from "../components/MyBoolss";
import { useApi } from "../hooks";
import {
  currentSubscription, disablePushHere, enablePush, isIos, isStandalone, OFF_HERE, permission, pushSupported,
  type PushConfig,
} from "../push";

type InstallEvent = Event & { prompt: () => Promise<void> };

export default function Profile() {
  const me = useMe();
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [install, setInstall] = useState<InstallEvent | null>(null);
  const standalone = window.matchMedia("(display-mode: standalone)").matches;
  useEffect(() => {
    const onPrompt = (e: Event) => {
      e.preventDefault();
      setInstall(e as InstallEvent);
    };
    window.addEventListener("beforeinstallprompt", onPrompt);
    return () => window.removeEventListener("beforeinstallprompt", onPrompt);
  }, []);

  return (
    <div className="page narrow">
      <Band me={me} title={`${me.bucque || me.display_name} ${me.fams}`.trim()} avatar={<AvatarEdit />} logo />

      <MyBoolss />

      <Volet title="Notifications" id="notifications"><NotifSettings /></Volet>
      <Volet title="Mes coordonnées dans l'annuaire" id="mes-infos"><DirectoryForm /></Volet>
      <Volet title="Mes cours (Lise)" id="mes-cours"><LiseForm /></Volet>
      <Volet title="Mes droits" id="mes-droits"><MyRights /></Volet>
      {!standalone && (
        <Volet title="Installer l'appli" id="installer">
          {install ? (
            <button className="btn ghost" onClick={() => install.prompt()}>Ajouter à l'écran d'accueil</button>
          ) : (
            <p className="muted small">
              Sur iPhone : bouton Partager puis « Sur l'écran d'accueil ». Sur Android : menu ⋮ puis « Installer l'application ».
            </p>
          )}
        </Volet>
      )}
      <Volet title="À propos et mes données" id="a-propos">
        <p className="muted small">
          Ce que Kinapp utilise et pourquoi : <Link to="/confidentialite">Confidentialité</Link> ·{" "}
          <Link to="/mentions-legales">Mentions légales</Link>
        </p>
        <DeleteProfile />
      </Volet>

      {me.can_access_admin && <a className="btn ghost" href="/admin/">Administration Django</a>}
      <button className="btn" onClick={() => logout().then(() => navigate("/", { replace: true }))}>Se déconnecter</button>
    </div>
  );
}

/** Menu dépliant ; s'ouvre tout seul quand on arrive dessus par un lien (« /profil#mes-cours »). */
function Volet({ title, id, children }: { title: string; id: string; children: ReactNode }) {
  const { hash } = useLocation();
  const [open, setOpen] = useState(hash === `#${id}`);
  const ref = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    if (hash === `#${id}`) setOpen(true);
  }, [hash, id]);
  // Une fois déplié seulement : la page a alors sa vraie hauteur.
  useEffect(() => {
    if (open && hash === `#${id}`) ref.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [open, hash, id]);
  return (
    <details ref={ref} className="card volet anchor" id={id} open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary><h2>{title}</h2></summary>
      {children}
    </details>
  );
}

/** Photo de profil : toucher pour en choisir une, la changer ou l'enlever. */
function AvatarEdit() {
  const me = useMe();
  const { setAvatar } = useAuth();
  const [busy, setBusy] = useState(false);
  const run = async (photo: File | null) => {
    setBusy(true);
    try {
      await setAvatar(photo);
    } catch (e) {
      window.alert((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div>
      <div className="avatar-edit" aria-busy={busy}>
        <Avatar who={me} size={54} />
        <span className="avatar-plus" aria-hidden="true">+</span>
        <input type="file" accept="image/*" aria-label="Choisir une photo de profil" disabled={busy}
          onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) run(f); }} />
      </div>
      {me.avatar && <button type="button" className="link avatar-del" disabled={busy} onClick={() => run(null)}>Enlever</button>}
    </div>
  );
}

/** Ce que le PG renseigne lui-même pour l'annuaire (stocké dans Kinapp, pas dans niki). */
function DirectoryForm() {
  const me = useMe();
  const { updateMe } = useAuth();
  const [bucque, setBucque] = useState(me.bucque);
  const [last, setLast] = useState(me.last_name);
  const [first, setFirst] = useState(me.first_name);
  const [kgibs, setKgibs] = useState(me.kgibs);
  const [fams, setFams] = useState(me.fams);
  const [proms, setProms] = useState(me.proms);
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);
  const dirty = bucque.trim() !== me.bucque || kgibs.trim() !== me.kgibs || fams.trim() !== me.fams || proms !== me.proms
    || last.trim() !== me.last_name || first.trim() !== me.first_name;
  // La prom's de niki peut être hors de la liste (ancienne) : on la garde proposée.
  const promsOptions = me.proms_choices.includes(me.niki_proms) || !me.niki_proms
    ? me.proms_choices : [...me.proms_choices, me.niki_proms];
  const edit = <T,>(set: (v: T) => void) => (v: T) => { set(v); setState("idle"); };

  async function submit(e: FormEvent) {
    e.preventDefault();
    setState("saving");
    setError(null);
    try {
      // Une valeur identique à celle de niki n'est pas enregistrée à part.
      const own = (v: string, niki: string) => (v.trim() === niki ? "" : v.trim());
      await updateMe({
        custom_bucque: own(bucque, me.niki_bucque),
        custom_last_name: own(last, me.niki_last_name),
        custom_first_name: own(first, me.niki_first_name),
        kgibs: kgibs.trim(),
        custom_fams: own(fams, me.niki_fams),
        custom_proms: own(proms, me.niki_proms),
      });
      setState("saved");
    } catch (err) {
      setError((err as Error).message);
      setState("idle");
    }
  }

  return (
    <form className="form" onSubmit={submit}>
      <div className="row">
        <label>Bucque<input value={bucque} maxLength={46} placeholder={me.niki_bucque || "ta bucque"}
          onChange={(e) => edit(setBucque)(e.target.value)} /></label>
        <label>Fam'ss<input value={fams} maxLength={20}
          title="Lettres, chiffres, tirets, symboles : XLVI-77, 129μ16…" placeholder={me.niki_fams || "ex. 46-77"}
          onChange={(e) => edit(setFams)(e.target.value)} /></label>
        <label>Prom'ss
          <select value={proms} onChange={(e) => edit(setProms)(e.target.value)}>
            {!proms && <option value="">–</option>}
            {promsOptions.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        </label>
      </div>
      <div className="row">
        <label>Nom<input value={last} maxLength={46} placeholder={me.niki_last_name || "ton nom"} autoComplete="family-name"
          onChange={(e) => edit(setLast)(e.target.value)} /></label>
        <label>Prénom<input value={first} maxLength={46} placeholder={me.niki_first_name || "ton prénom"} autoComplete="given-name"
          onChange={(e) => edit(setFirst)(e.target.value)} /></label>
        <label>K'gib'ss<input value={kgibs} maxLength={20} placeholder="n° de chambre"
          onChange={(e) => edit(setKgibs)(e.target.value)} /></label>
      </div>
      <p className="muted small">Ces infos sont enregistrées dans Kinapp uniquement, niki n'est pas modifié.</p>
      <label className="check">
        <input type="checkbox" checked={me.hide_phone} onChange={(e) => updateMe({ hide_phone: e.target.checked })} />
        Masquer mon numéro dans l'annuaire
      </label>
      {error && <p className="error">{error}</p>}
      <div className="row" style={{ alignItems: "center" }}>
        <button className="btn" disabled={!dirty || state === "saving"}>Enregistrer</button>
        {state === "saved" && !dirty && <span className="muted small">Enregistré.</span>}
      </div>
    </form>
  );
}

/** Le clavier numérique d'iPhone n'a pas de tiret : on garde les chiffres et on insère le tiret après 4. */
export function formatLiseId(raw: string): string {
  const d = raw.replace(/\D/g, "").slice(0, 8);
  return d.length > 4 ? `${d.slice(0, 4)}-${d.slice(4)}` : d;
}

/** Identifiant Lise, saisi une fois : les cours de l'école s'affichent ensuite dans l'Agenda. */
function LiseForm() {
  const me = useMe();
  const { updateMe } = useAuth();
  const [value, setValue] = useState(me.lise_id);
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);
  const dirty = value.trim() !== me.lise_id;

  async function save(next: string) {
    setState("saving");
    setError(null);
    try {
      await updateMe({ lise_id: next });
      setValue(next);
      setState("saved");
    } catch (err) {
      setError((err as Error).message);
      setState("idle");
    }
  }

  return (
    <form className="form" onSubmit={(e: FormEvent) => { e.preventDefault(); save(value.trim()); }}>
      <label>Identifiant Lise
        <input value={value} inputMode="numeric" pattern="[0-9]{4}-[0-9]{4}" maxLength={9} autoComplete="off"
          placeholder="2024-1234" title="Format 2024-1234"
          onChange={(e) => { setValue(formatLiseId(e.target.value)); setState("idle"); }} />
      </label>
      <p className="muted small">
        À saisir une seule fois : tes cours s'affichent ensuite dans l'<Link to="/agenda">Agenda</Link>, à côté des
        événements de la rez. <b>Pas besoin de mot de passe</b> pour les cours : l'école publie l'emploi du temps
        de chaque identifiant dans un flux d'agenda, que Kinapp lit pour toi seul. Ton identifiant n'est visible que
        par toi. Efface-le pour retirer tes cours. Tes <Link to="/notes">notes</Link> et tes{" "}
        <Link to="/absences">absences</Link> demandent, elles, ton mot de passe de l'école.
      </p>
      {error && <p className="error">{error}</p>}
      <div className="row" style={{ alignItems: "center" }}>
        <button className="btn" disabled={!dirty || state === "saving"}>Enregistrer</button>
        {me.lise_id && (
          <button type="button" className="btn ghost" disabled={state === "saving"} onClick={() => save("")}>Effacer</button>
        )}
        {state === "saved" && !dirty && <span className="muted small">Enregistré.</span>}
      </div>
    </form>
  );
}

/** Suppression du profil Kinapp : ne touche jamais niki ni la Kfet. */
function DeleteProfile() {
  const { deleteMe } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await deleteMe();
      navigate("/", { replace: true });
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  if (!open) return <button className="btn danger sm" onClick={() => setOpen(true)}>Supprimer mon profil Kinapp</button>;
  return (
    <div className="danger-box">
      <p className="small">
        Kinapp efface ce qu'elle garde sur toi : tes saisies (bucque, nom, prénom, kgib's, fam's, prom's, identifiant Lise), ta photo,
        tes bool'ss et tes « j'aime »,
        « masquer mon numéro », le lien vers ta fiche Kfet et tes sessions. Tes actus restent, sans auteur ; la trace de tes
        rechargements reste pour la compta.
      </p>
      <p className="small">
        <b>niki et la Kfet ne sont pas modifiés</b> : l'annuaire, lu dans niki, t'affichera encore (avec ton
        numéro, puisque le réglage est effacé). Pour en sortir, écris au bureau. Si tu te reconnectes, un
        profil neuf est recréé.
      </p>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="row">
        <button className="btn danger" disabled={busy} onClick={confirm}>{busy ? "Suppression…" : "Supprimer définitivement"}</button>
        <button className="btn ghost" disabled={busy} onClick={() => setOpen(false)}>Annuler</button>
      </div>
    </div>
  );
}

const LEVELS: [NotifLevel, string][] = [["all", "Toutes"], ["pinned", "Épinglées"], ["none", "Aucune"]];

/** Quelles infos notifier (réglage du compte) et état de cet appareil. */
function NotifSettings() {
  const me = useMe();
  const { updateMe } = useAuth();
  const config = useApi<PushConfig>("push/config");
  const [here, setHere] = useState<boolean | null>(null);
  const [perm, setPerm] = useState(permission());
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    currentSubscription().then((s) => setHere(!!s)).catch(() => setHere(false));
  }, []);

  const run = async (fn: () => Promise<string | null>) => {
    setBusy(true);
    setMsg(null);
    try {
      setMsg(await fn());
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
      setPerm(permission());
    }
  };

  /** Choisir « Toutes » ou « Épinglées » active aussi cet appareil ; « Aucune » coupe tout (réglage du
   *  compte). L'autorisation se demande en premier : l'iPhone l'exige pendant le toucher. */
  const choose = (level: NotifLevel) => run(async () => {
    let note: string | null = null;
    if (level !== "none" && config.data?.enabled && pushSupported() && permission() !== "denied") {
      try {
        const granted = (await enablePush(config.data.public_key)) === "granted";
        if (granted) localStorage.removeItem(OFF_HERE);
        setHere(granted);
        note = granted ? "Notifications actives sur cet appareil." : "Le navigateur n'a pas donné l'autorisation : cet appareil ne recevra rien.";
      } catch (e) {
        note = (e as Error).message;
      }
    }
    await updateMe({ notif_level: level });
    return level === "none" ? "Tu ne recevras plus de notification." : note;
  });
  const disable = () => run(async () => {
    await disablePushHere();
    localStorage.setItem(OFF_HERE, "1");
    setHere(false);
    return "Notifications coupées sur cet appareil.";
  });
  const test = () => run(async () => {
    const r = await api<{ sent: number }>("push/test", { method: "POST" });
    return r.sent ? "Notification d'essai envoyée." : "Aucun appareil n'a reçu l'essai.";
  });

  let device: ReactNode;
  if (!config.data) device = null;
  else if (!config.data.enabled) device = <p className="muted small">Les notifications ne sont pas encore branchées sur le serveur.</p>;
  else if (!pushSupported())
    device = (
      <p className="muted small">
        {isIos() && !isStandalone()
          ? "Sur iPhone, ajoute d'abord Kinapp à l'écran d'accueil (Partager, puis « Sur l'écran d'accueil ») et ouvre-la depuis là."
          : "Ce navigateur ne gère pas les notifications."}
      </p>
    );
  else if (perm === "denied")
    device = <p className="muted small">Notifications bloquées pour Kinapp dans les réglages du navigateur ou du téléphone : réautorise-les là-bas.</p>;
  else if (here && me.notif_level !== "none")
    device = (
      <div className="row notif-row">
        <span className="ok small">Activées sur cet appareil</span>
        <button className="btn ghost sm" onClick={test} disabled={busy}>Essayer</button>
        <button className="link" onClick={disable} disabled={busy}>Couper sur cet appareil</button>
      </div>
    );
  else device = <p className="muted small">{me.notif_level === "none" ? "" : "Cet appareil ne reçoit rien pour l'instant : touche ton choix ci-dessus pour l'activer."}</p>;

  return (
    <section>
      <p className="muted small">Quelles infos te notifier, sur tous tes appareils. Ton choix active aussi celui-ci.</p>
      <div className="seg three" role="radiogroup" aria-label="Notifications">
        {LEVELS.map(([v, label]) => (
          <button key={v} role="radio" aria-checked={me.notif_level === v} className={me.notif_level === v ? "on" : ""}
            disabled={busy} onClick={() => choose(v)}>
            {label}
          </button>
        ))}
      </div>
      <label className="check">
        <input type="checkbox" checked={me.notif_balance && me.notif_level !== "none"} disabled={busy || me.notif_level === "none"}
          onChange={(e) => {
            const on = e.target.checked;
            run(async () => { await updateMe({ notif_balance: on }); return null; });
          }} />
        Me prévenir quand mon solde K'fet passe sous {Number(me.low_balance).toLocaleString("fr-FR")} €
      </label>
      {device}
      {msg && <p className="muted small">{msg}</p>}
    </section>
  );
}


const LEVEL_LABEL: Record<RightLevel, string> = {
  propose: "proposer (soumis à validation)",
  publish: "publier",
  review: "publier et valider",
};

/** « Mes droits » : rôles Kinapp, associations (rôle dans chacune), où je peux publier. */
function MyRights() {
  const me = useMe();
  const assoc = me.associations ?? [];
  const rights = me.channel_rights ?? [];
  return (
    <section className="rights">
      <div>
        {me.role_labels.map((r) => <span key={r} className="chip">{r}</span>)}
        {(me.role_sources ?? []).map((r) => <span key={`p-${r.name}`} className="chip strong" title={r.why}>{r.name}</span>)}
      </div>
      {me.suspension && (
        <p className="ad-suspended">
          Tes publications sont suspendues jusqu'au {new Date(me.suspension.until).toLocaleDateString("fr-FR", { day: "numeric", month: "long" })} :
          « {me.suspension.reason} ». Ton agenda perso marche toujours.
        </p>
      )}
      <h3 className="rights-h">Mes associations</h3>
      {assoc.length ? (
        <ul className="rights-list">
          {assoc.map((a) => (
            <li key={a.key}>
              <Link to={`/boquettes/${a.key}`}>{a.label}</Link>
              <span className={`rights-role${a.role === "Membre" ? " muted" : ""}`}>{a.role}</span>
            </li>
          ))}
        </ul>
      ) : <p className="muted small">Aucune association trouvée dans le LDAP.</p>}
      {(me.other_groups ?? []).length > 0 && (
        <p className="small">Autres groupes : {me.other_groups.map((g) => <span key={g} className="chip">{g}</span>)}</p>
      )}
      <h3 className="rights-h">Où je peux publier</h3>
      {rights.length ? (
        <ul className="rights-list">
          {rights.map((r) => (
            <li key={r.key}><span>{r.label}</span><span className={`rights-level lv-${r.level ?? r.event_level}`}>
              {r.level === r.event_level
                ? r.level && LEVEL_LABEL[r.level]
                : `infos : ${r.level ? LEVEL_LABEL[r.level] : "rien"} · agenda : ${r.event_level ? LEVEL_LABEL[r.event_level] : "rien"}`}
            </span></li>
          ))}
        </ul>
      ) : <p className="muted small">Nulle part pour l'instant.</p>}
      <p className="muted small">
        Associations et rôles viennent du LDAP (groupes gérés dans niki) ; les droits de publication se règlent
        dans l'administration de Kinapp ou sur la page de ta boquette{canAdminister(me) ? "." : " : demande à un admin ou à ton Zident."}
      </p>
      {canAdminister(me) && <Link to="/gestion" className="btn ghost sm">Ouvrir l'administration</Link>}
    </section>
  );
}
