#!/usr/bin/env python3
"""Genera la web a partir de los repositorios públicos de GitHub.

También monta la herramienta «¿Qué le va a mi PC?» en /pc/ (código en pc/, piezas en
datos-pc/ o en la carpeta de --pc-datos; las prepara web/datos_pc.py).

Uso:
    python3 web/generar.py --salida _site
    python3 web/generar.py --salida _site --datos tests/datos/basico --ahora 2026-10-29

Sin --datos lee la API de GitHub (con GITHUB_TOKEN si está definido).
Con --datos lee respuestas guardadas en una carpeta (para las pruebas).

Solo usa la biblioteca estándar de Python y el renderizador de Markdown
que va incluido en web/vendor (markdown-it-py, licencia MIT).
"""

import argparse
import base64
import datetime as dt
import functools
import hashlib
import html
import json
import os
import posixpath
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, os.path.join(AQUI, "vendor"))

from markdown_it import MarkdownIt  # noqa: E402

try:
    from zoneinfo import ZoneInfo
    ZONA = ZoneInfo("Europe/Madrid")
except Exception:  # sin base de zonas horarias: se usa UTC
    ZONA = dt.timezone.utc

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


# identificadores que usa la propia página del proyecto
IDS_RESERVADOS = {"contenido", "descarga", "lista", "novedades"}

# la herramienta «¿Qué le va a mi PC?» (/pc/): enlazada arriba a la izquierda en todas las páginas
TITULO_PC = "¿Qué le va a mi PC?"
LEMA_PC = ("Placa, procesador, memoria, SSD, gráfica, fuente, caja y disipador: qué encaja, a qué velocidad irá "
           "la memoria, si la gráfica cabe y si la fuente puede con ella. Se actualiza solo cada día.")


class ErrorWeb(Exception):
    pass


# ---------------------------------------------------------------- datos

MAX_BYTES_HTTP = 15 * 1024 * 1024


class ApiGitHub:
    """Lee la API de GitHub y páginas públicas."""

    def __init__(self, token=None):
        self.token = token

    def _pedir(self, url, cabeceras):
        req = urllib.request.Request(url, headers=cabeceras)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                cuerpo = r.read(MAX_BYTES_HTTP + 1)
                if len(cuerpo) > MAX_BYTES_HTTP:
                    raise ErrorWeb(f"La respuesta de {url} supera el límite de {MAX_BYTES_HTTP} bytes")
                return r.status, cuerpo
        except urllib.error.HTTPError as e:
            try:
                cuerpo = e.read(MAX_BYTES_HTTP)
            finally:
                e.close()
            return e.code, cuerpo
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise ErrorWeb(f"No se pudo leer {url}: {e}")

    def api(self, ruta):
        cab = {"Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "web-generador"}
        if self.token:
            cab["Authorization"] = "Bearer " + self.token
        estado, cuerpo = self._pedir("https://api.github.com" + ruta, cab)
        if estado == 404:
            return None
        if estado != 200:
            msg = cuerpo[:300].decode("utf-8", "replace")
            raise ErrorWeb(f"La API de GitHub respondió {estado} en {ruta}: {msg}")
        return json.loads(cuerpo)

    def estado(self, url):
        """(código HTTP, cuerpo) sin dar error por el código."""
        if not url_segura(url):
            raise ErrorWeb(f"URL no permitida: {url}")
        return self._pedir(url, {"User-Agent": "web-generador"})

    def url(self, url):
        estado, cuerpo = self.estado(url)
        if estado != 200:
            raise ErrorWeb(f"{url} respondió {estado}")
        return cuerpo


class ApiFalsa:
    """Respuestas guardadas: api.json ({ruta: respuesta}) y urls.json ({url: texto})."""

    def __init__(self, carpeta):
        with open(os.path.join(carpeta, "api.json"), encoding="utf-8") as f:
            self.respuestas = json.load(f)
        ruta_urls = os.path.join(carpeta, "urls.json")
        self.urls = {}
        if os.path.exists(ruta_urls):
            with open(ruta_urls, encoding="utf-8") as f:
                self.urls = json.load(f)
        self.pedidas = []
        self.urls_pedidas = []

    def api(self, ruta):
        self.pedidas.append(ruta)
        if ruta not in self.respuestas:
            return None
        r = self.respuestas[ruta]
        if isinstance(r, dict) and "__estado" in r:
            if r["__estado"] == 404:
                return None
            raise ErrorWeb(f"La API de GitHub respondió {r['__estado']} en {ruta}")
        return r

    def estado(self, url):
        self.urls_pedidas.append(url)
        if url not in self.urls:
            raise ErrorWeb(f"{url} no responde")
        v = self.urls[url]
        if isinstance(v, dict) and "__serie" in v:  # una respuesta distinta cada vez; la última se repite
            v = v["__serie"].pop(0) if len(v["__serie"]) > 1 else v["__serie"][0]
        if isinstance(v, str) and v.startswith("base64:"):
            return 200, base64.b64decode(v[7:])
        if isinstance(v, dict) and "__estado" in v:
            return v["__estado"], b""
        return 200, v if isinstance(v, bytes) else (v if isinstance(v, str) else json.dumps(v)).encode("utf-8")

    def url(self, url):
        estado, cuerpo = self.estado(url)
        if estado != 200:
            raise ErrorWeb(f"{url} respondió {estado}")
        return cuerpo


# ---------------------------------------------------------------- utilidades

def esc(t):
    return html.escape("" if t is None else str(t), quote=True)


def url_segura(u):
    """Devuelve la URL si empieza por https:// o http://; en caso contrario, None."""
    s = str(u or "").strip()
    return s if s.lower().startswith(("https://", "http://")) else None


def fecha_local(iso):
    if not iso:
        return None
    d = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.astimezone(ZONA)


def fecha_texto(iso):
    d = fecha_local(iso)
    if not d:
        return ""
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def fecha_hora_texto(iso):
    """«18 de noviembre de 2026, a las 9:02» (hora de Madrid)."""
    d = fecha_local(iso)
    if not d:
        return ""
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}, a las {d.hour}:{d.minute:02d}"


def fecha_segura(texto):
    """Fechas que vienen de fuera (catálogos): «2026-11-16 04:33:15» (UTC) o «2026-10-19». Si no se entiende, nada."""
    texto = str(texto or "").strip()
    if not re.match(r"^\d{4}-\d{2}-\d{2}", texto):
        return None
    try:
        d = dt.datetime.fromisoformat(texto.replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.isoformat()


def fecha_corta(iso):
    d = fecha_local(iso)
    return d.strftime("%Y-%m-%d") if d else ""


def tamano_texto(n):
    if n is None:
        return ""
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{round(n / 1024):d} KB"
    v = n / (1024 * 1024)
    t = f"{v:.1f}" if v < 100 else f"{v:.0f}"
    return t.replace(".", ",") + " MB"


def recortar(texto, maximo=190):
    texto = re.sub(r"\s+", " ", texto or "").strip()
    if len(texto) <= maximo:
        return texto
    corte = texto[:maximo].rsplit(" ", 1)[0].rstrip(",;:.")
    return corte + "…"


def slug_github(texto, usados):
    """Identificador de encabezado como los de GitHub (qué-hace, uso…)."""
    s = texto.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s)
    s = s.replace(" ", "-")
    base, n = s, 1
    while s in usados:
        s = f"{base}-{n}"
        n += 1
    usados.add(s)
    return s


def leer_nota(carpeta, nombre_repo):
    """notas/<repo>.md: cabecera clave: valor entre --- y texto en Markdown."""
    if not os.path.isdir(carpeta):
        return {}, ""
    for f in sorted(os.listdir(carpeta)):
        if f.lower() == nombre_repo.lower() + ".md":
            with open(os.path.join(carpeta, f), encoding="utf-8") as fh:
                texto = fh.read().replace("\r\n", "\n")
            break
    else:
        return {}, ""
    datos = {"descarga": []}
    m = re.match(r"^---\n(.*?)\n---\n?", texto, re.S)
    cuerpo = texto
    if m:
        cuerpo = texto[m.end():]
        for linea in m.group(1).split("\n"):
            linea = linea.strip()
            if not linea or linea.startswith("#") or ":" not in linea:
                continue
            clave, valor = linea.split(":", 1)
            clave, valor = clave.strip().lower(), valor.strip()
            if clave == "descarga":
                if "|" in valor:
                    texto_d, url_d = [x.strip() for x in valor.split("|", 1)]
                    datos["descarga"].append((texto_d, url_d))
            else:
                datos[clave] = valor
    return datos, cuerpo.strip()


def es_archivo_auxiliar(nombre):
    """Sumas, firmas y notas: no cuentan como descargas del programa."""
    n = nombre.lower()
    return n.endswith((".txt", ".sha256", ".sha512", ".md5", ".sig", ".asc", ".md", ".json")) or "sha256sums" in n


def descargas_texto(n):
    if not n:
        return ""
    cifra = f"{n:,}".replace(",", ".")
    return f"{cifra} descarga" if n == 1 else f"{cifra} descargas"


def nombre_bonito(nombre):
    """mis-payloads-ps5 → Mis payloads PS5 (solo si no hay título en el README)."""
    if not re.search(r"[-_]", nombre):
        return nombre
    palabras = [w for w in re.split(r"[-_]+", nombre) if w]
    salida = []
    for i, w in enumerate(palabras):
        if re.search(r"\d", w) and len(w) <= 5:
            w = w.upper()
        elif i == 0:
            w = w[:1].upper() + w[1:]
        salida.append(w)
    return " ".join(salida)


def si(valor):
    return str(valor).strip().lower() in ("si", "sí", "yes", "true", "1")


# ---------------------------------------------------------------- Markdown

ETIQUETAS = {
    "p", "a", "img", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li",
    "pre", "code", "blockquote", "table", "thead", "tbody", "tr", "th", "td",
    "strong", "b", "em", "i", "del", "s", "br", "hr", "details", "summary",
    "kbd", "sup", "sub", "div", "span", "picture", "source", "dl", "dt", "dd",
}
VACIAS = {"img", "br", "hr", "source"}
FUERA_CON_CONTENIDO = {"script", "style", "iframe", "object", "embed", "form",
                       "textarea", "select", "button", "svg", "math", "noscript", "template"}
ATRIBUTOS = {"href", "src", "srcset", "alt", "title", "id", "align", "width",
             "height", "colspan", "rowspan", "start", "open", "class", "media", "type"}


class Limpiador(HTMLParser):
    """Deja solo HTML seguro y arregla los enlaces relativos del README."""

    def __init__(self, arreglar_url, prefijo_id="md-"):
        super().__init__(convert_charrefs=True)
        self.arreglar_url = arreglar_url
        self.salida = []
        self.saltando = 0
        self.prefijo_id = prefijo_id

    def _atributos(self, tag, attrs):
        partes = []
        href_final = ""
        for k, v in attrs:
            k = k.lower()
            if k not in ATRIBUTOS or v is None and k != "open":
                continue
            if k == "class":
                clases = [c for c in (v or "").split() if c.startswith("language-")]
                if not clases:
                    continue
                v = " ".join(clases)
            if k in ("href", "src"):
                v = self.arreglar_url(v, imagen=(k == "src"))
                if v is None:
                    continue
                if k == "href":
                    href_final = v
            if k == "srcset":
                trozos = []
                for t in v.split(","):
                    t = t.strip().split()
                    if not t:
                        continue
                    u = self.arreglar_url(t[0], imagen=True)
                    if u:
                        trozos.append(" ".join([u] + t[1:]))
                if not trozos:
                    continue
                v = ", ".join(trozos)
            if k == "open":
                partes.append(" open")
                continue
            partes.append(f' {k}="{esc(v)}"')
        if tag == "img":
            partes.append(' loading="lazy"')
        if tag == "a" and href_final.startswith(("http://", "https://")):
            partes.append(' rel="noopener"')
        return "".join(partes)

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in FUERA_CON_CONTENIDO:
            self.saltando += 1
            return
        if self.saltando or tag not in ETIQUETAS:
            return
        self.salida.append(f"<{tag}{self._atributos(tag, attrs)}>")

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        if self.saltando or tag not in ETIQUETAS:
            return
        self.salida.append(f"<{tag}{self._atributos(tag, attrs)}>")
        if tag not in VACIAS:
            self.salida.append(f"</{tag}>")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in FUERA_CON_CONTENIDO:
            self.saltando = max(0, self.saltando - 1)
            return
        if self.saltando or tag not in ETIQUETAS or tag in VACIAS:
            return
        self.salida.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.saltando:
            self.salida.append(esc(data).replace("&#x27;", "'").replace("&quot;", '"'))


