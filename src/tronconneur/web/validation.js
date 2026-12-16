// Page de validation : écoute des tronçons jugés anonymisés, décision valide / invalide, bascule des fichiers.
const $ = (id) => document.getElementById(id);
const CIBLE = PARAMS.get("cible") || "";
// Nom de l'écouteur, gardé sur ce navigateur : la double écoute du repêchage compte des écouteurs distincts.
window.addEventListener("DOMContentLoaded", () => {
  const c = document.getElementById("ecouteur");
  if (c) { c.value = localStorage.getItem("tronconneur_ecouteur") || ""; c.addEventListener("change", () => localStorage.setItem("tronconneur_ecouteur", c.value.trim())); }
});
let DONNEES = null, ONGLET = null, COURANT = 0, VISIBLES = [];
const ECARTES = "__ecartes__";
const ECOUTEUR = () => ($("ecouteur") ? $("ecouteur").value.trim() : "");

function audioUrl(t) {
  return `/audio?t=${encodeURIComponent(JETON)}&cible=${encodeURIComponent(DONNEES.cible)}&f=${encodeURIComponent(t.fichier)}`;
}

const cellule = (tag, contenu, attrs) => ecrire(el(tag, attrs), contenu);
const montrerErreur = (e) => { ecrire($("erreur"), contenuErreur(e)); $("erreur").hidden = false; };
const nomLangue = (code) => duServeur(ref(`langue.${code}`), DONNEES.langues[code] || code);
const nomCategorie = (code) => duServeur(ref(`cat.${code}.nom`), code);
const nomSource = (code) => duServeur(ref(`source.${code}`), code);
// motif d'écart enregistré (« entite:personne », « confiance_asr_basse », « transcription:vide ») : sa forme affichée
function nomEcart(code) {
  const [famille, detail] = code.split(":");
  if (famille === "entite") return ref("ecart.entite", { categorie: nomCategorie(detail) });
  return duServeur(ref(`ecart.${code.replace(":", ".")}`), code);
}

async function charger() {
  await I18N_PRET;
  DONNEES = await api(`/api/troncons?cible=${encodeURIComponent(CIBLE)}`);
  $("cible").textContent = DONNEES.cible;
  $("retour-lancement").href = `lancement.html?t=${encodeURIComponent(JETON)}`;
  const langues = [...new Set(DONNEES.troncons.filter((t) => t.statut === "anonymise").map((t) => t.langue))].sort();
  if (!ONGLET || (ONGLET !== ECARTES && !langues.includes(ONGLET))) ONGLET = langues[0] || ECARTES;
  const o = $("onglets");
  o.innerHTML = "";
  for (const l of langues) {
    o.append(cellule("button", libelleOnglet(l),
      { class: ONGLET === l ? "actif" : "", "data-langue": l, onclick: () => { ONGLET = l; COURANT = 0; charger(); } }));
  }
  const nEc = DONNEES.troncons.filter((t) => t.statut !== "anonymise").length;
  o.append(cellule("button", ref("ui.val.onglet_ecartes", { n: nEc }),
    { class: ONGLET === ECARTES ? "actif" : "", onclick: () => { ONGLET = ECARTES; COURANT = 0; charger(); } }));
  compter();
  rendre();
}

function libelleOnglet(l) {
  const n = DONNEES.troncons.filter((t) => t.statut === "anonymise" && t.langue === l);
  return ref("ui.val.onglet", { langue: nomLangue(l), code: l, attente: n.filter((t) => !t.validation).length, total: n.length });
}

function compter() {
  document.querySelectorAll("#onglets button[data-langue]").forEach((b) => { ecrire(b, libelleOnglet(b.dataset.langue)); });
  const a = DONNEES.troncons.filter((t) => t.statut === "anonymise");
  const v = DONNEES.troncons.filter((t) => t.validation === "valide");           // retenus validés et écartés repêchés
  $("n-attente").textContent = a.filter((t) => !t.validation).length;
  $("n-valides").textContent = v.length;
  $("n-invalides").textContent = a.filter((t) => t.validation === "invalide").length;
  $("d-valides").textContent = duree(v.reduce((s, t) => s + (t.fin - t.debut), 0));
  $("n-ecartes").textContent = DONNEES.troncons.length - a.length;
}

