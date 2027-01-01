#!/usr/bin/env python3
"""Pruebas de la web con respuestas de GitHub guardadas. Solo biblioteca estándar.

    python3 tests/probar.py
"""

import base64
import copy
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import contextlib
import urllib.error
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "web"))
import generar as g  # noqa: E402
import datos_pc as dpc  # noqa: E402
import decidir  # noqa: E402
import repasar  # noqa: E402

DATOS = os.path.join(RAIZ, "tests", "datos")
U = "cacharrearconjuan"
fallos = []
hechas = 0


def comprobar(cond, texto):
    global hechas
    hechas += 1
    if not cond:
        fallos.append(texto)
        print("  FALLA:", texto)


def generar(salida, datos="basico", ahora="2026-10-29", carpeta_datos=None, guias=None, enlaces=None, sitio=None, notas=None,
            pc_datos=None, cache=None, registro=None, esperas=None, respaldo=None):
    notas = notas or os.path.join(DATOS, "notas")
    args = ["--salida", salida, "--datos", carpeta_datos or os.path.join(DATOS, datos), "--ahora", ahora,
            "--guias", guias or os.path.join(DATOS, "guias"),
            "--enlaces", enlaces or os.path.join(os.path.dirname(salida), "enlaces.json")]
    if sitio:
        args += ["--sitio", sitio]
    if pc_datos:
        args += ["--pc-datos", pc_datos]
    args += ["--notas", notas]
    if cache:
        args += ["--cache-youtube", cache]
    if esperas is not None:
        args += ["--esperas-youtube", esperas]
    if respaldo:
        args += ["--respaldo-youtube", respaldo]
    with contextlib.redirect_stdout(registro or io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
        codigo = g.main(args)
    return codigo, err.getvalue()


def leer(base, ruta):
    with open(os.path.join(base, ruta), encoding="utf-8") as f:
        return f.read()


class Revisor(HTMLParser):
    """Cuenta ids, enlaces y etiquetas sin cerrar."""
    VACIAS = {"img", "br", "hr", "meta", "link", "source", "input"}
    OPCIONALES = {"p", "li", "tr", "td", "th", "thead", "tbody", "dt", "dd"}

    def __init__(self):
        super().__init__()
        self.ids, self.enlaces, self.pila, self.errores = [], [], [], []

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if "id" in d:
            self.ids.append(d["id"])
        for k in ("href", "src"):
            if d.get(k):
                self.enlaces.append(d[k])
        if tag not in self.VACIAS:
            self.pila.append(tag)

    def handle_endtag(self, tag):
        if tag in self.VACIAS:
            return
        while self.pila and self.pila[-1] != tag and self.pila[-1] in self.OPCIONALES:
            self.pila.pop()
        if self.pila and self.pila[-1] == tag:
            self.pila.pop()
        else:
            self.errores.append(f"</{tag}> sin abrir")


def revisar_html(texto):
    r = Revisor()
    r.feed(texto)
    r.close()
    return r


def paginas_html(base):
    """Las páginas de la web. La herramienta de vuelos/ va aparte, con sus propias pruebas (prueba_vuelos)."""
    for carpeta, subcarpetas, ficheros in os.walk(base):
        if carpeta == base and "vuelos" in subcarpetas:
            subcarpetas.remove("vuelos")
        for f in ficheros:
            if f.endswith(".html"):
                yield os.path.relpath(os.path.join(carpeta, f), base)


# ------------------------------------------------------------ unidades

def prueba_utilidades():
    print("Utilidades")
    comprobar(g.tamano_texto(90) == "90 B", "tamaño en bytes")
    comprobar(g.tamano_texto(31744) == "31 KB", "tamaño en KB")
    comprobar(g.tamano_texto(5_400_000) == "5,1 MB", "tamaño en MB con coma")
    comprobar(g.fecha_texto("2026-10-31T23:30:00Z") == "1 de noviembre de 2026", "fecha en hora de Madrid")
    comprobar(g.fecha_texto("2026-07-15T21:59:00Z") == "15 de julio de 2026", "fecha en verano (UTC+2)")
    usados = set()
    comprobar(g.slug_github("Qué hace", usados) == "qué-hace", "id con tilde")
    comprobar(g.slug_github("Qué hace", usados) == "qué-hace-1", "id repetido")
    comprobar(g.slug_github("Créditos y licencia!", set()) == "créditos-y-licencia", "id sin signos")
    comprobar(g.recortar("a " * 200, 20).endswith("…") and len(g.recortar("a " * 200, 20)) <= 21, "recortar")
    with tempfile.TemporaryDirectory() as t:
        with open(os.path.join(t, "Repo-X.md"), "w", encoding="utf-8") as f:
            f.write("---\ntitulo: Hola: mundo\n# comentario: fuera\nvideo: https://y/v\n"
                    "descarga: Manual | https://x/m.pdf\ndescarga: Mal sin barra\noculto: no\n---\n\nTexto.\n")
        datos, cuerpo = g.leer_nota(t, "repo-x")
        comprobar(datos.get("titulo") == "Hola: mundo", "nota: valor con dos puntos")
        comprobar("comentario" not in datos, "nota: comentarios fuera")
        comprobar(datos["descarga"] == [("Manual", "https://x/m.pdf")], "nota: descargas extra")
        comprobar(cuerpo == "Texto.", "nota: cuerpo")
        comprobar(g.leer_nota(t, "otro") == ({}, ""), "nota inexistente")
    arreglar = g.hacer_arreglar_url(U, "r", "main", "docs")
    comprobar(arreglar("javascript:alert(1)") is None, "javascript: fuera")
    comprobar(arreglar("data:text/html,x") is None, "data: fuera")
    comprobar(arreglar("a b.png", imagen=True) == f"https://raw.githubusercontent.com/{U}/r/main/docs/a%20b.png", "imagen relativa")
    comprobar(arreglar("/LICENSE") == f"https://github.com/{U}/r/blob/main/LICENSE", "enlace desde la raíz")
    comprobar(arreglar("x.md#y") == f"https://github.com/{U}/r/blob/main/docs/x.md#y", "enlace con ancla")
    comprobar(arreglar("//cdn.x/y") == "https://cdn.x/y", "enlace sin esquema")
    comprobar(g.elegir_release([{"draft": True, "tag_name": "a"}, {"prerelease": True, "tag_name": "b"},
                                {"tag_name": "c"}])["tag_name"] == "c", "release: estable antes que beta")
    comprobar(g.elegir_release([{"draft": True}]) is None, "release: solo borradores")


# ------------------------------------------------------------ web completa

def prueba_web():
    print("Web completa")
    with tempfile.TemporaryDirectory() as t:
        salida = os.path.join(t, "web")
        codigo, err = generar(salida)
        comprobar(codigo == 0, f"genera sin errores ({err.strip()})")
        if codigo:
            return
        portada = leer(salida, "index.html")
        orden = re.findall(r'<h3 class="chip-titulo"><a href="proyectos/([^/]+)/"', portada)
        comprobar(orden == ["lanzador-scrcpy", "prueba-nueva", "ps5-autoupdaterpm", "mis-payloads-ps5"],
                  f"portada: proyectos y orden (sale {orden})")
        for fuera in ("un-fork", "archivado", "oculto-por-tema", f"{U}.github.io"):
            comprobar(f"proyectos/{fuera.lower()}/" not in portada and not os.path.exists(os.path.join(salida, "proyectos", fuera.lower())),
                      f"no sale {fuera}")
        for canal in ("https://www.youtube.com/@CacharrearconJuan", "https://www.youtube.com/@DirectoconJuan", "https://t.me/CacharrearconJuan",
                      "https://www.tiktok.com/@cacharrearconjuan", "https://www.twitch.tv/cacharrearconjuan", f"https://github.com/{U}"):
            comprobar(f'class="rapido" href="{canal}"' in portada and f'class="canal" href="{canal}"' in portada, f"portada: canal {canal}")
        sellos = re.findall(r'proyectos/([^/]+)/">\s*<span class="chip-nombre">[^<]*</span></a>(<span class="sello">Nuevo</span>)?', portada)
        comprobar(dict(sellos) == {"lanzador-scrcpy": '<span class="sello">Nuevo</span>', "prueba-nueva": '<span class="sello">Nuevo</span>',
                                   "ps5-autoupdaterpm": "", "mis-payloads-ps5": ""}, f"sello Nuevo ({sellos})")
        comprobar("Repositorio de prueba con &lt;html&gt; &amp; enlaces raros" in portada, "portada: descripción escapada")
        comprobar("Resumen escrito en una nota de prueba." in portada, "notas: el resumen de la nota manda")
        comprobar("Mis payloads PS5" in portada, "sin README: nombre arreglado")
        comprobar(g.nombre_bonito("lanzador_scrcpy") == "Lanzador scrcpy" and g.nombre_bonito("micosa") == "micosa", "nombre arreglado: casos")

        # últimos vídeos
        vids = re.findall(r'href="https://www\.youtube\.com/watch\?v=([^"]+)" target="_blank" rel="noopener"', portada)
        comprobar(vids == ["vidCCCCCCCC", "vidBBBBBBBB", "vidAAAAAAAA", "vidZZZZZZZZ", "directFFFFF"], f"vídeos: largos y luego directos ({vids})")
        bloque_v = portada.split('id="videos"', 1)[1].split("</section>", 1)[0]
        comprobar("short" not in bloque_v and "directFFFFF" not in bloque_v, "vídeos: ni Shorts ni directos entre los largos")
        comprobar("Fire TV sin anuncios &amp; sin líos &lt;2026&gt;" in portada, "vídeos: título escapado")
        comprobar(os.path.exists(os.path.join(salida, "videos", "vidCCCCCCCC.jpg")) and
                  not os.path.exists(os.path.join(salida, "videos", "vidAAAAAAAA.jpg")), "vídeos: miniaturas propias")
        comprobar(portada.count('class="video-sin-imagen"') == 4, "vídeos: hueco si falta la miniatura")
        comprobar("i.ytimg.com" not in portada, "vídeos: sin imágenes de YouTube en la página")
        secciones = re.findall(r'<section class="ancho seccion" id="([^"]+)"', portada)
        comprobar(secciones == ["videos", "shorts", "descargas", "guias", "directos", "canales"], f"portada: orden de las secciones ({secciones})")
        comprobar(portada.index('class="placa-titulo"') < portada.index('class="rapidos"') < portada.index('id="videos"'), "portada: título, canales y vídeos")
        comprobar('<span id="proyectos"></span>' in portada, "portada: los enlaces viejos a #proyectos siguen llegando")
        menu = re.findall(r">([^<]+)</a>", portada.split("<nav", 1)[1].split("</nav>", 1)[0])
        comprobar(menu == ["Vídeos", "Shorts", "Descargas", "Guías", "Canales"], f"menú: {menu}")
        comprobar(portada.count("<img ") == portada.count('decoding="async"') == portada.count('loading="lazy"') > 0
                  and not re.search(r"<img (?![^>]*width=)", portada), "miniaturas: con medidas y sin frenar la carga")
        comprobar("28 de octubre de 2026" in portada, "vídeos: fecha")

        # número de descargas (sin contar SHA256SUMS.txt)
        comprobar('<span class="chip-descargas">7 descargas</span>' in portada, "descargas: lanzador sin contar las sumas")
        comprobar('<span class="chip-descargas">42 descargas</span>' in portada, "descargas: PS5")
        comprobar("chip-descargas" not in portada.split('proyectos/prueba-nueva/', 1)[1].split("</li>", 1)[0], "descargas: con 0 no sale")
        chip_lanz = portada.split('proyectos/lanzador-scrcpy/', 1)[1].split("</li>", 1)[0]
        comprobar(f'class="pad" href="https://github.com/{U}/lanzador-scrcpy/releases/download/v1.0.0/Lanzador-scrcpy.bat"' in chip_lanz
                  and "SHA256SUMS" not in chip_lanz, "descargas: botón directo al programa en la portada")

        # vídeo enlazado a su proyecto
        ps5v = leer(salida, "proyectos/ps5-autoupdaterpm/index.html")
        lanzv = leer(salida, "proyectos/lanzador-scrcpy/index.html")
        comprobar('href="https://www.youtube.com/watch?v=vidBBBBBBBB" target="_blank"' in ps5v and "Actualiza Payload Manager solo" in ps5v,
                  "vídeo: enlazado por el enlace al repo")
        comprobar("watch?v=vidAAAAAAAA" in lanzv and "vidZZZZZZZZ" not in lanzv, "vídeo: enlazado por la página de la web, gana el más nuevo")
        comprobar("Ver el vídeo" not in leer(salida, "proyectos/mis-payloads-ps5/index.html"), "vídeo: sin enlace no hay botón")
        enl = json.load(open(os.path.join(t, "enlaces.json"), encoding="utf-8"))
        comprobar(set(enl) == {"ps5-autoupdaterpm", "lanzador-scrcpy", "guias/guia-prueba"}, f"vídeo: se guarda lo visto ({sorted(enl)})")
        guiav = leer(salida, "guias/guia-prueba/index.html")
        comprobar('href="https://www.youtube.com/watch?v=vidCCCCCCCC"' in guiav and "Ver el vídeo" in guiav,
                  "vídeo: enlazado a la guía por el enlace de la web")

        # vista previa al compartir
        comprobar('<meta property="og:image" content="https://cacharrearconjuan.github.io/og.png">' in portada
                  and os.path.exists(os.path.join(salida, "og.png")), "vista previa: og.png")
        comprobar("goatcounter" not in portada, "visitas: sin código no hay contador")

        lanz = leer(salida, "proyectos/lanzador-scrcpy/index.html")
        comprobar(f"https://github.com/{U}/lanzador-scrcpy/releases/download/v1.0.0/Lanzador-scrcpy.bat" in lanz, "lanzador: .bat")
        comprobar("31 KB" in lanz and "SHA256SUMS.txt" in lanz, "lanzador: tamaño y sumas")
        comprobar('id="descarga-1"' in lanz and lanz.count('id="descarga"') == 1, "lanzador: ids sin choque con la caja")
        comprobar("<h1" in lanz and lanz.count("<h1") == 1, "lanzador: un solo h1")
        comprobar("Lanzador de scrcpy" in lanz.split("<h1", 1)[1][:200], "lanzador: título del README")
        comprobar('<table>' in lanz, "lanzador: tablas del README")

        ps5 = leer(salida, "proyectos/ps5-autoupdaterpm/index.html")
        comprobar("v3.1.0" in ps5 and "v9.9.9" not in ps5, "PS5: sin borradores")
        comprobar("Novedades de la v3.1.0" in ps5 and "99446e93" in ps5, "PS5: notas de la versión")
        comprobar("183 KB" in ps5, "PS5: tamaño")
        comprobar('<span class="sello">Beta</span>' not in ps5, "PS5: no es beta")

        prueba = leer(salida, "proyectos/prueba-nueva/index.html")
        contenido = prueba.split('<div class="texto">', 1)[1].split("</article>", 1)[0]
        for malo in ("<script", "onerror", "javascript:", "alert("):
            comprobar(malo not in contenido, f"prueba: sin {malo}")
        comprobar(re.findall(r'<script src="([^"?]+)', prueba) == ["../../ui.js"], "prueba: solo el script de Copiar")
        comprobar("<script src" not in leer(salida, "descargas/index.html"), "descargas: sin script (no hay código)")
        comprobar('<span class="sello">Beta</span>' in prueba, "prueba: beta marcada")
        comprobar(re.search(r"<details open>\s*<summary>Más</summary>", prueba) is not None, "prueba: details abierto")
        comprobar(f"https://raw.githubusercontent.com/{U}/prueba-nueva/main/docs/img/captura.png" in prueba, "prueba: imagen relativa")
        comprobar(f"https://github.com/{U}/prueba-nueva/blob/main/docs/scripts/a.sh" in prueba, "prueba: enlace relativo")
        comprobar(f"https://github.com/{U}/prueba-nueva/blob/main/otro.md" in prueba, "prueba: enlace ../")
        comprobar('id="qué-hace"' in prueba and 'id="qué-hace-1"' in prueba, "prueba: ids repetidos")
        comprobar("echo &quot;hola&quot; &amp; echo &lt;adios&gt;" in prueba or 'echo "hola" &amp; echo &lt;adios&gt;' in prueba, "prueba: código escapado")
        comprobar("Primer párrafo con código y negrita." in prueba.split('class="proyecto-resumen"', 1)[1][:200]
                  or "Repositorio de prueba" in prueba, "prueba: resumen")

        pay = leer(salida, "proyectos/mis-payloads-ps5/index.html")
        comprobar(pay.count('class="payload"') == 17, "payloads: los 17")
        comprobar(pay.count("https://cacharrearconjuan.github.io/mis-payloads-ps5/payloads.json") == 1, "payloads: dirección una sola vez")
        comprobar("Manage Sources" in pay, "payloads: texto de la nota")
        comprobar("17 payloads" in pay, "payloads: caja")
        comprobar(pay.count('class="payload-fecha"') == 17 and 'Actualizado el <time datetime="2026-10-19">19 de octubre de 2026</time>' in pay,
                  "payloads: la fecha de cada uno")
        fechas = "Actualizados el 29 de octubre de 2026 · analizados por última vez el 18 de noviembre de 2026, a las 9:02."
        comprobar(f'<p class="catalogo-fechas">{fechas}</p>' in pay, "payloads: cuándo se actualizó la lista y cuándo se analizó (hora de Madrid)")
        comprobar(f'<p class="caja-fecha">{fechas}</p>' in pay, "payloads: las fechas también en la caja de descarga, arriba")
        portada2 = leer(salida, "index.html")
        chip_pay = portada2.split('proyectos/mis-payloads-ps5/', 1)[1].split("</li>", 1)[0]
        comprobar("17 payloads" in chip_pay and "Actualizados el 29 de octubre de 2026" in chip_pay, "payloads: la fecha en su chip de la portada")
        comprobar('data-copiar="https://cacharrearconjuan.github.io/mis-payloads-ps5/payloads.json" hidden' in chip_pay
                  and 'href="proyectos/mis-payloads-ps5/#lista"' in chip_pay, "payloads: lista y copiar la dirección desde la portada")

        desc = leer(salida, "descargas/index.html")
        comprobar(desc.count('class="descarga"') == 4, "descargas: 4 proyectos")
        comprobar(f"17 payloads para Payload Manager. {fechas}" in desc, "descargas: los payloads con sus dos fechas")
        comprobar("cosa con espacios.zip" in desc and "5,1 MB" in desc, "descargas: archivo de la beta")

        nf = leer(salida, "404.html")
        enl = revisar_html(nf).enlaces
        comprobar(all(e.startswith(("https://", "mailto:", "#")) for e in enl), f"404: enlaces absolutos ({[e for e in enl if not e.startswith('https://')]})")

        feed = ET.fromstring(leer(salida, "feed.xml"))
        ns = {"a": "http://www.w3.org/2005/Atom"}
        entradas = feed.findall("a:entry", ns)
        ids = [e.find("a:id", ns).text for e in entradas]
        comprobar(len(entradas) == 8 and len(set(ids)) == 8, f"feed: 8 entradas únicas ({len(entradas)})")
        comprobar(entradas[0].find("a:title", ns).text == "Lanzador de scrcpy v1.0.0", "feed: lo último primero")
        mapa = ET.fromstring(leer(salida, "sitemap.xml"))
        comprobar(len(mapa) == 9, "sitemap: 9 páginas")

        priv = leer(salida, "privacidad/index.html")
        comprobar("youtube.upload" in priv and "uso limitado" in priv and "myaccount.google.com/permissions" in priv,
                  "privacidad: permisos de Google, uso limitado y cómo retirarlos")
        comprobar("Actualizada el 25 de diciembre de 2026" in " ".join(priv.split()), "privacidad: fecha")
        trozo = {k: " ".join(priv.split(f'id="{k}"', 1)[1].split("<h3", 1)[0].split("<h2", 1)[0].split())
                 for k in ("web", "herramientas", "directo-a-shorts", "cacharrear-idiomas", "datos")}
        comprobar("no usa cookies propias" in trozo["web"] and "ni usa rastreadores" in trozo["web"], "privacidad: la web, sin cookies ni rastreadores")
        comprobar("@CacharrearconJuan" in trozo["herramientas"] and "@DirectoconJuan" in trozo["herramientas"]
                  and "nadie más puede registrarse" in trozo["herramientas"], "privacidad: solo los dos canales propios")
        s = trozo["directo-a-shorts"]
        comprobar("Directo con Juan o Cacharrear con Juan" in s and all(f"<code>{x}</code>" in s for x in ("youtube.upload", "youtube.readonly"))
                  and "force-ssl" not in s, "privacidad: directo-a-shorts, los dos canales y sus permisos")
        comprobar(all(x in s for x in ("Groq", "Gemini", "Texto:", "visitas", "fotogramas", "Audio:")), "privacidad: directo-a-shorts, lo que envía fuera")
        s = trozo["cacharrear-idiomas"]
        comprobar(all(f"<code>{x}</code>" in s for x in ("youtube.readonly", "youtube.force-ssl")) and "youtube.upload" not in s
                  and "Los capítulos y el audio doblado solo los prepara" in s, "privacidad: cacharrear-idiomas, sus permisos y lo que no sube")
        comprobar(all(x in s for x in ("Groq", "Gemini", "el audio del vídeo, su título, su descripción", "Microsoft")), "privacidad: cacharrear-idiomas, lo que envía fuera")
        comprobar(all(x in priv for x in ("developers.google.com/terms/api-services-user-data-policy", "youtube.com/t/terms", "policies.google.com/privacy"))
                  and "con nadie" not in priv, "privacidad: políticas de Google y YouTube, y sin decir que no se comparte nada")
        comprobar([p for p in paginas_html(salida) if "cacharrear-idiomas" in leer(salida, p)] == [os.path.join("privacidad", "index.html")],
                  "privacidad: cacharrear-idiomas solo se nombra ahí")
        comprobar('href="privacidad/"' in portada and "/privacidad/" in leer(salida, "sitemap.xml"),
                  "privacidad: enlazada en el pie y en el sitemap")

        guia = leer(salida, "guias/guia-prueba/index.html")
        comprobar('href="guias/guia-prueba/"' in portada and 'id="guias"' in portada, "portada: sección de guías")
        comprobar("No sale" not in portada and not os.path.exists(os.path.join(salida, "guias", "oculta")), "guía oculta fuera")
        comprobar('<a href="#primer-paso">Primer paso</a>' in guia and '<a href="#segundo-paso-con-código">Segundo paso con código</a>' in guia,
                  "guía: índice de pasos")
        comprobar(re.search(r"(href|src)=\"\s*javascript:", guia, re.I) is None, "guía: ningún enlace javascript:")
        comprobar('href="../../descargas/"' in guia, "guía: enlace relativo intacto")
        comprobar("&lt;dos&gt;" in guia and '<script src="../../ui.js?v=' in guia, "guía: código escapado y botón Copiar")
        comprobar('>Guías</a>' in portada.split("</header>", 1)[0], "menú: Guías")
        comprobar("2 apartados" in portada, "portada: número de apartados")

        # lo que se quitó de la web no vuelve: ni carpetas, ni enlaces, ni rastro en ningún archivo de texto
        for fuera in ("Ofertas", "ofertas", "ofertas.js"):
            comprobar(not os.path.exists(os.path.join(salida, fuera)), f"quitado: no sale {fuera}")
        comprobar(leer(salida, "robots.txt") == "User-agent: *\nAllow: /\nDisallow: /vuelos/\nSitemap: https://cacharrearconjuan.github.io/sitemap.xml\n", "robots.txt")
        for carpeta, _, ficheros in os.walk(salida):
            for f in ficheros:
                ruta = os.path.relpath(os.path.join(carpeta, f), salida)
                if not f.endswith((".html", ".xml", ".txt", ".css", ".js", ".webmanifest")) or ruta.startswith(("pc" + os.sep, "vuelos" + os.sep)) or f.startswith("OFL") or ruta == "robots.txt":
                    continue
                texto = leer(salida, ruta).lower()
                comprobar(not re.search(r"vuelos|ofertas|afiliad|sponsored|chollometro", texto), f"quitado: {ruta} no lo nombra")

        for ruta in paginas_html(salida):
            texto = leer(salida, ruta)
            comprobar(texto.count('class="enlace-pc"') == 1 and "¿Qué le va a mi PC?" in texto.split("</header>", 1)[0],
                      f"{ruta}: enlace a la herramienta del PC arriba")
            r = revisar_html(texto)
            comprobar(not r.errores and not r.pila, f"{ruta}: etiquetas equilibradas ({r.errores[:3]} {r.pila[:3]})")
            comprobar(len(r.ids) == len(set(r.ids)), f"{ruta}: ids únicos")
            if ruta == "404.html":
                continue
            base = os.path.dirname(os.path.join(salida, ruta))
            for e in r.enlaces:
                if re.match(r"^[a-z]+:", e) or e.startswith("#"):
                    continue
                e = e.split("?")[0]
                destino = os.path.normpath(os.path.join(base, e.split("#")[0]))
                if e.split("#")[0].endswith("/") or e.split("#")[0] == "":
                    destino = os.path.join(destino, "index.html")
                comprobar(os.path.exists(destino), f"{ruta}: enlace interno {e}")
        css = leer(salida, "estilo.css")
        for fuente in re.findall(r'url\("([^"]+)"\)', css):
            comprobar(os.path.exists(os.path.join(salida, fuente)), f"fuente {fuente}")
        comprobar("googleapis" not in css and "gstatic" not in css, "sin fuentes de terceros")

        # misma entrada, misma web
        huella1 = leer(salida, "huella.txt")
        generar(salida)
        comprobar(leer(salida, "huella.txt") == huella1, "misma entrada, misma huella")
        generar(salida, ahora="2026-11-20")
        comprobar(leer(salida, "huella.txt") != huella1, "al caducar «Nuevo» cambia la huella")
        comprobar('class="sello">Nuevo' not in leer(salida, "index.html"), "sin «Nuevo» pasados 14 días")


def prueba_repo_nuevo():
    print("Repo nuevo sin nada")
    with tempfile.TemporaryDirectory() as t:
        with open(os.path.join(DATOS, "basico", "api.json"), encoding="utf-8") as f:
            api = json.load(f)
        clave = next(k for k in api if k.startswith(f"/users/{U}/repos"))
        nuevo = copy.deepcopy(api[clave][0])
        nuevo.update({"name": "Recien-Creado", "html_url": f"https://github.com/{U}/Recien-Creado",
                      "created_at": "2026-10-29T16:00:00Z", "pushed_at": "2026-10-29T16:00:00Z", "default_branch": "master"})
        api[clave].insert(0, nuevo)
        os.makedirs(os.path.join(t, "d"))
        with open(os.path.join(t, "d", "api.json"), "w", encoding="utf-8") as f:
            json.dump(api, f)
        shutil.copy(os.path.join(DATOS, "basico", "urls.json"), os.path.join(t, "d", "urls.json"))
        salida = os.path.join(t, "web")
        registro = io.StringIO()
        codigo, _ = generar(salida, carpeta_datos=os.path.join(t, "d"), registro=registro)
        comprobar(codigo == 0, "genera con un repo vacío")
        # sin versiones ni nota no sale solo: ni en la portada, ni con página, ni en el feed ni en el mapa
        comprobar(not os.path.exists(os.path.join(salida, "proyectos", "recien-creado")), "repo sin versiones ni nota: sin página")
        for ruta in ("index.html", "descargas/index.html", "feed.xml", "sitemap.xml"):
            comprobar("recien" not in leer(salida, ruta).lower(), f"repo sin versiones ni nota: no sale en {ruta}")
        comprobar('id="detras"' not in leer(salida, "index.html"), "repo sin versiones ni nota: sin Detrás del canal")
        comprobar("- Recien-Creado: no sale" in registro.getvalue(), "repo sin versiones ni nota: queda en el registro")
        # con una nota que lo pide, sí
        notas = os.path.join(t, "notas")
        shutil.copytree(os.path.join(DATOS, "notas"), notas)
        with open(os.path.join(notas, "Recien-Creado.md"), "w", encoding="utf-8") as f:
            f.write("---\nresumen: Una nota sin sección\n---\n")
        generar(salida, carpeta_datos=os.path.join(t, "d"), notas=notas)
        comprobar("recien" not in leer(salida, "index.html").lower(), "repo sin versiones: una nota que no pide sección no basta")
        with open(os.path.join(notas, "Recien-Creado.md"), "w", encoding="utf-8") as f:
            f.write("---\nseccion: detras\n---\n")
        generar(salida, carpeta_datos=os.path.join(t, "d"), notas=notas)
        portada = leer(salida, "index.html")
        comprobar(re.findall(r'<li class="detras-fila">\s*<h3 class="detras-nombre"><a href="proyectos/([^/]+)/"', portada) == ["recien-creado"],
                  "el repo sin versiones, si su nota lo pide, sale en Detrás del canal")
        comprobar(portada.index('id="directos"') < portada.index('id="detras"') < portada.index('id="canales"'), "Detrás del canal: entre los directos y los canales")
        p = leer(salida, "proyectos/recien-creado/index.html")
        comprobar(f"https://github.com/{U}/Recien-Creado/archive/refs/heads/master.zip" in p, "repo vacío: zip del código")
        comprobar("aún no tiene explicación" in p, "repo vacío: aviso sin README")
        comprobar("recien-creado" not in leer(salida, "descargas/index.html"), "repo vacío: no sale en descargas")
        comprobar("Nuevo proyecto: Recien Creado" in leer(salida, "feed.xml"), "repo vacío: entrada en el feed")
        # el catálogo externo cae: la web se genera igual
        os.remove(os.path.join(t, "d", "urls.json"))
        codigo, err = generar(salida, carpeta_datos=os.path.join(t, "d"), notas=notas)
        comprobar(codigo == 0 and "Aviso" in err, "catálogo caído: se genera con aviso")
        comprobar("Ahora mismo no se puede leer la lista" in leer(salida, "proyectos/mis-payloads-ps5/index.html"), "catálogo caído: mensaje")


def prueba_guias():
    print("Guías")
    with tempfile.TemporaryDirectory() as t:
        salida = os.path.join(t, "web")
        codigo, err = generar(salida, guias=os.path.join(RAIZ, "guias"))
        comprobar(codigo == 0, f"las guías del repositorio se generan ({err.strip()})")
        vacia = os.path.join(t, "sin-guias")
        os.makedirs(vacia)
        generar(salida, guias=vacia)
        portada = leer(salida, "index.html")
        comprobar('id="guias"' not in portada and ">Guías</a>" not in portada, "sin guías no hay sección ni menú")
        mala = os.path.join(t, "mala")
        os.makedirs(mala)
        with open(os.path.join(mala, "x.md"), "w", encoding="utf-8") as f:
            f.write("---\nfecha: 29/10/2026\n---\nHola\n")
        codigo, err = generar(salida, guias=mala)
        comprobar(codigo == 1 and "AAAA-MM-DD" in err, "fecha mal escrita: error claro")


def prueba_enlaces_guardados():
    print("Vídeos guardados y contador de visitas")
    with tempfile.TemporaryDirectory() as t:
        enlaces = os.path.join(t, "enlaces.json")
        with open(enlaces, "w", encoding="utf-8") as f:
            json.dump({"prueba-nueva": {"id": "vidVIEJO123", "titulo": "Vídeo que ya no está en el feed", "fecha": "2026-01-01T00:00:00+00:00"}}, f)
        sitio = os.path.join(t, "sitio.json")
        with open(os.path.join(RAIZ, "sitio.json"), encoding="utf-8") as f:
            datos = json.load(f)
        datos["goatcounter"] = "mi-contador"
        with open(sitio, "w", encoding="utf-8") as f:
            json.dump(datos, f)
        salida = os.path.join(t, "web")
        codigo, _ = generar(salida, enlaces=enlaces, sitio=sitio)
        comprobar(codigo == 0, "genera con vídeos guardados")
        comprobar("watch?v=vidVIEJO123" in leer(salida, "proyectos/prueba-nueva/index.html"), "vídeo guardado: sigue saliendo")
        comprobar("prueba-nueva" in json.load(open(enlaces, encoding="utf-8")), "vídeo guardado: no se borra")
        portada = leer(salida, "index.html")
        comprobar('data-goatcounter="https://mi-contador.goatcounter.com/count"' in portada and "sin cookies" in portada, "visitas: contador y aviso")
        datos["goatcounter"] = "malo\"><script>"
        with open(sitio, "w", encoding="utf-8") as f:
            json.dump(datos, f)
        generar(salida, enlaces=enlaces, sitio=sitio)
        comprobar("goatcounter" not in leer(salida, "index.html"), "visitas: código raro, sin contador")
        # la nota manda sobre el vídeo detectado
        notas = os.path.join(t, "notas")
        os.makedirs(notas)
        with open(os.path.join(notas, "PS5-AutoupdaterPM.md"), "w", encoding="utf-8") as f:
            f.write("---\nvideo: https://www.youtube.com/watch?v=MANUAL12345\n---\n")
        generar(salida, enlaces=enlaces, notas=notas)
        ps5 = leer(salida, "proyectos/ps5-autoupdaterpm/index.html")
        comprobar("watch?v=MANUAL12345" in ps5 and "watch?v=vidBBBBBBBB" not in ps5.split('id="descarga"', 1)[1].split("</aside>", 1)[0],
                  "vídeo: el de la nota manda")


def prueba_videos_caidos():
    print("YouTube no responde")
    with tempfile.TemporaryDirectory() as t:
        d = os.path.join(t, "d")
        shutil.copytree(os.path.join(DATOS, "basico"), d)
        with open(os.path.join(d, "urls.json"), encoding="utf-8") as f:
            urls = json.load(f)
        urls = {k: v for k, v in urls.items() if "youtube.com" not in k}
        with open(os.path.join(d, "urls.json"), "w", encoding="utf-8") as f:
            json.dump(urls, f)
        salida = os.path.join(t, "web")
        codigo, err = generar(salida, carpeta_datos=d)
        portada = leer(salida, "index.html")
        comprobar(codigo == 0 and 'id="videos"' not in portada and 'id="shorts"' not in portada and "#shorts" not in portada,
                  "sin YouTube ni copia guardada: la web sale sin vídeos ni enlaces a ellos")
        comprobar("Canal de directos en YouTube" in portada and "En directo en Twitch" in portada, "sin YouTube: quedan los enlaces a los directos")
        comprobar("Aviso" in err, "sin YouTube: avisa")


YT = "https://www.youtube.com/feeds/videos.xml"
CANAL_A, CANAL_B = "6efY3r4Oiy0ns4ZEAVw4_A", "K4h49E7Bol5DD-szyOgFgQ"


def feed_yt(*videos):
    """Un feed como los de YouTube, con lo que cambia a cada rato (visitas y fecha de actualización)."""
    x = ('<?xml version="1.0"?><feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/" '
         'xmlns="http://www.w3.org/2005/Atom">')
    for vid, fecha, short, visitas in videos:
        x += (f'<entry><yt:videoId>{vid}</yt:videoId><title>Título {vid}</title>'
              f'<link rel="alternate" href="https://www.youtube.com/{"shorts/" if short else "watch?v="}{vid}"/>'
              f'<published>{fecha}T17:00:00+00:00</published><updated>2026-12-01T00:00:{visitas % 60:02d}+00:00</updated>'
              f'<media:group><media:title>Título {vid}</media:title><media:community><media:statistics views="{visitas}"/>'
              f'</media:community></media:group></entry>')
    return x + "</feed>"


def prueba_youtube():
    print("YouTube: dos canales, Shorts, directos y copia guardada")
    with open(os.path.join(DATOS, "basico", "urls.json"), encoding="utf-8") as f:
        base = {k: v for k, v in json.load(f).items() if "youtube.com" not in k and "ytimg.com" not in k}

    def lista(prefijo, canal):
        return f"{YT}?playlist_id={prefijo}{canal}"

    def feeds(visitas=10):
        return {lista("UULF", CANAL_A): feed_yt(("largoAAAAA1", "2026-10-20", 0, visitas)),
                lista("UUSH", CANAL_A): feed_yt(("shortAAAAA1", "2026-10-22", 1, visitas), ("shortAAAAA2", "2026-10-18", 0, visitas)),
                lista("UULV", CANAL_A): {"__estado": 404}, lista("UULF", CANAL_B): {"__estado": 404},
                lista("UUSH", CANAL_B): feed_yt(("shortBBBBB1", "2026-10-21", 1, visitas)),
                lista("UULV", CANAL_B): feed_yt(("directBBBB1", "2026-10-19", 0, visitas))}

    with tempfile.TemporaryDirectory() as t:
        cache, salida = os.path.join(t, "yt", "listas.json"), os.path.join(t, "web")
        d = os.path.join(t, "d")
        shutil.copytree(os.path.join(DATOS, "basico"), d)

        def pasada(urls, **k):
            with open(os.path.join(d, "urls.json"), "w", encoding="utf-8") as f:
                json.dump(dict(base, **urls), f)
            registro = io.StringIO()
            codigo, err = generar(salida, carpeta_datos=d, registro=registro, **dict({"cache": cache}, **k))
            comprobar(codigo == 0, f"YouTube: genera ({err.strip()[:150]})")
            return leer(salida, "index.html"), registro.getvalue(), err

        portada, reg, _ = pasada(feeds())
        shorts = re.findall(r'<li class="short" data-canal="([^"]+)">\s*<a href="([^"]+)"', portada)
        yt = "https://www.youtube.com/shorts/"
        comprobar(shorts == [("Cacharrear con Juan", yt + "shortAAAAA1"), ("Directo con Juan", yt + "shortBBBBB1"), ("Cacharrear con Juan", yt + "shortAAAAA2")],
                  f"Shorts: los de los dos canales, del más nuevo al más viejo ({shorts})")
        comprobar("short" not in portada.split('id="videos"', 1)[1].split("</section>", 1)[0] and "directBBBB1" in portada.split('id="directos"', 1)[1],
                  "canal sin vídeos largos: sus directos salen en su sección")
        comprobar(portada.count('class="filtro-boton"') == 3 and 'data-filtro="shorts-lista"' in portada, "Shorts: filtro por canal")
        lineas = [x for x in reg.splitlines() if x.startswith("YouTube | ")]
        comprobar(len(lineas) == 6 and "YouTube | Cacharrear con Juan | shorts | UUSH" + CANAL_A + " | HTTP 200 | 2 entradas" in lineas
                  and "YouTube | Directo con Juan | largos | UULF" + CANAL_B + " | HTTP 404 | 0 entradas" in lineas,
                  f"registro: código y entradas de los 6 feeds ({lineas})")
        guardado = json.load(open(cache, encoding="utf-8"))["listas"]
        comprobar(sorted(guardado) == sorted(["UULF" + CANAL_A, "UUSH" + CANAL_A, "UUSH" + CANAL_B, "UULV" + CANAL_B]), f"copia: las 4 listas que salen ({sorted(guardado)})")
        comprobar(all(set(v) == {"id", "titulo", "enlace", "publicado", "canal", "tipo"} for vs in guardado.values() for v in vs), "copia: solo datos que no cambian")
        huella, copia = leer(salida, "huella.txt"), leer(t, "yt/listas.json")
        pasada(feeds(visitas=99999))
        comprobar(leer(salida, "huella.txt") == huella and leer(t, "yt/listas.json") == copia, "más visitas: ni la web ni la copia cambian")

        # todo caído: sale con la última copia buena, igual que antes
        portada2, reg, err = pasada({})
        comprobar(leer(salida, "huella.txt") == huella and portada2 == portada, "YouTube caído: la misma web, desde la copia")
        comprobar(leer(t, "yt/listas.json") == copia, "YouTube caído: la copia no se pierde")
        comprobar("sin respuesta" in reg and "shorts | copia de la caché | 2 entradas" in reg and "Aviso" in err, "YouTube caído: queda en el registro")
        portada3, _, _ = pasada({k: "<html>no es un feed" for k in feeds()})
        comprobar(portada3 == portada, "YouTube contesta algo raro: también vale la copia")
        portada4, _, _ = pasada({k: feed_yt() for k in feeds()})
        comprobar(portada4 == portada, "YouTube contesta vacío: también vale la copia")

        # una lista caída: se separa del feed del canal
        urls = feeds()
        urls[lista("UUSH", CANAL_A)] = {"__estado": 500}
        urls[f"{YT}?channel_id=UC{CANAL_A}"] = feed_yt(("mezclaLARGO", "2026-10-28", 0, 1), ("mezclaSHORT", "2026-10-27", 1, 1))
        urls[lista("UULV", CANAL_B)] = {"__estado": 404}
        urls[f"{YT}?channel_id=UC{CANAL_B}"] = feed_yt(("mezclaDIREC", "2026-10-28", 0, 1), ("mezclaSHOR2", "2026-10-27", 1, 1))
        portada, reg, _ = pasada(urls)
        comprobar(yt + "mezclaSHORT" in portada and "mezclaLARGO" not in portada, "lista de Shorts caída: salen del feed del canal, sin los largos")
        comprobar("watch?v=mezclaDIREC" in portada and "mezclaSHOR2" not in portada, "lista de directos caída: salen del feed del canal, sin los Shorts")
        comprobar(f"todo el canal | UC{CANAL_A} | HTTP 200 | 2 entradas" in reg and "HTTP 500" in reg, "lista caída: queda en el registro")

        # copia rota o manipulada
        with open(cache, "w", encoding="utf-8") as f:
            f.write("{roto")
        _, _, err = pasada({})
        comprobar("no se entiende la copia" in err, "copia rota: avisa y sigue")
        with open(cache, "w", encoding="utf-8") as f:
            json.dump({"listas": {"UUSH" + CANAL_A: [
                {"id": "copiaBUENA1", "titulo": "<b>x</b>", "enlace": "javascript:alert(1)", "publicado": "2026-10-01T00:00:00+00:00", "canal": "Cacharrear con Juan", "tipo": "shorts"},
                {"id": "../mala", "titulo": "x", "enlace": "x", "publicado": "2026-10-01T00:00:00+00:00", "canal": "x", "tipo": "shorts"}]}}, f)
        portada, _, _ = pasada({})
        comprobar(yt + "copiaBUENA1" in portada and "javascript:" not in portada and "../mala" not in portada and "<b>x" not in portada, "copia: se comprueba al leerla")

        # el formato antiguo de sitio.json, con un solo canal
        with open(os.path.join(RAIZ, "sitio.json"), encoding="utf-8") as f:
            viejo = json.load(f)
        viejo["youtube"] = {"canal_id": "UC" + CANAL_A, "url": "https://www.youtube.com/@CacharrearconJuan", "cuantos": 1}
        with open(os.path.join(t, "sitio.json"), "w", encoding="utf-8") as f:
            json.dump(viejo, f)
        portada, _, _ = pasada(feeds(), sitio=os.path.join(t, "sitio.json"))
        comprobar("largoAAAAA1" in portada and 'id="shorts"' not in portada and 'id="directos"' not in portada, "formato antiguo de un canal: sigue valiendo")

    class Mini:
        def __init__(self, *hay):
            self.hay = hay

        def url(self, u):
            if not any(h in u for h in self.hay):
                raise g.ErrorWeb("no")
            return u.encode()
    comprobar(b"hqdefault" in g.leer_miniatura(Mini("hqdefault", "mqdefault"), {"id": "x", "tipo": "shorts"}), "miniatura: la grande para los Shorts")
    with contextlib.redirect_stderr(io.StringIO()):
        comprobar(b"mqdefault" in g.leer_miniatura(Mini("mqdefault"), {"id": "x", "tipo": "shorts"}), "miniatura: si no hay grande, la normal")
        comprobar(g.leer_miniatura(Mini(), {"id": "x", "tipo": "largos"}) is None, "miniatura: si no hay, hueco")
        publicada = Mini("cacharrearconjuan.github.io/videos/x.jpg")
        comprobar(g.leer_miniatura(publicada, {"id": "x", "tipo": "shorts"}, "https://cacharrearconjuan.github.io/") == b"https://cacharrearconjuan.github.io/videos/x.jpg",
                  "miniatura: si YouTube no la da, la de la web publicada")


def prueba_orden_y_antiguos():
    print("Orden de los directos y Shorts antiguos")

    def v(vid, titulo, publicado, tipo="directos", canal="Directo con Juan"):
        return {"id": vid, "titulo": titulo, "publicado": publicado, "canal": canal, "tipo": tipo, "enlace": g.enlace_video(vid, tipo)}

    def ids(videos):
        return [x["id"] for x in videos]

    # el caso real: YouTube da al #22 una fecha posterior a la del #23
    gta = "GTA 6 Modo Historia #{} | CAPITULO {} | PS5"
    d21 = v("byKs3ibpt0g", gta.format(21, 4), "2026-12-14T00:38:34+00:00")
    d22 = v("ljuCRRWw3sM", gta.format(22, 4), "2026-12-14T23:18:45+00:00")
    d23 = v("AXA3qZJ9saE", gta.format(23, 4), "2026-12-14T18:14:02+00:00")
    for entrada in ([d21, d22, d23], [d22, d23, d21], [d23, d21, d22]):
        comprobar(ids(g.ordenar_videos(entrada, "directos")) == ids([d23, d22, d21]), "directos: #23, #22 y #21")
    comprobar(ids(g.ordenar_videos([d21, d22, d23], "largos")) == ids([d22, d23, d21]), "los que no son directos, por fecha")
    suelto = v("suelto00001", "Probando el volante", "2026-12-14T20:00:00+00:00")
    comprobar(ids(g.ordenar_videos([d21, suelto, d22, d23], "directos")) == ids([d23, suelto, d22, d21]), "directos sin número: se quedan en su puesto, por fecha")
    r9, r8 = (v(f"residente{n:02d}", f"Resident Evil Requiem #{n}", f) for n, f in ((9, "2026-12-10T10:00:00+00:00"), (8, "2026-12-15T10:00:00+00:00")))
    comprobar(ids(g.ordenar_videos([r9, d21, d22, d23, r8], "directos")) == ids([r9, d23, d22, d21, r8]), "directos: cada serie con su numeración")
    a, b = v("etiqueta001", "Carreras #fc24 en directo", "2026-12-02T10:00:00+00:00"), v("etiqueta002", "Carreras #99x en directo", "2026-12-01T10:00:00+00:00")
    comprobar(ids(g.ordenar_videos([b, a], "directos")) == ids([a, b]), "directos: una etiqueta no es un número de serie")

    ahora = g.dt.datetime(2026, 12, 25, 12, tzinfo=g.ZONA)
    hace = lambda dias: (ahora - g.dt.timedelta(days=dias)).isoformat()  # noqa: E731
    lista = [v("reciente001", "Nuevo", hace(1), "shorts"), v("justo000001", "Justo", hace(365), "shorts"), v("antiguo0001", "Viejo", hace(366), "shorts")]
    comprobar(ids(g.sin_antiguos(lista, 365, ahora)) == ["reciente001", "justo000001"], "Shorts: el de más de 365 días se descarta y el reciente entra")
    comprobar(g.sin_antiguos(lista, 0, ahora) == lista, "Shorts: con 0, sin límite")
    sitio = json.load(open(os.path.join(RAIZ, "sitio.json"), encoding="utf-8"))
    comprobar(sitio["youtube"].get("max_dias_shorts") == 365, "sitio.json: Shorts de un año como mucho")

    # en la portada, con cuatro directos para tres huecos y un Short de 2024
    d24 = v("directo0024", gta.format(24, 5), "2026-12-13T10:00:00+00:00")
    corto, viejo = v("shortNUEVO1", "Short nuevo", "2026-12-24T18:00:00+00:00", "shorts"), v("shortVIEJO1", "Short viejo", "2024-01-02T21:49:29+00:00", "shorts")
    with tempfile.TemporaryDirectory() as t:
        d, salida, copia = os.path.join(t, "d"), os.path.join(t, "web"), os.path.join(t, "copia.json")
        shutil.copytree(os.path.join(DATOS, "basico"), d)
        with open(os.path.join(d, "urls.json"), encoding="utf-8") as f:
            urls = {k: x for k, x in json.load(f).items() if "youtube.com" not in k and "ytimg.com" not in k}
        with open(os.path.join(d, "urls.json"), "w", encoding="utf-8") as f:
            json.dump(urls, f)
        with open(copia, "w", encoding="utf-8") as f:
            json.dump({"listas": {"UULV" + CANAL_B: [d22, d23, d21, d24], "UUSH" + CANAL_B: [corto, viejo]}}, f)
        codigo, err = generar(salida, carpeta_datos=d, respaldo=copia, ahora="2026-12-25")
        portada = leer(salida, "index.html")
        directos = portada.split('id="directos"', 1)[1].split("</section>", 1)[0]
        comprobar(codigo == 0 and re.findall(r"watch\?v=([\w-]+)", directos) == ids([d24, d23, d22]), f"portada: los tres directos con el número más alto ({err.strip()[:100]})")
        comprobar("video-fecha" not in directos and "de diciembre de 2026" not in directos, "portada: los directos, sin fecha")
        comprobar("shortNUEVO1" in portada and "shortVIEJO1" not in portada, "portada: sin Shorts de más de un año")
        comprobar("shortVIEJO1" in leer(salida, "videos/listas.json"), "la copia de las listas sigue entera")


def prueba_video_de_la_nota():
    print("Vídeo puesto en la nota")
    datos, _ = g.leer_nota(os.path.join(RAIZ, "notas"), "PS5-AutoupdaterPM")
    fijo = "https://www.youtube.com/watch?v=-AMV7ZAM4Ys"
    comprobar(datos.get("video") == fijo, f"PS5-AutoupdaterPM: vídeo fijo en su nota ({datos.get('video')})")

    def enlazar(guardado, video):
        with tempfile.TemporaryDirectory() as t:
            ruta = os.path.join(t, "enlaces.json")
            with open(ruta, "w", encoding="utf-8") as f:
                json.dump(guardado, f)
            p = {"repo": "PS5-AutoupdaterPM", "slug": "ps5-autoupdaterpm", "video": video}
            g.enlazar_videos({"usuario": U, "url": "https://cacharrearconjuan.github.io"}, [p], [], ruta)
            return p["video"], p.get("video_titulo")
    igual = {"ps5-autoupdaterpm": {"id": "-AMV7ZAM4Ys", "titulo": "Mi vídeo", "fecha": "2026-08-01"}}
    otro = {"ps5-autoupdaterpm": {"id": "otroVIDEO01", "titulo": "Otro", "fecha": "2026-08-01"}}
    comprobar(enlazar({}, fijo) == (fijo, None), "sin caché, el vídeo de la nota sigue")
    comprobar(enlazar(igual, fijo) == (fijo, "Mi vídeo"), "con caché, el de la nota lleva además su título")
    comprobar(enlazar(otro, fijo) == (fijo, None), "la nota manda y no coge el título de otro vídeo")
    comprobar(enlazar(igual, None) == (fijo, "Mi vídeo"), "sin nota, el de la caché, como antes")


def prueba_secciones():
    print("Descargas y Detrás del canal")
    comprobar(g.seccion_proyecto({}, True) == "descargas" and g.seccion_proyecto({}, False) is None, "sección: automática solo si hay algo que descargar")
    comprobar(g.seccion_proyecto({"seccion": "Detrás"}, True) == "detras" and g.seccion_proyecto({"seccion": "descargas"}, False) == "descargas", "sección: manda la nota")
    with contextlib.redirect_stderr(io.StringIO()) as err:
        comprobar(g.seccion_proyecto({"seccion": "otra"}, True, "x") == "descargas" and "otra" in err.getvalue(), "sección: si no existe, avisa y va sola")
    notas = os.path.join(RAIZ, "notas")
    orden = {}
    for f in os.listdir(notas):
        datos, _ = g.leer_nota(notas, f[:-3])
        orden[f[:-3]] = (datos.get("seccion"), int(datos.get("orden", 1000)))
    de = lambda s: [n for n, (x, _) in sorted(orden.items(), key=lambda p: p[1][1]) if x == s]  # noqa: E731
    comprobar(de("descargas") == ["y2jb-pkg", "PS5-AutoupdaterPM", "mis-payloads-ps5", "lanzador-scrcpy"], f"notas: descargas en su orden ({de('descargas')})")
    comprobar(de("detras") == [], f"notas: nada en Detrás del canal ({de('detras')})")

    # los repositorios de uso propio no salen en ningún sitio: ni en la portada, ni con página, ni en el feed
    propios = ["directo-a-shorts", "cacharrear-idiomas", "radar-scene", "Ofertas"]
    with tempfile.TemporaryDirectory() as t:
        d, salida = os.path.join(t, "d"), os.path.join(t, "web")
        shutil.copytree(os.path.join(DATOS, "basico"), d)
        with open(os.path.join(d, "api.json"), encoding="utf-8") as f:
            api = json.load(f)
        clave = next(k for k in api if k.startswith(f"/users/{U}/repos"))
        for n in propios:
            api[clave].append(dict(api[clave][0], name=n, html_url=f"https://github.com/{U}/{n}", description="Uso propio"))
        with open(os.path.join(d, "api.json"), "w", encoding="utf-8") as f:
            json.dump(api, f)
        codigo, err = generar(salida, carpeta_datos=d)
        comprobar(codigo == 0, f"ocultos: genera ({err.strip()[:150]})")
        portada = leer(salida, "index.html")
        comprobar('id="detras"' not in portada and "Detrás del canal" not in portada, "ocultos: sin sección Detrás del canal")
        for n in propios:
            comprobar(not os.path.exists(os.path.join(salida, "proyectos", n.lower())), f"ocultos: {n} no tiene página")
            for ruta in ("index.html", "descargas/index.html", "feed.xml", "sitemap.xml"):
                texto = leer(salida, ruta).lower()
                comprobar(f"proyectos/{n.lower()}/" not in texto and f"github.com/{U}/{n.lower()}" not in texto, f"ocultos: {n} no sale en {ruta}")


def prueba_web_propia():
    print("Un proyecto que es una web (y2jb-pkg)")
    web, video = "https://cacharrearconjuan.github.io/y2jb-pkg/", "https://www.youtube.com/watch?v=L7kfTisPvUY"
    with tempfile.TemporaryDirectory() as t:
        antes, d, despues = os.path.join(t, "a", "web"), os.path.join(t, "d"), os.path.join(t, "b", "web")
        notas = os.path.join(RAIZ, "notas")
        os.makedirs(os.path.dirname(antes))
        os.makedirs(os.path.dirname(despues))
        generar(antes, notas=notas)
        shutil.copytree(os.path.join(DATOS, "basico"), d)
        with open(os.path.join(d, "api.json"), encoding="utf-8") as f:
            api = json.load(f)
        clave = next(k for k in api if k.startswith(f"/users/{U}/repos"))
        api[clave].append(dict(api[clave][0], name="y2jb-pkg", html_url=f"https://github.com/{U}/y2jb-pkg", description="x",
                               created_at="2026-10-28T10:00:00Z", pushed_at="2026-10-29T10:00:00Z"))
        api[f"/repos/{U}/y2jb-pkg/readme"] = {"path": "README.md", "encoding": "base64",
                                              "content": base64.b64encode(b"# y2jb-pkg\n\nnpx wrangler deploy").decode()}
        with open(os.path.join(d, "api.json"), "w", encoding="utf-8") as f:
            json.dump(api, f)
        codigo, err = generar(despues, carpeta_datos=d, notas=notas)
        comprobar(codigo == 0, f"web propia: genera ({err.strip()[:150]})")
        ficha = leer(despues, "index.html").split('href="proyectos/y2jb-pkg/"', 1)[1].split("</li>", 1)[0]
        comprobar(f'<a class="pad" href="{web}"><span class="pad-nombre">Abrir el descargador</span></a>' in ficha, "web propia: la ficha la abre")
        comprobar("Ver el proyecto" not in ficha, "web propia: un solo botón en la ficha")
        pagina = leer(despues, "proyectos/y2jb-pkg/index.html")
        comprobar(f'class="pad" href="{web}"' in pagina and video in pagina, "web propia: su página la abre y enlaza el vídeo")
        comprobar("wrangler" not in pagina and "PPSA01652" in pagina, "web propia: sale la nota y no el README («readme: no»)")
        comprobar(f'href="{web}"' in leer(despues, "descargas/index.html"), "web propia: sale en descargas")
        comprobar("/proyectos/y2jb-pkg/" in leer(despues, "sitemap.xml"), "web propia: su página va en el mapa")
        # la dirección /y2jb-pkg/ es de su propio repositorio: aquí no puede haber nada que la tape
        comprobar(not os.path.exists(os.path.join(despues, "y2jb-pkg")), "web propia: la web no pisa /y2jb-pkg/")
        # lo demás queda igual
        for ruta in ("pc/index.html", "privacidad/index.html", "404.html", "proyectos/ps5-autoupdaterpm/index.html",
                     "proyectos/mis-payloads-ps5/index.html", "proyectos/lanzador-scrcpy/index.html"):
            comprobar(leer(antes, ruta) == leer(despues, ruta), f"web propia: {ruta} no cambia")
        portada = leer(despues, "index.html")
        boton = f'<a class="pad destacado" href="{web}">'
        comprobar(portada.count(boton) == 1 and portada.index('class="placa-titulo"') < portada.index(boton) < portada.index('class="rapidos"'),
                  "destacado: bajo el título y encima de los canales")
    for malo in ({}, {"destacado": {}}, {"destacado": {"texto": "x", "url": "javascript:alert(1)"}}, {"destacado": {"url": web}}):
        comprobar(g.boton_destacado(malo) == "", f"destacado: sin texto o sin dirección segura no sale ({malo})")
    comprobar(g.botones_extra({"extra_descargas": [("Malo", "javascript:alert(1)")]}) == "", "web propia: nada de direcciones no seguras")


def prueba_seguridad_paginas():
    print("Política de seguridad, buscadores e iconos")
    with tempfile.TemporaryDirectory() as t:
        salida = os.path.join(t, "web")
        generar(salida)
        csp = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' https: data:; connect-src 'self'; "
               "object-src 'none'; base-uri 'self'; form-action 'none'")
        rutas = list(paginas_html(salida))
        for ruta in ("index.html", "404.html", "pc/index.html", "descargas/index.html", "privacidad/index.html", "videos/listas.json",
                     "guias/guia-prueba/index.html", "proyectos/lanzador-scrcpy/index.html", "feed.xml", "sitemap.xml", "robots.txt", "huella.txt",
                     "manifest.webmanifest", "apple-touch-icon.png", "icono.svg", "og.png", "og-pc.png", "og-guias.png", "ui.js", ".nojekyll"):
            comprobar(os.path.exists(os.path.join(salida, ruta)), f"sale {ruta}")
        for ruta in rutas:
            x = leer(salida, ruta)
            cabeza = x.split("</head>", 1)[0]
            comprobar(f'<meta http-equiv="Content-Security-Policy" content="{csp}">' in cabeza, f"{ruta}: política de seguridad")
            comprobar(cabeza.index("Content-Security-Policy") < cabeza.index("<link"), f"{ruta}: la política va antes que lo que carga")
            dentro = [a for a, c in re.findall(r"<script([^>]*)>(.*?)</script>", x, re.S) if c.strip() and "application/ld+json" not in a]
            comprobar(not dentro, f"{ruta}: ningún script dentro de la página")
            comprobar(not re.search(r"<style|\sstyle=|\son[a-z]+=\"|<iframe", x), f"{ruta}: ni estilos, ni eventos, ni marcos dentro")
            comprobar(all(not s.startswith(("http:", "//")) and (not s.startswith("https:") or ruta == "404.html" and s.startswith("https://cacharrearconjuan.github.io/"))
                          for s in re.findall(r'<script src="([^"]+)"', x)), f"{ruta}: ningún script de fuera")
            for ld in re.findall(r'<script type="application/ld\+json">(.*?)</script>', x, re.S):
                try:
                    comprobar(json.loads(ld)["@context"] == "https://schema.org", f"{ruta}: datos para buscadores")
                except ValueError:
                    comprobar(False, f"{ruta}: JSON-LD roto")
            comprobar(cabeza.count('rel="preload"') == 2 and "bricolage.woff2" in cabeza and "atkinson.woff2" in cabeza, f"{ruta}: precarga dos fuentes")

        def tipos(ruta):
            return [json.loads(x)["@type"] for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', leer(salida, ruta), re.S)]
        comprobar(tipos("index.html") == ["WebSite"], "buscadores: WebSite en la portada")
        comprobar(tipos("proyectos/lanzador-scrcpy/index.html") == ["BreadcrumbList", "SoftwareApplication"], "buscadores: programa con descarga")
        comprobar(tipos("proyectos/mis-payloads-ps5/index.html") == ["BreadcrumbList"], "buscadores: sin versiones no es un programa")
        guia, pc = leer(salida, "guias/guia-prueba/index.html"), leer(salida, "pc/index.html")
        comprobar('property="og:type" content="article"' in guia and "/og-guias.png" in guia, "guía: artículo, con su imagen")
        comprobar('property="og:type" content="website"' in pc and "/og-pc.png" in pc, "pc: con su imagen")
        comprobar("\\u003c/script" in g.json_ld({"x": "</script><script>alert(1)"}) and g.json_ld({"x": "</script>"}).count("</script>") == 1, "buscadores: nada puede cerrar la etiqueta")
        mapa = leer(salida, "sitemap.xml")
        comprobar("/proyectos/lanzador-scrcpy/</loc><lastmod>2026-10-29</lastmod>" in mapa and re.search(r"/guias/guia-prueba/</loc><lastmod>\d{4}-\d\d-\d\d<", mapa), "sitemap: fecha de proyectos y guías")
        manifiesto = json.loads(leer(salida, "manifest.webmanifest"))
        comprobar(all(os.path.exists(os.path.join(salida, i["src"])) for i in manifiesto["icons"]), "manifiesto: sus iconos")
        fuentes = sorted(f for f in os.listdir(os.path.join(salida, "fuentes")))
        comprobar(fuentes == ["OFL-Atkinson-Hyperlegible-Next.txt", "OFL-Bricolage-Grotesque.txt", "atkinson-italic.woff2", "atkinson.woff2", "bricolage.woff2"], f"fuentes: solo WOFF2 y sus licencias ({fuentes})")
        for f in fuentes[2:]:
            with open(os.path.join(salida, "fuentes", f), "rb") as fh:
                comprobar(fh.read(4) == b"wOF2", f"{f}: es WOFF2")
    con = g.politica_csp({"goatcounter": "mi-contador"})
    comprobar("script-src 'self' https://gc.zgo.at;" in con and "connect-src 'self' https://mi-contador.goatcounter.com;" in con, "política: deja pasar el contador si se activa")


def prueba_vuelos():
    print("Herramienta aparte: vuelos/")
    origen = os.path.join(RAIZ, "vuelos")
    with tempfile.TemporaryDirectory() as tmp:
        salida = os.path.join(tmp, "sitio")
        comprobar(generar(salida)[0] == 0, "vuelos: se genera con la web")
        comprobar(sorted(os.listdir(os.path.join(salida, "vuelos"))) == sorted(os.listdir(origen)) == sorted(g.ARCHIVOS_VUELOS), "vuelos: están todos sus archivos y ninguno más")
        html, sw = leer(salida, "vuelos/index.html"), leer(salida, "vuelos/sw.js")

        # fuera de los buscadores y sin un solo enlace desde la web
        comprobar('<meta name="robots" content="noindex, nofollow">' in html, "vuelos: noindex, nofollow")
        comprobar("\nDisallow: /vuelos/\n" in leer(salida, "robots.txt"), "vuelos: Disallow en robots.txt")
        paginas = list(paginas_html(salida))
        comprobar(len(paginas) > 5 and not [p for p in paginas if "vuelos" in leer(salida, p).lower()], "vuelos: ninguna página pública la nombra ni la enlaza")
        comprobar("vuelos" not in leer(salida, "sitemap.xml").lower() and "vuelos" not in leer(salida, "feed.xml").lower(), "vuelos: fuera de sitemap.xml y feed.xml")
        comprobar(not any("vuelos" in r for r in repasar.RUTAS), "vuelos: el repaso público no la nombra")

        # política estricta, y la página la cumple
        csp = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">', html)[1]
        reglas = {x.split()[0]: x.split()[1:] for x in csp.split(";") if x.strip()}
        comprobar(not re.search(r"unsafe|data:|\*|http:|frame-ancestors|report", csp), f"vuelos: política sin excepciones ({csp})")
        comprobar(reglas["default-src"] == ["'none'"] and reglas["script-src"] == reglas["style-src"] == reglas["worker-src"] == ["'self'"]
                  and reglas["connect-src"] == ["'self'", "https://api.github.com"], "vuelos: solo lo suyo y la API de GitHub")
        comprobar(not re.search(r"<style|\sstyle=|\son[a-z]+=|<script(?![^>]*\ssrc=)|javascript:", html, re.I), "vuelos: sin estilos ni código en la página")
        comprobar(all(re.match(r"(logica|app)\.js\?v=[0-9a-f]{10}$", x) for x in re.findall(r'<script src="([^"]+)"', html)), "vuelos: sin código de terceros")
        r = revisar_html(html)
        comprobar(not r.errores and not r.pila and len(r.ids) == len(set(r.ids)), f"vuelos: etiquetas equilibradas e ids únicos ({r.errores[:3]} {r.pila[:3]})")
        ids = set(r.ids)
        nombrados = set(re.findall(r"""\$\('([\w-]+)'\)""", leer(origen, "app.js")))
        propios = set(re.findall(r"""id: '([\w-]+)'""", leer(origen, "app.js")))
        comprobar(nombrados <= ids | propios, f"vuelos: la página tiene todo lo que usa el código ({nombrados - ids - propios})")
        for u in re.findall(r'(?:href|src)="([^"#][^"]*)"', html):
            if not u.startswith("https://"):
                comprobar(os.path.exists(os.path.join(salida, "vuelos", u.split("?")[0])), f"vuelos: existe {u}")

        # instalable, y se renueva al cambiar
        m = json.loads(leer(salida, "vuelos/manifest.webmanifest"))
        comprobar(m["start_url"] == m["scope"] == m["id"] == "/vuelos/" and m["display"] == "standalone", "vuelos: manifiesto con su propio alcance")
        for i in m["icons"]:
            with open(os.path.join(salida, "vuelos", i["src"]), "rb") as f:
                datos = f.read()
            if i["type"] == "image/png":
                lado = int(i["sizes"].split("x")[0])
                comprobar(datos[:8] == b"\x89PNG\r\n\x1a\n" and datos[16:24] == lado.to_bytes(4, "big") * 2, f"vuelos: {i['src']} mide {i['sizes']}")
        comprobar('rel="manifest" href="manifest.webmanifest"' in html and "register('sw.js')" in leer(salida, "vuelos/app.js"), "vuelos: enlaza el manifiesto y registra sw.js")
        versiones = set(re.findall(r"\?v=([0-9a-f]+)", html)) | set(re.findall(r"const VERSION = '([0-9a-f]{10})';", sw))
        comprobar(len(versiones) == 1 and "__VERSION__" not in html + sw, f"vuelos: la misma versión en la página y en sw.js ({versiones})")
        for ruta in re.findall(r"'(\.\./[^']+)'", sw):
            comprobar(os.path.exists(os.path.normpath(os.path.join(salida, "vuelos", ruta))), f"vuelos: sw.js guarda {ruta}, que existe")
        copia = os.path.join(tmp, "raiz")
        shutil.copytree(origen, os.path.join(copia, "vuelos"))
        with open(os.path.join(copia, "vuelos", "estilos.css"), "a", encoding="utf-8") as f:
            f.write("/* otro */\n")
        with mock.patch.object(g, "RAIZ", copia):
            g.copiar_vuelos(os.path.join(tmp, "otra"))
            comprobar(f"const VERSION = '{versiones.pop()}'" not in leer(tmp, "otra/vuelos/sw.js"), "vuelos: si cambia un archivo, cambia la versión")
            os.remove(os.path.join(copia, "vuelos", "logica.js"))
            try:
                g.copiar_vuelos(os.path.join(tmp, "otra"))
                falta = False
            except g.ErrorWeb:
                falta = True
            comprobar(falta, "vuelos: si falta un archivo, no se publica")

    # ni datos personales ni el repositorio privado (se llama como la carpeta, con mayúscula: aquí no se escribe)
    privado = re.compile(r"\b" + "vuelos".capitalize() + r"\b")
    fijas = {"coordenadas": r"-?\b\d{1,3}\.\d{4,}\b", "código postal": r"\b[A-Z]{2},? \d{5}\b|\bC\.? ?P\.? \d{5}\b",
             "calle": r"\b(?:\d+ )?[A-Z][a-z]+ (?:St|Ave|Blvd|Rd|Dr|Ln|Pkwy|Street|Avenue|Road|Drive|Lane)\b|\b(?:[Cc]alle|[Aa]venida|[Pp]laza) [A-Z]",
             "llave": r"gh[pousr]_\w{10,}|github_pat_\w{10,}"}
    for f in g.ARCHIVOS_VUELOS:
        if f.endswith(".png"):
            continue
        texto = leer(origen, f)
        comprobar(not privado.search(texto) and not re.search(r"github\.com/(?:repos/)?" + U, texto, re.I), f"vuelos/{f}: no nombra ningún repositorio")
        for que, patron in fijas.items():
            if f != "icono.svg":
                comprobar(not re.search(patron, texto), f"vuelos/{f}: sin {que} ({(re.search(patron, texto) or [''])[0]})")
    for f in ("web/generar.py", "tests/probar.py", "tests/probar_vuelos.js", ".github/workflows/web.yml", "README.md"):
        comprobar(not privado.search(leer(RAIZ, f)), f"{f}: no nombra el repositorio privado")


def prueba_workflow():
    print("Workflow")
    carpeta = os.path.join(RAIZ, ".github", "workflows")
    comprobar(sorted(os.listdir(carpeta)) == ["web.yml"], "workflows: solo web.yml")
    with open(os.path.join(carpeta, "web.yml"), encoding="utf-8") as f:
        y = f.read()
    comprobar(y.count("actions/checkout@") == y.count("persist-credentials: false") == 2, "workflow: checkout sin credenciales guardadas")
    comprobar(re.search(r"workflow_dispatch:.*\n    inputs:\n      forzar_sin_videos:\n(        .*\n)*?        type: boolean\n        required: false\n        default: false\n", y),
              "workflow: forzar_sin_videos, opcional y apagado")
    comprobar("FORZAR: ${{ inputs.forzar_sin_videos }}" in y and 'web/decidir.py --nueva _site --url "$url" --evento "$EVENTO" --forzar "$FORZAR"' in y,
              "workflow: el freno decide si se publica")
    comprobar("needs: [construir, publicar]" in y and y.index("actions/deploy-pages@") < y.index("web/repasar.py"), "workflow: repaso después de publicar")
    comprobar(not re.search(r"run:[^\n]*\$\{\{ *(inputs|github\.event)", y), "workflow: nada de fuera metido en una orden")
    comprobar("ofertas" not in y.lower(), "workflow: sin lo que se quitó")
    comprobar(y.count("run: node tests/probar_vuelos.js\n") == 1 and y.index("tests/probar_vuelos.js") < y.index("web/generar.py --salida"),
              "workflow: pasa las pruebas de vuelos/ antes de generar")
    comprobar("key: youtube-rss-${{ github.run_id }}" in y and "restore-keys: youtube-rss-" in y and "--cache-youtube _youtube/listas.json" in y, "workflow: copia rodante de YouTube")
    comprobar(all(re.match(r"^[0-9a-f]{40}$", x) for x in re.findall(r"uses: [^@\s]+@(\S+)", y)), "workflow: acciones fijadas por commit")
    comprobar("contents: write" not in y and "actions: write" not in y, "workflow: sin permisos de escritura en el repositorio")


def prueba_scripts():
    node = shutil.which("node")
    if node:
        r = subprocess.run([node, "--check", os.path.join(RAIZ, "plantilla", "ui.js")], capture_output=True, text=True, timeout=60)
        comprobar(r.returncode == 0, f"ui.js: se entiende ({r.stderr.strip()[:200]})")


def prueba_reintentos():
    print("YouTube: repetir lo que falla")
    canales = g.canales_youtube(json.loads(leer(RAIZ, "sitio.json")))

    def lista(prefijo, canal):
        return f"{YT}?playlist_id={prefijo}{canal}"

    def canal(c):
        return f"{YT}?channel_id=UC{c}"

    class Api(g.ApiFalsa):
        """Direcciones con su respuesta: un texto, un código o una lista con lo que contesta cada vez."""
        def __init__(self, respuestas):
            pasar = lambda x: x if isinstance(x, str) else {"__estado": x}  # noqa: E731
            self.urls = {u: {"__serie": [pasar(x) for x in v]} if isinstance(v, list) else pasar(v) for u, v in respuestas.items()}
            self.urls_pedidas = []

    def pedir(respuestas, esperas=(30, 60)):
        api, dormido, reg = Api(respuestas), [], io.StringIO()
        with contextlib.redirect_stdout(reg), contextlib.redirect_stderr(io.StringIO()):
            listas = g.pedir_listas_youtube(api, canales, esperas, dormido.append)
        return listas, api.urls_pedidas, dormido, reg.getvalue()

    A, B = CANAL_A, CANAL_B
    largo, short, short_b, directo = (feed_yt((v, "2026-10-20", s, 1)) for v, s in (("largoAAAAA1", 0), ("shortAAAAA1", 1), ("shortBBBBB1", 1), ("directBBBB1", 0)))
    bien = {lista("UULF", A): largo, lista("UUSH", A): short, lista("UULV", A): 404, lista("UULF", B): 404,
            lista("UUSH", B): short_b, lista("UULV", B): directo}

    listas, pedidas, dormido, reg = pedir(bien)
    comprobar(len(pedidas) == 6 and not dormido, f"todo bien: 6 peticiones y ninguna espera ({len(pedidas)}, {dormido})")

    # 503 a la primera, 200 al repetir
    mal = {k: ([503, v] if v != 404 else 404) for k, v in bien.items()}
    mal.update({canal(A): 503, canal(B): 503})
    listas, pedidas, dormido, reg = pedir(mal)
    ids = {k: [v["id"] for v in vs] for k, vs in listas.items() if vs}
    comprobar(ids == {("UC" + A, "largos"): ["largoAAAAA1"], ("UC" + A, "shorts"): ["shortAAAAA1"],
                      ("UC" + B, "shorts"): ["shortBBBBB1"], ("UC" + B, "directos"): ["directBBBB1"]}, f"503 y luego 200: salen todos ({ids})")
    comprobar(dormido == [30], f"503 y luego 200: basta la primera espera ({dormido})")
    comprobar("UUSH" + A + " | HTTP 503 | 0 entradas" in reg and "UUSH" + A + " | HTTP 200 | 1 entradas | intento 2" in reg, "503 y luego 200: las dos veces en el registro")

    # siempre caído: tres tandas, y cada dirección una vez en cada una
    caido = {u: 503 for u in list(bien) + [canal(A), canal(B)]}
    listas, pedidas, dormido, reg = pedir(caido)
    comprobar(dormido == [30, 60] and sum(dormido) <= 90, f"caído: espera 30 y 60 s, y para ({dormido})")
    for c in (canal(A), canal(B)):
        comprobar(pedidas.count(c) == 3, f"caído: el feed del canal, una vez por tanda ({pedidas.count(c)})")
    comprobar(len(pedidas) == 8 * 3 and not any(listas.values()), f"caído: 8 peticiones por tanda ({len(pedidas)})")
    listas, pedidas, dormido, _ = pedir(caido, ())
    comprobar(len(pedidas) == 8 and not dormido, "sin esperas configuradas no se repite nada")

    # sin red: también se repite
    listas, pedidas, dormido, reg = pedir({})
    comprobar(dormido == [30, 60] and "sin respuesta" in reg, "sin red: se repite igual")

    # 404: nunca se repite
    listas, pedidas, dormido, _ = pedir({u: 404 for u in caido})
    comprobar(not dormido and len(pedidas) == len(set(pedidas)) == 8, f"404: no se repite ({dormido}, {len(pedidas)})")
    listas, pedidas, dormido, _ = pedir(dict(bien, **{lista("UUSH", A): 404, lista("UULF", A): [503, largo], canal(A): [503, feed_yt(("mezclaSHORT", "2026-10-27", 1, 1))]}))
    comprobar(pedidas.count(lista("UUSH", A)) == 1 and pedidas.count(lista("UULF", A)) == 2, "404 junto a un 503: solo se repite el 503")
    comprobar([v["id"] for v in listas[("UC" + A, "shorts")]] == ["mezclaSHORT"], "404 en la lista: sale del feed del canal al repetir")

    # el feed del canal se pide una vez y sirve para varios tipos
    mezcla = feed_yt(("mezclaLARGO", "2026-10-28", 0, 1), ("mezclaSHORT", "2026-10-27", 1, 1))
    listas, pedidas, dormido, _ = pedir({u: (mezcla if u in (canal(A), canal(B)) else 503) for u in caido})
    comprobar(pedidas.count(canal(A)) == pedidas.count(canal(B)) == 1 and not dormido, "feed del canal: una sola petición para todos sus tipos")
    comprobar([v["id"] for v in listas[("UC" + A, "largos")]] == ["mezclaLARGO"] and [v["id"] for v in listas[("UC" + A, "shorts")]] == ["mezclaSHORT"]
              and [v["enlace"] for v in listas[("UC" + B, "directos")]] == ["https://www.youtube.com/watch?v=mezclaLARGO"], "feed del canal: repartido por tipos")

    # lo que no sale en la portada no hace esperar
    listas, pedidas, dormido, _ = pedir(dict(bien, **{lista("UULV", A): 503, lista("UULF", B): 503}))
    comprobar(not dormido and canal(A) not in pedidas, "una lista que no sale en la portada no hace repetir")

    # de principio a fin, con la opción de la línea de órdenes
    with tempfile.TemporaryDirectory() as t:
        d, salida = os.path.join(t, "d"), os.path.join(t, "web")
        shutil.copytree(os.path.join(DATOS, "basico"), d)
        urls = {k: v for k, v in json.loads(leer(d, "urls.json")).items() if "youtube.com" not in k}
        for u, v in bien.items():
            urls[u] = {"__serie": [{"__estado": 503}, v if v != 404 else {"__estado": 404}]}
        with open(os.path.join(d, "urls.json"), "w", encoding="utf-8") as f:
            json.dump(urls, f)
        generar(salida, carpeta_datos=d, esperas="0,0")
        portada = leer(salida, "index.html")
        comprobar(all(x in portada for x in ("largoAAAAA1", "shortAAAAA1", "shortBBBBB1", "directBBBB1")), "503 y luego 200: la web sale con todos los vídeos")
    comprobar(g.ESPERAS_YT == (30, 60), "esperas de verdad: 30 y 60 s")


def prueba_copia_publicada():
    print("YouTube: la copia que lleva la web publicada")
    web = "https://cacharrearconjuan.github.io"
    with tempfile.TemporaryDirectory() as t:
        d, salida = os.path.join(t, "d"), os.path.join(t, "web")
        shutil.copytree(os.path.join(DATOS, "basico"), d)
        completas = json.loads(leer(d, "urls.json"))
        completas[f"{YT}?playlist_id=UULF{CANAL_A}"] = feed_yt(("largoAAAAA1", "2026-10-20", 0, 5))
        completas[f"{YT}?playlist_id=UUSH{CANAL_A}"] = feed_yt(("shortAAAAA1", "2026-10-22", 1, 5))

        def pasada(urls, **k):
            with open(os.path.join(d, "urls.json"), "w", encoding="utf-8") as f:
                json.dump(urls, f)
            registro = io.StringIO()
            codigo, err = generar(salida, carpeta_datos=d, registro=registro, **k)
            comprobar(codigo == 0, f"copia publicada: genera ({err.strip()[:150]})")
            return leer(salida, "index.html"), registro.getvalue(), err

        buena, _, _ = pasada(completas)
        listas = leer(salida, "videos/listas.json")
        datos = json.loads(listas)
        comprobar(list(datos) == ["listas"] and all(set(v) == set(g.CAMPOS_VIDEO) for vs in datos["listas"].values() for v in vs) and len(datos["listas"]) == 4,
                  "listas.json: solo las listas, con datos que no cambian")
        huella = leer(salida, "huella.txt")
        pasada(dict(completas, **{f"{YT}?playlist_id=UULF{CANAL_A}": feed_yt(("largoAAAAA1", "2026-10-20", 0, 777777))}))
        comprobar(leer(salida, "videos/listas.json") == listas and leer(salida, "huella.txt") == huella, "más visitas: listas.json y la huella no cambian")

        # sin YouTube, sin sus miniaturas y sin caché: todo sale de la web publicada
        fotos = {f"{web}/videos/{f}": "base64:" + base64.b64encode(open(os.path.join(salida, "videos", f), "rb").read()).decode()
                 for f in os.listdir(os.path.join(salida, "videos")) if f.endswith(".jpg")}
        sin_yt = {k: v for k, v in completas.items() if "youtube.com" not in k and "ytimg.com" not in k}
        publicada = dict(sin_yt, **fotos, **{f"{web}/videos/listas.json": listas})
        portada, reg, _ = pasada(publicada)
        comprobar(portada == buena and leer(salida, "huella.txt") == huella, "todo caído y sin caché: la misma web, desde la copia publicada")
        comprobar("shorts | copia de la caché | 0 entradas" in reg and "shorts | copia de la web publicada | 1 entradas" in reg, "todo caído y sin caché: queda en el registro")

        # la caché va antes que la copia publicada
        cache = os.path.join(t, "cache.json")
        otra = json.loads(listas)
        otra["listas"]["UULF" + CANAL_A][0]["id"] = "deLACACHE01"
        with open(cache, "w", encoding="utf-8") as f:
            json.dump(otra, f)
        portada, _, _ = pasada(publicada, cache=cache)
        comprobar("v=deLACACHE01" in portada and "v=largoAAAAA1" not in portada, "orden: antes la caché que la web publicada")

        # copias publicadas que no valen
        for mala in ("<html>no es JSON", '{"listas": []}', "[]", '{"listas": {"x": [3]}}'):
            portada, _, err = pasada(dict(sin_yt, **{f"{web}/videos/listas.json": mala}))
            comprobar('id="videos"' not in portada and "copia de la web publicada" in err, f"copia publicada rota: avisa y sigue ({mala[:20]})")

        # la copia del repositorio: la última de todas
        repo = os.path.join(RAIZ, "datos", "listas-youtube.json")
        portada, reg, _ = pasada(sin_yt, respaldo=repo)
        del_repo = json.loads(leer(RAIZ, "datos/listas-youtube.json"))["listas"]
        largos = [v["id"] for v in del_repo["UULF" + CANAL_A]]
        comprobar(len(largos) >= 3 and re.findall(r'<li class="video">\s*<a href="https://www\.youtube\.com/watch\?v=([^"]+)"', portada) == largos[:6],
                  f"copia del repositorio: con todo caído salen los últimos vídeos ({largos})")
        comprobar("largos | copia del repositorio | " in reg and 'id="shorts"' in portada, "copia del repositorio: también los Shorts, y queda en el registro")
        comprobar(g.limpiar_listas({"listas": del_repo}) == del_repo and all(set(v) == set(g.CAMPOS_VIDEO) for vs in del_repo.values() for v in vs),
                  "copia del repositorio: datos completos y enlaces correctos")
        portada, reg, _ = pasada(publicada, respaldo=repo)
        comprobar("v=largoAAAAA1" in portada and largos[0] not in portada, "orden: antes la web publicada que la copia del repositorio")
        portada, reg, _ = pasada(completas, respaldo=repo)
        comprobar("copia del repositorio" not in reg and largos[0] not in portada, "con YouTube bien, la copia del repositorio ni se mira")

        # sin nada de nada
        portada, _, err = pasada(sin_yt)
        comprobar('id="videos"' not in portada and "no hay ninguna copia" in err, "sin YouTube ni copias: aviso claro")
        comprobar(json.loads(leer(salida, "videos/listas.json")) == {"listas": {}}, "sin YouTube ni copias: listas.json sale vacío, pero sale")


def prueba_decidir():
    print("¿Se publica?")
    d = decidir.decidir
    for evento in ("schedule", "workflow_dispatch"):
        comprobar(d("a", "a", 5, None, evento)[0] is False, f"{evento}: sin cambios no se publica")
        comprobar(d("a", "b", 5, None, evento) == (True, False, "Se publica (huella a)."), f"{evento}: con cambios, sí")
        publica, aviso, frase = d("a", "b", 0, 12, evento)
        comprobar(not publica and aviso and "12" in frase, f"{evento}: sin vídeos y la publicada con ellos, freno y aviso")
        comprobar(d("a", "b", 0, None, evento)[:2] == (False, True), f"{evento}: si no se sabe qué tiene la publicada, freno")
        comprobar(d("a", "b", 0, 0, evento)[:2] == (True, False), f"{evento}: si la publicada tampoco tiene vídeos, se publica")
    comprobar(d("a", "b", 0, 12, "push")[:2] == (True, True), "push: sin vídeos se publica, con aviso")
    comprobar(d("a", "b", 0, 12, "workflow_dispatch", True)[:2] == (True, True), "forzado: sin vídeos se publica, con aviso")
    comprobar(d("a", "a", 5, None, "push")[0] and d("a", "a", 5, None, "workflow_dispatch", True)[0], "push o forzado: aunque no haya cambios")

    def web(respuestas):
        return lambda url, espera=20: respuestas.get(url.split("?")[0], (404, ""))
    listas = '{"listas": {"a": [1, 2], "b": [3]}}'
    v = decidir.videos_publicados
    comprobar(v("https://x", web({"https://x/videos/listas.json": (200, listas)})) == 3, "publicada: cuenta los de listas.json")
    tarjetas = '<li class="video"><li class="short"><li class="otro">'
    comprobar(v("https://x", web({"https://x/": (200, tarjetas)})) == 2, "publicada sin listas.json: cuenta los de la portada")
    comprobar(v("https://x", web({"https://x/": (200, "<main>")})) == 0, "publicada sin vídeos: 0")
    comprobar(v("https://x", web({"https://x/": (0, ""), "https://x/videos/listas.json": (0, "")})) is None, "publicada sin respuesta: no se sabe")

    # de principio a fin, como en el workflow: todo caído y sin copias
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, "videos"))
        for f, texto in (("huella.txt", "nueva\n"), ("videos/listas.json", '{"listas": {}}')):
            with open(os.path.join(t, f), "w", encoding="utf-8") as fh:
                fh.write(texto)
        publicada = web({"https://x/huella.txt": (200, "vieja\n"), "https://x/videos/listas.json": (200, listas)})
        for evento, forzar, esperado in (("schedule", "", "no"), ("workflow_dispatch", "false", "no"), ("workflow_dispatch", "", "no"),
                                         ("workflow_dispatch", "true", "si"), ("push", "", "si")):
            salida = os.path.join(t, "salida")
            open(salida, "w").close()
            reg = io.StringIO()
            with contextlib.redirect_stdout(reg), mock.patch.dict(os.environ, {"GITHUB_OUTPUT": salida}):
                decidir.main(["--nueva", t, "--url", "https://x/", "--evento", evento, "--forzar", forzar], publicada)
            comprobar(leer(t, "salida") == f"publicar={esperado}\nhuella=nueva\n" and reg.getvalue().startswith("::warning::"),
                      f"sin vídeos ni copias, {evento} {forzar}: publicar={esperado}, con aviso")


