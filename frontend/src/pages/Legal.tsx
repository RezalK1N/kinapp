/**
 * Confidentialité, mentions légales et règles d'usage.
 *
 * Les coordonnées (asso, bureau, hébergeur) viennent de GET /api/legal, donc du .env :
 * rien de réel dans le repo public. Ces textes sont un minimum de bonne foi, pas un
 * avis juridique : ils sont à faire relire par le bureau (voir docs/registre-traitements.md).
 */
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth";
import Logo from "../components/Logo";
import { useApi } from "../hooks";

export type Legal = {
  org_name: string;
  org_address: string;
  org_id: string;
  director: string;
  contact_email: string;
  host_name: string;
  host_address: string;
  retention_days: number;
  terms_version: string;
  updated: string;
  kfet_balance_public: boolean;
  kfet_history_public: boolean;
};

/** Valeur du .env, ou un repère visible tant qu'elle n'est pas remplie. */
function Field({ value, label }: { value?: string; label: string }) {
  return value ? <>{value}</> : <span className="lg-todo">[{label} à compléter]</span>;
}

function Contact({ legal }: { legal: Legal | null }) {
  const mail = legal?.contact_email;
  return mail ? <a href={`mailto:${mail}`}>{mail}</a> : <Field label="adresse de contact du bureau" />;
}

function LegalPage({ title, children }: { title: string; children: ReactNode }) {
  const { me } = useAuth();
  return (
    <div className={me ? "page narrow lgl" : "lgl lg-out"}>
      {!me && <Link to="/" className="muted small">← Connexion</Link>}
      <h1>{title}</h1>
      {children}
      <p className="muted small lg-links">
        <Link to="/confidentialite">Confidentialité</Link> · <Link to="/mentions-legales">Mentions légales</Link>
      </p>
    </div>
  );
}

function retention(legal: Legal | null) {
  const days = legal?.retention_days ?? 365;
  return days % 365 === 0 ? `${days / 365} an${days > 365 ? "s" : ""}` : `${days} jours`;
}

function kfetVisibility(legal: Legal | null) {
  if (!legal) return "Ta Kfet : …";
  const shown = [legal.kfet_balance_public && "ton solde", legal.kfet_history_public && "tes consos et tes stats"].filter(Boolean);
  return shown.length
    ? `Les résidents connectés peuvent voir ${shown.join(" et ")} en te cherchant dans l'onglet Kfet.`
    : "Ton solde et ton historique Kfet ne sont visibles que par toi et l'équipe de la Kfet.";
}