function rendre() {
  const liste = $("liste");
  liste.innerHTML = "";
  const ecartes = ONGLET === ECARTES;
  VISIBLES = DONNEES.troncons.filter((t) => ecartes ? t.statut !== "anonymise" : (t.statut === "anonymise" && t.langue === ONGLET))
    .filter((t) => ecartes || !$("seulement-attente").checked || !t.validation);
  if (!VISIBLES.length) {
    liste.append(cellule("p", ref(ecartes ? "ui.val.aucun_ecarte" : "ui.val.aucun"), { class: "note" }));
    return;
  }
  COURANT = Math.min(COURANT, VISIBLES.length - 1);
  VISIBLES.forEach((t, i) => liste.append(carte(t, i, ecartes)));
  marquerCourant(false);
}

function carte(t, i, lectureSeule) {
  const d = (t.fin - t.debut).toFixed(1);
  const tete = el("div", { class: "tete" },
    el("span", {}, el("b", {}, t.nom), cellule("span", ref("ui.val.reperes", { duree: d, x: t.x, y: t.y })),
      t.locuteur !== null ? cellule("span", ref("ui.val.locuteur", { n: t.locuteur })) : "",
      t.mixte ? cellule("span", ref("ui.val.langue_appel", { code: t.langue_appel })) : ""),
    el("span", {}, cellule("span", ref("ui.val.confiance", { pct: Math.round(100 * t.confiance) })),
      t.validation ? cellule("span", ref(t.repeche ? "ui.val.repeche" : t.validation === "valide" ? "ui.val.valide" : "ui.val.invalide"),
        { class: "etiquette", style: "margin-left:8px" }) : "",
      t.controle ? cellule("span", ref(t.controle === "sans_identifiant" ? "ui.val.controle_sans" : "ui.val.controle_avec"),
        { class: "etiquette", style: "margin-left:8px" }) : ""));
  const a = el("audio", { controls: true, preload: "none", src: audioUrl(t) });
  a.addEventListener("play", () => { document.querySelectorAll("audio").forEach((x) => { if (x !== a) x.pause(); }); COURANT = i; marquerCourant(false); });
  const actions = el("div", { class: "actions" }, a);
  if (!lectureSeule) {
    actions.append(
      cellule("button", ref("ui.val.bouton_valide"), { class: "ok", onclick: () => decider(i, "valide") }),
      cellule("button", ref("ui.val.bouton_invalide"), { class: "ko", onclick: () => decider(i, "invalide") }),
      t.validation ? cellule("button", ref("ui.val.annuler"), { onclick: () => decider(i, "annuler") }) : "");
  }
  if (!lectureSeule && t.validation === "invalide") {
    // Motif de l'invalidation (P1.22) : posé après la décision, qui reste instantanée ; sert aux comptes par type d'identifiant.
    const choix = listeMotifs("ui.val.pourquoi", "ui.val.motif_invalidation");
    choix.value = t.motif_invalidation || "";
    choix.addEventListener("change", async () => {
      try {
        await api("/api/motif", { cible: DONNEES.cible, nom: t.nom, motif: choix.value });
        t.motif_invalidation = choix.value;
        $("erreur").hidden = true;
      } catch (e) { montrerErreur(e); }
    });
    actions.append(choix);
  }
  if (lectureSeule && t.repechable) {
    // Repêchage (P1.33) : tronçon écarté sans entité ou avec une seule entité « personne ». Il entre dans final/ quand deux
    // écouteurs DISTINCTS l'ont jugé sans identifiant ; un seul « avec identifiant » le maintient écarté. Réversible.
    actions.append(
      cellule("button", ref("ui.val.sans_identifiant"), { class: "ok", onclick: () => repecher(i, "sans_identifiant") }),
      cellule("button", ref("ui.val.avec_identifiant"), { class: "ko", onclick: () => repecher(i, "avec_identifiant") }),
      (t.repechage || []).length ? cellule("button", ref("ui.val.retirer"), { onclick: () => repecher(i, "annuler") }) : "");
  } else if (lectureSeule && t.a_controler) {
    // Écoute de contrôle d'un tronçon ÉCARTÉ (P1.24) : journalisée, aucun fichier ne bouge, le tronçon reste écarté.
    actions.append(
      cellule("button", ref("ui.val.sans_identifiant"), { class: "ok", onclick: () => controler(i, "sans_identifiant") }),
      cellule("button", ref("ui.val.avec_identifiant"), { class: "ko", onclick: () => controler(i, "avec_identifiant") }),
      t.controle ? cellule("button", ref("ui.val.annuler"), { onclick: () => controler(i, "annuler") }) : "");
    if (t.controle === "avec_identifiant") {
      const choix = listeMotifs("ui.val.quel", "ui.val.motif");
      choix.value = t.motif_controle || "";
      choix.addEventListener("change", async () => {
        try {
          await api("/api/controle", { cible: DONNEES.cible, nom: t.nom, decision: "avec_identifiant", motif: choix.value });
          t.motif_controle = choix.value;
          $("erreur").hidden = true;
        } catch (e) { montrerErreur(e); }
      });
      actions.append(choix);
    }
  }
  if (lectureSeule && t.repechable) {
    const avis = (t.repechage || []).map((x) => ref(x.decision === "sans_identifiant" ? "ui.val.avis_sans" : "ui.val.avis_avec",
      { auteur: x.auteur }));
    actions.append(cellule("span", avis.length ? ref("ui.val.avis", { avis: { liste: avis, sep: " ; " } }) : ref("ui.val.aucun_avis"),
      { class: "note" }));
  }
  const enfants = [tete, cellule("div", t.texte || ref("ui.val.vide"), { class: "texte" }), actions];
  if (lectureSeule) {
    const motifs = { liste: (t.motifs || []).map(nomEcart), sep: ", " };
    const ents = (t.entites || []).map((e) => ref("ui.val.entite",
      { categorie: nomCategorie(e.categorie), texte: e.texte, source: nomSource(e.source) }));
    enfants.push(cellule("p", ref(ents.length ? "ui.val.motif_entites" : "ui.val.motif_seul",
      { motifs, entites: { liste: ents, sep: " ; " }, code: t.langue }), { class: "note" }));
  }
  return el("div", { class: `troncon ${t.validation || ""}`, id: `c-${i}` }, ...enfants);
}