def hacer_arreglar_url(usuario, repo, rama, carpeta_doc):
    def arreglar(url, imagen=False):
        url = (url or "").strip()
        if not url:
            return None
        if url.startswith("#"):
            return url
        if url.startswith("//"):
            url = "https:" + url
        esquema = urllib.parse.urlsplit(url).scheme.lower()
        if esquema in ("http", "https", "mailto"):
            return url
        if esquema:
            return None  # javascript:, data:, file:…
        partes = urllib.parse.urlsplit(url)
        ruta = urllib.parse.unquote(partes.path)
        if ruta.startswith("/"):
            completa = ruta.lstrip("/")
        else:
            completa = posixpath.normpath(posixpath.join(carpeta_doc, ruta))
        if completa in (".", ""):
            completa = ""
        completa = urllib.parse.quote(completa)
        if imagen:
            nueva = f"https://raw.githubusercontent.com/{usuario}/{repo}/{rama}/{completa}"
        else:
            nueva = f"https://github.com/{usuario}/{repo}/blob/{rama}/{completa}"
        if partes.query:
            nueva += "?" + partes.query
        if partes.fragment:
            nueva += "#" + partes.fragment
        return nueva
    return arreglar


def texto_inline(token):
    if token is None or not token.children:
        return (token.content if token else "") or ""
    trozos = []
    for c in token.children:
        if c.type in ("text", "code_inline"):
            trozos.append(c.content)
        elif c.type in ("softbreak", "hardbreak"):
            trozos.append(" ")
    return "".join(trozos)


def render_markdown(texto, arreglar_url, quitar_h1=True, nivel_minimo=2, usados=None):
    """Devuelve (html, primer_titulo, primer_parrafo)."""
    md = MarkdownIt("gfm-like", {"html": True, "linkify": False, "typographer": False})
    tokens = md.parse(texto or "")
    titulo = None
    parrafo = None
    usados = set() if usados is None else usados
    quitar = set()
    for i, t in enumerate(tokens):
        if t.type == "heading_open":
            contenido = texto_inline(tokens[i + 1])
            if t.tag == "h1" and titulo is None and quitar_h1:
                titulo = contenido.strip()
                quitar.update({i, i + 1, i + 2})
                continue
            t.attrSet("id", slug_github(contenido, usados))
            nivel = int(t.tag[1])
            if nivel < nivel_minimo:
                nuevo = f"h{nivel_minimo}"
                t.tag = nuevo
                tokens[i + 2].tag = nuevo
        elif t.type == "paragraph_open" and parrafo is None and t.level == 0:
            p = texto_inline(tokens[i + 1]).strip()
            if p and not p.startswith(("[!", "![")):
                parrafo = p
    tokens = [t for i, t in enumerate(tokens) if i not in quitar]
    crudo = md.renderer.render(tokens, md.options, {})
    limpio = Limpiador(arreglar_url)
    limpio.feed(crudo)
    limpio.close()
    return "".join(limpio.salida).strip(), titulo, parrafo


# ---------------------------------------------------------------- proyectos

def obtener_repos(api, usuario):
    repos, pagina = [], 1
    while True:
        lote = api.api(f"/users/{usuario}/repos?type=owner&sort=created&direction=desc&per_page=100&page={pagina}")
        if lote is None:
            raise ErrorWeb(f"No existe el usuario {usuario} en GitHub")
        repos.extend(lote)
        if len(lote) < 100:
            return repos
        pagina += 1


def elegir_release(releases):
    publicadas = [r for r in (releases or []) if not r.get("draft")]
    estables = [r for r in publicadas if not r.get("prerelease")]
    if estables:
        return estables[0]
    return publicadas[0] if publicadas else None


def leer_readme(api, usuario, nombre):
    r = api.api(f"/repos/{usuario}/{nombre}/readme")
    if not r or not r.get("content"):
        return None, ""
    texto = base64.b64decode(r["content"]).decode("utf-8", "replace")
    return texto, posixpath.dirname(r.get("path") or "README.md")


def leer_catalogo(api, url):
    try:
        datos = json.loads(api.url(url))
    except Exception as e:  # el catálogo es externo: si falla, solo se avisa
        print(f"Aviso: no se ha podido leer el catálogo {url}: {e}", file=sys.stderr)
        return None
    lista = datos.get("payloads") if isinstance(datos, dict) else datos
    if not isinstance(lista, list):
        return None
    salida = []
    for p in lista:
        if isinstance(p, dict):
            url_p = url_segura(p.get("url"))
            if not url_p:
                continue
            x = {k: p.get(k) for k in ("name", "author", "version", "category", "description", "url", "source")}
            x["url"] = url_p
            x["source"] = url_segura(p.get("source"))
            x["last_update"] = fecha_segura(p.get("last_update"))
            salida.append(x)
    return {"nombre": datos.get("name") if isinstance(datos, dict) else None, "payloads": salida,
            # cuándo cambió la lista por última vez (lo escribe el actualizador del catálogo, en UTC)
            "actualizado": fecha_segura(datos.get("last_updated")) if isinstance(datos, dict) else None,
            "analizado": None}


def ultimo_analisis(api, usuario, nombre):
    """Cuándo terminó bien la última pasada programada del repo del catálogo (la que busca versiones nuevas)."""
    try:
        r = api.api(f"/repos/{usuario}/{nombre}/actions/runs?event=schedule&status=success&per_page=1")
    except ErrorWeb as e:  # es un extra: si falla, la web sale sin esa fecha
        print(f"Aviso: no se ha podido leer el último análisis de {nombre}: {e}", file=sys.stderr)
        return None
    runs = (r or {}).get("workflow_runs") or []
    return fecha_segura(runs[0].get("updated_at")) if runs else None


def seccion_proyecto(nota, tiene_descarga, nombre=""):
    """Dónde va en la portada: lo que diga «seccion:» en su nota; si no, con versión o catálogo va a Descargas.

    Sin nada que descargar y sin que su nota lo pida, None: el repositorio no sale en la web."""
    pedida = str(nota.get("seccion") or "").strip().lower().replace("á", "a")
    if pedida in ("descargas", "detras"):
        return pedida
    if pedida:
        print(f"Aviso: la nota de {nombre} pide la sección «{nota['seccion']}», que no existe (vale descargas o detras)",
              file=sys.stderr)
    return "descargas" if tiene_descarga else None


def preparar_proyectos(api, sitio, carpeta_notas, ahora):
    usuario = sitio["usuario"]
    ocultar = {x.lower() for x in sitio.get("ocultar", [])}
    ocultar.add(f"{usuario}.github.io".lower())
    proyectos = []
    for repo in obtener_repos(api, usuario):
        nombre = repo["name"]
        if (repo.get("private") or repo.get("fork") or repo.get("archived")
                or nombre.lower() in ocultar or "no-web" in (repo.get("topics") or [])):
            continue
        nota, cuerpo_nota = leer_nota(carpeta_notas, nombre)
        if si(nota.get("oculto", "no")):
            continue
        releases = api.api(f"/repos/{usuario}/{nombre}/releases?per_page=20") or []
        release = elegir_release(releases)
        url_catalogo = nota.get("catalogo") or (sitio.get("catalogos") or {}).get(nombre)
        seccion = seccion_proyecto(nota, bool(release or url_catalogo or nota.get("descarga")), nombre)
        if not seccion:
            print(f"- {nombre}: no sale (sin versiones, y ninguna nota lo pide)")
            continue
        rama = repo.get("default_branch") or "main"
        readme, carpeta_doc = leer_readme(api, usuario, nombre)
        arreglar = hacer_arreglar_url(usuario, nombre, rama, carpeta_doc)
        ids = set(IDS_RESERVADOS)
        if not si(nota.get("readme", "si")):  # la nota ya lo explica: el README es para quien toca el código
            readme = ""
        html_readme, titulo_readme, parrafo = render_markdown(readme or "", arreglar, usados=ids)
        html_nota = ""
        if cuerpo_nota:
            html_nota, titulo_nota, parrafo_nota = render_markdown(
                cuerpo_nota, hacer_arreglar_url(usuario, nombre, rama, ""), usados=ids)
            titulo_readme = titulo_readme or titulo_nota
            parrafo = parrafo or parrafo_nota
        descargas = sum(a.get("download_count") or 0 for r in releases if not r.get("draft")
                        for a in (r.get("assets") or []) if not es_archivo_auxiliar(a.get("name", "")))
        datos_release = None
        if release:
            html_notas_rel, _, _ = render_markdown(
                release.get("body") or "", hacer_arreglar_url(usuario, nombre, rama, ""), quitar_h1=False, nivel_minimo=3, usados=ids)
            datos_release = {
                "id": release.get("id"),
                "tag": release.get("tag_name") or "",
                "nombre": release.get("name") or release.get("tag_name") or "",
                "fecha": release.get("published_at") or release.get("created_at"),
                "beta": bool(release.get("prerelease")),
                "url": release.get("html_url"),
                "notas": html_notas_rel,
                "archivos": [
                    {"nombre": a["name"], "tamano": a.get("size"), "url": a["browser_download_url"],
                     "descargas": a.get("download_count", 0)}
                    for a in sorted(release.get("assets") or [], key=lambda a: a["name"].lower())
                ],
            }
        catalogo = leer_catalogo(api, url_catalogo) if url_catalogo else None
        if catalogo:
            catalogo["analizado"] = ultimo_analisis(api, usuario, nombre)
        creado = repo.get("created_at")
        dias = (ahora - fecha_local(creado)).days if creado else 999
        proyectos.append({
            "repo": nombre,
            "slug": re.sub(r"[^a-z0-9._-]", "-", nombre.lower()),
            "titulo": nota.get("titulo") or titulo_readme or nombre_bonito(nombre),
            "resumen": recortar(nota.get("resumen") or repo.get("description") or parrafo or ""),
            "url_repo": repo["html_url"],
            "rama": rama,
            "creado": creado,
            "actualizado": repo.get("pushed_at") or repo.get("updated_at"),
            "nuevo": dias < int(sitio.get("dias_nuevo", 14)),
            "orden": int(nota["orden"]) if str(nota.get("orden", "")).lstrip("-").isdigit() else 1000,
            "seccion": seccion,
            "sistema": nota.get("sistema"),
            "video": nota.get("video"),
            "extra_descargas": nota.get("descarga", []),
            "catalogo_url": url_catalogo,
            "catalogo": catalogo,
            "html_nota": html_nota,
            "html_readme": html_readme,
            "release": datos_release,
            "descargas": descargas,
            "lenguaje": repo.get("language"),
            "estrellas": repo.get("stargazers_count", 0),
        })
    proyectos.sort(key=lambda p: (p["orden"], -(fecha_local(p["creado"]).timestamp() if p["creado"] else 0), p["repo"].lower()))
    return proyectos


# ---------------------------------------------------------------- vídeos de YouTube

NS_YT = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
         "media": "http://search.yahoo.com/mrss/"}


# listas automáticas de cada canal: el prefijo sustituye al «UC» del identificador
TIPOS_YT = {"largos": "UULF", "shorts": "UUSH", "directos": "UULV"}
CAMPOS_VIDEO = ("id", "titulo", "enlace", "publicado", "canal", "tipo")
FEED_YT = "https://www.youtube.com/feeds/videos.xml"
RE_VIDEO = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
RE_NUMERO_SERIE = re.compile(r"(?<!\w)#(\d{1,4})(?!\w)")


def enlace_video(vid, tipo):
    return f"https://www.youtube.com/shorts/{vid}" if tipo == "shorts" else f"https://www.youtube.com/watch?v={vid}"


