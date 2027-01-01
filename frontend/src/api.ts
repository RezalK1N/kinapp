// Petit client pour l'API Django (cookies de session + jeton CSRF).

export type Me = {
  username: string;
  first_name: string;
  last_name: string;
  /** Ce que dit niki, avant ce que le PG a corrigé dans son compte. */
  niki_first_name: string;
  niki_last_name: string;
  bucque: string;
  display_name: string;
  fams: string;
  proms: string;
  roles: string[];
  role_labels: string[];
  /** Publier des événements (agenda), pour tout le monde ou pour une audience (Zt). */
  can_publish: boolean;
  /** Publier un événement pour tout le monde (sans audience). */
  can_publish_everyone: boolean;
  /** Publier une information (page Infos), pour tout le monde ou pour une audience. */
  can_post_info: boolean;
  /** Publier une information pour tout le monde (sans audience). */
  can_post_info_everyone: boolean;
  /** Canaux cochables dans « Publier pour » ; mode « propose » = soumis à validation. */
  info_audiences: Audience[];
  /** Droit sur « Tout le monde » : publier, proposer, ou rien. */
  everyone_mode: "publish" | "propose" | null;
  /** Valide les propositions d'au moins un canal (Com int). */
  can_review: boolean;
  /** « Mes droits » : rôles de publication (/admin), associations, droits par canal. */
  publish_roles: string[];
  /** Les mêmes, avec d'où ils viennent (« groupe Com_int »). */
  role_sources: { name: string; why: string }[];
  associations: { key: string; label: string; role: string; level: RightLevel | null }[];
  channel_rights: ChannelRight[];
  /** « Publier pour » de l'agenda, quand un rôle sépare infos et événements. */
  event_audiences: Audience[];
  event_everyone_mode: "publish" | "propose" | null;
  /** Page Administration : permissions (pin, suspend, channels, log, roles, votes), associations dont je suis Zident. */
  admin_perms: string[];
  managed_associations: { key: string; label: string }[];
  /** Publications suspendues par un admin. */
  suspension: { until: string; reason: string } | null;
  /** Groupes LDAP qui ne sont pas des canaux (Com_int, zt_cercle…). */
  other_groups: string[];
  /** Épingler une information à l'accueil. */
  can_pin_info: boolean;
  /** Notifications reçues : toutes, seulement les épinglées, aucune. */
  notif_level: NotifLevel;
  /** Prévenu quand mon solde K'fet passe sous `low_balance` euros. */
  notif_balance: boolean;
  low_balance: string;
  is_admin: boolean;
  can_access_admin: boolean;
  /** Peut ouvrir le nouveau site Kfet (team Rézal pendant les tests). */
  can_caisse: boolean;
  hide_phone: boolean;
  niki_bucque: string;
  niki_fams: string;
  niki_proms: string;
  proms_choices: string[];
  kgibs: string;
  /** Identifiant Lise (école), « 2024-1234 », vide si non saisi. */
  lise_id: string;
  terms_accepted: boolean;
  /** Photo de profil (adresse), ou null. */
  avatar: string | null;
  /** Mes bool'ss, demandés ou validés. */
  boolss: MyBool[];
  /** Bool'ss que je dois valider (admin, Zident). */
  boolss_to_review: number;
};

/** Un bool'ss (« Trez » de l'Elec) ; `color` = couleur de la boquette pour la certification. */
export type Bool = { id: number; name: string; boquette: string; color: string };
export type MyBool = Bool & { state: "pending" | "accepted" | "refused"; review_note: string };
export type BoolRow = Bool & { state: MyBool["state"]; at: string; username: string; who: string; sub: string };

export type DirectoryEntry = {
  username: string;
  bucque: string;
  fams: string;
  proms: string;
  first_name: string;
  last_name: string;
  chambre: string;
  phone: string;
  name: string; // bucque, sinon prénom nom
};

export type NotifLevel = "all" | "pinned" | "none";

export type Author = {
  username: string;
  bucque: string;
  fams: string;
  first_name: string;
  last_name: string;
  name: string;
  /** Prénom Nom "Bucque Fams" */
  line: string;
  proms: string;
  avatar: string | null;
} | null;

