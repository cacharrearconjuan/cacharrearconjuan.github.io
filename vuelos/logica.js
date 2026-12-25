/* Buscador de vuelos con Iberia: toda la lógica, sin nada de la página.
 *
 * Funciona igual en el navegador (window.Viajes) que en Node (require), para las pruebas.
 * La búsqueda la hace un workflow de GitHub en el repositorio que escribe el usuario, con su propia llave:
 * aquí no hay ningún repositorio, llave, dirección ni coordenada.
 */
(function (raiz) {
  'use strict';

  const API = 'https://api.github.com/repos/';
  const WORKFLOW = 'buscar-web.yml';
  const RAMA_DATOS = 'resultados'; // la rama y la carpeta donde el motor deja cada búsqueda
  const INDICE = 'indice.json';

  const PASARELAS = {
    JFK: ['Nueva York', true], BOS: ['Boston', true], ORD: ['Chicago', true], MIA: ['Miami', true],
    SFO: ['San Francisco', true], IAD: ['Washington', true], DFW: ['Dallas', true],
    ATL: ['Atlanta', false], PHL: ['Filadelfia', false], CLT: ['Charlotte', false], SEA: ['Seattle', false],
    LAX: ['Los Ángeles', false],
  };
  const HOUSTON = {IAH: 'Intercontinental', HOU: 'Hobby'};
  const MERCADOS = {ES: 'España', US: 'EE. UU.', GB: 'Reino Unido', MX: 'México', CO: 'Colombia', AR: 'Argentina', IN: 'India'};
  const AEROLINEAS = ['United', 'American', 'Delta', 'Southwest', 'JetBlue', 'Alaska', 'Frontier', 'Spirit',
    'Allegiant', 'Breeze', 'Avelo', 'Sun Country'];

  // Equipaje de la tarifa económica, según las webs de las aerolíneas (nov. 2026). Cada vuelo enlaza a las normas oficiales.
  const EQUIPAJE = {
    Iberia: {kg: 23, cm: '158 cm (largo + ancho + alto)', mano: '56 × 40 × 25 cm', url: 'https://www.iberia.com/es/equipaje/'},
    United: {kg: 23, cm: '158 cm', mano: '56 × 35 × 23 cm', nota: 'En Basic Economy no entra la maleta de mano, solo el bolso.', url: 'https://www.united.com/es/us/fly/baggage.html'},
    American: {kg: 23, cm: '158 cm', mano: '56 × 36 × 23 cm', url: 'https://www.aa.com/i18n/travel-info/baggage/baggage.jsp'},
    Delta: {kg: 23, cm: '158 cm', mano: '56 × 35 × 23 cm', url: 'https://www.delta.com/es/es/baggage/overview'},
    Southwest: {kg: 23, cm: '158 cm', mano: '61 × 41 × 25 cm', url: 'https://www.southwest.com/help/baggage'},
    JetBlue: {kg: 23, cm: '158 cm', mano: '56 × 35 × 23 cm', nota: 'En Blue Basic no entra la maleta de mano, solo el bolso.', url: 'https://www.jetblue.com/help/baggage'},
    Alaska: {kg: 23, cm: '158 cm', mano: '56 × 35 × 23 cm', url: 'https://www.alaskaair.com/content/travel-info/baggage/overview'},
    Frontier: {kg: 18, cm: '158 cm', mano: '61 × 41 × 25 cm (se paga aparte)', nota: 'Gratis solo el bolso: 36 × 46 × 20 cm.', url: 'https://www.flyfrontier.com/travel/travel-info/bag-options/'},
    Spirit: {kg: 23, cm: '158 cm', mano: '56 × 46 × 25 cm (se paga aparte)', nota: 'Gratis solo el bolso: 46 × 36 × 20 cm.', url: 'https://www.spirit.com/optional-services'},
    Allegiant: {kg: 18, cm: '203 cm', mano: '56 × 36 × 23 cm (se paga aparte)', nota: 'Gratis solo el bolso: 41 × 38 × 18 cm.', url: 'https://www.allegiantair.com/popup/optional-services-fees'},
  };

  // ------------------------------------------------------------ utilidades

  const esObjeto = (x) => x !== null && typeof x === 'object' && !Array.isArray(x);
  const lista = (x) => (Array.isArray(x) ? x : []);
  const texto = (x, max) => (typeof x === 'string' ? x.slice(0, max || 300) : '');
  const cifra = (x) => (typeof x === 'number' && Number.isFinite(x) ? x : null);
  const dos = (n) => String(n).padStart(2, '0');
  const urlSegura = (u) => (/^https:\/\/[^\s"'<>\\]+$/i.test(String(u || '')) ? String(u) : '');
  const RE_FECHA = /^\d{4}-\d{2}-\d{2}$/;
  const RE_HORA = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;
  const mismoNombre = (a, b) => a.toLowerCase().includes(b.toLowerCase()) || b.toLowerCase().includes(a.toLowerCase());

  function fechaValida(iso) {
    if (!RE_FECHA.test(String(iso))) return false;
    const d = new Date(iso + 'T12:00:00Z');
    return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === iso;
  }

  // El día de hoy en el dispositivo (no en UTC: de noche, desde América, ya sería mañana)
  function hoyLocal(d) {
    d = d || new Date();
    return `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(d.getDate())}`;
  }

  function sumarHoras(iso, h) {
    const d = new Date(iso.slice(0, 16) + ':00Z');
    d.setTime(d.getTime() + h * 3600000);
    return d.toISOString().slice(0, 16);
  }
  const minutosEntre = (a, b) => Math.round((new Date(b.slice(0, 16) + ':00Z') - new Date(a.slice(0, 16) + ':00Z')) / 60000);

  function fmtPrecio(n, moneda) {
    if (cifra(n) === null) return '—';
    const m = /^[A-Z]{3}$/.test(String(moneda)) ? moneda : 'EUR';
    try {
      return new Intl.NumberFormat('es-ES', {style: 'currency', currency: m, maximumFractionDigits: 0}).format(n);
    } catch (_) {
      return `${Math.round(n)} ${m}`;
    }
  }
  const fmtHora = (iso) => (RE_HORA.test(String(iso)) ? iso.slice(11, 16) : '—');
  function fmtFecha(iso, conAnio) {
    if (!fechaValida(String(iso || '').slice(0, 10))) return '—';
    const o = {weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC'};
    if (conAnio) o.year = 'numeric';
    return new Date(iso.slice(0, 10) + 'T12:00:00Z').toLocaleDateString('es-ES', o).replace(',', '');
  }
  // Cuándo se hizo una búsqueda, en la hora del dispositivo
  function fmtMomento(iso) {
    const d = new Date(iso || '');
    return Number.isNaN(d.getTime()) || d.getFullYear() < 2000 ? 'sin fecha'
      : d.toLocaleString('es-ES', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});
  }
  function fmtEspera(min) {
    if (cifra(min) === null) return '—';
    const t = Math.round(min);
    return [[Math.floor(t / 1440), 'd'], [Math.floor((t % 1440) / 60), 'h'], [t % 60, 'min']].filter(([n]) => n).map((x) => x.join(' ')).join(' ') || '0 min';
  }
  const fmtHoras = (h) => `${String(h).replace('.', ',')} h`;
  const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;

  // ------------------------------------------------------------ lo que se guarda en el dispositivo

  const CLAVE = {token: 'vuelos-token', repo: 'vuelos-repo', form: 'vuelos-form', excluir: 'vuelos-excluir', coche: 'vuelos-coche',
    pendiente: 'vuelos-pendiente', resultado: 'vuelos-resultado'};
  const ANTIGUAS = ['vuelos-rama', 'vuelos-ultima']; // la rama guardada se quedaba vieja; ahora se pregunta siempre

  // `local` y `sesion`: localStorage y sessionStorage (o algo igual, en las pruebas). Pueden no estar.
  function crearAlmacen(local, sesion) {
    const leer = (a, k) => { try { return a.getItem(k); } catch (_) { return null; } };
    const poner = (a, k, v) => {
      try {
        if (v === null || v === undefined) a.removeItem(k); else a.setItem(k, v);
        return true;
      } catch (_) { return false; }
    };
    for (const k of ANTIGUAS) poner(local, k, null);
    return {
      leer: (k) => leer(local, k),
      poner: (k, v) => poner(local, k, v),
      leerJson(k) { try { return JSON.parse(leer(local, k)); } catch (_) { return null; } },
      ponerJson: (k, v) => poner(local, k, v === null ? null : JSON.stringify(v)),
      token: () => leer(sesion, CLAVE.token) || leer(local, CLAVE.token) || '',
      modoToken: () => (leer(sesion, CLAVE.token) ? 'sesion' : 'dispositivo'),
      guardarToken(t, modo) {
        const [si, no] = modo === 'sesion' ? [sesion, local] : [local, sesion];
        const bien = poner(si, CLAVE.token, t);
        if (bien) poner(no, CLAVE.token, null); // nunca en los dos sitios
        return bien;
      },
      // La única forma de borrar la llave: la pide el usuario, y la página se lo pregunta antes.
      borrarToken() { poner(local, CLAVE.token, null); poner(sesion, CLAVE.token, null); },
      borrarTodo() {
        for (const k of Object.values(CLAVE)) { poner(local, k, null); poner(sesion, k, null); }
      },
    };
  }

  // «usuario/repo», también pegado como dirección de GitHub. Devuelve '' si no lo es.
  function limpiarRepo(t) {
    const r = String(t || '').trim().replace(/^https?:\/\/github\.com\//i, '').replace(/\.git$/i, '').replace(/\/+$/, '');
    return /^[A-Za-z0-9][A-Za-z0-9-]{0,38}\/[A-Za-z0-9._-]{1,100}$/.test(r) && !/\/\.{1,2}$/.test(r) ? r : '';
  }
  const limpiarToken = (t) => String(t || '').replace(/\s+/g, '');

  // ------------------------------------------------------------ formulario

  const NUMEROS = {
    adultos: {nombre: 'el número de adultos', min: 1, max: 9, entero: true},
    horas_max: {nombre: 'la escala máxima', min: 1, max: 96, unidad: ' horas'},
    horas_min: {nombre: 'la escala mínima', min: 0, max: 96, unidad: ' horas'},
    horas_cambio: {nombre: 'las horas para cambiar de aeropuerto', min: 0, max: 96, unidad: ' horas'},
  };

  function leerNumero(valor, regla) {
    const t = String(valor === null || valor === undefined ? '' : valor).trim().replace(',', '.');
    const u = regla.unidad || '';
    if (!t) return {error: `Escribe ${regla.nombre} (de ${regla.min} a ${regla.max}${u}).`};
    const n = Number(t);
    if (!Number.isFinite(n) || !/^[-+]?\d*\.?\d+$/.test(t)) return {error: `Revisa ${regla.nombre}: tiene que ser un número.`};
    if (regla.entero && !Number.isInteger(n)) return {error: `Revisa ${regla.nombre}: sin decimales.`};
    if (n < regla.min || n > regla.max) return {error: `Revisa ${regla.nombre}: de ${regla.min} a ${regla.max}${u}.`};
    return {valor: n};
  }

  function leerDestinos(t) {
    const codigos = [...new Set(String(t || '').toUpperCase().split(/[\s,;/]+/).filter(Boolean))];
    return {codigos: codigos.slice(0, 4), malos: codigos.filter((c) => !/^[A-Z]{3}$/.test(c))};
  }

  /* Revisa el formulario antes de lanzar nada. Devuelve {errores: [{campo, texto}], peticion}: la petición, con los
   * mismos nombres que espera el motor, solo si no hay errores. */
  function validar(f, hoy) {
    const errores = [];
    const mal = (campo, t) => errores.push({campo, texto: t});
    const tramos = ['ida', 'vuelta'].includes(f.tramos) ? f.tramos : 'ambos';
    const fechas = {fecha_ida: '', fecha_vuelta: ''};
    for (const [campo, nombre, sobra] of [['fecha_ida', 'ida', 'vuelta'], ['fecha_vuelta', 'vuelta', 'ida']]) {
      if (tramos === sobra) continue;
      const v = String(f[campo] || '').trim();
      if (!v) mal(campo, `Pon la fecha de ${nombre}.`);
      else if (!fechaValida(v)) mal(campo, `La fecha de ${nombre} no es válida.`);
      else if (v < hoy) mal(campo, `La fecha de ${nombre} ya ha pasado.`);
      else fechas[campo] = v;
    }
    if (fechas.fecha_ida && fechas.fecha_vuelta && fechas.fecha_vuelta < fechas.fecha_ida) {
      mal('fecha_vuelta', 'La vuelta no puede ser antes que la ida.');
    }
    const n = {};
    for (const [campo, regla] of Object.entries(NUMEROS)) {
      const r = leerNumero(f[campo], regla);
      if (r.error) mal(campo, r.error); else n[campo] = r.valor;
    }
    if (n.horas_min > n.horas_max) mal('horas_min', 'La escala mínima no puede ser mayor que la máxima.');
    let destinos;
    if (f.destino === 'otro') {
      const d = leerDestinos(f.otro_destino);
      if (d.malos.length) mal('otro_destino', `«${d.malos.join(', ')}» no es un código de aeropuerto. Son 3 letras, por ejemplo LAS.`);
      else if (!d.codigos.length) mal('otro_destino', 'Escribe el código del aeropuerto de destino, por ejemplo LAS.');
      destinos = d.codigos;
    } else {
      destinos = lista(f.destinos).filter((x) => x in HOUSTON);
      if (!destinos.length) mal('destinos', 'Marca al menos un aeropuerto de Houston.');
    }
    const pasarelas = lista(f.pasarelas).filter((x) => x in PASARELAS);
    if (!pasarelas.length) mal('pasarelas', 'Marca al menos una ciudad de Iberia.');
    const mercados = lista(f.mercados).filter((x) => x in MERCADOS);
    if (!mercados.length) mal('mercados', 'Marca al menos un país.');
    if (errores.length) return {errores, peticion: null};
    return {errores, peticion: {
      origen: 'MAD', moneda: 'EUR', ...fechas, destinos, pasarelas, mercados, ...n,
      maleta: !!f.maleta, sumar_iberia: !!f.sumar_iberia, codigo_compartido: !!f.codigo_compartido,
      cambiar_aeropuerto: !!f.cambiar_aeropuerto, excluir_aerolineas: excluidasSanas(f.excluir_aerolineas),
    }};
  }

  const excluidasSanas = (x) => [...new Set(lista(x).filter((a) => typeof a === 'string' && a.trim()).map((a) => a.trim().slice(0, 40)))].slice(0, 30);

  // ------------------------------------------------------------ GitHub

  const idValido = (id) => /^[a-z0-9-]{6,40}$/.test(String(id)) && id !== 'indice';

  function nuevoId(ahora, azar) {
    const t = (ahora || new Date()).toISOString().replace(/\D/g, '').slice(0, 14);
    const letras = 'abcdefghijklmnopqrstuvwxyz0123456789';
    const n = azar || crypto.getRandomValues(new Uint8Array(6));
    return `${t}-${[...n].map((b) => letras[b % 36]).join('')}`;
  }

  /* `temporal`: se arregla solo (red, límite, fallo de GitHub) y merece la pena repetir. Ninguno borra la llave. */
  class ErrorGitHub extends Error {
    constructor(tipo, mensaje, extra) {
      super(mensaje);
      Object.assign(this, {tipo, temporal: false, esperar: 0}, extra || {});
    }
  }

  const SIN_BORRAR = 'Tu llave sigue guardada.';
  const PERMISOS = {
    leer: 'La llave no puede leer los resultados. En GitHub, edita la llave y pon «Contents» en «Read-only»: sigue siendo la misma, no hay que volver a pegarla.',
    lanzar: 'La llave no puede lanzar búsquedas. En GitHub, edita la llave y pon «Actions» en «Read and write»: sigue siendo la misma, no hay que volver a pegarla.',
    repo: 'La llave no tiene permiso para ver ese repositorio.',
  };
  const NO_ESTA = {
    leer: `No encuentro ese resultado. Puede que ya no esté guardado, que aún no exista la rama «${RAMA_DATOS}» o que a la llave le falte «Contents: Read-only».`,
    lanzar: `No encuentro el workflow «${WORKFLOW}» en ese repositorio, o a la llave le falta «Actions: Read and write».`,
    repo: 'No encuentro ese repositorio, o la llave no tiene acceso a él. Revisa el nombre y qué repositorio elegiste al crear la llave.',
  };

  // Qué ha pasado, a partir de la respuesta de GitHub. `para`: 'repo', 'leer' o 'lanzar'.
  function errorDe(r, mensaje, para, ahora) {
    const cab = (k) => (r.headers && r.headers.get ? r.headers.get(k) : null);
    const s = r.status;
    if (s === 401) {
      return new ErrorGitHub('llave', `GitHub no reconoce la llave: ha caducado, se ha anulado o está mal copiada. ${SIN_BORRAR} Si has creado otra, pégala en Ajustes.`);
    }
    const agotado = cab('x-ratelimit-remaining') === '0' || cab('retry-after') || /rate limit|abuse|too many/i.test(mensaje || '');
    if (s === 429 || (s === 403 && agotado)) {
      const segundos = Number(cab('retry-after')) || Math.max(0, Number(cab('x-ratelimit-reset') || 0) - Math.floor((ahora || Date.now()) / 1000)) || 60;
      return new ErrorGitHub('limite', `GitHub ha puesto un límite por demasiadas peticiones. Se quita solo en unos ${Math.max(1, Math.ceil(segundos / 60))} min. ${SIN_BORRAR}`,
        {temporal: true, esperar: Math.min(segundos, 300) * 1000});
    }
    if (s === 403) return new ErrorGitHub('permiso', `${PERMISOS[para]} ${SIN_BORRAR}`);
    if (s === 404) return new ErrorGitHub('no_existe', `${NO_ESTA[para]} ${SIN_BORRAR}`, {para});
    if (s >= 500) return new ErrorGitHub('github', `GitHub está fallando (${s}). Prueba dentro de un rato.`, {temporal: true});
    return new ErrorGitHub('otro', `GitHub ha contestado ${s}${mensaje ? `: ${mensaje}` : ''}.`);
  }

  function crearGitHub(o) {
    const pedirRed = o.fetch || ((u, x) => fetch(u, x));
    const repo = limpiarRepo(o.repo);
    if (!repo) throw new ErrorGitHub('repo', 'Escribe tu repositorio como usuario/repositorio.');

    async function pedir(ruta, para, opciones) {
      let r;
      try {
        r = await pedirRed(API + repo + ruta, {cache: 'no-store', credentials: 'omit', referrerPolicy: 'no-referrer', ...opciones, headers: {
          Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28',
          ...(opciones && opciones.headers), Authorization: 'Bearer ' + o.token,
        }});
      } catch (_) {
        throw new ErrorGitHub('red', 'No hay conexión con GitHub.', {temporal: true});
      }
      if (r.ok) return r;
      let mensaje = '';
      try { mensaje = texto((await r.json()).message, 200); } catch (_) { /* sin cuerpo */ }
      throw errorDe(r, mensaje, para);
    }
    async function json(r) {
      try { return await r.json(); } catch (e) {
        // cortarse a mitad de la descarga es un fallo de red; un JSON roto, no
        if (e instanceof SyntaxError) throw new ErrorGitHub('ilegible', 'Ese archivo no se puede leer.');
        throw new ErrorGitHub('red', 'Se ha cortado la descarga.', {temporal: true});
      }
    }
    const leerDatos = async (archivo) => json(await pedir(`/contents/${RAMA_DATOS}/${archivo}?ref=${RAMA_DATOS}`, 'leer',
      {headers: {Accept: 'application/vnd.github.raw+json'}}));

    const gh = {
      repo,
      // La rama por defecto se pregunta siempre: si se guardara, dejaría de valer al cambiarla en GitHub.
      async rama() {
        const d = await json(await pedir('', 'repo'));
        return texto(d && d.default_branch, 200) || 'main';
      },
      async lanzar(id, peticion) {
        const probadas = [];
        const intentar = (ref) => {
          probadas.push(ref);
          return pedir(`/actions/workflows/${WORKFLOW}/dispatches`, 'lanzar', {method: 'POST',
            headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ref, inputs: {id, peticion: JSON.stringify(peticion)}})});
        };
        try {
          await intentar(await gh.rama());
        } catch (e) {
          // la rama puede haber cambiado entre medias: se vuelve a preguntar y, si no, se prueba con main
          if (!(e.tipo === 'no_existe' || (e.tipo === 'otro' && /ref/i.test(e.message))) || !probadas.length) throw e;
          const otra = [await gh.rama(), 'main'].find((x) => !probadas.includes(x));
          if (!otra) throw e;
          try { await intentar(otra); } catch (e2) { throw e2.temporal ? e2 : e; }
        }
        return probadas[probadas.length - 1];
      },
      // El resultado de una búsqueda, o null si todavía no está.
      async resultado(id) {
        if (!idValido(id)) throw new ErrorGitHub('id', 'Ese identificador de búsqueda no es válido.');
        try {
          const d = await leerDatos(`${id}.json`);
          if (!esObjeto(d) || typeof d.estado !== 'string') throw new ErrorGitHub('ilegible', 'Esa búsqueda no se puede leer.');
          return d;
        } catch (e) {
          if (e.tipo === 'no_existe') return null;
          throw e;
        }
      },
      async ejecucion(id) {
        try {
          const d = await json(await pedir(`/actions/workflows/${WORKFLOW}/runs?per_page=20`, 'lanzar'));
          const x = lista(d && d.workflow_runs).find((y) => esObjeto(y) && texto(y.display_title).includes(id));
          return x ? {estado: texto(x.status), final: texto(x.conclusion), url: urlSegura(x.html_url)} : null;
        } catch (e) {
          if (e.temporal) throw e;
          return null; // solo sirve para informar: sin ella se sigue esperando igual
        }
      },
      // Las búsquedas guardadas, la más nueva primero. Sin índice, con lo que dice el nombre de cada archivo.
      async busquedas() {
        try {
          return leerIndice(await leerDatos(INDICE));
        } catch (e) {
          if (e.tipo !== 'no_existe' && e.tipo !== 'ilegible') throw e;
        }
        return desdeListado(await json(await pedir(`/contents/${RAMA_DATOS}?ref=${RAMA_DATOS}`, 'leer')));
      },
    };
    return gh;
  }

  /* Espera el resultado preguntando cada 5 s. Los cortes no la paran: avisa y sigue, hasta MAX_CORTES seguidos.
   * avisar({fase, texto, url, corte}) · sigue(): false para dejar de esperar (devuelve null). */
  const PAUSA = 5000, MAX_CORTES = 24, LIMITE_ESPERA = 35 * 60000;

  async function esperarResultado(o) {
    const ahora = o.ahora || Date.now;
    const inicio = o.inicio || ahora();
    let cortes = 0, vuelta = 0, ejecucion = null, acabada = 0;
    while (o.sigue()) {
      let pausa = PAUSA;
      try {
        const estado = await o.gh.resultado(o.id);
        if (estado) return estado;
        if (vuelta++ % 2 === 0) ejecucion = (await o.gh.ejecucion(o.id)) || ejecucion;
        cortes = 0;
        const t = ahora() - inicio;
        const url = ejecucion ? ejecucion.url : '';
        if (ejecucion && ejecucion.estado === 'completed') {
          acabada = acabada || ahora();
          if (ahora() - acabada > 60000) {
            throw new ErrorGitHub('sin_resultado', 'La búsqueda ha acabado en GitHub, pero no ha dejado el resultado. Ábrela en GitHub para ver el motivo.', {url});
          }
          o.avisar({fase: 'guardando', texto: 'Guardando el resultado', url});
        } else if (!ejecucion) {
          if (t > 90000) throw new ErrorGitHub('no_lanzada', 'La búsqueda no ha llegado a GitHub. Vuelve a pulsar «Buscar».');
          o.avisar({fase: 'empezando', texto: 'Esperando a que GitHub empiece', url});
        } else if (ejecucion.estado === 'in_progress') {
          o.avisar({fase: 'buscando', texto: 'Buscando en Google Flights', url});
        } else {
          o.avisar({fase: 'cola', texto: 'En cola: hay otra búsqueda en marcha', url});
        }
        if (t > LIMITE_ESPERA) throw new ErrorGitHub('tarda', 'Está tardando demasiado. Cuando acabe, la tendrás en Guardadas.', {url});
      } catch (e) {
        if (!e.temporal) throw e;
        if (e.tipo !== 'limite') cortes++;
        if (cortes >= MAX_CORTES) {
          throw new ErrorGitHub('sin_red', 'No hay conexión desde hace varios minutos. La búsqueda sigue en GitHub: pulsa «Seguir esperando» cuando vuelva.', {retomable: true});
        }
        pausa = Math.max(e.esperar, cortes > 4 ? 10000 : PAUSA);
        o.avisar({fase: 'corte', corte: true, texto: e.tipo === 'limite' ? 'GitHub pide ir más despacio. Sigo esperando' : 'Conexión cortada. Lo vuelvo a intentar',
          url: ejecucion ? ejecucion.url : ''});
      }
      await o.dormir(pausa);
    }
    return null;
  }

  // ------------------------------------------------------------ leer lo que escribe el motor

  const TITULOS = {
    bloqueo: 'Google ha bloqueado la búsqueda',
    formato: 'Google ha cambiado su página y no se puede leer',
    otro: 'Google no ha contestado',
  };
  function causa(motivo) {
    if (/bloque|limitando|limitado|verifying|comprobaci[oó]n|robot|\b429\b/i.test(motivo)) return 'bloqueo';
    if (/cambiado su p[aá]gina|cambio en su web|no se pueden? leer|sin la lista|sin horas|ninguno con precio/i.test(motivo)) return 'formato';
    return 'otro';
  }

  /* Lo que hay que decir arriba del todo, o null si la búsqueda fue bien.
   * Con un fallo nunca se habla de «sin vuelo directo»: si Google no contesta, no se sabe. */
  function avisoDe(estado) {
    const motivo = texto(estado.motivo, 600) || texto(estado.fase, 600);
    const fallos = lista(estado.errores).length;
    const n = (k) => cifra(estado[k]) || 0;
    const cuentas = [];
    if (cifra(estado.consultas_ok) !== null) {
      cuentas.push(plural(n('consultas_ok'), 'consulta bien', 'consultas bien'), plural(n('consultas_error'), 'con fallo', 'con fallo'));
      if (n('errores_parseo')) cuentas.push(plural(n('errores_parseo'), 'página que no se entiende', 'páginas que no se entienden'));
      if (n('respuestas_sin_datos')) cuentas.push(plural(n('respuestas_sin_datos'), 'respuesta sin datos', 'respuestas sin datos'));
      if (n('vuelos_ilegibles')) cuentas.push(plural(n('vuelos_ilegibles'), 'vuelo ilegible', 'vuelos ilegibles'));
    } else if (fallos) {
      cuentas.push(plural(fallos, 'consulta con fallo', 'consultas con fallo'));
    }
    if (estado.estado === 'error_google') {
      return {nivel: 'error', titulo: TITULOS[causa(motivo)], texto: motivo || 'No hay más detalles.', cuentas};
    }
    if (estado.estado === 'parcial_con_errores') {
      const m = motivo.replace(/^Resultado incompleto:\s*/i, '') || 'han fallado algunas consultas';
      return {nivel: 'aviso', titulo: 'Resultado incompleto', texto: m[0].toUpperCase() + m.slice(1).replace(/\.?$/, '.'), cuentas};
    }
    if (estado.estado !== 'terminado' || !esObjeto(estado.resultado)) {
      return {nivel: 'error', titulo: 'La búsqueda no se hizo', texto: motivo || 'No terminó.', cuentas};
    }
    if (fallos) { // las búsquedas antiguas decían «terminado» aunque hubiera fallos
      return {nivel: 'aviso', titulo: 'Puede faltar algún vuelo', texto: 'Algunas consultas a Google fallaron.', cuentas};
    }
    return null;
  }

  // Cuántas combinaciones se guardaron de las que había. Las antiguas solo llevan num_opciones.
  function recorteDe(d) {
    const guardadas = lista(d && d.opciones).length;
    const total = cifra(d && d.total_combinaciones_validas) || cifra(d && d.num_opciones) || guardadas;
    return {guardadas, total, recortado: !!(d && d.recortado) || total > guardadas};
  }

  const opcionSana = (o) => esObjeto(o) && cifra(o.total) !== null && cifra(o.espera_min) !== null
    && [o.iberia, o.domestico].every((v) => esObjeto(v) && RE_HORA.test(String(v.salida)) && RE_HORA.test(String(v.llegada)) && Array.isArray(v.aerolineas));

  const estaExcluida = (nombre, excluidas) => excluidas.some((x) => mismoNombre(String(nombre), x));

  /* Un sentido del resultado con los filtros puestos. `sinDatos`: Google no contestó sobre esas ciudades. */
  function filtrarSentido(d, horas, excluidas) {
    if (!esObjeto(d)) return null;
    const sanas = lista(d.opciones).filter(opcionSana);
    const opciones = sanas.filter((o) => o.espera_min <= horas * 60 && !o.domestico.aerolineas.some((a) => estaExcluida(a, excluidas)));
    const vistas = new Set();
    const porCiudad = opciones.filter((o) => !vistas.has(o.pasarela) && vistas.add(o.pasarela));
    return {opciones, porCiudad, sanas: sanas.length, ...recorteDe(d), iberias: Array.isArray(d.iberias) ? d.iberias : null,
      sinIberia: lista(d.ciudades_sin_iberia).map(String), sinDatos: lista(d.ciudades_sin_datos).map(String)};
  }

  function filtrar(res, horas, excluidas) {
    const ida = filtrarSentido(res.ida, horas, excluidas), vuelta = filtrarSentido(res.vuelta, horas, excluidas);
    const primeras = [ida, vuelta].filter(Boolean).map((d) => d.opciones[0]);
    return {ida, vuelta, total: primeras.length && primeras.every(Boolean) ? primeras.reduce((a, o) => a + o.total, 0) : null};
  }

  // Aerolíneas de los vuelos internos con su precio más bajo, y las que el usuario tiene quitadas
  function aerolineasDe(res, excluidas) {
    const precios = new Map();
    for (const d of [res.ida, res.vuelta]) {
      for (const o of lista(d && d.opciones).filter(opcionSana)) {
        for (const a of o.domestico.aerolineas) if (!precios.has(a) || o.total < precios.get(a)) precios.set(a, o.total);
      }
    }
    const nombres = [...precios.keys()].sort((a, b) => precios.get(a) - precios.get(b));
    for (const x of excluidas) if (!nombres.some((n) => mismoNombre(n, x))) nombres.push(x);
    return nombres.map((n) => ({nombre: n, desde: precios.has(n) ? precios.get(n) : null}));
  }

  // Los enlaces van una vez por ruta, con su clave en cada opción; en las búsquedas antiguas van dentro de la opción.
  function enlacesDe(res, o) {
    const t = esObjeto(res.enlaces) ? res.enlaces : {};
    const de = (tabla, ref, propios) => {
      const x = esObjeto(propios) ? propios : esObjeto(tabla) && Object.prototype.hasOwnProperty.call(tabla, ref) ? tabla[ref] : null;
      return Object.entries(esObjeto(x) ? x : {}).map(([nombre, u]) => ({nombre, url: urlSegura(u)})).filter((y) => y.url);
    };
    const internos = de(t.internos, o.enlaces_ref, o.enlaces);
    // Southwest no sale completa en los buscadores: si el vuelo es suyo, primero su web
    const suya = o.domestico.aerolineas.some((a) => /southwest/i.test(a)) ? internos.findIndex((x) => /southwest/i.test(x.nombre)) : -1;
    if (suya > 0) internos.unshift(internos.splice(suya, 1)[0]);
    return {principal: internos[0] || null, otras: internos.slice(1), iberia: de(t.iberia, o.enlaces_iberia_ref, o.enlaces_iberia)};
  }

  function equipajeDe(aerolineas) {
    for (const a of lista(aerolineas)) {
      const k = Object.keys(EQUIPAJE).find((x) => String(a).toLowerCase().includes(x.toLowerCase()));
      if (k) return {nombre: k, ...EQUIPAJE[k], menosQueIberia: EQUIPAJE[k].kg < EQUIPAJE.Iberia.kg};
    }
    return null;
  }

  // ------------------------------------------------------------ búsquedas guardadas y evolución del precio

  const ESTADOS = {terminado: '', parcial_con_errores: 'Incompleta', error_google: 'Google no contestó bien', error: 'No se hizo', ilegible: 'No se puede leer'};

  function leerIndice(d) {
    if (!Array.isArray(d)) throw new ErrorGitHub('ilegible', 'El índice de búsquedas no se puede leer.');
    return d.filter((x) => esObjeto(x) && idValido(x.id)).map((x) => ({
      id: x.id, fecha: texto(x.fecha_busqueda, 40), ida: fechaValida(x.ida) ? x.ida : '', vuelta: fechaValida(x.vuelta) ? x.vuelta : '',
      destino: texto(x.destino, 40), precio: cifra(x.mejor_precio), estado: texto(x.estado, 40), moneda: texto(x.moneda, 3) || 'EUR',
      adultos: cifra(x.adultos), maleta: typeof x.maleta === 'boolean' ? x.maleta : null, horas_max: cifra(x.horas_max),
      sumar_iberia: x.sumar_iberia === true,
    })).sort((a, b) => (a.fecha < b.fecha ? 1 : a.fecha > b.fecha ? -1 : 0));
  }

  function desdeListado(d) {
    return leerIndice(lista(d).filter((x) => esObjeto(x) && /\.json$/.test(String(x.name)) && x.name !== INDICE).map((x) => {
      const id = x.name.slice(0, -5), m = /^(\d{4})(\d\d)(\d\d)(\d\d)(\d\d)(\d\d)-/.exec(id);
      return {id, fecha_busqueda: m ? `${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:${m[6]}Z` : ''};
    }));
  }

  /* Junta las búsquedas del mismo viaje (misma ruta y fechas, mismos viajeros y maleta: si no, los precios no se
   * pueden comparar). `serie`: las que tienen precio, de la más antigua a la más nueva. */
  function agrupar(busquedas) {
    const grupos = new Map();
    for (const b of busquedas) {
      const k = b.ida || b.vuelta ? JSON.stringify([b.destino, b.ida, b.vuelta, b.moneda, b.adultos, b.maleta, b.sumar_iberia]) : '';
      if (!grupos.has(k)) grupos.set(k, {destino: b.destino, ida: b.ida, vuelta: b.vuelta, moneda: b.moneda, adultos: b.adultos, maleta: b.maleta,
        sumar_iberia: b.sumar_iberia, conViaje: !!k, busquedas: []});
      grupos.get(k).busquedas.push(b);
    }
    return [...grupos.values()].map((g) => ({...g, serie: g.conViaje ? g.busquedas.filter((b) => b.precio !== null).reverse() : []}));
  }

  /* Dónde va cada cosa del gráfico (la página solo lo dibuja). Un punto por búsqueda, a la misma distancia: suelen
   * hacerse varias el mismo día y, por fecha, se taparían. `otra`: se buscó con otra escala máxima que la última. */
  function grafico(serie) {
    if (serie.length < 2) return null;
    const ancho = 340, alto = 150, izq = 46, der = 14, arriba = 22, abajo = 26;
    const precios = serie.map((b) => b.precio);
    const min = Math.min(...precios), max = Math.max(...precios);
    const margen = (max - min) * 0.15 || Math.max(1, max * 0.1);
    const lo = min - margen, hi = max + margen;
    const x = (i) => Math.round((izq + (i * (ancho - izq - der)) / (serie.length - 1)) * 10) / 10;
    const y = (p) => Math.round((arriba + ((hi - p) * (alto - arriba - abajo)) / (hi - lo)) * 10) / 10;
    const ultima = serie[serie.length - 1];
    const puntos = serie.map((b, i) => ({x: x(i), y: y(b.precio), id: b.id, precio: b.precio, fecha: b.fecha, horas_max: b.horas_max,
      minimo: b.precio === min, otra: b.horas_max !== ultima.horas_max}));
    return {ancho, alto, puntos, linea: 'M' + puntos.map((p) => `${p.x} ${p.y}`).join('L'), izq, derecha: ancho - der, base: alto - abajo,
      guias: (min === max ? [min] : [max, min]).map((p) => ({precio: p, y: y(p)})), min, max, cambio: ultima.precio - precios[0]};
  }

  // ------------------------------------------------------------ coche de alquiler entre Dallas y Houston

  // Valores típicos, no precios reales: no hay ninguna fuente gratis. Se pueden cambiar y se guardan en el dispositivo.
  const COCHE = {
    zona: '', edad: 30, tarifa: 55, solo_ida: 50, seguros_espana: 35, seguros: 65, joven: 30, impuestos: 25, tasas: 8,
    impuestos_ciudad: 12, tasas_ciudad: 2, gasolina: 30, peajes: 0, cambio: 0.86, aduana: 1.5, conducir: 4, trafico: 0.5,
  };
  const COCHE_CAMPOS = [
    ['edad', 'Edad del conductor', 18, 99], ['tarifa', 'Alquiler ($ al día)', 0, 2000], ['solo_ida', 'Dejarlo en otra ciudad ($)', 0, 2000],
    ['seguros_espana', 'Seguro completo, reservando desde España ($ al día)', 0, 500], ['seguros', 'Seguro completo, en el mostrador ($ al día)', 0, 500],
    ['joven', 'Recargo si el conductor tiene menos de 25 ($ al día)', 0, 500], ['impuestos', 'Impuestos en el aeropuerto (%)', 0, 100],
    ['tasas', 'Tasas en el aeropuerto ($ al día)', 0, 500], ['impuestos_ciudad', 'Impuestos en la ciudad (%)', 0, 100],
    ['tasas_ciudad', 'Tasas en la ciudad ($ al día)', 0, 500], ['gasolina', 'Gasolina ($)', 0, 1000], ['peajes', 'Peajes ($)', 0, 500],
    ['cambio', 'Cambio (€ por 1 $)', 0.1, 10], ['aduana', 'Horas desde que aterrizas hasta tener el coche', 0, 12],
    ['conducir', 'Horas conduciendo', 1, 24], ['trafico', 'Horas de más por el tráfico', 0, 12],
  ];

  // Lo guardado en el dispositivo no es de fiar (el dominio es compartido): solo pasan números en su rango y texto corto.
  function cocheSano(x) {
    const c = {...COCHE};
    if (!esObjeto(x)) return c;
    for (const [k, , min, max] of COCHE_CAMPOS) {
      const n = typeof x[k] === 'number' ? x[k] : NaN;
      if (n >= min && n <= max) c[k] = k === 'edad' ? Math.round(n) : n;
    }
    // «direccion» es como se llamaba en la versión anterior
    c.zona = (texto(x.zona, 80) || texto(x.direccion, 80)).replace(/[\u0000-\u001f<>"]/g, ' ').trim();
    return c;
  }

  const diasAlquiler = (recogida, entrega) => Math.max(1, Math.ceil(minutosEntre(recogida, entrega) / 1440));

  /* Lo que cuesta, en total. Por día: alquiler, seguro, recargo por edad y tasas. Una vez: dejarlo en otra ciudad,
   * gasolina y peajes. `enCiudad`: se recoge en la ciudad (sin las tasas del aeropuerto). */
  function costeCoche(c, dias, enCiudad, desdeEspana) {
    const diario = c.tarifa + (desdeEspana ? c.seguros_espana : c.seguros) + (c.edad < 25 ? c.joven : 0);
    const base = diario * dias + c.solo_ida;
    const impuestos = (base * (enCiudad ? c.impuestos_ciudad : c.impuestos)) / 100 + (enCiudad ? c.tasas_ciudad : c.tasas) * dias;
    const usd = base + impuestos + c.gasolina + c.peajes;
    return {usd: Math.round(usd), eur: Math.round(usd * c.cambio)};
  }

  // Una oficina de barrio cierra: si la hora cae fuera, se deja al abrir o se recoge al cierre anterior.
  const ABRE = 9, CIERRA = 17;
  function horaOficina(iso, dejar) {
    const h = Number(iso.slice(11, 13)) + Number(iso.slice(14, 16)) / 60;
    if (h >= ABRE && h <= CIERRA) return {iso, movida: false};
    const dia = dejar ? (h > CIERRA ? sumarHoras(iso, 24) : iso) : h < ABRE ? sumarHoras(iso, -24) : iso;
    return {iso: `${dia.slice(0, 10)}T${dos(dejar ? ABRE : CIERRA)}:00`, movida: true};
  }

  // Los viajes en coche que salen de una búsqueda. null si no va a Houston.
  function viajesCoche(res, c) {
    const p = esObjeto(res.peticion) ? res.peticion : {};
    if (!lista(p.destinos).length || !lista(p.destinos).every((d) => d in HOUSTON)) return null;
    const viajes = [], sinVuelo = [];
    const anadir = (sentido, iberia, recogida, entrega, movida, extra) => viajes.push({sentido, iberia, recogida, entrega, movida, ...extra,
      horas: Math.round(minutosEntre(recogida, entrega) / 60), dias: diasAlquiler(recogida, entrega)});
    for (const [sentido, fecha] of [['ida', p.fecha_ida], ['vuelta', p.fecha_vuelta]]) {
      const d = res[sentido];
      if (!esObjeto(d) || !fechaValida(fecha)) continue;
      const vuelos = lista(d.iberias).filter((v) => esObjeto(v) && RE_HORA.test(String(v.salida)) && RE_HORA.test(String(v.llegada))
        && (sentido === 'ida' ? v.destino : v.origen) === 'DFW');
      for (const v of vuelos) {
        if (sentido === 'ida') {
          const recogida = sumarHoras(v.llegada, c.aduana), llega = sumarHoras(recogida, c.conducir + c.trafico);
          const dejar = horaOficina(llega, true);
          anadir('ida', v, recogida, dejar.iso, dejar.movida, {llega});
        } else {
          const entrega = sumarHoras(v.salida, -3), sale = sumarHoras(entrega, -c.conducir - c.trafico - 0.5);
          const coger = horaOficina(sale, false);
          anadir('vuelta', v, coger.iso, entrega, coger.movida, {sale});
        }
      }
      if (!vuelos.length) {
        sinVuelo.push({sentido, porque: !Array.isArray(d.iberias) ? 'antigua' : lista(d.ciudades_sin_datos).includes('DFW') ? 'sin_datos'
          : lista(p.pasarelas).includes('DFW') ? 'no_hay' : 'no_buscada'});
        // horas orientativas, para poder mirar precios igualmente
        if (sentido === 'ida') anadir('ida', null, `${fecha}T12:00`, `${fecha}T17:00`, false, {});
        else anadir('vuelta', null, `${fecha}T10:00`, `${fecha}T17:00`, false, {});
      }
    }
    return {viajes, sinVuelo};
  }

  // ---- enlaces: la zona es la que escribe el usuario; sin ella, la ciudad. Los códigos fijos son solo de aeropuertos.

  const enc = (t) => encodeURIComponent(t).replace(/%2C/g, ',');
  const zonaDe = (c) => c.zona || 'Houston, TX';
  const trozos = (iso) => ({y: iso.slice(0, 4), m: iso.slice(5, 7), d: iso.slice(8, 10), H: Number(iso.slice(11, 13)), M: iso.slice(14, 16)});
  const hora12 = (H) => ({h: H % 12 || 12, ap: H < 12 ? 'AM' : 'PM'});
  const MESES_AVIS = ['ene.', 'feb.', 'mar.', 'abr.', 'may.', 'jun.', 'jul.', 'ago.', 'sept.', 'oct.', 'nov.', 'dic.'];

  function mapasCoche(c) {
    const z = zonaDe(c);
    return [
      {nombre: 'Oficinas de alquiler cerca', url: `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`alquiler de coches cerca de ${z}`)}`},
      {nombre: 'Ruta desde Dallas (DFW)', url: `https://www.google.com/maps/dir/?api=1&origin=${encodeURIComponent('DFW Airport')}&destination=${encodeURIComponent(z)}&travelmode=driving`},
    ];
  }

  /* `v`: un viaje de viajesCoche. Cada enlace dice dónde se deja o se recoge en Houston: en la zona del usuario, en la
   * ciudad o en el aeropuerto (las webs que solo admiten códigos). `aMano`: esa web no deja enlazar la búsqueda. */
  function enlacesCoche(v, c) {
    const z = zonaDe(c), ida = v.sentido === 'ida', a = trozos(v.recogida), b = trozos(v.entrega);
    const par = (dallas, houston) => (ida ? [dallas, houston] : [houston, dallas]);
    const donde = c.zona ? 'tu zona' : 'la ciudad';
    const kayak = (iso) => `${iso.slice(0, 10)}-${iso.slice(11, 13)}h`;
    const rutaKayak = (pais) => par('DFW-a16406', `Houston,Texas,${pais}-c31193`).join('/');
    const priceline = (iso) => `${iso.slice(0, 10).replace(/-/g, '')}-${iso.slice(11, 16)}`;
    const [desdeEs, hastaEs] = par('Dallas, TX, Estados Unidos (DFW-A. Internacional de Dallas - Fort Worth)', z);
    const [desdeUs, hastaUs] = par('Dallas, TX, United States of America (DFW-Dallas-Fort Worth Intl.)', z);
    const [codA, codB] = par('DFW', 'IAH');
    const [avisA, avisB] = par('Aeropuerto Internacional Dallas/Fort Worth - Estados Unidos (DFW)', 'Aeropuerto Intercontinental George Bush de Houston (IAH)');
    const ver = (t) => `${Number(t.d)} ${MESES_AVIS[Number(t.m) - 1]} ${t.y.slice(2)}`;
    const ha = hora12(a.H), hb = hora12(b.H);
    const q = (o) => new URLSearchParams(o).toString();
    const edad = String(c.edad);
    return [
      {nombre: 'Kayak.es', donde: 'la ciudad', url: `https://www.kayak.es/cars/${rutaKayak('Estados-Unidos')}/${kayak(v.recogida)}/${kayak(v.entrega)}?sort=price_a`},
      {nombre: 'Avis España', donde: 'el aeropuerto IAH', url: `https://secure.avis.es/resultados-b%C3%BAsqueda?${q({
        isNewHomePageTemplate: 'true', vehicleCategory: 'default', templateName: 'AvisBookingFlow:pages/homePageAbg', locationBrand: 'avis',
        'hire-country': 'ES', maxLocationRentalDays: '360', 'hire-search': avisA, 'hire-location': codA, 'return-search': avisB, 'return-location': codB,
        'trigger-return-location': 'on', 'date-from-display': ver(a), 'date-from': `${a.d}/${a.m}/${a.y}`, 'time-from-display': `${dos(a.H)}:${a.M}`,
        'time-from': `${dos(a.H)}${a.M}`, 'date-to-display': ver(b), 'date-to': `${b.d}/${b.m}/${b.y}`, 'time-to-display': `${dos(b.H)}:${b.M}`,
        'time-to': `${dos(b.H)}${b.M}`, hideAwdNumber: 'false', hideAwdCodeAndMessage: 'false', 'yds-applicable': 'on', awdcode: ''})}`},
      {nombre: 'Expedia.es', donde, url: `https://www.expedia.es/carsearch?${q({locn: desdeEs, loc2: hastaEs, date1: v.recogida.slice(0, 10), d1: v.recogida.slice(0, 10),
        time1: `${a.H}:${a.M}`, date2: v.entrega.slice(0, 10), d2: v.entrega.slice(0, 10), time2: `${b.H}:${b.M}`})}`},
      {nombre: 'Priceline', donde, url: `https://www.priceline.com/drive/search/r/listings/${par('DFW', enc(z)).join('/')}/${priceline(v.recogida)}/${priceline(v.entrega)}/list`},
      {nombre: 'Kayak.com', donde: 'la ciudad', url: `https://www.kayak.com/cars/${rutaKayak('United-States')}/${kayak(v.recogida)}/${kayak(v.entrega)}?sort=price_a`},
      {nombre: 'Expedia.com', donde, url: `https://www.expedia.com/carsearch?${q({locn: desdeUs, loc2: hastaUs, date1: `${a.m}/${a.d}/${a.y}`, date2: `${b.m}/${b.d}/${b.y}`,
        time1: `${ha.h}${a.M}${ha.ap}`, time2: `${hb.h}${b.M}${hb.ap}`})}`},
      {nombre: 'Avis.com', donde: 'el aeropuerto IAH', url: `https://www.avis.com/en/reservation/vehicle-availability?${q({
        pickup_suggestion_type_code: 'AIRPORT', dropoff_suggestion_type_code: 'AIRPORT', pickup_location_region: 'NAM', pickup_hour: dos(ha.h), pickup_minute: a.M,
        pickup_am_pm: ha.ap, pickup_day: a.d, pickup_month: a.m, pickup_year: a.y, return_hour: dos(hb.h), return_minute: b.M, return_am_pm: hb.ap,
        return_day: b.d, return_month: b.m, return_year: b.y, residency_value: 'US', pickup_location_code: codA, return_location_code: codB, age: edad,
        country: 'us', locale: 'en-US', brand: 'avis'})}`},
      ...[['Rentalcars', 'https://www.rentalcars.com/es/'], ['DiscoverCars', 'https://www.discovercars.com/es'], ['Hertz', 'https://www.hertz.es/'],
        ['Auto Europe', 'https://www.autoeurope.es/'], ['Enterprise', 'https://www.enterprise.com/']].map(([nombre, url]) => ({nombre, url, aMano: true})),
    ];
  }

  // ------------------------------------------------------------ fuera

  const Viajes = {
    WORKFLOW, PASARELAS, HOUSTON, MERCADOS, AEROLINEAS, CLAVE, NUMEROS, COCHE, COCHE_CAMPOS, ESTADOS, MAX_CORTES, LIMITE_ESPERA,
    esObjeto, lista, texto, cifra, urlSegura, fechaValida, hoyLocal, fmtPrecio, fmtHora, fmtFecha, fmtMomento, fmtEspera, fmtHoras, plural, mismoNombre,
    crearAlmacen, limpiarRepo, limpiarToken, leerNumero, leerDestinos, validar, excluidasSanas, idValido, nuevoId, ErrorGitHub, errorDe, crearGitHub, esperarResultado,
    avisoDe, recorteDe, filtrar, aerolineasDe, estaExcluida, enlacesDe, equipajeDe, leerIndice, desdeListado, agrupar, grafico,
    cocheSano, diasAlquiler, costeCoche, horaOficina, viajesCoche, mapasCoche, enlacesCoche,
  };
  if (typeof module === 'object' && module.exports) module.exports = Viajes;
  else raiz.Viajes = Viajes;
})(typeof self !== 'undefined' ? self : this);
