// Page de lancement : réglages, explorateur de dossiers, suivi de la progression.
let CAT = null;
const $ = (id) => document.getElementById(id);
const ETAPES = ["lid", "vad", "diarisation", "asr", "identifiants"];

function mode() { return document.querySelector("input[name=mode]:checked").value; }
function decoupage() { return document.querySelector("input[name=decoupage]:checked").value; }

function remplirSelects() {
  const m = mode();
  const notes = [];
  for (const e of ETAPES) {
    const s = $(e), avant = s.value;
    s.innerHTML = "";
    for (const o of CAT.etapes[e][m]) {
      const op = el("option", { value: o.id, disabled: !o.dispo }, `${o.rang}. ${o.libelle}${o.dispo ? "" : " (non installé)"}`);
      s.append(op);
    }
    const ids = CAT.etapes[e][m].filter((o) => o.dispo).map((o) => o.id);
    s.value = ids.includes(avant) ? avant : (CAT.defauts[m][e] || "");
    const choisi = CAT.etapes[e][m].find((o) => o.id === s.value);
    if (choisi && choisi.note) notes.push(`${choisi.libelle} : ${choisi.note}`);
  }
  $("notes-options").textContent = notes.join(" · ");
  const d = decoupage();
  $("ligne-vad").hidden = d === "diarisation";
  $("ligne-diarisation").hidden = d === "vad";
}

// Un profil règle d'un coup le mode, les modèles et le faisceau ; toucher ensuite à un réglage repasse en « choix libre ».
let appliquantProfil = false;
function remplirProfils() {
  const sel = $("profil");
  sel.innerHTML = "";
  sel.append(el("option", { value: "" }, "Choix libre (réglages ci-dessous)"));
  for (const p of CAT.profils) {
    sel.append(el("option", { value: p.id, disabled: !p.dispo }, `${p.libelle}${p.dispo ? "" : " (indisponible)"}`));
  }
  $("info-profil").textContent = texteMachine();
  remplirTableProfils();
}

function libelleOption(etape, mode, id) {
  const o = (CAT.etapes[etape][mode] || []).find((x) => x.id === id);
  return o ? o.libelle : id;
}

function remplirTableProfils() {
  const t = $("table-profils");
  t.innerHTML = "";
  t.append(el("tr", {}, el("th", {}, "Profil"), el("th", {}, "Pour quelle machine"), el("th", {}, "Transcription"),
    el("th", {}, "Décodage"), el("th", {}, "État")));
  for (const p of CAT.profils) {
    const r = p.reglages, conseille = p.id === CAT.profil_conseille;
    t.append(el("tr", { class: [conseille ? "conseille" : "", p.dispo ? "" : "indispo"].join(" ").trim() },
      el("td", {}, p.libelle), el("td", {}, p.materiel), el("td", {}, libelleOption("asr", r.mode, r.asr)),
      el("td", {}, r.beam_size > 1 ? `faisceau de ${r.beam_size}` : "une hypothèse"),
      el("td", {}, p.dispo ? (conseille ? "conseillé" : "disponible") : `indisponible : ${p.motif}`)));
  }
}

function texteMachine() {
  const m = CAT.materiel;
  return `Machine détectée : ${m.coeurs || "?"} cœurs, ${m.ram_go ? Math.round(m.ram_go) : "?"} Go de mémoire, `
    + `${m.vram_go ? `GPU de ${Math.round(m.vram_go)} Go` : "pas de GPU"}. Profil conseillé : ${CAT.profils.find((p) => p.id === CAT.profil_conseille).libelle}.`;
}

function appliquerProfil() {
  const p = CAT.profils.find((x) => x.id === $("profil").value);
  $("info-profil").textContent = texteMachine();
  if (!p) return;
  appliquantProfil = true;
  document.querySelector(`input[name=mode][value=${p.reglages.mode}]`).checked = true;
  remplirSelects();
  for (const e of ETAPES) if (p.reglages[e]) $(e).value = p.reglages[e];
  $("beam_size").value = String(p.reglages.beam_size);
  remplirSelects();
  appliquantProfil = false;
  $("info-profil").append(el("br"), el("b", {}, `${p.libelle}`), ` (${p.materiel}) : ${p.note}`);
}