export function Confidentialite() {
  const { data: legal } = useApi<Legal>("legal");
  return (
    <LegalPage title="Confidentialité">
      <p className="muted small">Mise à jour : {legal?.updated ?? "…"}</p>
      <section className="card">
        <h2 className="h-small">En bref</h2>
        <p>
          Kinapp est l'appli de la rez, réservée aux résidents. Elle affiche des infos qui existent déjà
          ailleurs (niki, la Kfet, le LDAP) et ne les modifie jamais. Elle ne sert à rien d'autre que la vie
          de la rez : pas de pub, pas de revente, pas de pistage.
        </p>
      </section>

      <section className="card">
        <h2 className="h-small">Qui est responsable</h2>
        <p>
          <Field value={legal?.org_name} label="nom de l'asso" />, l'association qui gère la rez. Pour toute
          question sur tes données : <Contact legal={legal} />.
        </p>
      </section>

      <section className="card">
        <h2 className="h-small">Les données utilisées</h2>
        <ul>
          <li><b>Identité</b> : identifiant niki, nom, prénom, adresse mail.</li>
          <li><b>Infos de la rez</b> : bucque, fam's, prom's, kgib's (chambre), téléphone.</li>
          <li><b>Kfet</b> : solde, historique de consos et de rechargements, stats.</li>
          <li><b>Nouveau site Kfet</b>, en test : une copie de ta fiche Kfet (nom, bucque, fam's, prom's, contact, solde), visible de la team Rézal seulement. Les essais ne touchent pas à ton vrai solde.</li>
          <li><b>Droits</b> : tes groupes LDAP (résident, bureau, Kfet…), pour savoir ce que tu peux faire.</li>
          <li><b>Contenus</b> : les infos (et leurs photos, recompressées sans données de localisation ; l'original envoyé n'est pas gardé ; les PDF joints sont gardés tels quels, avec ce que leur auteur y a mis) et les événements de l'agenda, avec leurs tags et leur auteur (bucque, nom, fam's).</li>
          <li><b>Notifications</b>, si tu les autorises : l'adresse d'abonnement de chaque appareil (fournie par ton navigateur) et ton choix (toutes, épinglées, aucune, solde K'fet bas). Pour le solde bas, Kinapp retient seulement si ton compte est sous le seuil, pas le montant.</li>
          <li><b>Ce que tu saisis</b> dans ton profil : bucque, nom, prénom, kgib's, fam's, prom's, « masquer mon numéro », et ta photo de profil si tu en mets une (recadrée et réduite, l'original n'est pas gardé).</li>
          <li><b>Bool'ss</b> que tu demandes : leur nom, la boquette, et la réponse donnée. <b>J'aime</b> : les infal'ss que tu as aimées.</li>
          <li><b>Votes</b> : ta présence à une séance et le fait que tu as voté, vus par les organisateurs, jamais pour qui. Un lien chiffré avec ton bulletin existe jusqu'au dépouillement (pour retirer le vote d'un absent), puis il est détruit. Présences et votants sont effacés 30 jours après la séance, même si tu supprimes ton profil avant.</li>
          <li><b>Sondages</b> : tes réponses, avec ton nom ou anonymes selon le sondage. C'est écrit avant que tu répondes. Une réponse anonyme reste reliée à toi par une empreinte illisible jusqu'à la clôture, pour que tu puisses la modifier, puis ce lien est détruit.</li>
          <li><b>Cours de l'école</b>, si tu le choisis : ton identifiant Lise et ton emploi du temps, sans mot de passe.</li>
          <li><b>Notes et absences</b>, si tu te connectes à Lise dans ces onglets : la dernière copie de tes notes et absences, et ton mot de passe de l'école <b>seulement si tu coches « Rester connecté »</b>. Tout est chiffré avec une clé gardée par ton appareil. Dans Moyennes, ton choix pour relier le code d'une évaluation à sa ligne de l'Excel, effacé quand le vote est terminé (jamais la note ni la moyenne).</li>
          <li><b>Photos</b> : les photos des albums publiés par les admins, où tu peux apparaître, et tes éventuelles demandes de retrait.</li>
          <li><b>« Mes photos »</b> (seulement pour les PG autorisés par un admin et volontaires) : 2 à 4 photos de ton visage que tu donnes toi-même, la date de ton accord, puis l'empreinte de ton visage et la liste des photos où tu es reconnu. L'empreinte est une donnée biométrique, calculée et utilisée seulement avec ton accord explicite. Un admin vérifie tes photos une fois, puis elles sont effacées ; l'empreinte est chiffrée sur le serveur de l'asso. Toi seul vois ton dossier.</li>
          <li><b>Si tu n'es pas inscrit à « Mes photos »</b> : dans les albums choisis par les admins, les visages de toutes les personnes visibles sont comparés à ceux des inscrits. Le tien l'est en mémoire, le temps de lire la photo. Ni ton empreinte ni ton nom ne sont gardés, et rien ne dit que tu es sur la photo. Si tu ne veux pas, demande à un admin : il masque la photo ou retire l'album de la recherche.</li>
          <li><b>Drive</b>, si tu t'y connectes : ton compte NAS, le jeton de ta session NAS (chiffré, jamais ton mot de passe), et les fichiers que tu ouvres ou déposes.</li>
          <li><b>Technique</b> : un cookie de session pour rester connecté, et la date de ta dernière connexion.</li>
        </ul>
      </section>

      <section className="card">
        <h2 className="h-small">D'où elles viennent</h2>
        <ul>
          <li><b>niki</b> : ton compte (identifiant, nom, mail, bucque, chambre, téléphone). Le mot de passe est vérifié par niki, Kinapp ne le garde pas.</li>
          <li><b>La Kfet</b> : solde, consos, bucque, fam's et prom's. Lecture seule.</li>
          <li><b>Le LDAP</b> : tes groupes. Lecture seule.</li>
          <li><b>Lise</b> (l'école) : ton emploi du temps, lu sur le flux d'agenda public de ton identifiant Lise. Tes notes et absences, lues avec ton compte quand tu ouvres ces onglets. Lecture seule.</li>
          <li><b>Le NAS de l'asso</b> : les photos des phot'ss, lues avec un compte en lecture seule. Kinapp garde seulement une copie réduite de chaque photo publiée, sans ses métadonnées (lieu, appareil).</li>
          <li><b>Le NAS de l'asso</b>, onglet Drive : les dossiers d'équipe, lus et modifiés avec <b>ton</b> compte, donc avec tes droits sur le NAS et rien de plus. Ton mot de passe est vérifié par niki puis envoyé une seule fois au NAS pour ouvrir ta session ; Kinapp ne le garde pas.</li>
          <li><b>Toi</b> : ce que tu modifies dans ton profil, stocké dans Kinapp uniquement.</li>
        </ul>
      </section>

      <section className="card">
        <h2 className="h-small">À quoi elles servent</h2>
        <ul>
          <li>Te connecter avec ton compte niki et te donner les bons droits.</li>
          <li>L'annuaire des résidents, pour se retrouver entre PG.</li>
          <li>Ton compte Kfet : solde, historique, stats, rechargement.</li>
          <li>L'agenda et les infos de la rez, avec tes cours si tu as saisi ton identifiant Lise.</li>
          <li>Te montrer tes notes et tes absences, si tu te connectes à Lise.</li>
          <li>Partager entre PG les photos de la vie de la rez (onglet Photos).</li>
          <li>Accéder aux dossiers de tes boquettes et modifier des documents en ligne (onglet Drive).</li>
          <li>Te prévenir par notification des nouvelles infos et de ton solde K'fet bas, si tu l'as accepté.</li>
        </ul>
        <p className="muted small">
          Base : l'intérêt de l'asso à faire tourner la rez pour ses membres. Pour les cours : ton accord, que tu
          retires en effaçant ton identifiant Lise. Pour les notes et absences : ton accord, que tu retires avec
          « Oublier mon accès à Lise ». Pour les notifications : ton accord, donné à ton navigateur, que
          tu retires dans ton profil (« Aucune » ou « Couper sur cet appareil ») ou dans les réglages du téléphone.
        </p>
      </section>

      <section className="card">
        <h2 className="h-small">Qui les voit</h2>
        <ul>
          <li>L'annuaire n'est visible que par les résidents connectés qui ont accepté les règles d'usage.</li>
          <li>Tu peux <b>masquer ton numéro</b> dans ton profil.</li>
          <li>{kfetVisibility(legal)}</li>
          <li>Les admins de Kinapp (bureau, rezal) peuvent voir la base pour la maintenance.</li>
          <li>Ton identifiant Lise et tes cours ne sont visibles que par toi (ni annuaire, ni admins via l'interface).</li>
          <li>Tes notes et absences ne sont visibles que par toi. Ce que Kinapp enregistre est illisible sans la clé de ton appareil ; le serveur ne les lit qu'au moment où tu les demandes.</li>
          <li>
            Les photos ne sont visibles que par les résidents connectés, seulement dans les albums publiés par les
            admins. Sur chaque photo, <b>« Demander le retrait »</b> la masque tout de suite pour tout le monde ; un
            admin vérifie ensuite la demande.
          </li>
          <li>« Mes photos » : tes photos de référence et ton empreinte sont chiffrées et ne sont dans aucune sauvegarde. Un admin voit tes photos une fois, pour vérifier que c'est bien toi. Le calcul se fait sur le serveur de l'asso, rien ne part ailleurs.</li>
          <li>Le Drive montre seulement ce que le NAS t'ouvre. L'éditeur de documents tourne sur le serveur de Kinapp : tes documents ne partent chez aucun service extérieur.</li>
          <li>Les changements de droits, validations et suspensions sont notés dans un journal, gardé un an et lu par les admins.</li>
          <li>Une info publiée est visible par tous les résidents connectés, avec le nom, la bucque, la fam's, la prom's et la photo de profil de son auteur, et le bool'ss qu'il a choisi d'afficher.</li>
          <li>Tes réponses à un sondage ne sont lues que par son auteur et les PG qu'il a désignés, nommés au-dessus des questions.</li>
          <li>La page d'une boquette montre aux résidents connectés ses membres présents dans l'annuaire (bucque, nom, fam's, prom's, photo de profil, rôle écrit par le Zident). Si tu en fais partie, un bouton sur la page t'en retire tout de suite.</li>
          <li>Sous une infal'ss, on voit le nombre de « j'aime », jamais qui a aimé. Une demande de bool'ss est lue par les admins et le Zident de la boquette.</li>
          <li>
            Rien n'est transmis à l'extérieur, sauf quand tu recharges (le paiement se fait chez HelloAsso), ton
            identifiant Lise (et ton mot de passe de l'école pour les notes et absences), envoyé à Lise seulement, et les notifications : elles passent par
            le service de ton navigateur (Google pour Chrome et Android, Apple pour iPhone et Safari, Mozilla pour
            Firefox, Microsoft pour Edge), chiffrées de bout en bout, donc illisibles pour lui.
          </li>
        </ul>
      </section>

      <section className="card">
        <h2 className="h-small">Combien de temps</h2>
        <ul>
          <li>Ton profil Kinapp (tes saisies) est effacé après {retention(legal)} sans connexion, ou tout de suite si tu le demandes, avec ta photo, tes bool'ss et tes « j'aime ».</li>
          <li>Les infos lues dans niki, la Kfet et le LDAP restent dans ces outils, avec leurs propres règles.</li>
          <li>Tes cours ne sont pas enregistrés : Kinapp les garde en mémoire 7 jours au plus, pour les afficher si Lise ne répond pas.</li>
          <li>Ton accès à Lise et la copie de tes notes et absences : 12 h, ou 180 jours si tu coches « Rester connecté ». Effacés tout de suite avec « Oublier mon accès à Lise », ta déconnexion de Kinapp sur cet appareil, ou ton profil.</li>
          <li>La trace d'un rechargement est gardée pour la comptabilité de l'asso, même après suppression du profil.</li>
          <li>La copie réduite d'une photo reste tant que son album est publié et que la photo est sur le NAS ; une photo retirée n'est plus montrée.</li>
          <li>« Mes photos » : tes photos de référence sont effacées dès que ton empreinte est calculée, au plus tard 90 jours après l'envoi. L'empreinte et ton dossier sont effacés dès que tu retires ton accord, qu'un admin te retire l'accès ou que tu supprimes ton profil, et au plus tard au bout d'un an (l'accord est alors à redonner). Ils ne sont pas dans les sauvegardes de Kinapp.</li>
          <li>Ta session Drive dure 7 jours, ou jusqu'à « Déconnecter le Drive » ; les fichiers restent sur le NAS, Kinapp n'en garde pas de copie.</li>
          <li>Un sondage et ses réponses sont effacés un an après la clôture. Tes réponses partent avec ton profil, sauf celles déjà anonymisées.</li>
          <li>L'abonnement d'un appareil aux notifications est effacé dès que tu les coupes, que ton navigateur l'abandonne, ou avec ton profil.</li>
        </ul>
      </section>

      <section className="card">
        <h2 className="h-small">Tes droits</h2>
        <p>
          Tu peux voir tes données (ton profil et l'onglet Kfet), les corriger (ton profil, ou niki et la Kfet
          pour ce qui vient de là), et demander leur suppression : <b>Profil → Supprimer mon profil Kinapp</b>.
          Pour une photo où tu apparais : bouton « Demander le retrait » sous la photo, ou écris au bureau pour
          qu'elle soit aussi effacée du NAS. Pour tout le reste (disparaître de l'annuaire, corriger niki ou la Kfet, une question), écris au
          bureau : <Contact legal={legal} />. Tu peux aussi saisir la CNIL (cnil.fr).
        </p>
      </section>
    </LegalPage>
  );
}