// liste des motifs d'invalidation : la valeur reste la clé enregistrée, seul le libellé est traduit
function listeMotifs(cleTitre, cleVide) {
  return titrer(el("select", { class: "motif" }, cellule("option", ref(cleVide), { value: "" }),
    ...Object.entries(DONNEES.motifs_invalidation || {}).map(([k, v]) =>
      cellule("option", duServeur(ref(`motif.${k}`), v), { value: k }))), cleTitre);
}

function marquerCourant(defiler = true) {
  document.querySelectorAll(".troncon.courant").forEach((c) => c.classList.remove("courant"));
  const c = $(`c-${COURANT}`);
  if (c) { c.classList.add("courant"); if (defiler) c.scrollIntoView({ block: "center", behavior: "smooth" }); }
}

async function decider(i, decision) {
  const t = VISIBLES[i];
  if (!t) return;
  $("erreur").hidden = true;
  try {
    const r = await api("/api/decision", { cible: DONNEES.cible, nom: t.nom, decision });
    t.validation = r.validation;
    t.fichier = r.fichier;
    const c = $(`c-${i}`);
    const neuve = carte(t, i, false);
    c.replaceWith(neuve);
    compter();
    if (decision !== "annuler") suivant(true);
    else { COURANT = i; marquerCourant(); }
  } catch (e) { montrerErreur(e); }
}

