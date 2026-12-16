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
      s.append(ecrire(el("option", { value: o.id, disabled: !o.dispo }),
        ref(o.dispo ? "ui.option" : "ui.option_absente", { rang: o.rang, libelle: libelleOption(e, m, o.id) })));
    }
    const ids = CAT.etapes[e][m].filter((o) => o.dispo).map((o) => o.id);
    s.value = ids.includes(avant) ? avant : (CAT.defauts[m][e] || "");
    const choisi = CAT.etapes[e][m].find((o) => o.id === s.value);
    if (choisi && choisi.note) notes.push(ref("ui.note_option",
      { libelle: libelleOption(e, m, choisi.id), note: duServeur(ref(`opt.${choisi.id}.note`), choisi.note) }));
  }
  ecrire($("notes-options"), ref("_joint", { parties: { liste: notes, sep: " · " } }));
  const d = decoupage();
  $("ligne-vad").hidden = d === "diarisation";
  $("ligne-diarisation").hidden = d === "vad";
}

// Un profil règle d'un coup le mode, les modèles et le faisceau ; toucher ensuite à un réglage repasse en « choix libre ».
let appliquantProfil = false;
function remplirProfils() {
  const sel = $("profil");
  sel.innerHTML = "";
  sel.append(ecrire(el("option", { value: "" }), ref("ui.profil.libre")));
  for (const p of CAT.profils) {
    sel.append(ecrire(el("option", { value: p.id, disabled: !p.dispo }),
      p.dispo ? champProfil(p, "libelle") : ref("ui.profil.indisponible", { libelle: champProfil(p, "libelle") })));
  }
  ecrireInfoProfil();
  remplirTableProfils();
}

function libelleOption(etape, mode, id) {
  const o = (CAT.etapes[etape][mode] || []).find((x) => x.id === id);
  return o ? duServeur(ref(`opt.${id}.libelle`), o.libelle) : id;
}

// libellé, matériel ou note d'un profil
const champProfil = (p, champ) => duServeur(ref(`profil.${p.id}.${champ}`), p[champ]);
const cellule = (tag, contenu) => ecrire(el(tag), contenu);

function remplirTableProfils() {
  const t = $("table-profils");
  t.innerHTML = "";
  t.append(el("tr", {}, ...["ui.table.profil", "ui.table.machine", "ui.table.transcription", "ui.table.decodage",
    "ui.table.etat"].map((cle) => cellule("th", ref(cle)))));
  for (const p of CAT.profils) {
    const r = p.reglages, conseille = p.id === CAT.profil_conseille;
    t.append(el("tr", { class: [conseille ? "conseille" : "", p.dispo ? "" : "indispo"].join(" ").trim() },
      cellule("td", champProfil(p, "libelle")), cellule("td", champProfil(p, "materiel")),
      cellule("td", libelleOption("asr", r.mode, r.asr)),
      cellule("td", r.beam_size > 1 ? ref("ui.table.faisceau", { n: r.beam_size }) : ref("ui.table.une_hypothese")),
      cellule("td", p.dispo ? ref(conseille ? "ui.table.conseille" : "ui.table.disponible")
        : ref("ui.table.indisponible", { motif: duServeur(p.motif_i18n, p.motif) }))));
  }
}

function texteMachine() {
  const m = CAT.materiel;
  return ref("ui.machine", { coeurs: m.coeurs || "?", ram: m.ram_go ? Math.round(m.ram_go) : "?",
    gpu: m.vram_go ? ref("ui.machine.gpu", { go: Math.round(m.vram_go) }) : ref("ui.machine.sans_gpu"),
    profil: champProfil(CAT.profils.find((p) => p.id === CAT.profil_conseille), "libelle") });
}

// ligne « machine détectée », suivie du détail du profil appliqué
function ecrireInfoProfil(p) {
  const detail = p ? [el("br"), cellule("b", champProfil(p, "libelle")), cellule("span",
    ref("ui.profil.detail", { materiel: champProfil(p, "materiel"), note: champProfil(p, "note") }))] : [];
  $("info-profil").replaceChildren(cellule("span", texteMachine()), ...detail);
}