async function init() {
  CAT = await api("/api/catalogue");
  chargerTermes();
  $("version").textContent = `version ${CAT.version} · ${{ linux: "Linux", win32: "Windows", darwin: "macOS" }[CAT.plateforme] || CAT.plateforme}`;
  const gpu = CAT.modes.gpu;
  const radioGpu = document.querySelector("input[name=mode][value=gpu]");
  radioGpu.disabled = !gpu.dispo;
  $("info-gpu").textContent = gpu.dispo ? `GPU détecté : ${gpu.motif}.` : `Mode GPU indisponible : ${gpu.motif}.`;
  for (const [code, nom] of Object.entries(CAT.langues)) {
    $("langues").append(el("label", {}, el("input", { type: "checkbox", value: code, checked: CAT.langues_defaut.includes(code) }), `${nom} (${code})`));
  }
  const OBLIG = CAT.categories_obligatoires || [];
  for (const [code, desc] of Object.entries(CAT.categories)) {
    // âge et date ne se décochent pas (P1.33) : un âge ou une date de naissance identifie dans un petit village
    const obl = OBLIG.includes(code);
    $("categories").append(el("label", { title: obl ? "Toujours cochée : un âge ou une date de naissance permet de reconnaître une personne." : "" },
      el("input", { type: "checkbox", value: code, checked: obl || CAT.categories_defaut.includes(code), disabled: obl }),
      el("span", {}, code, el("small", {}, obl ? `${desc} (obligatoire)` : desc))));
  }
  document.querySelectorAll("input[name=mode], input[name=decoupage]").forEach((r) => r.addEventListener("change", remplirSelects));
  ETAPES.forEach((e) => $(e).addEventListener("change", remplirSelects));
  remplirProfils();
  remplirSelects();                                              // listes remplies avant d'y restaurer un choix
  $("profil").addEventListener("change", () => { appliquerProfil(); });
  const libre = () => { if (!appliquantProfil) $("profil").value = ""; };
  document.querySelectorAll("input[name=mode]").forEach((r) => r.addEventListener("change", libre));
  [...ETAPES, "beam_size"].forEach((e) => $(e).addEventListener("change", libre));
  let memoire = null;
  try { memoire = JSON.parse(localStorage.getItem(CLE_MEMOIRE) || "null"); } catch (e) { /* stockage indisponible */ }
  restaurer(memoire);
  restaurer(CAT.reglages);                       // les réglages de l'administrateur priment sur ceux du navigateur
  const dd = CAT.dossiers_defaut || {};                           // page vierge : dossiers proposés par le serveur (conteneur)
  if (!$("source").value && dd.source) $("source").value = dd.source;
  if (!$("cible").value && dd.cible) $("cible").value = dd.cible;
  if (!memoire && !CAT.reglages && CAT.profils.find((p) => p.id === CAT.profil_conseille && p.dispo)) {
    $("profil").value = CAT.profil_conseille;                      // page vierge : le profil que la machine tient
    appliquerProfil();
  }
  if (CAT.derniere_cible) {
    $("lien-validation").hidden = false;
    $("lien-validation").href = lienValidation(CAT.derniere_cible);
  }
  preparerDepot();
  afficherVue();
  window.addEventListener("hashchange", afficherVue);
  if (CAT.en_cours) { afficherProgression(); suivre(); }
}

// ---------- deux vues sur la même page : traitement (opérateur) et réglages (administrateur, adresse en #admin) ----------
function afficherVue() {
  const admin = location.hash === "#admin";
  document.querySelectorAll(".vue-admin").forEach((x) => { x.hidden = !admin; });
  document.querySelectorAll(".vue-op").forEach((x) => { x.hidden = !!(admin || (x.id === "depot" && !CAT.depot)); });
  $("erreur").hidden = true;
  if (!admin) resumer();
}

function resumer() {
  const c = config();
  const p = CAT.profils.find((x) => x.id === c.profil);
  $("resume-reglages").textContent = `Réglages en cours : ${p ? p.libelle : "choix libre"} · langues : ${c.langues.join(", ")}`
    + ` · ${c.categories.length} catégories d'identifiants écartées.`;
}

