#!/usr/bin/env node
/* Pruebas de vuelos/: la lógica y la página entera sobre un DOM mínimo, con datos y respuestas de GitHub inventados.
 *
 *   node tests/probar_vuelos.js
 */
'use strict';

const path = require('path');
const fs = require('fs');
const vm = require('vm');

const CARPETA = path.join(__dirname, '..', 'vuelos');
const leer = (f) => fs.readFileSync(path.join(CARPETA, f), 'utf8');
const V = require(path.join(CARPETA, 'logica.js'));

let hechas = 0;
const fallos = [];

function comprobar(cond, texto) {
  hechas++;
  if (!cond) {
    fallos.push(texto);
    console.log('  FALLA:', texto);
  }
}
const igual = (a, b, texto) => comprobar(JSON.stringify(a) === JSON.stringify(b), `${texto} (${JSON.stringify(a)} ≠ ${JSON.stringify(b)})`);
async function falla(f) { try { await f(); return null; } catch (e) { return e; } }

// ------------------------------------------------------------ datos inventados, con la forma que escribe el motor

const vuelo = (origen, destino, salida, llegada, precio, aerolinea, numero, extra) => ({precio, aerolineas: [aerolinea], origen, destino, salida, llegada,
  escalas: 0, numeros: [numero], duracion_min: 200, mercado: 'ES', precios_mercado: {ES: precio, US: precio + 9}, maleta_estimada: null, ...extra});

function opcion(i, espera, total, aerolinea) {
  const sale = new Date(Date.UTC(2030, 2, 5, 15, 0) + espera * 60000).toISOString().slice(0, 16);
  return {sentido: 'ida', pasarela: i % 2 ? 'MIA' : 'JFK', ciudad: i % 2 ? 'Miami' : 'Nueva York', espera_min: espera, cambio_aeropuerto: false,
    aeropuerto_conexion: 'JFK', noches: 0, precio_domestico: total, precio_iberia: 500, total, enlaces_ref: 'ruta', enlaces_iberia_ref: 'ib',
    iberia: vuelo('MAD', 'JFK', '2030-03-05T12:00', '2030-03-05T15:00', 500, 'Iberia', 'IB 1'),
    domestico: vuelo('JFK', 'IAH', sale, sale, total, aerolinea || 'United', 'UA 1')};
}
const sentido = (opciones, extra) => ({opciones, num_opciones: opciones.length, total_combinaciones_validas: opciones.length, recortado: false, tope_combinaciones: 300,
  por_ciudad: [], ciudades_con_iberia: ['JFK'], iberias: [], ciudades_sin_iberia: ['SFO'], ciudades_sin_datos: [], ...extra});

function busqueda(ida, extra, peticion) {
  return {id: 'x', estado: 'terminado', fase: 'Terminado', motivo: null, avisos: [], hechas: 40, total: 40, consultas_ok: 40, consultas_error: 0, errores_parseo: 0,
    respuestas_sin_datos: 0, vuelos_ilegibles: 0, errores: [], fecha_busqueda: '2030-01-02T10:00:00Z', destino: 'Houston',
    resultado: {destino: 'Houston', ida, vuelta: null, mejor_total: 100, enlaces: {
      internos: {ruta: {'Google Flights': 'https://www.google.com/travel/flights?x=1', Southwest: 'https://www.southwest.com/?a=1'}},
      iberia: {ib: {Iberia: 'https://www.iberia.com/'}}},
    peticion: {fecha_ida: '2030-03-05', fecha_vuelta: null, destinos: ['IAH', 'HOU'], pasarelas: ['JFK', 'MIA', 'DFW', 'SFO'], adultos: 1, maleta: true,
      horas_min: 3, horas_max: 12, moneda: 'EUR', sumar_iberia: false, excluir_aerolineas: [], ...peticion}}, ...extra};
}
const errorGoogle = (motivo, extra) => ({id: 'x', estado: 'error_google', fase: motivo, motivo, avisos: [], hechas: 28, total: 28, consultas_ok: 0, consultas_error: 28,
  errores_parseo: 0, respuestas_sin_datos: 0, vuelos_ilegibles: 0, errores: ['MAD→JFK 2030-03-05 [ES]: fallo'], resultado: null, destino: 'Houston',
  fecha_busqueda: '2030-01-02T10:00:00Z', peticion: {fecha_ida: '2030-03-05', fecha_vuelta: null, destinos: ['IAH']}, ...extra});
const MOTIVO_BLOQUEO = 'Google está limitando o bloqueando las consultas. Sin respuesta para 14 de 14 ciudades de Iberia: no se puede dar un resultado fiable. Prueba dentro de un rato.';
const MOTIVO_FORMATO = 'Google ha cambiado su página y no se pueden leer los vuelos. Sin respuesta para 14 de 14 ciudades de Iberia: no se puede dar un resultado fiable. Hay que adaptar el buscador.';

const FORM = {tramos: 'ambos', fecha_ida: '2030-03-05', fecha_vuelta: '2030-03-19', destino: 'houston', destinos: ['IAH', 'HOU'], adultos: '1', horas_max: '12',
  horas_min: '3', horas_cambio: '12', pasarelas: ['JFK', 'MIA'], mercados: ['ES', 'US'], maleta: true, sumar_iberia: false, codigo_compartido: false,
  cambiar_aeropuerto: true, excluir_aerolineas: ['Frontier']};

// Respuestas de GitHub de mentira: {estado, cuerpo, cabeceras} o 'corte'
function respuesta(r) {
  if (r === 'corte') return Promise.reject(new TypeError('Failed to fetch'));
  const [status, cuerpo, cab] = r;
  return Promise.resolve({ok: status >= 200 && status < 300, status, headers: {get: (k) => (cab || {})[k.toLowerCase()] || null},
    json: () => (cuerpo === undefined ? Promise.reject(new SyntaxError('vacío')) : Promise.resolve(JSON.parse(JSON.stringify(cuerpo))))});
}

class Memoria {
  constructor(d) { this.d = {...d}; }
  getItem(k) { return k in this.d ? this.d[k] : null; }
  setItem(k, v) { this.d[k] = String(v); }
  removeItem(k) { delete this.d[k]; }
}

// ------------------------------------------------------------ la lógica