/** À qui s'adresse une information : une prom's (« 225 ») ou une boquette (« cercle »).
 *  `mode` (dans /api/me seulement) : « propose » = la publication attendra une validation. */
export type Audience = { key: string; label: string; kind?: "proms" | "group"; mode?: "publish" | "propose" };

/** De quoi parle une publication : un sujet (« Soirée ») ou une association (clé `asso-<canal>`). */
export type Tag = { key: string; label: string; color: string };
export type TagList = { topics: Tag[]; associations: Tag[] };

// --- Boquettes ---
export type BoquetteHead = {
  key: string; label: string; color: string; tag: string; published: boolean; tagline: string; logo: string | null;
  role: "Zident" | "Membre" | null; can_manage: boolean;
};
export type BoquetteMember = {
  username: string; name: string; full_name: string; fams: string; proms: string; avatar: string | null; zident: boolean;
  title: string;
  /** Seulement pour qui gère la page. `listed` : dans l'annuaire, donc montré aux autres. */
  custom_title?: string; hidden?: boolean; listed?: boolean; level?: AdminLevel;
};
export type Boquette = BoquetteHead & {
  about: string; when: string; join: string; cover: string | null; group: string;
  members: BoquetteMember[]; me_hidden: boolean;
};

export type RightLevel = "propose" | "publish" | "review";
/** Droit sur un canal, pour les infos et l'agenda ; `by` = le rôle qui le donne. */
export type ChannelRight = { key: string; label: string; level: RightLevel | null; event_level: RightLevel | null; by: string };

// --- Page Administration (`GET /api/administration…`) ---
/** 0 rien, 1 proposer, 2 publier, 3 valider. */
export type AdminLevel = 0 | 1 | 2 | 3;
export type AdminPerson = { username: string; name: string; sub: string };
export type AdminRight = {
  target: "all" | "proms" | "zident" | "member" | "audience";
  /** Clé du canal, seulement pour une exception (« audience »). */
  audience: string | null;
  level: AdminLevel; event_level: AdminLevel;
};
export type AdminRole = {
  id: number; name: string; color: string; locked: boolean; active: boolean;
  groups: string[]; proms: string[]; kinapp_roles: string[]; users: (AdminPerson & { by: string })[];
  zidents: boolean; everyone: boolean; perms: string[]; rights: AdminRight[];
  /** null : tous les PG. */
  count: number | null;
};
export type AdminChannel = {
  key: string; label: string; kind: "proms" | "group"; value: string; active: boolean;
  /** Couleur de la certification des bool'ss. */
  color: string;
  zidents: AdminPerson[]; grants: (AdminPerson & { level: AdminLevel })[];
};
export type AdminOverview = {
  perms: string[]; admin: boolean; roles: AdminRole[]; channels: AdminChannel[];
  groups: { name: string; count: number }[]; proms_choices: string[];
};
export type AdminPg = AdminPerson & {
  has_account: boolean; admin: boolean; can_suspend: boolean; perms: string[]; rights: ChannelRight[];
  roles: { id: number; name: string; color: string; why: string }[];
  suspension: { until: string; reason: string; by: string } | null;
};
export type AssociationPage = {
  key: string; label: string; group: string; members: (AdminPerson & { zident: boolean; level: AdminLevel })[];
};
/** PG autorisé à utiliser la reconnaissance des visages (« Mes photos »). */
export type FaceStatus = "" | "pending" | "accepted" | "refused";
export type FaceAccess = AdminPerson & {
  by: string; at: string; status: FaceStatus;
  /** Photos à vérifier : seulement s'il y en a assez, et jamais les siennes (`own`). */
  photos: string[]; own: boolean;
};
/** Ses propres photos de référence et l'avancement de la recherche : `GET /api/photos/moi`. */
export type MyFace = {
  status: FaceStatus; min: number; max: number; keep_days: number; photos: { id: number; url: string }[];
  /** Validé sur un ancien texte d'accord : à redonner avant que la recherche démarre. */
  outdated: boolean;
  /** Seulement une fois validé. `left` : photos encore à lire ; `eta` : heure de fin estimée. */
  search: { total: number; left: number; alive: boolean; eta: string | null } | null;
};
/** Une page de photos où je suis : `GET /api/photos/moi/trouvees`. */
export type FoundPage = { total: number; next: number | null; photos: (PhotoItem & { album: { id: number; title: string } })[] };
/** `GET /api/administration/visages` : avancement, et albums publiés où l'on cherche (`on`). */
export type FaceSearch = {
  configured: boolean; alive: boolean; left: number; eta: string | null; people: number;
  albums: { id: number; title: string; date: string | null; count: number; on: boolean; left: number | null }[];
};
export type JournalPage = { items: { id: number; at: string; who: string; text: string }[]; next: number | null };