function appliquerProfil() {
  const p = CAT.profils.find((x) => x.id === $("profil").value);
  ecrireInfoProfil();
  if (!p) return;
  appliquantProfil = true;
  document.querySelector(`input[name=mode][value=${p.reglages.mode}]`).checked = true;
  remplirSelects();
  for (const e of ETAPES) if (p.reglages[e]) $(e).value = p.reglages[e];
  $("beam_size").value = String(p.reglages.beam_size);
  remplirSelects();
  appliquantProfil = false;
  ecrireInfoProfil(p);
}

async function init() {
  await I18N_PRET;
  CAT = await api("/api/catalogue");
  chargerTermes();
  ecrire($("version"), ref("ui.version",
    { version: CAT.version, systeme: { linux: "Linux", win32: "Windows", darwin: "macOS" }[CAT.plateforme] || CAT.plateforme }));
  const gpu = CAT.modes.gpu;
  const radioGpu = document.querySelector("input[name=mode][value=gpu]");
  radioGpu.disabled = !gpu.dispo;
  ecrire($("info-gpu"), ref(gpu.dispo ? "ui.gpu.detecte" : "ui.gpu.indisponible", { motif: duServeur(gpu.motif_i18n, gpu.motif) }));
  for (const [code, nom] of Object.entries(CAT.langues)) {
    $("langues").append(el("label", {}, el("input", { type: "checkbox", value: code, checked: CAT.langues_defaut.includes(code) }),
      cellule("span", ref("ui.langue_code", { langue: duServeur(ref(`langue.${code}`), nom), code }))));
  }
  const OBLIG = CAT.categories_obligatoires || [];
  for (const [code, desc] of Object.entries(CAT.categories)) {
    // âge et date ne se décochent pas (P1.33) : un âge ou une date de naissance identifie dans un petit village
    const obl = OBLIG.includes(code);
    const description = duServeur(ref(`cat.${code}.desc`), desc);
    const etiquette = el("label", {},
      el("input", { type: "checkbox", value: code, checked: obl || CAT.categories_defaut.includes(code), disabled: obl }),
      el("span", {}, cellule("span", duServeur(ref(`cat.${code}.nom`), code)),
        cellule("small", obl ? ref("ui.cat.obligatoire", { description }) : description)));
    $("categories").append(obl ? titrer(etiquette, "ui.cat.obligatoire_titre") : etiquette);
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
  ecrire($("resume-reglages"), ref("ui.resume", { profil: p ? champProfil(p, "libelle") : ref("ui.resume.libre"),
    langues: c.langues.join(", "), n: c.categories.length }));
}

$("enregistrer").addEventListener("click", async () => {
  $("erreur").hidden = true;
  try {
    const { source, cible, ...reglages } = config();
    verifier(reglages);
    CAT.reglages = (await api("/api/reglages", reglages)).reglages;
    sauver(config());
    location.hash = "";
  } catch (e) { montrerErreur(e); }
});
$("annuler-reglages").addEventListener("click", () => { location.hash = ""; location.reload(); });

function montrerErreur(e) { ecrire($("erreur"), contenuErreur(e)); $("erreur").hidden = false; }

function verifier(c) {
  if (!c.langues.length) throw erreurUI("ui.err.langue");
  if (!(c.seuil_confiance >= 0 && c.seuil_confiance <= 1)) throw erreurUI("ui.err.seuil");
  if (!(c.duree_min_s >= 0 && c.duree_min_s <= 30)) throw erreurUI("ui.err.duree");
}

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
  $("fichiers").disabled = $("choisir-fichiers").disabled = true;
  $("depot-erreur").hidden = true;
  const refus = [];
  let n = 0, dossier = null;
  for (const [i, f] of fichiers.entries()) {
    ecrire($("depot-etat"), ref("ui.depot.envoi", { i: i + 1, n: fichiers.length, fichier: f.name }));
    const ext = f.name.slice(f.name.lastIndexOf(".")).toLowerCase();
    if (!CAT.extensions.includes(ext)) { refus.push(ref("ui.depot.refus_format", { fichier: f.name })); continue; }
    try {
      const r = await fetch(`/api/deposer?lot=${encodeURIComponent(lot)}&nom=${encodeURIComponent(f.name)}`,
        { method: "POST", headers: { "X-Jeton": JETON, "Content-Type": "application/octet-stream" }, body: f });
      dossier = (await reponse(r)).dossier;
      n++;
    } catch (e) { refus.push(ref("ui.depot.refus", { fichier: f.name, erreur: contenuErreur(e) })); }
  }
  depotEnCours = false;
  $("go").disabled = false;
  $("fichiers").disabled = $("choisir-fichiers").disabled = false;
  $("fichiers").value = "";
  const bilan = ref("ui.depot.bilan", { n, lot });
  ecrire($("depot-etat"), bilan);
  if (dossier) {
    $("source").value = dossier;
    ecrire($("info-source"), bilan);
    const defaut = (CAT.dossiers_defaut || {}).cible;              // une cible par lot
    if (defaut) $("cible").value = defaut.replace(/[^/]*$/, "") + lot;
  }
  if (refus.length) {
    ecrire($("depot-erreur"), ref("_joint", { parties: { liste: refus, sep: "\n" } }));
    $("depot-erreur").hidden = false;
  }
}

