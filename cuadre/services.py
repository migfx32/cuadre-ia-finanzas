"""Capa de servicios: orquesta motor, persistencia, roles, IA y auditoría.

Una única instancia de `ServicioCuadre` sostiene el estado de la sesión. Toda
mutación pasa por aquí, y aquí es donde se comprueban permisos, segregación de
funciones, motivo y evidencia antes de tocar la base o sellar un evento.
"""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from . import audit, roles
from .ai import AIExplainer
from .config import (
    ADJUNTOS, ARCHIVO_MANIFIESTO, DATOS, DIRECTORIOS_IMPORTACION, DIR_IMPORTAR,
    DIR_PRUEBA_VIVO, EXTENSIONES_PERMITIDAS, FIRMAS, MAX_ADJUNTOS,
    MAX_BYTES_ADJUNTO, RAIZ, cargar_configuracion,
)
from .domain import closing, exceptions as excmod, invoices as invmod, replenishment as repmod
from .domain.reconciliation import conciliar, resumen_por_tipo, verificar_invariantes
from .ingest import (
    ErrorIngesta, MAPEOS, cargar_fuente, leer_csv, normalizar_movimientos,
    sha256_bytes, verificar_manifiesto,
)
from .money import ZERO, money_str
from .store import Almacen

FUENTES_MOVIMIENTOS = ("bank", "ledger")
FUENTES_NEGOCIO = (
    "purchase_orders", "receipts", "invoices", "supports",
    "inventory", "demand", "replenishment_policy",
)


class ErrorServicio(ValueError):
    """Petición válida en forma pero inaceptable por regla de negocio."""


