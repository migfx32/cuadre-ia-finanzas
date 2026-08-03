/* Cuadre — interfaz. Sin dependencias externas.
 *
 * Dos reglas que se cumplen en todo el archivo:
 *   1. Ninguna cifra se calcula aquí. Todo importe, estado y diferencia llega ya
 *      resuelto por el motor determinista; la interfaz sólo lo muestra.
 *   2. Nada se inserta como HTML. Todo texto viaja por `textContent`, de modo que
 *      un dato de origen no puede convertirse en marcado.
 */
'use strict';

const estado = {
  usuario: 'ana',
  roles: {},
  aprendizaje: false,
  vista: 'tablero',
  mesa: null,
  seleccion: null,
  facturas: null,
  expedientes: null,
  pedidos: null,
};

/* ── utilidades ─────────────────────────────────────────── */

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function el(etiqueta, opciones = {}, hijos = []) {
  const nodo = document.createElement(etiqueta);
  for (const [clave, valor] of Object.entries(opciones)) {
    if (valor === null || valor === undefined || valor === false) continue;
    if (clave === 'clase') nodo.className = valor;
    else if (clave === 'texto') nodo.textContent = valor;
    else if (clave === 'datos') for (const [k, v] of Object.entries(valor)) nodo.dataset[k] = v;
    else if (clave.startsWith('on')) nodo.addEventListener(clave.slice(2), valor);
    else nodo.setAttribute(clave, valor === true ? '' : valor);
  }
  for (const hijo of [].concat(hijos)) {
    if (hijo === null || hijo === undefined || hijo === false) continue;
    nodo.append(typeof hijo === 'string' || typeof hijo === 'number' ? String(hijo) : hijo);
  }
  return nodo;
}

function vaciar(nodo) { while (nodo.firstChild) nodo.removeChild(nodo.firstChild); }

function pintar(destino, contenido) {
  const nodo = typeof destino === 'string' ? $(destino) : destino;
  vaciar(nodo);
  nodo.append(...[].concat(contenido).filter(Boolean));
  return nodo;
}

function aviso(mensaje, tipo = 'info') {
  pintar('#barra-estado', el('span', { clase: `msg ${tipo}`, texto: mensaje }));
  if (tipo === 'ok') setTimeout(() => { const b = $('#barra-estado'); if (b.textContent === mensaje) vaciar(b); }, 6000);
}

function cargando(mensaje) { pintar('#barra-estado', el('span', { clase: 'msg info cargando', texto: mensaje })); }

function cajaVacia(texto) { return el('p', { clase: 'vacio', texto }); }

async function api(ruta, opciones = {}) {
  const cfg = { method: opciones.method || 'GET', headers: { 'X-Usuario': estado.usuario } };
  if (opciones.cuerpo) {
    cfg.headers['Content-Type'] = 'application/json';
    cfg.body = JSON.stringify(Object.assign({ usuario: estado.usuario }, opciones.cuerpo));
  }
  const respuesta = await fetch(ruta, cfg);
  const datos = await respuesta.json().catch(() => ({ error: 'respuesta ilegible del servidor' }));
  if (!respuesta.ok) {
    const err = new Error(datos.error || `error ${respuesta.status}`);
    err.detalle = datos.detalle;
    err.codigo = respuesta.status;
    throw err;
  }
  return datos;
}

function fallo(exc) {
  const extra = exc.codigo === 403 ? ' — la regla se aplica en el servidor, no en la pantalla.' : '';
  aviso(`${exc.message}${extra}`, 'error');
}

/* Clase visual de un estado. El texto siempre acompaña al color. */
function claseEstado(valor) {
  const v = String(valor || '');
  if (['exacto_1_a_1', 'completo', 'sin_necesidad', 'resuelta', 'confirmado_por_revisor',
       'automatico_confirmado', 'cerrado'].includes(v)) return 'e-ok';
  if (['ambiguo', 'duplicado', 'invalido', 'fila_invalida', 'aritmetica_inconsistente',
       'rechazado_por_revisor'].includes(v)) return 'e-error';
  if (['pendiente', 'pendiente_revision', 'sugerido_1_a_1', 'grupo_1_a_n', 'grupo_n_a_1',
       'grupo_n_a_n', 'sugerir', 'abierta', 'investigando'].includes(v)) return 'e-alerta';
  return 'e-neutro';
}

function marca(valor) {
  return el('span', { clase: `marca-estado ${claseEstado(valor)}`, texto: String(valor ?? '—') });
}

function tabla(columnas, filas, opciones = {}) {
  if (!filas.length) return cajaVacia(opciones.vacio || 'No hay filas que cumplan el filtro.');
  const cuerpo = el('tbody');
  filas.forEach((fila, i) => {
    const tr = el('tr', {
      tabindex: '0',
      'data-indice': String(i),
      'aria-selected': opciones.seleccionada && opciones.seleccionada(fila) ? 'true' : 'false',
    });
    columnas.forEach((col) => {
      const valor = col.valor(fila);
      tr.append(el('td', { clase: col.num ? 'num' : null },
        valor instanceof Node ? valor : String(valor ?? '—')));
    });
    if (opciones.alSeleccionar) {
      const activar = () => opciones.alSeleccionar(fila);
      tr.addEventListener('click', activar);
      tr.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); activar(); }
        if (ev.key === 'ArrowDown' && tr.nextElementSibling) { ev.preventDefault(); tr.nextElementSibling.focus(); }
        if (ev.key === 'ArrowUp' && tr.previousElementSibling) { ev.preventDefault(); tr.previousElementSibling.focus(); }
      });
    }
    cuerpo.append(tr);
  });
  return el('table', {}, [
    opciones.titulo ? el('caption', { texto: opciones.titulo }) : null,
    el('thead', {}, el('tr', {}, columnas.map((c) => el('th', { scope: 'col', texto: c.titulo })))),
    cuerpo,
  ]);
}

function definiciones(pares) {
  const dl = el('dl');
  pares.filter(Boolean).forEach(([k, v]) => {
    dl.append(el('div', { clase: 'par' }, [el('dt', { texto: k }), el('dd', { texto: String(v ?? '—') })]));
  });
  return dl;
}

