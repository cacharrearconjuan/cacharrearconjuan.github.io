/* Pruebas de plantilla/ofertas.js con un documento de mentira. Sin dependencias: node tests/probar_ofertas.js */
'use strict';
const path = require('path');
const O = require(path.join(__dirname, '..', 'plantilla', 'ofertas.js'));

let hechas = 0;
const fallos = [];
function comprobar(cond, texto) {
  hechas += 1;
  if (!cond) { fallos.push(texto); console.log('  FALLA: ' + texto); }
}

// lo justo de un documento: elementos con hijos, texto y clase
class Nodo {
  constructor(tag) { this.tag = tag; this.hijos = []; this.padre = null; this.className = ''; this.hidden = false; this._texto = ''; this.atributos = {}; }
  appendChild(h) { h.padre = this; this.hijos.push(h); return h; }
  remove() { this.padre.hijos = this.padre.hijos.filter((h) => h !== this); }
  set textContent(t) { this.hijos = []; this._texto = String(t); }
  get textContent() { return this._texto + this.hijos.map((h) => h.textContent).join(''); }
  set innerHTML(_) { throw new Error('innerHTML'); }
  getAttribute(k) { return this.atributos[k]; }
  todos(clase) { return this.hijos.flatMap((h) => (h.className.split(' ').includes(clase) ? [h] : []).concat(h.todos(clase))); }
  querySelector(s) { return this.todos(s.slice(1))[0] || null; }
}
const doc = {createElement: (t) => new Nodo(t)};
function seccion() {
  const s = new Nodo('section');
  for (const c of ['ofertas-estado', 'ofertas']) { const n = new Nodo('p'); n.className = c; n.hidden = true; s.appendChild(n); }
  s.atributos['data-ofertas'] = '/Ofertas/ofertas.json';
  return s;
}
const base = {id: '1', titulo: 'SSD 1 TB', destino: 'https://tienda.es/x', enlace: 'https://www.chollometro.com/x', precio: 16.99, precio_antes: 19.99,
  tienda: 'PcComponentes', imagen: 'https://static.chollometro.com/a.jpg', fecha: 100, avisado: 200, precioreal: {veredicto: 'Buen precio'}};
const con = (x) => Object.assign({}, base, x);
const sin = (...k) => { const o = con({}); k.forEach((x) => delete o[x]); return o; };
const t = (o) => O.tarjeta(doc, o);
const enlace = (o) => t(o).hijos[0];

// direcciones
for (const mala of ['javascript:alert(1)', ' JavaScript:alert(1)', 'data:text/html,x', 'file:///etc/passwd', '//sin-esquema.com', '/relativa', 'https://', '', null, undefined, 5, {}]) {
  comprobar(O.safeUrl(mala) === '', 'safeUrl rechaza ' + JSON.stringify(mala));
}
comprobar(O.safeUrl(' https://a.es/b?c=1 ') === 'https://a.es/b?c=1' && O.safeUrl('HTTP://a.es/') === 'http://a.es/', 'safeUrl deja pasar http y https');
comprobar(enlace(base).href === 'https://tienda.es/x', 'el enlace es el de la tienda');
comprobar(enlace(con({destino: 'javascript:alert(1)'})).href === 'https://www.chollometro.com/x', 'destino malo: el de la oferta');
comprobar(enlace(sin('destino')).href === 'https://www.chollometro.com/x', 'sin destino: el de la oferta');
comprobar(O.elegir({destacadas: [con({destino: 'javascript:1', enlace: 'data:x'})]}).length === 0, 'sin ningún enlace bueno no sale');

// precios
comprobar(O.precio(16.99) === '16,99 €' && O.precio(20) === '20 €' && O.precio(1299.5) === '1.299,50 €', 'precio en español');
comprobar(O.precio(0) === 'GRATIS', 'precio 0: GRATIS');
for (const raro of [undefined, null, '16', NaN, -3, Infinity]) comprobar(O.precio(raro) === '', 'precio que no vale: ' + String(raro));
comprobar(t(con({precio: 0})).querySelector('.oferta-precio').textContent === 'GRATIS', 'tarjeta gratis');
comprobar(t(sin('precio')).querySelector('.oferta-precios') === null, 'sin precio no hay línea de precio');
comprobar(t(base).querySelector('.oferta-antes').textContent === '19,99 €', 'precio de antes');
comprobar(t(con({precio_antes: 16.99})).querySelector('.oferta-antes') === null && t(sin('precio_antes')).querySelector('.oferta-antes') === null, 'precio de antes: solo si es mayor');

// foto
const img = (o) => t(o).querySelector('.oferta-foto').hijos[0];
comprobar(img(base).src === base.imagen && img(base).referrerPolicy === 'no-referrer' && img(base).loading === 'lazy' && img(base).width === 96, 'foto: sin decir de dónde viene y sin frenar la carga');
comprobar(img(sin('imagen')) === undefined && img(con({imagen: 'javascript:alert(1)'})) === undefined, 'sin foto o con una mala: queda el hueco');
const rota = t(base); const foto = rota.querySelector('.oferta-foto'); foto.hijos[0].onerror();
comprobar(foto.hijos.length === 0, 'foto rota: se quita');

