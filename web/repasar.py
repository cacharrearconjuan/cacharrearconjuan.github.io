#!/usr/bin/env python3
"""Repasa la web ya publicada: las direcciones que no pueden faltar y los enlaces propios de la portada.

    python3 web/repasar.py --url https://… [--huella <la de la web recién publicada>]

GitHub Pages tarda un poco en enseñar lo nuevo: lo que falla se repite varias veces antes de darlo por malo.
Sale con código 1 si algo no contesta 200. Lo usa el workflow «Web»; solo biblioteca estándar."""

import argparse
import sys
import time
import urllib.parse
from html.parser import HTMLParser

from decidir import pedir

RUTAS = ("/", "/pc/", "/privacidad/", "/descargas/", "/feed.xml", "/sitemap.xml", "/robots.txt", "/huella.txt", "/videos/listas.json")
INTENTOS, ESPERA = 13, 15  # unos 3 minutos


class Enlaces(HTMLParser):
    def __init__(self):
        super().__init__()
        self.enlaces, self.ids = [], set()

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if d.get("id"):
            self.ids.add(d["id"])
        for k in ("href", "src", "data-copiar"):
            if d.get(k):
                self.enlaces.append(d[k])


def enlaces_propios(html, base):
    """(direcciones de la propia web que enlaza la portada, saltos «#…» que no llevan a ningún sitio)."""
    p = Enlaces()
    p.feed(html)
    raiz = base.rstrip("/") + "/"
    dominio = urllib.parse.urlsplit(raiz).netloc
    urls, rotos = [], []
    for e in p.enlaces:
        if e.startswith("#"):
            if e[1:] and urllib.parse.unquote(e[1:]) not in p.ids:
                rotos.append(e)
            continue
        url = urllib.parse.urldefrag(urllib.parse.urljoin(raiz, e))[0]
        partes = urllib.parse.urlsplit(url)
        if partes.scheme in ("http", "https") and partes.netloc == dominio and url not in urls:
            urls.append(url)
    return urls, rotos


def repasar(base, huella="", intentos=INTENTOS, espera=ESPERA, pedir=pedir, dormir=time.sleep):
    """Lista de problemas (vacía si todo contesta)."""
    base = base.rstrip("/")
    if huella:  # primero, que ya se vea la web nueva y no la anterior
        for n in range(intentos):
            if pedir(f"{base}/huella.txt?t={huella[:12]}{n}")[1].strip() == huella:
                print(f"Ya se ve la web nueva (huella {huella[:12]}).")
                break
            if n + 1 < intentos:
                dormir(espera)
        else:
            print("::warning::Todavía se ve la web anterior: se repasa lo que hay.")
    pendientes = [base + r for r in RUTAS]
    estados, hechas, rotos = {}, set(pendientes), []
    for n in range(intentos):
        siguientes = []
        while pendientes:
            url = pendientes.pop(0)
            estados[url], texto = pedir(url)
            if estados[url] != 200:
                siguientes.append(url)
            elif url == base + "/":
                propias, rotos = enlaces_propios(texto, base)
                nuevas = [u for u in propias if u not in hechas]
                hechas.update(nuevas)
                pendientes += nuevas
        pendientes = siguientes
        if not pendientes:
            break
        if n + 1 < intentos:
            print(f"{len(pendientes)} sin contestar bien todavía: se repite en {espera} s")
            dormir(espera)
    for r in RUTAS:
        print(f"{estados[base + r] or 'sin respuesta'} {r}")
    otras = [u for u in estados if u not in {base + r for r in RUTAS}]
    print(f"{sum(estados[u] == 200 for u in otras)} de {len(otras)} enlaces propios de la portada contestan 200")
    return ([f"{u}: {estados[u] or 'sin respuesta'}" for u in estados if estados[u] != 200]
            + [f"la portada enlaza {r}, que no existe" for r in rotos])


def main(argv=None):
    ap = argparse.ArgumentParser(description="Repasa la web publicada.")
    ap.add_argument("--url", required=True)
    ap.add_argument("--huella", default="")
    a = ap.parse_args(argv)
    problemas = repasar(a.url, a.huella.strip())
    for p in problemas:
        print(f"::error::{p}")
    print("Repaso: " + (f"{len(problemas)} problemas." if problemas else "todo bien."))
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main())