function chips(mapa, etiquetas = {}) {
  const entradas = Object.entries(mapa || {});
  if (!entradas.length) return cajaVacia('Sin datos todavía.');
  return entradas.map(([clave, n]) => el('span', { clase: `chip ${claseEstado(clave)}` }, [
    el('span', { texto: `${etiquetas[clave] || clave.replace(/_/g, ' ')}: ` }),
    el('span', { clase: 'n', texto: String(n) }),
  ]));
}

function listaSi(titulo, valores) {
  if (!valores || !valores.length) return null;
  return el('div', {}, [
    el('h3', { texto: titulo }),
    el('ul', { clase: 'lista-limpia' }, valores.map((v) => el('li', { texto: String(v) }))),
  ]);
}

function botonIA(entidad, entidadId) {
  return el('button', {
    clase: 'btn pequeno',
    onclick: () => explicar(entidad, entidadId),
    title: 'Asistente explicativo local basado en reglas: redacta con plantillas '
      + 'del propio programa, sin modelo externo. No calcula, no aprueba y no modifica cifras.',
    texto: 'Explicar',
  });
}

/* ── modal ──────────────────────────────────────────────── */

function modal(titulo, campos, alAceptar) {
  $('#modal-titulo').textContent = titulo;
  const cuerpo = $('#modal-cuerpo');
  vaciar(cuerpo);
  const entradas = {};
  campos.forEach((campo) => {
    if (campo.tipo === 'nota') { cuerpo.append(el('p', { clase: 'analogia', texto: campo.texto })); return; }
    const id = `modal-${campo.nombre}`;
    cuerpo.append(el('label', { for: id, texto: campo.etiqueta }));
    const control = campo.tipo === 'textarea'
      ? el('textarea', { id, rows: '3', placeholder: campo.ejemplo || '' })
      : el('input', { id, type: 'text', placeholder: campo.ejemplo || '' });
    entradas[campo.nombre] = control;
    cuerpo.append(control);
  });
  $('#modal').hidden = false;
  const primero = Object.values(entradas)[0];
  if (primero) primero.focus();

  const cerrar = () => {
    $('#modal').hidden = true;
    $('#modal-aceptar').replaceWith($('#modal-aceptar').cloneNode(true));
    $('#modal-cancelar').replaceWith($('#modal-cancelar').cloneNode(true));
    document.removeEventListener('keydown', escapar);
  };
  const escapar = (ev) => { if (ev.key === 'Escape') cerrar(); };
  document.addEventListener('keydown', escapar);
  $('#modal-cancelar').addEventListener('click', cerrar);
  $('#modal-aceptar').addEventListener('click', async () => {
    const valores = {};
    for (const [k, v] of Object.entries(entradas)) valores[k] = v.value.trim();
    cerrar();
    await alAceptar(valores);
  });
}

/* ── navegación ─────────────────────────────────────────── */

const cargadores = {
  tablero: cargarTablero,
  conciliacion: cargarConciliacion,
  facturas: cargarFacturas,
  excepciones: cargarExcepciones,
  pedidos: cargarPedidos,
  trazabilidad: async () => {},
  auditoria: cargarAuditoria,
};

function mostrar(vista) {
  estado.vista = vista;
  $$('.vista').forEach((s) => { s.hidden = s.id !== `vista-${vista}`; });
  $$('.pestana').forEach((b) => {
    const activa = b.dataset.vista === vista;
    if (activa) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
  });
  cargadores[vista]().catch(fallo);
}

/* ── 1. Cierre ──────────────────────────────────────────── */

async function cargarTablero() {
  cargando('Calculando el tablero de cierre…');
  const t = await api('/api/dashboard');
  const cop = t.totales.COP || {};
  const usd = t.totales.USD || {};
  const c = t.cobertura.conteos;
  const totalFilas = c.conciliados + c.ambiguos + c.pendientes + c.invalidos;

  pintar('#tarjetas-kpi', [
    tarjeta('Estado del periodo', t.estado, `${t.periodo.start} → ${t.periodo.end}`),
    tarjeta('Diferencia COP', cop.diferencia ?? '—', `banco ${cop.banco ?? '—'} · contable ${cop.contable ?? '—'}`),
    tarjeta('Diferencia USD', usd.diferencia ?? '—', `banco ${usd.banco ?? '—'} · contable ${usd.contable ?? '—'}`),
    tarjeta('Filas conciliadas', `${c.conciliados} / ${totalFilas}`,
      `${c.ambiguos} ambiguas · ${c.pendientes} pendientes · ${c.invalidos} inválidas`),
    tarjeta('Excepciones abiertas', String(t.excepciones.abiertas),
      `${t.excepciones.criticas_abiertas} críticas bloquean el cierre`),
  ]);

  const ev = t.cierre;
  pintar('#estado-cierre', [
    el('p', {}, [
      el('strong', { texto: ev.puede_cerrar ? 'Listo para cerrar. ' : 'Cierre bloqueado. ' }),
      marca(t.estado),
    ]),
    el('ul', { clase: 'lista-limpia' }, ev.condiciones_evaluadas.map((cond) => {
      const bloqueo = ev.bloqueos.find((b) => b.condicion === cond);
      return el('li', {}, [
        marca(bloqueo ? 'bloqueada' : 'cumple'), ' ',
        el('strong', { texto: cond.replace(/_/g, ' ') }),
        bloqueo ? el('div', { texto: bloqueo.detalle }) : null,
      ]);
    })),
    el('p', { clase: 'aviso-linea', texto: ev.aviso }),
    botonIA('cierre', t.periodo.start),
  ]);

  const filasSaldo = [];
  for (const [moneda, lados] of Object.entries(t.saldos)) {
    for (const [lado, s] of Object.entries(lados)) {
      filasSaldo.push({ moneda, lado, ...s });
    }
  }
  pintar('#tabla-saldos', tabla([
    { titulo: 'Moneda', valor: (f) => f.moneda },
    { titulo: 'Lado', valor: (f) => f.lado },
    { titulo: 'Saldo inicial', valor: (f) => f.saldo_inicial, num: true },
    { titulo: 'Entradas', valor: (f) => f.entradas, num: true },
    { titulo: 'Salidas', valor: (f) => f.salidas, num: true },
    { titulo: 'Saldo final', valor: (f) => f.saldo_final, num: true },
    { titulo: 'Filas', valor: (f) => f.filas_en_periodo, num: true },
  ], filasSaldo, { titulo: 'El saldo inicial sintético es 0.00 y se declara de forma explícita.' }));

  pintar('#tabla-vencimientos', tabla([
    { titulo: 'Expediente', valor: (f) => f.expediente_id },
    { titulo: 'Asunto', valor: (f) => f.titulo },
    { titulo: 'Prioridad', valor: (f) => marca(f.prioridad) },
    { titulo: 'Vence', valor: (f) => f.vence_en },
    { titulo: 'Responsable', valor: (f) => f.responsable },
  ], t.vencimientos, { vacio: 'No hay expedientes por vencer.' }));

  aviso(`Tablero actualizado — ${t.dataset_id}`, 'ok');
}