async function controler(i, decision) {
  const t = VISIBLES[i];
  if (!t || !t.a_controler) return;
  $("erreur").hidden = true;
  try {
    const r = await api("/api/controle", { cible: DONNEES.cible, nom: t.nom, decision });
    t.controle = r.controle || null;
    t.motif_controle = r.motif || "";
    $(`c-${i}`).replaceWith(carte(t, i, true));
    if (decision !== "annuler") suivant(true); else { COURANT = i; marquerCourant(); }
  } catch (e) { montrerErreur(e); }
}

async function repecher(i, decision) {
  const t = VISIBLES[i];
  if (!t || !t.repechable) return;
  $("erreur").hidden = true;
  if (!ECOUTEUR()) {
    ecrire($("erreur"), ref("ui.val.nom_requis"));
    $("erreur").hidden = false;
    return;
  }
  try {
    const r = await api("/api/repechage", { cible: DONNEES.cible, nom: t.nom, decision, auteur: ECOUTEUR() });
    t.repeche = r.repeche;
    t.validation = r.validation;
    t.fichier = r.fichier;
    t.repechage = r.repechage;
    $(`c-${i}`).replaceWith(carte(t, i, true));
    compter();
    if (decision !== "annuler") suivant(true); else { COURANT = i; marquerCourant(); }
  } catch (e) { montrerErreur(e); }
}

function audioCourant() { const c = $(`c-${COURANT}`); return c ? c.querySelector("audio") : null; }

function suivant(apresDecision = false) {
  document.querySelectorAll("audio").forEach((x) => x.pause());
  let j = COURANT + 1;
  if (apresDecision && $("seulement-attente").checked === false) {
    while (j < VISIBLES.length && (VISIBLES[j].validation || VISIBLES[j].controle)) j++;      // sauter ceux déjà décidés
  }
  if (j < VISIBLES.length) {
    COURANT = j;
    marquerCourant();
    if (apresDecision && $("auto").checked) { const a = audioCourant(); if (a) a.play().catch(() => {}); }
  }
}

document.addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT" || e.ctrlKey || e.metaKey || e.altKey) return;
  const k = e.key.toLowerCase();
  if (k === " ") { e.preventDefault(); const a = audioCourant(); if (a) (a.paused ? a.play() : a.pause()); }
  else if (k === "v" && ONGLET !== ECARTES) decider(COURANT, "valide");
  else if (k === "i" && ONGLET !== ECARTES) decider(COURANT, "invalide");
  else if (k === "u" && ONGLET !== ECARTES) decider(COURANT, "annuler");
  else if (ONGLET === ECARTES && (k === "v" || k === "i" || k === "u")) {
    const t = VISIBLES[COURANT], d = k === "v" ? "sans_identifiant" : k === "i" ? "avec_identifiant" : "annuler";
    if (t && t.repechable) repecher(COURANT, d); else controler(COURANT, d);
  }
  else if (k === "arrowdown" || k === "j") { e.preventDefault(); suivant(); }
  else if (k === "arrowup" || k === "k") { e.preventDefault(); if (COURANT > 0) { COURANT--; marquerCourant(); } }
});
$("consolider").addEventListener("click", async () => {
  const b = $("consolider"), e = $("consolide-etat");
  b.disabled = true;
  ecrire(e, ref("ui.val.conso_en_cours"));
  try {
    const r = await api("/api/consolider", { cible: DONNEES.cible });
    ecrire(e, ref("ui.val.conso_bilan", { n: r.n_troncons_valides, k: r.n_enregistrements, fusionnes: r.n_fusionnes,
      parole: r.refus.ecart_parole, jointures: r.refus.frontiere_entite, dossier: r.dossier }));
  } catch (err) { ecrire(e, ref("ui.val.conso_echec", { erreur: contenuErreur(err) })); }
  b.disabled = false;
});
$("seulement-attente").addEventListener("change", () => { COURANT = 0; rendre(); });

if (!CIBLE) I18N_PRET.then(() => { ecrire($("erreur"), ref("ui.val.sans_cible")); $("erreur").hidden = false; });
else charger().catch(montrerErreur);
