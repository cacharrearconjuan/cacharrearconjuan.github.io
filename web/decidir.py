#!/usr/bin/env python3
"""Decide si la web recién generada se publica. Lo usa el workflow «Web»; solo biblioteca estándar.

    python3 web/decidir.py --nueva _site --url https://… --evento schedule [--forzar true]

- Sin cambios no se publica (salvo al subir algo al repositorio o al forzarlo).
- Freno: si la web nueva sale sin ningún vídeo y la publicada tiene, no se publica. Pasa cuando YouTube no
  contesta y tampoco hay copias. Al subir algo al repositorio, o al forzarlo, se publica con un aviso.

Escribe publicar=si|no y huella=… en GITHUB_OUTPUT."""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request


def pedir(url, espera=20):
    """(código HTTP, texto). Sin respuesta, (0, "")."""
    try:
        cabeceras = {"User-Agent": "web-generador", "Cache-Control": "no-cache"}
        with urllib.request.urlopen(urllib.request.Request(url, headers=cabeceras), timeout=espera) as r:
            return r.status, r.read(5_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        e.close()
        return e.code, ""
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, ""


def contar_listas(texto):
    """Cuántos vídeos hay en un listas.json; None si no se entiende."""
    try:
        return sum(len(v) for v in json.loads(texto)["listas"].values())
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def videos_publicados(base, pedir=pedir):
    """Cuántos vídeos tiene la web publicada; None si no se puede saber."""
    marca = f"?t={int(time.time())}"
    estado, texto = pedir(f"{base}/videos/listas.json{marca}")
    cuenta = contar_listas(texto) if estado == 200 else None
    if cuenta is None:  # todavía sin esa copia, o rota: se mira la portada
        estado, texto = pedir(f"{base}/{marca}")
        cuenta = len(re.findall(r'<li class="(?:video|short)"', texto)) if estado == 200 else None
    return cuenta


def decidir(nueva, publicada, videos_nuevos, videos_antes, evento, forzar=False):
    """(se publica, aviso, frase). «videos_antes» a None es que no se sabe: por si acaso, como si hubiera."""
    manda = evento == "push" or forzar
    if nueva == publicada and not manda:
        return False, False, "Sin cambios: no se publica."
    if not videos_nuevos and videos_antes != 0:
        tenia = "no se ha podido mirar si la publicada tiene" if videos_antes is None else f"la publicada tiene {videos_antes}"
        if not manda:
            return False, True, (f"La web nueva sale sin vídeos y {tenia}: no se publica y se queda la que está. "
                                 "Para publicarla igual: Run workflow con forzar_sin_videos.")
        return True, True, f"La web nueva sale sin vídeos y {tenia}: se publica porque {'se ha forzado' if forzar else 'es una subida al repositorio'}."
    return True, False, f"Se publica (huella {nueva})."


def main(argv=None, pedir=pedir):
    ap = argparse.ArgumentParser(description="Decide si la web nueva se publica.")
    ap.add_argument("--nueva", required=True, help="carpeta con la web recién generada")
    ap.add_argument("--url", required=True, help="dirección de la web publicada")
    ap.add_argument("--evento", required=True)
    ap.add_argument("--forzar", default="", help="true para publicar aunque salga sin vídeos")
    a = ap.parse_args(argv)
    base = a.url.rstrip("/")
    with open(os.path.join(a.nueva, "huella.txt"), encoding="utf-8") as f:
        nueva = f.read().strip()
    with open(os.path.join(a.nueva, "videos", "listas.json"), encoding="utf-8") as f:
        nuevos = contar_listas(f.read()) or 0
    estado, texto = pedir(f"{base}/huella.txt?t={int(time.time())}")
    publicada = texto.strip() if estado == 200 else ""
    antes = videos_publicados(base, pedir) if not nuevos else None
    publicar, aviso, frase = decidir(nueva, publicada, nuevos, antes, a.evento, a.forzar.strip().lower() == "true")
    print(f"::warning::{frase}" if aviso else frase)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"publicar={'si' if publicar else 'no'}\nhuella={nueva}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