function tarjeta(etiqueta, valor, nota) {
  return el('div', { clase: 'tarjeta' }, [
    el('div', { clase: 'etiqueta', texto: etiqueta }),
    el('div', { clase: 'valor', texto: String(valor) }),
    el('div', { clase: 'nota', texto: nota || '' }),
  ]);
}

/* ── 2. Conciliación ────────────────────────────────────── */

async function cargarConciliacion() {
  cargando('Ejecutando el motor de conciliación…');
  const params = new URLSearchParams();
  if ($('#f-estado').value) params.set('estado', $('#f-estado').value);
  if ($('#f-moneda').value) params.set('moneda', $('#f-moneda').value);
  if ($('#f-busqueda').value) params.set('q', $('#f-busqueda').value);
  const datos = await api(`/api/reconciliation/workbench?${params}`);
  estado.mesa = datos;

  pintar('#resumen-conciliacion', chips(datos.resumen));
  pintar('#tabla-conciliacion', tabla([
    { titulo: 'Estado', valor: (f) => marca(f.tipo) },
    { titulo: 'Grupo', valor: (f) => f.match_id || '—' },
    { titulo: 'Banco', valor: (f) => f.banco.map((m) => m.id).join(', ') || '—' },
    { titulo: 'Contabilidad', valor: (f) => f.contables.map((m) => m.id).join(', ') || '—' },
    { titulo: 'Importe', valor: (f) => f.importe_banco, num: true },
    { titulo: 'Mon.', valor: (f) => f.moneda },
    { titulo: 'Dif.', valor: (f) => f.diferencia, num: true },
    { titulo: 'Regla', valor: (f) => f.regla },
    { titulo: 'Revisión', valor: (f) => marca(f.estado_revision) },
  ], datos.filas, {
    titulo: `${datos.mostradas} de ${datos.total} filas. Enter o clic para abrir el detalle; ↑ ↓ para recorrer.`,
    alSeleccionar: seleccionarFila,
    seleccionada: (f) => estado.seleccion && f.match_id === estado.seleccion.match_id,
  }));

  if (datos.filas.length) seleccionarFila(estado.seleccion
    ? datos.filas.find((f) => f.match_id === estado.seleccion.match_id) || datos.filas[0]
    : datos.filas[0]);
  aviso(`${datos.total} filas en la mesa`, 'ok');
}

function seleccionarFila(fila) {
  estado.seleccion = fila;
  $$('#tabla-conciliacion tbody tr').forEach((tr) => tr.setAttribute('aria-selected', 'false'));

  pintar('#panel-banco', fila.banco.length
    ? fila.banco.map(fichaMovimiento)
    : cajaVacia('Este caso no tiene fila bancaria: es un registro contable sin pareja.'));

  const contables = fila.contables.length ? fila.contables : fila.candidatos;
  pintar('#panel-contable', [
    contables.length
      ? el('div', {}, contables.map(fichaMovimiento))
      : cajaVacia('Sin contraparte ni candidatos: el motor no encontró ninguna fila compatible.'),
    fila.candidatos.length && fila.contables.length
      ? el('p', { clase: 'aviso-linea', texto: `Candidatos equivalentes: ${fila.candidatos.map((c) => c.id || c).join(', ')}` })
      : null,
  ]);

  pintar('#panel-decision', [
    definiciones([
      ['Estado determinista', fila.tipo],
      ['Regla aplicada', fila.regla],
      ['Versión de la regla', fila.version_regla],
      ['Puntaje', fila.puntaje],
      ['Diferencia', `${fila.diferencia} ${fila.moneda}`],
      ['Revisión', fila.estado_revision],
    ]),
    el('p', { texto: fila.razon }),
    Object.keys(fila.componentes_puntaje || {}).length
      ? definiciones(Object.entries(fila.componentes_puntaje)) : null,
    fila.requiere_revision
      ? el('div', { clase: 'botonera' }, [
          el('button', { clase: 'btn', texto: 'Proponer', onclick: () => decidir(fila, 'proponer') }),
          el('button', { clase: 'btn primario', texto: 'Confirmar', onclick: () => decidir(fila, 'confirmar') }),
          el('button', { clase: 'btn', texto: 'Rechazar', onclick: () => decidir(fila, 'rechazar') }),
          fila.match_id ? botonIA('coincidencia', fila.match_id) : botonIA('movimiento',
            (fila.banco[0] || fila.contables[0] || {}).id),
        ])
      : el('p', { clase: 'aviso-linea', texto: 'Coincidencia exacta 1:1 clasificada automáticamente. No admite decisión de revisión.' }),
    el('div', { clase: 'botonera' }, [
      el('button', {
        clase: 'btn pequeno', texto: 'Ver trazabilidad',
        onclick: () => { $('#traza-id').value = fila.match_id || (fila.banco[0] || fila.contables[0]).id; mostrar('trazabilidad'); trazar(); },
      }),
    ]),
  ]);
}

function fichaMovimiento(m) {
  return el('div', { clase: 'panel' }, [
    el('h3', {}, [`${m.id} `, marca(m.lado)]),
    definiciones([
      ['Importe', `${m.importe} ${m.moneda}`],
      ['Fecha', m.fecha],
      ['Fecha valor', m.fecha_valor],
      ['Cuenta', m.cuenta],
      ['Referencia', m.referencia],
      ['Descripción', m.descripcion],
      ['Contraparte', m.contraparte],
      ['Tipo', m.tipo],
      ['Lote', m.lote],
      ['Huella del archivo', `${String(m.huella_fuente).slice(0, 16)}…`],
    ]),
  ]);
}

