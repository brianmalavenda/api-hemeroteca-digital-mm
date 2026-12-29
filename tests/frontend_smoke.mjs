// Test de humo del frontend: ejecuta static/app.js sobre un DOM mínimo y un fetch falso.
// Uso: node tests/frontend_smoke.mjs static/app.js   (lo corre tests/test_frontend.py)
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';

const codigo = readFileSync(process.argv[2], 'utf8');

function elemento(id) {
  const listeners = {};
  return {
    id, innerHTML: '', value: '', hidden: false, dataset: {}, disabled: false,
    addEventListener(tipo, fn) { (listeners[tipo] = listeners[tipo] || []).push(fn); },
    async disparar(tipo, ev = {}) {
      for (const fn of listeners[tipo] || []) await fn({ preventDefault() {}, target: this, ...ev });
    },
  };
}

const elementos = {};
const document = {
  readyState: 'complete',
  getElementById: (id) => (elementos[id] = elementos[id] || elemento(id)),
  addEventListener() {},
  querySelectorAll: () => [],
};
const listenersVentana = {};
const window = {
  location: { hash: '' },
  addEventListener(tipo, fn) { listenersVentana[tipo] = fn; },
};

const pedidos = [];
let sinPermiso = false; // simula CLAVE_ADMIN configurada y sin clave en el navegador
const respuestas = {
  'api/admin/fuentes': [
    { id: 'hemeroteca_bn', nombre: 'Hemeroteca Digital BN', sigla: 'BN', tipo: 'hemeroteca_bn', motor: 'Plataforma BN',
      url: 'https://hemerotecadigital.bn.gob.ar', verificar_ssl: true, activa: true, en_uso: true,
      uso: { publicaciones: 2, ejemplares: 10, descargas_pendientes: 0 } },
    { id: 'cba', nombre: 'Hemeroteca <Córdoba>', sigla: 'HC', tipo: 'hemeroteca_bn', motor: 'Plataforma BN',
      url: 'https://cba.test', verificar_ssl: false, activa: false, en_uso: false,
      uso: { publicaciones: 0, ejemplares: 0, descargas_pendientes: 0 } },
  ],
  'api/admin/fuentes/motores': [
    { id: 'hemeroteca_bn', nombre: 'Plataforma BN', descripcion: 'Buscador en /results', url_ejemplo: 'https://x' },
  ],
  'api/descargas?limite=10': [],
  'api/consulta?q=Tribuna': {
    consulta: 'Tribuna', anio: null, mes: null, resultados: [],
    propuesta: {
      motivo: 'sin_publicacion', mensaje: '«Tribuna» no está en el catálogo local.', anio: null, mes: null,
      fuentes: [{ id: 'hemeroteca_bn', nombre: 'Hemeroteca Digital BN', url: 'https://x', vinculo: null, buscar: 'Tribuna' }],
    },
  },
  'api/consulta?q=nacional&anio=1853': {
    consulta: 'nacional', anio: 1853, mes: null, propuesta: null,
    resultados: [{
      slug: 'el_nacional', nombre: 'El Nacional', ejemplares: 3, desde: '1852-05-01', hasta: '1852-05-03',
      fuentes: [{ fuente: 'hemeroteca_bn', nombre: 'Hemeroteca Digital BN', id_remoto: '001186482' }],
      existencia: { anio: 1853, mes: null, ejemplares: 0, dias: null, meses: [] },
      propuesta: {
        motivo: 'sin_anio', mensaje: 'El Nacional no tiene ejemplares de el año 1853', anio: 1853, mes: null,
        fuentes: [{ id: 'hemeroteca_bn', nombre: 'Hemeroteca Digital BN', buscar: null,
          vinculo: { id_remoto: '001186482', slug_remoto: 'nacional', titulo_remoto: null } }],
      },
    }],
  },
  'api/publicaciones/el_nacional': {
    slug: 'el_nacional', nombre: 'El Nacional', ejemplares: 3, desde: '1852-05-01', hasta: '1852-05-03',
    fuentes: [{ fuente: 'hemeroteca_bn', nombre: 'Hemeroteca Digital BN', id_remoto: '001186482', url: 'https://x' }],
    anios: [{ anio: 1852, en_biblioteca: 3, en_fuentes: ['hemeroteca_bn'] }],
  },
  'api/publicaciones/el_nacional/anios/1852': {
    slug: 'el_nacional', anio: 1852, fuente_listada: true, en_biblioteca: 3, en_fuente: 5, faltantes: 3, propuesta: null,
    meses: Array.from({ length: 12 }, (_, i) => ({
      mes: i + 1, nombre: 'mes' + (i + 1), en_biblioteca: i === 4 ? 3 : 0, en_fuente: i === 4 ? 3 : 0, faltantes: 0,
      suplementos_faltantes: i === 4 ? 1 : 0,
    })),
  },
  'api/publicaciones/el_nacional/anios/1852/meses/5': {
    slug: 'el_nacional', anio: 1852, mes: 5, nombre_mes: 'mayo', fuente_listada: true, en_biblioteca: 3, faltantes: 1,
    propuesta: null,
    dias: Array.from({ length: 31 }, (_, i) => ({
      dia: i + 1, fecha: `1852-05-${String(i + 1).padStart(2, '0')}`,
      ediciones: i === 0 ? [{ edicion: '0001', estado: 'en_biblioteca' }]
        : i === 3 ? [{ edicion: '0003', estado: 'disponible', principal: true },
          { edicion: '0003SUP', estado: 'disponible', principal: false }] : [],
    })),
  },
  'api/publicaciones/el_nacional/existencias': {
    slug: 'el_nacional', nombre: 'El Nacional',
    fuentes: [{ id: 'hemeroteca_bn', nombre: 'Hemeroteca Digital BN', sigla: 'BN', dias: 2 },
      { id: null, nombre: 'Sin fuente registrada', sigla: '?', dias: 1 }],
    totales: { dias: 731, dias_con_existencia: 3, dias_sin_existencia: 728, porcentaje: 0.4, ediciones: 4,
      suplementos: 1, anios: 2, anios_sin_existencia: 1, aportes: [] },
    anios: [1852, 1853].map((anio) => ({
      anio, dias: 366, dias_con_existencia: anio === 1852 ? 3 : 0, dias_sin_existencia: 363,
      ediciones: anio === 1852 ? 4 : 0, suplementos: 0, porcentaje: anio === 1852 ? 0.8 : 0, aportes: [],
      meses: Array.from({ length: 12 }, (_, i) => ({
        mes: i + 1, nombre: 'mes' + (i + 1), dias: 31, ediciones: 0, suplementos: 0, porcentaje: 0, aportes: [],
        dias_con_existencia: anio === 1852 && i === 4 ? 3 : 0, dias_sin_existencia: 28,
      })),
    })),
  },
  'api/publicaciones': [
    { slug: 'el_nacional', nombre: 'El Nacional', ejemplares: 3, fuentes: [] },
    { slug: 'la_nacion', nombre: 'La Nacion', ejemplares: 5, fuentes: [] },
  ],
  'api/cobertura': {
    totales: { dias: 366, dias_con_existencia: 4, dias_sin_existencia: 362, porcentaje: 1.1, ediciones: 6,
      suplementos: 0, anios: 1, anios_sin_existencia: 0 },
    publicaciones: [{ slug: 'el_nacional', nombre: 'El Nacional', sigla: 'EN', dias: 2, ediciones: 3 },
      { slug: 'la_nacion', nombre: 'La Nacion', sigla: 'LN', dias: 3, ediciones: 3 }],
    anios: [{
      anio: 1852, dias: 366, dias_con_existencia: 4, dias_sin_existencia: 362, ediciones: 6, suplementos: 0, porcentaje: 1.1,
      meses: Array.from({ length: 12 }, (_, i) => ({
        mes: i + 1, nombre: 'mes' + (i + 1), dias: 31, dias_con_existencia: i === 4 ? 4 : 0, dias_sin_existencia: 27,
        ediciones: 0, suplementos: 0, porcentaje: 0, aportes: i === 4 ? [{ slug: 'la_nacion', dias: 3 }] : [],
      })),
    }],
  },
  'api/cobertura?publicaciones=la_nacion': {
    totales: { dias: 0 }, publicaciones: [], anios: [],
  },
  'api/cobertura/1852/5': {
    anio: 1852, mes: 5, nombre_mes: 'mayo', dias_mes: 31, dias_con_existencia: 2, dias_sin_existencia: [2],
    publicaciones: [{ slug: 'el_nacional', nombre: 'El Nacional', sigla: 'EN', dias: 1 },
      { slug: 'la_nacion', nombre: 'La Nacion', sigla: 'LN', dias: 2 }],
    dias: Array.from({ length: 31 }, (_, i) => ({
      dia: i + 1, fecha: '', cubierto: i === 0 || i === 2,
      publicaciones: i === 2
        ? [{ slug: 'el_nacional', nombre: 'El Nacional', sigla: 'EN', ediciones: ['0002'], solo_suplemento: false },
          { slug: 'la_nacion', nombre: 'La Nacion', sigla: 'LN', ediciones: ['00001'], solo_suplemento: false }]
        : i === 0 ? [{ slug: 'la_nacion', nombre: 'La Nacion', sigla: 'LN', ediciones: ['00002'], solo_suplemento: false }] : [],
    })),
  },
  'api/publicaciones/el_nacional/existencias/1852/5': {
    slug: 'el_nacional', anio: 1852, mes: 5, nombre_mes: 'mayo', dias_mes: 31, dias_con_existencia: 2,
    dias_sin_existencia: [2, 4], fuentes: [{ id: 'hemeroteca_bn', nombre: 'Hemeroteca Digital BN', sigla: 'BN', dias: 2 }],
    dias: Array.from({ length: 31 }, (_, i) => ({
      dia: i + 1, fecha: `1852-05-${String(i + 1).padStart(2, '0')}`, cubierto: i === 0 || i === 2,
      ejemplares: i === 0 ? [{ edicion: '0001', principal: true, archivo: 'x', fuente: { id: 'hemeroteca_bn', nombre: 'Hemeroteca Digital BN', sigla: 'BN' } }]
        : i === 2 ? [{ edicion: '0099', principal: true, archivo: 'y', fuente: { id: null, nombre: 'Sin fuente registrada', sigla: '?' } }] : [],
    })),
  },
  'api/fuentes/hemeroteca_bn/publicaciones/001319999/anios?titulo=La+Tribuna': {
    en_catalogo: null, anios: [{ anio: 1880, en_biblioteca: 0 }],
  },
  'api/fuentes/hemeroteca_bn/publicaciones/001319999/anios/1880?titulo=La+Tribuna': {
    publicacion: 'la_tribuna', anio: 1880, mes: null, total: 3, faltantes: 3,
    fasciculos: [{ fecha: '1880-03-01', edicion: '00001', nombre: 'x', en_biblioteca: false }],
  },
};