function pruebaFormulario() {
  console.log('Formulario');
  const hoy = '2030-01-10';
  const errores = (cambios) => V.validar({...FORM, ...cambios}, hoy).errores;
  const {errores: bien, peticion} = V.validar(FORM, hoy);
  igual(bien, [], 'formulario bueno: sin errores');
  igual(peticion, {origen: 'MAD', moneda: 'EUR', fecha_ida: '2030-03-05', fecha_vuelta: '2030-03-19', destinos: ['IAH', 'HOU'], pasarelas: ['JFK', 'MIA'],
    mercados: ['ES', 'US'], adultos: 1, horas_max: 12, horas_min: 3, horas_cambio: 12, maleta: true, sumar_iberia: false, codigo_compartido: false,
    cambiar_aeropuerto: true, excluir_aerolineas: ['Frontier']}, 'petición: los nombres y tipos que espera el motor');
  for (const campo of ['adultos', 'horas_max', 'horas_min', 'horas_cambio']) {
    for (const vacio of ['', '  ', null, undefined]) {
      const e = errores({[campo]: vacio});
      comprobar(e.length === 1 && e[0].campo === campo && /^Escribe .* \(de \d+ a \d+/.test(e[0].texto), `${campo} vacío (${vacio}): aviso claro`);
    }
    for (const malo of ['abc', 'NaN', 'Infinity', '1e999', '0x10', '100', '-1']) comprobar(errores({[campo]: malo})[0].campo === campo, `${campo} = ${malo}: se rechaza`);
  }
  comprobar(/sin decimales/.test(errores({adultos: '1,5'})[0].texto), 'adultos: sin decimales');
  comprobar(V.validar({...FORM, horas_min: '3,5'}, hoy).peticion.horas_min === 3.5, 'escala: vale la coma decimal');
  comprobar(/no puede ser mayor/.test(errores({horas_min: '20'})[0].texto), 'escala mínima mayor que la máxima');
  comprobar(/ida ya ha pasado/.test(errores({fecha_ida: '2030-01-09'})[0].texto), 'ida en el pasado: se rechaza');
  comprobar(/vuelta ya ha pasado/.test(errores({tramos: 'vuelta', fecha_vuelta: '2029-12-31'})[0].texto), 'vuelta en el pasado: se rechaza');
  igual(errores({fecha_ida: hoy}), [], 'hoy vale');
  comprobar(/antes que la ida/.test(errores({fecha_vuelta: '2030-03-04'})[0].texto), 'vuelta antes que la ida');
  comprobar(errores({fecha_ida: '', fecha_vuelta: ''}).length === 2 && /no es válida/.test(errores({fecha_ida: '2030-02-30'})[0].texto), 'fechas vacías o imposibles');
  const solo = V.validar({...FORM, tramos: 'ida', fecha_vuelta: '2020-01-01'}, hoy);
  comprobar(!solo.errores.length && solo.peticion.fecha_vuelta === '', 'solo ida: no mira ni manda la vuelta');
  comprobar(/no es un código/.test(errores({destino: 'otro', otro_destino: 'LAS, Denver'})[0].texto) && /Escribe el código/.test(errores({destino: 'otro', otro_destino: ''})[0].texto), 'otro destino: códigos de 3 letras');
  igual(V.validar({...FORM, destino: 'otro', otro_destino: 'las den'}, hoy).peticion.destinos, ['LAS', 'DEN'], 'otro destino: varios');
  for (const g of ['destinos', 'pasarelas', 'mercados']) comprobar(errores({[g]: []})[0].campo === g, `${g}: al menos uno`);
  comprobar(V.hoyLocal(new Date(2030, 0, 5, 23, 30)) === '2030-01-05', 'hoy: el día del dispositivo, no el de UTC');
  comprobar(V.idValido(V.nuevoId()) && V.nuevoId(new Date('2030-01-02T03:04:05Z'), [0, 1, 2, 35, 36, 255]).startsWith('20300102030405-abc9a'), 'identificador: válido para el motor');
  for (const malo of ['indice', '../../x', 'corto', 'Mayus-123', 'a'.repeat(41), 'prueba-1\n', null]) comprobar(!V.idValido(malo), `identificador malo: ${malo}`);
}

function pruebaAlmacen() {
  console.log('Llave y ajustes guardados');
  const local = new Memoria({'vuelos-rama': 'vieja', 'vuelos-token': 'k1'}), sesion = new Memoria();
  const a = V.crearAlmacen(local, sesion);
  comprobar(!('vuelos-rama' in local.d), 'la rama guardada por la versión anterior se borra');
  comprobar(a.token() === 'k1' && a.modoToken() === 'dispositivo', 'llave recordada en el dispositivo');
  a.guardarToken('k2', 'sesion');
  comprobar(a.token() === 'k2' && a.modoToken() === 'sesion' && !('vuelos-token' in local.d), 'solo esta sesión: no queda copia en el dispositivo');
  a.guardarToken('k3', 'dispositivo');
  comprobar(local.d['vuelos-token'] === 'k3' && !('vuelos-token' in sesion.d), 'recordar: no queda copia en la sesión');
  const lleno = {getItem: () => null, setItem: () => { throw new Error('lleno'); }, removeItem: () => {}};
  const conUna = new Memoria({'vuelos-token': 'k1'});
  comprobar(V.crearAlmacen(conUna, lleno).guardarToken('k9', 'sesion') === false && conUna.d['vuelos-token'] === 'k1', 'si no se puede guardar la nueva, la anterior no se pierde');
  comprobar(V.crearAlmacen(null, null).token() === '', 'sin almacenamiento, no se rompe');
  for (const [t, r] of [['yo/mi-repo', 'yo/mi-repo'], [' https://github.com/yo/repo.git ', 'yo/repo'], ['yo', ''], ['yo/', ''], ['yo/a/b', ''], ['yo/..', ''], ['yo/x?y=1', ''], ['<b>/x', '']]) {
    comprobar(V.limpiarRepo(t) === r, `repositorio: ${t}`);
  }
}

async function pruebaGitHub() {
  console.log('GitHub');
  const gh = (respuestas) => {
    const pedidas = [];
    return {pedidas, gh: V.crearGitHub({repo: 'yo/repo', token: 'secreta', fetch: (u, o) => {
      pedidas.push({u: u.replace('https://api.github.com/repos/yo/repo', ''), o});
      return respuesta(respuestas(pedidas[pedidas.length - 1].u, o, pedidas.length));
    }})};
  };
  const tipo = async (r, hacer) => { const x = gh(() => r); return falla(() => (hacer || ((g) => g.rama()))(x.gh)); };
  let e = await tipo([401, {message: 'Bad credentials'}]);
  comprobar(e.tipo === 'llave' && !e.temporal && /sigue guardada/.test(e.message), '401: la llave no vale, pero sigue guardada');
  e = await tipo([403, {message: 'Resource not accessible by personal access token'}], (g) => g.resultado('prueba-1'));
  comprobar(e.tipo === 'permiso' && /Contents/.test(e.message) && /sigue guardada/.test(e.message), '403 al leer: falta Contents');
  e = await tipo([403, {message: 'API rate limit exceeded'}, {'x-ratelimit-remaining': '0', 'x-ratelimit-reset': String(Math.floor(Date.now() / 1000) + 600)}]);
  comprobar(e.tipo === 'limite' && e.temporal && /10 min/.test(e.message) && e.esperar === 300000, '403 por límite: es otra cosa, y se quita solo');
  e = await tipo([429, {message: 'x'}, {'retry-after': '30'}]);
  comprobar(e.tipo === 'limite' && e.esperar === 30000, '429: espera lo que pide GitHub');
  e = await tipo([404, {message: 'Not Found'}]);
  comprobar(e.tipo === 'no_existe' && /repositorio/.test(e.message), '404 al conectar: no encuentra el repositorio');
  e = await tipo([404, {message: 'Not Found'}], (g) => g.lanzar('prueba-1', {}));
  comprobar(e.tipo === 'no_existe', '404 al lanzar');
  comprobar((await tipo('corte')).tipo === 'red' && (await tipo([502, {}])).temporal, 'sin red o con GitHub fallando: es pasajero');

  let x = gh((u) => (u === '' ? [200, {default_branch: 'principal'}] : [204]));
  await x.gh.lanzar('prueba-1', {fecha_ida: '2030-03-05'});
  const cuerpo = JSON.parse(x.pedidas[1].o.body);
  comprobar(x.pedidas[1].u === '/actions/workflows/buscar-web.yml/dispatches' && cuerpo.ref === 'principal' && cuerpo.inputs.id === 'prueba-1'
    && JSON.parse(cuerpo.inputs.peticion).fecha_ida === '2030-03-05', 'lanzar: pregunta la rama por defecto y la usa');
  comprobar(x.pedidas.every((p) => p.o.headers.Authorization === 'Bearer secreta' && p.o.cache === 'no-store' && !p.u.includes('secreta')), 'la llave va en la cabecera, nunca en la dirección');
  // la rama cambia entre medias
  let ramas = ['vieja', 'nueva'];
  x = gh((u, o) => (u === '' ? [200, {default_branch: ramas.shift()}] : JSON.parse(o.body).ref === 'nueva' ? [204] : [422, {message: 'No ref found for: vieja'}]));
  comprobar(await x.gh.lanzar('prueba-1', {}) === 'nueva', 'lanzar: si la rama ya no existe, la vuelve a preguntar');
  x = gh((u, o) => (u === '' ? [200, {default_branch: 'rara'}] : JSON.parse(o.body).ref === 'main' ? [204] : [404, {}]));
  comprobar(await x.gh.lanzar('prueba-1', {}) === 'main', 'lanzar: respaldo en main');
  comprobar(await gh(() => [200, {}]).gh.rama() === 'main', 'sin rama en la respuesta: main');
  x = gh(() => [403, {message: 'Resource not accessible'}]);
  await falla(() => x.gh.lanzar('prueba-1', {}));
  comprobar(x.pedidas.length === 1, 'lanzar: con 403 no insiste');

  comprobar(await gh(() => [404, {}]).gh.resultado('prueba-1') === null, 'resultado que aún no está: null');
  comprobar((await falla(() => gh(() => [200, [1]]).gh.resultado('prueba-1'))).tipo === 'ilegible', 'resultado con otra forma: ilegible');
  comprobar((await falla(() => gh(() => [200, {}]).gh.resultado('../x'))).tipo === 'id', 'identificador raro: no se pide');
  x = gh((u) => (u.includes('indice.json') ? [404, {}] : [200, [{name: 'indice.json'}, {name: '20300102101112-abc.json'}, {name: 'prueba-1.json'}, {name: 'LEEME.md'}]]));
  igual((await x.gh.busquedas()).map((b) => [b.id, b.fecha]), [['20300102101112-abc', '2030-01-02T10:11:12Z'], ['prueba-1', '']], 'sin índice: lista la carpeta');
  comprobar((await falla(() => gh(() => [403, {}]).gh.busquedas())).tipo === 'permiso', 'búsquedas: un 403 no se disimula');
}

async function pruebaEspera() {
  console.log('Espera del resultado');
  const RED = new V.ErrorGitHub('red', 'x', {temporal: true});
  async function esperar(pasos, extra) {
    let i = 0, reloj = 0;
    const avisos = [], pausas = [];
    const r = {avisos, pausas};
    try {
      r.estado = await V.esperarResultado({id: 'prueba-1', inicio: 0, ahora: () => reloj, sigue: () => i < 2000, avisar: (a) => avisos.push(a),
        dormir: async (ms) => { pausas.push(ms); reloj += ms; },
        gh: {resultado: async () => { const p = pasos(i++); if (p instanceof Error) throw p; return p; },
          ejecucion: async () => ({estado: 'in_progress', final: '', url: 'https://github.com/x'})}, ...(extra ? extra(() => reloj) : {})});
    } catch (e) { r.error = e; }
    return r;
  }
  let r = await esperar((i) => (i === 0 ? null : i < 5 ? RED : {estado: 'terminado'}));
  comprobar(r.estado && r.estado.estado === 'terminado', 'cuatro cortes seguidos: sigue y acaba');
  comprobar(r.avisos.filter((a) => a.corte).length === 4 && /vuelvo a intentar/.test(r.avisos[1].texto) && r.pausas.every((p) => p === 5000), 'cada corte avisa y repite a los 5 s');
  r = await esperar((i) => (i % (V.MAX_CORTES - 1) ? RED : i > 100 ? {estado: 'terminado'} : null));
  comprobar(!!r.estado, 'los cortes solo cuentan si son seguidos');
  r = await esperar(() => RED);
  comprobar(r.error && r.error.retomable && r.pausas.length === V.MAX_CORTES - 1, 'sin red mucho rato: para, y se puede seguir');
  r = await esperar((i) => (i ? {estado: 'terminado'} : new V.ErrorGitHub('limite', 'x', {temporal: true, esperar: 120000})));
  comprobar(r.estado && r.pausas[0] === 120000, 'límite de GitHub: espera lo que pide');
  r = await esperar(() => new V.ErrorGitHub('permiso', 'x'));
  comprobar(r.error && r.error.tipo === 'permiso' && !r.pausas.length, 'falta de permiso: no insiste');
  const con = (ejecucion) => () => ({gh: {resultado: async () => null, ejecucion: async () => ejecucion}});
  r = await esperar(() => null, con({estado: 'completed', final: 'failure', url: 'https://github.com/x'}));
  comprobar(r.error.tipo === 'sin_resultado' && r.error.url, 'acaba sin dejar resultado: lo dice, con enlace');
  r = await esperar(() => null, con(null));
  comprobar(r.error.tipo === 'no_lanzada', 'no aparece en GitHub: no se queda esperando para siempre');
  r = await esperar(() => null, con({estado: 'queued', final: '', url: ''}));
  comprobar(r.error.tipo === 'tarda' && /En cola/.test(r.avisos[0].texto), 'en cola: lo dice');
  comprobar(await V.esperarResultado({sigue: () => false}) === null, 'dejar de esperar');
}

function pruebaEstados() {
  console.log('Estados del motor');
  comprobar(V.avisoDe(busqueda(sentido([]))) === null, 'terminado: sin aviso');
  let a = V.avisoDe(errorGoogle(MOTIVO_BLOQUEO));
  comprobar(a.nivel === 'error' && /bloqueado/.test(a.titulo) && a.texto === MOTIVO_BLOQUEO && a.cuentas.join() === '0 consultas bien,28 con fallo', 'bloqueo: título, motivo real y contadores');
  a = V.avisoDe(errorGoogle(MOTIVO_FORMATO, {errores_parseo: 28}));
  comprobar(/cambiado su página/.test(a.titulo) && a.cuentas.includes('28 páginas que no se entienden'), 'página cambiada');
  comprobar(/bloqueado/.test(V.avisoDe(errorGoogle('Google pide una comprobación («Verifying…»)')).titulo), 'Verifying…: cuenta como bloqueo');
  comprobar(/no ha contestado/.test(V.avisoDe(errorGoogle('han fallado las consultas a Google. Sin respuesta para 7 de 7 ciudades')).titulo), 'fallo de red');
  a = V.avisoDe(busqueda(sentido([]), {estado: 'parcial_con_errores', motivo: 'Resultado incompleto: sin respuesta para 1 de 7 ciudades de Iberia (han fallado las consultas a Google)', consultas_error: 2}));
  comprobar(a.nivel === 'aviso' && a.titulo === 'Resultado incompleto' && a.texto.startsWith('Sin respuesta para 1 de 7'), 'parcial: qué falta');
  a = V.avisoDe({estado: 'error', fase: 'Datos incorrectos: x.', motivo: 'Datos incorrectos: x.', errores: [], resultado: null});
  comprobar(a.titulo === 'La búsqueda no se hizo' && a.texto === 'Datos incorrectos: x.', 'datos incorrectos');
  comprobar(/Puede faltar/.test(V.avisoDe({estado: 'terminado', errores: ['x', 'y'], resultado: {}}).titulo), 'búsqueda antigua «terminada» con fallos: avisa');

  const opciones = [opcion(0, 1000, 90, 'Spirit'), opcion(1, 600, 95), opcion(2, 200, 130), opcion(3, 300, 140, 'Delta')];
  const res = {ida: sentido(opciones, {recortado: true, total_combinaciones_validas: 657}), vuelta: null};
  let f = V.filtrar(res, 72, []);
  comprobar(f.total === 90 && f.ida.recortado && f.ida.guardadas === 4 && f.ida.total === 657, 'recorte: cuántas se guardaron de cuántas');
  f = V.filtrar(res, 5, ['delta']);
  comprobar(f.total === 130 && f.ida.opciones.length === 1 && f.ida.sanas === 4, 'filtros: escala y aerolínea');
  igual(V.filtrar(res, 72, []).ida.porCiudad.map((o) => o.total), [90, 95], 'por ciudad: la más barata de cada una');
  const vieja = V.recorteDe({opciones, num_opciones: 200});
  comprobar(vieja.recortado && vieja.total === 200, 'recorte en las búsquedas antiguas');
  comprobar(!V.recorteDe({opciones, num_opciones: 4}).recortado, 'sin recorte');
  comprobar(V.filtrar({ida: {opciones: [null, 5, {}, {...opciones[0], total: '90'}, {...opciones[0], iberia: null}, opciones[1]]}}, 72, []).ida.opciones.length === 1, 'opciones rotas: se saltan');

  const tabla = busqueda(sentido(opciones)).resultado;
  let e = V.enlacesDe(tabla, opciones[0]);
  comprobar(e.principal.nombre === 'Google Flights' && e.otras.length === 1 && e.iberia.length === 1, 'enlaces: de la tabla común');
  comprobar(V.enlacesDe(tabla, opcion(0, 200, 90, 'Southwest')).principal.nombre === 'Southwest', 'Southwest: primero su web');
  e = V.enlacesDe({}, {...opciones[0], enlaces: {Kayak: 'https://www.kayak.es/x', Malo: 'javascript:alert(1)', Otro: 'http://x.com', Raro: 'https://x.com/"onclick='}, enlaces_iberia: null});
  igual([e.principal.nombre, e.otras.length], ['Kayak', 0], 'enlaces antiguos dentro de la opción; los que no son https, fuera');
  comprobar(V.enlacesDe({enlaces: {internos: {}}}, {...opciones[0], enlaces_ref: 'constructor'}).principal === null, 'clave de enlaces rara');
  comprobar(V.equipajeDe(['Frontier Airlines']).menosQueIberia && !V.equipajeDe(['United']).menosQueIberia && V.equipajeDe(['Otra']) === null, 'equipaje');
  igual([V.fmtEspera(65), V.fmtEspera(1495), V.fmtEspera(180), V.fmtEspera(null)], ['1 h 5 min', '1 d 55 min', '3 h', '—'], 'escala en palabras');
}

function pruebaHistorial() {
  console.log('Historial y gráfico');
  const linea = (id, dia, precio, extra) => ({id, fecha_busqueda: `2030-01-${dia}T10:00:00Z`, ida: '2030-03-05', vuelta: '2030-03-19', destino: 'Houston', mejor_precio: precio,
    estado: 'terminado', moneda: 'EUR', adultos: 1, maleta: true, horas_max: 12, sumar_iberia: false, ...extra});
  const indice = [linea('busqueda-4', '09', 170), linea('busqueda-3', '07', null, {estado: 'error_google'}), linea('busqueda-2', '05', 150, {horas_max: 30}),
    linea('busqueda-1', '02', 200), linea('otra-fecha', '08', 99, {vuelta: '2030-03-20'}), linea('sin-maleta', '08', 80, {maleta: false})];
  const g = V.agrupar(V.leerIndice([...indice, {id: '../malo'}, null, 7, {id: 'roto-01', ida: 5, mejor_precio: '9', estado: {}}]));
  igual(g.map((x) => x.busquedas.length), [4, 1, 1, 1], 'grupos: mismo viaje, mismos viajeros y misma maleta');
  igual(g[0].serie.map((b) => b.precio), [200, 150, 170], 'serie: de la más antigua a la más nueva, sin las fallidas');
  const d = V.grafico(g[0].serie);
  igual([d.puntos.length, d.min, d.max, d.cambio], [3, 150, 200, -30], 'gráfico: mínimo, máximo y cambio');
  comprobar(/^M[\d.]+ [\d.]+(L[\d.]+ [\d.]+){2}$/.test(d.linea), `gráfico: la línea pasa por todos (${d.linea})`);
  comprobar(d.puntos[0].x < d.puntos[1].x && d.puntos[1].x < d.puntos[2].x && d.puntos[1].y > d.puntos[2].y && d.puntos[2].y > d.puntos[0].y, 'gráfico: el tiempo hacia la derecha y lo caro arriba');
  comprobar(d.puntos.every((p) => p.x >= 0 && p.x <= d.ancho && p.y >= 0 && p.y <= d.alto), 'gráfico: nada fuera del dibujo');
  igual(d.puntos.map((p) => [p.minimo, p.otra]), [[false, false], [true, true], [false, false]], 'gráfico: el más bajo y el que no es comparable');
  comprobar(V.grafico(g[1].serie) === null && V.grafico([]) === null, 'con una sola búsqueda no hay gráfico');
  const plano = V.grafico([{precio: 100, fecha: '', horas_max: 1}, {precio: 100, fecha: '', horas_max: 1}]);
  comprobar(plano.guias.length === 1 && Number.isFinite(plano.puntos[0].y), 'precio que no cambia: sin dividir entre cero');
}

function pruebaCoche() {
  console.log('Coche');
  const c = V.cocheSano(null);
  comprobar(c.zona === '' && c.edad === 30, 'sin zona de fábrica y con 30 años');
  igual([V.diasAlquiler('2030-03-05T10:00', '2030-03-05T15:00'), V.diasAlquiler('2030-03-05T10:00', '2030-03-06T10:00'), V.diasAlquiler('2030-03-05T10:00', '2030-03-06T10:30'),
    V.diasAlquiler('2030-03-05T10:00', '2030-03-07T10:00')], [1, 1, 2, 2], 'días de alquiler');
  // a mano: (55 + 35 + 0) × días + 50; +25 %; + 8 × días; + 30 de gasolina
  igual([V.costeCoche(c, 1, false, true).usd, V.costeCoche(c, 2, false, true).usd], [Math.round(140 * 1.25 + 8 + 30), Math.round(230 * 1.25 + 16 + 30)], 'coste de 1 y de 2 días');
  comprobar(V.costeCoche(c, 2, true, false).eur === Math.round(((55 + 65) * 2 + 50) * 1.12 * 0.86 + (4 + 30) * 0.86), 'coste de 2 días recogiendo en la ciudad');
  comprobar(V.costeCoche({...c, edad: 24}, 2, false, true).usd - V.costeCoche(c, 2, false, true).usd === Math.round(30 * 2 * 1.25), 'recargo por edad: solo con menos de 25, y por día');
  igual([V.horaOficina('2030-03-05T22:20', true).iso, V.horaOficina('2030-03-05T05:00', false).iso, V.horaOficina('2030-03-05T12:00', true).movida, V.horaOficina('2030-03-05T07:00', true).iso],
    ['2030-03-06T09:00', '2030-03-04T17:00', false, '2030-03-05T09:00'], 'oficina cerrada');

  const res = busqueda(sentido([], {iberias: [vuelo('MAD', 'DFW', '2030-03-05T12:00', '2030-03-05T17:30', 500, 'Iberia', 'IB 9'), vuelo('MAD', 'JFK', '2030-03-05T12:00', '2030-03-05T15:00', 1, 'Iberia', 'IB 1')]})).resultado;
  let v = V.viajesCoche(res, c);
  comprobar(v.viajes.length === 1 && v.viajes[0].recogida === '2030-03-05T19:00' && v.viajes[0].entrega === '2030-03-06T09:00' && v.viajes[0].dias === 1, 'ida: aterriza, coge el coche y lo deja al abrir');
  v = V.viajesCoche(res, {...c, conducir: 23});
  comprobar(v.viajes[0].dias === 2, 'si pasa de 24 horas, son 2 días');
  res.peticion.fecha_vuelta = '2030-03-19';
  res.vuelta = sentido([], {iberias: [vuelo('DFW', 'MAD', '2030-03-19T13:00', '2030-03-20T05:00', 500, 'Iberia', 'IB 8')]});
  v = V.viajesCoche(res, c).viajes[1];
  comprobar(v.sentido === 'vuelta' && v.recogida === '2030-03-18T17:00' && v.entrega === '2030-03-19T10:00' && v.movida, 'vuelta: si la oficina está cerrada, lo recoge la víspera');
  igual(V.viajesCoche(busqueda(sentido([], {ciudades_sin_datos: ['DFW']})).resultado, c).sinVuelo[0].porque, 'sin_datos', 'si Google no contesta sobre Dallas, no dice que no hay vuelo');
  comprobar(V.viajesCoche(busqueda(sentido([]), {}, {destinos: ['LAS']}).resultado, c) === null, 'otro destino: sin coche');

  const enlaces = (cc, viaje) => Object.fromEntries(V.enlacesCoche(viaje || V.viajesCoche(res, cc).viajes[0], cc).map((x) => [x.nombre, new URL(x.url)]));
  const e = enlaces({...c, edad: 41, zona: 'Barrio Inventado 7'}), vuelta = enlaces({...c, zona: 'Barrio Inventado 7'}, v);
  comprobar(e['Avis España'].searchParams.get('hire-country') === 'ES', 'Avis España: país ES');
  igual([e['Avis España'].searchParams.get('hire-location'), e['Avis España'].searchParams.get('return-location'), vuelta['Avis España'].searchParams.get('hire-location')], ['DFW', 'IAH', 'IAH'], 'Avis: aeropuertos, en su orden');
  const edades = (x) => Object.values(x).flatMap((u) => [...u.searchParams].filter(([k]) => /^(drivers?)?_?age$|edad/i.test(k)).map(([, y]) => y));
  comprobar(edades(e).length > 0 && edades(e).every((x) => x === '41') && edades(enlaces(c)).every((x) => x === '30'), `edad: la misma en todos los enlaces (${edades(e)})`);
  comprobar(e['Expedia.es'].searchParams.get('loc2') === 'Barrio Inventado 7' && vuelta['Expedia.es'].searchParams.get('locn') === 'Barrio Inventado 7' && /Barrio%20Inventado%207/.test(e.Priceline.href), 'zona del usuario en los enlaces');
  comprobar(enlaces(c)['Expedia.es'].searchParams.get('loc2') === 'Houston, TX', 'sin zona: solo la ciudad');
  const mapas = V.mapasCoche({...c, zona: 'Barrio Inventado 7'}).map((x) => decodeURIComponent(x.url));
  comprobar(mapas.length === 2 && mapas.every((x) => x.includes('Barrio Inventado 7')) && V.mapasCoche(c).every((x) => decodeURIComponent(x.url).includes('Houston, TX')), 'mapas: con la zona escrita');
  const raro = V.cocheSano({zona: '<img src=x onerror="x">', edad: '40', tarifa: '<b>', gasolina: 1e9, peajes: -1, cambio: NaN, otra: 1});
  igual([raro.edad, raro.tarifa, raro.gasolina, raro.peajes, raro.cambio, 'otra' in raro], [30, 55, 30, 0, 0.86, false], 'ajustes guardados raros: vuelve a los típicos');
  comprobar(!/[<>"]/.test(raro.zona) && V.cocheSano({zona: 'x'.repeat(500)}).zona.length === 80, 'zona guardada: sin etiquetas y corta');
}

// ------------------------------------------------------------ un DOM mínimo, para probar la página sin navegador

class Nodo {
  constructor() { this.hijos = []; this.padre = null; }
  get firstChild() { return this.hijos[0] || null; }
  appendChild(n) { if (n.padre) n.padre.hijos = n.padre.hijos.filter((x) => x !== n); n.padre = this; this.hijos.push(n); return n; }
  replaceChildren(...n) { for (const x of this.hijos) x.padre = null; this.hijos = []; n.forEach((x) => this.appendChild(x)); }
  get textContent() { return this.hijos.map((x) => x.textContent).join(''); }
  set textContent(t) { this.replaceChildren(); if (t !== '') this.appendChild(new Texto(t)); }
}
class Texto extends Nodo {
  constructor(t) { super(); this.t = String(t); }
  get textContent() { return this.t; }
}
const PROHIBIDO = () => { throw new Error('HTML sin escapar'); };
class Elemento extends Nodo {
  constructor(tag) { super(); this.tagName = tag.toUpperCase(); this.at = {}; this.oyentes = {}; this.valor = null; this.marcada = null; }
  setAttribute(k, v) { this.at[k] = String(v); }
  getAttribute(k) { return k in this.at ? this.at[k] : null; }
  removeAttribute(k) { delete this.at[k]; }
  get id() { return this.at.id || ''; }
  get hidden() { return 'hidden' in this.at; }
  set hidden(v) { if (v) this.at.hidden = ''; else delete this.at.hidden; }
  get open() { return 'open' in this.at; }
  set open(v) { const antes = this.open; if (v) this.at.open = ''; else delete this.at.open; if (antes !== !!v) this.emitir('toggle'); }
  get value() { return this.valor === null ? this.at.value || '' : this.valor; }
  set value(v) { this.valor = String(v); }
  get checked() { return this.marcada === null ? 'checked' in this.at : this.marcada; }
  set checked(v) {
    this.marcada = !!v;
    if (v && this.at.type === 'radio') for (const x of documento.querySelectorAll(`input[name="${this.at.name}"]`)) if (x !== this) x.marcada = false;
  }
  set innerHTML(_) { PROHIBIDO(); }
  set outerHTML(_) { PROHIBIDO(); }
  insertAdjacentHTML() { PROHIBIDO(); }
  get classList() {
    const l = () => (this.at.class || '').split(/\s+/).filter(Boolean);
    const poner = (x) => { this.at.class = x.join(' '); };
    return {contains: (c) => l().includes(c), remove: (c) => poner(l().filter((x) => x !== c)), toggle: (c, si) => poner(si ? [...l().filter((x) => x !== c), c] : l().filter((x) => x !== c))};
  }
  *todos() { for (const x of this.hijos) if (x instanceof Elemento) { yield x; yield* x.todos(); } }
  cumple(sel) {
    const [, tag, resto] = /^([a-z0-9]*)(.*)$/.exec(sel);
    if (tag && this.tagName !== tag.toUpperCase()) return false;
    return [...resto.matchAll(/\.([\w-]+)|#([\w-]+)|\[([\w-]+)(?:="([^"]*)")?\]/g)].every(([, clase, id, at, v]) => (clase ? this.classList.contains(clase)
      : id ? this.id === id : at in this.at && (v === undefined || this.at[at] === v)));
  }
  querySelectorAll(sel) { return [...this.todos()].filter((x) => sel.split(',').some((y) => x.cumple(y.trim()))); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  closest(sel) { let x = this; while (x instanceof Elemento) { if (x.cumple(sel)) return x; x = x.padre; } return null; }
  addEventListener(t, f) { (this.oyentes[t] = this.oyentes[t] || []).push(f); }
  emitir(t) { const ev = {type: t, target: this, currentTarget: this, preventDefault() {}}; return Promise.all((this.oyentes[t] || []).map((f) => f(ev))); }
  focus() { documento.activeElement = this; }
}
let documento;

// Lee index.html (etiquetas bien cerradas, como comprueba tests/probar.py)
function leerHtml(html) {
  const raiz = new Elemento('html');
  const pila = [raiz];
  const VACIAS = new Set(['meta', 'link', 'input', 'br', 'img', 'hr']);
  for (const [, cierre, tag, atributos, texto] of html.replace(/<!--[\s\S]*?-->|<!doctype[^>]*>/gi, '').matchAll(/<(\/?)([a-z][a-z0-9]*)((?:\s+[\w-]+(?:="[^"]*")?)*)\s*>|([^<]+)/gi)) {
    if (texto) { pila[pila.length - 1].appendChild(new Texto(texto)); continue; }
    if (cierre) { pila.pop(); continue; }
    const el = new Elemento(tag);
    for (const [, k, v] of atributos.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) el.at[k] = v || '';
    pila[pila.length - 1].appendChild(el);
    if (!VACIAS.has(tag.toLowerCase())) pila.push(el);
  }
  raiz.getElementById = (id) => [...raiz.todos()].find((x) => x.id === id) || null;
  raiz.createElement = (t) => new Elemento(t);
  raiz.createElementNS = (_, t) => new Elemento(t);
  raiz.createTextNode = (t) => new Texto(t);
  return raiz;
}

const poner = (k, v) => Object.defineProperty(globalThis, k, {value: v, configurable: true, writable: true});
const respiro = () => new Promise((ok) => setImmediate(ok));
const deVerdad = {setTimeout: globalThis.setTimeout, clearTimeout: globalThis.clearTimeout, setInterval: globalThis.setInterval, clearInterval: globalThis.clearInterval};

/* Abre la página con lo guardado y las respuestas que toquen. contestar(ruta, opciones, n) → [estado, cuerpo, cabeceras] o 'corte' */
async function abrir(o) {
  documento = leerHtml(leer('index.html'));
  const local = new Memoria({'vuelos-repo': 'yo/repo', 'vuelos-token': 'secreta', ...o.local}), sesion = new Memoria(o.sesion);
  for (const k of Object.keys(local.d)) if (local.d[k] === null) delete local.d[k];
  const ventana = new Elemento('window'), pedidas = [];
  poner('document', documento);
  poner('localStorage', local);
  poner('sessionStorage', sesion);
  poner('navigator', {onLine: o.enLinea !== false});
  poner('addEventListener', (t, f) => ventana.addEventListener(t, f));
  poner('scrollTo', () => {});
  const lugar = {h: o.vista ? '#' + o.vista : '', get hash() { return this.h; }, set hash(v) { this.h = '#' + String(v).replace(/^#/, ''); ventana.emitir('hashchange'); }};
  poner('location', lugar);
  poner('fetch', (u, x) => { const ruta = u.replace('https://api.github.com/repos/yo/repo', ''); pedidas.push({ruta, x}); return respuesta((o.contestar || normal)(ruta, x || {}, pedidas.length)); });
  poner('setTimeout', (f) => { setImmediate(f); return 0; }); // las esperas de 5 s, sin esperar
  poner('clearTimeout', () => {});
  poner('setInterval', () => 0);
  poner('clearInterval', () => {});
  const app = path.join(CARPETA, 'app.js');
  delete require.cache[require.resolve(app)];
  require(app).iniciar();
  await reposo();
  const $ = (id) => documento.getElementById(id);
  return {$, local, sesion, pedidas, lugar, texto: (id) => $(id).textContent.replace(/\s+/g, ' ').trim(),
    pulsar: async (el) => { el.emitir('click'); await reposo(); }, enviar: async (id) => { $(id).emitir('submit'); await reposo(); }};
}
async function reposo() { for (let i = 0; i < 60; i++) await respiro(); }
function normal(ruta, x) {
  if (x.method === 'POST') return [204];
  if (ruta === '') return [200, {default_branch: 'main'}];
  if (ruta.includes('indice.json')) return [200, []];
  return [404, {message: 'Not Found'}];
}
const visible = (el) => { for (let x = el; x instanceof Elemento; x = x.padre) if (x.hidden) return false; return true; };
const ultimo = (estado) => ({'vuelos-resultado': JSON.stringify({id: 'prueba-1', estado})});

async function rellenar(p) {
  const d = new Date();
  d.setDate(d.getDate() + 60);
  p.$('fecha_ida').value = V.hoyLocal(d);
  d.setDate(d.getDate() + 10);
  p.$('fecha_vuelta').value = V.hoyLocal(d);
}

async function pruebaPaginaLlave() {
  console.log('Página: la llave no se pierde');
  const casos = [[403, 'Resource not accessible by personal access token', /Actions/], [404, 'Not Found', /No encuentro/], [401, 'Bad credentials', /no reconoce la llave/], [403, 'API rate limit exceeded', /límite/]];
  for (const [estado, mensaje, dice] of casos) {
    const p = await abrir({vista: 'buscar', contestar: (r, x) => (x.method === 'POST' ? [estado, {message: mensaje}] : normal(r, x))});
    await rellenar(p);
    await p.enviar('formulario');
    comprobar(p.local.d['vuelos-token'] === 'secreta', `${estado} al lanzar (${mensaje}): la llave sigue guardada`);
    comprobar(dice.test(p.texto('mensajes')) && !visible(p.$('progreso')) && !p.$('boton').disabled && !p.local.d['vuelos-pendiente'], `${estado}: dice qué pasa y deja repetir (${p.texto('mensajes').slice(0, 90)})`);
  }
  // también al leer, y con la llave en la sesión
  let p = await abrir({vista: 'guardadas', local: {'vuelos-token': null}, sesion: {'vuelos-token': 'deSesion'}, contestar: () => [403, {message: 'Resource not accessible'}]});
  comprobar(p.sesion.d['vuelos-token'] === 'deSesion' && /Contents/.test(p.texto('caja-guardadas')), '403 al leer la lista: la llave de la sesión sigue');
  comprobar(p.pedidas.every((x) => x.x.headers.Authorization === 'Bearer deSesion'), 'usa la llave de la sesión');

  p = await abrir({vista: 'ajustes'});
  comprobar(!visible(p.$('confirmar-llave')), 'cambiar llave: la pregunta no se ve de entrada');
  await p.pulsar(p.$('borrar-llave'));
  comprobar(p.local.d['vuelos-token'] === 'secreta' && visible(p.$('confirmar-llave')), 'cambiar llave: el primer toque solo pregunta');
  await p.pulsar(p.$('no-llave'));
  comprobar(p.local.d['vuelos-token'] === 'secreta' && !visible(p.$('confirmar-llave')), 'cambiar llave: se puede decir que no');
  await p.pulsar(p.$('borrar-llave'));
  await p.pulsar(p.$('si-llave'));
  comprobar(!('vuelos-token' in p.local.d) && p.local.d['vuelos-repo'] === 'yo/repo', 'cambiar llave: al confirmar se borra solo la llave');

  p = await abrir({vista: 'ajustes', contestar: () => [401, {message: 'Bad credentials'}]});
  p.$('token').value = 'mala';
  await p.enviar('form-ajustes');
  comprobar(p.local.d['vuelos-token'] === 'secreta' && /no reconoce/.test(p.texto('f-token')), 'pegar una llave que no vale: no pisa la que había');
  p = await abrir({local: {'vuelos-repo': null, 'vuelos-token': null}});
  comprobar(visible(p.$('v-ajustes')) && p.$('repo').value === '' && !p.pedidas.length, 'sin conectar: sale Ajustes, vacío y sin pedir nada');
  p.$('repo').value = 'yo/repo';
  p.$('token').value = ' nueva ';
  documento.querySelectorAll('input[name="modo"]').find((x) => x.at.value === 'sesion').checked = true;
  await p.enviar('form-ajustes');
  comprobar(p.sesion.d['vuelos-token'] === 'nueva' && !('vuelos-token' in p.local.d) && p.local.d['vuelos-repo'] === 'yo/repo' && /Conectado/.test(p.texto('mensajes')), 'solo esta sesión: la llave no llega al dispositivo');
  p = await abrir({vista: 'ajustes'});
  await p.pulsar(p.$('borrar-todo'));
  await p.pulsar(p.$('si-todo'));
  igual(p.local.d, {}, 'borrar todo: no queda nada');
}

async function pruebaPaginaBuscar() {
  console.log('Página: buscar');
  let p = await abrir({vista: 'buscar'});
  await rellenar(p);
  p.$('adultos').value = '';
  p.$('fecha_ida').value = '2020-01-01';
  p.$('horas_min').value = '';
  await p.enviar('formulario');
  comprobar(!p.pedidas.length && /ya ha pasado/.test(p.texto('f-fecha_ida')) && /Escribe el número de adultos/.test(p.texto('f-adultos')) && p.$('adultos').getAttribute('aria-invalid') === 'true', 'vacíos y fechas pasadas: no lanza nada y lo dice en cada campo');
  p.$('fecha_ida').value = p.$('fecha_vuelta').value;
  p.$('adultos').value = '1';
  await p.enviar('formulario');
  comprobar(p.$('mas-opciones').open && !visible(p.$('f-adultos')), 'si el fallo está en «Más opciones», la abre');

  // corte de red a mitad de la espera
  let id = '', n = 0;
  const bueno = busqueda(sentido(Array.from({length: 8}, (_, i) => opcion(i, 400, 123 + i))));
  p = await abrir({vista: 'buscar', contestar: (r, x) => {
    if (x.method === 'POST') { id = JSON.parse(x.body).inputs.id; return [204]; }
    if (r.startsWith(`/contents/resultados/${id}.json`)) { n++; return n === 1 ? [404, {}] : n < 5 ? 'corte' : [200, bueno]; }
    if (r.includes('/runs')) return [200, {workflow_runs: [{display_title: `Búsqueda web ${id}`, status: 'in_progress', conclusion: null, html_url: 'https://github.com/yo/repo/actions/runs/1'}]}];
    return normal(r, x);
  }});
  await rellenar(p);
  const fases = [];
  const fase = p.$('fase');
  const original = Object.getOwnPropertyDescriptor(Nodo.prototype, 'textContent');
  Object.defineProperty(fase, 'textContent', {get: original.get, set(t) { fases.push(t); original.set.call(this, t); }});
  await p.enviar('formulario');
  await reposo();
  comprobar(n === 5 && p.lugar.hash === '#resultado' && /123/.test(p.texto('precio')) && p.$('caja-resultado').querySelectorAll('.opcion').length === 3, 'tres cortes seguidos en la espera: acaba enseñando el resultado');
  comprobar(fases.some((x) => /Conexión cortada/.test(x)) && !/Failed to fetch/.test(documento.textContent), 'el corte se avisa sin alarmar');
  comprobar(p.pedidas.filter((x) => x.x.method === 'POST').length === 1, 'solo se lanza una vez');
  comprobar(!p.local.d['vuelos-pendiente'] && JSON.parse(p.local.d['vuelos-resultado']).id === id && !p.local.d['vuelos-resultado'].includes('secreta'), 'guarda el último resultado, sin la llave');

  // la página se cierra a mitad y se vuelve a abrir
  p = await abrir({local: {'vuelos-pendiente': JSON.stringify({id: 'pendiente-1', desde: Date.now() - 60000})}, contestar: (r, x) => (r.includes('pendiente-1') ? [200, bueno] : normal(r, x))});
  comprobar(p.lugar.hash === '#resultado' && /123/.test(p.texto('precio')), 'al volver a abrir, recoge la búsqueda que quedó a medias');
  p = await abrir({local: {'vuelos-pendiente': '{"id":"<b>","desde":1}'}});
  comprobar(!p.pedidas.length, 'pendiente raro: no se pide');

  // «solo ida» se recuerda
  p = await abrir({vista: 'buscar'});
  const ida = documento.querySelectorAll('input[name="tramos"]').find((x) => x.at.value === 'ida');
  ida.checked = true;
  ida.emitir('change');
  await p.$('formulario').emitir('change');
  const guardado = p.local.d['vuelos-form'];
  p = await abrir({vista: 'buscar', local: {'vuelos-form': guardado}});
  comprobar(documento.querySelectorAll('input[name="tramos"]').find((x) => x.checked).at.value === 'ida' && !visible(p.$('caja-vuelta')) && visible(p.$('caja-ida')), '«Solo ida» sigue puesto al volver');
}

async function pruebaPaginaResultado() {
  console.log('Página: resultado');
  const SIN_VUELO = /Sin vuelo directo/i;
  for (const [nombre, motivo, titulo] of [['bloqueo', MOTIVO_BLOQUEO, 'Google ha bloqueado la búsqueda'], ['Verifying…', 'Google ha bloqueado la consulta o pide una comprobación («Verifying…»)', 'Google ha bloqueado la búsqueda'],
    ['página cambiada', MOTIVO_FORMATO, 'Google ha cambiado su página']]) {
    const p = await abrir({vista: 'resultado', local: ultimo(errorGoogle(motivo))});
    const t = p.texto('caja-resultado');
    comprobar(t.includes(titulo) && t.includes(motivo) && t.includes('28 con fallo'), `error_google, ${nombre}: motivo y contadores arriba`);
    comprobar(!SIN_VUELO.test(t) && !/No hay combinaciones/.test(t), `error_google, ${nombre}: no dice que Iberia no vuele`);
  }
  let p = await abrir({vista: 'resultado', local: ultimo(busqueda(sentido([opcion(0, 400, 90)], {ciudades_sin_datos: ['BOS'], ciudades_sin_iberia: []}),
    {estado: 'parcial_con_errores', motivo: 'Resultado incompleto: sin respuesta para 1 de 7 ciudades de Iberia', consultas_error: 2}))});
  let t = p.texto('caja-resultado');
  comprobar(/Resultado incompleto/.test(t) && /no ha contestado sobre Boston/.test(t) && !SIN_VUELO.test(t) && t.indexOf('Resultado incompleto') < t.indexOf('90'), 'parcial: aviso arriba y ciudades sin respuesta');
  p = await abrir({vista: 'resultado', local: ultimo(busqueda(sentido([], {ciudades_sin_datos: ['JFK']}), {estado: 'parcial_con_errores', motivo: 'x'}))});
  comprobar(/No se sabe si hay combinaciones/.test(p.texto('opciones')), 'sin opciones y sin respuestas: no se sabe');

  const muchas = Array.from({length: 30}, (_, i) => opcion(i, 200 + i * 15, 100 + i, i % 3 ? 'United' : 'Spirit'));
  p = await abrir({vista: 'resultado', local: ultimo(busqueda(sentido(muchas, {recortado: true, total_combinaciones_validas: 657})))});
  const caja = p.$('caja-resultado'), tarjetas = () => caja.querySelectorAll('.opcion');
  const orden = [...caja.todos()];
  comprobar(tarjetas().length === 3 && /100/.test(tarjetas()[0].textContent), 'arriba, las tres mejores');
  comprobar(orden.indexOf(tarjetas()[2]) < orden.indexOf(p.$('coche')) && !p.$('coche').open && !p.$('filtros').open, 'los vuelos van antes que el coche; filtros y coche, plegados');
  comprobar(!p.$('aviso-recorte'), 'recorte: sin filtros no molesta');
  p.$('filtro-escala').value = '5';
  await p.$('filtro-escala').emitir('input');
  comprobar(/se guardaron 30 de las 657 combinaciones/.test(p.texto('aviso-recorte')) && /hasta 5 h/.test(p.texto('filtro-titulo')), 'recorte: al filtrar, avisa');
  comprobar(/Se ven 7 de 30/.test(p.texto('filtro-nota')), `filtro por escala (${p.texto('filtro-nota')})`);
  const spirit = documento.querySelectorAll('input[name="filtro-aerolinea"]').find((x) => x.value === 'Spirit');
  spirit.checked = false;
  await spirit.emitir('change');
  comprobar(p.local.d['vuelos-excluir'] === '["Spirit"]' && /Se ven 4 de 30/.test(p.texto('filtro-nota')), 'quitar una aerolínea: se aplica y se recuerda');
  comprobar(!tarjetas()[0].querySelector('.principal'), 'tarjeta cerrada: sin enlaces');
  tarjetas()[0].open = true;
  const boton = tarjetas()[0].querySelector('.principal');
  comprobar(boton && boton.at.href.startsWith('https://www.google.com/') && /noopener/.test(boton.at.rel) && tarjetas()[0].querySelectorAll('.principal').length === 1 && tarjetas()[0].querySelector('.mas-webs'), 'tarjeta abierta: un botón de compra y el resto en «Más webs»');
  await p.pulsar(caja.querySelector('.mas'));
  comprobar(tarjetas().length === 4, 'ver más');

  // coche: la zona se escribe, se guarda aquí y cambia los enlaces
  p.$('coche').open = true;
  comprobar(p.$('coche-zona').value === '' && p.$('coche-edad').value === '30' && /1 día/.test(p.texto('coche-viajes')), 'coche: zona vacía, 30 años y días de alquiler');
  p.$('coche-zona').value = 'Barrio Inventado 7';
  await p.$('coche-zona').emitir('change');
  comprobar(p.$('coche-viajes').querySelectorAll('a').some((a) => decodeURIComponent(a.at.href).includes('Barrio Inventado 7')) && JSON.parse(p.local.d['vuelos-coche']).zona === 'Barrio Inventado 7', 'coche: la zona llega a los enlaces');
  p.$('coche-edad').value = '';
  await p.$('coche-edad').emitir('change');
  comprobar(p.$('coche-edad').value === '30', 'coche: un número vacío vuelve al típico');

  p = await abrir({enLinea: false, local: ultimo(busqueda(sentido(muchas)))});
  comprobar(visible(p.$('v-resultado')) && /Guardado en este dispositivo/.test(p.texto('caja-resultado')), 'sin conexión: abre el último resultado');
  for (const raro of ['{', '[]', '{"id":"prueba-1","estado":{"estado":"terminado","resultado":{"ida":{"opciones":5},"peticion":7}}}', '{"id":"prueba-1","estado":{"estado":"terminado","resultado":{"ida":[]}}}']) {
    p = await abrir({vista: 'resultado', local: {'vuelos-resultado': raro}});
    comprobar(p.texto('caja-resultado').length > 10, `resultado guardado raro: no se rompe (${raro.slice(0, 20)})`);
  }
}

async function pruebaPaginaSegura() {
  console.log('Página: nada se interpreta como HTML');
  const X = '"><img src=x onerror=alert(1)><script>alert(1)</script>';
  const estado = busqueda(sentido([{...opcion(0, 300, 90, X), ciudad: X, enlaces: {[X]: 'https://example.com/', Malo: 'javascript:alert(1)'}, cambio_aeropuerto: true, aeropuerto_conexion: X}],
    {ciudades_sin_iberia: [X], ciudades_sin_datos: [X]}), {estado: 'parcial_con_errores', motivo: X, avisos: [X], errores: [X]}, {moneda: X, adultos: X, excluir_aerolineas: [X]});
  estado.resultado.destino = X;
  estado.resultado.ida.opciones[0].iberia.numeros = [X];
  estado.resultado.ida.opciones[0].domestico.precios_mercado = {[X]: 90, ES: 95};
  const local = {...ultimo(estado), 'vuelos-coche': JSON.stringify({zona: X, edad: X, tarifa: X, seguros: {a: X}}), 'vuelos-excluir': JSON.stringify([X, 5, null]),
    'vuelos-form': JSON.stringify({adultos: X, tramos: X, fecha_ida: X, pasarelas: [X], maleta: X})};
  const indice = [{id: 'prueba-1', fecha_busqueda: X, destino: X, ida: '2030-03-05', vuelta: X, mejor_precio: 5, estado: X, moneda: X}, {id: X}];
  const p = await abrir({vista: 'resultado', local, contestar: (r, x) => (r.includes('indice') ? [200, indice] : normal(r, x))});
  for (const d of p.$('caja-resultado').querySelectorAll('details')) d.open = true;
  for (const d of p.$('caja-resultado').querySelectorAll('details')) d.open = true; // los que nacen al abrir los de fuera
  p.lugar.hash = 'guardadas';
  await reposo();
  const etiquetas = [...p.$('caja-resultado').todos(), ...p.$('caja-guardadas').todos()];
  comprobar(etiquetas.length > 60 && !etiquetas.some((x) => ['IMG', 'SCRIPT', 'IFRAME'].includes(x.tagName)), 'lo hostil no crea etiquetas');
  comprobar(p.texto('caja-resultado').includes('<script>') && p.texto('caja-guardadas').includes('<img'), 'se ve tal cual, como texto');
  comprobar(etiquetas.filter((x) => 'href' in x.at).every((x) => /^(https:\/\/|#)/.test(x.at.href)), 'ningún enlace javascript:');
  comprobar(!etiquetas.some((x) => 'style' in x.at || Object.keys(x.at).some((k) => /^on/.test(k))), 'sin estilos ni manejadores en atributos');
  comprobar(!/[<>"]/.test(p.$('coche-zona').value) && p.$('coche-edad').value === '30', 'ajustes del coche guardados: saneados');
}

async function pruebaPaginaGuardadas() {
  console.log('Página: guardadas');
  const linea = (id, dia, precio, extra) => ({id, fecha_busqueda: `2030-01-0${dia}T10:00:00Z`, ida: '2030-03-05', vuelta: null, destino: 'Houston', mejor_precio: precio, estado: precio ? 'terminado' : 'error_google',
    moneda: 'EUR', adultos: 1, maleta: true, horas_max: 12, sumar_iberia: false, ...extra});
  const indice = [linea('busqueda-3', 5, 90), linea('busqueda-2', 4, null), linea('busqueda-1', 2, 120), linea('sola-0001', 1, 70, {ida: '2030-04-01'})];
  const p = await abrir({vista: 'guardadas', contestar: (r, x) => (r.includes('indice') ? [200, indice] : r.includes('busqueda-2') ? [200, errorGoogle(MOTIVO_BLOQUEO)] : normal(r, x))});
  const caja = p.$('caja-guardadas');
  comprobar(p.pedidas.length === 1 && caja.querySelectorAll('.busquedas')[0].querySelectorAll('button').length === 3, 'con una sola petición, todas las búsquedas');
  const svg = caja.querySelectorAll('svg');
  comprobar(svg.length === 1 && svg[0].querySelectorAll('.punto').length === 2 && /^M.*L/.test(svg[0].querySelector('.linea').at.d), 'gráfico solo donde hay dos precios o más');
  await p.pulsar(svg[0].querySelectorAll('.punto')[1]);
  comprobar(/90.*El más bajo/.test(caja.querySelector('.grafico-pie').textContent), 'tocar un punto dice cuál es');
  comprobar(/Google no contestó bien/.test(caja.textContent), 'las fallidas se distinguen');
  await p.pulsar(caja.querySelectorAll('.busquedas')[0].querySelectorAll('button')[1]);
  comprobar(p.lugar.hash === '#resultado' && /ha bloqueado/.test(p.texto('caja-resultado')), 'abrir una guardada, con un toque');
}

// ------------------------------------------------------------ service worker y código

async function pruebaServiceWorker() {
  console.log('Service worker');
  const cajas = {'vuelos-vieja': new Map(), 'otra-app': new Map()}, oyentes = {}, pedidas = [];
  const base = 'https://ejemplo.test/vuelos/';
  const clave = (r) => new URL(typeof r === 'string' ? r : r.url, base).href;
  const pagina = {version: '__VERSION__'};
  const contexto = {URL, Promise, Error, console, caches: {
    open: async (n) => { cajas[n] = cajas[n] || new Map(); return {put: async (r, x) => cajas[n].set(clave(r), x)}; },
    keys: async () => Object.keys(cajas), delete: async (n) => delete cajas[n],
    match: async (r, o) => (cajas[o.cacheName] || new Map()).get(clave(r)),
  }, fetch: async (r, o) => { pedidas.push([clave(r), o]); const t = `app.js?v=${pagina.version}`; return {ok: true, status: 200, clone: () => ({text: async () => t})}; }};
  contexto.self = {location: new URL(base + 'sw.js'), registration: {scope: base}, clients: {claim: async () => {}}, skipWaiting: async () => {}, addEventListener: (t, f) => { oyentes[t] = f; }};
  vm.runInNewContext(leer('sw.js'), contexto);
  const esperar = async (t) => { let p; oyentes[t]({waitUntil: (x) => { p = x; }}); await p; };
  pagina.version = 'otra';
  comprobar(await falla(() => esperar('install')), 'si la página es de otra versión, no se guarda');
  pagina.version = '__VERSION__';
  await esperar('install');
  await esperar('activate');
  comprobar(!('vuelos-vieja' in cajas) && 'otra-app' in cajas, 'al renovarse borra su versión anterior, y nada de otras páginas del dominio');
  const guardado = [...cajas['vuelos-__VERSION__'].keys()].map((u) => u.replace('https://ejemplo.test', '').split('?')[0]).sort();
  igual(guardado, ['/fuentes/atkinson.woff2', '/vuelos/', '/vuelos/app.js', '/vuelos/estilos.css', '/vuelos/icono-192.png', '/vuelos/icono.svg', '/vuelos/logica.js', '/vuelos/manifest.webmanifest'], 'guarda solo la carcasa');
  const contesta = async (url, extra) => {
    let r = 'no la toca';
    oyentes.fetch({request: {url, method: 'GET', mode: 'cors', headers: new Map(), ...extra}, respondWith: (x) => { r = x; }});
    return r;
  };
  comprobar(await contesta('https://api.github.com/repos/yo/repo/contents/resultados/indice.json', {headers: new Map([['authorization', 'Bearer secreta']])}) === 'no la toca', 'lo de GitHub, con la llave, ni lo mira');
  comprobar(await contesta(base + 'x', {headers: new Map([['authorization', 'Bearer secreta']])}) === 'no la toca' && await contesta(base, {method: 'POST'}) === 'no la toca', 'nada que lleve la llave ni que no sea GET');
  const antes = pedidas.length;
  comprobar((await contesta(base, {mode: 'navigate'})).ok && pedidas.length === antes, 'abre la página sin red');
  comprobar(await contesta('https://ejemplo.test/pc/', {mode: 'navigate'}) === 'no la toca', 'el resto de la web, sin tocar');
  await contesta(base + 'otro.json');
  comprobar(cajas['vuelos-__VERSION__'].size === 8, 'lo que se pide después no se guarda');
}

function pruebaCodigo() {
  console.log('Código');
  for (const f of ['app.js', 'logica.js', 'sw.js']) {
    const t = leer(f);
    comprobar(!/innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|DOMParser|createContextualFragment/.test(t), `${f}: sin HTML a pelo`);
    comprobar(!/\b(alert|confirm|prompt)\(/.test(t), `${f}: sin ventanas del navegador`);
    comprobar(!/\.style\b|cssText|'style'/.test(t), `${f}: sin estilos en línea`);
    comprobar(!/console\./.test(t), `${f}: no escribe en la consola`);
  }
  comprobar(!/borrarToken\(\)/.test(leer('logica.js').replace(/borrarToken\(\) \{/, '')) && leer('app.js').split('borrarToken()').length === 2, 'la llave solo se borra desde un sitio');
  comprobar(!/token/i.test(leer('sw.js')), 'sw.js: no sabe nada de la llave');
}

(async () => {
  pruebaFormulario();
  pruebaAlmacen();
  await pruebaGitHub();
  await pruebaEspera();
  pruebaEstados();
  pruebaHistorial();
  pruebaCoche();
  await pruebaPaginaLlave();
  await pruebaPaginaBuscar();
  await pruebaPaginaResultado();
  await pruebaPaginaSegura();
  await pruebaPaginaGuardadas();
  await pruebaServiceWorker();
  pruebaCodigo();
  for (const [k, f] of Object.entries(deVerdad)) poner(k, f);
  console.log(`\n${hechas - fallos.length} de ${hechas} comprobaciones bien.`);
  process.exit(fallos.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