async function decidir(fila, accion) {
  if (!fila.match_id) {
    aviso('Este caso no es un grupo: resuélvalo desde su expediente en «Descuadres».', 'error');
    return;
  }
  modal(`${accion[0].toUpperCase()}${accion.slice(1)} ${fila.match_id}`, [
    { tipo: 'nota', texto: 'Quien prepara no aprueba. El servidor rechaza la acción si usted mismo propuso este grupo.' },
    { nombre: 'motivo', etiqueta: 'Motivo (obligatorio)', tipo: 'textarea', ejemplo: 'Ej.: Verificado contra el extracto del banco.' },
    { nombre: 'evidencia', etiqueta: 'Evidencia (referencia documental)', ejemplo: 'Ej.: EXTRACTO-JUL-2026, folio 12' },
  ], async (v) => {
    try {
      cargando('Registrando la decisión…');
      await api('/api/matches/review', {
        method: 'POST',
        cuerpo: { match_id: fila.match_id, accion, motivo: v.motivo, evidencia: v.evidencia ? { referencia: v.evidencia } : null },
      });
      aviso(`Decisión registrada en la cadena de auditoría (${accion}).`, 'ok');
      await cargarConciliacion();
    } catch (exc) { fallo(exc); }
  });
}

async function importarEnVivo() {
  modal('Importar lote en vivo', [
    { tipo: 'nota', texto: 'El lote nuevo se añade sin tocar los archivos originales ni la corrida principal. Deje la ruta vacía para usar 03_DATOS_SINTETICOS/prueba_en_vivo/.' },
    { tipo: 'nota', texto: 'Sólo se aceptan archivos .csv dentro de 03_DATOS_SINTETICOS/prueba_en_vivo/ o resultados/importar/. Cualquier otra ruta se rechaza: la aplicación no lee archivos arbitrarios de la máquina.' },
    { nombre: 'lote', etiqueta: 'Nombre del lote', ejemplo: 'vivo-demo' },
    { nombre: 'ruta_banco', etiqueta: 'Ruta del CSV bancario (opcional)', ejemplo: '03_DATOS_SINTETICOS/prueba_en_vivo/live_bank.csv' },
    { nombre: 'ruta_contable', etiqueta: 'Ruta del CSV contable (opcional)', ejemplo: '03_DATOS_SINTETICOS/prueba_en_vivo/live_ledger.csv' },
  ], async (v) => {
    try {
      cargando('Importando y reconciliando el lote…');
      const r = await api('/api/import', {
        method: 'POST',
        cuerpo: { lote: v.lote || null, ruta_banco: v.ruta_banco || null, ruta_contable: v.ruta_contable || null },
      });
      const nuevas = r.coincidencias_nuevas.map((c) => `${c.match_id} (${c.tipo})`).join(', ') || 'ninguna';
      aviso(`Lote ${r.lote}: ${r.filas_importadas} filas. Coincidencias nuevas: ${nuevas}. Corrida principal intacta.`, 'ok');
      await cargarConciliacion();
    } catch (exc) { fallo(exc); }
  });
}

/* ── 3. Facturas ────────────────────────────────────────── */

async function cargarFacturas() {
  cargando('Comparando pedido, recepción y factura…');
  const datos = await api('/api/invoices');
  estado.facturas = datos;
  pintar('#resumen-facturas', chips(datos.resumen));
  pintar('#tabla-facturas', tabla([
    { titulo: 'Factura', valor: (f) => f.invoice_id },
    { titulo: 'Proveedor', valor: (f) => f.comparacion.vendor_id || '—' },
    { titulo: 'Pedido', valor: (f) => f.comparacion.po_id || '—' },
    { titulo: 'Estado', valor: (f) => marca(f.estado_primario) },
    { titulo: 'Alertas', valor: (f) => String(f.alertas.length), num: true },
    { titulo: 'Total', valor: (f) => f.comparacion.aritmetica.total_declarado, num: true },
    { titulo: 'DIAN (simulado)', valor: (f) => f.dian.estado_simulado || '—' },
  ], datos.filas, {
    titulo: `${datos.total} facturas. Enter o clic para ver el detalle completo.`,
    alSeleccionar: detalleFactura,
  }));
  if (datos.filas.length) detalleFactura(datos.filas[0]);
  aviso(`${datos.total} facturas evaluadas`, 'ok');
}

function detalleFactura(f) {
  const a = f.comparacion.aritmetica;
  pintar('#detalle-factura', [
    el('h3', {}, [`Factura ${f.invoice_id} `, marca(f.estado_primario)]),
    el('div', { clase: 'rejilla-2' }, [
      el('div', {}, [
        el('h3', { texto: 'Aritmética recalculada con decimales' }),
        definiciones([
          ['Fórmula', a.formula],
          ['Subtotal declarado', a.subtotal_declarado],
          ['Subtotal recalculado', a.subtotal_recalculado],
          ['Impuesto declarado', a.impuesto_declarado],
          ['Impuesto recalculado', a.impuesto_recalculado],
          ['Total declarado', a.total_declarado],
          ['Total recalculado', a.total_recalculado],
          ['¿Cuadra?', a.cuadra ? 'Sí' : 'No'],
        ]),
      ]),
      el('div', {}, [
        el('h3', { texto: 'Tres vías y soporte' }),
        definiciones([
          ['Pedido', f.comparacion.po_id],
          ['Estado del pedido', f.comparacion.estado_pedido],
          ['Cantidad pedida', f.comparacion.cantidad_pedida],
          ['Cantidad recibida', f.comparacion.cantidad_recibida],
          ['Cantidad facturada', f.comparacion.cantidad_facturada],
          ['Precio pactado', f.comparacion.precio_pactado],
          ['Precio facturado', f.comparacion.precio_facturado],
          ['Recepciones', (f.comparacion.recepciones || []).join(', ') || 'ninguna'],
          ['Soporte', (f.comparacion.soporte || {}).support_id || 'sin soporte'],
          ['Huella del soporte', ((f.comparacion.soporte || {}).sha256 || '—').slice(0, 16)],
          ['DIAN (simulado)', f.dian.estado_simulado],
          ['CUFE calculado', f.dian.cufe_calculado ? 'sí' : 'no'],
          ['Acredita cumplimiento tributario', f.dian.acredita_cumplimiento_tributario ? 'sí' : 'no'],
          ['Aviso DIAN', f.dian.aviso],
        ]),
      ]),
    ]),
    el('h3', { texto: 'Alertas' }),
    f.alertas.length
      ? el('ul', { clase: 'lista-limpia' }, f.alertas.map((al) => el('li', {}, [
          marca(al.severidad), ' ', el('strong', { texto: al.codigo }), ' — ', al.mensaje,
        ])))
      : cajaVacia('Sin alertas: pedido, recepción y factura coinciden.'),
    el('div', { clase: 'botonera' }, [
      botonIA('factura', f.invoice_id),
      el('button', {
        clase: 'btn pequeno', texto: 'Ver trazabilidad',
        onclick: () => { $('#traza-id').value = f.invoice_id; mostrar('trazabilidad'); trazar(); },
      }),
    ]),
  ]);
}