def canales_youtube(sitio):
    """Los canales de «youtube» en sitio.json, con cuántos vídeos de cada tipo salen en la portada.

    Un tipo con 0 no sale: su feed solo se consulta para dejar su estado en el registro.
    También entiende el formato antiguo, de un solo canal (canal_id, url y cuantos)."""
    cfg = sitio.get("youtube") or {}
    lista = cfg.get("canales")
    if not isinstance(lista, list):
        lista = [{"nombre": sitio.get("titulo"), "canal_id": cfg.get("canal_id"), "url": cfg.get("url"),
                  "largos": cfg.get("cuantos", 3)}]
    canales = []
    for c in lista:
        canal_id = str(c.get("canal_id") or "")
        if not re.match(r"^UC[A-Za-z0-9_-]{22}$", canal_id):
            continue
        canales.append({"id": canal_id, "nombre": c.get("nombre") or sitio.get("titulo") or "",
                        "url": url_segura(c.get("url")) or f"https://www.youtube.com/channel/{canal_id}",
                        "tipos": {t: max(0, int(c[t])) for t in TIPOS_YT if t in c}})
    return canales


def leer_feed_youtube(cuerpo):
    """Todas las entradas de un feed, de lo más nuevo a lo más viejo."""
    entradas = []
    for e in ET.fromstring(cuerpo).findall("a:entry", NS_YT):
        enlace = e.find("a:link", NS_YT)
        titulo = e.findtext("media:group/media:title", default="", namespaces=NS_YT) or e.findtext("a:title", default="", namespaces=NS_YT)
        entradas.append({"id": (e.findtext("yt:videoId", default="", namespaces=NS_YT) or "").strip(),
                         "short": "/shorts/" in (enlace.get("href", "") if enlace is not None else ""),
                         "titulo": titulo.strip(), "publicado": e.findtext("a:published", default="", namespaces=NS_YT),
                         "descripcion": e.findtext("media:group/media:description", default="", namespaces=NS_YT) or ""})
    entradas.sort(key=lambda v: v["publicado"], reverse=True)
    return entradas


def ordenar_videos(videos, tipo):
    """Del más nuevo al más viejo. Los directos de una serie («Juego #21», «Juego #22»…) van por su número: la fecha
    que da YouTube no siempre sigue el orden en que se emitieron. Los demás no se mueven de su sitio."""
    videos = sorted(videos, key=lambda v: fecha_local(v["publicado"]) or fecha_local("1970-01-01"), reverse=True)
    if tipo != "directos":
        return videos
    series = {}
    for i, v in enumerate(videos):
        m = RE_NUMERO_SERIE.search(v["titulo"])
        if m:
            base = " ".join(v["titulo"][:m.start()].lower().split())
            series.setdefault((v["canal"], base), []).append((i, int(m.group(1))))
    ordenados = list(videos)
    for puestos in series.values():  # cada serie ocupa los mismos puestos, pero de mayor a menor número
        for (hueco, _), (i, _) in zip(puestos, sorted(puestos, key=lambda p: -p[1])):
            ordenados[hueco] = videos[i]
    return ordenados


def sin_antiguos(videos, dias, ahora):
    """Quita los publicados hace más de «dias» días. Con 0 o sin fecha de referencia, salen todos."""
    if not dias or not ahora:
        return videos
    limite = ahora - dt.timedelta(days=dias)
    return [v for v in videos if (fecha_local(v["publicado"]) or limite) >= limite]


def videos_de(entradas, tipo, canal, mezclado=False):
    """Los vídeos de un tipo que hay en un feed.

    Los Shorts solo se descartan al pedir largos. «mezclado» es el feed del canal, que lo trae todo junto:
    ahí se separan por /shorts/ en el enlace."""
    return [{"id": e["id"], "titulo": e["titulo"], "enlace": enlace_video(e["id"], tipo), "publicado": e["publicado"],
             "canal": canal, "tipo": tipo, "descripcion": e["descripcion"]}
            for e in entradas
            if RE_VIDEO.match(e["id"]) and not (e["short"] and tipo == "largos")
            and not (mezclado and e["short"] != (tipo == "shorts"))]


class FeedsYouTube:
    """Pide los feeds por tandas: en cada una, cada dirección como mucho una vez.

    Lo que contesta 5xx o no contesta se puede repetir en la tanda siguiente; lo demás (también un 404) ya no."""

    def __init__(self, api):
        self.api = api
        self.tanda = 1
        self.leidos = {}     # dirección -> entradas (None: ha fallado, pero se puede repetir)
        self.de_esta = set()

    def siguiente_tanda(self):
        self.tanda += 1
        self.de_esta.clear()

    def repetible(self, url):
        return url in self.leidos and self.leidos[url] is None

    def pedir(self, url, marca):
        """Las entradas de un feed; si ha fallado, ninguna."""
        if self.leidos.get(url) is not None or url in self.de_esta:
            return self.leidos.get(url) or []
        self.de_esta.add(url)
        entradas = None
        try:
            estado, cuerpo = self.api.estado(url)
        except ErrorWeb as e:
            print(f"Aviso: no se ha podido leer {url}: {e}", file=sys.stderr)
            respuesta = "sin respuesta"
        else:
            respuesta = f"HTTP {estado}"
            if estado < 500:
                entradas = []
            if estado == 200:
                try:
                    entradas = leer_feed_youtube(cuerpo)
                except ET.ParseError as e:
                    print(f"Aviso: no se entiende {url}: {e}", file=sys.stderr)
        self.leidos[url] = entradas
        vez = f" | intento {self.tanda}" if self.tanda > 1 else ""
        print(f"YouTube | {marca} | {respuesta} | {len(entradas or [])} entradas{vez}")
        return entradas or []


ESPERAS_YT = (30, 60)  # segundos antes de la segunda y la tercera tanda


def pedir_listas_youtube(api, canales, esperas=(), dormir=time.sleep):
    """{(canal, tipo): vídeos} con lo que contesta YouTube: la lista de cada tipo y, si falla, el feed del canal."""
    feeds = FeedsYouTube(api)
    listas = {}
    for espera in (None, *esperas):
        if espera is not None:
            feeds.siguiente_tanda()
            print(f"YouTube | se repite lo que ha fallado (espera de {espera} s)")
            dormir(espera)
        for c in canales:
            for tipo, cuantos in c["tipos"].items():
                clave = (c["id"], tipo)
                if listas.get(clave):
                    continue
                lista = TIPOS_YT[tipo] + c["id"][2:]
                videos = videos_de(feeds.pedir(f"{FEED_YT}?playlist_id={lista}", f"{c['nombre']} | {tipo} | {lista}"), tipo, c["nombre"])
                if not videos and cuantos:  # lo que no sale en la portada solo se consulta
                    videos = videos_de(feeds.pedir(f"{FEED_YT}?channel_id={c['id']}", f"{c['nombre']} | todo el canal | {c['id']}"),
                                       tipo, c["nombre"], mezclado=True)
                listas[clave] = videos
        # se repite solo si falta una lista de la portada y algo de lo suyo puede contestar mejor
        if not any(cuantos and not listas[(c["id"], tipo)] and (
                feeds.repetible(f"{FEED_YT}?playlist_id={TIPOS_YT[tipo]}{c['id'][2:]}") or feeds.repetible(f"{FEED_YT}?channel_id={c['id']}"))
                for c in canales for tipo, cuantos in c["tipos"].items()):
            break
    return listas


def limpiar_listas(datos):
    """Comprueba una copia de las listas antes de usarla: {id de la lista: [vídeos]}."""
    listas = {}
    for lista, videos in datos["listas"].items():
        limpios = []
        for v in videos:
            if v.get("tipo") in TIPOS_YT and RE_VIDEO.match(str(v.get("id") or "")) and fecha_segura(v.get("publicado")):
                limpio = {k: str(v.get(k) or "") for k in CAMPOS_VIDEO}
                limpio["enlace"] = enlace_video(limpio["id"], limpio["tipo"])
                limpios.append(limpio)
        listas[lista] = limpios
    return listas


def leer_cache_youtube(ruta):
    """Las listas guardadas en un archivo (la caché del workflow o la copia del repositorio). Si falta o está rota, vacía."""
    if not ruta or not os.path.exists(ruta):
        return {}
    try:
        with open(ruta, encoding="utf-8") as f:
            return limpiar_listas(json.load(f))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"Aviso: no se entiende la copia de los vídeos {ruta}: {e}", file=sys.stderr)
        return {}


def leer_listas_publicadas(api, sitio):
    """Las listas que lleva la web que está publicada ahora mismo (videos/listas.json)."""
    url = sitio["url"].rstrip("/") + "/" + LISTAS_WEB
    try:
        return limpiar_listas(json.loads(api.url(url)))
    except (ErrorWeb, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"Aviso: no se ha podido leer la copia de la web publicada: {e}", file=sys.stderr)
        return {}


LISTAS_WEB = "videos/listas.json"