export function MentionsLegales() {
  const { data: legal } = useApi<Legal>("legal");
  return (
    <LegalPage title="Mentions légales">
      <section className="card">
        <h2 className="h-small">Éditeur</h2>
        <p>
          <Field value={legal?.org_name} label="nom de l'asso" /><br />
          <Field value={legal?.org_address} label="adresse" /><br />
          {legal?.org_id && <>{legal.org_id}<br /></>}
          Directeur de la publication : <Field value={legal?.director} label="fonction" /><br />
          Contact : <Contact legal={legal} />
        </p>
      </section>
      <section className="card">
        <h2 className="h-small">Hébergement</h2>
        <p>
          <Field value={legal?.host_name} label="hébergeur" /><br />
          <Field value={legal?.host_address} label="adresse de l'hébergeur" />
        </p>
      </section>
      <section className="card">
        <h2 className="h-small">Usage</h2>
        <p>Kinapp est réservée aux résidents. Les données personnelles sont décrites dans la page <Link to="/confidentialite">Confidentialité</Link>.</p>
      </section>
    </LegalPage>
  );
}

export const TERMS = [
  "L'annuaire et les infos des autres PG restent dans la rez : pas de capture d'écran, d'export ni de partage à l'extérieur.",
  "Pas de démarchage, de spam ni d'usage commercial des numéros et des infos de l'annuaire.",
  "Ton compte est personnel : tu ne le prêtes pas.",
  "Ce que tu publies respecte les autres résidents.",
  "Les photos de l'onglet Photos restent dans la rez : pas de republication ailleurs sans l'accord des personnes qui y sont.",
  "Dans les albums choisis par les admins, les visages sont comparés à ceux des PG inscrits à « Mes photos », sans garder ceux des autres. Si tu ne veux pas, dis-le à un admin.",
];

/** Écran affiché tant que la version courante des règles n'est pas acceptée. */
export function TermsGate() {
  const { acceptTerms, logout } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function accept() {
    setBusy(true);
    setError(null);
    try {
      await acceptTerms();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <div className="login-card lg-terms">
        <Logo size={72} />
        <h1>Règles d'usage</h1>
        <p className="muted">Kinapp montre des infos sur les résidents. En l'utilisant, tu t'engages à :</p>
        <ul>{TERMS.map((t) => <li key={t}>{t}</li>)}</ul>
        <p className="muted small">
          Ce que Kinapp fait de tes données : <Link to="/confidentialite">Confidentialité</Link>.
        </p>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="btn" disabled={busy} onClick={accept}>J'accepte</button>
        <button className="btn ghost" disabled={busy} onClick={() => logout()}>Refuser et me déconnecter</button>
      </div>
    </div>
  );
}