def prueba_repaso():
    print("Repaso de la web publicada")
    base = "https://x"
    portada = ('<main id="contenido"><a href="#contenido">a</a><a href="pc/">b</a><a href="proyectos/uno/#lista">c</a><a href="https://otra.com/">d</a>'
               '<img src="videos/a.jpg"><button data-copiar="https://x/otro/datos.json"></button><a href="mailto:a@b.c">e</a></main>')

    def web(cambios=None, tarde=None):
        cuenta, tarde = {}, tarde or {}
        paginas = {base + r: (200, "") for r in repasar.RUTAS}
        paginas.update({base + "/": (200, portada), base + "/huella.txt": (200, "nueva\n"), base + "/proyectos/uno/": (200, ""),
                        base + "/videos/a.jpg": (200, ""), base + "/otro/datos.json": (200, "")})
        paginas.update(cambios or {})

        def pedir(url, espera=20):
            url = url.split("?")[0]
            cuenta[url] = cuenta.get(url, 0) + 1
            return (404, "") if cuenta[url] <= tarde.get(url, 0) else paginas.get(url, (404, ""))
        pedir.cuenta = cuenta
        return pedir

    def repaso(pedir, **k):
        dormido, reg = [], io.StringIO()
        with contextlib.redirect_stdout(reg):
            malas = repasar.repasar(base + "/", pedir=pedir, dormir=dormido.append, intentos=3, espera=1, **k)
        return malas, dormido, reg.getvalue()

    pedir = web()
    malas, dormido, reg = repaso(pedir, huella="nueva")
    comprobar(not malas and not dormido and "Ya se ve la web nueva" in reg, f"todo bien: sin problemas ni esperas ({malas})")
    comprobar("3 de 3 enlaces propios" in reg and "https://otra.com/" not in pedir.cuenta, "mira los enlaces propios de la portada, no los de fuera")
    malas, dormido, _ = repaso(web(tarde={base + "/videos/listas.json": 1, base + "/proyectos/uno/": 2}))
    comprobar(not malas and dormido == [1, 1], f"si tarda en aparecer, lo repite ({malas}, {dormido})")
    for falta in ("/pc/", "/videos/listas.json", "/proyectos/uno/", "/otro/datos.json"):
        malas, _, _ = repaso(web({base + falta: (404, "")}))
        comprobar(malas == [f"{base}{falta}: 404"], f"un 404 en {falta}: falla ({malas})")
    malas, _, _ = repaso(web({base + "/": (200, portada + '<a href="#nada">f</a>')}))
    comprobar(malas == ["la portada enlaza #nada, que no existe"], f"un salto a ninguna parte: falla ({malas})")
    malas, _, reg = repaso(web({base + "/huella.txt": (200, "vieja")}), huella="nueva")
    comprobar(not malas and "::warning::" in reg, "si aún se ve la web anterior, avisa")
    comprobar(repaso(web({base + "/": (0, "")}))[0] == [f"{base}/: sin respuesta"], "la portada no contesta: falla")

    # y con la web de verdad, tal como sale del generador
    with tempfile.TemporaryDirectory() as t:
        salida = os.path.join(t, "web")
        generar(salida)
        propias, rotos = repasar.enlaces_propios(leer(salida, "index.html"), "https://cacharrearconjuan.github.io")
        rutas = [u[len("https://cacharrearconjuan.github.io/"):] for u in propias] + [r[1:] for r in repasar.RUTAS]
        faltan = [r for r in rutas if not r.startswith(("mis-payloads-ps5/", "y2jb-pkg/"))  # son de sus propios repositorios
                  and not os.path.isfile(os.path.join(salida, r.split("?")[0], "index.html" if not r or r.endswith("/") else ""). rstrip("/"))]
        comprobar(not faltan and not rotos and len(propias) > 15, f"la web generada pasa su propio repaso ({faltan} {rotos})")


