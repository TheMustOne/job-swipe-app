"""Robot à offres : récupère chaque jour les offres de plusieurs sources,
les normalise, fusionne les doublons et écrit data/jobs.json + data/rapport.json.

Lancé par GitHub Actions (.github/workflows/robot.yml). Réglages : config/recherches.yaml.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
import yaml

RACINE = Path(__file__).resolve().parent.parent
CONFIG = RACINE / "config" / "recherches.yaml"
DATA = RACINE / "data"
JOBS = DATA / "jobs.json"
RAPPORT = DATA / "rapport.json"

TEMPS_MAX_S = 38 * 60  # garde une marge sous le timeout du workflow
DEBUT = time.time()
MAINTENANT = datetime.now(timezone.utc)

RE_VIE = re.compile(r"\bV\.?I\.?E\b|\bVIE\b|(?i:volontariat international)")
RE_STAGE = re.compile(
    r"\b(intern|internship|stage|stagiaire|pr[aá]cticas|practicante|becari[oa]|trainee|"
    r"praktikum|werkstudent|working student|tirocinio|est[aá]gio|estagi[aá]rio)\b",
    re.I,
)
RE_ALTERNANCE = re.compile(r"\b(alternance|apprenti|apprentissage)\b", re.I)


# ---------- utilitaires ----------

def temps_restant() -> float:
    return TEMPS_MAX_S - (time.time() - DEBUT)


def norm(txt: str) -> str:
    txt = unicodedata.normalize("NFKD", str(txt or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", txt.lower()).strip()


def ident(titre: str, entreprise: str, pays: str) -> str:
    cle = f"{norm(titre)}|{norm(entreprise)}|{norm(pays)}"
    return hashlib.sha1(cle.encode()).hexdigest()[:16]


def texte(v) -> str:
    if v is None:
        return ""
    s = str(v)
    return "" if s.lower() in ("nan", "none", "nat") else s.strip()


def contrat(titre: str, desc: str, job_type: str) -> str:
    t = f"{titre} {desc[:1500]}"
    if RE_VIE.search(t):
        return "vie"
    if RE_ALTERNANCE.search(titre):
        return "alternance"
    if "intern" in job_type.lower() or RE_STAGE.search(titre):
        return "stage"
    return "cdi"


def trop_senior(titre: str, motifs: list[str]) -> bool:
    t = f" {titre.lower()} "
    return any(m.lower() in t for m in motifs)


# ---------- sources ----------

def source_jobspy(cfg: dict, premier_run: bool, rapport: dict) -> list[dict]:
    try:
        from jobspy import scrape_jobs
    except ImportError:
        rapport["erreurs"].append("jobspy non installé")
        return []

    reg = cfg["reglages"]
    heures = reg["heures_max_premier_run"] if premier_run else reg["heures_max"]
    domaines = cfg["domaines"]
    zones = sorted(cfg["zones"], key=lambda z: -z.get("poids", 1))

    # Ordre : zones les plus attirantes et domaines prioritaires d'abord.
    plan = []
    for z in zones:
        for nom_d, d in sorted(domaines.items(), key=lambda kv: -kv[1].get("priorite", 1)):
            plan.append((z, nom_d, d))

    offres: list[dict] = []

    # 1) Stages d'abord (priorité de Mustapha).
    stage = cfg.get("stage") or {}
    for z in zones:
        if not stage or temps_restant() < 60:
            break
        q = stage.get(z.get("langue", ["en"])[0]) or stage["en"]
        if z.get("indeed"):
            # Indeed n'accepte pas job_type et hours_old ensemble : les doublons sont fusionnés plus bas.
            offres += appel_jobspy(
                scrape_jobs, rapport, f"indeed stage {z['lieu']}",
                site_name=["indeed"], search_term=q, location=z["lieu"], country_indeed=z["indeed"],
                job_type="internship", results_wanted=reg["resultats_par_recherche"],
                description_format="markdown", zone=z, domaine="stage",
            )
        offres += appel_jobspy(
            scrape_jobs, rapport, f"linkedin stage {z['lieu']}",
            site_name=["linkedin"], search_term=q, location=z["lieu"], job_type="internship",
            results_wanted=reg["resultats_linkedin"], hours_old=heures,
            linkedin_fetch_description=True, description_format="markdown", zone=z, domaine="stage",
        )
        time.sleep(reg["pause_linkedin_s"])

    # 2) Emplois par domaine.
    for z, nom_d, d in plan:
        if temps_restant() < 60:
            rapport["erreurs"].append("temps écoulé : recherches restantes reportées")
            break
        langues = z.get("langue", ["en"])
        # Indeed : une requête par langue.
        if z.get("indeed"):
            for lg in langues:
                q = d.get(lg) or d["en"]
                offres += appel_jobspy(
                    scrape_jobs, rapport, f"indeed {z['lieu']} {nom_d} {lg}",
                    site_name=["indeed"], search_term=q, location=z["lieu"],
                    country_indeed=z["indeed"], results_wanted=reg["resultats_par_recherche"],
                    hours_old=heures, description_format="markdown", zone=z, domaine=nom_d,
                )
        # LinkedIn : première langue seulement, avec une pause (site le plus restrictif).
        offres += appel_jobspy(
            scrape_jobs, rapport, f"linkedin {z['lieu']} {nom_d}",
            site_name=["linkedin"], search_term=d.get(langues[0]) or d["en"], location=z["lieu"],
            results_wanted=reg["resultats_linkedin"], hours_old=heures,
            linkedin_fetch_description=True, description_format="markdown", zone=z, domaine=nom_d,
        )
        time.sleep(reg["pause_linkedin_s"])
    return offres


def appel_jobspy(scrape_jobs, rapport: dict, etiquette: str, zone: dict, domaine: str, **kwargs) -> list[dict]:
    try:
        df = scrape_jobs(**kwargs)
    except Exception as e:  # une source qui échoue ne bloque pas les autres
        rapport["erreurs"].append(f"{etiquette}: {type(e).__name__}: {str(e)[:160]}")
        return []
    res = []
    for row in df.to_dict("records"):
        site = texte(row.get("site")) or "jobspy"
        res.append({
            "titre": texte(row.get("title")),
            "entreprise": texte(row.get("company")),
            "lieu": texte(row.get("location")) or zone["lieu"],
            "pays": zone["lieu"],
            "continent": zone["continent"],
            "poids_zone": zone.get("poids", 1),
            "domaine": domaine,
            "date": texte(row.get("date_posted")),
            "url": texte(row.get("job_url_direct")) or texte(row.get("job_url")),
            "url_annonce": texte(row.get("job_url")),
            "type": texte(row.get("job_type")),
            "teletravail": bool(row.get("is_remote")) if texte(row.get("is_remote")) else None,
            "salaire": salaire(row),
            "description": texte(row.get("description")),
            "niveau": texte(row.get("job_level")),
            "source": site,
        })
    for o in res:
        rapport["par_source"][o["source"]] = rapport["par_source"].get(o["source"], 0) + 1
    return res


def salaire(row: dict) -> str:
    mn, mx, cur, itv = (texte(row.get(k)) for k in ("min_amount", "max_amount", "currency", "interval"))
    if not mn and not mx:
        return ""
    def f(x):
        try:
            return f"{float(x):,.0f}".replace(",", " ")
        except ValueError:
            return x
    rng = f"{f(mn)}–{f(mx)}" if mn and mx else f(mn or mx)
    return f"{rng} {cur} / {itv}".strip(" /")


def source_ats(cfg: dict, rapport: dict) -> list[dict]:
    """Pages carrières via les API publiques Greenhouse, Lever et Ashby."""
    offres = []
    for e in cfg.get("entreprises") or []:
        try:
            if e["ats"] == "greenhouse":
                r = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{e['id']}/jobs?content=true", timeout=30)
                r.raise_for_status()
                items = [{"titre": j["title"], "lieu": (j.get("location") or {}).get("name", ""),
                          "url": j["absolute_url"], "date": j.get("updated_at", "")[:10],
                          "description": re.sub(r"<[^>]+>", " ", requests.utils.unquote(j.get("content", "")))}
                         for j in r.json().get("jobs", [])]
            elif e["ats"] == "lever":
                r = requests.get(f"https://api.lever.co/v0/postings/{e['id']}?mode=json", timeout=30)
                r.raise_for_status()
                items = [{"titre": j["text"], "lieu": (j.get("categories") or {}).get("location", ""),
                          "url": j["hostedUrl"],
                          "date": datetime.fromtimestamp(j.get("createdAt", 0) / 1000, timezone.utc).strftime("%Y-%m-%d"),
                          "description": j.get("descriptionPlain", "")} for j in r.json()]
            elif e["ats"] == "ashby":
                r = requests.get(f"https://api.ashbyhq.com/posting-api/job-board/{e['id']}", timeout=30)
                r.raise_for_status()
                items = [{"titre": j["title"], "lieu": j.get("location", ""), "url": j["jobUrl"],
                          "date": j.get("publishedAt", "")[:10], "description": j.get("descriptionPlain", "")}
                         for j in r.json().get("jobs", [])]
            else:
                continue
        except (TypeError, KeyError, AttributeError):
            rapport["erreurs"].append(f"ats {e.get('nom')}: identifiant introuvable ({e['ats']}:{e['id']})")
            continue
        except Exception as ex:
            rapport["erreurs"].append(f"ats {e.get('nom')}: {type(ex).__name__}: {str(ex)[:160]}")
            continue
        mots = [m.lower() for m in cfg.get("domaine_titres", [])]
        items = [it for it in items if any(m in f" {it['titre'].lower()} " for m in mots)]
        for it in items:
            it.update({"entreprise": e["nom"], "pays": it["lieu"], "continent": "", "poids_zone": 2,
                       "domaine": "", "url_annonce": it["url"], "type": "", "teletravail": None,
                       "salaire": "", "source": f"carrieres:{e['nom']}"})
            offres.append(it)
        rapport["par_source"][f"carrieres:{e['nom']}"] = len(items)
    return offres


VIE_API = "https://api-mon-vie-via.businessfrance.fr/api/Offers/search"
NAV = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
VIE_ENTETES = [
    {"Content-Type": "application/json", "Accept": "application/json, text/plain, */*",
     "Accept-Language": "fr-FR,fr;q=0.9", "Origin": "https://mon-vie-via.businessfrance.fr",
     "Referer": "https://mon-vie-via.businessfrance.fr/offres/recherche", "User-Agent": NAV,
     "Sec-Fetch-Site": "same-site", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"},
    {"Content-Type": "application/json", "User-Agent": NAV},
]
CONTINENTS = {}  # rempli depuis la config (pays → continent / poids)


VIE_FICHIER = RACINE / "vie" / "vie.json"


def source_vie_fichier(rapport: dict) -> list[dict]:
    """VIE déposés par la tâche Claude (récupérés dans Chrome, car Business France bloque GitHub)."""
    if not VIE_FICHIER.exists():
        return []
    try:
        d = json.loads(VIE_FICHIER.read_text(encoding="utf-8"))
    except Exception as ex:
        rapport["erreurs"].append(f"vie.json illisible : {ex}")
        return []
    en_ligne = set(d.get("ids_en_ligne", []))
    offres = []
    for j in d.get("offres", {}).values():
        if en_ligne and j["id"] not in en_ligne:
            continue
        pays = j.get("pays", "")
        info = CONTINENTS.get(pays.lower(), {})
        url = f"https://mon-vie-via.businessfrance.fr/offres/{j['id']}"
        offres.append({
            "titre": j.get("titre", ""), "entreprise": j.get("entreprise", ""),
            "lieu": ", ".join(x for x in (j.get("ville", ""), pays) if x), "pays": pays,
            "continent": info.get("continent", ""), "poids_zone": info.get("poids", 2), "domaine": "vie",
            "date": j.get("publiee", ""), "url": url, "url_annonce": url, "type": j.get("type", "VIE"),
            "teletravail": bool(j.get("teletravail")),
            "salaire": f"{j['indemnite']} € / mois (indemnité)" if j.get("indemnite") else "",
            "duree_mois": j.get("duree_mois"), "description": j.get("description", ""),
            "source": "businessfrance", "contrat_force": "vie", "garder": True,
        })
    rapport["par_source"]["businessfrance"] = len(offres)
    rapport["vie_maj"] = d.get("maj", "")
    return offres


def source_vie(cfg: dict, rapport: dict) -> list[dict]:
    """Toutes les offres VIE/VIA de Business France, filtrées sur les mots-clés du profil."""
    mots = [m.lower() for m in cfg.get("vie_mots", [])]
    offres, skip, total = [], 0, None
    entetes = {"Content-Type": "application/json", "Origin": "https://mon-vie-via.businessfrance.fr",
               "Referer": "https://mon-vie-via.businessfrance.fr/", "User-Agent": "Mozilla/5.0"}
    while total is None or skip < total:
        corps = {"limit": 100, "skip": skip, "query": None, "activitySectorId": [], "missionsTypesIds": [],
                 "missionsDurations": [], "gerographicZones": [], "countriesIds": [], "studiesLevelId": [],
                 "companiesSizes": [], "specializationsIds": [], "entreprisesIds": [0], "missionStartDate": None}
        try:
            r = None
            for essai in VIE_ENTETES:
                r = requests.post(VIE_API, json=corps, headers=essai | entetes if essai.get("_fusion") else essai, timeout=40)
                rapport.setdefault("vie_statuts", []).append(r.status_code)
                if r.ok:
                    break
            r.raise_for_status()
            page = r.json()
        except Exception as ex:
            rapport["erreurs"].append(f"business france: {type(ex).__name__}: {str(ex)[:160]}")
            break
        total = page.get("count", 0)
        items = page.get("result", [])
        if not items:
            break
        skip += len(items)
        for j in items:
            titre = texte(j.get("missionTitle"))
            desc = "\n\n".join(x for x in (texte(j.get("missionDescription")), texte(j.get("missionProfile")),
                                            texte(j.get("organizationPresentation"))) if x)
            if not any(m in f" {titre} {desc} ".lower() for m in mots):
                continue
            pays = texte(j.get("countryNameEn")) or texte(j.get("countryName"))
            info = CONTINENTS.get(pays.lower(), {})
            offres.append({
                "titre": titre, "entreprise": texte(j.get("organizationName")),
                "lieu": ", ".join(x for x in (texte(j.get("cityNameEn")) or texte(j.get("cityName")), pays) if x),
                "pays": pays, "continent": info.get("continent", ""), "poids_zone": info.get("poids", 2),
                "domaine": "vie", "date": texte(j.get("startBroadcastDate"))[:10],
                "url": f"https://mon-vie-via.businessfrance.fr/offres/{j.get('id')}",
                "url_annonce": f"https://mon-vie-via.businessfrance.fr/offres/{j.get('id')}",
                "type": texte(j.get("missionType")), "teletravail": bool(j.get("teleworkingAvailable")),
                "salaire": f"{j['indemnite']} € / mois (indemnité)" if j.get("indemnite") else "",
                "duree_mois": j.get("missionDuration"), "description": desc,
                "source": "businessfrance", "contrat_force": "vie",
            })
    rapport["par_source"]["businessfrance"] = len(offres)
    rapport["vie_total_site"] = total
    return offres


# ---------- expérience demandée ----------

RE_EXP = [
    re.compile(r"(\d{1,2})\s*(?:\+|plus)?\s*(?:(?:-|to|–|à|a)\s*\d{1,2}\s*)?\+?\s*(?:years?|yrs?)(?:\s+of)?[^.\n]{0,40}?experience", re.I),
    re.compile(r"(?:minimum|at least|min\.?)\s*(?:of\s*)?(\d{1,2})\s*\+?\s*(?:years?|yrs?)", re.I),
    re.compile(r"(\d{1,2})\s*(?:\+|(?:-|à|a)\s*\d{1,2})?\s*ans?\s*(?:minimum\s*)?(?:d['’]|de\s+)?exp[ée]rience", re.I),
    re.compile(r"exp[ée]rience\s*(?:significative\s*|minimum\s*|minimale\s*|confirm[ée]e\s*)?(?:de|d['’])\s*(\d{1,2})\s*ans?\b", re.I),
    re.compile(r"(\d{1,2})\s*(?:\+|(?:-|a)\s*\d{1,2})?\s*años?\s*(?:de\s*)?experiencia", re.I),
    re.compile(r"experiencia\s*(?:m[ií]nima\s*)?(?:de|of)\s*(\d{1,2})\s*años", re.I),
]


def experience(desc: str) -> tuple[int | None, str]:
    """Nombre d'années d'expérience demandé (le plus petit trouvé) et la phrase qui le dit."""
    best, phrase = None, ""
    for rx in RE_EXP:
        for m in rx.finditer(desc or ""):
            n = int(m.group(1))
            if n > 15:
                continue
            if best is None or n < best:
                best = n
                debut = max(desc.rfind("\n", 0, m.start()), desc.rfind(". ", 0, m.start())) + 1
                fin = min([i for i in (desc.find("\n", m.end()), desc.find(". ", m.end())) if i != -1] or [len(desc)])
                phrase = re.sub(r"[*#\\]|\s+", " ", desc[debut:fin]).strip()[:160]
    return best, phrase


def rattraper_linkedin(offres: dict, rapport: dict, budget_s: float = 8 * 60) -> None:
    """Va chercher la description des offres LinkedIn restées vides (page publique de l'offre)."""
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return
    fin = time.time() + min(budget_s, max(0, temps_restant() - 30))
    faites = 0
    for o in offres.values():
        if time.time() > fin:
            break
        if "linkedin" not in o.get("sources", []) or len(o.get("description", "")) > 80 or o.get("desc_essais", 0) >= 3:
            continue
        m = re.search(r"/jobs/view/(?:[^/?]*-)?(\d{6,})", o.get("url_annonce", "") or o.get("url", ""))
        if not m:
            continue
        o["desc_essais"] = o.get("desc_essais", 0) + 1
        try:
            r = requests.get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{m.group(1)}",
                             headers={"User-Agent": NAV, "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8"}, timeout=20)
            if r.status_code == 429:
                rapport["erreurs"].append("linkedin rattrapage : limité (429), suite demain")
                break
            r.raise_for_status()
            soup = BeautifulSoup(r.text, "html.parser")
            bloc = soup.select_one(".show-more-less-html__markup") or soup.select_one(".description__text")
            if bloc:
                for br in bloc.find_all(["br", "li", "p"]):
                    br.insert_before("\n")
                o["description"] = re.sub(r"\n{3,}", "\n\n", bloc.get_text()).strip()
                faites += 1
            for crit in soup.select(".description__job-criteria-item"):
                h = crit.select_one(".description__job-criteria-subheader")
                v = crit.select_one(".description__job-criteria-text")
                if h and v and re.search(r"seniority|niveau", h.get_text(), re.I):
                    o["niveau"] = v.get_text(strip=True)
        except Exception as ex:
            rapport["erreurs"].append(f"linkedin rattrapage : {type(ex).__name__}")
        time.sleep(2.5)
    rapport["linkedin_descriptions_rattrapees"] = faites