/* ── 4. Descuadres ──────────────────────────────────────── */

async function cargarExcepciones() {
  cargando('Reuniendo los expedientes de excepción…');
  const params = new URLSearchParams();
  ['estado', 'categoria', 'prioridad'].forEach((k) => {
    const v = $(`#f-exc-${k}`).value;
    if (v) params.set(k, v);
  });
  const datos = await api(`/api/exceptions?${params}`);
  estado.expedientes = datos;

  rellenarFiltro('#f-exc-estado', datos.flujo);
  rellenarFiltro('#f-exc-categoria', Object.keys(datos.por_categoria));

  const exposicion = Object.entries(datos.exposicion).map(([m, v]) =>
    el('span', { clase: 'chip e-alerta', texto: `Exposición ${m}: ${v.monto_absoluto} (${v.criticas} críticas)` }));
  pintar('#resumen-excepciones', [...chips(datos.resumen), ...exposicion]);

  pintar('#tabla-excepciones', tabla([
    { titulo: 'Expediente', valor: (f) => f.expediente_id },
    { titulo: 'Categoría', valor: (f) => f.categoria.replace(/_/g, ' ') },
    { titulo: 'Asunto', valor: (f) => f.titulo },
    { titulo: 'Prioridad', valor: (f) => marca(f.prioridad) },
    { titulo: 'Estado', valor: (f) => marca(f.estado) },
    { titulo: 'Monto', valor: (f) => `${f.monto} ${f.moneda}`, num: true },
    { titulo: 'Material', valor: (f) => (f.material ? 'sí' : 'no') },
    { titulo: 'Antigüedad', valor: (f) => `${f.antiguedad_dias} d`, num: true },
    { titulo: 'Vence', valor: (f) => f.vence_en },
    { titulo: 'Responsable', valor: (f) => f.responsable },
  ], datos.filas, {
    titulo: `${datos.total} expedientes. Enter o clic para abrir la carpeta del caso.`,
    alSeleccionar: detalleExpediente,
  }));
  if (datos.filas.length) detalleExpediente(datos.filas[0]);
  aviso(`${datos.total} expedientes`, 'ok');
}

function rellenarFiltro(sel, valores) {
  const nodo = $(sel);
  const actual = nodo.value;
  vaciar(nodo);
  nodo.append(el('option', { value: '', texto: 'Todos' }));
  valores.forEach((v) => nodo.append(el('option', { value: v, texto: v.replace(/_/g, ' ') })));
  nodo.value = actual;
}

function detalleExpediente(e) {
  const acciones = [
    ['investigar', 'Investigar'], ['proponer', 'Proponer solución'], ['confirmar', 'Confirmar'],
    ['solicitar_correccion', 'Solicitar corrección'], ['resolver', 'Resolver'], ['reabrir', 'Reabrir'],
  ];
  pintar('#detalle-expediente', [
    el('h3', {}, [`${e.expediente_id} — ${e.titulo} `, marca(e.estado)]),
    definiciones([
      ['Categoría', e.categoria], ['Regla', e.regla], ['Versión de la regla', e.version_regla],
      ['Monto', `${e.monto} ${e.moneda}`], ['Material', e.material ? 'sí' : 'no'],
      ['Crítica para el cierre', e.critica ? 'sí' : 'no'],
      ['Abierta', e.abierta_en], ['Vence', e.vence_en], ['Antigüedad', `${e.antiguedad_dias} días`],
      ['Responsable', e.responsable], ['Próxima acción', e.proxima_accion],
      ['Registros', e.registros.map((r) => `${r.tipo}:${r.id}`).join(', ')],
      ['Transiciones permitidas', e.transiciones_permitidas.join(', ')],
    ]),
    el('h3', { texto: 'Historial completo (no se trunca)' }),
    el('ul', { clase: 'lista-limpia' }, e.historial.map((h) => el('li', {}, [
      marca(h.estado), ` ${h.usuario} (${h.rol || 'sistema'}) — ${h.motivo || h.comentario || 'sin motivo'} · ${h.creado_en}`,
    ]))),
    el('div', { clase: 'botonera' }, [
      ...acciones.map(([accion, etiqueta]) => el('button', {
        clase: 'btn pequeno', texto: etiqueta, onclick: () => flujoExcepcion(e, accion),
      })),
      botonIA('expediente', e.expediente_id),
      el('button', {
        clase: 'btn pequeno', texto: 'Ver trazabilidad',
        onclick: () => { $('#traza-id').value = e.expediente_id; mostrar('trazabilidad'); trazar(); },
      }),
    ]),
    cargaDeSoporte(e),
  ]);
}

/* Carga de evidencia documental. Los límites reales los impone el servidor;
   aquí sólo se anuncian para que la persona sepa qué esperar. */
function cargaDeSoporte(e) {
  const entrada = el('input', { type: 'file', id: 'adjunto-archivo', accept: '.pdf,.png,.jpg,.jpeg,.txt' });
  return el('div', { clase: 'panel' }, [
    el('h3', { texto: 'Adjuntar evidencia' }),
    el('p', { clase: 'ayuda', texto: 'Máximo 5 MB y 20 archivos. Sólo pdf, png, jpg, jpeg o txt; el servidor comprueba además la firma binaria, renombra con un identificador propio y guarda fuera del directorio público.' }),
    entrada,
    el('button', {
      clase: 'btn pequeno', texto: 'Subir',
      onclick: async () => {
        const archivo = entrada.files && entrada.files[0];
        if (!archivo) { aviso('Elija un archivo antes de subirlo.', 'error'); return; }
        const formulario = new FormData();
        formulario.append('entidad_id', e.expediente_id);
        formulario.append('usuario', estado.usuario);
        formulario.append('archivo', archivo, archivo.name);
        try {
          cargando('Validando y guardando el adjunto…');
          const r = await fetch('/api/attachments', {
            method: 'POST', headers: { 'X-Usuario': estado.usuario }, body: formulario,
          });
          const datos = await r.json();
          if (!r.ok) throw Object.assign(new Error(datos.error), { codigo: r.status });
          aviso(`Adjunto aceptado como ${datos.nombre_guardado} (SHA-256 ${datos.sha256.slice(0, 12)}…), fuera del directorio público.`, 'ok');
        } catch (exc) { fallo(exc); }
      },
    }),
  ]);
}