def prueba_error():
    print("GitHub falla")
    with tempfile.TemporaryDirectory() as t:
        salida = os.path.join(t, "web")
        os.makedirs(salida)
        with open(os.path.join(salida, "testigo"), "w") as f:
            f.write("x")
        codigo, err = generar(salida, datos="error")
        comprobar(codigo == 1 and "403" in err, "error de la API: sale con código 1")
        comprobar(os.path.exists(os.path.join(salida, "testigo")), "error de la API: no borra la web anterior")


# ------------------------------------------------------------ ¿Qué le va a mi PC?

OPENDB = os.path.join(DATOS, "opendb")


def prueba_pc_web():
    print("¿Qué le va a mi PC? en la web")
    with tempfile.TemporaryDirectory() as t:
        salida = os.path.join(t, "web")
        codigo, err = generar(salida)
        comprobar(codigo == 0, f"genera con la herramienta ({err.strip()[:200]})")
        if codigo:
            return
        portada = leer(salida, "index.html")
        cab = portada.split("</header>", 1)[0]
        comprobar('<div class="cabecera-izquierda">' in cab and cab.index('class="marca"') < cab.index('class="enlace-pc"') < cab.index("<nav"),
                  "portada: el enlace va arriba a la izquierda, junto al nombre")
        comprobar('<a class="enlace-pc" href="pc/">' in portada, "portada: enlace relativo a pc/")
        comprobar('<a class="enlace-pc" href="../../pc/">' in leer(salida, "proyectos/lanzador-scrcpy/index.html"), "proyecto: enlace a ../../pc/")
        comprobar('href="https://cacharrearconjuan.github.io/pc/"' in leer(salida, "404.html"), "404: enlace absoluto a la herramienta")
        comprobar('id="proyectos"' in portada and 'href="proyectos/lanzador-scrcpy/"' in portada, "la portada sigue en su sitio")
        pc = leer(salida, "pc/index.html")
        comprobar("<title>¿Qué le va a mi PC? | Cacharrear con Juan</title>" in pc, "pc: título")
        comprobar('<link rel="canonical" href="https://cacharrearconjuan.github.io/pc/">' in pc, "pc: dirección canónica")
        comprobar('<a class="enlace-pc" href="../pc/" aria-current="page">' in pc, "pc: el enlace marcado como página actual")
        comprobar('id="pc-app"' in pc and pc.index('src="logica.js"') < pc.index('src="app.js"'), "pc: contenedor y scripts en orden")
        comprobar("BuildCores OpenDB" in pc and "CC BY-NC-SA 4.0" in pc, "pc: créditos y licencia sin necesidad de JavaScript")
        for f in g.ARCHIVOS_PC:
            comprobar(os.path.exists(os.path.join(salida, "pc", f)), f"pc: copia {f}")
        for f in g.DATOS_PC:
            ruta = os.path.join(salida, "pc", "datos", f)
            try:
                with open(ruta, encoding="utf-8") as fh:
                    datos = json.load(fh)
                bien = "campos" in datos and len(datos["datos"]) > 10 if f != "meta.json" else datos.get("licencia") == "CC BY-NC-SA 4.0"
            except (OSError, ValueError):
                bien = False
            comprobar(bien, f"pc: datos {f}")
        comprobar("https://cacharrearconjuan.github.io/pc/" in leer(salida, "sitemap.xml"), "sitemap: /pc/")
        comprobar("<script src" not in leer(salida, "descargas/index.html"), "descargas: sigue sin scripts")
        # los datos son CC BY-NC-SA: en /pc/ no puede haber nada comercial
        codigo_pc = "".join(leer(salida, f"pc/{f}") for f in ("app.js", "logica.js"))
        for prohibido in ("ofertas", "afiliado", "sponsored", "tag="):
            comprobar(prohibido not in pc.lower(), f"pc: la página, sin «{prohibido}»")
        for prohibido in ("ofertas.js", "/ofertas/", "sponsored", "tag=", "cacharrear0b"):
            comprobar(prohibido not in codigo_pc.lower(), f"pc: su código, sin «{prohibido}»")
        comprobar(re.findall(r'<script src="([^"]+)"', pc) == ["logica.js", "app.js"], "pc: solo sus dos scripts")
        # sin las piezas, error claro y no se borra la web anterior
        huella = leer(salida, "huella.txt")
        codigo, err = generar(salida, pc_datos=os.path.join(t, "no-existe"))
        comprobar(codigo == 1 and "datos del PC" in err, "sin piezas del PC: error claro")
        comprobar(leer(salida, "huella.txt") == huella, "sin piezas del PC: la web anterior se queda")
        roto = os.path.join(t, "roto")
        shutil.copytree(os.path.join(RAIZ, "datos-pc"), roto)
        with open(os.path.join(roto, "cpu.json"), "w", encoding="utf-8") as f:
            f.write("{roto")
        codigo, err = generar(salida, pc_datos=roto)
        comprobar(codigo == 1 and "no es un JSON" in err, "piezas rotas: error claro")


