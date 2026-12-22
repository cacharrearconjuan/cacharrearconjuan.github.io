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
import hashlib
import html
import json
import os
import posixpath
import re
import shutil
import sys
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

    def url(self, url):
        if not url_segura(url):
            raise ErrorWeb(f"URL no permitida: {url}")
        estado, cuerpo = self._pedir(url, {"User-Agent": "web-generador"})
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

    def url(self, url):
        if url not in self.urls:
            raise ErrorWeb(f"{url} no responde")
        v = self.urls[url]
        if isinstance(v, str) and v.startswith("base64:"):
            return base64.b64decode(v[7:])
        if isinstance(v, dict) and "__estado" in v:
            raise ErrorWeb(f"{url} respondió {v['__estado']}")
        return v if isinstance(v, bytes) else (v if isinstance(v, str) else json.dumps(v)).encode("utf-8")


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
        rama = repo.get("default_branch") or "main"
        readme, carpeta_doc = leer_readme(api, usuario, nombre)
        arreglar = hacer_arreglar_url(usuario, nombre, rama, carpeta_doc)
        ids = set(IDS_RESERVADOS)
        html_readme, titulo_readme, parrafo = render_markdown(readme or "", arreglar, usados=ids)
        html_nota = ""
        if cuerpo_nota:
            html_nota, titulo_nota, parrafo_nota = render_markdown(
                cuerpo_nota, hacer_arreglar_url(usuario, nombre, rama, ""), usados=ids)
            titulo_readme = titulo_readme or titulo_nota
            parrafo = parrafo or parrafo_nota
        releases = api.api(f"/repos/{usuario}/{nombre}/releases?per_page=20") or []
        release = elegir_release(releases)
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
        url_catalogo = nota.get("catalogo") or (sitio.get("catalogos") or {}).get(nombre)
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


def leer_feed_youtube(api, url):
    raiz = ET.fromstring(api.url(url))
    videos = []
    for e in raiz.findall("a:entry", NS_YT):
        vid = (e.findtext("yt:videoId", default="", namespaces=NS_YT) or "").strip()
        enlace = e.find("a:link", NS_YT)
        href = enlace.get("href", "") if enlace is not None else ""
        if not re.match(r"^[A-Za-z0-9_-]{6,20}$", vid) or "/shorts/" in href:
            continue
        titulo = e.findtext("media:group/media:title", default="", namespaces=NS_YT) or e.findtext("a:title", default="", namespaces=NS_YT)
        videos.append({"id": vid, "titulo": titulo.strip(), "fecha": e.findtext("a:published", default="", namespaces=NS_YT),
                       "descripcion": e.findtext("media:group/media:description", default="", namespaces=NS_YT) or ""})
    return videos


def leer_videos(api, sitio):
    """Los últimos vídeos del canal, sin Shorts. Si YouTube no responde, la web sale sin ellos."""
    cfg = sitio.get("youtube") or {}
    canal = cfg.get("canal_id") or ""
    if not re.match(r"^UC[A-Za-z0-9_-]{22}$", canal):
        return [], []
    cuantos = int(cfg.get("cuantos", 3))
    base = "https://www.youtube.com/feeds/videos.xml"
    # UULF… es la lista de subidas sin Shorts ni directos; si no responde, el feed del canal sin /shorts/
    for url in (f"{base}?playlist_id=UULF{canal[2:]}", f"{base}?channel_id={canal}"):
        try:
            videos = leer_feed_youtube(api, url)
        except Exception as e:
            print(f"Aviso: no se ha podido leer {url}: {e}", file=sys.stderr)
            continue
        if videos:
            break
    else:
        return [], []
    videos.sort(key=lambda v: v["fecha"], reverse=True)
    todos = videos
    videos = videos[:cuantos]
    for v in videos:
        try:
            v["miniatura"] = api.url(f"https://i.ytimg.com/vi/{v['id']}/mqdefault.jpg")
        except Exception as e:
            print(f"Aviso: sin miniatura para {v['id']}: {e}", file=sys.stderr)
            v["miniatura"] = None
    return videos, todos