/** État d'une publication : une proposition attend la validation (Com int…). */
export type PubStatus = "published" | "pending" | "refused";

/** Champs communs aux infos et événements publiés dans Kinapp (validation). */
export type Reviewable = {
  status?: PubStatus;
  /** Motif d'un refus (seulement si refusée). */
  review_note?: string;
  /** Canaux qui attendent une validation (« Prom's 225 », « Tout le monde »). */
  pending_for?: string[];
  /** Je peux accepter ou refuser cette proposition. */
  can_review?: boolean;
  /** En attente : « Hibou, au nom de Elec » (bucque, sinon nom, et association du Zident). */
  requested_by?: string;
};

/** Une photo d'une info, déjà compressée (WebP) par le serveur. */
export type NewsPhoto = { id: number; url: string; width: number; height: number };

/** Un PDF joint à une info. */
export type NewsDocument = { id: number; name: string; size: number; url: string };

/** Une information (page Infos). `title` = objet, `body` = message. */
export type News = Reviewable & {
  id: number;
  title: string;
  body: string;
  /** Photos (10 max), dans l'ordre ; `image` = la première. */
  images: NewsPhoto[];
  image: string | null;
  documents: NewsDocument[];
  tags: Tag[];
  /** Épinglée à l'accueil en ce moment (jusqu'à `pinned_until`). */
  pinned: boolean;
  pinned_until: string | null;
  author: Author;
  created_at: string;
  updated_at: string;
  can_edit: boolean;
  /** Vide = tout le monde (ou l'auteur seul si `only_author`). Plusieurs prom's = bi-prom's. */
  audiences: Audience[];
  /** Publiée sans audience par un Zt sans droit « tout le monde » : visible par lui seul. */
  only_author: boolean;
  /** Bool'ss affiché à côté du nom de l'auteur (certification), ou null. */
  boolss: Bool | null;
  likes: number;
  liked: boolean;
};

export type EventItem = Reviewable & {
  /** Nombre pour un événement Kinapp, « lise-… » pour un cours de l'école. */
  id: number | string;
  /** « kinapp » (publié ici) ou « ecole » (cours lu sur Lise). */
  source: "kinapp" | "ecole" | string;
  title: string;
  description: string;
  location: string;
  start: string;
  end: string | null;
  author: Author;
  can_edit: boolean;
  /** Comme pour les infos (vide = tout le monde). Absent pour les cours de l'école. */
  audiences?: Audience[];
  only_author?: boolean;
  tags?: Tag[];
  /** Cours de l'école : type lisible (« CM », « TD »…) et famille pour la couleur. */
  kind?: string;
  kind_class?: "cm" | "ed" | "tp" | "exam" | "autre";
  /** Cours de l'école : texte libre de Lise (« Droit et SST »), vide le plus souvent. */
  details?: string;
};

/** Cours Lise du PG connecté pour une période (GET /api/edt). */
export type Edt = {
  available: boolean;
  reason: "no_id" | "not_configured" | "unreachable" | null;
  /** Lise ne répond pas : dernière copie connue (`updated_at`). */
  stale: boolean;
  updated_at: string | null;
  /** Le flux contient au moins un cours (sinon l'identifiant est sans doute faux). */
  has_courses: boolean;
  events: EventItem[];
};