$("enregistrer").addEventListener("click", async () => {
  $("erreur").hidden = true;
  try {
    const { source, cible, ...reglages } = config();
    if (!reglages.langues.length) throw new Error("Cocher au moins une langue.");
    if (!(reglages.seuil_confiance >= 0 && reglages.seuil_confiance <= 1)) throw new Error("La confiance minimale doit être un nombre entre 0 et 1.");
    if (!(reglages.duree_min_s >= 0 && reglages.duree_min_s <= 30)) throw new Error("La durée minimale d'écoute doit être un nombre de secondes entre 0 et 30.");
    CAT.reglages = (await api("/api/reglages", reglages)).reglages;
    sauver(config());
    location.hash = "";
  } catch (e) { $("erreur").textContent = e.message; $("erreur").hidden = false; }
});
$("annuler-reglages").addEventListener("click", () => { location.hash = ""; location.reload(); });

// ---------- dépôt d'enregistrements ----------
function nomDeLot() {
  const d = new Date(), n = (x) => String(x).padStart(2, "0");
  return `lot-${d.getFullYear()}-${n(d.getMonth() + 1)}-${n(d.getDate())}-${n(d.getHours())}${n(d.getMinutes())}`;
}

let depotEnCours = false;
async function deposer(fichiers) {
  if (!fichiers.length || depotEnCours) return;
  const lot = $("lot").value.trim() || nomDeLot();
  $("lot").value = lot;
  depotEnCours = true;
  $("go").disabled = true;
  $("fichiers").disabled = true;
  $("depot-erreur").hidden = true;
  const refus = [];
  let n = 0, dossier = null;
  for (const [i, f] of fichiers.entries()) {
    $("depot-etat").textContent = `Envoi de ${i + 1} / ${fichiers.length} : ${f.name}`;
    const ext = f.name.slice(f.name.lastIndexOf(".")).toLowerCase();
    if (!CAT.extensions.includes(ext)) { refus.push(`${f.name} : format non reconnu`); continue; }
    try {
      const r = await fetch(`/api/deposer?lot=${encodeURIComponent(lot)}&nom=${encodeURIComponent(f.name)}`,
        { method: "POST", headers: { "X-Jeton": JETON, "Content-Type": "application/octet-stream" }, body: f });
      const d = await r.json().catch(() => ({ erreur: `réponse illisible (${r.status})` }));
      if (!r.ok) throw new Error(d.erreur || `erreur ${r.status}`);
      dossier = d.dossier;
      n++;
    } catch (e) { refus.push(`${f.name} : ${e.message}`); }
  }
  depotEnCours = false;
  $("go").disabled = false;
  $("fichiers").disabled = false;
  $("fichiers").value = "";
  $("depot-etat").textContent = `${n} fichier(s) déposé(s) dans le lot « ${lot} ».`;
  if (dossier) {
    $("source").value = dossier;
    $("info-source").textContent = $("depot-etat").textContent;
    const defaut = (CAT.dossiers_defaut || {}).cible;              // une cible par lot
    if (defaut) $("cible").value = defaut.replace(/[^/]*$/, "") + lot;
  }
  if (refus.length) { $("depot-erreur").textContent = refus.join("\n"); $("depot-erreur").hidden = false; }
}

function preparerDepot() {
  if (!CAT.depot) return;
  $("lot").value = nomDeLot();
  $("fichiers").setAttribute("accept", CAT.extensions.join(","));
  $("fichiers").addEventListener("change", () => deposer([...$("fichiers").files]));
  const z = $("zone-depot");
  z.addEventListener("dragover", (e) => { e.preventDefault(); z.classList.add("survol"); });
  z.addEventListener("dragleave", () => z.classList.remove("survol"));
  z.addEventListener("drop", (e) => { e.preventDefault(); z.classList.remove("survol"); deposer([...e.dataTransfer.files]); });
  // un fichier lâché à côté de la zone ne doit pas remplacer la page
  ["dragover", "drop"].forEach((t) => window.addEventListener(t, (e) => e.preventDefault()));
}

// ---------- liste de termes à bannir du site (P1.38), réglée dans la vue administrateur ----------
async function chargerTermes() {
  try { $("termes").value = (await api("/api/termes")).texte; } catch (e) { $("termes-etat").textContent = e.message; }
}
$("termes-enregistrer").addEventListener("click", async () => {
  const etat = $("termes-etat");
  try {
    const r = await api("/api/termes", { texte: $("termes").value });
    etat.textContent = r.n ? `Liste enregistrée : ${r.n} terme${r.n > 1 ? "s" : ""}.` : "Liste vide : aucun terme n'est appliqué.";
  } catch (e) { etat.textContent = `Refusée : ${e.message}`; }
});