def enlazar_videos(sitio, proyectos, todos, ruta_enlaces, guias=()):
    """Un vídeo cuya descripción enlaza un repo (o su página en la web) es el vídeo de ese proyecto,
    y uno que enlaza una guía de la web (/guias/<nombre>/) es el vídeo de esa guía.

    El feed de YouTube solo trae los últimos 15 vídeos, así que lo visto se guarda en
    datos/videos-proyectos.json (el workflow lo sube al repositorio) y no se pierde.
    """
    enlaces = {}
    if ruta_enlaces and os.path.exists(ruta_enlaces):
        with open(ruta_enlaces, encoding="utf-8") as f:
            enlaces = json.load(f)
    antes = json.dumps(enlaces, sort_keys=True)
    usuario = re.escape(sitio["usuario"])
    dominio = re.escape(urllib.parse.urlsplit(sitio["url"]).netloc)
    patrones = [rf"github\.com/{usuario}/([A-Za-z0-9._-]+)", rf"{dominio}/proyectos/([A-Za-z0-9._-]+)"]
    for v in sorted(todos, key=lambda v: v["fecha"]):  # del más viejo al más nuevo: gana el último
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
            if not previo or previo.get("fecha", "") <= v["fecha"]:
                enlaces[repo] = {"id": v["id"], "titulo": v["titulo"], "fecha": v["fecha"]}
    for p in proyectos:
        e = enlaces.get(p["repo"].lower()) or enlaces.get(p["slug"])
        if not p["video"] and e:
            p["video"] = f"https://www.youtube.com/watch?v={e['id']}"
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


def bloque_videos(sitio, videos):
    if not videos:
        return ""
    canal = (sitio.get("youtube") or {}).get("url") or "https://www.youtube.com"
    tarjetas = []
    for v in videos:
        imagen = (f'<img src="videos/{esc(v["id"])}.jpg" alt="" width="320" height="180" loading="lazy">'
                  if v["miniatura"] else '<span class="video-sin-imagen"></span>')
        tarjetas.append(f"""<li class="video">
  <a href="https://www.youtube.com/watch?v={esc(v['id'])}" target="_blank" rel="noopener">
    <span class="video-imagen">{imagen}<span class="video-play" aria-hidden="true"></span></span>
    <span class="video-titulo">{esc(v['titulo'])}</span>
    <span class="video-fecha">{esc(fecha_texto(v['fecha']))}</span>
  </a>
</li>""")
    return f"""<section class="ancho seccion videos-seccion" id="videos" aria-labelledby="t-videos">
  <h2 id="t-videos">Últimos vídeos</h2>
  <ul class="videos" role="list">
{chr(10).join(tarjetas)}
  </ul>
  <p class="videos-mas"><a href="{esc(canal)}" target="_blank" rel="noopener">Ver todos en YouTube</a></p>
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
    return pagina(sitio, g["titulo"], g["resumen"] or g["titulo"], cuerpo, 2, f"guias/{g['slug']}/", actual="guias")


# ---------------------------------------------------------------- páginas

def pagina(sitio, titulo, descripcion, cuerpo, nivel, ruta, actual="", pre=None, scripts=""):
    if pre is None:
        pre = "../" * nivel
    url = sitio["url"].rstrip("/") + "/" + ruta
    nav = [("proyectos", "Proyectos", f"{pre}#proyectos")]
    if sitio.get("_hay_guias"):
        nav.append(("guias", "Guías", f"{pre}#guias"))
    nav += [("descargas", "Descargas", f"{pre}descargas/"),
            ("canales", "Canales", f"{pre}#canales")]
    marca_actual = ' aria-current="page"'
    enlaces_nav = "".join(
        f'<a href="{href}"{marca_actual if clave == actual else ""}>{texto}</a>'
        for clave, texto, href in nav)
    # la herramienta del PC, arriba a la izquierda y bien a la vista en todas las páginas
    enlace_pc = f'<a class="enlace-pc" href="{pre}pc/"{marca_actual if actual == "pc" else ""}>{esc(TITULO_PC)}</a>'
    titulo_completo = titulo if titulo == sitio["titulo"] else f"{titulo} | {sitio['titulo']}"
    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(titulo_completo)}</title>
<meta name="description" content="{esc(descripcion)}">
<link rel="canonical" href="{esc(url)}">
<meta property="og:title" content="{esc(titulo)}">
<meta property="og:description" content="{esc(descripcion)}">
<meta property="og:url" content="{esc(url)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{esc(sitio['titulo'])}">
<meta property="og:locale" content="es_ES">
<meta property="og:image" content="{esc(sitio['url'].rstrip('/'))}/og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{esc(sitio['titulo'])}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{esc(sitio['url'].rstrip('/'))}/og.png">{contador_visitas(sitio)}
<meta name="theme-color" content="#1d5a43">
<link rel="alternate" type="application/atom+xml" title="{esc(sitio['titulo'])}" href="{pre}feed.xml">
<link rel="icon" href="{pre}icono.svg" type="image/svg+xml">
<link rel="stylesheet" href="{pre}estilo.css">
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
  <div class="ancho"><p class="pie-vuelos"><a href="{pre}vuelos/">Vuelos</a></p></div>
</footer>
{SCRIPT_COPIAR if "<pre" in cuerpo else ""}{scripts}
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


# botón «Copiar» en cada bloque de código (sin dependencias)
SCRIPT_COPIAR = """<script>
document.querySelectorAll('.texto pre').forEach(function (pre) {
  var caja = document.createElement('div');
  caja.className = 'bloque-codigo';
  pre.parentNode.insertBefore(caja, pre);
  caja.appendChild(pre);
  var b = document.createElement('button');
  b.type = 'button';
  b.className = 'copiar-boton';
  b.textContent = 'Copiar';
  b.setAttribute('aria-live', 'polite');
  caja.appendChild(b);
  function aviso(ok) {
    b.textContent = ok ? 'Copiado' : 'Selecciónalo y cópialo';
    setTimeout(function () { b.textContent = 'Copiar'; }, 2000);
  }
  b.addEventListener('click', function () {
    var texto = pre.innerText.replace(/\\n$/, '');
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(texto).then(function () { aviso(true); }, function () { aviso(false); });
    } else {
      var r = document.createRange();
      r.selectNodeContents(pre);
      var sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(r);
      try { aviso(document.execCommand('copy')); } catch (e) { aviso(false); }
    }
  });
});
</script>"""


def enlaces_canales(sitio, clase="canal"):
    return "".join(
        f'<a class="{clase}" href="{esc(c["url"])}" rel="noopener">'
        f'<span class="canal-texto">{esc(c["texto"])}</span>'
        + (f'<span class="canal-detalle">{esc(c.get("detalle"))}</span>' if clase and c.get("detalle") else "")
        + "</a>"
        for c in sitio.get("canales", []))


def chip_proyecto(p, pre):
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
    nuevo = '<span class="sello">Nuevo</span>' if p["nuevo"] else ""
    if p.get("descargas"):
        estado += f'<span class="chip-descargas">{descargas_texto(p["descargas"])}</span>'
    return f"""<li class="chip">
  <a class="chip-enlace" href="{pre}proyectos/{esc(p['slug'])}/">
    <span class="chip-nombre">{esc(p['titulo'])}</span>{nuevo}
    <span class="chip-resumen">{esc(p['resumen']) or 'Sin descripción todavía.'}</span>
    <span class="chip-estado">{estado}</span>
  </a>