def texto_listas(listas):
    """Las listas para guardar: solo datos que no cambian de una pasada a otra (ni visitas ni horas de lectura)."""
    limpias = {k: [{c: v[c] for c in CAMPOS_VIDEO} for v in videos] for k, videos in listas.items() if videos}
    return json.dumps({"listas": limpias}, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def leer_miniatura(api, v, base=""):
    """La miniatura de un vídeo. En los Shorts, la grande: se recorta en vertical y así se ve nítida.
    Si YouTube no la da, la que ya tiene la web publicada."""
    urls = [f"https://i.ytimg.com/vi/{v['id']}/{n}.jpg"
            for n in (("hqdefault", "mqdefault") if v["tipo"] == "shorts" else ("mqdefault",))]
    if base:
        urls.append(f"{base.rstrip('/')}/videos/{v['id']}.jpg")
    for url in urls:
        try:
            return api.url(url)
        except Exception as e:
            print(f"Aviso: sin miniatura para {v['id']}: {e}", file=sys.stderr)
    return None


def leer_videos(api, sitio, ruta_cache=None, esperas=(), ruta_respaldo=None, ahora=None):
    """(vídeos de la portada por tipo, los largos del primer canal que los tiene, listas completas).

    De las descripciones de los largos sale qué vídeo es de qué proyecto. Cada lista se busca, por este orden,
    en YouTube, en la caché del workflow, en la web publicada y en la copia que hay en el repositorio.
    Las listas se devuelven enteras; en la portada no salen los Shorts de más de «max_dias_shorts» días."""
    canales = canales_youtube(sitio)
    max_dias_shorts = max(0, int((sitio.get("youtube") or {}).get("max_dias_shorts") or 0))
    leidas = pedir_listas_youtube(api, canales, esperas)
    portada_yt = {t: [] for t in TIPOS_YT}
    todos, listas, cache, publicadas = [], {}, None, None
    for canal in canales:
        for tipo, cuantos in canal["tipos"].items():
            if not cuantos:
                continue
            lista, marca = TIPOS_YT[tipo] + canal["id"][2:], f"YouTube | {canal['nombre']} | {tipo}"
            videos = leidas[(canal["id"], tipo)]
            if not videos:
                cache = leer_cache_youtube(ruta_cache) if cache is None else cache
                videos = cache.get(lista) or []
                print(f"{marca} | copia de la caché | {len(videos)} entradas")
            if not videos:
                publicadas = leer_listas_publicadas(api, sitio) if publicadas is None else publicadas
                videos = publicadas.get(lista) or []
                print(f"{marca} | copia de la web publicada | {len(videos)} entradas")
            if not videos and ruta_respaldo:
                videos = leer_cache_youtube(ruta_respaldo).get(lista) or []
                print(f"{marca} | copia del repositorio | {len(videos)} entradas")
            listas[lista] = videos
            if tipo == "largos" and not todos:
                todos = videos
            if tipo == "shorts":
                videos = sin_antiguos(videos, max_dias_shorts, ahora)
            portada_yt[tipo] += ordenar_videos(videos, tipo)[:cuantos]
    if listas and not any(listas.values()):
        print("Aviso: la web sale sin vídeos: YouTube no contesta y no hay ninguna copia", file=sys.stderr)
    if ruta_cache:
        os.makedirs(os.path.dirname(os.path.abspath(ruta_cache)), exist_ok=True)
        with open(ruta_cache, "w", encoding="utf-8", newline="\n") as f:
            f.write(texto_listas(listas))
    for tipo in portada_yt:
        portada_yt[tipo] = ordenar_videos(portada_yt[tipo], tipo)
        for v in portada_yt[tipo]:
            v["miniatura"] = leer_miniatura(api, v, sitio["url"])
    return portada_yt, todos, listas


def enlazar_videos(sitio, proyectos, todos, ruta_enlaces, guias=()):
    """Un vídeo cuya descripción enlaza un repo (o su página en la web) es el vídeo de ese proyecto,
    y uno que enlaza una guía de la web (/guias/<nombre>/) es el vídeo de esa guía.

    El feed de YouTube solo trae los últimos 15 vídeos, así que lo visto se guarda en datos/videos-proyectos.json.
    El workflow conserva ese archivo en la caché de Actions, no en el repositorio: si la caché se borra, se pierde lo
    que ya no esté en el feed. Para que un vídeo no dependa de ella, se pone «video:» en su nota, que además manda.
    """
    enlaces = {}
    if ruta_enlaces and os.path.exists(ruta_enlaces):
        with open(ruta_enlaces, encoding="utf-8") as f:
            enlaces = json.load(f)
    antes = json.dumps(enlaces, sort_keys=True)
    usuario = re.escape(sitio["usuario"])
    dominio = re.escape(urllib.parse.urlsplit(sitio["url"]).netloc)
    patrones = [rf"github\.com/{usuario}/([A-Za-z0-9._-]+)", rf"{dominio}/proyectos/([A-Za-z0-9._-]+)"]
    for v in sorted(todos, key=lambda v: v["publicado"]):  # del más viejo al más nuevo: gana el último
        texto = f"{v['titulo']}\n{v.get('descripcion', '')}"
        vistos = set()
        for patron in patrones:
            for m in re.finditer(patron, texto, re.I):
                repo = m.group(1).rstrip(".").lower()
                if repo.endswith(".git"):
                    repo = repo[:-4]
                vistos.add(repo)
        for m in re.finditer(rf"{dominio}/guias/([A-Za-z0-9._-]+)", texto, re.I):
            vistos.add("guias/" + m.group(1).rstrip(".").lower())
        for repo in vistos:
            previo = enlaces.get(repo)
            if not previo or previo.get("fecha", "") <= v["publicado"]:
                enlaces[repo] = {"id": v["id"], "titulo": v["titulo"], "fecha": v["publicado"]}
    for p in proyectos:
        e = enlaces.get(p["repo"].lower()) or enlaces.get(p["slug"])
        if not p["video"] and e:
            p["video"] = f"https://www.youtube.com/watch?v={e['id']}"
        if e and p["video"] == f"https://www.youtube.com/watch?v={e['id']}":  # también si lo pone la nota
            p["video_titulo"] = e["titulo"]
    for gu in guias:
        e = enlaces.get("guias/" + gu["slug"])
        if not gu["video"] and e:
            gu["video"] = f"https://www.youtube.com/watch?v={e['id']}"
    if ruta_enlaces and json.dumps(enlaces, sort_keys=True) != antes:
        os.makedirs(os.path.dirname(os.path.abspath(ruta_enlaces)), exist_ok=True)
        with open(ruta_enlaces, "w", encoding="utf-8", newline="\n") as f:
            json.dump(enlaces, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")


def cabeza_seccion(ident, titulo, enlace="", texto=""):
    mas = f'<a class="seccion-mas" href="{esc(enlace)}" target="_blank" rel="noopener">{esc(texto)}</a>' if enlace else ""
    return f'<div class="seccion-cabeza"><h2 id="t-{ident}">{esc(titulo)}</h2>{mas}</div>'


def tarjeta_video(v):
    """La tarjeta de un vídeo. En los directos no va la fecha: la de YouTube puede no ser la del día en que se emitió."""
    imagen = (f'<img src="videos/{esc(v["id"])}.jpg" alt="" width="320" height="180" loading="lazy" decoding="async">'
              if v["miniatura"] else '<span class="video-sin-imagen"></span>')
    fecha = "" if v["tipo"] == "directos" else f'\n    <span class="video-fecha">{esc(fecha_texto(v["publicado"]))}</span>'
    return f"""<li class="video">
  <a href="{esc(v['enlace'])}" target="_blank" rel="noopener">
    <span class="video-imagen">{imagen}<span class="video-play" aria-hidden="true"></span></span>
    <span class="video-titulo">{esc(v['titulo'])}</span>{fecha}
  </a>
</li>"""


def canal_con(sitio, tipo):
    """El primer canal de YouTube que enseña vídeos de ese tipo."""
    return next((c for c in canales_youtube(sitio) if c["tipos"].get(tipo)), None)


def bloque_videos(sitio, videos):
    if not videos:
        return ""
    return f"""<section class="ancho seccion" id="videos" aria-labelledby="t-videos">
  {cabeza_seccion("videos", "Últimos vídeos", canal_con(sitio, "largos")["url"], "Ver todos en YouTube")}
  <ul class="videos" role="list">
{chr(10).join(tarjeta_video(v) for v in videos)}
  </ul>
</section>
"""


def bloque_shorts(sitio, shorts):
    """Los Shorts de todos los canales, juntos y del más nuevo al más viejo. El filtro lo pone ui.js."""
    if not shorts:
        return ""
    con_shorts = {v["canal"] for v in shorts}
    canales = [c["nombre"] for c in canales_youtube(sitio) if c["nombre"] in con_shorts]
    filtro = ""
    if len(canales) > 1:
        botones = "".join(f'<button type="button" class="filtro-boton" data-canal="{esc(c)}" aria-pressed="false">{esc(c)}</button>'
                          for c in canales)
        filtro = (f'<div class="filtro" data-filtro="shorts-lista" role="group" aria-label="Filtrar los Shorts por canal" hidden>'
                  f'<button type="button" class="filtro-boton" data-canal="" aria-pressed="true">Todos</button>{botones}</div>')
    tarjetas = []
    for v in shorts:
        imagen = (f'<img src="videos/{esc(v["id"])}.jpg" alt="" width="480" height="360" loading="lazy" decoding="async">'
                  if v["miniatura"] else '<span class="video-sin-imagen"></span>')
        tarjetas.append(f"""<li class="short" data-canal="{esc(v['canal'])}">
  <a href="{esc(v['enlace'])}" target="_blank" rel="noopener">
    <span class="short-imagen">{imagen}<span class="short-canal">{esc(v['canal'])}</span></span>
    <span class="short-titulo">{esc(v['titulo'])}</span>
  </a>
</li>""")
    return f"""<section class="ancho seccion" id="shorts" aria-labelledby="t-shorts">
  {cabeza_seccion("shorts", "Shorts")}
  {filtro}
  <ul class="shorts" id="shorts-lista" role="list">
{chr(10).join(tarjetas)}
  </ul>
</section>
"""


def canal_por_dominio(sitio, dominio):
    """El enlace de «canales» (sitio.json) que lleva a ese sitio, o None."""
    for c in sitio.get("canales", []):
        host = (urllib.parse.urlsplit(url_segura(c.get("url")) or "").hostname or "").lower()
        if host == dominio or host.endswith("." + dominio):
            return c
    return None


def bloque_directos(sitio, directos):
    """El canal de directos: los últimos emitidos y dónde verlos. Sin vídeos, quedan los enlaces."""
    canal = canal_con(sitio, "directos")
    if not canal:
        return ""
    twitch = canal_por_dominio(sitio, "twitch.tv")
    enlaces = f'<a class="canal" href="{esc(canal["url"])}" rel="noopener"><span class="canal-texto">Canal de directos en YouTube</span></a>'
    if twitch:
        enlaces += f'<a class="canal" href="{esc(twitch["url"])}" rel="noopener"><span class="canal-texto">En directo en Twitch</span></a>'
    lista = f'<ul class="videos" role="list">\n{chr(10).join(tarjeta_video(v) for v in directos)}\n  </ul>' if directos else ""
    return f"""<section class="ancho seccion" id="directos" aria-labelledby="t-directos">
  {cabeza_seccion("directos", canal["nombre"])}
  {lista}
  <div class="canales canales-directos">{enlaces}</div>
</section>
"""


# ---------------------------------------------------------------- guías

def arreglar_url_web(url, imagen=False):
    """Enlaces de una guía: se dejan como están, salvo los esquemas peligrosos."""
    url = (url or "").strip()
    if not url:
        return None
    if url.startswith("//"):
        url = "https:" + url
    esquema = urllib.parse.urlsplit(url).scheme.lower()
    if esquema and esquema not in ("http", "https", "mailto"):
        return None
    return url


def preparar_guias(carpeta, ahora):
    """guias/<nombre>.md: una página por archivo, con la misma cabecera que las notas."""
    guias = []
    if not os.path.isdir(carpeta):
        return guias
    for f in sorted(os.listdir(carpeta)):
        if not f.lower().endswith(".md") or f.lower() == "leeme.md":
            continue
        nombre = f[:-3]
        datos, cuerpo = leer_nota(carpeta, nombre)
        if si(datos.get("oculto", "no")):
            continue
        html_guia, titulo, parrafo = render_markdown(cuerpo, arreglar_url_web, usados=set(IDS_RESERVADOS))
        pasos = [(i, re.sub(r"<[^>]+>", "", t)) for i, t in re.findall(r'<h2 id="([^"]+)">(.*?)</h2>', html_guia)]
        fecha = datos.get("fecha")
        if fecha and not re.match(r"^\d{4}-\d{2}-\d{2}$", fecha):
            raise ErrorWeb(f"guias/{f}: la fecha tiene que ir como AAAA-MM-DD (pone «{fecha}»)")
        iso = f"{fecha}T09:00:00+00:00" if fecha else None
        dias = (ahora - fecha_local(iso)).days if iso else 999
        guias.append({
            "slug": re.sub(r"[^a-z0-9._-]", "-", nombre.lower()),
            "titulo": datos.get("titulo") or titulo or nombre,
            "resumen": recortar(datos.get("resumen") or parrafo or ""),
            "fecha": iso,
            "nuevo": dias < 14,
            "video": datos.get("video"),
            "orden": int(datos["orden"]) if str(datos.get("orden", "")).lstrip("-").isdigit() else 1000,
            "html": html_guia,
            "pasos": [(i, html.unescape(t)) for i, t in pasos],
        })
    guias.sort(key=lambda g: (g["orden"], -(fecha_local(g["fecha"]).timestamp() if g["fecha"] else 0), g["slug"]))
    return guias


def lista_guias(guias, pre):
    filas = []
    for g in guias:
        nuevo = ' <span class="sello">Nuevo</span>' if g["nuevo"] else ""
        n = len(g["pasos"])
        detalle = f"{n} apartados" if n > 1 else ""
        filas.append(f"""<li class="guia">
  <a href="{pre}guias/{esc(g['slug'])}/"><span class="guia-nombre">{esc(g['titulo'])}</span>{nuevo}</a>
  <p class="guia-resumen">{esc(g['resumen'])}</p>
  {f'<p class="guia-detalle">{detalle}</p>' if detalle else ''}
</li>""")
    return '<ul class="guias" role="list">\n' + "\n".join(filas) + "\n</ul>"


def pagina_guia(sitio, g):
    indice = ""
    if g["pasos"]:
        indice = "<ul class=\"indice\">" + "".join(
            f'<li><a href="#{esc(i)}">{esc(t)}</a></li>' for i, t in g["pasos"]) + "</ul>"
    video_url = url_segura(g["video"])
    video = f'<p class="caja-video"><a href="{esc(video_url)}" rel="noopener">Ver el vídeo</a></p>' if video_url else ""
    fecha = f'<p class="caja-fecha">Actualizada el {esc(fecha_texto(g["fecha"]))}</p>' if g["fecha"] else ""
    sello = ' <span class="sello">Nuevo</span>' if g["nuevo"] else ""
    caja = f"""<aside class="caja chip-caja" aria-label="En esta guía">
<h2 class="caja-titulo">En esta guía</h2>
{fecha}{indice}{video}
</aside>"""
    cuerpo = f"""<article class="ancho proyecto">
  <p class="migas"><a href="../../#guias">Guías</a></p>
  <h1 class="proyecto-titulo">{esc(g['titulo'])}{sello}</h1>
  <p class="proyecto-resumen">{esc(g['resumen'])}</p>
  <div class="proyecto-rejilla">
    {caja}
    <div class="texto">
{g['html']}
    </div>
  </div>
</article>"""
    ruta = f"guias/{g['slug']}/"
    return pagina(sitio, g["titulo"], g["resumen"] or g["titulo"], cuerpo, 2, ruta, actual="guias",
                  og_tipo="article", og_imagen="og-guias.png",
                  ld=[migas_ld(sitio, ("Guías", "#guias"), (g["titulo"], ruta))])


# ---------------------------------------------------------------- páginas

@functools.lru_cache(maxsize=None)
def version_archivo(nombre):
    """estilo.css → estilo.css?v=<huella>: al cambiar, el navegador no sigue usando el que tenía guardado."""
    with open(os.path.join(RAIZ, "plantilla", nombre), "rb") as f:
        return f"{nombre}?v={hashlib.sha256(f.read()).hexdigest()[:10]}"


def politica_csp(sitio):
    """Qué puede cargar una página: solo lo de la propia web, más imágenes de fuera (las de los README).

    Sin scripts dentro de la página: todos van en su archivo."""
    guiones, conexiones = "'self'", "'self'"
    codigo = codigo_goatcounter(sitio)
    if codigo:  # el contador opcional de sitio.json
        guiones += " https://gc.zgo.at"
        conexiones += f" https://{codigo}.goatcounter.com"
    return (f"default-src 'self'; script-src {guiones}; style-src 'self'; img-src 'self' https: data:; "
            f"connect-src {conexiones}; object-src 'none'; base-uri 'self'; form-action 'none'")


def json_ld(datos):
    """Datos para buscadores. Es texto, no código; se escapa para que nada pueda cerrar la etiqueta."""
    texto = json.dumps(dict({"@context": "https://schema.org"}, **datos), ensure_ascii=False)
    for c in "<>&":
        texto = texto.replace(c, f"\\u{ord(c):04x}")
    return f'\n<script type="application/ld+json">{texto}</script>'


def migas_ld(sitio, *pasos):
    base = sitio["url"].rstrip("/") + "/"
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": nombre, "item": base + ruta}
        for i, (nombre, ruta) in enumerate([(sitio["titulo"], ""), *pasos], 1)]}