def leer_tabla(ruta):
    with open(ruta, encoding="utf-8") as f:
        d = json.load(f)
    return {r[0]: dict(zip(d["campos"], r)) for r in d["datos"]}


def prueba_datos_pc():
    print("Piezas desde BuildCores (datos_pc.py)")
    with tempfile.TemporaryDirectory() as t:
        salida = os.path.join(t, "datos")
        reglas = os.path.join(RAIZ, "pc", "reglas.json")
        with contextlib.redirect_stdout(io.StringIO()):
            codigo = dpc.main(["--opendb", OPENDB, "--salida", salida, "--reglas", reglas, "--correcciones", ""])
        comprobar(codigo == 0, "convierte la copia de prueba")
        cpus = leer_tabla(os.path.join(salida, "cpu.json"))
        comprobar(set(cpus) == {"ryzen-5-7500f", "core-i5-12400f", "core-i5-12400", "ryzen-5-5600g", "ryzen-7-5700",
                                "core-ultra-7-270k-plus", "celeron-g3930", "ryzen-5-3600", "core-i9-14900k", "core-ultra-5-999x"},
                  f"cpu: los que tocan, sin Xeon, EPYC ni AM3+ ({sorted(cpus)})")
        c = cpus.get("ryzen-5-7500f", {})
        comprobar(c.get("nombre") == "AMD Ryzen 5 7500F" and c.get("familia") == "raphael" and c.get("igpu") is False,
                  "cpu: 7500F limpio («™» y OEM fuera), sin gráfica aunque la ficha diga «0»")
        comprobar(cpus.get("ryzen-5-3600", {}).get("nombre") == "AMD Ryzen 5 3600", "cpu: «3600 OEM/Tray» se queda en 3600")
        comprobar(cpus.get("core-i5-12400f", {}).get("igpu") is False and cpus.get("core-i5-12400", {}).get("igpu_modelo") == "Intel UHD Graphics 730",
                  "cpu: la F sin gráfica; «UHD 730» arreglado")
        comprobar(cpus.get("ryzen-5-5600g", {}).get("familia") == "cezanne" and cpus.get("ryzen-7-5700", {}).get("familia") == "cezanne"
                  and cpus["ryzen-7-5700"]["igpu"] is False, "cpu: 5600G y 5700 son Cezanne; el 5700, sin gráfica")
        comprobar(cpus.get("core-ultra-7-270k-plus", {}).get("familia") == "arrow_r", "cpu: los Plus son Arrow Lake Refresh")
        comprobar(cpus.get("celeron-g3930", {}).get("familia") == "kaby", "cpu: Celeron G3930 es Kaby Lake")
        comprobar(cpus.get("core-i9-14900k", {}).get("zocalo") == "LGA 1700", "cpu: zócalo mal en la ficha, manda la familia")
        nuevo = cpus.get("core-ultra-5-999x", {})
        comprobar(nuevo.get("zocalo") == "LGA 1954" and nuevo.get("familia") is None, "cpu: zócalo nuevo entra solo, sin familia")

        placas = {p["nombre"]: p for p in leer_tabla(os.path.join(salida, "placas.json")).values()}
        comprobar(set(placas) == {"MSI MAG B550 TOMAHAWK", "MSI Z270 MORTAR DDR4 Micro ATX", "Gigabyte B450 AORUS ELITE",
                                  "ASRock B365M Pro4 DDR4", "ASUS PRIME Z990-P", "ASUS TUF GAMING X570-PLUS"},
                  f"placas: sin servidor ni AM3+, con el fabricante delante ({sorted(placas)})")
        b550 = placas.get("MSI MAG B550 TOMAHAWK", {})
        comprobar(b550.get("m2") == [["2242,2260,2280,22110", 4, 4, "p"], ["2242,2260,2280", 3, 4, "ps"]],
                  f"placas: huecos M.2 leídos, «2242-2280» incluye 2260 y sin el de Wi-Fi ({b550.get('m2')})")
        comprobar(b550.get("revisada") == "2026-04-27" and b550.get("flashback") is True and b550.get("video") == ["HDMI", "DisplayPort"],
                  "placas: revisada, Flashback y salidas de vídeo")
        comprobar(placas.get("MSI Z270 MORTAR DDR4 Micro ATX", {}).get("m2_nota") == "plantilla", "placas: M.2 de plantilla fuera")
        comprobar(placas.get("Gigabyte B450 AORUS ELITE", {}).get("m2_nota") == "imposible", "placas: PCIe 4.0 en una B450, fuera")
        b365 = placas.get("ASRock B365M Pro4 DDR4", {})
        comprobar(b365.get("zocalo") == "LGA 1151" and b365.get("ram") == "DDR4" and b365.get("m2_nota") == "sin_datos",
                  "placas: 1151v2 es 1151 y el DDR4 del nombre manda")
        comprobar(placas.get("ASUS TUF GAMING X570-PLUS", {}).get("chipset") == "X570"
                  and placas["ASUS TUF GAMING X570-PLUS"]["m2"][1][3] == "s", "placas: «570X» es X570; hueco solo SATA")
        comprobar(placas.get("ASUS PRIME Z990-P", {}).get("zocalo") == "LGA 1954", "placas: zócalo nuevo entra solo")

        ram = {r["nombre"]: r for r in leer_tabla(os.path.join(salida, "ram.json")).values()}
        comprobar(len(ram) == 3, f"ram: sin SO-DIMM, DDR3 ni ECC ({sorted(ram)})")
        z5 = ram.get("G.Skill Trident Z5 Neo DDR5-6000 CL30 32GB (2x16GB)", {})
        comprobar(z5.get("tipo") == "DDR5" and z5.get("velocidad") == 6000 and z5.get("cl") == 30 and z5.get("modulos") == 2
                  and z5.get("gb") == 16 and z5.get("perfil") == "XMP+EXPO", "ram: kit DDR5 bien leído")
        ssd = {x["nombre"]: x for x in leer_tabla(os.path.join(salida, "ssd.json")).values()}
        comprobar(len(ssd) == 4 and not any("2.5" in n for n in ssd), "ssd: solo M.2")
        comprobar(ssd.get("Crucial MX500 1TB M.2-2280 SATA", {}).get("protocolo") == "sata"
                  and ssd.get("Crucial T705 2TB M.2-2280 PCIe 5.0 X4 NVME", {}).get("gen") == 5
                  and ssd.get("WD Black SN770M 1TB M.2-2230 PCIe 4.0 X4 NVME", {}).get("largo") == "2230", "ssd: SATA, PCIe 5.0 y 2230")
        with open(os.path.join(salida, "meta.json"), encoding="utf-8") as f:
            meta = json.load(f)
        comprobar(meta["licencia"] == "CC BY-NC-SA 4.0" and meta["piezas"] == {"cpu": 10, "placas": 6, "ram": 3, "ssd": 4, "graficas": 3,
                                                                                "fuentes": 2, "cajas": 2, "disipadores": 3},
                  f"meta: licencia y cuentas ({meta['piezas']})")

        # gráficas: la ficha más completa de cada nombre, sin medidas imposibles ni «conectores a cero»
        gpus = {x["nombre"]: x for x in leer_tabla(os.path.join(salida, "graficas.json")).values()}
        comprobar(set(gpus) == {"Asus DUAL GeForce RTX 4060 8GB", "Gigabyte AORUS MASTER GeForce RTX 4090 24GB GDDR6X",
                                "Sapphire PULSE Radeon RX 6500 XT 4GB"}, f"gráficas: sin la que no tiene chip ({sorted(gpus)})")
        g4060 = gpus.get("Asus DUAL GeForce RTX 4060 8GB", {})
        comprobar(g4060.get("largo") == 227 and g4060.get("ranuras") == 2.5 and g4060.get("conectores") == [0, 1, 0]
                  and g4060.get("amazon") == "B0C7W1HNNX" and g4060.get("pcie") is None,
                  f"gráficas: de dos fichas iguales, la completa (con el código de Amazon de la otra) ({g4060})")
        g4090 = gpus.get("Gigabyte AORUS MASTER GeForce RTX 4090 24GB GDDR6X", {})
        comprobar(g4090.get("conectores") == [0, 0, 1] and g4090.get("pcie") == [4, 16] and g4090.get("chip") == "GeForce RTX 4090",
                  "gráficas: 16 pines e interfaz con versión y carriles")
        g6500 = gpus.get("Sapphire PULSE Radeon RX 6500 XT 4GB", {})
        comprobar(g6500.get("conectores") is None and g6500.get("largo") is None and g6500.get("pcie") == [4, 4],
                  "gráficas: conectores a cero y largo 0, sin dato")
        fuentes = {x["nombre"]: x for x in leer_tabla(os.path.join(salida, "fuentes.json")).values()}
        comprobar(set(fuentes) == {"Corsair RM750e 750W 80+ Gold Fully Modular ATX", "Montech APX 750W Non-Modular"},
                  f"fuentes: sin la de 0 W ({sorted(fuentes)})")
        rm = fuentes.get("Corsair RM750e 750W 80+ Gold Fully Modular ATX", {})
        comprobar(rm.get("vatios") == 750 and rm.get("pcie") == [3, 1] and rm.get("formato") == "ATX" and rm.get("modular") == "total"
                  and rm.get("eficiencia") == "80+ Gold" and rm.get("amazon") == "B0CGXRYNDK", f"fuentes: bien leída ({rm})")
        apx = fuentes.get("Montech APX 750W Non-Modular", {})
        comprobar(apx.get("pcie") is None and apx.get("formato") is None and apx.get("largo") is None and apx.get("eficiencia") is None,
                  "fuentes: conectores a cero, formato «Mini-ITX» y largo 0, sin dato")
        cajas = {x["nombre"]: x for x in leer_tabla(os.path.join(salida, "cajas.json")).values()}
        comprobar(set(cajas) == {"Lian Li LANCOOL 216 ATX Mid Tower Black", "Genérica Caja Micro con fuente"}, f"cajas: sin la que no tiene formatos ({sorted(cajas)})")
        lc = cajas.get("Lian Li LANCOOL 216 ATX Mid Tower Black", {})
        comprobar(lc.get("placas") == ["Mini-ITX", "Micro ATX", "ATX", "EATX"] and lc.get("psu") == ["ATX"] and lc.get("gpu_max") == 392
                  and lc.get("disipador_max") == 180 and lc.get("psu_max") is None and lc.get("ranuras") == 7 and lc.get("incluida") is None,
                  f"cajas: bien leída, largo de fuente 0 sin dato ({lc})")
        mc = cajas.get("Genérica Caja Micro con fuente", {})
        comprobar(mc.get("incluida") == 500 and mc.get("gpu_max") is None and mc.get("ranuras") is None and mc.get("psu") is None,
                  "cajas: con fuente de 500 W; 0 mm y 0 ranuras, sin dato")
        dis = {x["nombre"]: x for x in leer_tabla(os.path.join(salida, "disipadores.json")).values()}
        comprobar(set(dis) == {"Thermalright Peerless Assassin 120 SE 66.17 CFM CPU Cooler", "ARCTIC Liquid Freezer III 360 A-RGB 48.82 CFM Water 360mm Black",
                               "Otro Disipador 1151v2"}, f"disipadores: sin el que solo vale para zócalos viejos ({sorted(dis)})")
        pa = dis.get("Thermalright Peerless Assassin 120 SE 66.17 CFM CPU Cooler", {})
        comprobar(pa.get("zocalos") == ["AM5", "AM4", "LGA 1851", "LGA 1700", "LGA 1200", "LGA 1151", "LGA 115x"] and pa.get("alto") == 155
                  and pa.get("liquida") == 0 and pa.get("radiador") is None, f"disipadores: zócalos en orden y 1150 como 115x ({pa})")
        lf = dis.get("ARCTIC Liquid Freezer III 360 A-RGB 48.82 CFM Water 360mm Black", {})
        comprobar(lf.get("liquida") == 1 and lf.get("radiador") == 360 and lf.get("alto") is None, "disipadores: líquida, con radiador y sin altura")
        comprobar(dis.get("Otro Disipador 1151v2", {}).get("zocalos") == ["LGA 1151"] and dis["Otro Disipador 1151v2"]["alto"] is None,
                  "disipadores: 1151v2 es 1151; altura 0, sin dato")
        comprobar(all(p.get("x16") is None for p in placas.values()), "placas: sin ranuras en la ficha, x16 sin dato")
        with open(os.path.join(OPENDB, "open-db", "Motherboard", "p1.json"), encoding="utf-8") as f:
            base_x16 = json.load(f)
        reglas_plat = dpc.leer_reglas(reglas)
        con = dict(base_x16, pcie_slots=[{"gen": "4.0", "lanes": 16, "quantity": 1}, {"gen": "3.0", "lanes": 1, "quantity": 2}])
        sin = dict(base_x16, pcie_slots=[{"gen": "3.0", "lanes": 1, "quantity": 2}])
        comprobar(dpc.preparar_placas([con], reglas_plat, dpc.Avisos())[0]["x16"] == 1
                  and dpc.preparar_placas([sin], reglas_plat, dpc.Avisos())[0]["x16"] == 0, "placas: con ranura x16 (1) y sin ella (0)")

        # salidas de vídeo: las que hay, ninguna (solo si BuildCores lo confirma) o no se sabe
        comprobar(dpc.salidas_video({"back_panel_ports": ["1x HDMI port", "1x Display port", "2x USB 2.0"]}) == ["HDMI", "DisplayPort"],
                  "vídeo: salidas leídas de los puertos")
        lista_sin_video = ["2 x USB 10Gbps ports", "2 x USB 5Gbps ports", "4 x USB 2.0 ports", "1 x Wi-Fi Module",
                           "1 x Realtek 2.5Gb Ethernet port", "3 x Audio jacks"]
        comprobar(dpc.salidas_video({"back_panel_ports": lista_sin_video}) is None,
                  "vídeo: si la lista no trae ninguna, no se sabe (la B650M-AYW WIFI sí tiene HDMI)")
        comprobar(dpc.salidas_video({"display_outputs": [{"connector": "usb_c", "video_signal": "displayport", "graphics_route": "discrete"}],
                                     "back_panel_ports": ["2 x Thunderbolt 4 USB Type-C port(s)"]}) == [],
                  "vídeo: el USB-C que saca la imagen de la tarjeta no vale para la integrada")
        comprobar(dpc.salidas_video({"display_outputs": [{"connector": "hdmi", "graphics_route": "integrated"},
                                                         {"connector": "usb_c", "video_signal": "displayport", "graphics_route": "integrated"}]})
                  == ["HDMI", "USB-C"], "vídeo: mandan las salidas confirmadas")
        # Amazon.es: solo el código que BuildCores da por comprobado
        anuncios = {"identifiers": {"retailer_listings": [
            {"source": "amazon", "channel": "us", "source_product_id": "B000000US1", "verified": True},
            {"source": "amazon", "channel": "es", "source_product_id": "B09VCHR1VH", "verified": True}]}}
        comprobar(dpc.asin_es(anuncios) == "B09VCHR1VH", "amazon: el código de España")
        anuncios["identifiers"]["retailer_listings"][1]["verified"] = False
        comprobar(dpc.asin_es(anuncios) == "", "amazon: sin comprobar, nada")
        comprobar(dpc.asin_es({}) == "", "amazon: sin anuncios, nada")

        # listas de M.2 repetidas: con cuatro o más, son la mitad; con dos iguales, se quedan
        with open(os.path.join(OPENDB, "open-db", "Motherboard", "p1.json"), encoding="utf-8") as f:
            base = json.load(f)
        a = {"size": "2280", "key": "M", "interface": "PCIe 4.0 x4"}
        b = {"size": "22110", "key": "M", "interface": "PCIe 3.0 x4"}
        repetida = dict(base, opendb_id="r1", metadata=dict(base["metadata"], name="Prueba Repetida"), m2_slots=[a, b, a, b])
        doble = dict(base, opendb_id="r2", metadata=dict(base["metadata"], name="Prueba Doble"), m2_slots=[a, a])
        av = dpc.Avisos()
        hechas = {x["nombre"]: x for x in dpc.preparar_placas([repetida, doble], json.load(open(reglas, encoding="utf-8"))["plataformas"], av)}
        rep = next((x for n, x in hechas.items() if n.endswith("Repetida")), {})
        dob = next((x for n, x in hechas.items() if n.endswith("Doble")), {})
        comprobar(len(rep.get("m2") or []) == 2 and len(dob.get("m2") or []) == 2, f"M.2 repetidos: 4 → 2, y 2 iguales se quedan ({rep.get('m2')}, {dob.get('m2')})")

        # placas revisadas a mano: mandan sobre BuildCores, y avisa si una ya no está
        corr = os.path.join(t, "correcciones.json")
        with open(corr, "w", encoding="utf-8") as f:
            json.dump({"placas": [
                {"nombre": "MSI MAG B550 TOMAHAWK", "fuente": "https://www.msi.com/x", "m2": [["2280", 4, 4, "ps"]],
                 "video": [], "flashback": True, "notas_m2": ["Nota de prueba."], "notas_grafica": ["Ranura de prueba."]},
                {"nombre": "Placa que ya no existe", "fuente": "https://example.com", "flashback": True}],
                "graficas": [{"nombre": "Sapphire PULSE Radeon RX 6500 XT 4GB", "fuente": "https://www.sapphiretech.com/x",
                              "largo": 194, "conectores": [1, 0, 0]}],
                "fuentes": [{"nombre": "Montech APX 750W Non-Modular", "fuente": "https://www.montech.com/x", "pcie": [4, 0], "formato": "ATX"}],
                "cajas": [{"nombre": "Lian Li LANCOOL 216 ATX Mid Tower Black", "fuente": "https://lian-li.com/x", "disipador_max": 180, "psu_max": 220}],
                "disipadores": [{"nombre": "Otro Disipador 1151v2", "fuente": "https://example.com/d", "alto": 150}]}, f)
        salida2 = os.path.join(t, "datos2")
        with contextlib.redirect_stdout(io.StringIO()):
            dpc.main(["--opendb", OPENDB, "--salida", salida2, "--reglas", reglas, "--correcciones", corr])
        placas2 = {p["nombre"]: p for p in leer_tabla(os.path.join(salida2, "placas.json")).values()}
        b5 = placas2.get("MSI MAG B550 TOMAHAWK", {})
        comprobar(b5.get("m2") == [["2280", 4, 4, "ps"]] and b5.get("video") == [] and b5.get("notas_m2") == ["Nota de prueba."]
                  and b5.get("fuente") == "https://www.msi.com/x" and b5.get("m2_nota") == "", "correcciones: mandan sobre la ficha")
        with open(os.path.join(salida2, "meta.json"), encoding="utf-8") as f:
            avisos2 = json.load(f)["avisos"]
        comprobar(avisos2.get("placa: corregida a mano") == 1
                  and any("ya no está" in k for k in avisos2), f"correcciones: cuenta las hechas y avisa de las que no casan ({avisos2})")
        comprobar(b5.get("notas_grafica") == ["Ranura de prueba."], "correcciones: notas de la ranura de la gráfica")
        g2 = {x["nombre"]: x for x in leer_tabla(os.path.join(salida2, "graficas.json")).values()}.get("Sapphire PULSE Radeon RX 6500 XT 4GB", {})
        f2 = {x["nombre"]: x for x in leer_tabla(os.path.join(salida2, "fuentes.json")).values()}.get("Montech APX 750W Non-Modular", {})
        k2 = {x["nombre"]: x for x in leer_tabla(os.path.join(salida2, "cajas.json")).values()}.get("Lian Li LANCOOL 216 ATX Mid Tower Black", {})
        d2 = {x["nombre"]: x for x in leer_tabla(os.path.join(salida2, "disipadores.json")).values()}.get("Otro Disipador 1151v2", {})
        comprobar(g2.get("largo") == 194 and g2.get("conectores") == [1, 0, 0] and g2.get("fuente") == "https://www.sapphiretech.com/x"
                  and f2.get("pcie") == [4, 0] and f2.get("formato") == "ATX" and k2.get("disipador_max") == 180 and k2.get("psu_max") == 220
                  and d2.get("alto") == 150 and d2.get("fuente") == "https://example.com/d",
                  "correcciones: también gráficas, fuentes, cajas y disipadores")
        comprobar(all(avisos2.get(k) == 1 for k in ("gráfica: corregida a mano", "fuente: corregida a mano", "caja: corregida a mano",
                                                     "disipador: corregido a mano")),
                  "correcciones: cuenta las de cada tipo")
        comprobar(b5.get("corregidos") == ["m2", "video", "flashback", "notas_m2", "notas_grafica"] and g2.get("corregidos") == ["largo", "conectores"]
                  and d2.get("corregidos") == ["alto"], "correcciones: guarda qué datos se corrigieron")
        otra = next((p for n, p in placas2.items() if n != "MSI MAG B550 TOMAHAWK"), {})
        comprobar("corregidos" in otra and otra["corregidos"] is None, "correcciones: las demás piezas, sin datos corregidos")

        # una corrección con un valor imposible (o sin fuente) para la conversión: no se cuela en los datos
        def falla_con(correccion, que):
            ruta = os.path.join(t, "correcciones-malas.json")
            with open(ruta, "w", encoding="utf-8") as f:
                json.dump(correccion, f)
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    dpc.main(["--opendb", OPENDB, "--salida", os.path.join(t, "datos-malos"), "--reglas", reglas, "--correcciones", ruta])
            except SystemExit as e:
                return que in str(e)
            return False
        comprobar(falla_con({"cajas": [{"nombre": "Lian Li LANCOOL 216 ATX Mid Tower Black", "fuente": "https://x", "placas": ["Micro-ATX"]}]}, "imposible"),
                  "correcciones: un formato con errata para")
        comprobar(falla_con({"disipadores": [{"nombre": "Otro Disipador 1151v2", "fuente": "https://x", "zocalos": ["AM3"]}]}, "imposible"),
                  "correcciones: un zócalo que no existe para")
        comprobar(falla_con({"graficas": [{"nombre": "x", "fuente": "https://x", "pcie": [4, 6]}]}, "imposible"),
                  "correcciones: una interfaz imposible para")
        comprobar(falla_con({"fuentes": [{"nombre": "x", "pcie": [2, 0]}]}, "fuente"), "correcciones: sin fuente, para")
        comprobar(falla_con({"fuentes": [{"nombre": "x", "fuente": "https://x", "colores": 3}]}, "no se puede corregir"),
                  "correcciones: un campo que no se corrige para")

        # un disipador que, corregido, no vale para ningún zócalo de la herramienta, fuera
        corr3 = os.path.join(t, "correcciones3.json")
        with open(corr3, "w", encoding="utf-8") as f:
            json.dump({"disipadores": [{"nombre": "Otro Disipador 1151v2", "fuente": "https://example.com/d", "zocalos": []}]}, f)
        salida3 = os.path.join(t, "datos3")
        with contextlib.redirect_stdout(io.StringIO()):
            dpc.main(["--opendb", OPENDB, "--salida", salida3, "--reglas", reglas, "--correcciones", corr3])
        dis3 = {x["nombre"] for x in leer_tabla(os.path.join(salida3, "disipadores.json")).values()}
        comprobar("Otro Disipador 1151v2" not in dis3 and dis3, "correcciones: disipador sin zócalos, fuera")

        # medidas con decimales: las de las piezas hacia arriba, los máximos de las cajas hacia abajo
        comprobar(dpc.medida(220.5, 60, 450, "arriba") == 221 and dpc.medida("357.6", 60, 450, "arriba") == 358
                  and dpc.medida(455.7, 100, 600, "abajo") == 455 and dpc.medida(180.5, 20, 250, "abajo") == 180
                  and dpc.medida(180, 20, 250, "abajo") == 180 and dpc.medida(0, 20, 250, "abajo") is None
                  and dpc.medida(9999, 20, 250, "arriba") is None, "medidas con decimales: redondeo prudente")
        comprobar(dpc.redondo(114.5) == 115 and dpc.redondo("220") == 220 and dpc.redondo(None) is None, "vatios: redondeo")
        av = dpc.Avisos()
        base_g = {"chipset": "GeForce RTX 4060", "metadata": {"name": "Prueba", "manufacturer": "Prueba"}}
        gs = {x["nombre"]: x for x in dpc.preparar_graficas([
            dict(base_g, opendb_id="g1", metadata={"name": "Uno", "manufacturer": "Prueba"}, length=220.5,
                 power_connectors={"pcie_12VHPWR": 1, "pcie_12V_2x6": 1}),
            dict(base_g, opendb_id="g2", metadata={"name": "Dos", "manufacturer": "Prueba"}, power_connectors={"pcie_8_pin": 1, "pcie_12VHPWR": 1}),
            dict(base_g, opendb_id="g3", metadata={"name": "Tres", "manufacturer": "Prueba"}, power_connectors={"pcie_6_pin": 2, "pcie_8_pin": 2}),
            dict(base_g, opendb_id="g4", metadata={"name": "Cuatro", "manufacturer": "Prueba"}, power_connectors={"pcie_8_pin": 4}),
        ], av)}
        comprobar(gs["Prueba Uno"]["conectores"] == [0, 0, 1] and gs["Prueba Uno"]["largo"] == 221,
                  "gráfica: el de 16 pines con sus dos nombres cuenta una vez, y el largo con decimales se queda")
        comprobar(gs["Prueba Dos"]["conectores"] is None and gs["Prueba Tres"]["conectores"] is None and gs["Prueba Cuatro"]["conectores"] == [0, 4, 0]
                  and av.cuenta.get("gráfica: conectores imposibles, sin dato") == 2, "gráfica: conectores imposibles, sin dato (las de 4 de 8 existen)")
        av = dpc.Avisos()
        fs = {x["nombre"]: x for x in dpc.preparar_fuentes([
            {"opendb_id": f"f{i}", "wattage": w, "metadata": {"name": f"F{i}", "manufacturer": "Prueba"},
             "connectors": {"pcie_6_plus_2_pin": a, "pcie_12vhpwr": b}}
            for i, (w, a, b) in enumerate([(750, 0, 4), (750, 1, 0), (650, 1, 0), (1000, 1, 1), (1000, 4, 1), (1600, 6, 3), (1000, 6, 3)])], av)}
        pc = [fs[f"Prueba F{i}"]["pcie"] for i in range(7)]
        comprobar(pc == [None, None, [1, 0], None, [4, 1], [6, 3], None] and av.cuenta.get("fuente: conectores PCIe imposibles, sin dato") == 4,
                  f"fuente: conectores imposibles, sin dato ({pc})")

        av = dpc.Avisos()
        raros = {x["nombre"]: x for x in dpc.preparar_ssd([
            {"opendb_id": "a", "form_factor": "M.2-2280", "interface": "M.2 PCIe 4.0 x8", "capacity": 1000,
             "metadata": {"name": "Raro 1TB SSD", "manufacturer": "Raro"}},
            {"opendb_id": "b", "form_factor": "M.2-2280", "interface": "M.2 PCIe 4.0 x4", "capacity": 1000,
             "metadata": {"name": "Samsung 990 Pro w/Heatsink 1TB", "manufacturer": "Samsung"}}], av)}
        comprobar(raros.get("Raro 1TB SSD", {}).get("gen") == 0 and raros["Raro 1TB SSD"]["carriles"] == 0,
                  "ssd: x8 es imposible en M.2, así que velocidad sin dato")
        comprobar(raros.get("Samsung 990 Pro w/Heatsink 1TB", {}).get("disipador") == 1 and raros["Raro 1TB SSD"]["disipador"] == 0,
                  "ssd: el disipador sale del nombre")

        # misma entrada, mismos archivos
        antes = {f: open(os.path.join(salida, f), "rb").read() for f in os.listdir(salida)}
        with contextlib.redirect_stdout(io.StringIO()):
            dpc.main(["--opendb", OPENDB, "--salida", salida, "--reglas", reglas, "--correcciones", ""])
        comprobar(antes == {f: open(os.path.join(salida, f), "rb").read() for f in os.listdir(salida)}, "misma entrada, mismos datos")

        # si de repente salen muchas menos piezas, no se toca nada
        anterior = os.path.join(t, "anterior")
        os.makedirs(anterior)
        with open(os.path.join(anterior, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"piezas": {"cpu": 100, "placas": 6, "ram": 3, "ssd": 4}}, f)
        otra = os.path.join(t, "otra")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                dpc.main(["--opendb", OPENDB, "--salida", otra, "--reglas", reglas, "--anterior", anterior])
            paro = False
        except SystemExit as e:
            paro = "antes había 100" in str(e)
        comprobar(paro and not os.path.exists(otra), "caída de piezas: para y no escribe nada")
        try:
            dpc.main(["--opendb", os.path.join(t, "nada"), "--salida", otra])
            paro = False
        except SystemExit as e:
            paro = "No encuentro" in str(e)
        comprobar(paro, "sin copia de BuildCores: error claro")

    # las piezas del repositorio son las que saldrían de esta versión del conversor (formato al día)
    with open(os.path.join(RAIZ, "datos-pc", "placas.json"), encoding="utf-8") as f:
        campos = json.load(f)["campos"]
    comprobar(campos == dpc.CAMPOS["placas"], "datos-pc/: mismo formato que el conversor")
    with open(os.path.join(RAIZ, "datos-pc", "ssd.json"), encoding="utf-8") as f:
        comprobar(json.load(f)["campos"] == dpc.CAMPOS["ssd"], "datos-pc/: SSD con el formato del conversor")