function preparerDepot() {
  if (!CAT.depot) return;
  $("lot").value = nomDeLot();
  $("fichiers").setAttribute("accept", CAT.extensions.join(","));
  $("fichiers").addEventListener("change", () => deposer([...$("fichiers").files]));
  $("choisir-fichiers").addEventListener("click", () => $("fichiers").click());
  const z = $("zone-depot");
  z.addEventListener("dragover", (e) => { e.preventDefault(); z.classList.add("survol"); });
  z.addEventListener("dragleave", () => z.classList.remove("survol"));
  z.addEventListener("drop", (e) => { e.preventDefault(); z.classList.remove("survol"); deposer([...e.dataTransfer.files]); });
  // un fichier lâché à côté de la zone ne doit pas remplacer la page
  ["dragover", "drop"].forEach((t) => window.addEventListener(t, (e) => e.preventDefault()));
}

// ---------- liste de termes à bannir du site (P1.38), réglée dans la vue administrateur ----------
async function chargerTermes() {
  try { $("termes").value = (await api("/api/termes")).texte; } catch (e) { ecrire($("termes-etat"), contenuErreur(e)); }
}
$("termes-enregistrer").addEventListener("click", async () => {
  const etat = $("termes-etat");
  try {
    const r = await api("/api/termes", { texte: $("termes").value });
    ecrire(etat, r.n ? ref(r.n > 1 ? "ui.termes.enregistres" : "ui.termes.enregistre", { n: r.n }) : ref("ui.termes.vide"));
  } catch (e) { ecrire(etat, ref("ui.termes.refus", { erreur: contenuErreur(e) })); }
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
    if (!c.source || !c.cible) throw erreurUI("ui.err.dossiers");
    verifier(c);
    await api("/api/lancer", c);
    sauver(c);
    afficherProgression();
    suivre();
  } catch (e) { montrerErreur(e); }
});

function afficherProgression() {
  dernierEtat = null;
  ecrire($("p-titre"), ref("ui.prog.en_cours"));
  $("formulaire").hidden = true;
  $("progression").hidden = false;
  $("retour").hidden = true;
  $("ouvrir-validation").hidden = true;
  $("arreter").hidden = false;
  $("p-erreur").hidden = true;
}

let minuterie = null, dernierEtat = null;