async function fetch(url, opciones = {}) {
  pedidos.push({ url, opciones });
  if (sinPermiso && url.startsWith('api/admin/')) {
    return { ok: false, status: 401, json: async () => ({ detail: 'Hace falta la clave de administración' }) };
  }
  if (opciones.method === 'POST') {
    const cuerpo = JSON.parse(opciones.body);
    return { ok: true, status: 201, json: async () => ({ id: 1, nombre: 'X', anio: cuerpo.anio, mes: cuerpo.mes, dias: cuerpo.dias || null }) };
  }
  if (!(url in respuestas)) {
    return { ok: false, status: 404, json: async () => ({ detail: `sin respuesta falsa para ${url}` }) };
  }
  return { ok: true, status: 200, json: async () => respuestas[url] };
}

const contexto = {
  window, document, fetch, URLSearchParams, Date, console, Promise, Object, Array, Number, String, Set,
  setTimeout: () => 0, clearTimeout: () => {}, Math,
};
vm.createContext(contexto);
vm.runInContext(codigo, contexto);

const App = window.HemerotecaApp;
const vista = () => elementos.vista.innerHTML;
await new Promise((r) => setImmediate(r));

// 1. Inicio: sin ReferenceError, con el selector de meses armado y la URL de la API relativa.
assert.match(vista(), /Ver todo el catálogo/);
assert.match(elementos.mes.innerHTML, /diciembre/);
assert.ok(pedidos.every((p) => p.url.startsWith('api/')), 'la API debe ser relativa');