# ---------- fusion ----------

def charger_existant() -> dict:
    if not JOBS.exists():
        return {}
    out = {}
    for ligne in JOBS.read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip().rstrip(",")
        if ligne in ("[", "]", ""):
            continue
        try:
            j = json.loads(ligne)
            out[j["id"]] = j
        except json.JSONDecodeError:
            pass
    return out


def deja_fait_recemment(heures: int = 12) -> bool:
    """Évite un 2e passage le même matin (planning GitHub + déclenchement par Claude)."""
    import os
    if os.environ.get("ROBOT_FORCE", "").lower() == "true" or not RAPPORT.exists():
        return False
    try:
        dernier = datetime.fromisoformat(json.loads(RAPPORT.read_text(encoding="utf-8"))["date"])
    except Exception:
        return False
    return MAINTENANT - dernier < timedelta(hours=heures)


def main() -> int:
    if deja_fait_recemment():
        print("Passage déjà fait il y a moins de 12 h : rien à faire.")
        return 0
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    reg = cfg["reglages"]
    DATA.mkdir(exist_ok=True)
    existant = charger_existant()
    premier_run = not existant
    rapport = {"date": MAINTENANT.isoformat(timespec="seconds"), "par_source": {}, "erreurs": []}

    for z in cfg["zones"]:
        CONTINENTS[z["lieu"].lower()] = {"continent": z["continent"], "poids": z.get("poids", 1)}
    # Descriptions LinkedIn manquantes d'abord : LinkedIn limite vite, mieux vaut passer avant les recherches.
    rattraper_linkedin(existant, rapport)
    vie = source_vie(cfg, rapport) or source_vie_fichier(rapport)
    for j in existant.values():
        if "businessfrance" in j.get("sources", []):
            j["garder"] = False  # redevient vrai si l'offre est toujours en ligne
    brutes = vie + source_ats(cfg, rapport) + source_jobspy(cfg, premier_run, rapport)
    rapport["brutes"] = len(brutes)

    exclus = [p.lower() for p in cfg.get("exclure_pays", [])]
    aujourd_hui = MAINTENANT.strftime("%Y-%m-%d")
    nouvelles = 0
    ecartees = 0
    for o in brutes:
        if not o["titre"] or not o["url"]:
            continue
        if trop_senior(o["titre"], cfg.get("exclure_titres", [])) or \
                any(p in f"{o['lieu']} {o['pays']}".lower() for p in exclus):
            ecartees += 1
            continue
        o["description"] = o["description"][: reg["description_max"]]
        o["contrat"] = o.pop("contrat_force", None) or contrat(o["titre"], o["description"], o["type"])
        o["id"] = ident(o["titre"], o["entreprise"], o["pays"])
        if o["id"] in existant:
            ancien = existant[o["id"]]
            if o.get("garder"):
                ancien["garder"] = True
            sources = set(ancien.get("sources", [])) | {o["source"]}
            ancien["sources"] = sorted(sources)
            if len(o["description"]) > len(ancien.get("description", "")):
                ancien["description"] = o["description"]
            if "linkedin" not in o["url"] and "indeed" not in o["url"]:
                ancien["url"] = o["url"]  # préfère le lien direct entreprise
            continue
        o["sources"] = [o.pop("source")]
        o["vu_le"] = aujourd_hui
        existant[o["id"]] = o
        nouvelles += 1

    for j in existant.values():
        j["description"] = j.get("description", "")[: reg["description_max"]]
        j["exp_ans"], j["exp_texte"] = experience(j["description"])

    limite = (MAINTENANT - timedelta(days=reg["jours_conserves"])).strftime("%Y-%m-%d")
    garde = [j for j in existant.values() if j.get("vu_le", aujourd_hui) >= limite or j.get("garder")]
    garde.sort(key=lambda j: (j.get("vu_le", ""), j.get("poids_zone", 1)), reverse=True)

    with JOBS.open("w", encoding="utf-8") as f:
        f.write("[\n")
        f.write(",\n".join(json.dumps(j, ensure_ascii=False) for j in garde))
        f.write("\n]\n")

    # Fichiers pour l'app : cartes légères (chargées d'abord) + descriptions en 16 morceaux
    # (chargées en arrière-plan, morceau = 1er caractère de l'id).
    publie = DATA / "app"
    (publie / "desc").mkdir(parents=True, exist_ok=True)
    with (publie / "cards.json").open("w", encoding="utf-8") as f:
        f.write("[\n")
        f.write(",\n".join(json.dumps({k: v for k, v in j.items() if k != "description"} |
                                      {"extrait": j.get("description", "")[:280]}, ensure_ascii=False)
                           for j in garde))
        f.write("\n]\n")
    morceaux: dict[str, dict] = {c: {} for c in "0123456789abcdef"}
    for j in garde:
        morceaux[j["id"][0]][j["id"]] = j.get("description", "")
    for c, contenu in morceaux.items():
        (publie / "desc" / f"{c}.json").write_text(json.dumps(contenu, ensure_ascii=False), encoding="utf-8")

    rapport.update({"nouvelles": nouvelles, "ecartees": ecartees, "total_flux": len(garde),
                    "par_contrat": {c: sum(1 for j in garde if j.get("vu_le") == aujourd_hui and j["contrat"] == c)
                                    for c in ("stage", "vie", "cdi", "alternance")},
                    "duree_min": round((time.time() - DEBUT) / 60, 1)})
    RAPPORT.write_text(json.dumps(rapport, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in rapport.items() if k != "erreurs"}, ensure_ascii=False, indent=2))
    print(f"{len(rapport['erreurs'])} erreur(s) — voir data/rapport.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
