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

async function charger() {
  DONNEES = await api(`/api/troncons?cible=${encodeURIComponent(CIBLE)}`);
  $("cible").textContent = DONNEES.cible;
  $("dossier-final").textContent = "final/<langue>/";
  $("retour-lancement").href = `lancement.html?t=${encodeURIComponent(JETON)}`;
  const langues = [...new Set(DONNEES.troncons.filter((t) => t.statut === "anonymise").map((t) => t.langue))].sort();
  if (!ONGLET || (ONGLET !== ECARTES && !langues.includes(ONGLET))) ONGLET = langues[0] || ECARTES;
  const o = $("onglets");
  o.innerHTML = "";
  for (const l of langues) {
    o.append(el("button", { class: ONGLET === l ? "actif" : "", "data-langue": l, onclick: () => { ONGLET = l; COURANT = 0; charger(); } },
      libelleOnglet(l)));
  }
  const nEc = DONNEES.troncons.filter((t) => t.statut !== "anonymise").length;
  o.append(el("button", { class: ONGLET === ECARTES ? "actif" : "", onclick: () => { ONGLET = ECARTES; COURANT = 0; charger(); } },
    `Écartés par l'outil (consultation) · ${nEc}`));
  compter();
  rendre();
}

function libelleOnglet(l) {
  const n = DONNEES.troncons.filter((t) => t.statut === "anonymise" && t.langue === l);
  return `${DONNEES.langues[l] || l} (${l}) · ${n.filter((t) => !t.validation).length} à écouter / ${n.length}`;
}

function compter() {
  document.querySelectorAll("#onglets button[data-langue]").forEach((b) => { b.textContent = libelleOnglet(b.dataset.langue); });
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
    liste.append(el("p", { class: "note" }, ecartes ? "Aucun tronçon écarté." : "Aucun tronçon à afficher dans cet onglet."));
    return;
  }
  COURANT = Math.min(COURANT, VISIBLES.length - 1);
  VISIBLES.forEach((t, i) => liste.append(carte(t, i, ecartes)));
  marquerCourant(false);
}

