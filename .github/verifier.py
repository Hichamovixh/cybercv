"""Contrôles du site statique, sans dépendance (Python 3.9+).

Lancer depuis la racine du dépôt :  python3 .github/verifier.py
Sortie 0 si tout va bien, 1 sinon, avec la liste des problèmes.
"""
from __future__ import annotations

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
PAGES = sorted([*RACINE.glob("*.html"), *RACINE.glob("*/index.html")])
# Pages dont la navigation passe par JavaScript (#apropos, #cv…) : leurs ancres ne sont pas des id.
ANCRES_JS = {"interactif.html"}
EXTERNE = ("http://", "https://", "mailto:", "tel:", "data:", "javascript:", "//")


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: set[str] = set()
        self.liens: list[tuple[str, str, int]] = []
        self.images_sans_alt: list[int] = []
        self.meta: dict[str, str] = {}
        self.lang = ""
        self.titre = False
        self.dans_script = False
        self.jsonld: list[str] = []
        self._tampon: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        ligne = self.getpos()[0]
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "html":
            self.lang = a.get("lang", "")
        if tag == "title":
            self.titre = True
        if tag == "meta":
            cle = a.get("name") or a.get("property")
            if cle:
                self.meta[cle] = a.get("content", "")
        if tag == "img" and "alt" not in a:
            self.images_sans_alt.append(ligne)
        for attr in ("href", "src"):
            if attr in a and tag in ("a", "link", "img", "script", "source", "video"):
                self.liens.append((attr, a[attr], ligne))
        if tag == "script" and a.get("type") == "application/ld+json":
            self.dans_script = True
            self._tampon = []

    def handle_endtag(self, tag):
        if tag == "script" and self.dans_script:
            self.jsonld.append("".join(self._tampon))
            self.dans_script = False

    def handle_data(self, data):
        if self.dans_script:
            self._tampon.append(data)


def verifier() -> list[str]:
    erreurs: list[str] = []
    for chemin in PAGES:
        nom = chemin.relative_to(RACINE).as_posix()
        p = Page()
        p.feed(chemin.read_text(encoding="utf-8"))
        if not p.lang:
            erreurs.append(f"{nom} : attribut lang manquant sur <html>")
        if not p.titre:
            erreurs.append(f"{nom} : <title> manquant")
        if "viewport" not in p.meta:
            erreurs.append(f"{nom} : meta viewport manquante")
        demo = nom.startswith("demo-")
        if demo and "noindex" not in p.meta.get("robots", ""):
            erreurs.append(f"{nom} : une démo doit rester en noindex")
        if not demo and not p.meta.get("description"):
            erreurs.append(f"{nom} : meta description manquante")
        for ligne in p.images_sans_alt:
            erreurs.append(f"{nom}:{ligne} : image sans attribut alt")
        for bloc in p.jsonld:
            try:
                json.loads(bloc)
            except json.JSONDecodeError as e:
                erreurs.append(f"{nom} : JSON-LD invalide ({e})")
        for attr, cible, ligne in p.liens:
            if not cible or "${" in cible or cible.startswith(EXTERNE):
                continue
            if cible.startswith("#"):
                if nom not in ANCRES_JS and len(cible) > 1 and cible[1:] not in p.ids:
                    erreurs.append(f"{nom}:{ligne} : ancre {cible} sans id correspondant")
                continue
            chemin_cible = cible.split("#")[0].split("?")[0]
            if not chemin_cible:
                continue
            fichier = (RACINE / chemin_cible.lstrip("/")) if chemin_cible.startswith("/") else (chemin.parent / chemin_cible)
            if fichier.is_dir():
                fichier = fichier / "index.html"
            if not fichier.exists():
                erreurs.append(f"{nom}:{ligne} : {attr}=\"{cible}\" introuvable")

    sitemap = RACINE / "sitemap.xml"
    if sitemap.exists():
        for url in re.findall(r"<loc>(.*?)</loc>", sitemap.read_text(encoding="utf-8")):
            chemin = re.sub(r"^https?://[^/]+/?", "", url) or "index.html"
            if chemin.endswith("/"):
                chemin += "index.html"
            if not (RACINE / chemin).exists():
                erreurs.append(f"sitemap.xml : {url} ne correspond à aucun fichier")
    return erreurs


if __name__ == "__main__":
    problemes = verifier()
    for e in problemes:
        print(f"✗ {e}")
    print(f"{len(PAGES)} page(s) contrôlée(s), {len(problemes)} problème(s).")
    sys.exit(1 if problemes else 0)