function rendreEtat(s) {
  dernierEtat = s;
  $("p-etape").textContent = `${s.etape} / ${s.n_etapes}`;
  $("p-global").textContent = `${Math.floor(s.pct_global)} %`;
  $("p-barre").style.width = `${s.pct_global}%`;
  $("p-barre-etape").style.width = `${s.pct_etape}%`;
  ecrire($("p-etape-libelle"), s.etape_cle ? duServeur(ref(`etape.${s.etape_cle}`), s.etape_libelle) : s.etape_libelle);
  $("p-fichier").textContent = s.fichier ? `— ${s.fichier}` : "";
  $("p-ecoule").textContent = duree(s.ecoule_s);
  $("p-restant").textContent = s.restant_s === null ? "–" : duree(s.restant_s);
  const j = $("p-journal");
  const enBas = j.scrollTop + j.clientHeight >= j.scrollHeight - 5;
  j.textContent = s.journal.map((ligne, i) => {
    const [heure, r] = (s.journal_i18n || [])[i] || [];
    return r && connu(r.cle) ? `${heure} ${valeur(r)}` : ligne;
  }).join("\n");
  if (enBas) j.scrollTop = j.scrollHeight;
  if (s.statut === "termine") ecrire($("p-titre"), ref("ui.prog.termine"));
  else if (s.statut === "erreur" || s.statut === "arrete") {
    ecrire($("p-titre"), ref(s.statut === "erreur" ? "ui.prog.erreur" : "ui.prog.arrete"));
    if (s.erreur) { ecrire($("p-erreur"), duServeur(s.erreur_i18n, s.erreur)); $("p-erreur").hidden = false; }
  }
}
AU_CHANGEMENT.push(() => { if (dernierEtat) rendreEtat(dernierEtat); });

function suivre() {
  clearInterval(minuterie);
  const tic = async () => {
    let s;
    try { s = await api("/api/etat"); } catch (e) { return; }
    rendreEtat(s);
    if (s.statut === "termine") {
      clearInterval(minuterie);
      $("arreter").hidden = true;
      $("ouvrir-validation").hidden = false;
      $("ouvrir-validation").onclick = () => { location.href = lienValidation(s.cible); };
      setTimeout(() => { location.href = lienValidation(s.cible); }, 1500);   // la page de validation s'ouvre d'elle-même
    } else if (s.statut === "erreur" || s.statut === "arrete") {
      clearInterval(minuterie);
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
let exCible = null, exChemin = null, exBilan = "";
document.querySelectorAll("[data-parcourir]").forEach((b) => b.addEventListener("click", () => {
  exCible = b.dataset.parcourir;
  ecrire($("ex-titre"), ref(exCible === "source" ? "ui.ex.source" : "ui.ex.cible"));
  ouvrirDossier($(exCible).value.trim() || "");
  $("explorateur").showModal();
}));

async function ouvrirDossier(chemin) {
  let d;
  try { d = await api(`/api/ls?chemin=${encodeURIComponent(chemin)}`); }
  catch (e) { d = await api("/api/ls?chemin="); d.erreur = contenuErreur(e); }
  $("ex-racines").innerHTML = "";
  for (const r of d.racines) $("ex-racines").append(ecrire(el("button", { onclick: () => ouvrirDossier(r.chemin) }),
    duServeur(r.i18n, r.nom)));
  const liste = $("ex-liste");
  liste.innerHTML = "";
  if (d.erreur) liste.append(ecrire(el("div", { class: "erreur" }), d.erreur));
  exChemin = d.chemin || null;
  ecrire($("ex-chemin"), exChemin || ref("ui.ex.depart"));
  exBilan = exChemin ? ref(d.existe_manifeste ? "ui.ex.audio_traite" : "ui.ex.audio", { n: d.n_audio }) : "";
  ecrire($("ex-audio"), exBilan);
  $("ex-remonter").disabled = !d.parent;
  $("ex-remonter").onclick = () => ouvrirDossier(d.parent);
  for (const s of d.dossiers || []) liste.append(el("div", { class: "dossier", onclick: () => ouvrirDossier(s.chemin) }, "📁 " + s.nom));
  if (exChemin && !(d.dossiers || []).length) liste.append(ecrire(el("p", { class: "note" }), ref("ui.ex.vide")));
  $("ex-choisir").disabled = !exChemin;
}
$("ex-annuler").addEventListener("click", () => $("explorateur").close());
$("ex-choisir").addEventListener("click", () => {
  if (exChemin) {
    $(exCible).value = exChemin;
    if (exCible === "source") ecrire($("info-source"), exBilan);
  }
  $("explorateur").close();
});

init().catch(montrerErreur);