// 2. Publicación inexistente → propone buscar en la Hemeroteca.
window.location.hash = '#/buscar?q=Tribuna';
await App.enrutar();
assert.match(vista(), /no está en el catálogo/);
assert.match(vista(), /href="#\/fuera\/hemeroteca_bn\?q=Tribuna"/);

// 3. Año faltante de una publicación existente → propone ir directo a la publicación remota.
window.location.hash = '#/buscar?q=nacional&anio=1853';
await App.enrutar();
assert.match(vista(), /Sin ejemplares de 1853/);
assert.match(vista(), /#\/remoto\/hemeroteca_bn\/001186482\?slug=nacional&amp;anio=1853/);

// 4. Publicación con año y mes → calendario con estados.
window.location.hash = '#/p/el_nacional?anio=1852&mes=5';
await App.enrutar();
assert.match(vista(), /class="calendario"/);
assert.match(vista(), /class="ed en_biblioteca"/);
assert.match(vista(), /class="ed disponible"/);
assert.match(vista(), /class="ed disponible complemento"/);
assert.match(vista(), /Descargar faltantes del mes/);
assert.match(vista(), /class="sup">SUP</);
assert.match(vista(), /\+1 sup\./);
assert.match(vista(), /Comparar con la fuente/);

// 4b. Existencias consolidadas: matriz años x meses y calendario con la fuente de cada día.
window.location.hash = '#/p/el_nacional/existencias?anio=1852&mes=5';
await App.enrutar();
assert.match(vista(), /class="matriz"/);
assert.match(vista(), />1853</);
assert.match(vista(), /3\/31/);
assert.match(vista(), /Sin existencia: 2, 4/);
assert.match(vista(), /class="fuente f0 "[^>]*>BN</);
assert.match(vista(), /class="fuente fx "[^>]*>\?</);
assert.match(vista(), /class="dia hueco"/);
assert.match(vista(), /días en 2 años/);          // totales absolutos
assert.match(vista(), /<tfoot>/);
assert.match(vista(), /class="total">4<\/td>/);  // ediciones de 1852

// 4c. Cobertura por fecha: matriz general y calendario con las publicaciones de cada día.
window.location.hash = '#/cobertura?anio=1852&mes=5';
await App.enrutar();
assert.match(vista(), /Cobertura por fecha/);
assert.match(vista(), /días sin ninguna publicación/);
assert.match(vista(), /LN 3/);                    // aporte de La Nación en el title de mayo
assert.match(vista(), /Sin ninguna publicación: 2/);
assert.match(vista(), /class="pub-sigla p0 "[^>]*href="#\/p\/el_nacional\/existencias\?anio=1852&amp;mes=5"/);
assert.match(vista(), /href="#\/cobertura\?publicaciones=la_nacion&amp;anio=1852&amp;mes=5"/);
window.location.hash = '#/cobertura?publicaciones=la_nacion';
await App.enrutar();
assert.match(vista(), /No hay ejemplares para las publicaciones elegidas/);
assert.equal(elementos.panelBusqueda.hidden, true);   // en Cobertura se oculta el buscador
window.location.hash = '#/';
await App.enrutar();
assert.equal(elementos.panelBusqueda.hidden, false);

// 5. Publicación remota → listado de fascículos y descarga.
window.location.hash = '#/remoto/hemeroteca_bn/001319999?titulo=La+Tribuna&anio=1880';
await App.enrutar();
assert.match(vista(), /Descargar 3 faltantes/);
await App.acciones.descargar({ fuente: 'hemeroteca_bn', id: '001319999', titulo: 'La Tribuna', anio: '1880' });
const post = pedidos.find((p) => p.opciones.method === 'POST');
assert.equal(post.url, 'api/descargas');
assert.deepEqual(JSON.parse(post.opciones.body), { fuente: 'hemeroteca_bn', anio: 1880, id_remoto: '001319999', titulo: 'La Tribuna' });

// 6. Errores de la API se muestran sin romper la página.
window.location.hash = '#/p/no_existe';
await App.enrutar();
assert.match(vista(), /status-msg error/);

// 7. Formulario: mes sin año muestra un error y no navega.
window.location.hash = '#/';
elementos.anio.value = '';
elementos.mes.value = '5';
await elementos.formBusqueda.disparar('submit');
assert.equal(window.location.hash, '#/');
assert.match(vista(), /indicá también el año/);

// 9. Administración de fuentes: listado, edición, alta y pedido de clave.
window.location.hash = '#/fuentes';
await App.enrutar();
assert.match(vista(), /Fuentes de descarga/);
assert.match(vista(), /Hemeroteca &lt;Córdoba&gt;/);                       // escapado
assert.match(vista(), /desactivada/);
assert.match(vista(), /data-accion="borrar-fuente" data-id="cba"/);          // sin uso: se puede borrar
assert.doesNotMatch(vista(), /data-accion="borrar-fuente" data-id="hemeroteca_bn"/);
assert.match(vista(), /Agregar fuente/);
assert.equal(elementos.panelBusqueda.hidden, true);
window.location.hash = '#/fuentes?editar=hemeroteca_bn';
await App.enrutar();
assert.match(vista(), /Editar «Hemeroteca Digital BN»/);
assert.match(vista(), /<select id="fTipo" disabled>/);
window.location.hash = '#/fuentes';
await App.enrutar();
const campo = (id, valores) => Object.assign(document.getElementById(id), valores);
campo('fNombre', { value: ' Hemeroteca X ' });
campo('fUrl', { value: 'https://x.test' });
campo('fTipo', { value: 'hemeroteca_bn' });
campo('fSigla', { value: '' });
campo('fId', { value: '' });
campo('fSsl', { checked: true });
await App.acciones['guardar-fuente']({});
const alta = pedidos.filter((p) => p.opciones.method === 'POST').pop();
assert.equal(alta.url, 'api/admin/fuentes');
assert.deepEqual(JSON.parse(alta.opciones.body),
  { nombre: 'Hemeroteca X', url: 'https://x.test', verificar_ssl: true, tipo: 'hemeroteca_bn' });
sinPermiso = true;
await App.enrutar();
assert.match(vista(), /Clave de administración/);
assert.match(vista(), /data-accion="guardar-clave"/);
sinPermiso = false;
window.location.hash = '#/';
await App.enrutar();
assert.equal(elementos.panelBusqueda.hidden, false);

// 8. Escapado de HTML.
assert.equal(App.esc('<b>"x"</b>'), '&lt;b&gt;&quot;x&quot;&lt;/b&gt;');

console.log('frontend OK');