async function flujoExcepcion(e, accion) {
  const exigeEvidencia = ['resolver', 'reabrir'].includes(accion);
  modal(`${accion.replace(/_/g, ' ')} — ${e.expediente_id}`, [
    { tipo: 'nota', texto: exigeEvidencia
        ? 'Esta acción exige motivo escrito y evidencia. El servidor la rechaza sin ambos.'
        : 'Toda acción queda sellada en la cadena de auditoría con su autor y su motivo.' },
    { nombre: 'motivo', etiqueta: `Motivo${exigeEvidencia ? ' (obligatorio)' : ''}`, tipo: 'textarea' },
    { nombre: 'evidencia', etiqueta: `Evidencia${exigeEvidencia ? ' (obligatoria)' : ''}`, ejemplo: 'Ej.: NC-2026-114 del proveedor' },
  ], async (v) => {
    try {
      cargando('Registrando el movimiento del expediente…');
      await api('/api/exceptions/workflow', {
        method: 'POST',
        cuerpo: {
          expediente_id: e.expediente_id, accion, motivo: v.motivo,
          evidencia: v.evidencia ? { referencia: v.evidencia } : null,
        },
      });
      aviso(`Expediente ${e.expediente_id}: ${accion} registrado.`, 'ok');
      await cargarExcepciones();
    } catch (exc) { fallo(exc); }
  });
}

/* ── 5. Reposición ──────────────────────────────────────── */

async function cargarPedidos() {
  cargando('Calculando posiciones de inventario…');
  const datos = await api('/api/orders');
  estado.pedidos = datos;

  pintar('#resumen-pedidos', chips(datos.resumen));
  pintar('#tabla-pedidos', tabla([
    { titulo: 'SKU', valor: (f) => f.sku },
    { titulo: 'Estado', valor: (f) => marca(f.estado) },
    { titulo: 'Existencia', valor: (f) => f.detalle.existencia ?? '—', num: true },
    { titulo: 'En tránsito', valor: (f) => f.detalle.en_transito ?? '—', num: true },
    { titulo: 'Posición', valor: (f) => f.detalle.posicion_inventario ?? '—', num: true },
    { titulo: 'Punto de pedido', valor: (f) => f.detalle.punto_reorden ?? '—', num: true },
    { titulo: 'Objetivo', valor: (f) => f.detalle.inventario_objetivo ?? '—', num: true },
    { titulo: 'Sugerido', valor: (f) => f.detalle.cantidad_sugerida ?? '—', num: true },
    { titulo: 'Costo', valor: (f) => `${f.detalle.costo_estimado ?? '—'} ${f.detalle.moneda || ''}`, num: true },
    { titulo: 'Política', valor: (f) => f.version_politica || 'sin política' },
    { titulo: 'Crea orden', valor: (f) => (f.crea_orden ? 'sí' : 'no') },
    { titulo: 'Explicación', valor: (f) => botonIA('sugerencia', f.sku) },
  ], datos.filas, {
    titulo: `${datos.total} SKU. Acción máxima del sistema: ${datos.accion_maxima.replace(/_/g, ' ')}. Enter o clic para ver la fórmula completa.`,
    alSeleccionar: detalleSugerencia,
  }));
  aviso(`${datos.filas.length} SKU evaluados`, 'ok');
}

function detalleSugerencia(s) {
  const caja = el('div', { clase: 'panel' }, [
    el('h3', {}, [`${s.sku} `, marca(s.estado)]),
    el('h3', { texto: 'Fórmula paso a paso' }),
    definiciones(Object.entries(s.formula)),
    el('h3', { texto: 'Origen del tránsito' }),
    (s.evidencia.detalle_transito || []).length
      ? tabla([
          { titulo: 'Pedido', valor: (t) => t.po_id },
          { titulo: 'Estado', valor: (t) => marca(t.estado) },
          { titulo: 'Pedido', valor: (t) => t.pedido, num: true },
          { titulo: 'Recibido', valor: (t) => t.recibido, num: true },
          { titulo: 'En tránsito', valor: (t) => t.en_transito, num: true },
        ], s.evidencia.detalle_transito)
      : cajaVacia('Sin pedidos abiertos ni parciales: nada en tránsito.'),
    el('p', { clase: 'aviso-linea', texto: `Acción máxima: ${s.accion_maxima.replace(/_/g, ' ')}. Este cálculo no crea ninguna orden de compra.` }),
  ]);
  const previo = $('#detalle-sugerencia');
  if (previo) previo.replaceWith(el('div', { id: 'detalle-sugerencia' }, caja));
  else $('#vista-pedidos').append(el('div', { id: 'detalle-sugerencia' }, caja));
}

function pintarEscenario(c) {
  pintar('#resumen-pedidos', [
    el('span', { clase: 'chip e-ok', texto: `Caso base intacto tras simular: ${c.base_intacta_tras_simular && c.caso_base_sin_cambios ? 'sí' : 'no'}` }),
    el('span', { clase: 'chip e-ok', texto: `Órdenes creadas: ${c.ordenes_creadas}` }),
    el('span', { clase: 'chip e-alerta', texto: `SKU que cambian: ${c.filas.filter((f) => f.cambia).length}` }),
    el('span', { clase: 'chip', texto: `Persistido: ${c.persistido ? 'sí' : 'no'}` }),
  ]);
  pintar('#tabla-pedidos', tabla([
    { titulo: 'SKU', valor: (f) => f.sku },
    { titulo: 'Estado base', valor: (f) => marca(f.base.estado) },
    { titulo: 'Cant. base', valor: (f) => f.base.cantidad, num: true },
    { titulo: 'Costo base', valor: (f) => f.base.costo, num: true },
    { titulo: 'Estado simulado', valor: (f) => marca(f.simulado.estado) },
    { titulo: 'Cant. simulada', valor: (f) => f.simulado.cantidad, num: true },
    { titulo: 'Costo simulado', valor: (f) => f.simulado.costo, num: true },
    { titulo: '¿Cambia?', valor: (f) => (f.cambia ? 'sí' : 'no') },
  ], c.filas, {
    titulo: `Escenario: demanda ${c.escenario.demanda_pct} %, plazo +${c.escenario.plazo_dias_extra} días. ${c.aviso}`,
  }));
}