</li>"""


def portada(sitio, proyectos, guias=(), videos=()):
    if proyectos:
        lista = "\n".join(chip_proyecto(p, "") for p in proyectos)
        bloque = f'<ul class="chips" role="list">\n{lista}\n</ul>'
    else:
        bloque = '<p class="vacio">Aún no hay repositorios públicos. En cuanto haya uno, aparecerá aquí solo.</p>'
    bloque_guias = ""
    if guias:
        bloque_guias = f"""<section class="ancho seccion" id="guias" aria-labelledby="t-guias">
  <h2 id="t-guias">Guías</h2>
  {lista_guias(guias, "")}
</section>
"""
    cuerpo = f"""<section class="portada ancho">
  <div class="placa-titulo">
    <h1 class="portada-titulo">{esc(sitio['titulo'])}</h1>
    <p class="portada-lema">{esc(sitio.get('lema', ''))}</p>
  </div>
</section>
<section class="ancho seccion-proyectos" id="proyectos" aria-labelledby="t-proyectos">
  <h2 id="t-proyectos">Proyectos</h2>
  {bloque}
  <p class="a-descargas"><a href="descargas/">Ver todas las descargas en una página</a></p>
</section>
{bloque_videos(sitio, videos)}{bloque_guias}<section class="ancho seccion" id="canales" aria-labelledby="t-canales">
  <h2 id="t-canales">Canales</h2>
  <div class="canales">{enlaces_canales(sitio)}</div>