// afiliados
comprobar(enlace(con({afiliado: true})).rel === 'sponsored noopener noreferrer', 'afiliado: sponsored');
for (const x of [false, undefined, 'true', 1]) comprobar(enlace(con({afiliado: x})).rel === 'noopener noreferrer', 'sin afiliado: ' + String(x));
comprobar(enlace(base).target === '_blank', 'se abre aparte');

// texto de fuera: nunca como HTML
const feo = '<img src=x onerror=alert(1)>';
comprobar(t(con({titulo: feo})).querySelector('.oferta-titulo').textContent === feo, 'el título va como texto');
comprobar(t(con({tienda: feo, precioreal: {veredicto: feo}, codigo: feo})).querySelector('.oferta-detalle').textContent.split(feo).length === 4, 'el detalle va como texto');
comprobar(t(sin('tienda', 'precioreal')).querySelector('.oferta-detalle') === null, 'sin tienda ni PrecioReal no hay detalle');
comprobar(t(con({codigo: 'AHORRA10'})).querySelector('.oferta-detalle').textContent.includes('Cupón: AHORRA10'), 'cupón a la vista');

// cuáles salen
const muchas = Array.from({length: 9}, (_, i) => con({id: String(i), titulo: 'O' + i, avisado: i < 8 ? 1000 + i : undefined, fecha: 5000}));
comprobar(O.elegir({destacadas: muchas}).map((o) => o.titulo).join() === 'O8,O7,O6,O5,O4,O3', 'las 6 últimas, por avisado o por fecha');
for (const mal of [null, undefined, {}, [], {destacadas: 'x'}, {destacadas: [null, 3, {}, {titulo: ''}]}]) comprobar(O.elegir(mal).length === 0, 'datos raros: ' + JSON.stringify(mal));

// antigüedad
comprobar(O.frescura(1000, 1000 + 7 * 60).startsWith('Actualizadas hace 7 min'), 'recientes');
comprobar(O.frescura(1000, 1000 + 3 * 3600).startsWith('Datos de hace 3 h') && O.frescura(0, 2 * 86400).startsWith('Datos de hace 2 días'), 'antiguas: se avisa');
comprobar(!O.frescura(undefined, 5).includes('NaN'), 'sin hora: sin NaN');

// la sección entera
let s = seccion();
comprobar(O.pintar(doc, s, {destacadas: muchas, generado: 1000}, 1060) === 6 && !s.querySelector('.ofertas').hidden && s.todos('oferta').length === 6, 'pinta 6');
comprobar(O.pintar(doc, s, null, 0) === 0 && s.querySelector('.ofertas').hidden && s.querySelector('.ofertas-estado').hidden && s.todos('oferta').length === 0, 'vacío: solo queda el botón');

// carga: al acercarse, o al momento si el navegador no sabe vigilarlo
const espera = () => new Promise((r) => setImmediate(r));
async function cargas() {
  const documento = (x) => Object.assign({}, doc, {querySelector: () => x});
  const respuesta = {ok: true, json: () => Promise.resolve({generado: Date.now() / 1000, destacadas: muchas})};
  let pedidas = [];
  const fetch = (r) => (u) => { pedidas.push(u); return r(); };

  s = seccion();
  O.arrancar(documento(s), {fetch: fetch(() => Promise.resolve(respuesta))});
  comprobar(pedidas.join() === '/Ofertas/ofertas.json', 'sin IntersectionObserver: se piden al momento');
  await espera(); await espera();
  comprobar(s.todos('oferta').length === 6 && s.todos('oferta-espera').length === 0, 'llegan y se pintan');

  let avisar; let parado = false; pedidas = []; s = seccion();
  class Ojo { constructor(f) { avisar = f; } observe() {} disconnect() { parado = true; } }
  O.arrancar(documento(s), {fetch: fetch(() => Promise.resolve(respuesta)), IntersectionObserver: Ojo});
  comprobar(pedidas.length === 0 && s.todos('oferta-espera').length === 6, 'lejos: no se pide nada y el sitio queda guardado');
  avisar([{isIntersecting: false}]);
  comprobar(pedidas.length === 0, 'sigue lejos: nada');
  avisar([{isIntersecting: true}]);
  comprobar(pedidas.length === 1 && parado, 'al acercarse: se piden una vez');

  for (const [nombre, r] of [['404', () => Promise.resolve({ok: false, status: 404})], ['sin red', () => Promise.reject(new Error('red'))],
    ['JSON roto', () => Promise.resolve({ok: true, json: () => Promise.reject(new Error('json'))})]]) {
    s = seccion();
    O.arrancar(documento(s), {fetch: fetch(r)});
    await espera(); await espera(); await espera();
    comprobar(s.querySelector('.ofertas').hidden && s.todos('oferta').length === 0, nombre + ': solo queda el botón');
  }
  O.arrancar(documento(null), {fetch: () => { throw new Error('no toca'); }});
}
cargas().then(() => {
  console.log(`${hechas - fallos.length} de ${hechas} comprobaciones bien.`);
  process.exit(fallos.length ? 1 : 0);
}, (e) => { console.log('  FALLA: ' + e.stack); process.exit(1); });
