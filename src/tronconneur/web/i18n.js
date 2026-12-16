// Langue de l'interface (indépendante de la langue des appels). Les textes sont dans i18n/<langue>.json.
// Traduction à l'affichage seulement : les valeurs échangées avec le serveur ne changent pas. Chaque élément garde sa clé
// (data-i18n…), de sorte qu'un changement de langue réécrit la page sans la recharger ni toucher à la saisie.
//
// Un « contenu » est une chaîne affichée telle quelle, ou une référence {cle, params} traduite ; un paramètre est à son
// tour un contenu, ou une liste {liste, sep}. Le serveur envoie ses messages sous la même forme.
const LANGUES_UI = { fr: "Français", pt: "Português", es: "Español", en: "English" };
const BALISE_LANG = { fr: "fr", pt: "pt-PT", es: "es-ES", en: "en" };
const CLE_LANGUE = "tronconneur.langue_interface";
const TEXTES = {};
const AU_CHANGEMENT = [];                  // rendus qui ne passent pas par data-i18n
let LANGUE = "fr";

const ref = (cle, params) => ({ cle, params });
const connu = (cle) => cle === "_joint" || Object.hasOwn(TEXTES.fr || {}, cle);
// texte venu du serveur : sa référence si on sait la traduire, sinon la chaîne française telle quelle
const duServeur = (r, brut) => (r && connu(r.cle) ? r : brut);

function valeur(v) {
  if (v === null || typeof v !== "object") return String(v);
  return v.liste ? v.liste.map(valeur).join(v.sep ?? ", ") : tr(v.cle, v.params);
}

function tr(cle, params = {}) {
  if (cle === "_joint") return valeur(params.parties);
  const modele = TEXTES[LANGUE]?.[cle] ?? TEXTES.fr?.[cle] ?? cle;
  // une seule passe : une valeur insérée (nom de fichier, transcription) n'est pas réinterprétée
  return modele.replace(/\{(\w+)\}/g, (m, k) => (Object.hasOwn(params, k) ? valeur(params[k]) : m));
}

// écrit un contenu dans un élément, qui le retraduira au prochain changement de langue
function ecrire(e, contenu) {
  delete e.dataset.i18n;
  delete e.dataset.i18nParams;
  if (contenu !== null && typeof contenu === "object") {
    e.dataset.i18n = contenu.cle;
    if (contenu.params) e.dataset.i18nParams = JSON.stringify(contenu.params);
    e.textContent = tr(contenu.cle, contenu.params);
  } else e.textContent = contenu;
  return e;
}

function titrer(e, cle) {
  e.dataset.i18nAttr = `title:${cle}`;
  e.title = tr(cle);
  return e;
}

// erreur à afficher : née dans la page (erreurUI) ou renvoyée par le serveur
function erreurUI(cle, params) {
  const e = new Error(tr(cle, params));
  e.ref = ref(cle, params);
  return e;
}
const contenuErreur = (e) => duServeur(e.ref, e.message);

function appliquerLangue() {
  document.documentElement.lang = BALISE_LANG[LANGUE];
  for (const e of document.querySelectorAll("[data-i18n]"))
    e.textContent = tr(e.dataset.i18n, e.dataset.i18nParams ? JSON.parse(e.dataset.i18nParams) : undefined);
  // texte mis en forme (<b>, <code>…) : il vient de nos seuls fichiers de langue et ne prend aucun paramètre
  for (const e of document.querySelectorAll("[data-i18n-html]")) e.innerHTML = tr(e.dataset.i18nHtml);
  for (const e of document.querySelectorAll("[data-i18n-attr]"))
    for (const paire of e.dataset.i18nAttr.split(" ")) {
      const [attribut, cle] = paire.split(":");
      e.setAttribute(attribut, tr(cle));
    }
  for (const rendre of AU_CHANGEMENT) rendre();
}

// choix mémorisé dans ce navigateur, sinon langue du navigateur si elle est proposée, sinon français
function langueInitiale() {
  let memoire = null;
  try { memoire = localStorage.getItem(CLE_LANGUE); } catch (e) { /* stockage indisponible */ }
  if (memoire && Object.hasOwn(LANGUES_UI, memoire)) return memoire;
  const navigateur = (navigator.language || "").slice(0, 2).toLowerCase();
  return Object.hasOwn(LANGUES_UI, navigateur) ? navigateur : "fr";
}

const I18N_PRET = Promise.all(Object.keys(LANGUES_UI).map(async (l) => {
  TEXTES[l] = await (await fetch(`i18n/${l}.json`)).json();
})).then(() => {
  LANGUE = langueInitiale();
  const choix = document.getElementById("langue-ui");
  for (const [code, nom] of Object.entries(LANGUES_UI)) choix.add(new Option(nom, code, false, code === LANGUE));
  choix.addEventListener("change", () => {
    LANGUE = choix.value;
    try { localStorage.setItem(CLE_LANGUE, LANGUE); } catch (e) { /* stockage indisponible */ }
    appliquerLangue();
    choix.blur();                        // sinon les raccourcis clavier de la validation iraient à la liste
  });
  appliquerLangue();
});