</section>"""
    return pagina(sitio, sitio["titulo"], sitio.get("lema", ""), cuerpo, 0, "", actual="")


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
    return pagina(sitio, TITULO_PC, LEMA_PC, cuerpo, 1, "pc/", actual="pc", scripts=scripts)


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


def pagina_proyecto(sitio, p):
    rel = p["release"]
    novedades = ""
    if rel and rel["notas"]:
        novedades = f'<section class="novedades"><h2 id="novedades">Novedades de la {esc(rel["tag"])}</h2>{rel["notas"]}</section>'
    sello = ' <span class="sello">Nuevo</span>' if p["nuevo"] else ""
    contenido = p["html_nota"] + p["html_readme"]
    if not contenido and not p["catalogo"]:
        contenido = f'<p>Este proyecto aún no tiene explicación. Mientras tanto, el código está en <a href="{esc(p["url_repo"])}">GitHub</a>.</p>'
    cuerpo = f"""<article class="ancho proyecto">
  <p class="migas"><a href="../../#proyectos">Proyectos</a></p>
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
    return pagina(sitio, p["titulo"], p["resumen"] or p["titulo"], cuerpo, 2, f"proyectos/{p['slug']}/", actual="proyectos")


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
            detalle = ""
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
  <p class="pagina-lema">La última versión de cada proyecto. Cada archivo viene de las releases de GitHub.</p>
  {lista}
</section>"""
    return pagina(sitio, "Descargas", "La última versión de cada proyecto.", cuerpo, 1, "descargas/", actual="descargas")


PRIVACIDAD_FECHA = "2026-12-16"


def pagina_privacidad(sitio):
    """Política de privacidad de la web y de las herramientas propias que usan cuentas de Google
    (directo-a-shorts sube los Shorts con la API de YouTube y Google pide esta página)."""
    if str(sitio.get("goatcounter") or "").strip():
        visitas = ("<p>Cuenta las visitas con GoatCounter, que no usa cookies ni guarda datos que te "
                   "identifiquen: solo la página vista, el país aproximado y el tipo de navegador.</p>")
    else:
        visitas = "<p>No cuenta visitas ni usa herramientas de analítica.</p>"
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

<h2 id="directo-a-shorts">directo-a-shorts</h2>
<p><a href="https://github.com/{usuario}/directo-a-shorts" rel="noopener">directo-a-shorts</a> es una herramienta propia que, al
acabar cada directo, monta Shorts con los mejores momentos y los sube al canal de YouTube
<a href="https://www.youtube.com/@DirectoconJuan" rel="noopener">Directo con Juan</a>. Funciona en
GitHub Actions y solo la usa el dueño de ese canal: no es un servicio abierto a otras personas.</p>
<p><strong>Permisos de Google que usa:</strong></p>
<ul>
<li><code>youtube.upload</code>: subir los Shorts al canal.</li>
<li><code>youtube.readonly</code>: comprobar que el canal autorizado es Directo con Juan y mirar las
subidas recientes para no publicar dos veces el mismo Short.</li>
</ul>
<p><strong>Qué datos de Google toca:</strong> solo los del propio canal (su identificador, su nombre
y la lista de sus últimos vídeos subidos). No lee datos de otras cuentas, ni comentarios, ni
suscriptores, ni el correo.</p>
<p><strong>Dónde se guardan:</strong> el permiso de acceso (el token de refresco) se guarda como
secreto cifrado en GitHub y solo lo usa la propia herramienta. Los vídeos se montan en una máquina
temporal de GitHub que se borra al terminar. No se guarda ningún otro dato de la cuenta de Google.</p>
<p><strong>Con quién se comparte:</strong> con nadie. Los datos de Google no se venden, no se usan
para publicidad y no se envían a servicios de inteligencia artificial ni se usan para entrenarlos.
Para elegir los momentos, a la IA solo se le envía un resumen en texto del directo (los subtítulos
del juego que salen en pantalla y datos como el volumen), nunca datos de la cuenta.</p>
<p>El uso de la información recibida de las API de Google cumple la
<a href="https://developers.google.com/terms/api-services-user-data-policy" rel="noopener">Política de datos de usuario de los servicios de API de Google</a>,
incluidos los requisitos de uso limitado.</p>
<p>La herramienta usa los servicios de la API de YouTube: al usarla se aplican las
<a href="https://www.youtube.com/t/terms" rel="noopener">Condiciones del servicio de YouTube</a> y la
<a href="https://policies.google.com/privacy" rel="noopener">Política de privacidad de Google</a>.</p>
<p><strong>Cómo retirar el permiso:</strong> en
<a href="https://myaccount.google.com/permissions" rel="noopener">myaccount.google.com/permissions</a>,
elige directo-a-shorts y quita el acceso. Desde ese momento deja de poder subir vídeos.</p>

<h2 id="contacto">Contacto</h2>
<p>Para cualquier duda sobre esta política, escribe por
<a href="https://t.me/CacharrearconJuan" rel="noopener">Telegram</a> o abre una incidencia en
<a href="https://github.com/{usuario}/directo-a-shorts/issues" rel="noopener">GitHub</a>.</p>
  </div>
</article>"""
    return pagina(sitio, "Política de privacidad",
                  "Qué datos tocan la web de Cacharrear con Juan y sus herramientas, como directo-a-shorts.",
                  cuerpo, 1, "privacidad/")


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
    urls = ([f"{base}/", f"{base}/pc/", f"{base}/descargas/", f"{base}/privacidad/"]
            + [f"{base}/proyectos/{p['slug']}/" for p in proyectos] + [f"{base}/guias/{g['slug']}/" for g in guias])
    filas = "".join(f"<url><loc>{esc(u)}</loc></url>" for u in urls)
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


