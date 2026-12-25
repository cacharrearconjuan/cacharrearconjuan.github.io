/* Ofertas de la portada: las trae del Radar de chollos cuando te acercas a la sección.
 *
 * Todo lo que llega es de fuera: se pinta solo con createElement y textContent, y las direcciones
 * pasan por safeUrl. Funciona igual en el navegador que en Node (require), para las pruebas. */
(function (raiz) {
  'use strict';

  var CUANTAS = 6;
  var VIEJO = 3600;  // segundos: a partir de aquí se avisa de que los datos no son recientes

  function safeUrl(u) {
    var s = String(u === null || u === undefined ? '' : u).trim();
    if (!/^https?:\/\//i.test(s)) return '';
    try {
      var p = new URL(s);
      return p.protocol === 'https:' || p.protocol === 'http:' ? p.href : '';
    } catch (e) {
      return '';
    }
  }

  function esNumero(n) { return typeof n === 'number' && isFinite(n); }

  function precio(n) {
    if (!esNumero(n) || n < 0) return '';
    if (n === 0) return 'GRATIS';
    var partes = n.toFixed(2).split('.');
    var enteros = partes[0].replace(/\B(?=(\d{3})+(?!\d))/g, '.');
    return enteros + (partes[1] === '00' ? '' : ',' + partes[1]) + ' €';
  }

  function cuando(o) { return esNumero(o.avisado) ? o.avisado : esNumero(o.fecha) ? o.fecha : 0; }

  // Las últimas de «destacadas» que se pueden enseñar: con título y con un enlace que valga.
  function elegir(datos) {
    var lista = datos && Array.isArray(datos.destacadas) ? datos.destacadas : [];
    return lista.filter(function (o) {
      return o && typeof o === 'object' && typeof o.titulo === 'string' && o.titulo.trim() && (safeUrl(o.destino) || safeUrl(o.enlace));
    }).sort(function (a, b) { return cuando(b) - cuando(a); }).slice(0, CUANTAS);
  }

  function hace(segundos) {
    if (segundos < 3600) return Math.max(1, Math.round(segundos / 60)) + ' min';
    if (segundos < 86400) return Math.round(segundos / 3600) + ' h';
    var d = Math.round(segundos / 86400);
    return d + (d === 1 ? ' día' : ' días');
  }

  function frescura(generado, ahora) {
    if (!esNumero(generado)) return 'Los precios pueden haber cambiado.';
    var s = Math.max(0, ahora - generado);
    return s > VIEJO
      ? 'Datos de hace ' + hace(s) + ': puede que alguna ya no esté o haya cambiado de precio.'
      : 'Actualizadas hace ' + hace(s) + '. Los precios pueden cambiar.';
  }

  function crear(doc, etiqueta, clase, texto) {
    var e = doc.createElement(etiqueta);
    if (clase) e.className = clase;
    if (texto) e.textContent = texto;
    return e;
  }

  function tarjeta(doc, o) {
    var li = crear(doc, 'li', 'oferta');
    var a = crear(doc, 'a', 'oferta-enlace');
    a.href = safeUrl(o.destino) || safeUrl(o.enlace);
    a.target = '_blank';
    a.rel = (o.afiliado === true ? 'sponsored ' : '') + 'noopener noreferrer';

    var foto = crear(doc, 'span', 'oferta-foto');
    var url = safeUrl(o.imagen);
    if (url) {
      var img = crear(doc, 'img');
      img.alt = '';
      img.width = 96;
      img.height = 96;
      img.loading = 'lazy';
      img.decoding = 'async';
      img.referrerPolicy = 'no-referrer';
      img.onerror = function () { img.remove(); };  // debajo queda el hueco con su dibujo
      img.src = url;
      foto.appendChild(img);
    }
    a.appendChild(foto);

    var datos = crear(doc, 'span', 'oferta-datos');
    datos.appendChild(crear(doc, 'span', 'oferta-titulo', o.titulo.trim()));
    var ahora = precio(o.precio);
    if (ahora) {
      var linea = crear(doc, 'span', 'oferta-precios');
      linea.appendChild(crear(doc, 'span', 'oferta-precio', ahora));
      if (esNumero(o.precio_antes) && o.precio_antes > o.precio) {
        linea.appendChild(crear(doc, 'span', 'visual-oculto', ' antes '));
        linea.appendChild(crear(doc, 's', 'oferta-antes', precio(o.precio_antes)));
      }
      datos.appendChild(linea);
    }
    var detalle = [];
    if (typeof o.tienda === 'string' && o.tienda.trim()) detalle.push(o.tienda.trim());
    if (typeof o.codigo === 'string' && o.codigo.trim()) detalle.push('Cupón: ' + o.codigo.trim());
    if (o.precioreal && typeof o.precioreal.veredicto === 'string' && o.precioreal.veredicto.trim()) detalle.push(o.precioreal.veredicto.trim());
    if (detalle.length) datos.appendChild(crear(doc, 'span', 'oferta-detalle', detalle.join(' · ')));
    a.appendChild(datos);
    li.appendChild(a);
    return li;
  }

  // Pinta la sección. Devuelve cuántas ofertas han salido; con 0 se queda solo el botón «Ver todas».
  function pintar(doc, seccion, datos, ahora) {
    var lista = seccion.querySelector('.ofertas');
    var estado = seccion.querySelector('.ofertas-estado');
    var ofertas = elegir(datos);
    lista.textContent = '';
    lista.hidden = !ofertas.length;
    estado.hidden = !ofertas.length;
    if (!ofertas.length) return 0;
    ofertas.forEach(function (o) { lista.appendChild(tarjeta(doc, o)); });
    estado.textContent = frescura(datos.generado, ahora);
    return ofertas.length;
  }

  function arrancar(doc, ventana) {
    var seccion = doc.querySelector('[data-ofertas]');
    if (!seccion) return;
    var lista = seccion.querySelector('.ofertas');
    // el sitio ya reservado: al llegar las ofertas no se mueve lo de debajo
    for (var i = 0; i < CUANTAS; i++) lista.appendChild(crear(doc, 'li', 'oferta oferta-espera'));
    lista.hidden = false;

    function cargar() {
      ventana.fetch(seccion.getAttribute('data-ofertas'), {cache: 'no-cache', credentials: 'omit'})
        .then(function (r) {
          if (!r.ok) throw new Error(String(r.status));
          return r.json();
        })
        .then(function (datos) { pintar(doc, seccion, datos, Date.now() / 1000); })
        .catch(function () { pintar(doc, seccion, null, 0); });
    }

    if (!('IntersectionObserver' in ventana)) {
      cargar();
      return;
    }
    var ojo = new ventana.IntersectionObserver(function (entradas) {
      if (!entradas.some(function (e) { return e.isIntersecting; })) return;
      ojo.disconnect();
      cargar();
    }, {rootMargin: '600px 0px'});
    ojo.observe(seccion);
  }

  var modulo = {safeUrl: safeUrl, precio: precio, elegir: elegir, frescura: frescura, tarjeta: tarjeta, pintar: pintar, arrancar: arrancar};
  if (typeof module === 'object' && module.exports) module.exports = modulo;
  else arrancar(raiz.document, raiz);
})(typeof window === 'object' ? window : this);
