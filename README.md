# Web de Cacharrear con Juan

La web que reúne los proyectos públicos de GitHub: una página por proyecto, una página de descargas, los enlaces a los canales y la herramienta **«¿Qué le va a mi PC?»**.

**Se hace sola.** Cada hora lee los repositorios públicos de la cuenta y sus releases. Si un repositorio publica su primera versión, le crea su página; si hay una versión nueva, actualiza las descargas. No hay que tocar nada.

## Ponerla en marcha (una sola vez)

1. Crea un repositorio **público** que se llame exactamente **`cacharrearconjuan.github.io`**.
2. Sube a ese repositorio todo el contenido de este zip (la carpeta `.github` también).
3. En el repositorio, entra en **Settings → Pages** y, en **Build and deployment → Source**, elige **GitHub Actions**.
4. Entra en **Actions → Web → Run workflow**. En un par de minutos la web está en <https://cacharrearconjuan.github.io>.

La página de `mis-payloads-ps5` sigue donde estaba (`cacharrearconjuan.github.io/mis-payloads-ps5/payloads.json`): la web nueva usa otras rutas y no la pisa.

## Cómo se actualiza

| Cuándo | Qué hace |
|---|---|
| Cada hora (GitHub se salta muchas pasadas) | Mira GitHub y YouTube. Si algo ha cambiado, publica la web nueva; si no, no publica nada. |
| Una vez al día (en la primera pasada) | Baja las piezas nuevas de BuildCores para «¿Qué le va a mi PC?». |
| Al subir un cambio a este repositorio | Publica siempre. |
| **Actions → Web → Run workflow** | Lo mismo que cada hora, pero en el momento. |
| Desde fuera, con cron-job.org | Lo mismo. Ver «Lanzarla desde cron-job.org». |

Antes de publicar pasa las pruebas. Si GitHub falla o una prueba no pasa, no publica y la web se queda como estaba.

**Freno de vídeos:** si la web nueva sale sin ningún vídeo y la publicada tiene, no se publica y queda un aviso en la pasada. Solo se publica así al subir un cambio al repositorio o con **Run workflow** marcando **forzar_sin_videos**, que además publica aunque no haya cambios.

Después de publicar, el trabajo **comprobar** abre las páginas que no pueden faltar y los enlaces propios de la portada. Si algo no contesta, la pasada sale en rojo (la web ya está publicada: es un aviso para mirarlo).

### Lanzarla desde cron-job.org

1. En GitHub, **Settings → Developer settings → Fine-grained tokens**, crea un token solo para este repositorio, con **Actions: Read and write** y nada más.
2. En cron-job.org, crea un trabajo cada hora:
   - **URL:** `https://api.github.com/repos/cacharrearconjuan/cacharrearconjuan.github.io/actions/workflows/web.yml/dispatches`
   - **Método:** `POST`
   - **Cabeceras:** `Authorization: Bearer <el token>`, `Accept: application/vnd.github+json` y `Content-Type: application/json`
   - **Cuerpo:** `{"ref":"main"}`

El token va solo en cron-job.org: nunca en este repositorio.

> GitHub apaga las tareas programadas de un repositorio público cuando pasa **60 días sin actividad** en él, y avisa por correo. Si ocurre, entra en **Actions → Web → Enable workflow**. Cualquier commit cuenta como actividad.

## Qué sale en cada proyecto

- **Título:** el primer encabezado `#` del README. Si no hay, el nombre del repositorio arreglado (`mis-payloads-ps5` → «Mis payloads PS5»).
- **Resumen:** la descripción del repositorio (el apartado **About** de GitHub). Si está vacía, el primer párrafo del README.
- **Texto:** el README entero, con sus enlaces e imágenes arreglados para que funcionen fuera de GitHub.
- **Descarga:** los archivos de la última release. Si solo hay betas, la beta, marcada. Los borradores no salen nunca. Sin releases, el zip del código (si su nota pide que salga).
- **Novedades:** las notas de la última release.
- **Descargas:** cuántas veces se han bajado los archivos de sus releases (sin contar los `.txt` de sumas ni las firmas).
- **Vídeo:** si en la descripción de un vídeo del canal pones el enlace al repositorio (`github.com/cacharrearconjuan/<repo>`) o a su página en la web, sale solo el botón «Ver el vídeo» con su título. Con las guías pasa lo mismo: basta con enlazar su página (`cacharrearconjuan.github.io/guias/<nombre>/`). Si hay varios, el más nuevo. Los vídeos ocultos o privados no cuentan: sale cuando el vídeo es público. Lo que se ve se guarda en `datos/videos-proyectos.json` y en la caché de Actions, porque YouTube solo enseña los últimos 15 vídeos. El `video:` de una nota o de una guía manda sobre esto.
- **«Nuevo»:** los 14 primeros días de un repositorio.

