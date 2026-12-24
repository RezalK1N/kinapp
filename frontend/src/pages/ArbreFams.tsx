import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FamsNode, FamsTree } from "../api";
import { api } from "../api";
import { useApi } from "../hooks";
import { bounds, GAP, layout, ROW, type Layout, type Placed } from "../famtree";

// Arbre généalogique de la fam's du PG connecté (demande de Rézal, 2026-12-11) : tronc en bas
// (la prom's la plus jeune), branches vers les anciens. Canvas déplaçable et zoomable ; un
// clic sur un PG l'agrandit et ouvre sa fiche (nom, numéro). Seule sa fam's lui est envoyée.

const R = 9; // rayon d'un PG (unités du monde)
const K_MIN = 0.15;
const K_MAX = 4;
type Cam = { k: number; tx: number; ty: number };

const ease = (t: number) => 1 - Math.pow(1 - Math.min(1, Math.max(0, t)), 3);
const fullName = (n: FamsNode) => `${n.first_name} ${n.last_name}`.trim();

function colors(el: HTMLElement) {
  const s = getComputedStyle(el);
  const v = (name: string, d: string) => s.getPropertyValue(name).trim() || d;
  return {
    ink: v("--ink", "#ffffff"),
    mute: v("--mute", "#b3c4da"),
    bg: v("--bg", "#081426"),
    line: v("--line", "#1f375a"),
    bark: v("--bark", "#b39472"),
    leaf: v("--leaf", "#6fbf7e"),
    me: v("--me", "#1f8a55"),
    card: v("--card", "#10213b"),
  };
}

