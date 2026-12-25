"use strict";
/* Caisse légère (/comptoir/) : une page sans framework pour les postes fixes de la K'fet, au
   clavier seul, sur Raspberry Pi 2. Même API que /caisse (backend/caisse), donc mêmes droits,
   degrés et adresses de caisse : tout ce qui est vérifié ici l'est de nouveau par le serveur.

   PG et produits sont gardés en mémoire. Valider met la vente dans une file, rend la main tout
   de suite, et la file part vers le serveur, une vente à la fois. Chaque vente a une clé unique :
   la renvoyer après une coupure ne débite pas deux fois. Voir docs/caisse.md, « Caisse légère ». */
(function () {
  const REFRESH = 60000; // relecture des PG et des produits
  const RETRY = 5000; // nouvel essai quand le réseau manque, et cours pendant une Bourse
  const TIMEOUT = 15000;
  const IDLE = 60 * 60000; // déconnexion après une heure sans toucher au clavier
  const MAX_QTY = 999;
  const PLACE = "kinapp-caisse-lieu"; // le même réglage que /caisse
  const SALE = "comptoir-vente-"; // une entrée par vente pas encore confirmée

  const $ = (id) => document.getElementById(id);
  const text = (id, value) => { const e = $(id); if (e.textContent !== value) e.textContent = value; };
  const input = $("q");

  let session = null;
  let place = null;
  let pgs = [];
  let products = []; // vendables avec le degré du caissier
  let tooHigh = []; // au-dessus de son degré : on le dit au lieu de « rien trouvé »
  let who = null; // PG choisi
  let cart = []; // [{product, qty, cents, free}]
  let asking = null; // {product, qty} : article à prix libre, on attend le prix
  let options = [];
  let sel = 0; // ligne choisie dans la liste, ou dans le panier si la saisie est vide
  let sales = []; // ventes de ce poste, la plus récente d'abord ; state = wait | done | refused
  let box = null; // fenêtre ouverte : {list, sel, enter, drop, close}
  let online = true;
  let sending = false;
  let loading = false;
  let done = 0; // nombre de réponses à des ventes : une liste de PG demandée avant est périmée
  let loadedAt = 0;
  let touchedAt = Date.now();

  // --- Outils ------------------------------------------------------------------------

  // Tout est calculé en centimes entiers.
  const cents = (value) => Math.round(Number(value) * 100);
  const decimal = (c) => (c / 100).toFixed(2);
  const eur = (c) => (c < 0 ? "−" : "") + (Math.abs(c) / 100).toFixed(2).replace(".", ",") + " €";
  /** Sans accents ni majuscules ; tirets et apostrophes comptent comme des espaces. */
  const norm = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[-'’]/g, " ").replace(/\s+/g, " ").trim();
  const newKey = () => (crypto.randomUUID ? crypto.randomUUID()
    : "10000000-1000-4000-8000-100000000000".replace(/[018]/g, (c) =>
      (c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (c / 4)))).toString(16)));
  const plural = (n, word) => n + " " + word + (n > 1 ? "s" : "");
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* la vente reste en mémoire */ } },
    del(k) { try { localStorage.removeItem(k); } catch (e) { /* rien */ } },
  };

  /** Rend toujours {status, data} ; status 0 = pas de réseau, réponse coupée ou délai dépassé. */
  async function api(path, body) {
    const o = { credentials: "same-origin", cache: "no-store", headers: { Accept: "application/json" } };
    if (body) {
      const m = /(?:^|; )csrftoken=([^;]+)/.exec(document.cookie);
      o.method = "POST";
      o.headers["Content-Type"] = "application/json";
      o.headers["X-CSRFToken"] = m ? decodeURIComponent(m[1]) : "";
      o.body = JSON.stringify(body);
    }
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), TIMEOUT);
    o.signal = ctl.signal;
    let r;
    try {
      const res = await fetch("/api/" + path, o);
      const json = /json/.test(res.headers.get("content-type") || "");
      r = { status: res.status, data: json ? await res.json() : null };
    } catch (e) {
      r = { status: 0, data: null };
    }
    clearTimeout(timer);
    online = r.status !== 0 && !(r.status >= 502 && r.status <= 504);
    if (session) drawNet();
    return r;
  }
  const detail = (r) => (r.data && r.data.detail) || (r.status ? "Le serveur a répondu une erreur (" + r.status + ")." : "Pas de réseau.");
  /** Refus de la caisse (règle métier), à ne pas confondre avec une session finie. */
  const refused = (r) => r.status === 400 || (r.status === 403 && !!r.data && r.data.code === "forbidden");
  const loggedOut = (r) => r.status === 401 || (r.status === 403 && !refused(r));

  /** Remplit une liste en réutilisant ses lignes. row(x) = [repère, nom, détail, montant, classe]. */
  function rows(id, list, row, pick) {
    const ul = $(id);
    while (ul.children.length < list.length) {
      const li = document.createElement("li");
      ["i", "b", "small", "em"].forEach((t) => li.appendChild(document.createElement(t)));
      const n = ul.children.length;
      if (pick) li.addEventListener("click", () => pick(n));
      ul.appendChild(li);
    }
    for (let n = 0; n < ul.children.length; n++) {
      const li = ul.children[n];
      const cells = n < list.length ? row(list[n], n) : null;
      const sign = cells ? cells.join("\u0000") : "";
      if (li._sign === sign) continue; // rien à redessiner
      li._sign = sign;
      li.hidden = !cells;
      if (!cells) continue;
      for (let c = 0; c < 4; c++) li.children[c].textContent = cells[c];
      li.className = cells[4];
    }
  }

  /** Tous les mots tapés doivent y être. D'abord le code ou le nom exact, puis ce qui commence
      par la saisie, puis le début d'un mot, puis le reste. */
  function find(list, q) {
    const query = norm(q);
    if (!query) return [];
    const words = query.split(" ");
    const ranks = [[], [], [], []];
    for (const x of list) {
      if (!words.every((w) => x.text.includes(w))) continue;
      ranks[x.exact.includes(query) ? 0 : x.starts.some((s) => s.startsWith(query)) ? 1 : (" " + x.text).includes(" " + query) ? 2 : 3].push(x);
    }
    return ranks[0].concat(ranks[1], ranks[2], ranks[3]).slice(0, 8);
  }

  /** « b1 », « 3*b1 », « 3 b1 », « 3x pinte », « b1*3 » -> {qty, rest, found}. */
  function parse(q) {
    q = q.trim();
    const whole = find(products, q);
    if (!whole.length || !whole[0].exact.includes(norm(q))) {
      let m = /^(\d{1,3})(?:\s*[x*×]\s*|\s+)(.*)$/i.exec(q);
      if (m) {
        const found = find(products, m[2]);
        if (found.length || (/^\d+\s*[*×]/.test(q))) return { qty: Number(m[1]), rest: m[2], found };
      }
      m = /^(.+?)\s*[*×]\s*(\d{1,3})$/.exec(q);
      if (m) return { qty: Number(m[2]), rest: m[1], found: find(products, m[1]) };
    }
    return { qty: 1, rest: q, found: whole };
  }

  // --- Données -----------------------------------------------------------------------

  function readPg(p) {
    const name = p.name;
    return {
      id: p.id, name, cents: cents(p.balance), debitable: p.debitable, fams: p.fams, proms: p.proms, full: p.full_name,
      sub: [p.fams, p.proms, p.bucque ? p.full_name : ""].filter(Boolean).join(" · "),
      text: norm([p.bucque, p.fams, p.proms, p.full_name].join(" ")), exact: [norm(name)], starts: [norm(name), norm(p.full_name)],
    };
  }

  function readProduct(p) {
    const price = p.quote || p.price;
    return {
      id: p.id, name: p.name, code: p.code, level: p.level, stock: p.stock, low: p.low_stock, bourse: !!p.quote,
      cents: price === null ? null : cents(price),
      text: norm(p.code + " " + p.name), exact: p.code ? [norm(p.code), norm(p.name)] : [norm(p.name)], starts: [norm(p.code), norm(p.name)],
    };
  }

  function updatePg(account) {
    const pg = readPg(account);
    const n = pgs.findIndex((p) => p.id === pg.id);
    if (n >= 0) pgs[n] = pg;
    if (who && who.id === pg.id) who = pg;
  }

  const waiting = () => sales.filter((s) => s.state === "wait");
  const mine = () => waiting().filter((s) => s.by === session.username);
  const troubles = () => sales.filter((s) => s.state === "refused" || (s.state === "wait" && s.by !== session.username));
  /** Solde moins ce qui attend encore d'être envoyé. */
  const balance = (pg) => waiting().reduce((b, s) => (s.account === pg.id ? b - s.total : b), pg.cents);

  /** Relit PG et produits, sans gêner la saisie. Rend la réponse en échec, ou null. */
  async function refresh() {
    if (loading) return null;
    loading = true;
    const before = done;
    const at = place;
    const r = await Promise.all([api("caisse/produits?entity=" + at.id), api("caisse/pg")]);
    loading = false;
    const bad = r.find((x) => x.status !== 200 || !x.data);
    if (at !== place) return bad || null;
    if (bad) {
      if (loggedOut(bad)) boot();
      return bad;
    }
    const all = r[0].data.products.map(readProduct);
    products = all.filter((p) => p.level <= place.level);
    tooHigh = all.filter((p) => p.level > place.level);
    // Le total affiché est toujours celui qui sera débité : les prix relus remplacent ceux du panier.
    for (const l of cart) {
      const p = products.find((x) => x.id === l.product.id);
      if (!p) continue;
      l.product = p;
      if (!l.free && p.cents !== null) l.cents = p.cents;
    }
    // Une vente est passée pendant la lecture : ces soldes peuvent dater d'avant, on relira.
    if (before === done && !sending) {
      pgs = r[1].data.map(readPg);
      if (who) {
        who = pgs.find((p) => p.id === who.id) || null;
        if (!who) reset(); // archivé entre-temps
      }
      loadedAt = Date.now();
      if ($("say").className === "load") say("");
    }
    draw();
    return null;
  }

  /** Solde du moment et note de la fiche (« ne plus servir »…) quand on choisit quelqu'un. */
  async function loadWho() {
    const pg = who;
    const before = done;
    const r = await api("caisse/pg/" + pg.id);
    if (r.status !== 200 || !r.data || !who || who.id !== pg.id) return;
    if (before === done && !sending) updatePg(r.data);
    text("note", r.data.note || "");
    draw();
  }

  // --- File des ventes ---------------------------------------------------------------

  const keep = (s) => store.set(SALE + s.key, JSON.stringify(s));

  function restore() {
    const known = new Set(sales.map((s) => s.key));
    try {
      for (let n = 0; n < localStorage.length; n++) {
        const k = localStorage.key(n);
        if (!k.startsWith(SALE)) continue;
        const s = JSON.parse(localStorage.getItem(k));
        if (s && s.key && Array.isArray(s.items) && !known.has(s.key)) sales.push(s);
      }
    } catch (e) { /* stockage illisible : on repart sans */ }
    sales.sort((a, b) => b.at - a.at);
  }

  /** Envoie la file, une vente à la fois, dans l'ordre. */
  async function flush() {
    if (sending || !session) return;
    sending = true;
    const before = done;
    try {
      let s;
      while (session && (s = mine().filter((x) => !(x.later > Date.now())).pop())) {
        s.sent = true; // à partir d'ici elle a pu passer, même sans réponse
        keep(s);
        const r = await api("caisse/debucquer", {
          key: s.key, account: s.account, entity: s.entity,
          items: s.items.map((i) => ({ product: i.product, quantity: i.quantity, price: decimal(i.cents) })),
        });
        if (r.status === 201 && r.data && r.data.ticket) {
          done++;
          s.state = "done";
          s.after = cents(r.data.account.balance);
          store.del(SALE + s.key);
          updatePg(r.data.account);
          if (said === s.key) say(s.name + " : " + eur(s.total) + " débucqués. Nouveau solde : " + eur(s.after), "ok", s.key);
        } else if (refused(r)) {
          done++;
          s.state = "refused";
          s.sent = false; // le serveur a répondu non : rien n'est enregistré, on peut la corriger
          s.why = detail(r);
          keep(s);
          say("PAS DÉBITÉ, " + s.name + ", " + eur(s.total) + " : " + s.why + " F4 pour régler.", "bad");
          if (r.data && (r.data.code === "price" || r.data.code === "product")) loadedAt = 0;
        } else if (loggedOut(r)) {
          s.later = Date.now() + 10000;
          boot();
          break;
        } else if (!online) {
          if (said === s.key) sayPending(s);
          break; // la minuterie du bas réessaiera
        } else {
          s.later = Date.now() + 30000; // erreur du serveur sur celle-ci : les autres passent
        }
        draw();
      }
    } finally {
      sending = false;
    }
    if (before !== done && products.some((p) => p.bourse)) refresh(); // chaque vente fait bouger les cours
    draw();
  }

  function validate() {
    const total = cartTotal();
    if (!who.debitable) return say(who.name + " n'est pas débucquable.", "bad");
    if (cart.length > 50) return say("50 articles différents au plus.", "bad");
    if (total > session.max_amount * 100) return say("Panier trop gros (" + session.max_amount + " € au plus).", "bad");
    const has = balance(who);
    if (total > 0 && has < total && !place.perms.includes("negative") && !(session.allow_dip && has > 0)) {
      loadWho(); // quelqu'un vient peut-être de recharger ailleurs
      return say("Pas assez : " + who.name + " a " + eur(has) + ", il faut " + eur(total) + ".", "bad");
    }
    const s = {
      key: newKey(), at: Date.now(), state: "wait", by: session.username, byName: session.operator, entity: place.id, place: place.name,
      account: who.id, name: who.name, total,
      items: cart.map((l) => ({ product: l.product.id, name: l.product.name, quantity: l.qty, cents: l.cents, free: l.free })),
    };
    sales.unshift(s);
    keep(s);
    // Les ventes terminées ne servent qu'à l'affichage et à F8.
    const old = sales.filter((x) => x.state === "done").slice(30);
    if (old.length) sales = sales.filter((x) => !old.includes(x));
    reset();
    sayPending(s);
    draw();
    flush();
  }

  const sayPending = (s) => say(s.name + " : " + content(s) + ", " + eur(s.total)
    + (online ? ", envoi…" : ". Pas de réseau : gardée ici, envoyée dès que possible."), "", s.key);
  const content = (s) => s.items.map((i) => (i.quantity > 1 ? i.quantity + " × " : "") + i.name).join(", ");

  // --- Affichage ---------------------------------------------------------------------

  const screen = (name) => { document.body.className = name; };

  let said = null; // vente dont parle le message affiché
  function say(message, kind, key) {
    said = key || null;
    text("say", message || "");
    $("say").className = kind || "";
  }

  const cartTotal = () => cart.reduce((t, l) => t + l.cents * l.qty, 0);

  function drawNet() {
    const n = waiting().length;
    text("net", (online ? "En ligne" : "Hors ligne") + (n ? " · " + plural(n, "vente") + " en attente" : ""));
    $("net").className = online ? "" : "off";
    const t = troubles().length;
    text("todo", t ? "F4 : " + plural(t, "vente") + " à régler" : "");
  }

  const SALE_TEXT = { wait: "en attente", done: "débité", refused: "PAS DÉBITÉ" };
  const clock = (at) => { const d = new Date(at); return d.getHours() + "h" + String(d.getMinutes()).padStart(2, "0"); };

  function draw() {
    if (!session || !place) return;
    drawNet();
    const typed = input.value.trim();
    if (who) {
      const b = balance(who);
      text("who-name", who.name);
      text("who-sub", who.debitable ? who.sub : "Pas débucquable. " + who.sub);
      text("who-balance", eur(b));
      $("who-balance").className = b < 0 ? "neg" : "";
    } else {
      text("who-name", "Qui débucquer ?");
      text("who-sub", "");
      text("who-balance", "");
      text("note", "");
    }
    const p = who && !asking ? parse(typed) : null;
    options = asking ? [] : who ? p.found : find(pgs, typed);
    const inList = typed !== "";
    sel = Math.max(0, Math.min(sel, (inList ? options.length : cart.length) - 1));
    text("ask", asking ? "Prix de " + asking.product.name + " (€), puis Entrée"
      : who ? (cart.length && !inList ? "Autre article, ou Entrée pour débucquer" : "Code ou article, par exemple 3*code, puis Entrée")
        : "Bucque, fam's ou nom, puis Entrée");
    rows("options", options, (x, n) => (who
      ? [p.qty !== 1 ? p.qty + " ×" : "", x.name, [x.code, x.stock === null ? "" : x.stock === 0 ? "rupture" : x.stock <= x.low ? "plus que " + x.stock : ""].filter(Boolean).join(" · "),
        x.cents === null ? "prix libre" : eur(x.cents * p.qty), n === sel ? "on" : ""]
      : ["", x.name, x.sub, eur(balance(x)), n === sel ? "on" : ""]), pickOption);
    rows("cart", cart, (l, n) => [l.qty + " ×", l.product.name, eur(l.cents) + " l'un", eur(l.cents * l.qty), !inList && !asking && n === sel ? "on" : ""],
      (n) => { sel = n; input.value = ""; draw(); });
    $("cart").className = cart.length ? "rows" : "rows none";
    $("total").className = cart.length ? "show" : "";
    if (cart.length) {
      const t = cartTotal();
      text("total-label", "Solde après : " + eur(balance(who) - t));
      text("total-sum", eur(t));
    }
    rows("recent", sales.slice(0, 11), (s) => ["", s.name, clock(s.at) + ", " + content(s) + " · " + (s.off ? "annulée" : SALE_TEXT[s.state]), eur(s.total), s.state + (s.off ? " off" : "")]);
  }

  // --- Saisie ------------------------------------------------------------------------

  /** Retour à « Qui débucquer ? ». */
  function reset() {
    who = null;
    cart = [];
    asking = null;
    input.value = "";
    sel = 0;
  }

  function addToCart(product, qty, price, free) {
    const same = cart.find((l) => l.product.id === product.id && l.cents === price);
    if (same) same.qty = Math.min(MAX_QTY, same.qty + qty);
    else cart.push({ product, qty, cents: price, free });
    asking = null;
    input.value = "";
    sel = same ? cart.indexOf(same) : cart.length - 1;
  }

  function pickOption(n) {
    const x = options[n];
    if (!x) return;
    say("");
    if (!who) {
      who = x;
      input.value = "";
      loadWho();
    } else {
      const qty = parse(input.value).qty;
      if (!(qty >= 1 && qty <= MAX_QTY)) return say("Quantité entre 1 et " + MAX_QTY + ".", "bad");
      if (x.cents === null) {
        asking = { product: x, qty };
        input.value = "";
      } else addToCart(x, qty, x.cents, false);
    }
    if (!cart.length) sel = 0;
    draw();
  }

  function enter() {
    const typed = input.value.trim();
    if (asking) {
      const t = typed.replace(/[\s€]/g, "").replace(",", ".");
      if (!/^\d{1,5}(\.\d{1,2})?$/.test(t) || Number(t) <= 0) return say("Tape un prix, par exemple 2,50.", "bad");
      say("");
      addToCart(asking.product, asking.qty, cents(t), true);
      return draw();
    }
    if (!typed) {
      if (who && cart.length) validate();
      return undefined;
    }
    if (options.length) return pickOption(sel);
    if (!pgs.length) return say("Chargement des PG et des articles…", "load");
    if (!who) return say("Personne ne correspond à « " + typed + " ».", "bad");
    const p = parse(typed);
    if (!p.rest) return say("Tape le code après la quantité.", "bad");
    const high = find(tooHigh, p.rest)[0];
    return say(high ? high.name + " : il faut le degré " + high.level + " pour le vendre." : "Aucun article ne correspond à « " + p.rest + " ».", "bad");
  }

  function escape() {
    say("");
    if (asking) { asking = null; input.value = ""; }
    else if (input.value) { input.value = ""; sel = cart.length - 1; }
    else if (cart.length) { cart = []; }
    else reset();
    draw();
  }

  /** + et − : quantité de l'article tapé, sinon de la ligne choisie du panier. */
  function bump(step) {
    const typed = input.value.trim();
    if (typed) {
      const p = parse(typed);
      if (!p.found.length) return;
      const qty = Math.max(1, Math.min(MAX_QTY, p.qty + step));
      input.value = qty > 1 ? qty + "*" + p.rest : p.rest;
    } else if (cart[sel]) {
      const l = cart[sel];
      l.qty = Math.min(MAX_QTY, l.qty + step);
      if (l.qty < 1) cart.splice(sel, 1);
    }
  }

  input.addEventListener("input", () => {
    if (box) { input.value = ""; return; }
    const v = input.value;
    const last = v.slice(-1);
    if (who && !asking && /[-+=−]/.test(last)) {
      // Sauf si ce signe continue un code existant (« B-1 »).
      const code = v.replace(/^\s*\d{1,3}\s*[*×]\s*/, "").trim().toUpperCase();
      if (code.length < 2 || !products.some((p) => p.code.toUpperCase().startsWith(code))) {
        input.value = v.slice(0, -1);
        bump(last === "+" || last === "=" ? 1 : -1);
        draw();
        return;
      }
    }
    sel = v.trim() ? 0 : cart.length - 1;
    draw();
  });

  // --- Fenêtres (F4, F8, confirmations) ----------------------------------------------

  function open(b) {
    box = Object.assign({ list: [], sel: 0 }, b);
    text("box-say", "");
    drawBox();
    $("box").className = "show";
  }
  function close() {
    box = null;
    $("box").className = "";
    draw();
    focus();
  }
  function drawBox() {
    text("box-title", box.title);
    text("box-text", box.text || "");
    text("box-yes", box.yes || "");
    text("box-drop", box.dropLabel || "");
    text("box-no", box.no || "Échap : fermer");
    rows("box-list", box.list, (s, n) => ["", s.name, clock(s.at) + ", " + s.place + ", par " + s.byName + " : " + content(s) + ". " + (s.why || "Jamais envoyée : " + s.byName + " s'est déconnecté."),
      eur(s.total), s.state + (n === box.sel ? " on" : "")], (n) => { box.sel = n; drawBox(); });
  }

  /** F4 : ventes refusées par le serveur, et ventes laissées par un autre caissier. */
  function openTroubles() {
    const list = troubles();
    if (!list.length) return;
    // Rien n'a été enregistré pour une vente refusée : elle repart au prix du jour.
    for (const s of list) {
      if (s.state !== "refused" || s.entity !== place.id) continue;
      for (const i of s.items) {
        const p = products.find((x) => x.id === i.product);
        if (p && !i.free && p.cents !== null) i.cents = p.cents;
      }
      s.total = s.items.reduce((t, i) => t + i.cents * i.quantity, 0);
    }
    open({
      title: "Ventes à régler", list,
      text: "Ces ventes ne sont pas débitées. Renvoyer la vente la passe à ton nom, au prix affiché.",
      yes: "Entrée : renvoyer", dropLabel: "Suppr : abandonner",
      enter() {
        const s = box.list[box.sel];
        s.state = "wait";
        s.by = session.username;
        s.byName = session.operator;
        s.later = 0;
        s.why = "";
        keep(s);
        close();
        say(s.name + " : " + eur(s.total) + ", envoi…", "", s.key);
        draw();
        flush();
      },
      drop() {
        const s = box.list[box.sel];
        if (s.sent) return text("box-say", "Elle est peut-être déjà passée : renvoie-la, elle ne sera pas débitée deux fois.");
        return open({
          title: "Abandonner cette vente ?", text: s.name + " ne sera pas débité de " + eur(s.total) + " (" + content(s) + ").",
          yes: "Entrée : abandonner", no: "Échap : garder",
          enter() {
            sales = sales.filter((x) => x !== s);
            store.del(SALE + s.key);
            close();
            say("Vente abandonnée.");
          },
        });
      },
    });
  }

  /** F8 : annule la dernière vente faite ici. Une vente jamais envoyée est juste retirée. */
  function openCancel() {
    const s = sales.find((x) => !x.off && x.state !== "refused" && x.by === session.username);
    if (!s) return say("Aucune vente à annuler ici.");
    if (s.state === "wait" && s.sent) return say("Cette vente est en cours d'envoi. Réessaie quand elle est débitée.", "bad");
    return open({
      title: "Annuler cette vente ?", text: s.name + " : " + content(s) + ", " + eur(s.total) + ", à " + clock(s.at) + ".",
      yes: "Entrée : annuler la vente", no: "Échap : la garder",
      async enter() {
        if (box.busy) return;
        if (s.state === "wait") {
          if (s.sent) { close(); say("La vente vient de partir. Refais F8 pour l'annuler.", "bad"); return; }
          sales = sales.filter((x) => x !== s);
          store.del(SALE + s.key);
          close();
          say("Vente retirée, " + s.name + " n'est pas débité.");
          return;
        }
        box.busy = true;
        text("box-say", "Annulation…");
        const r = await api("caisse/operations/" + s.key + "/annuler", {});
        if (r.status === 201 && r.data && r.data.account) {
          done++;
          s.off = true;
          updatePg(r.data.account);
          close();
          say("Annulé. " + s.name + " : " + eur(cents(r.data.account.balance)), "ok");
        } else if (box) {
          box.busy = false;
          text("box-say", detail(r));
          if (loggedOut(r)) { close(); boot(); }
        }
      },
    });
  }

  // --- Connexion et lieu -------------------------------------------------------------

  function showLogin(message) {
    session = null;
    place = null;
    box = null;
    $("box").className = "";
    screen("login");
    const n = waiting().length;
    text("login-info", n ? plural(n, "vente") + " attend" + (n > 1 ? "ent" : "") + " d'être envoyée" + (n > 1 ? "s" : "") + " : reconnecte-toi." : "Connecte-toi avec ton compte niki.");
    text("login-error", message || "");
    $("pass").value = "";
    focus();
  }

  let booting = false;
  async function boot() {
    if (booting) return;
    booting = true;
    const r = await api("caisse/session");
    booting = false;
    if (r.status === 200 && r.data) {
      if (!document.cookie.includes("csrftoken=")) await api("auth/csrf");
      session = r.data;
      touchedAt = Date.now();
      choosePlace();
    } else if (loggedOut(r)) {
      // Connecté mais pas admis (« not_allowed », « terms ») : on dit pourquoi et on libère le poste.
      const why = r.data && r.data.code ? r.data.detail : "";
      if (why) await api("auth/logout", {});
      showLogin(why);
    } else {
      if (!session) { screen("login"); text("login-info", "Pas de réseau. Nouvel essai dans quelques secondes…"); }
      setTimeout(boot, RETRY);
    }
  }

  $("login").addEventListener("submit", async (e) => {
    e.preventDefault();
    const username = $("user").value.trim();
    const password = $("pass").value;
    if (!username) return $("user").focus();
    if (!password) return $("pass").focus();
    if ($("login-go").disabled) return undefined;
    $("login-go").disabled = true;
    text("login-error", "Connexion…");
    await api("auth/csrf");
    const r = await api("auth/login", { username, password, poste: true });
    $("login-go").disabled = false;
    $("pass").value = "";
    if (r.status !== 200) {
      text("login-error", detail(r));
      return $("pass").focus();
    }
    text("login-error", "");
    $("user").value = "";
    return boot();
  });

  async function logout() {
    const n = mine().length;
    if (n) return say(plural(n, "vente") + " pas encore envoyée" + (n > 1 ? "s" : "") + " : attends le retour du réseau.", "bad");
    const r = await api("auth/logout", {});
    // Recharger vide la mémoire et prend la dernière version de la page.
    if (r.status === 200 || loggedOut(r)) return location.reload();
    return say("Déconnexion impossible : " + detail(r), "bad");
  }

  const usable = () => session.entities.filter((e) => e.can_write && e.perms.includes("debit"));

  function choosePlace(ask) {
    const list = usable();
    if (!list.length) {
      const ip = session.ip ? " (adresse " + session.ip + ")" : "";
      api("auth/logout", {});
      return showLogin("Tu ne peux débucquer nulle part depuis ce poste" + ip + ". Un admin peut le déclarer dans /caisse, onglet Administration.");
    }
    const saved = Number(store.get(PLACE));
    const known = list.find((e) => e.id === saved) || list.find((e) => e.here) || (list.length === 1 && list[0]);
    if (known && !ask) return openPlace(known);
    sel = Math.max(0, list.indexOf(place));
    place = null;
    screen("places");
    drawPlaces();
    return undefined;
  }
  const drawPlaces = () => rows("places-list", usable(), (e, n) => ["", e.name, e.here ? "ce poste" : "", "", n === sel ? "on" : ""], (n) => openPlace(usable()[n]));

  async function openPlace(e) {
    place = e;
    store.set(PLACE, String(e.id));
    products = [];
    tooHigh = [];
    loadedAt = 0;
    reset();
    restore();
    text("place", e.name);
    text("cashier", session.operator);
    text("test", session.test_mode ? "Site en test : soldes copiés, rien de réel" : "");
    $("change").hidden = usable().length < 2;
    screen("till");
    say("Chargement des PG et des articles…", "load");
    draw();
    focus();
    loading = false;
    const bad = await refresh();
    if (place !== e) return;
    if (bad && $("say").className === "load") say(detail(bad) + " Nouvel essai dans quelques secondes.", "load");
    flush();
  }

  // --- Clavier -----------------------------------------------------------------------

  function focus() {
    if (document.body.className === "login") ($("user").value ? $("pass") : $("user")).focus();
    else if (document.body.className === "till") input.focus();
  }

  function key(k) {
    if (box) {
      if (k === "Enter" && box.enter) box.enter();
      else if (k === "Delete" && box.drop) box.drop();
      else if (k === "Escape") close();
      else if (k === "ArrowDown" || k === "ArrowUp") {
        box.sel = Math.max(0, Math.min(box.list.length - 1, box.sel + (k === "ArrowDown" ? 1 : -1)));
        drawBox();
      }
      return true;
    }
    if (document.body.className === "places") {
      const list = usable();
      if (k === "Enter") openPlace(list[sel]);
      else if (k === "ArrowDown" || k === "ArrowUp") {
        sel = Math.max(0, Math.min(list.length - 1, sel + (k === "ArrowDown" ? 1 : -1)));
        drawPlaces();
      } else if (k === "F9") logout();
      return true;
    }
    const n = input.value.trim() ? options.length : cart.length;
    switch (k) {
      case "Enter": enter(); return true;
      case "Escape": escape(); return true;
      case "ArrowDown": sel = Math.min(n - 1, sel + 1); draw(); return true;
      case "ArrowUp": sel = Math.max(0, sel - 1); draw(); return true;
      case "Delete":
        if (input.value || !cart.length) return false;
        cart.splice(sel, 1); draw(); return true;
      case "F2": if (usable().length > 1) choosePlace(true); return true;
      case "F4": openTroubles(); return true;
      case "F8": openCancel(); return true;
      case "F9": logout(); return true;
      case "Tab": case "F1": case "F3": case "F7": return true; // rien : pas d'aide ni de recherche du navigateur
      default: return false;
    }
  }

  document.addEventListener("keydown", (e) => {
    touchedAt = Date.now();
    if (document.body.className === "login" || e.ctrlKey || e.altKey || e.metaKey || e.isComposing) return;
    // Entrée gardée enfoncée ne valide pas deux fois.
    if (e.repeat && !/^Arrow|^Backspace$/.test(e.key) && e.key.length > 1) { e.preventDefault(); return; }
    if (key(e.key) || (box && e.key.length === 1)) e.preventDefault();
  });
  // Les aides du bas et les boutons marchent aussi à la souris, sans perdre le curseur.
  document.addEventListener("click", (e) => {
    touchedAt = Date.now();
    const b = e.target.closest("[data-key]");
    if (b) key(b.dataset.key);
    if (document.body.className === "till") focus();
  });
  window.addEventListener("focus", focus);
  window.addEventListener("online", () => flush());

  setInterval(() => {
    if (!session || !place) return;
    if (Date.now() - touchedAt > IDLE && online && !mine().length) { logout(); return; }
    flush();
    if (!sending && (!online || Date.now() - loadedAt > REFRESH || products.some((p) => p.bourse))) refresh();
  }, RETRY);

  restore();
  screen("login");
  boot();
})();
