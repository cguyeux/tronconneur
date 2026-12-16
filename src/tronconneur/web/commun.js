// Outils communs aux deux pages : jeton, appels d'API, formats.
const PARAMS = new URLSearchParams(location.search);
const JETON = PARAMS.get("t") || "";

async function api(chemin, corps) {
  const opts = { headers: { "X-Jeton": JETON } };
  if (corps !== undefined) {
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(corps);
  }
  const r = await fetch(chemin, opts);
  return reponse(r);
}

// corps JSON d'une réponse, ou exception portant le message du serveur et sa référence traduisible
async function reponse(r) {
  const d = await r.json().catch(() => null);
  if (r.ok && d) return d;
  if (!d) throw erreurUI("ui.err.illisible", { statut: r.status });
  if (!d.erreur) throw erreurUI("ui.err.statut", { statut: r.status });
  const e = new Error(d.erreur);
  e.ref = d.i18n;
  throw e;
}

function duree(s) {
  if (s === null || s === undefined) return "–";
  s = Math.round(s);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  return h ? `${h} h ${String(m).padStart(2, "0")}` : m ? `${m} min ${String(r).padStart(2, "0")} s` : `${r} s`;
}

function el(tag, attrs = {}, ...enfants) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== false && v !== null && v !== undefined) e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of enfants.flat()) if (c !== null && c !== undefined) e.append(c.nodeType ? c : document.createTextNode(c));
  return e;
}

// Bouton « remonter en haut », visible dès que la page a défilé (listes longues de la page de validation).
(() => {
  const b = el("button", { id: "haut", type: "button", hidden: true, "data-i18n": "ui.haut",
    "data-i18n-attr": "title:ui.haut_titre", onclick: () => window.scrollTo({ top: 0, behavior: "smooth" }) });
  document.body.append(b);
  window.addEventListener("scroll", () => { b.hidden = window.scrollY < 400; }, { passive: true });
})();