# imagen de la vista previa al compartir -> su texto alternativo (None: el título de la web)
OG_IMAGENES = {"og.png": None, "og-pc.png": TITULO_PC, "og-guias.png": "Guías paso a paso"}


def pagina(sitio, titulo, descripcion, cuerpo, nivel, ruta, actual="", pre=None, scripts="",
           og_tipo="website", og_imagen="og.png", ld=()):
    if pre is None:
        pre = "../" * nivel
    base = sitio["url"].rstrip("/")
    url = base + "/" + ruta
    # el menú solo lleva lo que hay
    nav = [("videos", "Vídeos", f"{pre}#videos", sitio.get("_hay_videos")),
           ("shorts", "Shorts", f"{pre}#shorts", sitio.get("_hay_shorts")),
           ("descargas", "Descargas", f"{pre}descargas/", True),
           ("guias", "Guías", f"{pre}#guias", sitio.get("_hay_guias")),
           ("canales", "Canales", f"{pre}#canales", True)]
    marca_actual = ' aria-current="page"'
    enlaces_nav = "".join(
        f'<a href="{href}"{marca_actual if clave == actual else ""}>{texto}</a>'
        for clave, texto, href, sale in nav if sale)
    # la herramienta del PC, arriba a la izquierda y bien a la vista en todas las páginas
    enlace_pc = f'<a class="enlace-pc" href="{pre}pc/"{marca_actual if actual == "pc" else ""}>{esc(TITULO_PC)}</a>'
    if any(x in cuerpo for x in ("<pre", "data-copiar=", "data-filtro=")):
        scripts = f'\n<script src="{pre}{version_archivo("ui.js")}" defer></script>' + scripts
    titulo_completo = titulo if titulo == sitio["titulo"] else f"{titulo} | {sitio['titulo']}"
    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{politica_csp(sitio)}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(titulo_completo)}</title>
<meta name="description" content="{esc(descripcion)}">
<link rel="canonical" href="{esc(url)}">
<meta property="og:title" content="{esc(titulo)}">
<meta property="og:description" content="{esc(descripcion)}">
<meta property="og:url" content="{esc(url)}">
<meta property="og:type" content="{esc(og_tipo)}">
<meta property="og:site_name" content="{esc(sitio['titulo'])}">
<meta property="og:locale" content="es_ES">
<meta property="og:image" content="{esc(base)}/{og_imagen}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{esc(OG_IMAGENES[og_imagen] or sitio['titulo'])}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{esc(base)}/{og_imagen}">{contador_visitas(sitio)}
<meta name="theme-color" content="#1d5a43">
<link rel="alternate" type="application/atom+xml" title="{esc(sitio['titulo'])}" href="{pre}feed.xml">
<link rel="icon" href="{pre}icono.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{pre}apple-touch-icon.png">
<link rel="manifest" href="{pre}manifest.webmanifest">
<link rel="preload" href="{pre}fuentes/bricolage.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="{pre}fuentes/atkinson.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{pre}{version_archivo("estilo.css")}">{"".join(json_ld(x) for x in ld)}
</head>
<body>
<a class="saltar" href="#contenido">Ir al contenido</a>
<header class="cabecera">
  <div class="ancho cabecera-fila">
    <div class="cabecera-izquierda">
      <a class="marca" href="{pre or './'}">{esc(sitio['titulo'])}</a>
      {enlace_pc}
    </div>
    <nav aria-label="Principal">{enlaces_nav}</nav>
  </div>
</header>
<main id="contenido">
{cuerpo}
</main>
<footer class="pie">
  <div class="ancho pie-fila">
    <p>Todo el código está en <a href="https://github.com/{esc(sitio['usuario'])}">GitHub</a>.
    Las novedades llegan también por <a href="{pre}feed.xml">el feed</a>.{aviso_visitas(sitio)}
    <a href="{pre}privacidad/">Privacidad</a>.</p>
    <p class="pie-canales">{enlaces_canales(sitio, clase="")}</p>
  </div>
</footer>
{scripts}
</body>
</html>
"""


def codigo_goatcounter(sitio):
    codigo = str(sitio.get("goatcounter") or "").strip().lower()
    return codigo if re.match(r"^[a-z0-9][a-z0-9-]{1,60}$", codigo) else ""


def contador_visitas(sitio):
    codigo = codigo_goatcounter(sitio)
    if not codigo:
        return ""
    return (f'\n<script data-goatcounter="https://{codigo}.goatcounter.com/count" '
            'async src="https://gc.zgo.at/count.js"></script>')


def aviso_visitas(sitio):
    if not codigo_goatcounter(sitio):
        return ""
    return (' Las visitas se cuentan con <a href="https://www.goatcounter.com">GoatCounter</a>, '
            'sin cookies y sin guardar datos de quien entra.')


def enlaces_canales(sitio, clase="canal", detalle=True):
    return "".join(
        f'<a class="{clase}" href="{esc(c["url"])}" rel="noopener">'
        f'<span class="canal-texto">{esc(c["texto"])}</span>'
        + (f'<span class="canal-detalle">{esc(c.get("detalle"))}</span>' if clase and detalle and c.get("detalle") else "")
        + "</a>"
        for c in sitio.get("canales", []))


def boton_destacado(sitio):
    """El botón dorado de debajo del título de la portada («destacado» en sitio.json); sin él, nada."""
    d = sitio.get("destacado") or {}
    url = url_segura(d.get("url"))
    return f'\n  <a class="pad destacado" href="{esc(url)}">{esc(d["texto"])}</a>' if url and d.get("texto") else ""


def estado_proyecto(p):
    """Versión y fecha, o cuántos payloads hay, y las descargas."""
    rel = p["release"]
    if rel:
        estado = f'{esc(rel["tag"])}{" (beta)" if rel["beta"] else ""}, {esc(fecha_texto(rel["fecha"]))}'
    elif p["catalogo"]:
        estado = f'{len(p["catalogo"]["payloads"])} payloads'
        # la fecha en que cambió la lista por última vez, como «Actualizado el …» de los demás
        if p["catalogo"].get("actualizado"):
            estado += f'<span class="chip-descargas">Actualizados el {esc(fecha_texto(p["catalogo"]["actualizado"]))}</span>'
    else:
        estado = f'Actualizado el {esc(fecha_texto(p["actualizado"]))}'
    if p.get("descargas"):
        estado += f'<span class="chip-descargas">{descargas_texto(p["descargas"])}</span>'
    return estado


def botones_extra(p):
    """Los botones que pone su nota con «descarga:», solo con direcciones seguras."""
    return "".join(f'<a class="pad" href="{esc(url_segura(u))}"><span class="pad-nombre">{esc(t)}</span></a>'
                   for t, u in p["extra_descargas"] if url_segura(u))


def botones_proyecto(p, pre):
    """Los botones de su chip: el archivo de la última versión, la lista de payloads y su dirección, o los de su nota."""
    rel, ruta = p["release"], f'{pre}proyectos/{esc(p["slug"])}/'
    if rel:
        archivos = [a for a in rel["archivos"] if not es_archivo_auxiliar(a["nombre"])]
        if archivos:
            return boton_archivo(archivos[0])
        return f'<a class="pad" href="{ruta}#descarga"><span class="pad-nombre">Descargar</span></a>'
    if p["catalogo"]:
        botones = f'<a class="pad" href="{ruta}#lista"><span class="pad-nombre">Ver la lista</span></a>'
        url = url_segura(p["catalogo_url"])
        if url:
            botones += f'<button type="button" class="pad pad-hueco" data-copiar="{esc(url)}" hidden>Copiar dirección</button>'
        return botones
    return botones_extra(p) or f'<a class="pad" href="{ruta}"><span class="pad-nombre">Ver el proyecto</span></a>'


def chip_proyecto(p, pre):
    nuevo = '<span class="sello">Nuevo</span>' if p["nuevo"] else ""
    return f"""<li class="chip">
  <div class="chip-cuerpo">
    <h3 class="chip-titulo"><a href="{pre}proyectos/{esc(p['slug'])}/"><span class="chip-nombre">{esc(p['titulo'])}</span></a>{nuevo}</h3>
    <p class="chip-resumen">{esc(p['resumen']) or 'Sin descripción todavía.'}</p>
    <p class="chip-estado">{estado_proyecto(p)}</p>
    <div class="pads">{botones_proyecto(p, pre)}</div>
  </div>
</li>"""


def fila_proyecto(p, pre):
    """Detrás del canal: en pequeño, solo el nombre y para qué sirve."""
    nuevo = ' <span class="sello">Nuevo</span>' if p["nuevo"] else ""
    return f"""<li class="detras-fila">
  <h3 class="detras-nombre"><a href="{pre}proyectos/{esc(p['slug'])}/">{esc(p['titulo'])}</a>{nuevo}</h3>
  <p>{esc(recortar(p['resumen'], 130)) or 'Sin descripción todavía.'}</p>
</li>"""


def portada(sitio, proyectos, guias=(), videos=None):
    videos = videos or {}
    descargas = [p for p in proyectos if p["seccion"] == "descargas"]
    detras = [p for p in proyectos if p["seccion"] != "descargas"]
    if descargas:
        lista = "\n".join(chip_proyecto(p, "") for p in descargas)
        bloque = f'<ul class="chips" role="list">\n{lista}\n</ul>\n  <p class="a-descargas"><a href="descargas/">Ver todas las descargas en una página</a></p>'
    else:
        bloque = '<p class="vacio">Todavía no hay nada para descargar. En cuanto un proyecto publique una versión, aparecerá aquí solo.</p>'
    bloque_guias = ""
    if guias:
        bloque_guias = f"""<section class="ancho seccion" id="guias" aria-labelledby="t-guias">
  {cabeza_seccion("guias", "Guías prácticas")}
  {lista_guias(guias, "")}