def prueba_logica_pc():
    print("Lógica del PC (Node)")
    node = shutil.which("node")
    if not node:
        print("  (sin Node: no se prueba la lógica de la página)")
        return
    r = subprocess.run([node, os.path.join(RAIZ, "tests", "probar_pc.js")], capture_output=True, text=True, timeout=120)
    resumen = (r.stdout.strip().splitlines() or [""])[-1]
    fallas = [l for l in r.stdout.splitlines() if "FALLA" in l]
    for l in fallas:
        print(l)
    comprobar(r.returncode == 0, f"lógica del PC: {resumen} {r.stderr.strip()[:300]}")


def prueba_seguridad_generar():
    print("Seguridad de generar.py")
    # url_segura
    comprobar(g.url_segura("https://example.com/a") == "https://example.com/a", "url_segura: https")
    comprobar(g.url_segura(" http://example.com/b ") == "http://example.com/b", "url_segura: http recortado")
    comprobar(g.url_segura("HTTPS://example.com/c") == "HTTPS://example.com/c", "url_segura: esquema mayúsculas")
    for mala in ("javascript:alert(1)", "data:text/html,x", "file:///etc/passwd", "ftp://example.com", "/relativo", "", None):
        comprobar(g.url_segura(mala) is None, f"url_segura: rechaza {mala!r}")

    # leer_catalogo: descarta url no segura y anula source no seguro
    class ApiCat:
        def url(self, _u):
            return json.dumps({"name": "Cat", "payloads": [
                {"name": "Bueno", "url": "https://example.com/a.elf", "source": "https://github.com/u/r"},
                {"name": "FuenteMala", "url": "http://example.com/b.elf", "source": "javascript:alert(1)"},
                {"name": "UrlMala", "url": "javascript:alert(1)", "source": "https://github.com/u/r"},
                {"name": "FileMala", "url": "file:///etc/passwd"},
            ]}).encode("utf-8")

    cat = g.leer_catalogo(ApiCat(), "https://example.com/payloads.json")
    comprobar([p["name"] for p in cat["payloads"]] == ["Bueno", "FuenteMala"],
              f"leer_catalogo: descarta urls no seguras ({[p['name'] for p in cat['payloads']]})")
    comprobar(cat["payloads"][0]["source"] == "https://github.com/u/r" and cat["payloads"][1]["source"] is None,
              "leer_catalogo: source inseguro queda en None")

    # tabla_catalogo: catalogo_url no segura
    p_base = {
        "slug": "x", "titulo": "X", "resumen": "", "url_repo": "https://github.com/u/x", "rama": "main",
        "release": None, "extra_descargas": [], "video": None, "catalogo": None,
        "catalogo_url": "javascript:alert(1)", "html_nota": "", "html_readme": "",
    }
    comprobar(g.tabla_catalogo(p_base) == "", "tabla_catalogo: sin catálogo y url insegura no pinta enlace")
    p_cat = dict(p_base, catalogo={"payloads": [{"name": "Uno", "url": "javascript:x", "source": "data:x"}]})
    tc = g.tabla_catalogo(p_cat)
    comprobar("javascript:" not in tc and "data:" not in tc and "Manage Sources" not in tc,
              "tabla_catalogo: filtra catalogo_url, url y source no seguros")

    # caja_descarga, pagina_descargas y pagina_guia: extra_descargas y video
    sitio_prueba = {"titulo": "Sitio", "url": "https://example.com", "usuario": "u", "canales": []}
    p_malos = dict(p_base, extra_descargas=[("Malo", "javascript:alert(1)"), ("Bueno", "https://example.com/ok.zip")],
                   video="javascript:alert(2)")
    cd = g.caja_descarga(p_malos)
    comprobar("javascript:" not in cd and "https://example.com/ok.zip" in cd and "Ver el vídeo" not in cd,
              "caja_descarga: omite extra_descargas y video no seguros")
    p_solo_malo = dict(p_base, extra_descargas=[("Malo", "file:///etc/passwd")], video="data:text/html,x")
    cd2 = g.caja_descarga(p_solo_malo)
    comprobar("file:" not in cd2 and "Todavía no tiene versiones publicadas" in cd2,
              "caja_descarga: si todos los extras son inválidos cae al estado sin versiones")
    pd = g.pagina_descargas(sitio_prueba, [p_solo_malo])
    comprobar("file:" not in pd and 'class="descarga"' not in pd, "pagina_descargas: omite proyecto con extras no seguros")
    guia_html = g.pagina_guia(sitio_prueba, {
        "slug": "g", "titulo": "G", "resumen": "", "fecha": None, "nuevo": False,
        "video": "javascript:alert(1)", "pasos": [], "html": "<p>Hola</p>",
    })
    comprobar("javascript:" not in guia_html and "Ver el vídeo" not in guia_html, "pagina_guia: omite video no seguro")

    # Limpiador._atributos: rel="noopener" en enlaces relativos reescritos a https://github.com/...
    html_limpio, _, _ = g.render_markdown("[Rel](docs/a.md) [Ancla](#sec)", g.hacer_arreglar_url(U, "repo", "main", ""))
    comprobar('href="https://github.com/cacharrearconjuan/repo/blob/main/docs/a.md" rel="noopener"' in html_limpio,
              f"Limpiador: enlace relativo reescrito lleva rel=noopener ({html_limpio})")
    comprobar('<a href="#sec">Ancla</a>' in html_limpio, f"Limpiador: ancla interna no lleva rel=noopener ({html_limpio})")

    # ApiGitHub._pedir: tope de 15 MiB en respuesta normal y en HTTPError, y errores de red -> ErrorWeb
    api = g.ApiGitHub()
    try:
        api.url("file:///etc/passwd")
        rechaza_file = False
    except g.ErrorWeb:
        rechaza_file = True
    comprobar(rechaza_file, "ApiGitHub.url: rechaza file://")

    class RespGrande:
        status = 200
        def __init__(self, n):
            self.n = n
        def read(self, lim=-1):
            return b"x" * (self.n if lim < 0 else min(self.n, lim))
        def __enter__(self):
            return self
        def __exit__(self, *_a):
            return False

    with mock.patch("urllib.request.urlopen", return_value=RespGrande(g.MAX_BYTES_HTTP + 10)):
        try:
            api._pedir("https://example.com/big", {})
            corta_200 = False
        except g.ErrorWeb as e:
            corta_200 = "límite" in str(e)
    comprobar(corta_200, "ApiGitHub._pedir: corta respuesta normal > 15 MiB")

    err_http = urllib.error.HTTPError("https://example.com/err", 500, "err", {}, io.BytesIO(b"e" * (g.MAX_BYTES_HTTP + 50)))
    with mock.patch("urllib.request.urlopen", side_effect=err_http):
        cod, cuerpo = api._pedir("https://example.com/err", {})
    comprobar(cod == 500 and len(cuerpo) == g.MAX_BYTES_HTTP, f"ApiGitHub._pedir: HTTPError acotado a 15 MiB ({cod}, {len(cuerpo)})")

    for exc in (urllib.error.URLError("caido"), TimeoutError("timeout"), OSError("red")):
        with mock.patch("urllib.request.urlopen", side_effect=exc):
            try:
                api._pedir("https://example.com/fail", {})
                ok = False
            except g.ErrorWeb:
                ok = True
        comprobar(ok, f"ApiGitHub._pedir: {type(exc).__name__} -> ErrorWeb")


if __name__ == "__main__":
    prueba_utilidades()
    prueba_seguridad_generar()
    prueba_web()
    prueba_repo_nuevo()
    prueba_guias()
    prueba_enlaces_guardados()
    prueba_videos_caidos()
    prueba_youtube()
    prueba_orden_y_antiguos()
    prueba_video_de_la_nota()
    prueba_secciones()
    prueba_web_propia()
    prueba_seguridad_paginas()
    prueba_vuelos()
    prueba_workflow()
    prueba_scripts()
    prueba_reintentos()
    prueba_copia_publicada()
    prueba_decidir()
    prueba_repaso()
    prueba_error()
    prueba_pc_web()
    prueba_datos_pc()
    prueba_logica_pc()
    print(f"\n{hechas - len(fallos)} de {hechas} comprobaciones bien.")
    sys.exit(1 if fallos else 0)