class ServicioCuadre:
    def __init__(self, almacen=None, cfg=None):
        self.cfg = cfg or cargar_configuracion()
        self.almacen = almacen or Almacen()
        self.ia = AIExplainer(self.cfg)
        self._candado = threading.RLock()
        self.corrida_id = None
        self.fuentes = {}
        self.movimientos = []
        self.invalidos = []
        self.resultado = None
        self.facturas = []
        self.sugerencias = []
        self.expedientes = {}
        self.cierre = {"estado": "preparacion", "preparado_por": None, "revisado_por": None,
                       "motivo": None, "evidencia": None, "historial": []}
        self.lotes = []
        self.metricas = {}

    # ------------------------------------------------------------------
    # Corrida principal
    # ------------------------------------------------------------------

    def ejecutar_demo(self, usuario="ana"):
        """Carga las fuentes, ejecuta los cuatro flujos y sella la corrida."""
        rol = roles.exigir(self.cfg, usuario, "ejecutar_demo")
        with self._candado:
            inicio = datetime.now(timezone.utc)
            t0 = _reloj()

            fuentes = {}
            for clave in FUENTES_MOVIMIENTOS + FUENTES_NEGOCIO:
                fuentes[clave] = cargar_fuente(clave)

            banco, inv_b = normalizar_movimientos(fuentes["bank"], "banco")
            libro, inv_l = normalizar_movimientos(fuentes["ledger"], "contabilidad")
            invalidos = inv_b + inv_l

            t_conc = _reloj()
            resultado = conciliar(banco, libro, self.cfg, invalidos)
            ms_conciliacion = (_reloj() - t_conc) * 1000

            fallos = verificar_invariantes(resultado, banco, libro)
            if fallos:
                raise ErrorServicio("invariantes de conciliación violadas: " + "; ".join(fallos))

            facturas = invmod.evaluar_facturas(fuentes, self.cfg)
            sugerencias = repmod.calcular_reposicion(fuentes, self.cfg)
            movimientos = banco + libro
            expedientes = excmod.generar_expedientes(resultado, facturas, self.cfg, movimientos)

            ms_total = (_reloj() - t0) * 1000

            self.corrida_id = f"RUN-{inicio.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:6]}"
            self.fuentes = fuentes
            self.movimientos = movimientos
            self.invalidos = invalidos
            self.resultado = resultado
            self.facturas = facturas
            self.sugerencias = sugerencias
            self.expedientes = {e.expediente_id: e for e in expedientes}
            self.lotes = ["principal"]
            self.cierre = {"estado": "preparacion", "preparado_por": usuario, "revisado_por": None,
                           "motivo": None, "evidencia": None, "historial": []}
            self.metricas = {
                "movimientos_procesados": len(movimientos),
                "ms_conciliacion": round(ms_conciliacion, 3),
                "ms_total": round(ms_total, 3),
                "cumple_menos_de_2s": ms_total < 2000,
            }

            self._persistir_corrida(usuario, rol)
            return self.resumen_corrida()

    def _persistir_corrida(self, usuario, rol):
        cid = self.corrida_id
        a = self.almacen
        resumen = self.resumen_corrida()
        a.ejecutar(
            "INSERT OR REPLACE INTO corridas VALUES (?,?,?,?,?,?,?)",
            (cid, self.cfg.dataset_id, self.cfg.version_reglas, audit.ahora_iso(),
             usuario, "principal", json.dumps(resumen, ensure_ascii=False)),
        )
        a.ejecutar_muchos(
            "INSERT OR REPLACE INTO fuentes VALUES (?,?,?,?,?,?)",
            [(cid, f.nombre, f.ruta, f.sha256, f.bytes_totales, len(f.filas))
             for f in self.fuentes.values()],
        )
        a.ejecutar_muchos(
            "INSERT OR REPLACE INTO movimientos VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(cid, m.id, m.lado, m.cuenta, m.fecha.isoformat(), m.fecha_valor.isoformat(),
              money_str(m.importe), m.moneda, m.referencia, m.descripcion, m.tipo,
              m.contraparte, m.origen, m.sha256_fuente, m.lote,
              self.resultado.clasificacion.get(m.id, "pendiente"),
              self.resultado.pendientes.get(m.id) or
              (self.resultado.ambiguos.get(m.id) or {}).get("motivo"))
             for m in self.movimientos],
        )
        a.ejecutar_muchos(
            "INSERT OR REPLACE INTO coincidencias VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [(cid, c.match_id, c.tipo, c.regla, c.version_regla, c.moneda, c.cuenta,
              json.dumps(c.a_json(), ensure_ascii=False), c.estado_revision, None, None, None)
             for c in self.resultado.coincidencias],
        )
        a.ejecutar_muchos(
            "INSERT OR REPLACE INTO facturas VALUES (?,?,?,?)",
            [(cid, f.invoice_id, f.estado_primario, json.dumps(f.a_json(), ensure_ascii=False))
             for f in self.facturas],
        )
        a.ejecutar_muchos(
            "INSERT OR REPLACE INTO sugerencias VALUES (?,?,?,?)",
            [(cid, s.sku, s.estado, json.dumps(s.a_json(), ensure_ascii=False))
             for s in self.sugerencias],
        )
        a.ejecutar_muchos(
            "INSERT OR REPLACE INTO excepciones VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(cid, e.expediente_id, e.categoria, e.prioridad, e.estado, e.responsable,
              e.vence_en, e.abierta_en, money_str(e.monto), e.moneda, int(e.material),
              json.dumps(e.a_json(), ensure_ascii=False), e.propuesta_por, e.resuelta_por, None)
             for e in self.expedientes.values()],
        )
        a.ejecutar(
            "INSERT OR REPLACE INTO cierres VALUES (?,?,?,?,?,?,?,?)",
            (cid, self._periodo_id(), "preparacion", usuario, None, audit.ahora_iso(), None, None),
        )
        a.registrar_evento(
            corrida_id=cid, tipo="corrida_ejecutada", entidad="corrida", entidad_id=cid,
            estado_anterior=None, estado_nuevo="preparacion", usuario=usuario, rol=rol,
            regla="motor_determinista", version_regla=self.cfg.version_reglas,
            motivo="Ejecución del escenario principal sobre las fuentes sintéticas inmutables.",
            evidencia=resumen, huellas_fuente=self.huellas(),
        )
        # Cada coincidencia automática deja su propio evento trazable.
        for c in self.resultado.coincidencias:
            if c.requiere_revision:
                continue
            a.registrar_evento(
                corrida_id=cid, tipo="clasificacion_automatica", entidad="coincidencia",
                entidad_id=c.match_id, estado_anterior=None, estado_nuevo=c.tipo,
                usuario="sistema", rol="motor_determinista", regla=c.regla,
                version_regla=c.version_regla, motivo=c.razon,
                evidencia={"ids_banco": c.ids_banco, "ids_contables": c.ids_contables,
                           "importe": money_str(c.importe_banco), "moneda": c.moneda},
                huellas_fuente=c.huellas,
            )

    def _periodo_id(self):
        return f"{self.cfg.periodo['start']}..{self.cfg.periodo['end']}"

    def huellas(self):
        return {f.nombre: f.sha256 for f in self.fuentes.values()}

    def exigir_corrida(self):
        if self.resultado is None:
            raise ErrorServicio(
                "todavía no se ha ejecutado el escenario. Use POST /api/demo/run primero."
            )

    def resumen_corrida(self):
        self.exigir_corrida()
        return {
            "corrida_id": self.corrida_id,
            "dataset_id": self.cfg.dataset_id,
            "clasificacion_datos": self.cfg.clasificacion,
            "version_regla": self.cfg.version_reglas,
            "lotes": self.lotes,
            "conciliacion": resumen_por_tipo(self.resultado),
            "totales": self.resultado.totales,
            "cobertura": self.resultado.cobertura,
            "facturas": _conteo([f.estado_primario for f in self.facturas]),
            "reposicion": _conteo([s.estado for s in self.sugerencias]),
            "excepciones": {
                "total": len(self.expedientes),
                "abiertas": sum(1 for e in self.expedientes.values() if e.estado != "resuelta"),
                "criticas_abiertas": len(excmod.abiertas_criticas(list(self.expedientes.values()))),
            },
            "metricas": self.metricas,
            "huellas_fuente": self.huellas(),
        }

    # ------------------------------------------------------------------
    # Vistas
    # ------------------------------------------------------------------

    def contexto(self):
        return {
            "dataset_id": self.cfg.dataset_id,
            "clasificacion_datos": self.cfg.clasificacion,
            "aviso_datos": (
                "Datos sintéticos creados por el participante. Ningún nombre, NIT, CUFE, importe "
                "o movimiento pertenece a una empresa o persona real."
            ),
            "aviso_dian": invmod.AVISO_DIAN,
            "periodo": self.cfg.periodo,
            "cuentas": self.cfg.cuentas,
            "usuarios": roles.descripcion_roles(self.cfg),
            "reglas": {
                "version": self.cfg.version_reglas,
                "tolerancia_importe": {m: money_str(v) for m, v in self.cfg.tolerancia_importe.items()},
                "ventana_dias": self.cfg.ventana_dias,
                "umbral_similitud": self.cfg.umbral_similitud,
                "maximo_grupo_por_lado": self.cfg.max_grupo_por_lado,
                "tolerancia_grupo": money_str(self.cfg.tolerancia_grupo),
                "materialidad": {m: money_str(v) for m, v in self.cfg.materialidad.items()},
                "estados_automaticos": list(self.cfg.estados_automaticos),
                "revision_humana_obligatoria": list(self.cfg.revision_humana_obligatoria),
                "origen_tolerancias": (
                    "supuesto sintético explícito del escenario demostrativo; no es una regla "
                    "atribuida a Smart Ranks"
                ),
            },
            "condiciones_cierre": list(self.cfg.condiciones_cierre),
            "ia": self.ia.estado(),
            "limites": [
                "Aplicación demostrativa local enlazada únicamente a 127.0.0.1.",
                "Roles simulados: no constituyen autenticación productiva.",
                "Campos DIAN simulados: no se calcula CUFE ni se valida UBL.",
                "La IA no determina importes, estados, aprobaciones, cierres ni pedidos.",
                "Ningún secreto ni variable del entorno se guarda ni se exporta.",
            ],
            "corrida_activa": self.corrida_id,
        }

    def tablero(self):
        self.exigir_corrida()
        return closing.tablero(
            self.resultado, list(self.expedientes.values()), self.cfg,
            self.movimientos, self.cierre,
        )

    def mesa_conciliacion(self, estado=None, moneda=None, busqueda=None, limite=200):
        """Los tres paneles: movimiento bancario, candidatos contables y decisión."""
        self.exigir_corrida()
        por_id = {m.id: m for m in self.movimientos}
        filas = []

        for c in self.resultado.coincidencias:
            if moneda and c.moneda != moneda:
                continue
            if estado and c.tipo != estado:
                continue
            filas.append({
                "clase": "coincidencia",
                "match_id": c.match_id,
                "tipo": c.tipo,
                "estado_revision": c.estado_revision,
                "requiere_revision": c.requiere_revision,
                "moneda": c.moneda,
                "regla": c.regla,
                "version_regla": c.version_regla,
                "puntaje": str(c.puntaje),
                "componentes_puntaje": c.componentes_puntaje,
                "razon": c.razon,
                "diferencia": money_str(c.diferencia),
                "importe_banco": money_str(c.importe_banco),
                "importe_contable": money_str(c.importe_contable),
                "banco": [_panel_mov(por_id[i]) for i in c.ids_banco if i in por_id],
                "contables": [_panel_mov(por_id[i]) for i in c.ids_contables if i in por_id],
                "candidatos": c.candidatos,
                "huellas": c.huellas,
            })

        for mid, info in sorted(self.resultado.ambiguos.items()):
            m = por_id.get(mid)
            if m is None or (moneda and m.moneda != moneda) or (estado and estado != "ambiguo"):
                continue
            filas.append({
                "clase": "ambiguo", "match_id": None, "tipo": "ambiguo",
                "estado_revision": "pendiente_revision", "requiere_revision": True,
                "moneda": m.moneda, "regla": info.get("regla"), "version_regla": self.cfg.version_reglas,
                "puntaje": "0.0000", "componentes_puntaje": {"candidatos": ", ".join(info.get("candidatos", []))},
                "razon": info["motivo"], "diferencia": "0.00",
                "importe_banco": money_str(m.importe) if m.lado == "banco" else "0.00",
                "importe_contable": money_str(m.importe) if m.lado != "banco" else "0.00",
                "banco": [_panel_mov(m)] if m.lado == "banco" else [],
                "contables": [_panel_mov(m)] if m.lado != "banco" else [],
                "candidatos": [
                    _panel_mov(por_id[c]) for c in info.get("candidatos", []) if c in por_id
                ],
                "huellas": {m.origen: m.sha256_fuente},
            })

        for mid, motivo in sorted(self.resultado.pendientes.items()):
            m = por_id.get(mid)
            if m is None or (moneda and m.moneda != moneda) or (estado and estado != "pendiente"):
                continue
            filas.append({
                "clase": "pendiente", "match_id": None, "tipo": "pendiente",
                "estado_revision": "pendiente_revision", "requiere_revision": True,
                "moneda": m.moneda, "regla": "R7_sin_candidato",
                "version_regla": self.cfg.version_reglas, "puntaje": "0.0000",
                "componentes_puntaje": {}, "razon": motivo, "diferencia": money_str(m.importe),
                "importe_banco": money_str(m.importe) if m.lado == "banco" else "0.00",
                "importe_contable": money_str(m.importe) if m.lado != "banco" else "0.00",
                "banco": [_panel_mov(m)] if m.lado == "banco" else [],
                "contables": [_panel_mov(m)] if m.lado != "banco" else [],
                "candidatos": [], "huellas": {m.origen: m.sha256_fuente},
            })

        if busqueda:
            aguja = busqueda.strip().lower()
            filas = [f for f in filas if aguja in json.dumps(f, ensure_ascii=False).lower()]

        orden = {"ambiguo": 0, "pendiente": 1, "grupo_n_a_n": 2, "grupo_n_a_1": 3,
                 "grupo_1_a_n": 4, "sugerido_1_a_1": 5, "exacto_1_a_1": 6}
        filas.sort(key=lambda f: (orden.get(f["tipo"], 9), f.get("match_id") or "",
                                  (f["banco"] or f["contables"] or [{}])[0].get("id", "")))
        return {
            "total": len(filas),
            "mostradas": min(len(filas), limite),
            "filas": filas[:limite],
            "resumen": resumen_por_tipo(self.resultado),
            "analogia": (
                "Emparejar medias de un cesto: cada media se usa una sola vez y, si dos son "
                "idénticas, no se inventa el par — decide una persona."
            ),
        }

    def vista_facturas(self, estado=None):
        self.exigir_corrida()
        filas = [f.a_json() for f in self.facturas if not estado or f.estado_primario == estado]
        return {
            "total": len(filas),
            "aviso_dian": invmod.AVISO_DIAN,
            "resumen": _conteo([f.estado_primario for f in self.facturas]),
            "filas": filas,
        }

    def vista_pedidos(self):
        self.exigir_corrida()
        return {
            "total": len(self.sugerencias),
            "resumen": _conteo([s.estado for s in self.sugerencias]),
            "limites_simulador": repmod.LIMITES_SIMULADOR,
            "accion_maxima": repmod.ACCION_MAXIMA,
            "aviso": "Ninguna sugerencia crea una orden de compra. La decisión es de una persona.",
            "filas": [s.a_json() for s in self.sugerencias],
        }

    def vista_excepciones(self, estado=None, categoria=None, prioridad=None):
        self.exigir_corrida()
        hoy = date.today()
        filas = [
            e.a_json(hoy) for e in self.expedientes.values()
            if (not estado or e.estado == estado)
            and (not categoria or e.categoria == categoria)
            and (not prioridad or e.prioridad == prioridad)
        ]
        filas.sort(key=lambda f: (
            {"alta": 0, "media": 1, "baja": 2}.get(f["prioridad"], 3),
            f["vence_en"], f["expediente_id"],
        ))
        return {
            "total": len(filas),
            "resumen": _conteo([e.estado for e in self.expedientes.values()]),
            "por_categoria": _conteo([e.categoria for e in self.expedientes.values()]),
            "exposicion": excmod.exposicion(list(self.expedientes.values()), self.cfg),
            "flujo": list(excmod.ESTADOS),
            "filas": filas,
        }

    # ------------------------------------------------------------------
    # Trazabilidad: cifra → fuente → regla → decisión
    # ------------------------------------------------------------------

    def trazar(self, identificador):
        self.exigir_corrida()
        ident = (identificador or "").strip()
        if not ident:
            raise ErrorServicio("se requiere un identificador para trazar")

        # Se recorre el libro completo, la misma unidad que verifica la cadena:
        # ocultar los eventos de otra corrida haría desaparecer historia real de
        # una cifra. Cada evento conserva su `corrida_id` para situarlo.
        eventos = [
            e for e in self.almacen.eventos()
            if e["entidad_id"] == ident
            or ident in json.dumps(e["evidencia"], ensure_ascii=False)
        ]
        traza = {
            "identificador": ident,
            "corrida_id": self.corrida_id,
            "encontrado": False,
            "cadena": [],
            "eventos": eventos,
            "verificacion_cadena": self.almacen.verificar_cadena(self.corrida_id),
        }

        por_id = {m.id: m for m in self.movimientos}
        if ident in por_id:
            m = por_id[ident]
            traza["encontrado"] = True
            estado = self.resultado.clasificacion.get(ident)
            coincidencia = next(
                (c for c in self.resultado.coincidencias
                 if ident in c.ids_banco or ident in c.ids_contables), None
            )
            traza["cadena"] = [
                {"paso": "1. Cifra", "detalle": f"{money_str(m.importe)} {m.moneda}",
                 "valor": money_str(m.importe)},
                {"paso": "2. Fuente", "detalle": f"{m.origen}.csv, fila id={m.id}",
                 "valor": m.sha256_fuente, "nota": "huella SHA-256 del archivo de origen"},
                {"paso": "3. Registro", "detalle":
                    f"cuenta {m.cuenta}, fecha {m.fecha.isoformat()}, referencia {m.referencia!r}, "
                    f"lote {m.lote}", "valor": m.id},
                {"paso": "4. Regla", "detalle":
                    (f"{coincidencia.regla} → {coincidencia.tipo}" if coincidencia
                     else f"estado {estado}"),
                 "valor": self.cfg.version_reglas},
                {"paso": "5. Decisión", "detalle": (
                    f"{coincidencia.estado_revision}"
                    + (f" por {_ultimo_revisor(eventos)}" if _ultimo_revisor(eventos) else "")
                    if coincidencia else
                    f"sin decisión humana todavía; estado determinista {estado}"),
                 "valor": coincidencia.match_id if coincidencia else estado},
            ]
            traza["movimiento"] = _panel_mov(m)
            if coincidencia:
                traza["coincidencia"] = coincidencia.a_json()
            return traza

        coincidencia = next((c for c in self.resultado.coincidencias if c.match_id == ident), None)
        if coincidencia:
            traza["encontrado"] = True
            traza["coincidencia"] = coincidencia.a_json()
            traza["cadena"] = [
                {"paso": "1. Cifra", "detalle":
                    f"{money_str(coincidencia.importe_banco)} {coincidencia.moneda} "
                    f"(diferencia {money_str(coincidencia.diferencia)})",
                 "valor": money_str(coincidencia.importe_banco)},
                {"paso": "2. Fuente", "detalle": ", ".join(sorted(coincidencia.huellas)),
                 "valor": json.dumps(coincidencia.huellas, sort_keys=True)},
                {"paso": "3. Registro", "detalle":
                    f"banco {coincidencia.ids_banco} ↔ contabilidad {coincidencia.ids_contables}",
                 "valor": coincidencia.match_id},
                {"paso": "4. Regla", "detalle": f"{coincidencia.regla} → {coincidencia.tipo}",
                 "valor": coincidencia.version_regla},
                {"paso": "5. Decisión", "detalle": coincidencia.estado_revision,
                 "valor": _ultimo_revisor(eventos) or "sin revisión humana todavía"},
            ]
            return traza

        factura = next((f for f in self.facturas if f.invoice_id == ident), None)
        if factura:
            arit = factura.comparacion["aritmetica"]
            traza["encontrado"] = True
            traza["factura"] = factura.a_json()
            traza["cadena"] = [
                {"paso": "1. Cifra", "detalle":
                    f"total {arit['total_declarado']} {factura.comparacion.get('moneda')}",
                 "valor": arit["total_recalculado"]},
                {"paso": "2. Fuente", "detalle": "invoices.csv + purchase_orders.csv + receipts.csv + supports.csv",
                 "valor": json.dumps(factura.huellas, sort_keys=True)},
                {"paso": "3. Registro", "detalle":
                    f"factura {ident}, pedido {factura.comparacion.get('po_id')}, "
                    f"recepciones {factura.comparacion.get('recepciones')}", "valor": ident},
                {"paso": "4. Regla", "detalle":
                    f"R_comparacion_tres_vias → {factura.estado_primario}; {arit['formula']}",
                 "valor": factura.version_regla},
                {"paso": "5. Decisión", "detalle":
                    "requiere revisión humana" if factura.requiere_revision else "completo, sin excepción",
                 "valor": factura.estado_primario},
            ]
            return traza

        sugerencia = next((s for s in self.sugerencias if s.sku == ident), None)
        if sugerencia:
            traza["encontrado"] = True
            traza["sugerencia"] = sugerencia.a_json()
            traza["cadena"] = [
                {"paso": "1. Cifra", "detalle":
                    f"cantidad sugerida {sugerencia.detalle.get('cantidad_sugerida')}",
                 "valor": str(sugerencia.detalle.get("cantidad_sugerida"))},
                {"paso": "2. Fuente", "detalle": "inventory.csv + demand.csv + replenishment_policy.csv",
                 "valor": json.dumps(sugerencia.evidencia.get("huellas", {}), sort_keys=True)},
                {"paso": "3. Registro", "detalle": f"SKU {ident}", "valor": ident},
                {"paso": "4. Regla", "detalle": json.dumps(sugerencia.formula, ensure_ascii=False),
                 "valor": sugerencia.version_politica or "sin_politica"},
                {"paso": "5. Decisión", "detalle":
                    f"{sugerencia.estado}; acción máxima {sugerencia.accion_maxima}; no crea orden",
                 "valor": sugerencia.estado},
            ]
            return traza

        expediente = self.expedientes.get(ident)
        if expediente:
            traza["encontrado"] = True
            traza["expediente"] = expediente.a_json()
            traza["cadena"] = [
                {"paso": "1. Cifra", "detalle": f"{money_str(expediente.monto)} {expediente.moneda}",
                 "valor": money_str(expediente.monto)},
                {"paso": "2. Fuente", "detalle": json.dumps(expediente.registros, ensure_ascii=False),
                 "valor": self.corrida_id},
                {"paso": "3. Registro", "detalle": expediente.titulo, "valor": expediente.expediente_id},
                {"paso": "4. Regla", "detalle": expediente.regla, "valor": expediente.version_regla},
                {"paso": "5. Decisión", "detalle":
                    f"estado {expediente.estado}, responsable {expediente.responsable}",
                 "valor": expediente.resuelta_por or "sin resolver"},
            ]
            return traza

        return traza

    # ------------------------------------------------------------------
    # Decisiones humanas
    # ------------------------------------------------------------------

    def revisar_coincidencia(self, usuario, match_id, accion, motivo=None, evidencia=None):
        """Confirma o rechaza un grupo/sugerencia. Nadie aprueba lo que preparó."""
        self.exigir_corrida()
        if accion not in ("confirmar", "rechazar", "proponer"):
            raise ErrorServicio(f"acción no soportada para coincidencias: {accion!r}")
        rol = roles.exigir(self.cfg, usuario, accion)
        with self._candado:
            c = next((x for x in self.resultado.coincidencias if x.match_id == match_id), None)
            if c is None:
                raise ErrorServicio(f"no existe la coincidencia {match_id!r}")
            if not c.requiere_revision:
                raise ErrorServicio(
                    f"{match_id} es una coincidencia exacta 1:1 clasificada automáticamente; "
                    "no requiere ni admite una decisión de revisión."
                )
            if not (motivo or "").strip():
                raise ErrorServicio(f"la acción {accion!r} exige un motivo escrito")

            propuesto_por = _propuesto_por(self.almacen, self.corrida_id, match_id)
            if accion in ("confirmar", "rechazar"):
                roles.exigir_segregacion(usuario, propuesto_por, accion)

            anterior = c.estado_revision
            c.estado_revision = {
                "proponer": "propuesta_por_preparador",
                "confirmar": "confirmado_por_revisor",
                "rechazar": "rechazado_por_revisor",
            }[accion]

            self.almacen.ejecutar(
                "UPDATE coincidencias SET estado_revision=?, revisado_por=?, revisado_en=?, "
                "motivo_revision=?, datos_json=? WHERE corrida_id=? AND match_id=?",
                (c.estado_revision, usuario, audit.ahora_iso(), motivo,
                 json.dumps(c.a_json(), ensure_ascii=False), self.corrida_id, match_id),
            )
            evento = self.almacen.registrar_evento(
                corrida_id=self.corrida_id, tipo=f"coincidencia_{accion}", entidad="coincidencia",
                entidad_id=match_id, estado_anterior=anterior, estado_nuevo=c.estado_revision,
                usuario=usuario, rol=rol, regla=c.regla, version_regla=c.version_regla,
                motivo=motivo, evidencia={
                    "ids_banco": c.ids_banco, "ids_contables": c.ids_contables,
                    "importe": money_str(c.importe_banco), "moneda": c.moneda,
                    "evidencia_aportada": evidencia, "propuesto_por": propuesto_por,
                },
                huellas_fuente=c.huellas,
            )
            return {"coincidencia": c.a_json(), "evento": evento}

    def flujo_excepcion(self, usuario, expediente_id, accion, motivo=None, evidencia=None,
                        responsable=None, comentario=None):
        """Mueve un expediente por el flujo. `resolver`/`reabrir` exigen evidencia."""
        self.exigir_corrida()
        rol = roles.exigir(self.cfg, usuario, accion if accion != "comentar" else "comentar")
        roles.exigir_motivo_y_evidencia(accion, motivo, evidencia)
        with self._candado:
            e = self.expedientes.get(expediente_id)
            if e is None:
                raise ErrorServicio(f"no existe el expediente {expediente_id!r}")

            anterior = e.estado
            if accion == "asignar":
                if not responsable or responsable not in self.cfg.roles_por_usuario:
                    raise ErrorServicio("se requiere un responsable válido para asignar")
                e.responsable = responsable
                nuevo = e.estado
            elif accion == "comentar":
                if not (comentario or "").strip():
                    raise ErrorServicio("un comentario no puede estar vacío")
                nuevo = e.estado
            else:
                destino = excmod.ACCION_A_ESTADO.get(accion)
                if destino is None:
                    raise ErrorServicio(f"acción no soportada para expedientes: {accion!r}")
                if accion in ("confirmar", "resolver"):
                    roles.exigir_segregacion(usuario, e.propuesta_por, accion)
                nuevo = excmod.validar_transicion(e.estado, destino)
                e.estado = nuevo
                if accion == "proponer":
                    e.propuesta_por = usuario
                if accion == "resolver":
                    e.resuelta_por = usuario
                if accion == "reabrir":
                    # La reapertura conserva todo: sólo se limpia quién resolvió.
                    e.resuelta_por = None

            entrada = {
                "estado": nuevo, "accion": accion, "usuario": usuario, "rol": rol,
                "motivo": motivo, "comentario": comentario, "responsable": e.responsable,
                "evidencia": audit.sanitizar(evidencia or {}),
                "creado_en": audit.ahora_iso(),
            }
            e.historial.append(entrada)   # el historial nunca se trunca

            self.almacen.ejecutar(
                "UPDATE excepciones SET estado=?, responsable=?, datos_json=?, propuesta_por=?, "
                "resuelta_por=?, resuelta_en=? WHERE corrida_id=? AND expediente_id=?",
                (e.estado, e.responsable, json.dumps(e.a_json(), ensure_ascii=False),
                 e.propuesta_por, e.resuelta_por,
                 audit.ahora_iso() if e.estado == "resuelta" else None,
                 self.corrida_id, expediente_id),
            )
            evento = self.almacen.registrar_evento(
                corrida_id=self.corrida_id, tipo=f"expediente_{accion}", entidad="expediente",
                entidad_id=expediente_id, estado_anterior=anterior, estado_nuevo=nuevo,
                usuario=usuario, rol=rol, regla=e.regla, version_regla=e.version_regla,
                motivo=motivo or comentario,
                evidencia={"registros": e.registros, "evidencia_aportada": evidencia,
                           "comentario": comentario, "responsable": e.responsable},
                huellas_fuente=self.huellas(),
            )
            return {"expediente": e.a_json(), "evento": evento}

    def revisar_cierre(self, usuario, accion, motivo=None, evidencia=None):
        """`preparar`, `enviar_a_revision`, `cerrar` o `reabrir` el periodo."""
        self.exigir_corrida()
        mapa = {"preparar": "proponer", "enviar_a_revision": "proponer",
                "cerrar": "cerrar", "reabrir": "reabrir"}
        if accion not in mapa:
            raise ErrorServicio(f"acción de cierre no soportada: {accion!r}")
        rol = roles.exigir(self.cfg, usuario, mapa[accion])
        roles.exigir_motivo_y_evidencia(mapa[accion], motivo, evidencia)

        with self._candado:
            anterior = self.cierre["estado"]
            if accion in ("preparar", "enviar_a_revision"):
                self.cierre["preparado_por"] = usuario
                self.cierre["estado"] = "revision" if accion == "enviar_a_revision" else "preparacion"
                evaluacion = None
            elif accion == "cerrar":
                evaluacion = closing.evaluar_cierre(
                    self.resultado, list(self.expedientes.values()), self.cfg, self.movimientos,
                    preparado_por=self.cierre.get("preparado_por"), revisado_por=usuario,
                    motivo=motivo, evidencia=evidencia, estado_actual=anterior,
                )
                if not evaluacion["puede_cerrar"]:
                    self.almacen.registrar_evento(
                        corrida_id=self.corrida_id, tipo="cierre_bloqueado", entidad="cierre",
                        entidad_id=self._periodo_id(), estado_anterior=anterior,
                        estado_nuevo=anterior, usuario=usuario, rol=rol, regla="R_condiciones_cierre",
                        version_regla=self.cfg.version_reglas, motivo=motivo,
                        evidencia={"bloqueos": evaluacion["bloqueos"]}, huellas_fuente=self.huellas(),
                    )
                    return {"cerrado": False, "evaluacion": evaluacion,
                            "mensaje": "El cierre queda bloqueado y la razón queda registrada."}
                self.cierre["revisado_por"] = usuario
                self.cierre["estado"] = "cerrado"
            else:  # reabrir
                if anterior != "cerrado":
                    raise ErrorServicio("sólo se puede reabrir un periodo cerrado")
                self.cierre["estado"] = "reabierto"
                evaluacion = None

            self.cierre["motivo"] = motivo
            self.cierre["evidencia"] = audit.sanitizar(evidencia or {})
            self.cierre["historial"].append({   # el historial se conserva íntegro
                "estado": self.cierre["estado"], "accion": accion, "usuario": usuario,
                "rol": rol, "motivo": motivo, "evidencia": self.cierre["evidencia"],
                "creado_en": audit.ahora_iso(),
            })
            self.almacen.ejecutar(
                "INSERT OR REPLACE INTO cierres VALUES (?,?,?,?,?,?,?,?)",
                (self.corrida_id, self._periodo_id(), self.cierre["estado"],
                 self.cierre.get("preparado_por"), self.cierre.get("revisado_por"),
                 audit.ahora_iso(), motivo,
                 json.dumps(self.cierre["historial"], ensure_ascii=False)),
            )
            evento = self.almacen.registrar_evento(
                corrida_id=self.corrida_id, tipo=f"cierre_{accion}", entidad="cierre",
                entidad_id=self._periodo_id(), estado_anterior=anterior,
                estado_nuevo=self.cierre["estado"], usuario=usuario, rol=rol,
                regla="R_condiciones_cierre", version_regla=self.cfg.version_reglas,
                motivo=motivo, evidencia={"evidencia_aportada": evidencia},
                huellas_fuente=self.huellas(),
            )
            return {"cerrado": self.cierre["estado"] == "cerrado", "cierre": self.cierre,
                    "evaluacion": evaluacion, "evento": evento}

    # ------------------------------------------------------------------
    # Importación en vivo
    # ------------------------------------------------------------------

    def importar_en_vivo(self, usuario, ruta_banco=None, ruta_contable=None,
                         contenido_banco=None, contenido_contable=None, lote=None):
        """Añade un lote nuevo y reconcilia todo. No sobrescribe la corrida previa.

        Las fuentes originales no se tocan: el lote nuevo se marca con su propia
        etiqueta y cada fila conserva la huella del archivo del que salió.
        """
        self.exigir_corrida()
        rol = roles.exigir(self.cfg, usuario, "importar")
        lote = (lote or f"vivo-{datetime.now().strftime('%H%M%S')}").strip()
        if lote in self.lotes:
            raise ErrorServicio(f"el lote {lote!r} ya fue importado en esta corrida")

        with self._candado:
            fb = _fuente_desde(ruta_banco, contenido_banco, DIR_PRUEBA_VIVO / "live_bank.csv",
                               "bank", "live_bank")
            fl = _fuente_desde(ruta_contable, contenido_contable, DIR_PRUEBA_VIVO / "live_ledger.csv",
                               "ledger", "live_ledger")

            nuevos_b, inv_b = normalizar_movimientos(fb, "banco", lote=lote)
            nuevos_l, inv_l = normalizar_movimientos(fl, "contabilidad", lote=lote)

            existentes = {m.id for m in self.movimientos}
            repetidos = sorted({m.id for m in nuevos_b + nuevos_l} & existentes)
            if repetidos:
                raise ErrorServicio(
                    f"los identificadores {repetidos} ya existen en la corrida: una fila de origen "
                    "no se reutiliza ni se sobrescribe."
                )

            banco = [m for m in self.movimientos if m.lado == "banco"] + nuevos_b
            libro = [m for m in self.movimientos if m.lado == "contabilidad"] + nuevos_l
            invalidos = self.invalidos + inv_b + inv_l

            t0 = _reloj()
            resultado = conciliar(banco, libro, self.cfg, invalidos)
            ms = (_reloj() - t0) * 1000
            fallos = verificar_invariantes(resultado, banco, libro)
            if fallos:
                raise ErrorServicio("invariantes violadas tras la importación: " + "; ".join(fallos))

            antes = {c.match_id: (c.tipo, tuple(c.ids_banco), tuple(c.ids_contables))
                     for c in self.resultado.coincidencias}
            estados_previos = {c.match_id: c.estado_revision for c in self.resultado.coincidencias}

            self.movimientos = banco + libro
            self.invalidos = invalidos
            self.resultado = resultado
            self.lotes.append(lote)
            self.fuentes[f"{lote}_bank"] = fb
            self.fuentes[f"{lote}_ledger"] = fl

            # Se conservan las decisiones humanas ya tomadas sobre grupos idénticos.
            for c in resultado.coincidencias:
                clave = (c.tipo, tuple(c.ids_banco), tuple(c.ids_contables))
                previo = next((mid for mid, v in antes.items() if v == clave), None)
                if previo and estados_previos.get(previo) != "pendiente_revision":
                    c.estado_revision = estados_previos[previo]

            self.expedientes = {
                e.expediente_id: e for e in excmod.generar_expedientes(
                    resultado, self.facturas, self.cfg, self.movimientos
                )
            }
            self.metricas["ms_conciliacion"] = round(ms, 3)
            self.metricas["movimientos_procesados"] = len(self.movimientos)

            nuevos_ids = [m.id for m in nuevos_b + nuevos_l]
            self.almacen.ejecutar_muchos(
                "INSERT OR REPLACE INTO movimientos VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                [(self.corrida_id, m.id, m.lado, m.cuenta, m.fecha.isoformat(),
                  m.fecha_valor.isoformat(), money_str(m.importe), m.moneda, m.referencia,
                  m.descripcion, m.tipo, m.contraparte, m.origen, m.sha256_fuente, m.lote,
                  resultado.clasificacion.get(m.id, "pendiente"), None)
                 for m in nuevos_b + nuevos_l],
            )
            self.almacen.ejecutar_muchos(
                "INSERT OR REPLACE INTO fuentes VALUES (?,?,?,?,?,?)",
                [(self.corrida_id, f.nombre, f.ruta, f.sha256, f.bytes_totales, len(f.filas))
                 for f in (fb, fl)],
            )
            self.almacen.ejecutar_muchos(
                "INSERT OR REPLACE INTO coincidencias VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                [(self.corrida_id, c.match_id, c.tipo, c.regla, c.version_regla, c.moneda,
                  c.cuenta, json.dumps(c.a_json(), ensure_ascii=False), c.estado_revision,
                  None, None, None) for c in resultado.coincidencias],
            )

            nuevas = [
                c for c in resultado.coincidencias
                if any(i in nuevos_ids for i in c.ids_banco + c.ids_contables)
            ]
            evento = self.almacen.registrar_evento(
                corrida_id=self.corrida_id, tipo="importacion_en_vivo", entidad="lote",
                entidad_id=lote, estado_anterior=None, estado_nuevo="importado",
                usuario=usuario, rol=rol, regla="R_ingesta_validada",
                version_regla=self.cfg.version_reglas,
                motivo="Importación de un lote nuevo sin modificar las fuentes originales.",
                evidencia={
                    "lote": lote, "filas_banco": len(nuevos_b), "filas_contables": len(nuevos_l),
                    "ids": nuevos_ids, "coincidencias_nuevas": [c.match_id for c in nuevas],
                    "corrida_principal_intacta": True,
                },
                huellas_fuente={fb.nombre: fb.sha256, fl.nombre: fl.sha256},
            )
            for c in nuevas:
                if not c.requiere_revision:
                    self.almacen.registrar_evento(
                        corrida_id=self.corrida_id, tipo="clasificacion_automatica",
                        entidad="coincidencia", entidad_id=c.match_id, estado_anterior=None,
                        estado_nuevo=c.tipo, usuario="sistema", rol="motor_determinista",
                        regla=c.regla, version_regla=c.version_regla, motivo=c.razon,
                        evidencia={"ids_banco": c.ids_banco, "ids_contables": c.ids_contables,
                                   "importe": money_str(c.importe_banco), "moneda": c.moneda,
                                   "lote": lote},
                        huellas_fuente=c.huellas,
                    )
            return {
                "lote": lote,
                "filas_importadas": len(nuevos_b) + len(nuevos_l),
                "ids": nuevos_ids,
                "coincidencias_nuevas": [c.a_json() for c in nuevas],
                "resumen": resumen_por_tipo(resultado),
                "totales": resultado.totales,
                "fuentes_originales_intactas": True,
                "evento": evento,
            }

    # ------------------------------------------------------------------
    # Escenarios, IA, auditoría y adjuntos
    # ------------------------------------------------------------------

    def escenario_pedidos(self, usuario, demanda_pct=0, plazo_dias_extra=0):
        self.exigir_corrida()
        roles.exigir(self.cfg, usuario, "simular")
        try:
            comparacion = repmod.comparar_escenarios(
                self.fuentes, self.cfg,
                {"demanda_pct": demanda_pct, "plazo_dias_extra": plazo_dias_extra},
            )
        except ValueError as exc:
            raise ErrorServicio(str(exc)) from exc
        # Se comprueba, no se promete: la base sigue idéntica tras simular.
        base_actual = {s.sku: s.detalle.get("cantidad_sugerida") for s in self.sugerencias}
        recalculada = {s.sku: s.detalle.get("cantidad_sugerida")
                       for s in repmod.calcular_reposicion(self.fuentes, self.cfg)}
        comparacion["caso_base_sin_cambios"] = base_actual == recalculada
        comparacion["ordenes_creadas"] = 0
        return comparacion

    def explicar(self, usuario, entidad, entidad_id, texto_externo=None):
        self.exigir_corrida()
        roles.exigir(self.cfg, usuario, "explicar_ia")
        hecho = self._hecho_para(entidad, entidad_id)
        explicacion = self.ia.explicar(entidad, entidad_id, hecho, texto_externo=texto_externo)
        datos = explicacion.a_json()
        self.almacen.ejecutar(
            "INSERT INTO explicaciones_ia (corrida_id, entidad, entidad_id, modo, modelo, "
            "sha256_entrada, sha256_salida, autoridad, datos_json, creado_en) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (self.corrida_id, entidad, entidad_id, explicacion.modo, explicacion.modelo,
             explicacion.sha_entrada, explicacion.sha_salida, "ninguna",
             json.dumps(datos, ensure_ascii=False), audit.ahora_iso()),
        )
        self.almacen.registrar_evento(
            corrida_id=self.corrida_id, tipo="explicacion_ia", entidad=entidad,
            entidad_id=entidad_id, estado_anterior=None, estado_nuevo=None, usuario=usuario,
            rol=roles.rol_de(self.cfg, usuario), regla=hecho.get("regla"),
            version_regla=self.cfg.version_reglas,
            motivo="Explicación sin autoridad financiera.",
            evidencia={"modo": explicacion.modo, "modelo": explicacion.modelo,
                       "sha256_solicitud": explicacion.sha_entrada,
                       "sha256_respuesta": explicacion.sha_salida,
                       "infracciones_neutralizadas": explicacion.infracciones},
            huellas_fuente=self.huellas(),
        )
        # Se devuelve además el hecho determinista, para que la interfaz muestre
        # cifras del motor y nunca las del texto de la IA.
        datos["cifras_del_motor"] = hecho
        return datos

    def _hecho_para(self, entidad, entidad_id):
        if entidad == "coincidencia":
            c = next((x for x in self.resultado.coincidencias if x.match_id == entidad_id), None)
            if c is None:
                raise ErrorServicio(f"no existe la coincidencia {entidad_id!r}")
            datos = c.a_json()
            por_id = {m.id: m for m in self.movimientos}
            primero = por_id.get(c.ids_banco[0]) if c.ids_banco else None
            datos["referencia"] = primero.referencia if primero else ""
            return datos
        if entidad == "movimiento":
            m = next((x for x in self.movimientos if x.id == entidad_id), None)
            if m is None:
                raise ErrorServicio(f"no existe el movimiento {entidad_id!r}")
            estado = self.resultado.clasificacion.get(entidad_id)
            return {
                "id": entidad_id, "estado": estado, "importe": money_str(m.importe),
                "moneda": m.moneda, "referencia": m.referencia, "fecha": m.fecha.isoformat(),
                "motivo": self.resultado.pendientes.get(entidad_id)
                          or (self.resultado.ambiguos.get(entidad_id) or {}).get("motivo", ""),
                "regla": "R5_empate_equivalente" if estado == "ambiguo" else "R7_sin_candidato",
            }
        if entidad == "factura":
            f = next((x for x in self.facturas if x.invoice_id == entidad_id), None)
            if f is None:
                raise ErrorServicio(f"no existe la factura {entidad_id!r}")
            datos = f.a_json()
            datos["regla"] = "R_comparacion_tres_vias"
            return datos
        if entidad == "sugerencia":
            s = next((x for x in self.sugerencias if x.sku == entidad_id), None)
            if s is None:
                raise ErrorServicio(f"no existe la sugerencia para {entidad_id!r}")
            datos = s.a_json()
            datos["regla"] = "R_reposicion_politica_versionada"
            return datos
        if entidad == "expediente":
            e = self.expedientes.get(entidad_id)
            if e is None:
                raise ErrorServicio(f"no existe el expediente {entidad_id!r}")
            return e.a_json()
        if entidad == "cierre":
            datos = self.tablero()["cierre"]
            datos["regla"] = "R_condiciones_cierre"
            return datos
        raise ErrorServicio(f"entidad no explicable: {entidad!r}")

    def exportar_auditoria(self, usuario, formato="json"):
        """Exporta el **libro completo**, la misma unidad que se verifica.

        Una exportación recortada por corrida no podría re-verificarse fuera del
        sistema: le faltarían los eslabones que enlazan con la secuencia 1. Cada
        evento lleva su `corrida_id`, de modo que filtrar por corrida sigue
        siendo posible sobre el archivo exportado."""
        roles.exigir(self.cfg, usuario, "exportar")
        eventos = self.almacen.eventos()
        verificacion = self.almacen.verificar_cadena(self.corrida_id)
        if formato == "csv":
            return audit.exportar_csv(eventos), "text/csv; charset=utf-8", "auditoria_cuadre.csv"
        return (audit.exportar_json(eventos, verificacion),
                "application/json; charset=utf-8", "auditoria_cuadre.json")

    def verificar_auditoria(self, usuario="elena"):
        roles.exigir(self.cfg, usuario, "ver")
        verificacion = self.almacen.verificar_cadena(self.corrida_id)
        verificacion["manifiesto_fuentes"] = verificar_manifiesto(ARCHIVO_MANIFIESTO, DATOS)
        verificacion["fuentes_sin_alterar"] = all(
            r["estado"] == "coincide" for r in verificacion["manifiesto_fuentes"]
        )
        return verificacion

    def adjuntar(self, usuario, entidad_id, nombre_original, datos):
        """Guarda un adjunto fuera de `static`, con UUID y validación estricta."""
        self.exigir_corrida()
        roles.exigir(self.cfg, usuario, "adjuntar")
        nombre_seguro, extension = validar_nombre_adjunto(nombre_original)
        if len(datos) == 0:
            raise ErrorServicio("el adjunto está vacío")
        if len(datos) > MAX_BYTES_ADJUNTO:
            raise ErrorServicio(
                f"el adjunto pesa {len(datos)} bytes y el límite es {MAX_BYTES_ADJUNTO}"
            )
        validar_firma(extension, datos)
        if extension == ".txt":
            try:
                datos.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ErrorServicio("el adjunto .txt no es UTF-8 válido") from exc

        ADJUNTOS.mkdir(parents=True, exist_ok=True)
        existentes = list(ADJUNTOS.glob("*"))
        if len(existentes) >= MAX_ADJUNTOS:
            raise ErrorServicio(f"se alcanzó el máximo de {MAX_ADJUNTOS} adjuntos")

        adjunto_id = uuid.uuid4().hex
        guardado = f"{adjunto_id}{extension}"     # el nombre de origen no toca el disco
        destino = ADJUNTOS / guardado
        destino.write_bytes(datos)
        huella = sha256_bytes(datos)

        self.almacen.ejecutar(
            "INSERT INTO adjuntos VALUES (?,?,?,?,?,?,?,?,?,?)",
            (adjunto_id, self.corrida_id, entidad_id, nombre_seguro, guardado, extension,
             len(datos), huella, usuario, audit.ahora_iso()),
        )
        self.almacen.registrar_evento(
            corrida_id=self.corrida_id, tipo="adjunto_registrado", entidad="adjunto",
            entidad_id=adjunto_id, estado_anterior=None, estado_nuevo="almacenado",
            usuario=usuario, rol=roles.rol_de(self.cfg, usuario), regla="R_carga_segura",
            version_regla=self.cfg.version_reglas,
            motivo="Evidencia documental adjunta a un expediente.",
            evidencia={"entidad_id": entidad_id, "nombre_original": nombre_seguro,
                       "nombre_guardado": guardado, "bytes": len(datos), "sha256": huella,
                       "contenido_tratado_como": "dato no confiable"},
            huellas_fuente={},
        )
        return {
            "adjunto_id": adjunto_id, "nombre_original": nombre_seguro,
            "nombre_guardado": guardado, "bytes": len(datos), "sha256": huella,
            "fuera_de_static": True, "servido_por_la_aplicacion": False,
        }