</section>
"""
    bloque_detras = ""
    if detras:
        bloque_detras = f"""<section class="ancho seccion" id="detras" aria-labelledby="t-detras">
  {cabeza_seccion("detras", "Detrás del canal")}
  <ul class="detras" role="list">
{chr(10).join(fila_proyecto(p, "") for p in detras)}
  </ul>
</section>
"""
    # «proyectos» era el nombre de esta sección: los enlaces viejos a /#proyectos siguen llegando
    cuerpo = f"""<section class="portada ancho">
  <div class="placa-titulo">
    <h1 class="portada-titulo">{esc(sitio['titulo'])}</h1>
    <p class="portada-lema">{esc(sitio.get('lema', ''))}</p>
  </div>{boton_destacado(sitio)}
  <div class="rapidos">{enlaces_canales(sitio, clase="rapido", detalle=False)}</div>
</section>
{bloque_videos(sitio, videos.get("largos"))}{bloque_shorts(sitio, videos.get("shorts"))}<section class="ancho seccion" id="descargas" aria-labelledby="t-descargas">
  <span id="proyectos"></span>
  {cabeza_seccion("descargas", "Descargas destacadas")}
  {bloque}
</section>
{bloque_guias}{bloque_directos(sitio, videos.get("directos"))}{bloque_detras}<section class="ancho seccion" id="canales" aria-labelledby="t-canales">
  {cabeza_seccion("canales", "Canales")}
  <div class="canales">{enlaces_canales(sitio)}</div>
</section>"""
    base = sitio["url"].rstrip("/") + "/"
    return pagina(sitio, sitio["titulo"], sitio.get("lema", ""), cuerpo, 0, "", actual="", ld=[{
        "@type": "WebSite", "name": sitio["titulo"], "url": base, "description": sitio.get("lema", ""), "inLanguage": "es-ES",
        "publisher": {"@type": "Organization", "name": sitio["titulo"], "url": base, "logo": base + "apple-touch-icon.png",
                      "sameAs": [c["url"] for c in sitio.get("canales", [])]}}])


def pagina_pc(sitio):
    cuerpo = f"""<section class="ancho seccion pc">
  <h1 class="pagina-titulo">{esc(TITULO_PC)}</h1>
  <p class="pagina-lema">Elige lo que tienes o lo que quieres comprar y te digo qué le va, si encaja con lo demás, a qué velocidad irá la memoria, si el procesador trae gráfica, si la tarjeta gráfica cabe en la caja y si la fuente puede con ella. Vale en los dos sentidos: de la placa a la memoria y de la memoria a la placa, de la caja a la gráfica y de la gráfica a la caja.</p>
  <p class="visual-oculto" role="status" id="pc-estado"></p>
  <div id="pc-app" class="pc-app">
    <p class="pc-cargando">Cargando piezas…</p>
    <noscript><p class="pc-error">Esta herramienta necesita JavaScript.</p></noscript>
  </div>
  <section class="pc-bloque pc-creditos" aria-labelledby="t-creditos">
    <h2 id="t-creditos">De dónde sale todo</h2>
    <p>Las piezas son de <a href="https://github.com/buildcores/buildcores-open-db" rel="noopener">BuildCores OpenDB</a>, con licencia <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/deed.es" rel="noopener">CC BY-NC-SA 4.0</a>, adaptadas aquí: menos campos, nombres limpios y sin los datos que no cuadran. Se actualizan solas cada día.<span id="pc-fecha"></span> Los datos adaptados se pueden usar con la misma licencia.</p>
    <p>Las reglas (qué chipset admite qué procesador, velocidades oficiales de memoria, PCIe, qué fuente pide cada gráfica, anclajes de disipadores) están sacadas a mano de las fichas de los fabricantes y de pruebas publicadas, y cada dato enlaza su fuente. Las medidas de cajas, gráficas y disipadores salen de la ficha de cada pieza en BuildCores; las que estaban mal y se han comprobado, corregidas a mano con su fuente. Las cuentas de la fuente de alimentación que no tienen dato oficial salen como «Estimación», con su horquilla. Es orientativo: antes de comprar, mira la lista de procesadores y de memorias (QVL) de tu placa y las medidas en la web del fabricante.</p>
    <div id="pc-fuentes"></div>
  </section>
</section>"""
    scripts = '\n<script src="logica.js"></script>\n<script src="app.js"></script>'
    return pagina(sitio, TITULO_PC, LEMA_PC, cuerpo, 1, "pc/", actual="pc", scripts=scripts, og_imagen="og-pc.png",
                  ld=[migas_ld(sitio, (TITULO_PC, "pc/"))])


def boton_archivo(a):
    return (f'<a class="pad" href="{esc(a["url"])}" download>'
            f'<span class="pad-nombre">{esc(a["nombre"])}</span>'
            f'<span class="pad-tamano">{esc(tamano_texto(a["tamano"]))}</span></a>')


def caja_descarga(p):
    rel = p["release"]
    filas = []
    if rel:
        beta = ' <span class="sello">Beta</span>' if rel["beta"] else ""
        filas.append(f'<p class="caja-version">{esc(rel["tag"])}{beta}</p>')
        filas.append(f'<p class="caja-fecha">Publicada el {esc(fecha_texto(rel["fecha"]))}</p>')
        if rel["archivos"]:
            filas.append('<div class="pads">' + "".join(boton_archivo(a) for a in rel["archivos"]) + "</div>")
        else:
            filas.append(f'<div class="pads"><a class="pad" href="{esc(p["url_repo"])}/archive/refs/tags/{esc(urllib.parse.quote(rel["tag"]))}.zip">'
                         '<span class="pad-nombre">Código de esta versión (zip)</span></a></div>')
        if p.get("descargas"):
            filas.append(f'<p class="caja-fecha">{descargas_texto(p["descargas"])} en total</p>')
        filas.append(f'<p class="caja-mas"><a href="{esc(p["url_repo"])}/releases">Versiones anteriores</a></p>')
    extras_validos = [(texto, url_segura(url)) for texto, url in p["extra_descargas"] if url_segura(url)]
    for texto, url in extras_validos:
        filas.append(f'<div class="pads"><a class="pad" href="{esc(url)}"><span class="pad-nombre">{esc(texto)}</span></a></div>')
    if not rel and not extras_validos:
        if p["catalogo"]:
            filas.append(f'<p class="caja-version">{len(p["catalogo"]["payloads"])} payloads</p>')
            if fechas_catalogo(p["catalogo"]):
                filas.append(f'<p class="caja-fecha">{esc(fechas_catalogo(p["catalogo"]))}</p>')
            filas.append('<p class="caja-fecha">La lista completa está más abajo.</p>')
        else:
            filas.append('<p class="caja-fecha">Todavía no tiene versiones publicadas.</p>')
            filas.append(f'<div class="pads"><a class="pad" href="{esc(p["url_repo"])}/archive/refs/heads/{esc(p["rama"])}.zip">'
                         '<span class="pad-nombre">Código (zip)</span></a></div>')
    video_url = url_segura(p["video"])
    if video_url:
        titulo_v = f'<span class="caja-video-titulo">{esc(p["video_titulo"])}</span>' if p.get("video_titulo") else ""
        filas.append(f'<p class="caja-video"><a href="{esc(video_url)}" target="_blank" rel="noopener">Ver el vídeo</a>{titulo_v}</p>')
    filas.append(f'<p class="caja-mas"><a href="{esc(p["url_repo"])}">Código en GitHub</a></p>')
    return '<aside class="caja chip-caja" id="descarga" aria-label="Descarga">\n<h2 class="caja-titulo">Descarga</h2>\n' + "\n".join(filas) + "\n</aside>"


def fechas_catalogo(cat):
    partes = []
    if cat.get("actualizado"):
        partes.append(f"actualizados el {fecha_texto(cat['actualizado'])}")
    if cat.get("analizado"):
        partes.append(f"analizados por última vez el {fecha_hora_texto(cat['analizado'])}")
    if not partes:
        return ""
    texto = " · ".join(partes)
    return texto[0].upper() + texto[1:] + "."


def tabla_catalogo(p):
    cat = p["catalogo"]
    cat_url = url_segura(p["catalogo_url"])
    if cat is None:
        if cat_url:
            return (f'<section class="catalogo"><h2 id="lista">Lista de payloads</h2>'
                    f'<p>Ahora mismo no se puede leer la lista. Está en <a href="{esc(cat_url)}">{esc(cat_url)}</a>.</p></section>')
        return ""
    grupos = {}
    for x in cat["payloads"]:
        grupos.setdefault(x.get("category") or "Otros", []).append(x)
    partes = []
    if cat_url and esc(cat_url) not in p["html_nota"] + p["html_readme"]:
        partes.append(f"""<p>Es un repositorio para <a href="https://github.com/itsPLK/ps5-payload-manager" rel="noopener">PS5 Payload Manager</a>.
Lo añades una vez y tienes la lista de abajo para descargar e instalar desde la consola. Se actualiza solo.</p>
<h2 id="como-anadirlo">Cómo añadirlo</h2>
<ol>
<li>Abre Payload Manager en la PS5.</li>
<li>Entra en <strong>Settings</strong> (la rueda dentada) y luego en <strong>Manage Sources</strong>.</li>
<li>Pulsa <strong>Add Source</strong>, pega esta dirección y pulsa <strong>Add</strong>:</li>
</ol>
<pre><code>{esc(cat_url)}</code></pre>""")
    partes.append('<section class="catalogo"><h2 id="lista">Lista de payloads</h2>')
    if fechas_catalogo(cat):
        partes.append(f'<p class="catalogo-fechas">{esc(fechas_catalogo(cat))}</p>')
    for grupo in sorted(grupos, key=str.lower):
        partes.append(f"<h3>{esc(grupo)}</h3><ul class=\"payloads\" role=\"list\">")
        for x in sorted(grupos[grupo], key=lambda x: (x.get("name") or "").lower()):
            ver = f' <span class="payload-version">{esc(x.get("version"))}</span>' if x.get("version") else ""
            autor = f'<span class="payload-autor">de {esc(x.get("author"))}</span>' if x.get("author") else ""
            origen_url = url_segura(x.get("source"))
            origen = f' <a href="{esc(origen_url)}" rel="noopener">Proyecto original</a>' if origen_url else ""
            fecha = (f'<p class="payload-fecha">Actualizado el <time datetime="{esc(fecha_corta(x["last_update"]))}">'
                     f'{esc(fecha_texto(x["last_update"]))}</time></p>') if x.get("last_update") else ""
            dl_url = url_segura(x.get("url"))
            descarga = f'<a class="pad pad-peque" href="{esc(dl_url)}"><span class="pad-nombre">Descargar .elf</span></a>' if dl_url else ""
            partes.append(
                f'<li class="payload"><p class="payload-nombre">{esc(x.get("name"))}{ver} {autor}</p>{fecha}'
                f'<p class="payload-desc">{esc(x.get("description") or "")}</p>'
                f'<p class="payload-enlaces">{descarga}{origen}</p></li>')
        partes.append("</ul>")
    partes.append("</section>")
    return "".join(partes)


def programa_ld(sitio, p):
    """La ficha del programa para buscadores, solo si tiene algo que descargar."""
    rel = p["release"]
    if not rel or not rel["archivos"]:
        return None
    archivo = next((a for a in rel["archivos"] if not es_archivo_auxiliar(a["nombre"])), rel["archivos"][0])
    ficha = {"@type": "SoftwareApplication", "name": p["titulo"], "description": p["resumen"],
             "url": f"{sitio['url'].rstrip('/')}/proyectos/{p['slug']}/", "downloadUrl": archivo["url"],
             "softwareVersion": rel["tag"], "applicationCategory": "UtilitiesApplication",
             "offers": {"@type": "Offer", "price": "0", "priceCurrency": "EUR"},
             "author": {"@type": "Organization", "name": sitio["titulo"], "url": sitio["url"].rstrip("/") + "/"}}
    if p.get("sistema"):
        ficha["operatingSystem"] = p["sistema"]
    return ficha


def pagina_proyecto(sitio, p):
    rel = p["release"]
    ancla, nombre_seccion = ("descargas", "Descargas") if p["seccion"] == "descargas" else ("detras", "Detrás del canal")
    novedades = ""
    if rel and rel["notas"]:
        novedades = f'<section class="novedades"><h2 id="novedades">Novedades de la {esc(rel["tag"])}</h2>{rel["notas"]}</section>'
    sello = ' <span class="sello">Nuevo</span>' if p["nuevo"] else ""
    contenido = p["html_nota"] + p["html_readme"]
    if not contenido and not p["catalogo"]:
        contenido = f'<p>Este proyecto aún no tiene explicación. Mientras tanto, el código está en <a href="{esc(p["url_repo"])}">GitHub</a>.</p>'
    cuerpo = f"""<article class="ancho proyecto">
  <p class="migas"><a href="../../#{ancla}">{nombre_seccion}</a></p>
  <h1 class="proyecto-titulo">{esc(p['titulo'])}{sello}</h1>
  <p class="proyecto-resumen">{esc(p['resumen'])}</p>
  <div class="proyecto-rejilla">
    {caja_descarga(p)}
    <div class="texto">
{contenido}
{tabla_catalogo(p)}
{novedades}
    </div>
  </div>
