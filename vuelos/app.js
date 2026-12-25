/* Buscador de vuelos con Iberia: la página. La lógica está en logica.js.
 *
 * Todo lo que se pinta va con createElement y textContent: nada de lo que llega de GitHub ni de lo guardado en el
 * dispositivo se interpreta como HTML.
 */
(function (raiz) {
  'use strict';

  const enNode = typeof module === 'object' && module.exports;
  const V = enNode ? require('./logica.js') : raiz.Viajes;
  const {CLAVE, fmtPrecio, fmtHora, fmtFecha, fmtEspera, fmtHoras, plural} = V;

  const $ = (id) => document.getElementById(id);
  const todos = (sel) => [...document.querySelectorAll(sel)];
  const SVG = 'http://www.w3.org/2000/svg';

  // h('p', {class: 'nota'}, 'texto', otroElemento): los textos entran siempre como texto
  function h(etiqueta, props, ...hijos) {
    return montar(document.createElement(etiqueta), props, hijos);
  }
  function s(etiqueta, props, ...hijos) {
    return montar(document.createElementNS(SVG, etiqueta), props, hijos);
  }
  function montar(el, props, hijos) {
    for (const [k, v] of Object.entries(props || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
      else if (k === 'checked' || k === 'value' || k === 'open' || k === 'disabled') el[k] = v;
      else el.setAttribute(k, v === true ? '' : String(v));
    }
    for (const x of hijos.flat(Infinity)) {
      if (x === null || x === undefined || x === false || x === '') continue;
      el.appendChild(typeof x === 'object' ? x : document.createTextNode(String(x)));
    }
    return el;
  }
  const llenar = (el, ...hijos) => { el.replaceChildren(); return montar(el, null, hijos); };

  function enlace(url, texto, clase) {
    const u = V.urlSegura(url);
    return u ? h('a', {href: u, class: clase, target: '_blank', rel: 'noopener noreferrer'}, texto) : null;
  }
  const plegado = (titulo, props, ...hijos) => h('details', {class: 'plegado', ...props}, h('summary', null, titulo), ...hijos);

  // ------------------------------------------------------------ estado de la página

  const abrir = (nombre) => { try { return raiz[nombre]; } catch (_) { return null; } };
  let almacen, excluidas = [], coche = V.cocheSano(null);
  let actual = null; // {id, estado, delDispositivo}
  let filtros = {horas: 12, sentido: 'ida', visibles: 3};
  let espera = null; // {id, viva, despertar}
  let guardadas = null; // {cuando, grupos}

  const conectado = () => !!(V.limpiarRepo(almacen.leer(CLAVE.repo)) && almacen.token());
  const github = () => V.crearGitHub({repo: almacen.leer(CLAVE.repo), token: almacen.token()});

  // ------------------------------------------------------------ avisos dentro de la página

  function mensaje(nivel, titulo, texto, ...acciones) {
    const caja = h('div', {class: `aviso ${nivel}`, tabindex: '-1'}, h('strong', null, titulo), texto ? h('p', null, texto) : null,
      h('p', {class: 'aviso-acciones'}, ...acciones, h('button', {type: 'button', class: 'enlace', onclick: quitarMensaje}, 'Cerrar')));
    llenar($('mensajes'), caja);
    return caja;
  }
  const quitarMensaje = () => $('mensajes').replaceChildren();
  const irA = (vista) => h('a', {href: '#' + vista, class: 'enlace'}, vista === 'ajustes' ? 'Abrir Ajustes' : vista === 'guardadas' ? 'Ver guardadas' : 'Buscar');

  // Un fallo de GitHub, con lo que se puede hacer. La llave no se toca nunca.
  function mostrarFallo(e, titulo) {
    const deLlave = ['llave', 'permiso', 'no_existe', 'repo'].includes(e.tipo);
    const caja = mensaje('error', titulo, e instanceof V.ErrorGitHub ? e.message : 'Ha fallado algo en la página. Recárgala y prueba otra vez.',
      deLlave ? irA('ajustes') : null, e.url ? enlace(e.url, 'Ver en GitHub', 'enlace') : null);
    if (caja.scrollIntoView) caja.scrollIntoView({block: 'nearest'});
  }

  // ------------------------------------------------------------ secciones (van en la dirección: «atrás» funciona)

  const VISTAS = ['buscar', 'resultado', 'guardadas', 'ajustes'];
  function vistaPedida() {
    const v = String(raiz.location ? raiz.location.hash : '').slice(1);
    if (VISTAS.includes(v)) return v;
    if (actual && raiz.navigator && raiz.navigator.onLine === false) return 'resultado'; // sin conexión, lo que se puede ver
    return conectado() ? 'buscar' : 'ajustes';
  }
  function mostrarVista(v, enfocar) {
    for (const x of VISTAS) $('v-' + x).hidden = x !== v;
    for (const a of todos('[data-vista]')) {
      if (a.getAttribute('data-vista') === v) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    }
    if (v === 'guardadas') cargarGuardadas(false);
    if (v === 'resultado') pintarResultado();
    if (v === 'ajustes') pintarAjustes();
    if (enfocar) {
      if (raiz.scrollTo) raiz.scrollTo(0, 0);
      const t = $('v-' + v).querySelector('h2');
      if (t) t.focus({preventScroll: true});
    }
  }
  function ir(v) {
    if (raiz.location && raiz.location.hash !== '#' + v) raiz.location.hash = v; // hashchange la muestra
    else mostrarVista(v, true);
  }

  // ------------------------------------------------------------ ajustes

  function pintarAjustes() {
    $('repo').value = almacen.leer(CLAVE.repo) || '';
    const hay = !!almacen.token();
    $('token-nota').textContent = hay ? 'Ya hay una llave guardada. Déjalo vacío para seguir con ella.' : 'Empieza por github_pat_';
    todos('input[name="modo"]').forEach((e) => { e.checked = e.value === almacen.modoToken(); });
    $('con-llave').hidden = !(hay || almacen.leer(CLAVE.repo) || almacen.leer(CLAVE.resultado));
    $('borrar-llave').hidden = !hay;
    for (const x of ['llave', 'todo']) confirmar(x, false);
  }

  function fallosDeCampo(errores) {
    const campos = new Map(errores.map((e) => [e.campo, e.texto]));
    for (const p of todos('.fallo')) {
      const campo = p.id.slice(2), t = campos.get(campo);
      p.hidden = !t;
      p.textContent = t || '';
      const el = $(campo);
      if (el) { if (t) el.setAttribute('aria-invalid', 'true'); else el.removeAttribute('aria-invalid'); }
    }
    if (!errores.length) return;
    const primero = $('f-' + errores[0].campo);
    const plegada = primero && primero.closest('details');
    if (plegada) plegada.open = true;
    const el = $(errores[0].campo);
    if (el && el.focus && el.tagName === 'INPUT') el.focus(); else if (primero && primero.scrollIntoView) primero.scrollIntoView({block: 'center'});
  }

  async function guardarAjustes(ev) {
    ev.preventDefault();
    const repo = V.limpiarRepo($('repo').value), escrita = V.limpiarToken($('token').value);
    const modo = (todos('input[name="modo"]').find((e) => e.checked) || {}).value;
    const token = escrita || almacen.token();
    const errores = [];
    if (!repo) errores.push({campo: 'repo', texto: 'Escríbelo como usuario/repositorio.'});
    if (!token) errores.push({campo: 'token', texto: 'Pega aquí la llave de GitHub.'});
    fallosDeCampo(errores);
    if (errores.length) return;
    const boton = $('guardar-ajustes');
    boton.disabled = true;
    boton.textContent = 'Comprobando…';
    quitarMensaje();
    try {
      const gh = V.crearGitHub({repo, token});
      let fallo = null;
      try {
        await gh.rama();
        await gh.busquedas();
      } catch (e) { fallo = e; }
      // GitHub dice que esa llave no vale: si es nueva no se guarda, y la que hubiera se queda como estaba
      if (fallo && fallo.tipo === 'llave' && escrita) {
        fallosDeCampo([{campo: 'token', texto: 'GitHub no reconoce esta llave: ha caducado, se ha anulado o está mal copiada. No la he guardado.'}]);
        return;
      }
      almacen.poner(CLAVE.repo, repo);
      if (!almacen.guardarToken(token, modo)) {
        mostrarFallo(new V.ErrorGitHub('disco', 'El navegador no deja guardar datos en esta página (¿modo privado?).'), 'No se ha podido guardar');
        return;
      }
      $('token').value = '';
      guardadas = null;
      pintarAjustes();
      if (!fallo) {
        mensaje('bien', 'Conectado', 'La llave funciona y puede leer los resultados.', irA('buscar'), irA('guardadas'));
      } else if (fallo.tipo === 'no_existe' && fallo.para === 'leer') {
        mensaje('aviso', 'Guardado, pero todavía no hay resultados', fallo.message, irA('buscar'));
      } else {
        mostrarFallo(fallo, 'Guardado, pero no he podido comprobarlo');
      }
    } finally {
      boton.disabled = false;
      boton.textContent = 'Guardar y comprobar';
    }
  }

  // Borrar algo tiene dos pasos: el botón enseña la pregunta y solo la respuesta borra
  function confirmar(que, abrirlo) {
    $('confirmar-' + que).hidden = !abrirlo;
    $('borrar-' + que).setAttribute('aria-expanded', String(!!abrirlo));
    if (abrirlo) $('no-' + que).focus();
  }
  function borrarLlave() {
    almacen.borrarToken();
    guardadas = null;
    pintarAjustes();
    mensaje('bien', 'Llave borrada', 'Pega la nueva cuando la tengas.');
    $('token').focus();
  }
  function borrarTodo() {
    if (espera) dejarDeEsperar(true);
    almacen.borrarTodo();
    excluidas = [];
    coche = V.cocheSano(null);
    actual = guardadas = null;
    pintarAjustes();
    mensaje('bien', 'Borrado', 'En este dispositivo ya no queda nada guardado.');
  }

  // ------------------------------------------------------------ formulario

  const CASILLAS = ['maleta', 'cambiar_aeropuerto', 'codigo_compartido', 'sumar_iberia'];
  const TEXTOS = ['fecha_ida', 'fecha_vuelta', 'adultos', 'horas_max', 'horas_min', 'horas_cambio'];
  const GRUPOS = {destinos: 'houston', pasarelas: 'pasarela', mercados: 'mercado'};
  const elegido = (nombre) => (todos(`input[name="${nombre}"]`).find((e) => e.checked) || {}).value;

  function chapa(nombre, valor, texto, marcada, alCambiar) {
    return h('label', null, h('input', {type: 'checkbox', name: nombre, value: valor, checked: marcada, onchange: alCambiar}), h('span', null, texto));
  }
  function pintarFormulario() {
    llenar($('houston'), Object.entries(V.HOUSTON).map(([c, n]) => chapa('houston', c, `${c} (${n})`, true)));
    llenar($('pasarelas'), Object.entries(V.PASARELAS).map(([c, [n, si]]) => chapa('pasarela', c, n, si)));
    llenar($('mercados'), Object.entries(V.MERCADOS).map(([c, n]) => chapa('mercado', c, n, true)));
    pintarAerolineas();
    const d = new Date();
    d.setDate(d.getDate() + 30);
    $('fecha_ida').value = V.hoyLocal(d);
    $('fecha_ida').min = $('fecha_vuelta').min = V.hoyLocal();
    const f = almacen.leerJson(CLAVE.form);
    if (V.esObjeto(f)) {
      for (const c of TEXTOS) if (['string', 'number'].includes(typeof f[c]) && f[c] !== '') $(c).value = String(f[c]).slice(0, 12);
      for (const c of CASILLAS) if (typeof f[c] === 'boolean') $(c).checked = f[c];
      for (const [clave, nombre] of Object.entries(GRUPOS)) {
        if (Array.isArray(f[clave]) && f[clave].length) todos(`input[name="${nombre}"]`).forEach((e) => { e.checked = f[clave].includes(e.value); });
      }
      if (['ambos', 'ida', 'vuelta'].includes(f.tramos)) todos('input[name="tramos"]').forEach((e) => { e.checked = e.value === f.tramos; });
    }
    cambiarTramos();
    cambiarDestino();
  }
  function pintarAerolineas() {
    llenar($('aerolineas'), V.AEROLINEAS.map((a) => chapa('aerolinea', a, a, !V.estaExcluida(a, excluidas), (ev) => excluir(a, !ev.target.checked))));
  }
  function excluir(nombre, quitar) {
    excluidas = quitar ? V.excluidasSanas([...excluidas, nombre]) : excluidas.filter((x) => !V.mismoNombre(nombre, x));
    almacen.ponerJson(CLAVE.excluir, excluidas);
    todos('input[name="aerolinea"]').forEach((e) => { e.checked = !V.estaExcluida(e.value, excluidas); });
  }
  function cambiarTramos() {
    const t = elegido('tramos');
    $('caja-ida').hidden = t === 'vuelta';
    $('caja-vuelta').hidden = t === 'ida';
  }
  function cambiarDestino() {
    const otro = elegido('destino') === 'otro';
    $('otro-caja').hidden = !otro;
    $('houston-caja').hidden = otro;
  }
  function leerFormulario() {
    const f = {tramos: elegido('tramos'), destino: elegido('destino'), otro_destino: $('otro_destino').value, excluir_aerolineas: excluidas};
    for (const c of TEXTOS) f[c] = $(c).value;
    for (const c of CASILLAS) f[c] = $(c).checked;
    for (const [clave, nombre] of Object.entries(GRUPOS)) f[clave] = todos(`input[name="${nombre}"]`).filter((e) => e.checked).map((e) => e.value);
    return f;
  }
  // Se recuerda todo menos el otro destino, que es para una búsqueda suelta
  function guardarFormulario() {
    const {destino, otro_destino, excluir_aerolineas, ...f} = leerFormulario();
    almacen.ponerJson(CLAVE.form, f);
  }

  // ------------------------------------------------------------ buscar y esperar

  async function buscar(ev) {
    ev.preventDefault();
    if (espera) return;
    quitarMensaje();
    const {errores, peticion} = V.validar(leerFormulario(), V.hoyLocal());
    fallosDeCampo(errores);
    if (errores.length) return;
    guardarFormulario();
    if (!conectado()) {
      mensaje('aviso', 'Falta conectar con GitHub', 'Escribe tu repositorio y tu llave. El formulario se queda como lo has dejado.');
      ir('ajustes');
      return;
    }
    const id = V.nuevoId();
    $('boton').disabled = true;
    almacen.ponerJson(CLAVE.pendiente, {id, desde: Date.now()});
    verProgreso('Enviando la búsqueda a GitHub', '');
    try {
      await github().lanzar(id, peticion);
    } catch (e) {
      // sin respuesta no se sabe si llegó: se mira en GitHub en vez de lanzarla dos veces
      if (!(e.tipo === 'red' || e.tipo === 'github')) {
        terminarEspera(true);
        mostrarFallo(e, 'La búsqueda no ha salido');
        return;
      }
    }
    esperar(id, Date.now());
  }

  function verProgreso(texto, url) {
    $('progreso').hidden = false;
    if ($('fase').textContent !== texto) $('fase').textContent = texto; // solo lo lee en voz alta si cambia
    $('enlace-run').hidden = !url;
    if (url) $('enlace-run').setAttribute('href', url);
  }
  function terminarEspera(olvidar) {
    if (espera) { espera.viva = false; clearInterval(espera.reloj); espera.despertar(); }
    espera = null;
    if (olvidar) almacen.poner(CLAVE.pendiente, null);
    $('progreso').hidden = true;
    $('progreso').classList.remove('corte');
    $('segundos').textContent = '';
    $('seguir-esperando').hidden = true;
    $('boton').disabled = false;
  }
  function dejarDeEsperar(callado) {
    terminarEspera(true);
    if (callado !== true) mensaje('aviso', 'He dejado de esperar', 'La búsqueda sigue en GitHub. Cuando acabe, la tendrás en Guardadas.', irA('guardadas'));
  }

  async function esperar(id, inicio) {
    const e = {id, viva: true, despertar: () => {}};
    espera = e;
    $('boton').disabled = true;
    $('seguir-esperando').hidden = true;
    const contar = () => {
      const seg = Math.max(0, Math.round((Date.now() - inicio) / 1000));
      $('segundos').textContent = seg < 60 ? `${seg} s` : `${Math.floor(seg / 60)} min ${seg % 60} s`;
      $('barra').value = Math.min(95, 3 + (92 * seg) / 120);
    };
    verProgreso('Esperando a que GitHub empiece', '');
    contar();
    e.reloj = setInterval(contar, 1000);
    try {
      const estado = await V.esperarResultado({gh: github(), id, inicio, sigue: () => e.viva,
        avisar: (a) => { if (e.viva) { verProgreso(a.texto, a.url); $('progreso').classList.toggle('corte', !!a.corte); } },
        dormir: (ms) => new Promise((ok) => { const t = setTimeout(ok, ms); e.despertar = () => { clearTimeout(t); ok(); }; })});
      if (!estado || !e.viva) return;
      terminarEspera(true);
      ponerResultado(id, estado);
      ir('resultado');
    } catch (error) {
      if (!e.viva) return;
      const retomable = error.retomable;
      terminarEspera(!retomable);
      if (retomable) {
        verProgreso(error.message, '');
        $('seguir-esperando').hidden = false;
      } else {
        mostrarFallo(error, 'No tengo el resultado');
      }
    }
  }
  // Al volver a la página, seguir con la búsqueda que se quedó a medias
  function retomar() {
    const p = almacen.leerJson(CLAVE.pendiente);
    if (espera || !V.esObjeto(p) || !V.idValido(p.id) || !conectado()) return;
    const desde = V.cifra(p.desde) || 0;
    if (Date.now() - desde > V.LIMITE_ESPERA) { almacen.poner(CLAVE.pendiente, null); return; }
    esperar(p.id, desde);
  }

  function ponerResultado(id, estado) {
    actual = {id, estado, delDispositivo: false};
    filtros = {horas: null, sentido: null, visibles: 3};
    guardadas = null;
    // el último, para verlo sin conexión. Si no cabe, no pasa nada: sigue en GitHub
    almacen.poner(CLAVE.resultado, null);
    almacen.ponerJson(CLAVE.resultado, {id, estado});
  }

  // ------------------------------------------------------------ resultado

  const dias = (p) => (p.fecha_ida && p.fecha_vuelta ? `${fmtFecha(p.fecha_ida)} a ${fmtFecha(p.fecha_vuelta)}`
    : p.fecha_ida ? `ida el ${fmtFecha(p.fecha_ida)}` : p.fecha_vuelta ? `vuelta el ${fmtFecha(p.fecha_vuelta)}` : '');

  function pintarAviso(a) {
    return h('div', {class: `aviso ${a.nivel}`, id: 'aviso-motor'}, h('strong', null, a.titulo), h('p', null, a.texto),
      a.cuentas.length ? h('ul', {class: 'cuentas'}, a.cuentas.map((c) => h('li', null, c))) : null);
  }

  function pintarResultado() {
    const caja = $('caja-resultado');
    if (!actual) {
      llenar(caja, h('div', {class: 'vacio'}, h('p', null, 'Aquí saldrán los vuelos de tu última búsqueda.'), h('p', null, irA('buscar'), ' ', irA('guardadas'))));
      return;
    }
    try {
      pintarEstado(caja, actual.estado);
    } catch (_) {
      llenar(caja, pintarAviso({nivel: 'error', titulo: 'Esta búsqueda no se puede enseñar', texto: 'El archivo no tiene la forma que esperaba.', cuentas: []}));
    }
  }

  function pintarEstado(caja, estado) {
    const res = V.esObjeto(estado.resultado) ? estado.resultado : null;
    const p = [res && res.peticion, estado.peticion].find(V.esObjeto) || {};
    const destino = V.texto(res && res.destino, 40) || V.texto(estado.destino, 40) || V.lista(p.destinos).join('/');
    const aviso = V.avisoDe(estado);
    const fallos = V.lista(estado.errores).map((x) => V.texto(x, 300)).filter(Boolean);
    const cabeza = h('p', {class: 'viaje'}, destino ? h('b', null, `Madrid – ${destino}`) : null, destino && dias(p) ? ', ' : null, dias(p),
      h('small', null, [estado.fecha_busqueda ? `Buscado el ${V.fmtMomento(estado.fecha_busqueda)}.` : '',
        actual.delDispositivo ? 'Guardado en este dispositivo.' : ''].filter(Boolean).join(' ')));
    const avisos = V.lista(estado.avisos).map((x) => V.texto(x, 400)).filter(Boolean);
    const listaFallos = fallos.length ? plegado(`Ver los fallos (${fallos.length})`, null, h('ul', {class: 'fallos'}, fallos.map((x) => h('li', null, x)))) : null;
    llenar(caja, cabeza, aviso ? pintarAviso(aviso) : null, avisos.map((x) => h('p', {class: 'aviso aviso-suave'}, x)));
    if (!res || !(V.esObjeto(res.ida) || V.esObjeto(res.vuelta))) {
      montar(caja, null, [h('p', {class: 'separado'}, h('a', {href: '#buscar', class: 'secundario'}, 'Volver a buscar')), listaFallos]);
      return;
    }
    const max = Math.max(V.cifra(p.horas_max) || 12, 1), min = Math.min(V.cifra(p.horas_min) || 0, max);
    if (filtros.horas === null || filtros.horas > max) filtros.horas = max;
    if (!filtros.sentido || !V.esObjeto(res[filtros.sentido])) filtros.sentido = V.esObjeto(res.ida) ? 'ida' : 'vuelta';
    const ctx = {res, p, moneda: V.texto(p.moneda, 3) || 'EUR', max, min};
    const precio = h('div', {id: 'precio'}), pestanas = h('div', {id: 'sentidos'}), opciones = h('div', {id: 'opciones'}), ciudades = h('div', {id: 'ciudades'});
    const titulo = h('span', {id: 'filtro-titulo'}), nota = h('p', {class: 'nota', id: 'filtro-nota'});
    ctx.dibujar = () => dibujar(ctx, {precio, pestanas, opciones, ciudades, titulo, nota});
    montar(caja, null, [precio, pestanas, pintarFiltros(ctx, titulo, nota), opciones, ciudades, pintarCoche(ctx), listaFallos]);
    ctx.dibujar();
  }

  function pintarFiltros(ctx, titulo, nota) {
    const valor = h('output', {for: 'filtro-escala'}, fmtHoras(filtros.horas));
    const barra = h('input', {type: 'range', id: 'filtro-escala', min: ctx.min, max: ctx.max, step: 0.5, oninput: (ev) => {
      filtros.horas = Number(ev.target.value);
      filtros.visibles = 3;
      valor.textContent = fmtHoras(filtros.horas);
      ctx.dibujar();
    }});
    barra.value = filtros.horas;
    const noBuscadas = V.excluidasSanas(ctx.p.excluir_aerolineas);
    const aerolineas = V.aerolineasDe(ctx.res, excluidas).map((a) => chapa('filtro-aerolinea', a.nombre,
      a.desde === null ? a.nombre : `${a.nombre}, desde ${fmtPrecio(a.desde, ctx.moneda)}`, !V.estaExcluida(a.nombre, excluidas), (ev) => {
        excluir(a.nombre, !ev.target.checked);
        ctx.sinBuscar = ev.target.checked && V.estaExcluida(a.nombre, noBuscadas) ? a.nombre : '';
        filtros.visibles = 3;
        ctx.dibujar();
      }));
    return h('details', {class: 'plegado', id: 'filtros'}, h('summary', null, titulo),
      h('div', {class: 'campo'}, h('label', {for: 'filtro-escala'}, 'Escala máxima: ', valor), barra),
      h('fieldset', {class: 'campo'}, h('legend', null, 'Aerolíneas del vuelo interno'), h('div', {class: 'chapas'}, aerolineas)), nota);
  }

  function dibujar(ctx, en) {
    const {res, p, moneda} = ctx;
    const f = V.filtrar(res, filtros.horas, excluidas);
    const d = f[filtros.sentido];
    const quitadas = V.aerolineasDe(res, []).filter((a) => V.estaExcluida(a.nombre, excluidas)).length;
    const filtrado = filtros.horas < ctx.max || quitadas > 0;
    // el precio
    const que = p.sumar_iberia ? 'vuelo interno e Iberia' : 'solo el vuelo interno';
    const para = [que, V.cifra(p.adultos) > 1 ? `${p.adultos} adultos` : '', p.maleta ? 'con maleta' : 'sin maleta'].filter(Boolean).join(', ');
    const ambos = f.ida && f.vuelta;
    const mejor = ambos ? f.total : d.opciones[0] ? d.opciones[0].total : null;
    llenar(en.precio, mejor === null ? null : h('p', {class: 'mejor-precio'}, h('b', null, fmtPrecio(mejor, moneda)),
      h('span', null, ambos ? 'ida y vuelta' : f.ida ? 'la ida' : 'la vuelta', h('small', null, para))));
    // ida y vuelta
    llenar(en.pestanas, ambos ? h('div', {class: 'segmentos', role: 'group', 'aria-label': 'Sentido'}, ['ida', 'vuelta'].map((x) => {
      const o = f[x].opciones[0];
      return h('button', {type: 'button', 'aria-pressed': String(filtros.sentido === x), onclick: () => { filtros.sentido = x; filtros.visibles = 3; ctx.dibujar(); }},
        x === 'ida' ? 'Ida' : 'Vuelta', ' ', h('b', null, o ? fmtPrecio(o.total, moneda) : '—'));
    })) : null);
    // filtros
    en.titulo.textContent = filtrado ? `Filtros: hasta ${fmtHoras(filtros.horas)}${quitadas ? `, sin ${plural(quitadas, 'aerolínea', 'aerolíneas')}` : ''}` : 'Filtrar por escala y aerolínea';
    const recorte = d.recortado && filtrado ? ` De esta búsqueda se guardaron ${d.guardadas} de las ${d.total} combinaciones: con filtros puede faltar alguna.` : '';
    en.nota.textContent = `Se ven ${d.opciones.length} de ${d.sanas} opciones.${ctx.sinBuscar ? ` ${ctx.sinBuscar} no se buscó: vuelve a buscar para ver sus vuelos.` : ''}`;
    // los vuelos
    const visibles = d.opciones.slice(0, filtros.visibles), quedan = d.opciones.length - visibles.length;
    llenar(en.opciones,
      recorte ? h('p', {class: 'nota', id: 'aviso-recorte'}, recorte.trim()) : null,
      visibles.map((o, i) => tarjeta(ctx, o, i === 0)),
      quedan > 0 ? h('button', {type: 'button', class: 'secundario mas', onclick: () => { filtros.visibles += 10; ctx.dibujar(); }},
        `Ver ${Math.min(10, quedan)} más de ${quedan}`) : null,
      d.opciones.length ? null : sinOpciones(d, filtrado),
      d.sinDatos.length ? h('p', {class: 'aviso'}, `Google no ha contestado sobre ${ciudades(d.sinDatos)}: puede que sí haya vuelo.`) : null,
      d.sinIberia.length ? h('p', {class: 'nota'}, `Sin vuelo directo de Iberia ese día: ${ciudades(d.sinIberia)}.`) : null);
    llenar(en.ciudades, d.porCiudad.length > 1 ? plegado('Mejor precio por ciudad', null, h('table', null,
      h('thead', null, h('tr', null, h('th', null, 'Enlace en'), h('th', {class: 'num'}, 'Escala'), h('th', {class: 'num'}, 'Precio'))),
      h('tbody', null, d.porCiudad.map((o) => h('tr', null, h('td', null, ciudadDe(o)), h('td', {class: 'num'}, fmtEspera(o.espera_min)),
        h('td', {class: 'num'}, h('b', null, fmtPrecio(o.total, moneda)))))))) : null);
  }
  const ciudadDe = (o) => V.texto(o.ciudad, 40) || V.texto(o.pasarela, 4);
  const ciudades = (codigos) => codigos.map((c) => (Object.prototype.hasOwnProperty.call(V.PASARELAS, c) ? V.PASARELAS[c][0] : c)).join(', ');

  function sinOpciones(d, filtrado) {
    if (filtrado && d.sanas) return h('p', {class: 'vacio'}, 'Con estos filtros no queda ninguna opción. Sube la escala máxima o vuelve a marcar aerolíneas.');
    if (d.sinDatos.length) return h('p', {class: 'vacio'}, 'No se sabe si hay combinaciones: faltan respuestas de Google. Repite la búsqueda dentro de un rato.');
    return h('p', {class: 'vacio'}, 'No hay combinaciones con estas condiciones. Prueba con más ciudades o con una escala más larga.');
  }

  // ------------------------------------------------------------ una opción

  function linea(v) {
    const dia = Math.round((Date.parse(v.llegada.slice(0, 10)) - Date.parse(v.salida.slice(0, 10))) / 864e5);
    return h('span', {class: 'tramo'}, h('span', {class: 'dia'}, fmtFecha(v.salida).split(' ').slice(0, 2).join(' ')),
      h('span', {class: 'horas'}, h('b', null, fmtHora(v.salida)), ` ${V.texto(v.origen, 4)} – ${V.texto(v.destino, 4)} `, h('b', null, fmtHora(v.llegada)),
        dia > 0 ? h('sup', {title: 'Llega otro día'}, `+${dia}`) : null),
      h('span', {class: 'quien'}, v.aerolineas.map(String).join(', ')));
  }

  function tarjeta(ctx, o, mejor) {
    const {res, p, moneda} = ctx;
    const ida = o.sentido ? o.sentido !== 'vuelta' : filtros.sentido === 'ida';
    const cambio = o.cambio_aeropuerto && o.aeropuerto_conexion
      ? (ida ? `sales de ${V.texto(o.aeropuerto_conexion, 4)}` : `llegas a ${V.texto(o.aeropuerto_conexion, 4)} y sales de ${V.texto(o.pasarela, 4)}`) : '';
    const escala = h('span', {class: `escala${o.cambio_aeropuerto ? ' cambia' : ''}`},
      [`Escala ${fmtEspera(o.espera_min)}`, V.cifra(o.noches) > 0 ? plural(o.noches, 'noche', 'noches') : '', cambio].filter(Boolean).join(', '));
    const cuerpo = h('div', {class: 'opcion-cuerpo'});
    const caja = h('details', {class: `opcion${mejor ? ' mejor' : ''}`, ontoggle: () => {
      if (caja.open && !cuerpo.firstChild) montar(cuerpo, null, detalle(res, p, o, moneda)); // se hace al abrirla: puede haber cientos
    }}, h('summary', null,
      h('span', {class: 'opcion-cabeza'}, h('b', {class: 'precio'}, fmtPrecio(o.total, moneda)), h('span', {class: 'via'}, `por ${ciudadDe(o)}`)),
      ida ? [linea(o.iberia), escala, linea(o.domestico)] : [linea(o.domestico), escala, linea(o.iberia)]), cuerpo);
    return caja;
  }

  function detalle(res, p, o, moneda) {
    const e = V.enlacesDe(res, o), d = o.domestico;
    const paises = Object.entries(V.esObjeto(d.precios_mercado) ? d.precios_mercado : {}).filter(([, x]) => V.cifra(x) !== null).sort((a, b) => a[1] - b[1]);
    const ajena = o.iberia.aerolineas.length && o.iberia.aerolineas.every((a) => !/iberia/i.test(a));
    const numeros = [...V.lista(o.iberia.numeros), ...V.lista(d.numeros)].map((x) => V.texto(x, 12)).filter(Boolean);
    return [
      e.principal ? enlace(e.principal.url, `${/google|skyscanner|kayak|momondo|kiwi/i.test(e.principal.nombre) ? 'Ver y comprar' : 'Comprar'} en ${e.principal.nombre}`, 'principal') : null,
      e.otras.length || e.iberia.length ? h('details', {class: 'mas-webs'}, h('summary', {class: 'secundario'}, 'Más webs'),
        h('ul', {class: 'webs'}, e.otras.map((x) => h('li', null, enlace(x.url, x.nombre))),
          e.iberia.map((x) => h('li', null, enlace(x.url, /iberia/i.test(x.nombre) ? x.nombre : `Iberia en ${x.nombre}`))))) : null,
      h('dl', null,
        numeros.length ? [h('dt', null, 'Números'), h('dd', null, numeros.join(' y '))] : null,
        h('dt', null, 'Precio'), h('dd', null, `Vuelo interno, ${fmtPrecio(V.cifra(o.precio_domestico), moneda)}`,
          p.sumar_iberia ? `. Iberia, ${fmtPrecio(V.cifra(o.precio_iberia), moneda)}` : '',
          V.cifra(d.maleta_estimada) ? `. Incluye ${fmtPrecio(d.maleta_estimada, moneda)} de maleta, que es una estimación: compruébalo al comprar` : '', '.'),
        paises.length > 1 ? [h('dt', null, 'Por países'), h('dd', null, h('ul', {class: 'paises'}, paises.map(([m, x], i) =>
          h('li', {class: i === 0 ? 'mejor' : null}, `${Object.prototype.hasOwnProperty.call(V.MERCADOS, m) ? V.MERCADOS[m] : m} `, h('b', null, fmtPrecio(x, moneda))))))] : null,
        h('dt', null, 'Equipaje'), h('dd', null, equipaje(o.iberia), equipaje(d))),
      V.equipajeDe(d.aerolineas) && V.equipajeDe(d.aerolineas).menosQueIberia
        ? h('p', {class: 'aviso'}, `${V.equipajeDe(d.aerolineas).nombre} solo admite ${V.equipajeDe(d.aerolineas).kg} kg por maleta; Iberia, 23 kg.`) : null,
      ajena ? h('p', {class: 'aviso'}, `El vuelo transatlántico lo opera ${o.iberia.aerolineas.join(', ')} (código compartido).`) : null,
    ];
  }
  function equipaje(v) {
    const e = V.equipajeDe(v.aerolineas);
    if (!e) return h('p', null, `${v.aerolineas.join(', ')}: míralo en su web.`);
    return h('p', null, h('b', null, e.nombre), `: facturada hasta ${e.kg} kg y ${e.cm}; de mano, ${e.mano}. ${e.nota ? e.nota + ' ' : ''}`, enlace(e.url, 'Normas'));
  }

  // ------------------------------------------------------------ coche de alquiler

  function pintarCoche(ctx) {
    const viajes = h('div', {id: 'coche-viajes'});
    const pintar = () => {
      const x = V.viajesCoche(ctx.res, coche);
      if (x) llenar(viajes, x.sinVuelo.map((y) => h('p', {class: 'nota'}, porQueSinVuelo(y))), x.viajes.map((v) => viajeCoche(ctx, v)));
    };
    if (!V.viajesCoche(ctx.res, coche)) return null;
    const cambiar = (k) => (ev) => {
      const n = Number(String(ev.target.value).replace(',', '.'));
      coche = V.cocheSano({...coche, [k]: k === 'zona' ? ev.target.value : ev.target.value.trim() === '' ? NaN : n});
      ev.target.value = coche[k]; // si no valía, vuelve al típico
      almacen.ponerJson(CLAVE.coche, coche);
      pintar();
    };
    const campo = ([k, t, min, max]) => h('div', {class: 'campo'}, h('label', {for: 'coche-' + k}, t),
      h('input', {id: 'coche-' + k, type: 'number', min, max, step: 'any', inputmode: 'decimal', value: coche[k], onchange: cambiar(k)}));
    const caja = plegado('Ir en coche entre Dallas y Houston', {id: 'coche'});
    const montarlo = () => {
      const [edad, ...resto] = V.COCHE_CAMPOS;
      montar(caja, null, [
        h('div', {class: 'dos'},
          h('div', {class: 'campo'}, h('label', {for: 'coche-zona'}, 'Zona (para el mapa)'),
            h('input', {id: 'coche-zona', type: 'text', maxlength: 80, autocomplete: 'off', placeholder: 'Barrio o calle de Houston', value: coche.zona, onchange: cambiar('zona')})),
          campo(edad)),
        h('p', {class: 'nota'}, 'La zona se guarda solo en este dispositivo.'), viajes,
        plegado('Ajustar la estimación', null, h('p', {class: 'nota'}, 'Son precios típicos, no reales. El de verdad está en cada web.'), h('div', {class: 'dos'}, resto.map(campo)),
          h('button', {type: 'button', class: 'secundario', onclick: () => {
            coche = V.cocheSano({zona: coche.zona, edad: coche.edad});
            almacen.ponerJson(CLAVE.coche, coche);
            for (const [k] of resto) $('coche-' + k).value = coche[k];
            pintar();
          }}, 'Volver a los valores típicos')),
        h('p', {class: 'nota'}, 'El precio es por coche, no por persona. Hace falta el carné español y conviene el permiso internacional.'),
      ]);
      pintar();
    };
    let hecho = false;
    caja.addEventListener('toggle', () => { if (caja.open && !hecho) { hecho = true; montarlo(); } });
    return caja;
  }

  function porQueSinVuelo({sentido, porque}) {
    const cual = sentido === 'ida' ? 'la ida' : 'la vuelta';
    return {
      antigua: `Esta búsqueda es antigua y no guarda los horarios de Iberia en Dallas para ${cual}. Las horas son orientativas.`,
      sin_datos: `Google no ha contestado sobre Dallas para ${cual}. Las horas son orientativas.`,
      no_hay: `Iberia no vuela directo a Dallas ese día para ${cual}. Las horas son orientativas.`,
      no_buscada: `Dallas no estaba marcada en la búsqueda para ${cual}. Las horas son orientativas.`,
    }[porque];
  }

  function viajeCoche(ctx, v) {
    const ida = v.sentido === 'ida', ib = v.iberia;
    const webs = V.enlacesCoche(v, coche);
    const numero = ib ? V.lista(ib.numeros).map((x) => V.texto(x, 12)).join(', ') : '';
    const cuando = (iso) => `el ${fmtFecha(iso)} a las ${fmtHora(iso)}`;
    const historia = !ib ? null : ida
      ? `Iberia ${numero} aterriza en Dallas ${cuando(ib.llegada)}. Coges el coche hacia las ${fmtHora(v.recogida)} y llegas a Houston hacia las ${fmtHora(v.llega)}.`
      : `Iberia ${numero} sale de Dallas ${cuando(ib.salida)}. Devuelves el coche a las ${fmtHora(v.entrega)}, tres horas antes.`;
    const movida = !v.movida ? '' : ida ? ' A esa hora las oficinas de barrio están cerradas.' : ' Más tarde no llegarías, y antes las oficinas de barrio están cerradas.';
    return h('section', {class: 'viaje-coche'}, h('h4', null, `${ida ? 'Ida, de Dallas a Houston' : 'Vuelta, de Houston a Dallas'}`),
      historia ? h('p', null, historia) : null,
      h('p', null, ida ? `Lo dejas ${cuando(v.entrega)}.` : `Lo recoges ${cuando(v.recogida)}.`, movida, ' Son ', h('b', null, plural(v.dias, 'día', 'días')), ` de alquiler (${v.horas} h).`),
      h('p', {class: 'coche-precio'}, h('b', null, `Unos ${fmtPrecio(V.costeCoche(coche, v.dias, !ida, true).eur, 'EUR')}`), ' reservando desde España, o ',
        h('b', null, fmtPrecio(V.costeCoche(coche, v.dias, !ida, false).eur, 'EUR')), ' con el seguro en el mostrador. Es una estimación con todo incluido.'),
      enlace(webs[0].url, `Ver precios en ${webs[0].nombre}`, 'principal'),
      h('details', {class: 'mas-webs'}, h('summary', {class: 'secundario'}, 'Más webs y mapas'),
        h('ul', {class: 'webs'}, V.mapasCoche(coche).map((x) => h('li', null, enlace(x.url, x.nombre))),
          webs.slice(1).map((x) => h('li', null, enlace(x.url, x.nombre), h('small', null, x.aMano ? 'hay que rellenarla a mano' : `${ida ? 'se deja en' : 'se recoge en'} ${x.donde}`))))));
  }

  // ------------------------------------------------------------ búsquedas guardadas

  async function cargarGuardadas(forzar) {
    const caja = $('caja-guardadas');
    if (!conectado()) {
      llenar(caja, h('div', {class: 'vacio'}, h('p', null, 'Conecta con GitHub para ver tus búsquedas.'), h('p', null, irA('ajustes'))));
      return;
    }
    if (!forzar && guardadas && Date.now() - guardadas.cuando < 60000) return;
    llenar(caja, h('p', {class: 'nota', role: 'status'}, 'Cargando tus búsquedas…'));
    try {
      guardadas = {cuando: Date.now(), grupos: V.agrupar(await github().busquedas())};
      pintarGuardadas(caja);
    } catch (e) {
      guardadas = null;
      llenar(caja, h('div', {class: 'vacio'}, h('p', null, e.tipo === 'red' ? 'Sin conexión no puedo leer la lista. El último resultado sí lo tienes guardado.' : e.message || 'No se ha podido leer la lista.'),
        h('p', null, h('button', {type: 'button', class: 'secundario', onclick: () => cargarGuardadas(true)}, 'Reintentar'), ' ', e.temporal ? irA('buscar') : irA('ajustes'))));
    }
  }

  function pintarGuardadas(caja) {
    const {grupos} = guardadas;
    llenar(caja, grupos.length ? null : h('p', {class: 'vacio'}, 'Todavía no hay ninguna búsqueda guardada.'), grupos.map(grupoGuardado),
      h('p', null, h('button', {type: 'button', class: 'secundario', onclick: () => cargarGuardadas(true)}, 'Actualizar')));
  }

  function grupoGuardado(g) {
    const quien = [g.adultos ? plural(g.adultos, 'adulto', 'adultos') : '', g.maleta === null ? '' : g.maleta ? 'con maleta' : 'sin maleta',
      g.sumar_iberia ? 'con Iberia sumado' : ''].filter(Boolean).join(', ');
    return h('section', {class: 'grupo'}, h('h3', null, g.conViaje ? `Madrid – ${g.destino || '¿?'}` : 'Sin datos del viaje'),
      g.conViaje ? h('p', {class: 'nota'}, dias({fecha_ida: g.ida, fecha_vuelta: g.vuelta}), quien ? `; ${quien}` : '', '.') : null,
      graficoPrecios(g),
      h('ul', {class: 'busquedas'}, g.busquedas.map((b) => h('li', null, h('button', {type: 'button', onclick: (ev) => abrirGuardada(b.id, ev.currentTarget)},
        h('span', null, b.fecha ? V.fmtMomento(b.fecha) : b.id, b.horas_max ? h('small', null, `escala hasta ${fmtHoras(b.horas_max)}`) : null),
        b.precio !== null ? h('b', null, fmtPrecio(b.precio, b.moneda))
          : h('small', null, (Object.prototype.hasOwnProperty.call(V.ESTADOS, b.estado) && V.ESTADOS[b.estado]) || (b.estado === 'terminado' ? 'Sin combinación completa' : 'Abrir')))))));
  }

  async function abrirGuardada(id, boton) {
    quitarMensaje();
    if (boton) { boton.disabled = true; boton.setAttribute('aria-busy', 'true'); }
    try {
      const estado = await github().resultado(id);
      if (!estado) throw new V.ErrorGitHub('no_existe', 'Esa búsqueda ya no está guardada en GitHub.');
      const lista = guardadas;
      ponerResultado(id, estado);
      guardadas = lista;
      ir('resultado');
    } catch (e) {
      mostrarFallo(e, 'No he podido abrirla');
    } finally {
      if (boton) { boton.disabled = false; boton.removeAttribute('aria-busy'); }
    }
  }

  // Evolución del mejor precio: un punto por búsqueda. Al tocar uno, debajo dice cuál es.
  function graficoPrecios(g) {
    const d = V.grafico(g.serie);
    if (!d) return null;
    const pie = h('p', {class: 'grafico-pie', role: 'status'});
    const contar = (p) => { pie.textContent = `${V.fmtMomento(p.fecha)}: ${fmtPrecio(p.precio, g.moneda)}${p.horas_max ? `, escala hasta ${fmtHoras(p.horas_max)}` : ''}${p.minimo ? '. El más bajo' : ''}.`; };
    const n = d.puntos.length, ultimo = d.puntos[n - 1];
    const resumen = `Mejor precio en ${n} búsquedas: de ${fmtPrecio(d.puntos[0].precio, g.moneda)} a ${fmtPrecio(ultimo.precio, g.moneda)}. El más bajo, ${fmtPrecio(d.min, g.moneda)}.`;
    pie.textContent = resumen;
    const svg = s('svg', {viewBox: `0 0 ${d.ancho} ${d.alto}`, class: 'grafico', role: 'group', 'aria-label': resumen},
      d.guias.map((x) => [s('line', {class: 'guia', x1: d.izq, x2: d.derecha, y1: x.y, y2: x.y}),
        s('text', {class: 'eje', x: d.izq - 8, y: x.y + 4, 'text-anchor': 'end'}, fmtPrecio(x.precio, g.moneda))]),
      s('path', {class: 'linea', d: d.linea}),
      d.puntos.map((p) => {
        const punto = s('g', {class: `punto${p.otra ? ' otra' : ''}${p.minimo ? ' minimo' : ''}`, tabindex: '0', role: 'button',
          'aria-label': `${V.fmtMomento(p.fecha)}, ${fmtPrecio(p.precio, g.moneda)}`, onclick: () => contar(p), onfocus: () => contar(p), onpointerenter: () => contar(p)},
        s('circle', {class: 'zona', cx: p.x, cy: p.y, r: 16}), s('circle', {class: 'marca-punto', cx: p.x, cy: p.y, r: 4.5}));
        return punto;
      }),
      s('text', {class: 'eje', x: d.izq, y: d.alto - 6}, V.fmtMomento(d.puntos[0].fecha).split(',')[0]),
      s('text', {class: 'eje', x: d.derecha, y: d.alto - 6, 'text-anchor': 'end'}, V.fmtMomento(ultimo.fecha).split(',')[0]));
    return h('figure', null, svg, pie, d.puntos.some((p) => p.otra) ? h('p', {class: 'nota'}, 'Punto hueco: se buscó con otra escala máxima, así que no es del todo comparable.') : null);
  }

  // ------------------------------------------------------------ arranque

  function iniciar() {
    almacen = V.crearAlmacen(abrir('localStorage'), abrir('sessionStorage'));
    excluidas = V.excluidasSanas(almacen.leerJson(CLAVE.excluir));
    const c = almacen.leerJson(CLAVE.coche);
    coche = V.cocheSano(c);
    const u = almacen.leerJson(CLAVE.resultado);
    actual = V.esObjeto(u) && V.idValido(u.id) && V.esObjeto(u.estado) ? {id: u.id, estado: u.estado, delDispositivo: true} : null;
    filtros = {horas: null, sentido: null, visibles: 3};
    guardadas = espera = null;
    pintarFormulario();

    $('form-ajustes').addEventListener('submit', guardarAjustes);
    $('formulario').addEventListener('submit', buscar);
    $('formulario').addEventListener('change', guardarFormulario);
    todos('input[name="tramos"]').forEach((e) => e.addEventListener('change', cambiarTramos));
    todos('input[name="destino"]').forEach((e) => e.addEventListener('change', cambiarDestino));
    for (const [que, hacer] of [['llave', borrarLlave], ['todo', borrarTodo]]) {
      $('borrar-' + que).addEventListener('click', () => confirmar(que, $('confirmar-' + que).hidden));
      $('si-' + que).addEventListener('click', hacer);
      $('no-' + que).addEventListener('click', () => { confirmar(que, false); $('borrar-' + que).focus(); });
    }
    $('dejar-de-esperar').addEventListener('click', dejarDeEsperar);
    $('seguir-esperando').addEventListener('click', () => { $('progreso').hidden = true; retomar(); });
    // al volver la conexión o la página a primer plano, se pregunta ya, sin esperar a la siguiente vuelta
    const despertar = () => { if (espera) espera.despertar(); };
    raiz.addEventListener('online', despertar);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) despertar(); });
    raiz.addEventListener('hashchange', () => { mostrarVista(vistaPedida(), true); });
    mostrarVista(vistaPedida(), false);
    retomar();
    const nav = raiz.navigator;
    if (nav && nav.serviceWorker) nav.serviceWorker.register('sw.js').catch(() => { /* sin él, la página funciona igual */ });
  }

  if (enNode) module.exports = {iniciar};
  else iniciar();
})(typeof window !== 'undefined' ? window : globalThis);