function lienValidation(cible) { return `validation.html?t=${encodeURIComponent(JETON)}&cible=${encodeURIComponent(cible)}`; }

function config() {
  const coches = (id) => [...document.querySelectorAll(`#${id} input:checked`)].map((i) => i.value);
  return {
    source: $("source").value.trim(), cible: $("cible").value.trim(), mode: mode(), decoupage: decoupage(),
    lid: $("lid").value, vad: $("vad").value, diarisation: $("diarisation").value, asr: $("asr").value,
    identifiants: $("identifiants").value, langues: coches("langues"), categories: coches("categories"),
    lid_par_troncon: $("lid_par_troncon").checked, format: $("format").value, seuil_confiance: parseFloat($("seuil").value), duree_min_s: parseFloat($("duree_min").value),
    beam_size: parseInt($("beam_size").value, 10), profil: $("profil").value,
  };
}

// ---------- mémoire des réglages (navigateur local seulement) ----------
const CLE_MEMOIRE = "tronconneur.reglages";
function sauver(c) { try { localStorage.setItem(CLE_MEMOIRE, JSON.stringify(c)); } catch (e) { /* stockage indisponible */ } }
function restaurer(c) {
  if (!c) return;
  const radio = (nom, v) => { const r = document.querySelector(`input[name=${nom}][value="${v}"]`); if (r && !r.disabled) r.checked = true; };
  if (c.source) $("source").value = c.source;
  if (c.cible) $("cible").value = c.cible;
  if (c.mode) { radio("mode", c.mode); remplirSelects(); }
  if (c.decoupage) radio("decoupage", c.decoupage);
  for (const e of ETAPES) if (c[e]) $(e).value = c[e];               // remplirSelects() retombe sur le défaut si indisponible
  if (Array.isArray(c.langues)) document.querySelectorAll("#langues input").forEach((i) => { i.checked = c.langues.includes(i.value); });
  if (Array.isArray(c.categories)) document.querySelectorAll("#categories input").forEach((i) => { i.checked = i.disabled || c.categories.includes(i.value); });
  if (typeof c.lid_par_troncon === "boolean") $("lid_par_troncon").checked = c.lid_par_troncon;
  if (c.format) $("format").value = c.format;
  if (typeof c.seuil_confiance === "number") $("seuil").value = c.seuil_confiance;
  if (typeof c.duree_min_s === "number") $("duree_min").value = c.duree_min_s;
  if (c.beam_size) $("beam_size").value = String(c.beam_size);
  if (c.profil !== undefined) $("profil").value = c.profil;
  remplirSelects();
  // Un profil nommé fait foi : une mémoire écrite par la 0.3.0a6 peut afficher « base » avec les modèles du profil
  // « cpu » (P1.37). On le réapplique ; indisponible ou inconnu sur cette machine, la page repasse en choix libre.
  if (c.profil) {
    if (CAT.profils.some((p) => p.id === c.profil && p.dispo)) { $("profil").value = c.profil; appliquerProfil(); }
    else $("profil").value = "";
  }
}

$("go").addEventListener("click", async () => {
  $("erreur").hidden = true;
  try {
    const c = config();
    if (!c.source || !c.cible) throw new Error("Choisir un répertoire source et un répertoire cible.");
    if (!c.langues.length) throw new Error("Cocher au moins une langue.");
    if (!(c.seuil_confiance >= 0 && c.seuil_confiance <= 1)) throw new Error("La confiance minimale doit être un nombre entre 0 et 1.");
    if (!(c.duree_min_s >= 0 && c.duree_min_s <= 30)) throw new Error("La durée minimale d'écoute doit être un nombre de secondes entre 0 et 30.");
    await api("/api/lancer", c);
    sauver(c);
    afficherProgression();
    suivre();
  } catch (e) {
    $("erreur").textContent = e.message;
    $("erreur").hidden = false;
  }
});

function afficherProgression() {
  $("formulaire").hidden = true;
  $("progression").hidden = false;
  $("retour").hidden = true;
  $("ouvrir-validation").hidden = true;
  $("arreter").hidden = false;
  $("p-erreur").hidden = true;
}