</article>"""
    ruta = f"proyectos/{p['slug']}/"
    programa = programa_ld(sitio, p)
    return pagina(sitio, p["titulo"], p["resumen"] or p["titulo"], cuerpo, 2, ruta, actual=ancla,
                  ld=[migas_ld(sitio, (nombre_seccion, f"#{ancla}"), (p["titulo"], ruta))] + ([programa] if programa else []))


def pagina_descargas(sitio, proyectos):
    bloques = []
    for p in proyectos:
        rel = p["release"]
        enlace = f'../proyectos/{esc(p["slug"])}/'
        extras = [(t, url_segura(u)) for t, u in p["extra_descargas"] if url_segura(u)]
        if rel and rel["archivos"]:
            detalle = f'{esc(rel["tag"])}{" (beta)" if rel["beta"] else ""}, {esc(fecha_texto(rel["fecha"]))}'
            if p.get("descargas"):
                detalle += f'. {descargas_texto(p["descargas"])}'
            pads = "".join(boton_archivo(a) for a in rel["archivos"])
        elif p["catalogo"]:
            detalle = f'{len(p["catalogo"]["payloads"])} payloads para Payload Manager'
            if fechas_catalogo(p["catalogo"]):
                detalle += f'. {esc(fechas_catalogo(p["catalogo"]))}'
            pads = f'<a class="pad" href="{enlace}#lista"><span class="pad-nombre">Ver la lista</span></a>'
        elif extras:
            detalle = f'Actualizado el {esc(fecha_texto(p["actualizado"]))}'
            pads = ""
        else:
            continue
        pads += "".join(f'<a class="pad" href="{esc(u)}"><span class="pad-nombre">{esc(t)}</span></a>' for t, u in extras)
        bloques.append(f"""<li class="descarga">
  <div class="descarga-info"><h2><a href="{enlace}">{esc(p['titulo'])}</a></h2><p>{detalle}</p></div>
  <div class="pads">{pads}</div>
</li>""")
    lista = ('<ul class="descargas" role="list">' + "\n".join(bloques) + "</ul>") if bloques else \
        '<p class="vacio">Todavía no hay nada para descargar. Cuando un proyecto publique una versión, saldrá aquí.</p>'
    cuerpo = f"""<section class="ancho seccion">
  <h1 class="pagina-titulo">Descargas</h1>
  <p class="pagina-lema">La última versión de cada proyecto. Los archivos de cada versión vienen de las releases de GitHub.</p>
  {lista}
</section>"""
    return pagina(sitio, "Descargas", "La última versión de cada proyecto.", cuerpo, 1, "descargas/", actual="descargas",
                  ld=[migas_ld(sitio, ("Descargas", "descargas/"))])


PRIVACIDAD_FECHA = "2026-12-25"


def pagina_privacidad(sitio):
    """Política de privacidad de la web y de las herramientas propias que usan cuentas de Google (la API de
    YouTube pide esta página). Tiene que decir lo que hace el código de las herramientas: si cambian los permisos
    o lo que se envía fuera, hay que cambiarla y ponerle fecha nueva (PRIVACIDAD_FECHA)."""
    if str(sitio.get("goatcounter") or "").strip():
        visitas = ("<p>Cuenta las visitas con GoatCounter, que no usa cookies ni guarda datos que te "
                   "identifiquen: solo la página vista, el país aproximado y el tipo de navegador.</p>")
    else:
        visitas = "<p>No cuenta visitas ni usa rastreadores ni herramientas de analítica.</p>"
    usuario = esc(sitio["usuario"])
    cuerpo = f"""<article class="ancho proyecto">
  <h1 class="proyecto-titulo">Política de privacidad</h1>
  <p class="proyecto-resumen">Qué datos tocan esta web y las herramientas de Cacharrear con Juan.
  Actualizada el {esc(fecha_texto(PRIVACIDAD_FECHA + "T12:00:00Z"))}.</p>
  <div class="texto">
<h2 id="web">Esta web</h2>
<p>Es una web estática alojada en GitHub Pages. No tiene formularios, no pide registrarse y no usa
cookies propias.</p>
{visitas}
<p>GitHub, como servicio de alojamiento, puede registrar datos técnicos de las visitas (como la
dirección IP) según su <a href="https://docs.github.com/es/site-policy/privacy-policies/github-general-privacy-statement" rel="noopener">declaración de privacidad</a>.</p>

<h2 id="herramientas">Herramientas de YouTube</h2>
<p>directo-a-shorts y cacharrear-idiomas son dos herramientas propias que funcionan en GitHub Actions. Solo
trabajan con los dos canales de su dueño, <a href="https://www.youtube.com/@CacharrearconJuan" rel="noopener">@CacharrearconJuan</a>
y <a href="https://www.youtube.com/@DirectoconJuan" rel="noopener">@DirectoconJuan</a>. No son un servicio abierto:
nadie más puede registrarse ni conectar su cuenta.</p>

<h3 id="directo-a-shorts">directo-a-shorts</h3>
<p><a href="https://github.com/{usuario}/directo-a-shorts" rel="noopener">directo-a-shorts</a> propone Shorts con los
mejores momentos de los directos y de los vídeos largos. Los que elige el dueño los monta, los sube y los programa en
su canal: Directo con Juan o Cacharrear con Juan.</p>
<p><strong>Permisos de Google que usa:</strong></p>
<ul>
<li><code>youtube.upload</code>: subir y programar los Shorts.</li>
<li><code>youtube.readonly</code>: comprobar que la autorización es del canal correcto, leer los datos de sus vídeos
(título, fecha, duración, estado y visitas) y no publicar dos veces el mismo Short.</li>
</ul>
<p><strong>Qué envía a servicios externos</strong> de transcripción e inteligencia artificial, como Groq, Google
Gemini, OpenRouter o Z.ai, para que propongan recortes, títulos y descripciones:</p>
<ul>
<li>Texto: lo que se dice o se lee en el vídeo y su título. También los títulos y las visitas de algunos Shorts
públicos, y las ideas que el dueño ha elegido o descartado.</li>
<li>Imágenes: fotogramas sueltos del vídeo.</li>
<li>Audio: el de los vídeos largos y el de algunos trozos de los directos.</li>
</ul>

<h3 id="cacharrear-idiomas">cacharrear-idiomas</h3>
<p>cacharrear-idiomas traduce los vídeos de Cacharrear con Juan. Sube a YouTube los títulos y las descripciones en otros
idiomas y los subtítulos, también los de español. No cambia el título ni la descripción originales. Los capítulos y el
audio doblado solo los prepara: los pone el dueño a mano.</p>
<p><strong>Permisos de Google que usa:</strong></p>
<ul>
<li><code>youtube.readonly</code>: encontrar los vídeos nuevos del canal y leer su título, su descripción y las
traducciones que ya tienen.</li>
<li><code>youtube.force-ssl</code>: guardar las traducciones y subir los subtítulos. Es un permiso amplio, que también
deja cambiar otras cosas del canal; la herramienta solo lo usa para esto y para comprobar antes qué hay puesto.</li>
</ul>
<p><strong>Qué envía a servicios externos:</strong></p>
<ul>
<li>A servicios de transcripción e inteligencia artificial, como Groq y Google Gemini: el audio del vídeo, su título, su
descripción, lo que se dice en él y las traducciones, para transcribir, traducir y revisar.</li>
<li>A un servicio de voces de Microsoft: el texto traducido, para el audio doblado.</li>
</ul>

<h3 id="datos">Los datos de las dos herramientas</h3>
<p><strong>Qué datos de Google tocan:</strong> solo los de esos dos canales. No leen datos de otras cuentas, ni
comentarios, ni la lista de suscriptores, ni el correo.</p>
<p><strong>Dónde se guardan:</strong> los permisos de acceso (los tokens de refresco), como secretos cifrados en GitHub.
Los vídeos se procesan en máquinas temporales de GitHub que se borran al terminar. En GitHub queda además un registro de
trabajo que puede ver cualquiera, con los identificadores, títulos, fechas y estado de vídeos y Shorts, y las visitas de
algunos. Los textos y audios traducidos de un vídeo público se guardan allí 7 días. De los vídeos largos que aún no son
públicos, lo que los identifica va cifrado.</p>
<p><strong>Con quién se comparten:</strong> con los servicios externos de arriba y con Telegram, por donde le llegan al
dueño los avisos, las propuestas y los archivos. No se venden ni se usan para publicidad, y las herramientas no entrenan
modelos con ellos. Cada servicio trata lo que recibe según sus propias condiciones.</p>
<p>El uso y la transferencia de la información recibida de las API de Google se rigen por la
<a href="https://developers.google.com/terms/api-services-user-data-policy" rel="noopener">Política de datos de usuario de los servicios de API de Google</a>,
incluidos los requisitos de uso limitado.</p>
<p>Las dos herramientas usan los servicios de la API de YouTube: se aplican las
<a href="https://www.youtube.com/t/terms" rel="noopener">Condiciones del servicio de YouTube</a> y la
<a href="https://policies.google.com/privacy" rel="noopener">Política de privacidad de Google</a>.</p>
<p><strong>Cómo retirar los permisos:</strong> en
<a href="https://myaccount.google.com/permissions" rel="noopener">myaccount.google.com/permissions</a>,
elige la aplicación y quita el acceso. Desde ese momento deja de poder leer o cambiar nada en el canal.</p>

<h2 id="contacto">Contacto</h2>
<p>Para cualquier duda sobre esta política, escribe por
<a href="https://t.me/CacharrearconJuan" rel="noopener">Telegram</a> o abre una incidencia en
<a href="https://github.com/{usuario}/directo-a-shorts/issues" rel="noopener">GitHub</a>.</p>
  </div>
</article>"""
    return pagina(sitio, "Política de privacidad",
                  "Qué datos tocan la web de Cacharrear con Juan y sus herramientas de YouTube, y qué envían a otros servicios.",
                  cuerpo, 1, "privacidad/", ld=[migas_ld(sitio, ("Política de privacidad", "privacidad/"))])


def pagina_404(sitio):
    base = esc(sitio["url"].rstrip("/") + "/")
    cuerpo = f"""<section class="ancho seccion">
  <h1 class="pagina-titulo">Esta página no existe</h1>
  <p class="pagina-lema">Puede que el proyecto haya cambiado de nombre. Todos están en la portada.</p>
  <p><a class="pad" href="{base}"><span class="pad-nombre">Ir a la portada</span></a></p>
