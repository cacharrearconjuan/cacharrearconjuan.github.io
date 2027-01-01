---
titulo: YouTube para PS5 en .pkg
seccion: descargas
orden: 0
resumen: Descarga la app oficial de YouTube para PS5 en un solo .pkg, lista para Y2JB. Eliges firmware y región y pulsas un botón, también desde el móvil.
descarga: Abrir el descargador | https://cacharrearconjuan.github.io/y2jb-pkg/
video: https://www.youtube.com/watch?v=L7kfTisPvUY
readme: no
---

La app viene en dos piezas de los servidores de Sony: la app y la de tu región. El descargador las une al momento y te llega un solo archivo, listo para instalar.

## Cómo se usa

1. Abre [el descargador](https://cacharrearconjuan.github.io/y2jb-pkg/), elige el firmware de tu PS5 y la región, y pulsa **Descargar**.
2. Instala el `.pkg` en la consola.
3. Abre YouTube una vez, para que se cree su carpeta.
4. Copia por FTP el `download0.dat` de Y2JB en la carpeta de tu región. El descargador te dice cuál es y de dónde bajarlo.

## Qué versión te toca

| Firmware | Versión de la app |
|---|---|
| 4.03 a 12.40 | 01.000.003 |
| 12.60 a 13.20 | 01.000.030 |
| 13.40 a 13.60 | 01.009.253 |
| 14.00 a 14.42 | 01.009.371 |

- **Con 14.00 o superior** puedes descargar e instalar la app, pero el descargador solo enseña el `download0.dat` cuando ya hay uno compatible con tu firmware.
- **Con 13.40 a 13.60**, en algunas consolas la 01.009.253 se queda en la bienvenida de YouTube. Si te pasa, elige «12.60 a 13.20» en el descargador, que es la 01.000.030.

## Dónde va el download0.dat

| Región | Carpeta de la PS5 |
|---|---|
| USA | `/user/download/PPSA01650` |
| Europa | `/user/download/PPSA01651` |
| Japón | `/user/download/PPSA01652` |

Puedes tener las tres regiones instaladas a la vez: cada una tiene su propio identificador.

Proyecto independiente, sin relación con Sony ni con Google. Y2JB es de [Gezine](https://github.com/Gezine/Y2JB).
