/* Service worker del buscador de vuelos: guarda la carcasa (la página, su código y su letra) para abrirla al instante y
 * sin conexión. No guarda nada más: lo de GitHub, con su llave, ni lo mira. El generador de la web pone la versión. */
'use strict';

const VERSION = '__VERSION__';
const CACHE = 'vuelos-' + VERSION;
const PAGINA = './';
const CARCASA = [PAGINA, `estilos.css?v=${VERSION}`, `logica.js?v=${VERSION}`, `app.js?v=${VERSION}`,
  'manifest.webmanifest', 'icono.svg', 'icono-192.png', '../fuentes/atkinson.woff2'];

self.addEventListener('install', (ev) => {
  ev.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    await Promise.all(CARCASA.map(async (ruta) => {
      const r = await fetch(ruta, {cache: 'reload', credentials: 'omit'});
      if (!r.ok) throw new Error(`${ruta}: ${r.status}`);
      // recién publicada, la web puede dar un rato la página anterior: mejor no guardarla y probar otro día
      if (ruta === PAGINA && !(await r.clone().text()).includes(`app.js?v=${VERSION}`)) throw new Error('página de otra versión');
      await cache.put(ruta, r);
    }));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (ev) => {
  ev.waitUntil((async () => {
    for (const n of await caches.keys()) if (n.startsWith('vuelos-') && n !== CACHE) await caches.delete(n);
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', (ev) => {
  const p = ev.request, url = new URL(p.url);
  if (p.method !== 'GET' || url.origin !== self.location.origin || p.headers.has('authorization')) return;
  if (p.mode === 'navigate') {
    if (url.pathname !== new URL(self.registration.scope).pathname) return;
    ev.respondWith(caches.match(PAGINA, {cacheName: CACHE}).then((r) => r || fetch(p)));
    return;
  }
  ev.respondWith(caches.match(p, {cacheName: CACHE}).then((r) => r || fetch(p)));
});