# ---------------------------------------------------------------------------
# Utilidades de módulo
# ---------------------------------------------------------------------------


def validar_nombre_adjunto(nombre):
    """Rechaza rutas, doble extensión, nombre peligroso y tipo no permitido."""
    crudo = (nombre or "").strip()
    if not crudo:
        raise ErrorServicio("el adjunto no tiene nombre")
    if len(crudo) > 200:
        raise ErrorServicio("el nombre del adjunto es demasiado largo")
    if "/" in crudo or "\\" in crudo or "\x00" in crudo:
        raise ErrorServicio("el nombre del adjunto no puede contener rutas ni bytes nulos")
    if ".." in crudo:
        raise ErrorServicio("el nombre del adjunto no puede contener '..'")
    if crudo.startswith(".") or crudo.endswith("."):
        raise ErrorServicio("nombre de adjunto peligroso")
    partes = crudo.split(".")
    if len(partes) != 2:
        raise ErrorServicio(
            "el nombre debe tener exactamente una extensión: se rechaza la doble extensión"
        )
    extension = f".{partes[1].lower()}"
    if extension not in EXTENSIONES_PERMITIDAS:
        raise ErrorServicio(
            f"extensión {extension!r} no permitida; se aceptan {sorted(EXTENSIONES_PERMITIDAS)}"
        )
    if not all(c.isalnum() or c in "-_ ." for c in crudo):
        raise ErrorServicio("el nombre del adjunto contiene caracteres no permitidos")
    return crudo, extension


