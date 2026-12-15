/* Frontend de la Hemeroteca: sin framework, con un router por hash.
 *
 *   #/                                    inicio
 *   #/buscar?q=&anio=&mes=                consulta al catálogo local
 *   #/p/{slug}?anio=&mes=                 publicación del catálogo (años, meses, calendario)
 *   #/fuera/{fuente}?q=&anio=&mes=        búsqueda en un sitio externo
 *   #/remoto/{fuente}/{id}?slug=&titulo=&anio=&mes=   publicación en el sitio externo
 *   #/fuentes?editar=                     administración de las fuentes de descarga
 */
(function () {
  'use strict';

  const API = 'api'; // relativa al sitio: funciona en cualquier host donde se despliegue
  const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio',
    'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
  const ESTADOS = {
    en_biblioteca: { icono: '✓', texto: 'En biblioteca' },
    disponible: { icono: '⬇', texto: 'Disponible para descargar' },
    solo_biblioteca: { icono: '⚠', texto: 'Solo en biblioteca' },
  };

  const $ = (id) => document.getElementById(id);
  let estadoDescargas = {}; // id -> estado, para detectar trabajos que terminan
  let temporizador = null;

  // ------------------------------------------------------------ utilidades
  function esc(v) {
    return String(v ?? '').replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
  }

  function qs(params) {
    const p = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') p.set(k, v);
    });
    const s = p.toString();
    return s ? '?' + s : '';
  }

  // Clave de administración (CLAVE_ADMIN), solo mientras dure la pestaña. Es provisoria: cuando exista el
  // módulo de autenticación, la sesión del usuario administrador la reemplaza.
  const CLAVE_ADMIN = 'hemerotecaClaveAdmin';
  const almacen = typeof sessionStorage !== 'undefined' ? sessionStorage : null;
  function claveAdmin() { return (almacen && almacen.getItem(CLAVE_ADMIN)) || ''; }

  async function api(ruta, opciones = {}) {
    const headers = { 'Content-Type': 'application/json' };
    if (ruta.startsWith('/admin/') && claveAdmin()) headers.Authorization = `Bearer ${claveAdmin()}`;
    const r = await fetch(`${API}${ruta}`, { headers, ...opciones });
    let datos = null;
    try { datos = await r.json(); } catch (e) { /* respuesta sin cuerpo */ }
    if (!r.ok) {
      let detalle = datos && datos.detail;
      if (Array.isArray(detalle)) detalle = detalle.map((d) => d.msg).join('; ');
      const err = new Error(detalle || `Error ${r.status}`);
      err.status = r.status;
      throw err;
    }
    return datos;
  }

  function mostrar(html) { $('vista').innerHTML = html; }
  function cargando(texto) { mostrar(`<div class="status-msg">${esc(texto || 'Cargando…')}</div>`); }
  function error(e) { mostrar(`<div class="status-msg error">${esc(e.message || e)}</div>`); }
  function aviso(texto, tipo) {
    const div = $('aviso');
    if (div) div.innerHTML = `<div class="status-msg ${tipo || ''}">${esc(texto)}</div>`;
  }
  function etiqueta(n, texto) { return `<div class="panel__label"><span>${esc(n)}</span>${esc(texto)}</div>`; }
  function periodo(anio, mes) { return mes ? `${MESES[mes - 1]} de ${anio}` : anio ? `${anio}` : ''; }
  function rango(p) { return p.desde ? `${p.desde.slice(0, 4)}–${p.hasta.slice(0, 4)}` : 'sin ejemplares'; }

  function leerRuta() {
    const hash = window.location.hash.replace(/^#/, '') || '/';
    const [ruta, query] = hash.split('?');
    const params = Object.fromEntries(new URLSearchParams(query || ''));
    return { partes: ruta.split('/').filter(Boolean).map(decodeURIComponent), params };
  }

  // ---------------------------------------------------------- propuestas
  function htmlPropuesta(p, q) {
    if (!p) return '';
    const botones = p.fuentes.map((f) => {
      const destino = f.vinculo
        ? `#/remoto/${encodeURIComponent(f.id)}/${encodeURIComponent(f.vinculo.id_remoto)}` +
          qs({ slug: f.vinculo.slug_remoto, titulo: f.vinculo.titulo_remoto, anio: p.anio, mes: p.mes })
        : `#/fuera/${encodeURIComponent(f.id)}` + qs({ q: f.buscar || q, anio: p.anio, mes: p.mes });
      return `<a class="btn" href="${esc(destino)}">Buscar en ${esc(f.nombre)}</a>`;
    }).join(' ');
    return `<div class="propuesta"><p>${esc(p.mensaje)}</p>${botones}</div>`;
  }

  function pestanias(slug, activa, params) {
    const s = encodeURIComponent(slug);
    const p = qs({ anio: params.anio, mes: params.mes });
    return `<div class="pestanias">
      <a class="${activa === 'existencias' ? 'activo' : ''}" href="#/p/${s}/existencias${p}">Existencias consolidadas</a>
      <a class="${activa === 'fuente' ? 'activo' : ''}" href="#/p/${s}${p}">Comparar con la fuente</a>
    </div>`;
  }

  function calendario(anio, mes, dias, celda) {
    const primerDia = (new Date(anio, mes - 1, 1).getDay() + 6) % 7; // lunes = 0
    return '<div class="calendario">' +
      ['L', 'M', 'M', 'J', 'V', 'S', 'D'].map((d) => `<div class="dia-cab">${d}</div>`).join('') +
      '<div class="dia vacio"></div>'.repeat(primerDia) +
      dias.map(celda).join('') + '</div>';
  }

  function nEdicion(ed) { return ed ? 'N' + ed : 'sin número'; }

  // ------------------------------------------------------------- vistas
  function vistaInicio() {
    mostrar(`${etiqueta('02', 'Resultados')}
      <p class="empty-note">Buscá una publicación por su nombre. Si indicás año o mes se verifica si están en la
      biblioteca; si faltan, se propone buscarlos en la Hemeroteca Digital para descargarlos.</p>
      <p><a class="btn" href="#/buscar">Ver todo el catálogo</a></p>`);
  }

  async function vistaBuscar(params) {
    const q = params.q || '';
    const anio = params.anio ? Number(params.anio) : null;
    const mes = params.mes ? Number(params.mes) : null;
    $('q').value = q; $('anio').value = anio || ''; $('mes').value = mes || '';
    cargando('Buscando en el catálogo…');
    const r = await api('/consulta' + qs({ q, anio, mes }));
    const titulo = `${etiqueta('02', 'Resultados en el catálogo')}`;
    if (!r.resultados.length) {
      mostrar(titulo + htmlPropuesta(r.propuesta, q));
      return;
    }
    const tarjetas = r.resultados.map((p) => {
      let existencia = '';
      if (p.existencia) {
        const e = p.existencia;
        existencia = e.ejemplares
          ? `<div class="ok">✓ ${e.ejemplares} ejemplares de ${esc(periodo(e.anio, e.mes))}${
            e.dias ? ` (días ${e.dias.join(', ')})` : e.meses ? ` (meses ${e.meses.map((m) => MESES[m - 1]).join(', ')})` : ''}</div>`
          : `<div class="falta">✗ Sin ejemplares de ${esc(periodo(e.anio, e.mes))}</div>`;
      }
      const destino = `#/p/${encodeURIComponent(p.slug)}/existencias` + qs({ anio, mes });
      return `<div class="tarjeta">
          <a class="tarjeta__titulo" href="${esc(destino)}">${esc(p.nombre)}</a>
          <div class="tarjeta__meta">${p.ejemplares} ejemplares · ${esc(rango(p))}
            ${p.fuentes.map((f) => `· ${esc(f.nombre)}`).join(' ')}</div>
          ${existencia}
          ${htmlPropuesta(p.propuesta, q)}
        </div>`;
    }).join('');
    mostrar(titulo + tarjetas);
  }

  async function vistaPublicacion(slug, params) {
    const anio = params.anio ? Number(params.anio) : null;
    const mes = params.mes ? Number(params.mes) : null;
    cargando();
    const f = await api(`/publicaciones/${encodeURIComponent(slug)}`);
    const base = `#/p/${encodeURIComponent(slug)}`;
    // Solo se consulta y descarga de fuentes activas; las desactivadas se siguen mostrando en el encabezado.
    const vinculo = f.fuentes.find((x) => x.activa !== false);

    const anios = f.anios.map((a) => {
      const fuente = a.en_fuentes.length ? '<span title="Disponible en la fuente">⬇</span>' : '';
      return `<a class="chip ${a.anio === anio ? 'activo' : ''}" href="${base}${qs({ anio: a.anio })}">
        ${a.anio} <small>${a.en_biblioteca}</small> ${fuente}</a>`;
    }).join('') || '<span class="empty-note">Sin años registrados</span>';

    let html = `${etiqueta('02', f.nombre)}${pestanias(slug, 'fuente', params)}
      <div class="tarjeta__meta">${f.ejemplares} ejemplares en biblioteca · ${esc(rango(f))}
        ${f.fuentes.map((x) => `· <a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.nombre)}</a>`).join(' ')}</div>
      <div id="aviso"></div>
      <h3>Años</h3><div class="chips">${anios}</div>`;
    if (vinculo) {
      html += `<p><button class="btn" data-accion="anios-fuente" data-fuente="${esc(vinculo.fuente)}"
        data-id="${esc(vinculo.id_remoto)}">Ver años disponibles en ${esc(vinculo.nombre)}</button></p>`;
    } else {
      const activas = await api('/fuentes');
      html += activas.length
        ? htmlPropuesta({
          mensaje: f.fuentes.length
            ? 'El sitio con el que está vinculada esta publicación está desactivado.'
            : 'Esta publicación no está vinculada con ningún sitio de descarga.',
          fuentes: activas.map((x) => ({ ...x, buscar: f.nombre })),
        }, f.nombre)
        : '<p class="empty-note">No hay sitios de descarga activos.</p>';
    }

    if (anio) {
      const r = await api(`/publicaciones/${encodeURIComponent(slug)}/anios/${anio}`);
      const celdas = r.meses.map((m) => {
        const faltan = (m.faltantes ? `<span class="falta">${m.faltantes} faltan</span>` : '') +
          (m.suplementos_faltantes ? `<span class="sup" title="Suplementos u otras piezas que no están en la biblioteca">+${m.suplementos_faltantes} sup.</span>` : '');
        const fuente = m.en_fuente !== null ? ` / ${m.en_fuente}` : '';
        return `<a class="mes ${m.mes === mes ? 'activo' : ''} ${m.en_biblioteca ? 'con' : ''}"
            href="${base}${qs({ anio, mes: m.mes })}">
            <strong>${esc(m.nombre)}</strong><span>${m.en_biblioteca}${fuente}</span>${faltan}</a>`;
      }).join('');
      html += `<h3>${anio}</h3>
        <p class="empty-note">${r.en_biblioteca} en biblioteca${r.fuente_listada
          ? ` · ${r.en_fuente} en la fuente · ${r.faltantes} faltan${r.suplementos_faltantes ? ` · +${r.suplementos_faltantes} suplementos` : ''}`
          : ' · todavía no se consultó la fuente para este año'}</p>
        <div class="meses">${celdas}</div>`;
      if (vinculo) {
        html += `<p>
          <button class="btn" data-accion="listar-fuente" data-fuente="${esc(vinculo.fuente)}"
            data-id="${esc(vinculo.id_remoto)}" data-anio="${anio}">
            ${r.fuente_listada ? 'Actualizar' : 'Consultar'} ${esc(vinculo.nombre)} para ${anio}</button>
          <button class="btn primario" data-accion="descargar" data-slug="${esc(slug)}"
            data-fuente="${esc(vinculo.fuente)}" data-anio="${anio}">Descargar faltantes de ${anio}</button></p>`;
      }
      if (!mes) html += htmlPropuesta(r.propuesta, f.nombre);
    }

    if (anio && mes) {
      const d = await api(`/publicaciones/${encodeURIComponent(slug)}/anios/${anio}/meses/${mes}`);
      const celdas = calendario(anio, mes, d.dias, (dia) => {
        const eds = dia.ediciones.map((e) => {
          const est = ESTADOS[e.estado];
          const check = e.estado === 'disponible'
            ? `<input type="checkbox" class="sel-dia" value="${dia.dia}" title="Seleccionar">` : '';
          const comp = e.principal === false;
          const sup = comp ? '<small class="sup">SUP</small>' : '';
          return `<div class="ed ${e.estado}${comp ? ' complemento' : ''}" title="${esc(est.texto)} · ${esc(nEdicion(e.edicion))}">${est.icono}${sup} ${check}</div>`;
        }).join('');
        return `<div class="dia ${dia.ediciones.length ? '' : 'sin'}"><span class="num">${dia.dia}</span>${eds}</div>`;
      });
      html += `<h3>${esc(d.nombre_mes)} de ${anio}</h3>
        <div class="leyenda">✓ en biblioteca · ⬇ disponible · ⚠ solo en biblioteca · SUP suplemento${d.fuente_listada ? '' : ' · (fuente sin consultar)'}</div>
        ${celdas}`;
      if (vinculo) {
        html += `<p>
          <button class="btn primario" data-accion="descargar" data-slug="${esc(slug)}" data-fuente="${esc(vinculo.fuente)}"
            data-anio="${anio}" data-mes="${mes}">Descargar faltantes del mes</button>
          <button class="btn" data-accion="descargar-dias" data-slug="${esc(slug)}" data-fuente="${esc(vinculo.fuente)}"
            data-anio="${anio}" data-mes="${mes}">Descargar días seleccionados</button></p>`;
      }
      html += htmlPropuesta(d.propuesta, f.nombre);
    }
    mostrar(html);
  }

  function nivel(con, total) {
    if (!con) return 'c0';
    const p = con / total;
    return p >= 1 ? 'c4' : p >= 0.8 ? 'c3' : p >= 0.4 ? 'c2' : 'c1';
  }

  function num(n) { return Number(n).toLocaleString('es-AR'); }

  // Tabla años × meses con totales absolutos por año y una fila de total general.
  // `enlace(anio, mes)` arma el href de cada celda; `detalle(m)` agrega texto al title.
  function tablaMatriz(datos, enlace, sel, detalle) {
    const t = datos.totales;
    const filas = datos.anios.map((a) => `<tr class="${a.anio === sel.anio ? 'activo' : ''} ${a.dias_con_existencia ? '' : 'anio-vacio'}">
        <th>${a.anio}</th>
        ${a.meses.map((m) => `<td class="${nivel(m.dias_con_existencia, m.dias)} ${a.anio === sel.anio && m.mes === sel.mes ? 'sel' : ''}">
          <a href="${esc(enlace(a.anio, m.mes))}" title="${esc(`${m.nombre} ${a.anio}: ${m.dias_con_existencia} de ${m.dias} días, ${m.ediciones} ediciones${detalle ? detalle(m) : ''}`)}">
          ${m.dias_con_existencia}/${m.dias}</a></td>`).join('')}
        <td class="total">${num(a.dias_con_existencia)}<small>/${a.dias}</small></td>
        <td class="total">${num(a.ediciones)}</td>
        <td class="total">${a.porcentaje}%</td></tr>`).join('');
    return `<div class="tabla-scroll"><table class="matriz"><thead><tr><th>Año</th>
        ${MESES.map((m) => `<th>${m.slice(0, 3)}</th>`).join('')}
        <th title="Días con existencia / días del año">Días</th><th title="Ediciones regulares (sin suplementos)">Edic.</th><th>%</th></tr></thead>
        <tbody>${filas}</tbody>
        <tfoot><tr><th>Total</th><td colspan="12" class="pie">${t.anios} años · ${t.anios_sin_existencia} sin ninguna existencia</td>
          <td class="total">${num(t.dias_con_existencia)}<small>/${num(t.dias)}</small></td>
          <td class="total">${num(t.ediciones)}</td><td class="total">${t.porcentaje}%</td></tr></tfoot>
      </table></div>
      <div class="leyenda">Cobertura: <span class="cuadro c0"></span> nada <span class="cuadro c1"></span> &lt;40%
        <span class="cuadro c2"></span> &lt;80% <span class="cuadro c3"></span> &lt;100% <span class="cuadro c4"></span> completo</div>`;
  }

  function resumenTotales(t, sujeto) {
    if (!t.dias) return '';
    return `<div class="totales">
        <div><strong>${num(t.dias_con_existencia)}</strong><span>días con existencia</span></div>
        <div><strong>${num(t.dias_sin_existencia)}</strong><span>días sin ${esc(sujeto)}</span></div>
        <div><strong>${num(t.dias)}</strong><span>días en ${t.anios} años</span></div>
        <div><strong>${t.porcentaje}%</strong><span>cubierto</span></div>
        <div><strong>${num(t.ediciones)}</strong><span>ediciones${t.suplementos ? ` + ${num(t.suplementos)} suplementos` : ''}</span></div>
      </div>`;
  }

  async function vistaExistencias(slug, params) {
    const anio = params.anio ? Number(params.anio) : null;
    const mes = params.mes ? Number(params.mes) : null;
    cargando();
    const r = await api(`/publicaciones/${encodeURIComponent(slug)}/existencias`);
    const base = `#/p/${encodeURIComponent(slug)}/existencias`;
    // Un color por fuente, en el orden de la leyenda; "sin fuente" siempre gris.
    const colores = {};
    r.fuentes.filter((f) => f.id).forEach((f, i) => { colores[f.id] = `f${i % 4}`; });
    const color = (f) => (f.id ? colores[f.id] || 'f0' : 'fx');
    const leyenda = r.fuentes.map((f) => `<span class="fuente ${color(f)}">${esc(f.sigla)}</span> ${esc(f.nombre)} (${num(f.dias)} días)`).join(' · ');

    let html = `${etiqueta('02', r.nombre)}${pestanias(slug, 'existencias', params)}
      <p class="empty-note">Todo lo que hay en la biblioteca, sin importar de qué fuente vino.
        Cada celda muestra días con existencia / días del mes.</p>`;
    if (!r.anios.length) {
      mostrar(html + '<div class="status-msg">Todavía no hay ejemplares de esta publicación.</div>');
      return;
    }
    html += resumenTotales(r.totales, 'existencia') +
      `<div class="leyenda">${leyenda}</div>` +
      tablaMatriz(r, (a, m) => `${base}${qs({ anio: a, mes: m })}`, { anio, mes });

    if (anio && mes) {
      const m = await api(`/publicaciones/${encodeURIComponent(slug)}/existencias/${anio}/${mes}`);
      const porFuente = m.fuentes.map((f) => `<span class="fuente ${color(f)}">${esc(f.sigla)}</span> ${f.dias}`).join(' · ');
      html += `<h3>${esc(m.nombre_mes)} de ${anio}</h3>
        <p class="empty-note">${m.dias_con_existencia} de ${m.dias_mes} días con existencia${porFuente ? ` · ${porFuente}` : ''}<br>
        ${m.dias_sin_existencia.length ? `Sin existencia: ${m.dias_sin_existencia.join(', ')}` : 'Mes completo.'}</p>
        ${calendario(anio, mes, m.dias, (dia) => {
          const eds = dia.ejemplares.map((e) => `<span class="fuente ${color(e.fuente)} ${e.principal ? '' : 'complemento'}"
              title="${esc(e.fuente.nombre)} · ${esc(nEdicion(e.edicion))}">${esc(e.fuente.sigla)}${e.principal ? '' : ' SUP'}</span>`).join('');
          return `<div class="dia ${dia.cubierto ? 'cubierto' : 'hueco'}"><span class="num">${dia.dia}</span>${eds}</div>`;
        })}
        <p><a class="btn" href="#/p/${encodeURIComponent(slug)}${qs({ anio, mes })}">Comparar este mes con la fuente</a></p>`;
    } else {
      html += '<p class="empty-note">Elegí un mes para ver el calendario con la fuente de cada día.</p>';
    }
    mostrar(html);
  }

  async function vistaCobertura(params) {
    const anio = params.anio ? Number(params.anio) : null;
    const mes = params.mes ? Number(params.mes) : null;
    const filtro = params.publicaciones || '';
    const elegidas = filtro ? filtro.split(',') : [];
    cargando('Calculando la cobertura…');
    const [r, todas] = await Promise.all([
      api('/cobertura' + qs({ publicaciones: filtro })),
      api('/publicaciones'),
    ]);
    // Color estable por publicación: su posición en el catálogo completo.
    const color = {};
    todas.forEach((p, i) => { color[p.slug] = `p${i % 8}`; });
    const enlace = (extra) => '#/cobertura' + qs({ publicaciones: filtro, ...extra });
    const alternar = (slug) => {
      const nueva = elegidas.includes(slug) ? elegidas.filter((s) => s !== slug) : [...elegidas, slug];
      return '#/cobertura' + qs({ publicaciones: nueva.join(','), anio, mes });
    };

    let html = `${etiqueta('02', 'Cobertura por fecha')}
      <div class="blue-box cabecera">
      <p class="empty-note">Qué días tienen al menos una edición de alguna publicación y qué días no cubre ninguna.
        Hacé click en las publicaciones para limitar el cálculo a las elegidas.</p>
      <div class="chips">
        <a class="chip ${elegidas.length ? '' : 'activo'}" href="#/cobertura${qs({ anio, mes })}">todas</a>
        ${todas.filter((p) => p.ejemplares).map((p) => `<a class="chip ${elegidas.includes(p.slug) ? 'activo' : ''}" href="${esc(alternar(p.slug))}">
          <span class="pub ${color[p.slug]}"></span>${esc(p.nombre)}</a>`).join('')}
      </div>`;
    if (!r.anios.length) {
      mostrar(html + '</div><div class="status-msg">No hay ejemplares para las publicaciones elegidas.</div>');
      return;
    }
    const siglas = Object.fromEntries(r.publicaciones.map((p) => [p.slug, p.sigla]));
    html += resumenTotales(r.totales, 'ninguna publicación') +
      `<div class="leyenda">${r.publicaciones.filter((p) => p.dias).map((p) =>
        `<span class="pub-sigla ${color[p.slug]}">${esc(p.sigla)}</span> ${esc(p.nombre)} (${num(p.dias)} días, ${num(p.ediciones)} ediciones)`).join(' · ')}</div>
      </div>` +
      tablaMatriz(r, (a, m) => enlace({ anio: a, mes: m }), { anio, mes },
        (m) => (m.aportes.length ? ' · ' + m.aportes.map((x) => `${siglas[x.slug]} ${x.dias}`).join(', ') : ''));

    if (anio && mes) {
      const m = await api(`/cobertura/${anio}/${mes}` + qs({ publicaciones: filtro }));
      const aportes = m.publicaciones.filter((p) => p.dias)
        .map((p) => `<span class="pub-sigla ${color[p.slug]}">${esc(p.sigla)}</span> ${p.dias}`).join(' · ');
      html += `<h3>${esc(m.nombre_mes)} de ${anio}</h3>
        <p class="empty-note">${m.dias_con_existencia} de ${m.dias_mes} días con alguna publicación${aportes ? ` · ${aportes}` : ''}<br>
        ${m.dias_sin_existencia.length ? `Sin ninguna publicación: ${m.dias_sin_existencia.join(', ')}` : 'Todos los días cubiertos.'}</p>
        ${calendario(anio, mes, m.dias, (dia) => {
          const pubs = dia.publicaciones.map((p) => `<a class="pub-sigla ${color[p.slug]} ${p.solo_suplemento ? 'complemento' : ''}"
              href="${esc(`#/p/${encodeURIComponent(p.slug)}/existencias${qs({ anio, mes })}`)}"
              title="${esc(p.nombre)} · ${esc(p.ediciones.map(nEdicion).join(', '))}">${esc(p.sigla)}${p.solo_suplemento ? ' SUP' : ''}</a>`).join('');
          return `<div class="dia ${dia.cubierto ? 'cubierto' : 'hueco'}"><span class="num">${dia.dia}</span>${pubs}</div>`;
        })}`;
    } else {
      html += '<p class="empty-note">Elegí un mes para ver qué publicaciones cubren cada día.</p>';
    }
    mostrar(html);
  }

  async function vistaFuera(fuente, params) {
    const q = params.q || '';
    cargando(`Buscando «${q}» en el sitio externo…`);
    const res = await api(`/fuentes/${encodeURIComponent(fuente)}/buscar` + qs({ q }));
    const items = res.map((r) => {
      const destino = `#/remoto/${encodeURIComponent(fuente)}/${encodeURIComponent(r.id_remoto)}` +
        qs({ slug: r.slug_remoto, titulo: r.titulo, anio: params.anio, mes: params.mes });
      const enCat = r.en_catalogo
        ? `<a class="badge exito" href="#/p/${encodeURIComponent(r.en_catalogo)}">en catálogo</a>` : '';
      return `<div class="tarjeta">
          <a class="tarjeta__titulo" href="${esc(destino)}">${esc(r.titulo)}</a> ${enCat}
          <div class="tarjeta__meta">Sistema ${esc(r.id_remoto)}${r.lugar ? ' · ' + esc(r.lugar) : ''}${r.editor ? ' · ' + esc(r.editor) : ''}
            · <a href="${esc(r.url)}" target="_blank" rel="noopener">ver en el sitio</a></div>
        </div>`;
    }).join('');
    mostrar(`${etiqueta('02', `Resultados en el sitio externo para «${q}»`)}
      ${items || '<p class="empty-note">No se encontraron publicaciones.</p>'}`);
  }

  async function vistaRemoto(fuente, idRemoto, params) {
    const anio = params.anio ? Number(params.anio) : null;
    const mes = params.mes ? Number(params.mes) : null;
    const extra = { slug_remoto: params.slug, titulo: params.titulo };
    const base = `#/remoto/${encodeURIComponent(fuente)}/${encodeURIComponent(idRemoto)}`;
    const conservar = { slug: params.slug, titulo: params.titulo };
    cargando('Consultando el sitio externo…');
    const r = await api(`/fuentes/${encodeURIComponent(fuente)}/publicaciones/${encodeURIComponent(idRemoto)}/anios` + qs(extra));
    const anios = r.anios.map((a) => `<a class="chip ${a.anio === anio ? 'activo' : ''}"
        href="${base}${qs({ ...conservar, anio: a.anio })}">${a.anio} <small>${a.en_biblioteca}</small></a>`).join('');
    let html = `${etiqueta('02', params.titulo || `Sistema ${idRemoto}`)}
      <div class="tarjeta__meta">En el sitio externo${r.en_catalogo
        ? ` · <a href="#/p/${encodeURIComponent(r.en_catalogo)}">ver en el catálogo</a>` : ' · todavía no está en el catálogo'}</div>
      <div id="aviso"></div>
      <h3>Años disponibles</h3><div class="chips">${anios || '<span class="empty-note">Sin años</span>'}</div>`;
    if (anio && !r.anios.some((a) => a.anio === anio)) {
      html += `<div class="status-msg error">El sitio no tiene ejemplares de ${anio}.</div>`;
    } else if (anio) {
      const l = await api(`/fuentes/${encodeURIComponent(fuente)}/publicaciones/${encodeURIComponent(idRemoto)}/anios/${anio}` + qs({ ...extra, mes }));
      const filtroMes = `<div class="chips">
        <a class="chip ${mes ? '' : 'activo'}" href="${base}${qs({ ...conservar, anio })}">todo el año</a>
        ${MESES.map((m, i) => `<a class="chip ${mes === i + 1 ? 'activo' : ''}" href="${base}${qs({ ...conservar, anio, mes: i + 1 })}">${m.slice(0, 3)}</a>`).join('')}
      </div>`;
      const filas = l.fasciculos.map((x) => `<tr>
          <td>${x.en_biblioteca ? '' : `<input type="checkbox" class="sel-fasc" value="${esc(x.fecha)}">`}</td>
          <td>${esc(x.fecha)}</td><td>N${esc(x.edicion)}${x.principal === false ? ' <small class="sup">SUP</small>' : ''}</td>
          <td>${x.en_biblioteca ? '<span class="badge exito">en biblioteca</span>' : '<span class="badge no_encontrado">falta</span>'}</td>
        </tr>`).join('');
      html += `<h3>${esc(periodo(anio, mes))}</h3>${filtroMes}
        <p class="empty-note">${l.total} fascículos · ${l.faltantes} faltan en la biblioteca${l.suplementos_faltantes ? ` · +${l.suplementos_faltantes} suplementos` : ''}</p>
        <p>
          <button class="btn primario" data-accion="descargar" data-fuente="${esc(fuente)}" data-id="${esc(idRemoto)}"
            data-slug-remoto="${esc(params.slug || '')}" data-titulo="${esc(params.titulo || '')}"
            data-anio="${anio}" ${mes ? `data-mes="${mes}"` : ''} ${l.faltantes + (l.suplementos_faltantes || 0) ? '' : 'disabled'}>
            Descargar ${l.faltantes} faltantes${l.suplementos_faltantes ? ` y ${l.suplementos_faltantes} suplementos` : ''}</button>
          <button class="btn" data-accion="descargar-fasc" data-fuente="${esc(fuente)}" data-id="${esc(idRemoto)}"
            data-slug-remoto="${esc(params.slug || '')}" data-titulo="${esc(params.titulo || '')}"
            data-anio="${anio}">Descargar seleccionados</button></p>
        <table><thead><tr><th></th><th>Fecha</th><th>Edición</th><th>Estado</th></tr></thead>
          <tbody>${filas || '<tr><td colspan="4" class="empty-note">Sin fascículos</td></tr>'}</tbody></table>`;
    }
    mostrar(html);
  }

  // ------------------------------------------- administración de fuentes
  function formClave(mensaje) {
    return `${etiqueta('02', 'Fuentes de descarga')}
      <div class="blue-box">
        <p class="empty-note">${esc(mensaje)}</p>
        <div class="field"><label for="claveAdmin">Clave de administración</label>
          <input type="password" id="claveAdmin" autocomplete="current-password"></div>
        <button class="btn primario" data-accion="guardar-clave">Entrar</button>
      </div>`;
  }

  function formFuente(motores, f) {
    const editando = Boolean(f);
    const v = f || { nombre: '', url: '', sigla: '', tipo: motores[0] ? motores[0].id : '', verificar_ssl: true };
    const opciones = motores.map((m) => `<option value="${esc(m.id)}" ${m.id === v.tipo ? 'selected' : ''}>${esc(m.nombre)}</option>`).join('');
    const motor = motores.find((m) => m.id === v.tipo);
    return `<div class="blue-box form-fuente">
        <h3>${editando ? `Editar «${esc(f.nombre)}»` : 'Agregar una fuente'}</h3>
        <div class="row">
          <div class="field"><label for="fNombre">Nombre</label>
            <input type="text" id="fNombre" value="${esc(v.nombre)}" placeholder="ej: Hemeroteca de Córdoba"></div>
          <div class="field"><label for="fSigla">Sigla (hasta 6)</label>
            <input type="text" id="fSigla" value="${esc(v.sigla)}" maxlength="6" placeholder="vacía = se arma del nombre"></div>
        </div>
        <div class="field"><label for="fUrl">Dirección del sitio</label>
          <input type="text" id="fUrl" value="${esc(v.url)}" placeholder="${esc(motor ? motor.url_ejemplo : 'https://')}"></div>
        <div class="row">
          <div class="field"><label for="fTipo">Plataforma (motor)</label>
            <select id="fTipo" ${editando ? 'disabled' : ''}>${opciones}</select></div>
          ${editando ? `<div class="field"><label>Identificador</label><input type="text" value="${esc(f.id)}" disabled></div>`
            : `<div class="field"><label for="fId">Identificador (opcional)</label>
              <input type="text" id="fId" placeholder="vacío = se arma del nombre"></div>`}
        </div>
        ${motor ? `<p class="hint">${esc(motor.descripcion)}</p>` : ''}
        <label class="check"><input type="checkbox" id="fSsl" ${v.verificar_ssl ? 'checked' : ''}>
          Verificar el certificado SSL del sitio (desmarcar solo si el sitio tiene un certificado vencido o propio)</label>
        <p>
          <button class="btn primario" data-accion="guardar-fuente" ${editando ? `data-id="${esc(f.id)}"` : ''}>
            ${editando ? 'Guardar cambios' : 'Agregar fuente'}</button>
          ${editando ? '<a class="btn" href="#/fuentes">Cancelar</a>' : ''}
        </p>
        ${editando ? '<p class="hint">El identificador y la plataforma no se cambian: los usan las publicaciones vinculadas y los ejemplares ya descargados.</p>' : ''}
      </div>`;
  }

  async function vistaFuentes(params) {
    cargando('Cargando las fuentes…');
    let fuentes;
    let motores;
    try {
      [fuentes, motores] = await Promise.all([api('/admin/fuentes'), api('/admin/fuentes/motores')]);
    } catch (e) {
      if (e.status !== 401) throw e;
      mostrar(formClave(claveAdmin()
        ? 'La clave guardada no es correcta. Volvé a escribirla.'
        : 'Esta sección es solo para administradores. Escribí la clave de administración (CLAVE_ADMIN del servidor).'));
      return;
    }
    const editar = params.editar ? fuentes.find((f) => f.id === params.editar) : null;
    const filas = fuentes.map((f) => {
      const u = f.uso;
      const uso = `${u.publicaciones} publicaciones · ${u.ejemplares} ejemplares${u.descargas_pendientes ? ` · ${u.descargas_pendientes} descargas en curso` : ''}`;
      const estado = f.activa
        ? (f.en_uso ? '<span class="badge exito">activa</span>' : '<span class="badge error" title="El motor no existe en esta versión">sin motor</span>')
        : '<span class="badge omitido">desactivada</span>';
      return `<tr class="${f.id === params.editar ? 'activo' : ''}">
          <td><strong>${esc(f.nombre)}</strong> <span class="fuente f0">${esc(f.sigla)}</span><br>
            <small>${esc(f.id)} · ${esc(f.motor || f.tipo)}</small></td>
          <td><a href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.url)}</a>${f.verificar_ssl ? '' : '<br><small>sin verificar SSL</small>'}</td>
          <td>${estado}<br><small>${esc(uso)}</small></td>
          <td class="acciones">
            <button class="btn" data-accion="probar-fuente" data-id="${esc(f.id)}">Probar</button>
            <a class="btn" href="#/fuentes${qs({ editar: f.id })}">Editar</a>
            <button class="btn" data-accion="activar-fuente" data-id="${esc(f.id)}" data-activa="${f.activa ? '' : '1'}">
              ${f.activa ? 'Desactivar' : 'Activar'}</button>
            ${u.publicaciones || u.ejemplares ? '' : `<button class="btn" data-accion="borrar-fuente" data-id="${esc(f.id)}" data-nombre="${esc(f.nombre)}">Borrar</button>`}
          </td></tr>`;
    }).join('');
    mostrar(`${etiqueta('02', 'Fuentes de descarga')}
      <p class="empty-note">Sitios donde se buscan las publicaciones que faltan en la biblioteca para descargarlas.
        Solo se usan las fuentes activas. Una fuente con publicaciones o ejemplares no se borra: se desactiva y
        lo ya descargado conserva su origen.</p>
      <div id="aviso"></div>
      <div class="tabla-scroll"><table class="tabla-fuentes">
        <thead><tr><th>Fuente</th><th>Sitio</th><th>Estado y uso</th><th></th></tr></thead>
        <tbody>${filas || '<tr><td colspan="4" class="empty-note">No hay fuentes cargadas.</td></tr>'}</tbody>
      </table></div>
      ${formFuente(motores, editar)}
      <p class="hint">Sección de administración${claveAdmin() ? ' · <a href="#/fuentes" data-accion="olvidar-clave">salir</a>' : ''}.
        Para un sitio con otra plataforma hace falta programar su motor (ver <code>app/fuentes/motores.py</code>).</p>`);
  }

  // Solapas del menú principal. En "Cobertura por fecha" y en "Fuentes" se oculta el buscador del
  // catálogo y la solapa queda pegada al panel de resultados.
  function marcarMenu(seccion) {
    document.querySelectorAll('.solapas a').forEach((a) => {
      a.className = a.dataset.seccion === seccion ? 'activo' : '';
    });
    $('panelBusqueda').hidden = seccion !== 'catalogo';
  }

  async function enrutar() {
    const { partes, params } = leerRuta();
    marcarMenu(['cobertura', 'fuentes'].includes(partes[0]) ? partes[0] : 'catalogo');
    try {
      if (partes[0] === 'buscar') return await vistaBuscar(params);
      if (partes[0] === 'cobertura') return await vistaCobertura(params);
      if (partes[0] === 'fuentes') return await vistaFuentes(params);
      if (partes[0] === 'p' && partes[1] && partes[2] === 'existencias') return await vistaExistencias(partes[1], params);
      if (partes[0] === 'p' && partes[1]) return await vistaPublicacion(partes[1], params);
      if (partes[0] === 'fuera' && partes[1]) return await vistaFuera(partes[1], params);
      if (partes[0] === 'remoto' && partes[2]) return await vistaRemoto(partes[1], partes[2], params);
      return vistaInicio();
    } catch (e) {
      return error(e);
    }
  }

  // ------------------------------------------------------------ acciones
  async function crearDescarga(cuerpo) {
    const t = await api('/descargas', { method: 'POST', body: JSON.stringify(cuerpo) });
    aviso(`Descarga en cola: ${t.nombre}, ${periodo(t.anio, t.mes)}${t.dias ? ` (días ${t.dias.join(', ')})` : ''}.`);
    actualizarDescargas();
    return t;
  }

  function cuerpoDesde(ds) {
    const c = { fuente: ds.fuente, anio: Number(ds.anio) };
    if (ds.mes) c.mes = Number(ds.mes);
    if (ds.slug) c.slug = ds.slug;
    if (ds.id) {
      c.id_remoto = ds.id;
      if (ds.slugRemoto) c.slug_remoto = ds.slugRemoto;
      if (ds.titulo) c.titulo = ds.titulo;
    }
    return c;
  }

  const acciones = {
    async 'anios-fuente'(ds) {
      aviso('Consultando el sitio externo…');
      await api(`/fuentes/${encodeURIComponent(ds.fuente)}/publicaciones/${encodeURIComponent(ds.id)}/anios?refrescar=true`);
      await enrutar();
    },
    async 'listar-fuente'(ds) {
      aviso('Consultando el sitio externo…');
      await api(`/fuentes/${encodeURIComponent(ds.fuente)}/publicaciones/${encodeURIComponent(ds.id)}/anios/${ds.anio}?refrescar=true`);
      await enrutar();
    },
    async descargar(ds) {
      await crearDescarga(cuerpoDesde(ds));
    },
    async 'descargar-dias'(ds) {
      const dias = [...document.querySelectorAll('.sel-dia:checked')].map((c) => Number(c.value));
      if (!dias.length) return aviso('Elegí al menos un día disponible (⬇).', 'error');
      await crearDescarga({ ...cuerpoDesde(ds), dias });
    },
    async 'descargar-fasc'(ds) {
      const fechas = [...document.querySelectorAll('.sel-fasc:checked')].map((c) => c.value);
      if (!fechas.length) return aviso('Elegí al menos un fascículo.', 'error');
      const porMes = {};
      fechas.forEach((f) => {
        const [, m, d] = f.split('-').map(Number);
        (porMes[m] = porMes[m] || new Set()).add(d);
      });
      for (const [m, dias] of Object.entries(porMes)) {
        await crearDescarga({ ...cuerpoDesde(ds), mes: Number(m), dias: [...dias] });
      }
    },

    // --- administración de fuentes
    async 'guardar-clave'() {
      const clave = $('claveAdmin').value.trim();
      if (!clave) return;
      if (almacen) almacen.setItem(CLAVE_ADMIN, clave);
      await enrutar();
    },
    async 'olvidar-clave'() {
      if (almacen) almacen.removeItem(CLAVE_ADMIN);
      await enrutar();
    },
    async 'guardar-fuente'(ds) {
      const cuerpo = {
        nombre: $('fNombre').value.trim(),
        url: $('fUrl').value.trim(),
        verificar_ssl: Boolean($('fSsl').checked),
      };
      const sigla = $('fSigla').value.trim();
      if (ds.id) {
        if (sigla) cuerpo.sigla = sigla;
        await api(`/admin/fuentes/${encodeURIComponent(ds.id)}`, { method: 'PATCH', body: JSON.stringify(cuerpo) });
        window.location.hash = '#/fuentes';
        await enrutar();
        aviso(`Se guardaron los cambios de «${cuerpo.nombre}».`);
        return;
      }
      cuerpo.tipo = $('fTipo').value;
      if (sigla) cuerpo.sigla = sigla;
      const id = $('fId').value.trim();
      if (id) cuerpo.id = id;
      const f = await api('/admin/fuentes', { method: 'POST', body: JSON.stringify(cuerpo) });
      await enrutar();
      aviso(`Se agregó «${f.nombre}». Usá «Probar» para comprobar que el sitio responde.`);
    },
    async 'activar-fuente'(ds) {
      const f = await api(`/admin/fuentes/${encodeURIComponent(ds.id)}`, {
        method: 'PATCH', body: JSON.stringify({ activa: Boolean(ds.activa) }),
      });
      await enrutar();
      aviso(`«${f.nombre}» quedó ${f.activa ? 'activa' : 'desactivada'}.`);
    },
    async 'borrar-fuente'(ds) {
      if (typeof window.confirm === 'function' && !window.confirm(`¿Borrar la fuente «${ds.nombre}»?`)) return;
      await api(`/admin/fuentes/${encodeURIComponent(ds.id)}`, { method: 'DELETE' });
      await enrutar();
      aviso(`Se borró «${ds.nombre}».`);
    },
    async 'probar-fuente'(ds) {
      aviso('Buscando «nacion» en el sitio…');
      const r = await api(`/admin/fuentes/${encodeURIComponent(ds.id)}/probar`, {
        method: 'POST', body: JSON.stringify({ consulta: 'nacion' }),
      });
      if (!r.ok) return aviso(`No funcionó: ${r.error}`, 'error');
      aviso(r.resultados
        ? `Responde bien: ${r.resultados} resultados para «nacion» (${r.ejemplos.join(' · ')}).`
        : r.aviso);
    },
  };

  async function alHacerClick(ev) {
    const el = ev.target.closest && ev.target.closest('[data-accion]');
    if (!el || !acciones[el.dataset.accion]) return;
    ev.preventDefault();
    el.disabled = true;
    try {
      await acciones[el.dataset.accion](el.dataset);
    } catch (e) {
      aviso(e.message || String(e), 'error');
    } finally {
      el.disabled = false;
    }
  }

  // ------------------------------------------------------------ descargas
  async function actualizarDescargas() {
    clearTimeout(temporizador);
    let trabajos = [];
    try {
      trabajos = await api('/descargas?limite=10');
    } catch (e) {
      temporizador = setTimeout(actualizarDescargas, 10000);
      return;
    }
    const panel = $('panelDescargas');
    panel.hidden = trabajos.length === 0;
    $('descargas').innerHTML = trabajos.map((t) => {
      const hechos = t.descargados + t.omitidos + t.fallidos;
      const pct = t.total ? Math.round((100 * hechos) / t.total) : (t.estado === 'completado' ? 100 : 0);
      return `<div class="trabajo">
          <div><strong>${esc(t.nombre)}</strong> · ${esc(periodo(t.anio, t.mes))}${t.dias ? ` (días ${t.dias.join(', ')})` : ''}
            <span class="badge ${esc(t.estado)}">${esc(t.estado.replace('_', ' '))}</span></div>
          <div class="barra"><div style="width:${pct}%"></div></div>
          <div class="tarjeta__meta">${t.descargados} descargados · ${t.omitidos} ya estaban · ${t.fallidos} fallaron · total ${t.total}
            ${t.mensaje ? `<br>${esc(t.mensaje)}` : ''}</div>
        </div>`;
    }).join('');

    let alguienTermino = false;
    trabajos.forEach((t) => {
      const antes = estadoDescargas[t.id];
      if (antes && antes !== t.estado && (t.estado === 'completado' || t.estado === 'error')) alguienTermino = true;
      estadoDescargas[t.id] = t.estado;
    });
    if (alguienTermino) enrutar();
    const activos = trabajos.some((t) => t.estado === 'pendiente' || t.estado === 'en_curso');
    temporizador = setTimeout(actualizarDescargas, activos ? 2000 : 15000);
  }

  // --------------------------------------------------------------- inicio
  function iniciar() {
    $('mes').innerHTML = '<option value="">—</option>' +
      MESES.map((m, i) => `<option value="${i + 1}">${m}</option>`).join('');
    $('formBusqueda').addEventListener('submit', (ev) => {
      ev.preventDefault();
      const anio = $('anio').value.trim();
      const mes = $('mes').value;
      if (mes && !anio) {
        error('Para consultar un mes indicá también el año.');
        return;
      }
      window.location.hash = '#/buscar' + qs({ q: $('q').value.trim(), anio, mes });
    });
    document.addEventListener('click', alHacerClick);
    window.addEventListener('hashchange', enrutar);
    enrutar();
    actualizarDescargas();
  }

  // Expuesto para los tests de humo (tests/frontend_smoke.mjs).
  window.HemerotecaApp = { enrutar, actualizarDescargas, acciones, esc, qs };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', iniciar);
  } else {
    iniciar();
  }
})();