ARCHIVOS_VUELOS = ("index.html", "app.js", "estilos.css")


def copiar_vuelos(salida):
    """vuelos/: el buscador de vuelos Iberia–Houston. Es una página aparte, sin el menú de la web.

    En index.html, app.js y estilos.css llevan «?v=<huella>» para que el móvil no siga usando
    una versión vieja guardada en caché cuando cambian."""
    for f in ARCHIVOS_VUELOS:
        if not os.path.isfile(os.path.join(RAIZ, "vuelos", f)):
            raise ErrorWeb(f"Falta vuelos/{f}")
    os.makedirs(os.path.join(salida, "vuelos"), exist_ok=True)
    for f in ARCHIVOS_VUELOS:
        if f != "index.html":
            shutil.copyfile(os.path.join(RAIZ, "vuelos", f), os.path.join(salida, "vuelos", f))
    with open(os.path.join(RAIZ, "vuelos", "index.html"), encoding="utf-8") as fh:
        html = fh.read()
    for f in ("app.js", "estilos.css"):
        with open(os.path.join(RAIZ, "vuelos", f), "rb") as fh:
            huella = hashlib.sha256(fh.read()).hexdigest()[:10]
        html = html.replace(f'"{f}"', f'"{f}?v={huella}"')
    with open(os.path.join(salida, "vuelos", "index.html"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(html)


def generar(api, sitio, salida, carpeta_notas, ahora, carpeta_guias=None, ruta_enlaces=None, carpeta_pc_datos=None):
    carpeta_pc_datos = carpeta_pc_datos or os.path.join(RAIZ, "datos-pc")
    comprobar_pc(carpeta_pc_datos)
    guias = preparar_guias(carpeta_guias or os.path.join(RAIZ, "guias"), ahora)
    sitio = dict(sitio, _hay_guias=bool(guias))
    proyectos = preparar_proyectos(api, sitio, carpeta_notas, ahora)
    videos, todos = leer_videos(api, sitio)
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
    }
    for p in proyectos:
        archivos[f"proyectos/{p['slug']}/index.html"] = pagina_proyecto(sitio, p)
    for gu in guias:
        archivos[f"guias/{gu['slug']}/index.html"] = pagina_guia(sitio, gu)
    for v in videos:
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
    # buscador de vuelos: página aparte, sin enlace desde la web (vuelos/ se copia tal cual)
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
    ap.add_argument("--datos", help="carpeta con respuestas guardadas (pruebas)")
    ap.add_argument("--ahora", help="fecha AAAA-MM-DD para las pruebas")
    ap.add_argument("--pc-datos", default=os.path.join(RAIZ, "datos-pc"),
                    help="carpeta con las piezas de «¿Qué le va a mi PC?» (las genera web/datos_pc.py)")
    a = ap.parse_args(argv)
    with open(a.sitio, encoding="utf-8") as f:
        sitio = json.load(f)
    api = ApiFalsa(a.datos) if a.datos else ApiGitHub(os.environ.get("GITHUB_TOKEN"))
    ahora = dt.datetime.now(ZONA) if not a.ahora else dt.datetime.fromisoformat(a.ahora).replace(tzinfo=ZONA)
    try:
        proyectos, guias, huella = generar(api, sitio, a.salida, a.notas, ahora, a.guias, a.enlaces, a.pc_datos)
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