</section>"""
    # el 404 se sirve en cualquier ruta: enlaces absolutos
    return pagina(sitio, "Página no encontrada", "", cuerpo, 0, "404.html", pre=sitio["url"].rstrip("/") + "/")


def feed(sitio, proyectos, guias=()):
    base = sitio["url"].rstrip("/")
    dominio = urllib.parse.urlsplit(base).netloc
    entradas = []
    for p in proyectos:
        url = f"{base}/proyectos/{p['slug']}/"
        if p["creado"]:
            entradas.append((p["creado"], f"tag:{dominio},2026:repo-{p['repo'].lower()}",
                             f"Nuevo proyecto: {p['titulo']}", url, p["resumen"]))
        r = p["release"]
        if r and r["fecha"]:
            entradas.append((r["fecha"], f"tag:{dominio},2026:release-{r['id']}",
                             f"{p['titulo']} {r['tag']}", url + "#descarga", f"Nueva versión de {p['titulo']}."))
    for gu in guias:
        if gu["fecha"]:
            entradas.append((gu["fecha"], f"tag:{dominio},2026:guia-{gu['slug']}",
                             f"Guía: {gu['titulo']}", f"{base}/guias/{gu['slug']}/", gu["resumen"]))
    entradas.sort(key=lambda e: (fecha_local(e[0]), e[1]), reverse=True)
    entradas = entradas[:30]
    actualizado = entradas[0][0] if entradas else "2026-01-01T00:00:00Z"
    xml = [f'<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom" xml:lang="es">',
           f"<title>{esc(sitio['titulo'])}</title>",
           f'<link href="{esc(base)}/"/>', f'<link rel="self" href="{esc(base)}/feed.xml"/>',
           f"<id>{esc(base)}/</id>", f"<updated>{esc(actualizado)}</updated>",
           f"<author><name>{esc(sitio['titulo'])}</name></author>"]
    for fecha, ident, titulo, url, resumen in entradas:
        xml.append(f'<entry><title>{esc(titulo)}</title><link href="{esc(url)}"/><id>{esc(ident)}</id>'
                   f"<updated>{esc(fecha)}</updated><summary>{esc(resumen)}</summary></entry>")
    xml.append("</feed>\n")
    return "\n".join(xml)


def mapa_sitio(sitio, proyectos, guias=()):
    base = sitio["url"].rstrip("/")

    def cambio(p):
        # la misma fecha que enseña su chip: versión, lista de payloads o último cambio en el código
        fecha = (p["release"] or {}).get("fecha") or (p["catalogo"] or {}).get("actualizado") or p["actualizado"]
        return fecha_corta(fecha)

    urls = ([(f"{base}/{r}", "") for r in ("", "pc/", "descargas/", "privacidad/")]
            + [(f"{base}/proyectos/{p['slug']}/", cambio(p)) for p in proyectos]
            + [(f"{base}/guias/{g['slug']}/", fecha_corta(g["fecha"])) for g in guias])
    filas = "".join(f"<url><loc>{esc(u)}</loc>{f'<lastmod>{f}</lastmod>' if f else ''}</url>" for u, f in urls)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{filas}</urlset>\n'


# ---------------------------------------------------------------- todo junto

ARCHIVOS_PC = ("logica.js", "app.js", "reglas.json")
DATOS_PC = ("cpu.json", "placas.json", "ram.json", "ssd.json", "graficas.json", "fuentes.json", "cajas.json",
            "disipadores.json", "meta.json")


def comprobar_pc(carpeta_datos):
    """La herramienta del PC necesita sus archivos y sus datos (los genera web/datos_pc.py)."""
    for f in ARCHIVOS_PC:
        if not os.path.isfile(os.path.join(RAIZ, "pc", f)):
            raise ErrorWeb(f"Falta pc/{f}")
    for f in DATOS_PC:
        ruta = os.path.join(carpeta_datos, f)
        if not os.path.isfile(ruta):
            raise ErrorWeb(f"Faltan los datos del PC: no está {ruta} (se generan con web/datos_pc.py)")
        try:
            with open(ruta, encoding="utf-8") as fh:
                json.load(fh)
        except ValueError as e:
            raise ErrorWeb(f"{ruta} no es un JSON válido: {e}")


ARCHIVOS_VUELOS = ("index.html", "logica.js", "app.js", "estilos.css", "sw.js", "manifest.webmanifest", "icono.svg",
                   "icono-192.png", "icono-512.png", "apple-touch-icon.png")


def copiar_vuelos(salida):
    """vuelos/: herramienta personal, aparte de la web. No se enlaza desde ninguna página ni sale en el mapa del sitio.

    La versión (huella de sus archivos) va en las direcciones y en el service worker: al cambiar algo, se renueva."""
    origen = os.path.join(RAIZ, "vuelos")
    contenido = {}
    for f in ARCHIVOS_VUELOS:
        try:
            with open(os.path.join(origen, f), "rb") as fh:
                contenido[f] = fh.read()
        except FileNotFoundError:
            raise ErrorWeb(f"Falta vuelos/{f}") from None
    version = hashlib.sha256(b"\0".join(contenido[f] for f in ARCHIVOS_VUELOS)).hexdigest()[:10].encode()
    os.makedirs(os.path.join(salida, "vuelos"), exist_ok=True)
    for f, datos in contenido.items():
        if f in ("index.html", "sw.js"):
            if b"__VERSION__" not in datos:
                raise ErrorWeb(f"vuelos/{f}: falta __VERSION__")
            datos = datos.replace(b"__VERSION__", version)
        with open(os.path.join(salida, "vuelos", f), "wb") as fh:
            fh.write(datos)


def generar(api, sitio, salida, carpeta_notas, ahora, carpeta_guias=None, ruta_enlaces=None, carpeta_pc_datos=None,
            ruta_cache_youtube=None, esperas_youtube=(), ruta_respaldo_youtube=None):
    carpeta_pc_datos = carpeta_pc_datos or os.path.join(RAIZ, "datos-pc")
    comprobar_pc(carpeta_pc_datos)
    guias = preparar_guias(carpeta_guias or os.path.join(RAIZ, "guias"), ahora)
    proyectos = preparar_proyectos(api, sitio, carpeta_notas, ahora)
    videos, todos, listas = leer_videos(api, sitio, ruta_cache_youtube, esperas_youtube, ruta_respaldo_youtube, ahora)
    sitio = dict(sitio, _hay_guias=bool(guias), _hay_videos=bool(videos["largos"]), _hay_shorts=bool(videos["shorts"]))
    enlazar_videos(sitio, proyectos, todos, ruta_enlaces, guias)
    if os.path.exists(salida):
        shutil.rmtree(salida)
    archivos = {
        "index.html": portada(sitio, proyectos, guias, videos),
        "pc/index.html": pagina_pc(sitio),
        "descargas/index.html": pagina_descargas(sitio, proyectos),
        "404.html": pagina_404(sitio),
        "privacidad/index.html": pagina_privacidad(sitio),
        "feed.xml": feed(sitio, proyectos, guias),
        "sitemap.xml": mapa_sitio(sitio, proyectos, guias),
        "robots.txt": f"User-agent: *\nAllow: /\nDisallow: /vuelos/\nSitemap: {sitio['url'].rstrip('/')}/sitemap.xml\n",
        ".nojekyll": "",
        LISTAS_WEB: texto_listas(listas),
    }
    for p in proyectos:
        archivos[f"proyectos/{p['slug']}/index.html"] = pagina_proyecto(sitio, p)
    for gu in guias:
        archivos[f"guias/{gu['slug']}/index.html"] = pagina_guia(sitio, gu)
    for v in (v for lista in videos.values() for v in lista):
        if v["miniatura"]:
            os.makedirs(os.path.join(salida, "videos"), exist_ok=True)
            with open(os.path.join(salida, "videos", v["id"] + ".jpg"), "wb") as f:
                f.write(v["miniatura"])
    for ruta, texto in archivos.items():
        destino = os.path.join(salida, ruta)
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        with open(destino, "w", encoding="utf-8", newline="\n") as f:
            f.write(texto)
    plantilla = os.path.join(RAIZ, "plantilla")
    for carpeta, _, ficheros in os.walk(plantilla):
        for f in ficheros:
            origen = os.path.join(carpeta, f)
            destino = os.path.join(salida, os.path.relpath(origen, plantilla))
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            shutil.copyfile(origen, destino)
    # la herramienta del PC: su código, sus reglas y las piezas del día
    os.makedirs(os.path.join(salida, "pc", "datos"), exist_ok=True)
    for f in ARCHIVOS_PC:
        shutil.copyfile(os.path.join(RAIZ, "pc", f), os.path.join(salida, "pc", f))
    for f in DATOS_PC:
        shutil.copyfile(os.path.join(carpeta_pc_datos, f), os.path.join(salida, "pc", "datos", f))
    copiar_vuelos(salida)
    # huella: cambia solo si cambia algo de la web
    h = hashlib.sha256()
    for carpeta, _, ficheros in sorted(os.walk(salida)):
        for f in sorted(ficheros):
            ruta = os.path.join(carpeta, f)
            rel = os.path.relpath(ruta, salida).replace(os.sep, "/")
            h.update(rel.encode() + b"\0")
            with open(ruta, "rb") as fh:
                h.update(fh.read())
    huella = h.hexdigest()
    with open(os.path.join(salida, "huella.txt"), "w", encoding="utf-8") as f:
        f.write(huella + "\n")
    return proyectos, guias, huella


def main(argv=None):
    ap = argparse.ArgumentParser(description="Genera la web desde los repos públicos de GitHub.")
    ap.add_argument("--salida", default="_site")
    ap.add_argument("--sitio", default=os.path.join(RAIZ, "sitio.json"))
    ap.add_argument("--notas", default=os.path.join(RAIZ, "notas"))
    ap.add_argument("--guias", default=os.path.join(RAIZ, "guias"))
    ap.add_argument("--enlaces", default=os.path.join(RAIZ, "datos", "videos-proyectos.json"),
                    help="dónde se guarda qué vídeo es de qué proyecto")
    ap.add_argument("--cache-youtube", help="copia de las últimas listas de vídeos buenas, para cuando YouTube no responde")
    ap.add_argument("--respaldo-youtube", help="copia de las listas que va en el repositorio, por si no queda otra "
                    "(por defecto, datos/listas-youtube.json; con --datos, ninguna)")
    ap.add_argument("--esperas-youtube", help="segundos antes de repetir los feeds que fallan, separados por comas "
                    f"(por defecto, {','.join(map(str, ESPERAS_YT))}; con --datos, ninguno)")
    ap.add_argument("--datos", help="carpeta con respuestas guardadas (pruebas)")
    ap.add_argument("--ahora", help="fecha AAAA-MM-DD para las pruebas")
    ap.add_argument("--pc-datos", default=os.path.join(RAIZ, "datos-pc"),
                    help="carpeta con las piezas de «¿Qué le va a mi PC?» (las genera web/datos_pc.py)")
    a = ap.parse_args(argv)
    with open(a.sitio, encoding="utf-8") as f:
        sitio = json.load(f)
    api = ApiFalsa(a.datos) if a.datos else ApiGitHub(os.environ.get("GITHUB_TOKEN"))
    if a.esperas_youtube is None:
        esperas = () if a.datos else ESPERAS_YT
    else:
        esperas = tuple(int(x) for x in a.esperas_youtube.split(",") if x.strip())
    respaldo = a.respaldo_youtube or (None if a.datos else os.path.join(RAIZ, "datos", "listas-youtube.json"))
    ahora = dt.datetime.now(ZONA) if not a.ahora else dt.datetime.fromisoformat(a.ahora).replace(tzinfo=ZONA)
    try:
        proyectos, guias, huella = generar(api, sitio, a.salida, a.notas, ahora, a.guias, a.enlaces, a.pc_datos,
                                            a.cache_youtube, esperas, respaldo)
    except ErrorWeb as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    for p in proyectos:
        r = p["release"]
        print(f"- {p['repo']}: {r['tag'] if r else 'sin versiones'}"
              f"{', ' + str(len(r['archivos'])) + ' archivos' if r else ''}"
              f"{', catálogo de ' + str(len(p['catalogo']['payloads'])) if p['catalogo'] else ''}")
    for gu in guias:
        print(f"- guía {gu['slug']}: {len(gu['pasos'])} apartados")
    print(f"{len(proyectos)} proyectos y {len(guias)} guías. Huella {huella[:12]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