function TreeCanvas({ tree, selected, onSelect }: { tree: Layout; selected: number | null; onSelect: (id: number | null) => void }) {
  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const cam = useRef<Cam>({ k: 1, tx: 0, ty: 0 });
  const size = useRef({ w: 0, h: 0 });
  const anim = useRef<{ id: number | null; t0: number; prev: number | null }>({ id: null, t0: 0, prev: null });
  const fly = useRef<{ from: Cam; to: Cam; t0: number } | null>(null);
  const raf = useRef(0);
  const pal = useRef<ReturnType<typeof colors> | null>(null);

  const draw = useCallback(() => {
    const c = canvas.current;
    if (!c) return;
    const ctx = c.getContext("2d")!;
    const { w, h } = size.current;
    const dpr = window.devicePixelRatio || 1;
    const now = performance.now();
    const f = fly.current;
    if (f) {
      const t = ease((now - f.t0) / 380);
      cam.current = {
        k: f.from.k + (f.to.k - f.from.k) * t,
        tx: f.from.tx + (f.to.tx - f.from.tx) * t,
        ty: f.from.ty + (f.to.ty - f.from.ty) * t,
      };
      if (t >= 1) fly.current = null;
    }
    const { k, tx, ty } = cam.current;
    const P = (pal.current ??= colors(wrap.current!));
    const sx = (x: number) => x * k + tx;
    const sy = (y: number) => y * k + ty;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    // Rangées des prom's
    ctx.font = "600 11px system-ui, sans-serif";
    ctx.textBaseline = "middle";
    for (const yr of tree.years) {
      const y = sy(yr.y);
      if (y < -20 || y > h + 20) continue;
      ctx.strokeStyle = P.line;
      ctx.lineWidth = 1;
      ctx.setLineDash([2, 6]);
      ctx.beginPath();
      ctx.moveTo(44, y);
      ctx.lineTo(w, y);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = P.mute;
      ctx.textAlign = "left";
      ctx.fillText(String(yr.proms), 8, y);
    }

    // Tronc sous la prom's la plus jeune
    const newest = tree.years[0]?.y ?? 0;
    for (const n of tree.nodes) {
      if (n.y !== newest) continue;
      ctx.strokeStyle = P.bark;
      ctx.lineCap = "round";
      ctx.lineWidth = Math.max(1.5, (2 + Math.sqrt(n.weight) * 1.6) * k);
      ctx.beginPath();
      ctx.moveTo(sx(n.x), sy(n.y));
      ctx.lineTo(sx(n.x), sy(n.y + ROW * 0.6));
      ctx.stroke();
    }

    // Branches : du plus jeune (bas) vers l'ancien (haut)
    for (const e of tree.edges) {
      const a = tree.byId.get(e.from);
      const b = tree.byId.get(e.to);
      if (!a || !b) continue;
      const dy = (a.y - b.y) * 0.55;
      ctx.strokeStyle = P.bark;
      // Micro (Rézal) : trait fin, pointillé et transparent, il ne fait pas partie de la fam's.
      ctx.globalAlpha = e.micro ? 0.35 : 1;
      ctx.lineWidth = e.micro ? Math.max(1, 1.3 * k) : Math.max(1, (1.2 + Math.sqrt(b.weight) * 1.4) * k);
      ctx.setLineDash(e.micro ? [3 * Math.max(k, 0.6), 4 * Math.max(k, 0.6)] : []);
      ctx.beginPath();
      ctx.moveTo(sx(a.x), sy(a.y));
      ctx.bezierCurveTo(sx(a.x), sy(a.y - dy), sx(b.x), sy(b.y + dy), sx(b.x), sy(b.y));
      ctx.stroke();
    }
    ctx.setLineDash([]);
    ctx.globalAlpha = 1;

    // PG (feuilles) puis bucques
    const sel = anim.current;
    const grow = (id: number) => {
      if (id === sel.id) return 1 + ease((now - sel.t0) / 260);
      if (id === sel.prev) return 2 - ease((now - sel.t0) / 200);
      return 1;
    };
    const order = [...tree.nodes].sort((a, b) => grow(a.id) - grow(b.id));
    for (const n of order) {
      const g = grow(n.id);
      const r = (n.micro ? Math.max(2.5, R * 0.5 * k) : Math.max(4, R * k)) * g;
      const x = sx(n.x);
      const y = sy(n.y);
      if (x < -60 || x > w + 60 || y < -60 || y > h + 60) continue;
      if (n.id === selected) {
        ctx.fillStyle = P.leaf;
        ctx.globalAlpha = 0.18;
        ctx.beginPath();
        ctx.arc(x, y, r * 1.7, 0, Math.PI * 2);
        ctx.fill();
        ctx.globalAlpha = 1;
      }
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.globalAlpha = n.micro && n.id !== selected ? 0.5 : 1;
      ctx.fillStyle = n.me ? P.me : n.micro ? P.mute : P.leaf;
      ctx.fill();
      ctx.lineWidth = n.me || n.id === selected ? 3 : n.micro ? 1 : 2;
      ctx.strokeStyle = n.me || n.id === selected ? P.ink : P.card;
      ctx.stroke();
      const showLabel = k >= 0.45 || n.me || n.id === selected;
      if (showLabel && (n.bucque || n.last_name)) {
        const big = n.id === selected;
        ctx.font = `${big || n.me ? 700 : n.micro ? 400 : 500} ${big ? 15 : n.micro ? 10 : 12}px system-ui, sans-serif`;
        ctx.textAlign = "center";
        ctx.textBaseline = "top";
        let label = n.bucque || n.last_name;
        const room = Math.max(60, GAP * k - 8);
        if (!big && !n.me && ctx.measureText(label).width > room) {
          while (label.length > 2 && ctx.measureText(label + "…").width > room) label = label.slice(0, -1);
          label += "…";
        }
        ctx.lineWidth = 4;
        ctx.strokeStyle = P.bg;
        ctx.lineJoin = "round";
        ctx.strokeText(label, x, y + r + 4);
        ctx.fillStyle = n.micro && !big ? P.mute : P.ink;
        ctx.fillText(label, x, y + r + 4);
      }
      ctx.globalAlpha = 1;
    }
    if (fly.current || now - sel.t0 < 300) raf.current = requestAnimationFrame(draw);
  }, [tree, selected]);

  const redraw = useCallback(() => {
    cancelAnimationFrame(raf.current);
    raf.current = requestAnimationFrame(draw);
  }, [draw]);

  // Cadre de départ : tout l'arbre s'il tient lisiblement, sinon le tronc et le PG connecté.
  const fit = useCallback(
    (animate: boolean) => {
      const { w, h } = size.current;
      if (!w || !h) return;
      const b = bounds(tree);
      const pad = 56;
      let k = Math.min((w - pad * 2) / Math.max(1, b.maxX - b.minX), (h - pad * 2) / Math.max(1, b.maxY - b.minY + ROW * 0.6));
      k = Math.min(1.2, Math.max(0.5, k));
      const me = tree.nodes.find((n) => n.me);
      const cx = (b.minX + b.maxX) / 2;
      const fitsH = (b.maxY - b.minY) * k < h - pad * 2;
      // Trop haut pour l'écran : le tronc en bas, les branches les plus récentes au-dessus.
      const ty = fitsH ? h / 2 - ((b.minY + b.maxY + ROW * 0.6) / 2) * k : h - pad - (b.maxY + ROW * 0.6) * k;
      const to = { k, tx: w / 2 - (fitsH || !me ? cx : me.x) * k, ty };
      if (animate) fly.current = { from: { ...cam.current }, to, t0: performance.now() };
      else cam.current = to;
      redraw();
    },
    [tree, redraw],
  );

  useEffect(() => {
    const el = wrap.current!;
    const c = canvas.current!;
    let first = true;
    const ro = new ResizeObserver(() => {
      const r = el.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      size.current = { w: r.width, h: r.height };
      c.width = Math.round(r.width * dpr);
      c.height = Math.round(r.height * dpr);
      if (first) {
        first = false;
        fit(false);
      } else redraw();
    });
    ro.observe(el);
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onTheme = () => {
      pal.current = null;
      redraw();
    };
    mq.addEventListener("change", onTheme);
    return () => {
      ro.disconnect();
      mq.removeEventListener("change", onTheme);
      cancelAnimationFrame(raf.current);
    };
  }, [fit, redraw]);

  // Sélection : le PG grossit et la vue glisse vers lui.
  useEffect(() => {
    const prev = anim.current.id;
    anim.current = { id: selected, t0: performance.now(), prev };
    const n = selected != null ? tree.byId.get(selected) : null;
    if (n) {
      const { w, h } = size.current;
      const k = Math.max(cam.current.k, 0.9);
      // Fiche en bas de l'écran : on place le PG dans le tiers haut.
      fly.current = { from: { ...cam.current }, to: { k, tx: w / 2 - n.x * k, ty: h * 0.38 - n.y * k }, t0: performance.now() };
    }
    redraw();
  }, [selected, tree, redraw]);

  const zoomAt = (factor: number, px: number, py: number) => {
    const c0 = cam.current;
    const k = Math.min(K_MAX, Math.max(K_MIN, c0.k * factor));
    const f = k / c0.k;
    cam.current = { k, tx: px - (px - c0.tx) * f, ty: py - (py - c0.ty) * f };
    fly.current = null;
    redraw();
  };

  // Molette (non passive pour bloquer le défilement de la page)
  useEffect(() => {
    const el = canvas.current!;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0015)), e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  });

  // Doigts / souris : un pointeur déplace, deux pointeurs zooment, un tapotement choisit.
  const pts = useRef(new Map<number, { x: number; y: number }>());
  const tap = useRef<{ x: number; y: number; t: number; moved: boolean } | null>(null);
  const local = (e: React.PointerEvent) => {
    const r = canvas.current!.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };
  const onDown = (e: React.PointerEvent) => {
    canvas.current!.setPointerCapture(e.pointerId);
    const p = local(e);
    pts.current.set(e.pointerId, p);
    tap.current = pts.current.size === 1 ? { ...p, t: performance.now(), moved: false } : null;
    fly.current = null;
  };
  const onMove = (e: React.PointerEvent) => {
    const before = pts.current.get(e.pointerId);
    if (!before) return;
    const p = local(e);
    if (pts.current.size === 1) {
      cam.current = { ...cam.current, tx: cam.current.tx + p.x - before.x, ty: cam.current.ty + p.y - before.y };
      if (tap.current && Math.hypot(p.x - tap.current.x, p.y - tap.current.y) > 6) tap.current.moved = true;
      pts.current.set(e.pointerId, p);
      redraw();
    } else if (pts.current.size === 2) {
      const other = [...pts.current.entries()].find(([id]) => id !== e.pointerId)![1];
      const d0 = Math.hypot(before.x - other.x, before.y - other.y);
      const d1 = Math.hypot(p.x - other.x, p.y - other.y);
      pts.current.set(e.pointerId, p);
      const mx0 = (before.x + other.x) / 2;
      const my0 = (before.y + other.y) / 2;
      const mx1 = (p.x + other.x) / 2;
      const my1 = (p.y + other.y) / 2;
      cam.current = { ...cam.current, tx: cam.current.tx + mx1 - mx0, ty: cam.current.ty + my1 - my0 };
      if (d0 > 0) zoomAt(d1 / d0, mx1, my1);
    }
  };
  const onUp = (e: React.PointerEvent) => {
    const p = local(e);
    pts.current.delete(e.pointerId);
    const t = tap.current;
    tap.current = null;
    if (!t || t.moved || performance.now() - t.t > 500) return;
    const { k, tx, ty } = cam.current;
    let best: Placed | null = null;
    let bestD = Infinity;
    for (const n of tree.nodes) {
      const d = Math.hypot(n.x * k + tx - p.x, n.y * k + ty - p.y);
      if (d < bestD) [best, bestD] = [n, d];
    }
    const hit = Math.max(22, R * k * 2);
    onSelect(best && bestD <= hit ? best.id : null);
  };

  const btnZoom = (f: number) => zoomAt(f, size.current.w / 2, size.current.h / 2);
  return (
    <div className="ft-canvas no-swipe" ref={wrap}>
      <canvas
        ref={canvas}
        onPointerDown={onDown}
        onPointerMove={onMove}
        onPointerUp={onUp}
        onPointerCancel={(e) => pts.current.delete(e.pointerId)}
        aria-label="Arbre de ta fam's : fais glisser pour te déplacer, pince ou molette pour zoomer, touche un PG pour voir sa fiche"
        role="img"
      />
      <div className="ft-tools">
        <button type="button" onClick={() => btnZoom(1.3)} aria-label="Zoomer">+</button>
        <button type="button" onClick={() => btnZoom(1 / 1.3)} aria-label="Dézoomer">−</button>
        <button type="button" onClick={() => (onSelect(null), fit(true))} aria-label="Recentrer">⤢</button>
      </div>
    </div>
  );
}