Los proyectos salen del más nuevo al más antiguo, salvo los que fijan su `orden`.

Salen solos los que tienen una versión publicada o un catálogo, en **Descargas destacadas**. Un repositorio sin nada de eso **no sale** en la web, ni en la portada ni con página propia, salvo que su nota lo pida con `seccion: detras` (sale en **Detrás del canal**, al final y en pequeño) o `seccion: descargas`.

## Notas: añadir o cambiar cosas de un proyecto

En la carpeta `notas/` puede haber un archivo por proyecto, con el nombre del repositorio: `notas/lanzador-scrcpy.md`. Todo es opcional:

```markdown
---
titulo: Otro título
resumen: Lo que sale en la portada, en una o dos frases.
video: https://www.youtube.com/watch?v=...
descarga: Manual en PDF | https://ejemplo.com/manual.pdf
orden: 1
seccion: descargas
oculto: no
---

Texto en Markdown que sale antes del README.
```

| Campo | Para qué |
|---|---|
| `titulo` | Cambia el título. |
| `resumen` | Cambia el resumen de la portada. |
| `video` | Pone un botón «Ver el vídeo» en la caja de descarga (si no, se busca solo en las descripciones de los vídeos). |
| `descarga` | Añade un botón de descarga más. Se puede repetir. Formato: `Texto \| dirección`. Si el proyecto no tiene versiones ni catálogo, es también el botón de su ficha en la portada (así abre `y2jb-pkg` su descargador). |
| `readme` | Con `no`, su página enseña solo la nota, sin el README. |
| `catalogo` | Dirección de un `payloads.json` de Payload Manager: enseña la lista de payloads. También se puede poner en `sitio.json`, en `"catalogos"`. |
| `orden` | Fija el proyecto arriba: `1` va antes que `2`, y los dos antes que los que no tienen orden. |
| `seccion` | En qué parte de la portada sale: `descargas` o `detras`. Un proyecto sin versiones ni catálogo solo sale si la lleva. |
| `sistema` | Dónde funciona (`Windows 10, Windows 11`). Solo lo ven los buscadores. |
| `oculto` | Con `si`, el proyecto no sale en la web. |

Las líneas que empiezan por `#` dentro de la cabecera no cuentan: sirven para dejar campos preparados, como el `# video:` de las notas que ya hay.

## El botón de arriba

El botón dorado de debajo del título de la portada sale de `"destacado"` en `sitio.json`, con su `texto` y su `url`. Para quitarlo, se borra ese apartado.

## Vídeos, Shorts y directos