let minuterie = null;
function suivre() {
  clearInterval(minuterie);
  const tic = async () => {
    let s;
    try { s = await api("/api/etat"); } catch (e) { return; }
    $("p-etape").textContent = `${s.etape} / ${s.n_etapes}`;
    $("p-global").textContent = `${Math.floor(s.pct_global)} %`;
    $("p-barre").style.width = `${s.pct_global}%`;
    $("p-barre-etape").style.width = `${s.pct_etape}%`;
    $("p-etape-libelle").textContent = s.etape_libelle;
    $("p-fichier").textContent = s.fichier ? `— ${s.fichier}` : "";
    $("p-ecoule").textContent = duree(s.ecoule_s);
    $("p-restant").textContent = s.restant_s === null ? "–" : duree(s.restant_s);
    const j = $("p-journal");
    const enBas = j.scrollTop + j.clientHeight >= j.scrollHeight - 5;
    j.textContent = s.journal.join("\n");
    if (enBas) j.scrollTop = j.scrollHeight;
    if (s.statut === "termine") {
      clearInterval(minuterie);
      $("p-titre").textContent = "Traitement terminé";
      $("arreter").hidden = true;
      $("ouvrir-validation").hidden = false;
      $("ouvrir-validation").onclick = () => { location.href = lienValidation(s.cible); };
      setTimeout(() => { location.href = lienValidation(s.cible); }, 1500);   // la page de validation s'ouvre d'elle-même
    } else if (s.statut === "erreur" || s.statut === "arrete") {
      clearInterval(minuterie);
      $("p-titre").textContent = s.statut === "erreur" ? "Traitement interrompu par une erreur" : "Traitement arrêté";
      if (s.erreur) { $("p-erreur").textContent = s.erreur; $("p-erreur").hidden = false; }
      $("arreter").hidden = true;
      $("retour").hidden = false;
    }
  };
  tic();
  minuterie = setInterval(tic, 1000);
}

$("arreter").addEventListener("click", () => api("/api/arreter", {}));
$("retour").addEventListener("click", () => { $("progression").hidden = true; $("formulaire").hidden = false; });

// ---------- explorateur de dossiers ----------
let exCible = null, exChemin = null;
document.querySelectorAll("[data-parcourir]").forEach((b) => b.addEventListener("click", () => {
  exCible = b.dataset.parcourir;
  $("ex-titre").textContent = exCible === "source" ? "Répertoire des appels à traiter" : "Répertoire des résultats";
  ouvrirDossier($(exCible).value.trim() || "");
  $("explorateur").showModal();
}));

async function ouvrirDossier(chemin) {
  let d;
  try { d = await api(`/api/ls?chemin=${encodeURIComponent(chemin)}`); }
  catch (e) { d = await api("/api/ls?chemin="); d.erreur = e.message; }
  $("ex-racines").innerHTML = "";
  for (const r of d.racines) $("ex-racines").append(el("button", { onclick: () => ouvrirDossier(r.chemin) }, r.nom));
  const liste = $("ex-liste");
  liste.innerHTML = "";
  if (d.erreur) liste.append(el("div", { class: "erreur" }, d.erreur));
  exChemin = d.chemin || null;
  $("ex-chemin").textContent = exChemin || "choisir un point de départ";
  $("ex-audio").textContent = exChemin ? `${d.n_audio} fichier(s) audio ici${d.existe_manifeste ? " · contient déjà un traitement" : ""}` : "";
  $("ex-remonter").disabled = !d.parent;
  $("ex-remonter").onclick = () => ouvrirDossier(d.parent);
  for (const s of d.dossiers || []) liste.append(el("div", { class: "dossier", onclick: () => ouvrirDossier(s.chemin) }, "📁 " + s.nom));
  if (exChemin && !(d.dossiers || []).length) liste.append(el("p", { class: "note" }, "Aucun sous-répertoire."));
  $("ex-choisir").disabled = !exChemin;
}
$("ex-annuler").addEventListener("click", () => $("explorateur").close());
$("ex-choisir").addEventListener("click", () => {
  if (exChemin) {
    $(exCible).value = exChemin;
    if (exCible === "source") $("info-source").textContent = $("ex-audio").textContent;
  }
  $("explorateur").close();
});

init().catch((e) => { $("erreur").textContent = e.message; $("erreur").hidden = false; });