type Draft = { id: number | null; proms: string; fams: string; bucque: string; first_name: string; last_name: string };

// Ajout d'un archi ou correction d'une fiche : seulement dans l'arbre de sa propre fam's
// (le serveur refuse le reste et une fam's qui ne se rattache pas).
function MemberForm({ draft, onDone, onCancel }: { draft: Draft; onDone: (t: FamsTree) => void; onCancel: () => void }) {
  const [d, setD] = useState(draft);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof Draft) => (e: React.ChangeEvent<HTMLInputElement>) => setD({ ...d, [k]: e.target.value });
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const body = { proms: Number(d.proms), fams: d.fams, bucque: d.bucque, first_name: d.first_name, last_name: d.last_name };
      const r = d.id == null
        ? await api<{ tree: FamsTree }>("fams/membres", { method: "POST", json: body }).then((x) => x.tree)
        : await api<FamsTree>(`fams/membres/${d.id}`, { method: "PATCH", json: body });
      onDone(r);
    } catch (x) {
      setErr((x as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="ft-form" onSubmit={submit}>
      <h2 className="h-small">{d.id == null ? "Ajouter un archi" : "Corriger la fiche"}</h2>
      <label>Bucque<input value={d.bucque} onChange={set("bucque")} maxLength={100} /></label>
      <div className="ft-form-row">
        <label>Prénom<input value={d.first_name} onChange={set("first_name")} maxLength={100} /></label>
        <label>Nom<input value={d.last_name} onChange={set("last_name")} maxLength={100} /></label>
      </div>
      <div className="ft-form-row">
        <label>Prom's<input value={d.proms} onChange={set("proms")} inputMode="numeric" maxLength={3} required /></label>
        <label>Fam's<input value={d.fams} onChange={set("fams")} maxLength={120} placeholder="46-77" required /></label>
      </div>
      <p className="muted small">Fam's comme dans le tableau : « 46-77 », « 127µ20 » (µ = microte). Elle doit se rattacher à ton arbre.</p>
      {err && <p className="error">{err}</p>}
      <div className="ft-form-row">
        <button type="submit" className="btn" disabled={busy}>{busy ? "…" : "Enregistrer"}</button>
        <button type="button" className="btn ghost" onClick={onCancel}>Annuler</button>
      </div>
    </form>
  );
}

function Card({ n, onClose, onEdit, onDelete }: { n: FamsNode; onClose: () => void; onEdit: () => void; onDelete: () => void }) {
  return (
    <div className="ft-card" role="dialog" aria-label={`Fiche de ${n.bucque || fullName(n)}`}>
      <button type="button" className="ft-close" onClick={onClose} aria-label="Fermer">×</button>
      <div className="ft-bucque">
        {n.bucque || fullName(n) || "PG"}
        {n.me && <span className="ft-me">toi</span>}
      </div>
      {n.bucque && fullName(n) && <div className="ft-name">{fullName(n)}</div>}
      <div className="muted small">
        Fam's {n.fams || "?"} · Prom's {n.proms}
        {n.micro && " · micro, pas de la fam's"}
      </div>
      {/* Numéro affiché seulement, sans lien tel:/sms: : pas d'appel par erreur (Rézal). */}
      {n.phone ? (
        <div className="ft-phone" x-apple-data-detectors="false">
          {n.phone}
        </div>
      ) : (
        <p className="muted small">Numéro inconnu ou masqué.</p>
      )}
      <div className="ft-form-row">
        <button type="button" className="linkish" onClick={onEdit}>Corriger</button>
        {n.added && <button type="button" className="linkish danger" onClick={onDelete}>Retirer</button>}
      </div>
    </div>
  );
}

export default function ArbreFams() {
  const { data, error, loading } = useApi<FamsTree>("fams/arbre");
  const [selected, setSelected] = useState<number | null>(null);
  const [fresh, setFresh] = useState<FamsTree | null>(null);
  const [form, setForm] = useState<Draft | null>(null);
  const cur = fresh ?? data;
  const tree = useMemo(() => (cur?.available ? layout(cur.nodes, cur.edges) : null), [cur]);
  const done = (t: FamsTree) => (setFresh(t), setForm(null));
  const remove = async (n: FamsNode) => {
    if (!window.confirm(`Retirer ${n.bucque || fullName(n)} de l'arbre ?`)) return;
    try {
      done(await api<FamsTree>(`fams/membres/${n.id}`, { method: "DELETE" }));
      setSelected(null);
    } catch (e) {
      window.alert((e as Error).message);
    }
  };
  const sel = selected != null ? tree?.byId.get(selected) : null;
  const years = tree ? `${tree.years[tree.years.length - 1].proms} à ${tree.years[0].proms}` : "";

  return (
    <div className="page ft-page">
      <h1>Arbre de fam'ss</h1>
      {loading && !cur && <p className="muted">Chargement…</p>}
      {error && <p className="error">{error}</p>}
      {cur && !cur.available && (
        <p className="muted">
          {cur.reason === "not_imported"
            ? "L'arbre des fam's n'est pas encore chargé dans Kinapp."
            : "Ta fam's et ta prom's ne sont pas connues (niki, Kfet) : impossible de retrouver ton arbre. Rapproche-toi du Rézal."}
        </p>
      )}
      {cur?.available && tree && (
        <>
          <p className="muted small ft-sub">
            Fam's <b>{cur!.fams}</b> · {tree.nodes.length} PG de {years}. Touche un PG pour voir sa fiche. Les noms et
            numéros ne sont montrés qu'à ta fam's.
          </p>
          <div className="ft-stage">
            <TreeCanvas tree={tree} selected={selected} onSelect={setSelected} />
            {sel && !form && (
              <Card
                n={sel}
                onClose={() => setSelected(null)}
                onEdit={() => setForm({ id: sel.id, proms: String(sel.proms), fams: sel.fams, bucque: sel.bucque, first_name: sel.first_name, last_name: sel.last_name })}
                onDelete={() => remove(sel)}
              />
            )}
          </div>
          <p className="muted small ft-legend">
            <span className="ft-lg full" /> même fam's <span className="ft-lg dash" /> micro (pas de la fam's){" "}
            <span className="ft-lg dot me" /> toi
          </p>
          {form ? (
            <MemberForm draft={form} onDone={done} onCancel={() => setForm(null)} />
          ) : (
            <button
              type="button"
              className="btn ghost"
              onClick={() => setForm({ id: null, proms: String(tree.years[tree.years.length - 1].proms - 1), fams: cur!.fams ?? "", bucque: "", first_name: "", last_name: "" })}
            >
              + Ajouter un archi
            </button>
          )}
          <details className="ft-list">
            <summary>Voir en liste</summary>
            {tree.years.map((y) => (
              <div key={y.proms} className="ft-year">
                <h2 className="h-small">Prom's {y.proms}</h2>
                <ul>
                  {tree.nodes
                    .filter((n) => n.proms === y.proms)
                    .map((n) => (
                      <li key={n.id}>
                        <button type="button" className="linkish" onClick={() => (setSelected(n.id), document.querySelector(".ft-stage")?.scrollIntoView({ behavior: "smooth", block: "center" }))}>
                          <b>{n.bucque || fullName(n)}</b>
                        </button>{" "}
                        <span className="muted small">{n.fams}</span>
                        {n.me && <span className="ft-me">toi</span>}
                      </li>
                    ))}
                </ul>
              </div>
            ))}
          </details>
        </>
      )}
    </div>
  );
}