La portada enseña los últimos vídeos largos de [@CacharrearconJuan](https://www.youtube.com/@CacharrearconJuan), los Shorts de los dos canales juntos (con un filtro por canal) y los últimos directos de [@DirectoconJuan](https://www.youtube.com/@DirectoconJuan).

- Se leen de los feeds públicos de YouTube en cada pasada: no hace falta clave ni cuenta.
- Cada canal va en `sitio.json`, en `"youtube"` → `"canales"`, con cuántos `largos`, `shorts` y `directos` salen. Con `0`, ese tipo no sale: solo se consulta para dejar su estado en el registro.
- Los Shorts de más de `max_dias_shorts` días (en `sitio.json`, dentro de `"youtube"`) no salen. Con `0`, salen todos.
- Los directos de una serie numerada (`Juego #21`, `Juego #22`…) van de mayor a menor número. No llevan fecha: la que da YouTube puede no ser la del día en que se emitieron.
- Si YouTube falla (error 5xx o no contesta), se repite a los 30 y a los 60 segundos (`--esperas-youtube`). Un 404 no se repite.
- Si falla una lista, se busca, por este orden: en el feed del canal, en la copia que el workflow guarda en la caché de Actions (`--cache-youtube`), en la que lleva la propia web publicada (`/videos/listas.json`) y en la del repositorio (`datos/listas-youtube.json`), que solo sirve si no queda ninguna otra y no hace falta tenerla al día. Las miniaturas que YouTube no da se cogen también de la web publicada.
- En el registro del paso «Generar la web» hay una línea por feed, con el código de la respuesta y cuántas entradas trae.
- Las miniaturas se copian dentro de la web: quien entra no carga nada de YouTube hasta que pulsa.

## Guías

Cada archivo de la carpeta `guias/` es una página de la web, en `/guias/<nombre-del-archivo>/`, y sale en la portada, en el apartado «Guías». Ya está `guias/limpiar-fire-tv.md`.

- Se escriben en Markdown, con la misma cabecera que las notas: `titulo`, `resumen`, `video`, `orden`, `oculto` y además `fecha` (`AAAA-MM-DD`, la de la última actualización).
- Cada `## apartado` sale en el índice «En esta guía».
- Los comandos van entre tres comillas invertidas (```` ```bash ````): en la web salen con un botón **Copiar**.
- Para hacer una nueva: **Add file → Create new file**, escribe `guias/nombre.md` como nombre y pega el texto.

## Que un repositorio no salga

Cualquiera de estas tres:

- Ponle el tema **`no-web`** en GitHub (**About → Topics**).
- Añade su nombre a `"ocultar"` en `sitio.json`. Ahí están los de uso propio.
- Crea su nota con `oculto: si`.

Nunca salen los repositorios privados, los forks, los archivados ni este mismo.

## ¿Qué le va a mi PC?

Está en `/pc/` y se llega desde el botón dorado de arriba a la izquierda, en todas las páginas. Eliges placa, procesador, memoria o SSD M.2 (lo que tengas, en el orden que quieras) y dice:

- **Qué le va:** los procesadores que admite una placa (de serie, con la BIOS al día o no), las placas para un procesador, las placas donde entra una memoria o un SSD.
- **Si encaja todo:** zócalo y chipset, tipo de memoria, ranuras y capacidad, y en qué hueco M.2 va el SSD y a qué velocidad.
- **A qué velocidad irá la memoria:** lo oficial del procesador (con 2 y con 4 módulos), si la placa deja subirla y lo que mejor rinde, con los kits de la lista que lo cumplen.
- **Si el procesador trae gráfica** y si la placa tiene salidas de vídeo.
- Un enlace para compartir el equipo elegido (se guarda en la dirección).

**Las piezas** salen de [BuildCores OpenDB](https://github.com/buildcores/buildcores-open-db), que se actualiza a diario. El workflow las baja una vez al día, las pasa por `web/datos_pc.py` (se queda con lo que hace falta, limpia nombres y quita lo que no cuadra) y las guarda en la caché de Actions para el resto de pasadas. Si BuildCores falla o de repente salen muchas menos piezas, se quedan las últimas buenas; y si no hay ninguna, las de `datos-pc/`, que es una copia de respaldo (no hace falta tenerla al día). Lo que sale nuevo en BuildCores aparece solo.

- Cubre AM4, AM5, LGA 1151 (6.ª a 9.ª gen), LGA 1200, LGA 1700 y LGA 1851. Un zócalo nuevo entra solo, pero sin reglas: la página avisa de que está sin comprobar.
- Quedan fuera Xeon, EPYC, placas de servidor, memoria de portátil o ECC y discos que no son M.2.
- Muchas fichas de BuildCores traen los huecos M.2 de relleno (la misma plantilla para todas) o imposibles para su chipset: esos no se enseñan y la página dice que se miren en el manual.

**Las reglas** están escritas a mano en `pc/reglas.json`, con su fuente cada una (fichas de AMD e Intel; cuando el fabricante no da una cifra, pruebas publicadas): qué chipset admite cada familia (de serie, con BIOS, según la placa o no), si deja subir el procesador y la memoria, velocidades oficiales de memoria por familia (y por gama o modelo cuando cambian), lo que mejor rinde, PCIe y gráfica integrada.

Para cuando salga algo nuevo (una familia de procesadores o un chipset):

1. En `pc/reglas.json`, añade la familia en `familias` (con su `plataforma`, `ram`, `pcie` y fuentes) y una línea por chipset en `plataformas` → `chipsets` → `soporte`. Cada familia de la plataforma tiene que estar en el `soporte` de todos sus chipsets (las pruebas lo comprueban).
2. Si es una familia de procesadores, enseña a `web/datos_pc.py` a reconocerla por el nombre (función `analizar_cpu`).
3. Pasa las pruebas.

**Licencia de los datos:** BuildCores publica OpenDB con [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.es). La página lo cita y los datos adaptados salen con la misma licencia. Es **no comercial**: en esa página no puede haber anuncios ni enlaces de afiliado.

## Cambiar los textos o los canales

En `sitio.json`: el título, la frase de la portada, la dirección de la web y los canales (texto, detalle y enlace).

## Vista previa al compartir

Al pegar un enlace de la web en Telegram, WhatsApp o X sale una tarjeta con una imagen (`plantilla/og.png`; las guías llevan `og-guias.png` y `/pc/`, `og-pc.png`), el título y el resumen de esa página.

## Contador de visitas (opcional)

Con [GoatCounter](https://www.goatcounter.com), gratuito para webs como esta, sin cookies y sin aviso de cookies:

1. Crea una cuenta en goatcounter.com y elige un código (por ejemplo, `cacharrearconjuan`). Tus estadísticas quedarán en `https://cacharrearconjuan.goatcounter.com`.
2. En `sitio.json`, pon ese código en `"goatcounter"`: `"goatcounter": "cacharrearconjuan"`.

Mientras esté vacío, la web no cuenta nada. Cuando lo pongas, el pie de la web avisa de que las visitas se cuentan sin cookies.

## El feed

En `https://cacharrearconjuan.github.io/feed.xml` hay un feed Atom con cada proyecto nuevo y cada versión nueva. Vale para cualquier lector de feeds y para avisar en Telegram con un bot que lea feeds.

## Para quien mantiene el repositorio

- `web/generar.py` hace la web. Solo usa Python 3.11 o superior y lo que trae `web/vendor` ([markdown-it-py](https://github.com/executablebooks/markdown-it-py) y mdurl, licencia MIT): no instala nada.
- `web/datos_pc.py` prepara las piezas de «¿Qué le va a mi PC?» desde una copia de BuildCores OpenDB: `python3 web/datos_pc.py --opendb <carpeta> --salida datos-pc`. La página está en `pc/` (`logica.js` hace las comprobaciones; `app.js`, la página; `reglas.json`, las reglas).
- Probar en el PC: `python3 tests/probar.py`. Usa respuestas de GitHub guardadas en `tests/datos/` y las guías de prueba de `tests/datos/guias/`; también comprueba que las guías de `guias/` se generan, convierte una copia de prueba de BuildCores (`tests/datos/opendb/`) y, si hay Node, pasa las pruebas de la lógica del PC (`node tests/probar_pc.js`, con las reglas de verdad). Aparte, `node tests/probar_vuelos.js`.
- `web/decidir.py` decide si se publica (sin cambios, freno de vídeos) y `web/repasar.py` repasa la web ya publicada. Los usa el workflow.
- Ver la web en el PC sin GitHub: `python3 web/generar.py --salida _site --datos tests/datos/basico --enlaces _enlaces-prueba.json` y abrir `_site` con `python3 -m http.server -d _site`.
- `plantilla/` se copia tal cual: estilo, iconos, imágenes para compartir, fuentes y `ui.js` (botones de copiar y filtro de Shorts).
- Todas las páginas llevan una política de seguridad (CSP) que solo deja cargar scripts y estilos de la propia web: nada de `<script>` ni `style=` dentro del HTML.
- El workflow «Web» solo lee el repositorio: los vídeos ya enlazados (`datos/videos-proyectos.json`) se guardan en la caché de Actions.
- Fuentes: Bricolage Grotesque y Atkinson Hyperlegible Next, con licencia SIL OFL (en `plantilla/fuentes/`), en WOFF2. Bricolage va con el tamaño óptico fijado en 96 para que pese la mitad. Van dentro de la web: no se cargan de Google ni de ningún otro sitio.
- Las acciones del workflow van fijadas por commit: checkout v7.0.1, cache/restore y cache/save v5.1.0, upload-pages-artifact v5.0.1 y deploy-pages v5.0.1.