export type Service = {
  id: number;
  name: string;
  subtitle: string;
  url: string;
  icon: string;
  restricted: boolean;
  shortcut: boolean;
  coming_soon: boolean;
};

export class ApiError extends Error {
  status: number;
  data: unknown;
  constructor(status: number, message: string, data: unknown) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

function csrfToken(): string {
  const m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

function errorMessage(data: unknown): string {
  if (data && typeof data === "object") {
    const d = data as Record<string, unknown>;
    if (typeof d.detail === "string") return d.detail;
    const first = Object.entries(d)[0];
    if (first) {
      const [field, val] = first;
      const msg = Array.isArray(val) ? val[0] : val;
      return field === "non_field_errors" ? String(msg) : `${field} : ${msg}`;
    }
  }
  return "Une erreur est survenue.";
}

export async function api<T>(path: string, options: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = options;
  const method = (rest.method ?? "GET").toUpperCase();
  const h = new Headers(headers);
  if (json !== undefined) h.set("Content-Type", "application/json");
  if (method !== "GET") h.set("X-CSRFToken", csrfToken());
  const res = await fetch(`/api/${path}`, {
    credentials: "same-origin",
    ...rest,
    method,
    headers: h,
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (res.status === 204) return undefined as T;
  const data = res.headers.get("content-type")?.includes("json") ? await res.json() : null;
  if (!res.ok) throw new ApiError(res.status, errorMessage(data), data);
  return data as T;
}

export const ensureCsrf = () => api<{ ok: boolean }>("auth/csrf");

export type KfetFiche = { id: number; bucque: string; fams: string; proms: string; name: string };

export type KfetMe =
  | { linked: false; pending: KfetFiche | null; can_validate: boolean }
  | {
      linked: true;
      can_validate: boolean;
      bucque: string;
      fams: string;
      proms: string;
      balance: string;
      /** Absentes avec `?light=1` (accueil : le solde seulement). */
      stats: {
        total_year: string;
        count_year: number;
        per_month: { month: string; amount: string }[];
        top_products: { name: string; quantity: number }[];
        pie_entities: PieSlice[];
        pie_products: PieSlice[];
        pie_categories: PieSlice[];
      };
      id: number;
      can_see_others: boolean;
    };

export type PieSlice = { label: string; amount: string };
export type KfetPersonalStats = Extract<KfetMe, { linked: true }>["stats"];

export type KfetPgPage = {
  id: number;
  bucque: string;
  fams: string;
  proms: string;
  name: string;
  balance: string | null;
  is_me: boolean;
  stats: KfetPersonalStats;
};

export type KfetItem = {
  kind: "conso" | "operation" | "recharge";
  id: string;
  date: number;
  label: string;
  entity: string;
  quantity: number;
  amount: string;
  for: string; // consommateur, s'il n'est pas le payeur
};

export type KfetClaim = {
  id: number;
  account: { username: string; name: string; display: string };
  fiche: KfetFiche | null;
  already_linked_to: string[];
  asked_at: string;
};

export type KfetStats = {
  days: number;
  total: string;
  count: number;
  per_day: { day: string; amount: string }[];
  top_products: { name: string; entity: string; quantity: number }[];
  per_entity: { entity: string; amount: string }[];
  per_hour: { hour: number; count: number }[];
  computed_at: string;
};

export type KfetPg = { id: number; bucque: string; fams: string; proms: string; name: string; balance: string | null };

export type CvisProduct = {
  id: number;
  name: string;
  category: string;
  price: string | null;
  stock: number | null;
  active: boolean;
  sold_30d: number;
  last_sale: string | null;
};
export type CvisCatalog = {
  products: CvisProduct[];
  has_price: boolean;
  has_stock: boolean;
  active_rule: "deleted" | "sales";
  active_days: number;
};

export type Machine = {
  id: string;
  name: string;
  kind: "washer" | "dryer";
  /** « unknown » : le site ne sait pas (sèche-linge) ou texte non reconnu. */
  state: "available" | "running" | "unknown";
  /** Heure de fin annoncée, « HH:MM » (Paris), approximative. */
  end: string | null;
  end_passed: boolean | null;
};
export type MachinesStatus = {
  available: boolean;
  reason: "not_configured" | "unreachable" | null;
  machines: Machine[];
  checked_at: string;
};

export type RechargeAccount = { id: number; bucque: string; fams: string; proms: string; name: string };

export type RechargeItem = {
  id: string;
  /** created : demande créée ; redirected : envoyé chez HelloAsso ; credited : crédit vu dans la Kfet. */
  status: "created" | "redirected" | "failed" | "credited";
  amount: string;
  label: string;
  kfet_user_id: number;
  created_at: string;
  credited_at: string | null;
  balance?: string | null;
};

export type RechargeConfig = {
  enabled: boolean;
  min: string;
  max: string;
  presets: string[];
  fallback_url: string;
  me: (RechargeAccount & { balance: string }) | null;
  payer: { firstName?: string; lastName?: string; email?: string; address?: string; zipCode?: string; city?: string; country?: string };
  recent: RechargeItem[];
};

export type PhotoAlbum = {
  id: number; title: string; date: string | null; count: number; cover: string | null;
  /** Dossier Kinapp où l'album est rangé (null = à la racine). */
  folder: number | null;
  /** Prom's qui le voient (gestionnaires seulement ; vide = tout le monde). */
  proms?: string[];
};
/** Dossier montré à ce PG (il contient au moins un album qu'il peut voir). */
export type PhotoFolder = { id: number; title: string; parent: number | null; albums: number };
export type PhotoAlbums = {
  available: boolean; albums: PhotoAlbum[]; folders: PhotoFolder[]; originals: boolean;
  /** Phot'ss ou admin : bouton « Gérer ». */
  can_manage: boolean;
  /** PG autorisé à utiliser « Mes photos ». */
  faces: boolean;
};
export type PhotoItem = { id: number; w: number; h: number; name: string; taken_at: string | null; thumb: string; large: string };
export type PhotoAlbumPage = {
  album: { id: number; title: string; date: string | null; folder: number | null };
  total: number;
  photos: PhotoItem[];
  next: number | null;
};

/** Gestion de l'onglet Photos (phot'ss, admins) : `GET /api/photos/gestion`. */
export type ManageFolder = { id: number; title: string; parent: number | null; order: number };
export type ManageAlbum = {
  id: number; title: string; path: string; date: string | null; visible: boolean; folder: number | null;
  proms: string[]; count: number; total: number | null; hidden: number; missing: boolean; error: string;
  cover: string | null; cover_id: number | null;
};
export type PhotosOverview = {
  folders: ManageFolder[]; albums: ManageAlbum[]; removals: number; last_run: string | null;
  refresh_requested: boolean; nas: boolean; proms_choices: string[];
};
export type ManagePhoto = PhotoItem & { hidden: boolean; removal: boolean };
export type ManageAlbumPage = { album: ManageAlbum; total: number; photos: ManagePhoto[]; next: number | null; waiting: number };
export type RemovalItem = {
  id: number; photo: number; thumb: string | null; album: string; album_id: number; reason: string;
  status: "pending" | "accepted" | "refused"; created_at: string; handled_at: string | null;
};

/** Arbre de la fam's du PG connecté (`GET /api/fams/arbre`). */
export type FamsNode = {
  id: number;
  proms: number;
  fams: string;
  bucque: string;
  first_name: string;
  last_name: string;
  /** Vide : numéro inconnu ou masqué par la personne. */
  phone: string;
  me: boolean;
  /** Ne fait que microter la fam's (pas de la fam's) : dessiné petit et transparent. */
  micro: boolean;
  /** Ajouté dans Kinapp (archi) : peut être retiré par la fam's. */
  added?: boolean;
};
export type FamsEdge = { from: number; to: number; micro: boolean };
export type FamsTree = {
  available: boolean;
  reason?: "no_fams" | "not_imported";
  fams?: string;
  proms?: number;
  nodes: FamsNode[];
  edges: FamsEdge[];
};

// --- Drive (dossiers d'équipe du NAS, avec le compte du PG) ---
export type DriveStatus = {
  available: boolean;
  connected?: boolean;
  account?: string | null;
  expires?: string | null;
  office?: boolean;
  upload_max_mb?: number;
  blocked?: boolean;
};
export type DriveItem = { name: string; path: string; dir: boolean; size: number; mtime: number; writable?: boolean };
export type DriveListing = { path: string; name: string; writable: boolean; items: DriveItem[]; next: number | null };
export type OfficeOpen = { config: Record<string, unknown>; api_js: string; can_edit: boolean; readonly_reason: string | null };

/** Envoi d'un fichier au Drive avec suivi de progression (fetch ne la donne pas). */
export function driveUpload(folder: string, file: File, onProgress: (ratio: number) => void): Promise<DriveItem> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/drive/upload");
    xhr.withCredentials = true;
    xhr.setRequestHeader("X-CSRFToken", csrfToken());
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onload = () => {
      let data: unknown = null;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        /* réponse non JSON (proxy) */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve((data as { item: DriveItem }).item);
      else if (xhr.status === 413) reject(new ApiError(413, "Fichier trop lourd pour l'envoi.", data));
      else reject(new ApiError(xhr.status, errorMessage(data), data));
    };
    xhr.onerror = () => reject(new ApiError(0, "Envoi interrompu (connexion ?).", null));
    const form = new FormData();
    form.append("path", folder);
    form.append("file", file, file.name);
    xhr.send(form);
  });
}

// --- Notes et absences (Lise, avec le compte du PG) ---
export type LiseNote = {
  date: string; code: string; title: string;
  /** Texte de Lise (« 14,50 »), vide si pas de note ; `value` = le nombre. */
  note: string; value: number | null;
  absence: string; comment: string; teachers: string;
  /** « S7 », tiré du code ; vide si le code n'en dit rien. */
  semester: string;
  /** Code de l'UE lu dans `code` (« MDSA »), et son nom s'il est connu de /admin. */
  ue: string; ue_name: string;
};
export type LiseAbsence = {
  date: string; reason: string; duration: string; minutes: number; time: string;
  course: string; teachers: string; subject: string; excused: boolean;
  /** Clé de son UE dans `ues`, et son code (« RESA », vide si non reconnue). */
  ue: string; ue_code: string;
};
/** Absences d'une UE, en minutes. `total`, `percent` : null si le nombre d'heures est inconnu.
 *  `left` : reste avant la limite (négatif = dépassée), null si on n'est pas sûr du compte. */
export type LiseUe = {
  key: string; code: string; name: string; semester: string; total: number | null;
  minutes: number; minutes_unexcused: number; percent: number | null; left: number | null;
};
/** `complete` = false : le tableau de Lise a plus de lignes que ce qu'on a pu lire. */
type LisePage = { updated_at: string; complete: boolean; skipped: number };
export type LiseNotes = LisePage & { items: LiseNote[] };
export type LiseAbsences = LisePage & { items: LiseAbsence[]; minutes: number; minutes_unexcused: number; ues: LiseUe[]; limit_percent: number };
/** Moyennes : notes de Lise reliées par vote aux lignes de l'Excel des coefficients. */
export type AvgNote = {
  key: string; title: string; date: string; note: string; ue: string;
  /** Ligne de l'Excel (null avec `voted` = pas dans l'Excel) : le choix de tous si `settled`, sinon le mien. */
  evaluation: number | null; voted: boolean; settled: boolean; votes: number;
};
export type AvgEvaluation = { id: number; name: string; coef: number; value: number | null; provisional: boolean };
export type AvgUe = {
  code: string; name: string; group: string; coef: number; average: number | null;
  /** Part de l'UE déjà notée, en %. */
  covered: number; provisional: boolean; evaluations: AvgEvaluation[];
};
export type AvgSemester = {
  semester: string; sheet: string; notes: AvgNote[]; ues: AvgUe[]; groups: { name: string; average: number | null }[];
};
export type Averages = { sheets: string[]; votes_needed: number; semesters: AvgSemester[] };
export type LiseState<P> = {
  connected: boolean; remembered: boolean; lise_id: string; needs_login?: boolean; page: P | null; stale: boolean;
};