function carte(t, i, lectureSeule) {
  const d = (t.fin - t.debut).toFixed(1);
  const tete = el("div", { class: "tete" },
    el("span", {}, el("b", {}, t.nom), ` · ${d} s · source x=${t.x}, tronçon ${t.y}`, t.locuteur !== null ? ` · locuteur ${t.locuteur}` : "",
      t.mixte ? ` · langue de l'appel : ${t.langue_appel}` : ""),
    el("span", {}, `confiance de transcription ${Math.round(100 * t.confiance)} %`,
      t.validation ? el("span", { class: "etiquette", style: "margin-left:8px" },
        t.repeche ? "repêché (deux écoutes)" : t.validation === "valide" ? "validé" : "invalidé") : "",
      t.controle ? el("span", { class: "etiquette", style: "margin-left:8px" },
        t.controle === "sans_identifiant" ? "contrôlé : sans identifiant" : "contrôlé : avec identifiant") : ""));
  const a = el("audio", { controls: true, preload: "none", src: audioUrl(t) });
  a.addEventListener("play", () => { document.querySelectorAll("audio").forEach((x) => { if (x !== a) x.pause(); }); COURANT = i; marquerCourant(false); });
  const actions = el("div", { class: "actions" }, a);
  if (!lectureSeule) {
    actions.append(
      el("button", { class: "ok", onclick: () => decider(i, "valide") }, "Valide"),
      el("button", { class: "ko", onclick: () => decider(i, "invalide") }, "Invalide"),
      t.validation ? el("button", { onclick: () => decider(i, "annuler") }, "Annuler") : "");
  }
  if (!lectureSeule && t.validation === "invalide") {
    // Motif de l'invalidation (P1.22) : posé après la décision, qui reste instantanée ; sert aux comptes par type d'identifiant.
    const choix = el("select", { class: "motif", title: "Pourquoi invalidé ?" },
      el("option", { value: "" }, "motif de l'invalidation…"),
      ...Object.entries(DONNEES.motifs_invalidation || {}).map(([k, v]) => el("option", { value: k }, v)));
    choix.value = t.motif_invalidation || "";
    choix.addEventListener("change", async () => {
      try {
        await api("/api/motif", { cible: DONNEES.cible, nom: t.nom, motif: choix.value });
        t.motif_invalidation = choix.value;
        $("erreur").hidden = true;
      } catch (e) { $("erreur").textContent = e.message; $("erreur").hidden = false; }
    });
    actions.append(choix);
  }
  if (lectureSeule && t.repechable) {
    // Repêchage (P1.33) : tronçon écarté sans entité ou avec une seule entité « personne ». Il entre dans final/ quand deux
    // écouteurs DISTINCTS l'ont jugé sans identifiant ; un seul « avec identifiant » le maintient écarté. Réversible.
    actions.append(
      el("button", { class: "ok", onclick: () => repecher(i, "sans_identifiant") }, "Sans identifiant"),
      el("button", { class: "ko", onclick: () => repecher(i, "avec_identifiant") }, "Avec identifiant"),
      (t.repechage || []).length ? el("button", { onclick: () => repecher(i, "annuler") }, "Retirer mon avis") : "");
  } else if (lectureSeule && t.a_controler) {
    // Écoute de contrôle d'un tronçon ÉCARTÉ (P1.24) : journalisée, aucun fichier ne bouge, le tronçon reste écarté.
    actions.append(
      el("button", { class: "ok", onclick: () => controler(i, "sans_identifiant") }, "Sans identifiant"),
      el("button", { class: "ko", onclick: () => controler(i, "avec_identifiant") }, "Avec identifiant"),
      t.controle ? el("button", { onclick: () => controler(i, "annuler") }, "Annuler") : "");
    if (t.controle === "avec_identifiant") {
      const choix = el("select", { class: "motif", title: "Quel identifiant ?" },
        el("option", { value: "" }, "motif…"),
        ...Object.entries(DONNEES.motifs_invalidation || {}).map(([k, v]) => el("option", { value: k }, v)));
      choix.value = t.motif_controle || "";
      choix.addEventListener("change", async () => {
        try {
          await api("/api/controle", { cible: DONNEES.cible, nom: t.nom, decision: "avec_identifiant", motif: choix.value });
          t.motif_controle = choix.value;
          $("erreur").hidden = true;
        } catch (e) { $("erreur").textContent = e.message; $("erreur").hidden = false; }
      });
      actions.append(choix);
    }
  }
  if (lectureSeule && t.repechable) {
    const avis = (t.repechage || []).map((x) => `${x.auteur} : ${x.decision === "sans_identifiant" ? "sans identifiant" : "avec identifiant"}`);
    actions.append(el("span", { class: "note" }, avis.length ? `Avis : ${avis.join(" ; ")}` : "Aucun avis : deux écouteurs distincts sont nécessaires."));
  }
  const enfants = [tete, el("div", { class: "texte" }, t.texte || "(transcription vide)"), actions];
  if (lectureSeule) {
    const motifs = (t.motifs || []).join(", ");
    const ents = (t.entites || []).map((e) => `${e.categorie} « ${e.texte} » (${e.source})`).join(" ; ");
    enfants.push(el("p", { class: "note" }, `Motif : ${motifs}${ents ? " — " + ents : ""} · langue ${t.langue}`));
  }
  return el("div", { class: `troncon ${t.validation || ""}`, id: `c-${i}` }, ...enfants);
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
  } catch (e) {
    $("erreur").textContent = e.message;
    $("erreur").hidden = false;
  }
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
  } catch (e) { $("erreur").textContent = e.message; $("erreur").hidden = false; }
}

async function repecher(i, decision) {
  const t = VISIBLES[i];
  if (!t || !t.repechable) return;
  $("erreur").hidden = true;
  if (!ECOUTEUR()) {
    $("erreur").textContent = "Indiquez votre nom en haut de la page : le repêchage exige deux écouteurs distincts.";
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
  } catch (e) { $("erreur").textContent = e.message; $("erreur").hidden = false; }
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
  e.textContent = "Consolidation en cours (chargement des modèles, une à deux minutes)…";
  try {
    const r = await api("/api/consolider", { cible: DONNEES.cible });
    e.textContent = `${r.n_troncons_valides} tronçons validés regroupés en ${r.n_enregistrements} enregistrements ` +
      `(${r.n_fusionnes} fusionnés ; refusés : ${r.refus.ecart_parole} écarts avec parole, ${r.refus.frontiere_entite} jointures révélant un identifiant). ` +
      `Résultat dans ${r.dossier}`;
  } catch (err) { e.textContent = "Échec : " + err.message; }
  b.disabled = false;
});
$("seulement-attente").addEventListener("change", () => { COURANT = 0; rendre(); });

if (!CIBLE) { $("erreur").textContent = "Aucune cible indiquée dans l'adresse."; $("erreur").hidden = false; }
else charger().catch((e) => { $("erreur").textContent = e.message; $("erreur").hidden = false; });