async function simular() {
  try {
    cargando('Simulando el escenario…');
    const comparacion = await api('/api/orders/scenario', {
      method: 'POST',
      cuerpo: {
        demanda_pct: Number($('#sim-demanda').value),
        plazo_dias_extra: Number($('#sim-plazo').value),
      },
    });
    pintarEscenario(comparacion);
    aviso('Escenario simulado. El caso base permanece intacto y no se creó ninguna orden.', 'ok');
  } catch (exc) { fallo(exc); }
}

/* ── 6. Trazabilidad ────────────────────────────────────── */

async function trazar() {
  const id = $('#traza-id').value.trim();
  if (!id) { aviso('Escriba un identificador para trazar.', 'error'); return; }
  try {
    cargando(`Reconstruyendo la traza de ${id}…`);
    const t = await api(`/api/trace/${encodeURIComponent(id)}`);
    if (!t.encontrado) {
      pintar('#resultado-traza', cajaVacia(`No hay ninguna cifra, grupo, factura, SKU o expediente con el identificador ${id}.`));
      aviso('Identificador no encontrado', 'error');
      return;
    }
    pintar('#resultado-traza', [
      el('div', { clase: 'panel' }, [
        el('h3', { texto: `Cadena de ${id}` }),
        el('ol', { clase: 'cadena' }, t.cadena.map((p) => el('li', {}, [
          el('div', { clase: 'paso', texto: p.paso }),
          el('div', { clase: 'detalle', texto: p.detalle }),
          el('div', { clase: 'valor', texto: String(p.valor ?? '') }),
          p.nota ? el('div', { clase: 'valor', texto: p.nota }) : null,
        ]))),
        el('p', { clase: 'aviso-linea', texto: `Cadena de auditoría: ${t.verificacion_cadena.motivo}` }),
      ]),
      el('div', { clase: 'desplazable alto' }, tabla([
        { titulo: '#', valor: (e) => e.secuencia, num: true },
        { titulo: 'Evento', valor: (e) => e.tipo },
        { titulo: 'Estado', valor: (e) => `${e.estado_anterior ?? '—'} → ${e.estado_nuevo ?? '—'}` },
        { titulo: 'Autor', valor: (e) => `${e.usuario} (${e.rol})` },
        { titulo: 'Regla', valor: (e) => e.regla || '—' },
        { titulo: 'Motivo', valor: (e) => e.motivo || '—' },
        { titulo: 'Sello', valor: (e) => `${e.event_hash.slice(0, 12)}…` },
      ], t.eventos, { vacio: 'Sin eventos asociados todavía.', titulo: 'Eventos sellados que tocan este identificador' })),
    ]);
    aviso(`Traza completa de ${id}`, 'ok');
  } catch (exc) { fallo(exc); }
}

/* ── 7. Auditoría ───────────────────────────────────────── */

async function cargarAuditoria() {
  cargando('Leyendo la cadena de eventos…');
  const datos = await api('/api/audit?limite=400');
  pintarVerificacion(datos.verificacion);
  pintar('#tabla-eventos', tabla([
    { titulo: '#', valor: (e) => e.secuencia, num: true },
    { titulo: 'Fecha', valor: (e) => e.creado_en },
    { titulo: 'Evento', valor: (e) => e.tipo },
    { titulo: 'Entidad', valor: (e) => `${e.entidad}:${e.entidad_id}` },
    { titulo: 'Cambio', valor: (e) => `${e.estado_anterior ?? '—'} → ${e.estado_nuevo ?? '—'}` },
    { titulo: 'Autor', valor: (e) => `${e.usuario} (${e.rol})` },
    { titulo: 'Motivo', valor: (e) => e.motivo || '—' },
    { titulo: 'Sello previo', valor: (e) => `${e.previous_hash.slice(0, 10)}…` },
    { titulo: 'Sello', valor: (e) => `${e.event_hash.slice(0, 10)}…` },
  ], datos.eventos, { titulo: `${datos.total} eventos sellados en cadena` }));
  aviso(`${datos.total} eventos en la cadena`, 'ok');
}

function pintarVerificacion(v) {
  pintar('#estado-cadena', el('div', { clase: 'panel' }, [
    el('p', {}, [marca(v.valida ? 'cadena íntegra' : 'cadena alterada'), ' ', v.motivo]),
    definiciones([
      ['Alcance verificado', v.ambito === 'libro_completo'
        ? `libro completo (${v.corridas ?? 1} corrida${(v.corridas ?? 1) === 1 ? '' : 's'})`
        : 'parcial'],
      ['Eventos verificados', v.eventos],
      v.eventos_corrida !== undefined
        ? ['De ellos, de la corrida activa', v.eventos_corrida]
        : null,
      ['Primer evento roto', v.roto_en ?? 'ninguno'],
      ['Sello de cabeza', v.hash_cabeza],
      v.fuentes_sin_alterar !== undefined
        ? ['Archivos fuente sin alterar', v.fuentes_sin_alterar ? 'sí, coinciden con el manifiesto' : 'NO — revise el manifiesto']
        : null,
    ]),
  ]));
}

/* ── Asistente explicativo local ────────────────────────── */