def validar_firma(extension, datos):
    firmas = FIRMAS.get(extension)
    if not firmas:
        return True
    if not any(datos.startswith(f) for f in firmas):
        raise ErrorServicio(
            f"el contenido no corresponde a un archivo {extension}: la firma binaria no coincide"
        )
    return True


def _fuente_desde(ruta, contenido, defecto, clave_mapeo, nombre):
    if contenido is not None:
        datos = contenido.encode("utf-8") if isinstance(contenido, str) else contenido
        temporal = Path(ADJUNTOS) / f"_import_{uuid.uuid4().hex}.csv"
        temporal.parent.mkdir(parents=True, exist_ok=True)
        temporal.write_bytes(datos)
        try:
            fuente = leer_csv(temporal, nombre=nombre,
                              columnas_esperadas=MAPEOS[clave_mapeo]["columnas"])
        finally:
            temporal.unlink(missing_ok=True)
        fuente.ruta = f"(carga en memoria: {nombre})"
        return fuente
    destino = ruta_de_importacion_autorizada(ruta) if ruta else defecto
    return leer_csv(destino, nombre=nombre, columnas_esperadas=MAPEOS[clave_mapeo]["columnas"])


def ruta_de_importacion_autorizada(ruta):
    """Confina una ruta de importación a las carpetas autorizadas.

    La ruta llega de un formulario: es entrada no confiable. Se resuelve por
    completo —así `..`, un enlace simbólico o una unidad distinta quedan al
    descubierto— y se exige que caiga dentro de `DIRECTORIOS_IMPORTACION` y que
    sea un `.csv` real. Cualquier otra cosa se rechaza con su motivo; jamás se
    lee «por si acaso».
    """
    crudo = str(ruta).strip()
    if not crudo:
        raise ErrorServicio("la ruta de importación está vacía")
    if "\x00" in crudo:
        raise ErrorServicio("la ruta de importación contiene bytes nulos")
    try:
        destino = Path(crudo).expanduser().resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise ErrorServicio(f"ruta de importación inválida: {crudo!r}") from exc

    autorizadas = []
    for base in DIRECTORIOS_IMPORTACION:
        raiz = Path(base).resolve(strict=False)
        autorizadas.append(raiz)
        if destino == raiz or raiz in destino.parents:
            if destino.suffix.lower() != ".csv":
                raise ErrorServicio(
                    f"sólo se importan archivos .csv; llegó {destino.name!r}")
            if not destino.is_file():
                raise ErrorServicio(f"el archivo de importación no existe: {destino.name!r}")
            return destino

    permitidas = ", ".join(str(p.relative_to(RAIZ)) for p in autorizadas)
    raise ErrorServicio(
        "ruta de importación fuera de las carpetas autorizadas. Se aceptan rutas "
        f"dentro de: {permitidas}. Para cualquier otro archivo, cárguelo por "
        "contenido en lugar de por ruta."
    )


def _panel_mov(m):
    return {
        "id": m.id, "lado": m.lado, "cuenta": m.cuenta, "fecha": m.fecha.isoformat(),
        "fecha_valor": m.fecha_valor.isoformat(), "importe": money_str(m.importe),
        "moneda": m.moneda, "referencia": m.referencia, "descripcion": m.descripcion,
        "tipo": m.tipo, "contraparte": m.contraparte, "origen": m.origen,
        "huella_fuente": m.sha256_fuente, "lote": m.lote,
    }


def _propuesto_por(almacen, corrida_id, match_id):
    for e in reversed(almacen.eventos(corrida_id)):
        if e["entidad_id"] == match_id and e["tipo"] == "coincidencia_proponer":
            return e["usuario"]
    return None


def _ultimo_revisor(eventos):
    for e in reversed(eventos):
        if e["usuario"] and e["usuario"] != "sistema":
            return f"{e['usuario']} ({e['rol']}) el {e['creado_en']}"
    return None


def _conteo(valores):
    salida = {}
    for v in valores:
        salida[v] = salida.get(v, 0) + 1
    return dict(sorted(salida.items()))


def _reloj():
    import time
    return time.perf_counter()