async function explicar(entidad, entidadId) {
  if (!entidadId) { aviso('No hay entidad seleccionada para explicar.', 'error'); return; }
  try {
    cargando('Redactando la explicación con las plantillas locales…');
    const x = await api('/api/ai/explain', { method: 'POST', cuerpo: { entidad, entidad_id: entidadId } });
    modal(`Explicación — ${entidad} ${entidadId}`, [], async () => {});
    const cuerpo = $('#modal-cuerpo');
    pintar(cuerpo, [
      el('p', { clase: 'aviso-linea', texto: x.etiqueta }),
      el('p', { texto: x.resumen }),
      listaSi('Causas posibles', x.causas_posibles),
      listaSi('Preguntas propuestas para una persona', x.preguntas_sugeridas),
      listaSi('Límites declarados', x.limites),
      listaSi('Frases neutralizadas por intentar decidir', x.infracciones_neutralizadas),
      el('h3', { texto: 'Cifras: siempre del motor determinista' }),
      definiciones(Object.entries(x.cifras_del_motor || {})
        .filter(([, v]) => typeof v !== 'object')
        .map(([k, v]) => [k.replace(/_/g, ' '), v])),
      definiciones([
        ['Origen del texto', x.asistente || 'plantillas locales'],
        ['Modelo externo invocado', x.modelo_externo_invocado ? 'sí' : 'no — ninguno'],
        ['Autoridad financiera', x.autoridad_financiera ? 'sí' : 'NO — el asistente no decide'],
        ['Puede', (x.puede || []).join(', ')],
        ['No puede', (x.no_puede || []).join(', ')],
        ['Huella de la solicitud', x.sha256_solicitud],
        ['Huella de la respuesta', x.sha256_respuesta],
      ]),
    ]);
    $('#modal-aceptar').textContent = 'Cerrar';
    vaciar($('#barra-estado'));
  } catch (exc) { fallo(exc); }
}

/* ── arranque ───────────────────────────────────────────── */

async function iniciar() {
  try {
    const ctx = await api('/api/context');
    estado.roles = Object.fromEntries(ctx.usuarios.map((u) => [u.user_id, u]));
    const sel = $('#sel-usuario');
    vaciar(sel);
    ctx.usuarios.forEach((u) => sel.append(el('option', { value: u.user_id, texto: `${u.nombre} — ${u.rol}` })));
    sel.value = estado.usuario;
    $('#sub-dataset').textContent =
      `${ctx.dataset_id} · ${ctx.periodo.start} a ${ctx.periodo.end} · reglas ${ctx.reglas.version} · ${ctx.clasificacion_datos}`;
    if (!ctx.corrida_activa) {
      aviso('Escenario no ejecutado todavía. Pulse «Ejecutar escenario».', 'info');
      return;
    }
    mostrar('tablero');
  } catch (exc) { fallo(exc); }
}

function conectar() {
  $$('.pestana').forEach((b) => b.addEventListener('click', () => mostrar(b.dataset.vista)));
  $('#sel-usuario').addEventListener('change', (ev) => {
    estado.usuario = ev.target.value;
    const u = estado.roles[estado.usuario];
    aviso(`Actuando como ${u.nombre} (${u.rol}). Permisos: ${u.permisos.join(', ')}.`, 'info');
    $$('#btn-exportar-json, #btn-exportar-csv').forEach((a) => {
      a.href = a.href.replace(/usuario=[^&]*/, `usuario=${encodeURIComponent(estado.usuario)}`);
    });
  });
  $('#chk-aprendizaje').addEventListener('change', (ev) => {
    estado.aprendizaje = ev.target.checked;
    $$('[data-aprendizaje]').forEach((n) => { n.hidden = !estado.aprendizaje; });
  });

  $('#btn-ejecutar').addEventListener('click', async () => {
    try {
      cargando('Ejecutando el escenario completo…');
      const r = await api('/api/demo/run', { method: 'POST', cuerpo: {} });
      aviso(`Escenario ${r.dataset_id} ejecutado: ${r.metricas.movimientos_procesados} movimientos en ${r.metricas.ms_total} ms.`, 'ok');
      await cargarTablero();
    } catch (exc) { fallo(exc); }
  });
  $('#btn-refrescar').addEventListener('click', () => cargadores[estado.vista]().catch(fallo));
  $('#btn-importar').addEventListener('click', importarEnVivo);

  ['#f-estado', '#f-moneda'].forEach((s) => $(s).addEventListener('change', () => cargarConciliacion().catch(fallo)));
  let temporizador;
  $('#f-busqueda').addEventListener('input', () => {
    clearTimeout(temporizador);
    temporizador = setTimeout(() => cargarConciliacion().catch(fallo), 250);
  });
  ['#f-exc-estado', '#f-exc-categoria', '#f-exc-prioridad'].forEach((s) =>
    $(s).addEventListener('change', () => cargarExcepciones().catch(fallo)));

  ['preparar', 'cerrar', 'reabrir'].forEach((accion) => {
    $(`#btn-${accion}`).addEventListener('click', async () => {
      try {
        cargando('Enviando la decisión de cierre…');
        const r = await api('/api/close/review', {
          method: 'POST',
          cuerpo: {
            accion: accion === 'preparar' ? 'enviar_a_revision' : accion,
            motivo: $('#cierre-motivo').value,
            evidencia: $('#cierre-evidencia').value ? { referencia: $('#cierre-evidencia').value } : null,
          },
        });
        if (r.cerrado === false && r.evaluacion) {
          aviso(`Cierre bloqueado: ${r.evaluacion.bloqueos.map((b) => b.condicion.replace(/_/g, ' ')).join('; ')}.`, 'error');
        } else {
          aviso('Decisión de cierre registrada en la cadena de auditoría.', 'ok');
        }
        await cargarTablero();
      } catch (exc) { fallo(exc); }
    });
  });

  $('#sim-demanda').addEventListener('input', (ev) => { $('#out-demanda').textContent = `${ev.target.value} %`; });
  $('#sim-plazo').addEventListener('input', (ev) => { $('#out-plazo').textContent = `${ev.target.value} días`; });
  $('#btn-simular').addEventListener('click', simular);
  $('#btn-restaurar').addEventListener('click', () => {
    $('#sim-demanda').value = 0; $('#sim-plazo').value = 0;
    $('#out-demanda').textContent = '0 %'; $('#out-plazo').textContent = '0 días';
    cargarPedidos().catch(fallo);
  });

  $('#form-traza').addEventListener('submit', (ev) => { ev.preventDefault(); trazar(); });
  $('#btn-verificar').addEventListener('click', async () => {
    try {
      cargando('Verificando sellos y huellas de archivo…');
      pintarVerificacion(await api('/api/audit/verify'));
      aviso('Verificación completada.', 'ok');
    } catch (exc) { fallo(exc); }
  });
}

document.addEventListener('DOMContentLoaded', () => { conectar(); iniciar(); });
