"""Descuadres y expedientes de excepción.

Un descuadre no es sólo «los totales no dan». También lo es una fila sin pareja,
una ambigüedad, un duplicado, una fila inválida y una factura cuya aritmética no
cierra. Cada uno abre un expediente con responsable, prioridad, vencimiento,
antigüedad, monto, materialidad, regla, registros, evidencia e historial.

Flujo: `abierta → investigando → soportada | correccion_solicitada → resuelta`.
Una reapertura vuelve a `abierta` y **conserva todos los eventos**.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from ..money import ZERO, money_str, suma

ESTADOS = ("abierta", "investigando", "soportada", "correccion_solicitada", "resuelta")

TRANSICIONES = {
    "abierta": {"investigando", "soportada", "correccion_solicitada", "resuelta"},
    "investigando": {"soportada", "correccion_solicitada", "resuelta", "abierta"},
    "soportada": {"resuelta", "correccion_solicitada", "abierta"},
    "correccion_solicitada": {"soportada", "resuelta", "abierta"},
    "resuelta": {"abierta"},  # reapertura
}

ACCION_A_ESTADO = {
    "investigar": "investigando",
    "proponer": "soportada",
    "confirmar": "soportada",
    "solicitar_correccion": "correccion_solicitada",
    "rechazar": "correccion_solicitada",
    "resolver": "resuelta",
    "reabrir": "abierta",
}

# Categorías que bloquean el cierre mientras estén abiertas.
CATEGORIAS_CRITICAS = frozenset({
    "diferencia_totales", "movimiento_sin_pareja", "ambiguedad",
    "fila_invalida", "factura_aritmetica", "factura_duplicada",
})

DIAS_VENCIMIENTO = {"alta": 2, "media": 5, "baja": 10}


class TransicionInvalida(ValueError):
    """El flujo no permite ese salto de estado."""


@dataclass
class Expediente:
    expediente_id: str
    categoria: str
    titulo: str
    prioridad: str
    estado: str
    responsable: str
    abierta_en: str
    vence_en: str
    monto: Decimal
    moneda: str
    material: bool
    regla: str
    version_regla: str
    registros: list
    evidencia: dict
    proxima_accion: str
    critica: bool
    historial: list = field(default_factory=list)
    propuesta_por: str = None
    resuelta_por: str = None

    def antiguedad_dias(self, hoy=None):
        hoy = hoy or date.today()
        return max(0, (hoy - datetime.strptime(self.abierta_en, "%Y-%m-%d").date()).days)

    def a_json(self, hoy=None):
        return {
            "expediente_id": self.expediente_id,
            "categoria": self.categoria,
            "titulo": self.titulo,
            "prioridad": self.prioridad,
            "estado": self.estado,
            "responsable": self.responsable,
            "abierta_en": self.abierta_en,
            "vence_en": self.vence_en,
            "antiguedad_dias": self.antiguedad_dias(hoy),
            "vencida": self.vence_en < (hoy or date.today()).isoformat() and self.estado != "resuelta",
            "monto": money_str(self.monto),
            "moneda": self.moneda,
            "material": self.material,
            "regla": self.regla,
            "version_regla": self.version_regla,
            "registros": self.registros,
            "evidencia": self.evidencia,
            "proxima_accion": self.proxima_accion,
            "critica": self.critica,
            "historial": self.historial,
            "propuesta_por": self.propuesta_por,
            "resuelta_por": self.resuelta_por,
            "transiciones_permitidas": sorted(TRANSICIONES.get(self.estado, set())),
        }


def validar_transicion(actual, nuevo):
    if nuevo not in TRANSICIONES.get(actual, set()):
        raise TransicionInvalida(
            f"no se permite pasar de {actual!r} a {nuevo!r}. "
            f"Desde {actual!r} sólo se puede ir a {sorted(TRANSICIONES.get(actual, set()))}."
        )
    return nuevo


def _vencimiento(abierta, prioridad):
    base = datetime.strptime(abierta, "%Y-%m-%d").date()
    return (base + timedelta(days=DIAS_VENCIMIENTO.get(prioridad, 5))).isoformat()


def _nuevo(idx, categoria, titulo, prioridad, monto, moneda, cfg, regla, registros,
           evidencia, proxima_accion, abierta_en, responsable="ana"):
    material = cfg.es_material(monto, moneda) if moneda else False
    prioridad = "alta" if material and prioridad != "alta" else prioridad
    return Expediente(
        expediente_id=f"EXC-{idx:03d}",
        categoria=categoria,
        titulo=titulo,
        prioridad=prioridad,
        estado="abierta",
        responsable=responsable,
        abierta_en=abierta_en,
        vence_en=_vencimiento(abierta_en, prioridad),
        monto=Decimal(monto),
        moneda=moneda,
        material=material,
        regla=regla,
        version_regla=cfg.version_reglas,
        registros=registros,
        evidencia=evidencia,
        proxima_accion=proxima_accion,
        critica=categoria in CATEGORIAS_CRITICAS,
        historial=[{
            "estado": "abierta",
            "usuario": "sistema",
            "rol": "motor_determinista",
            "motivo": "Detección automática por regla determinista.",
            "creado_en": abierta_en,
        }],
    )


def generar_expedientes(resultado, facturas, cfg, movimientos, hoy=None):
    """Deriva los expedientes del resultado determinista. Sin juicio propio."""
    hoy = (hoy or date.today()).isoformat()
    por_id = {m.id: m for m in movimientos}
    expedientes = []
    idx = 1

    # 1. Diferencia de totales por moneda
    for moneda, t in sorted(resultado.totales.items()):
        dif = Decimal(t["diferencia"])
        if dif != ZERO:
            expedientes.append(_nuevo(
                idx, "diferencia_totales",
                f"Diferencia de totales en {moneda}: {t['diferencia']}",
                "alta", dif, moneda, cfg, "R_totales_por_moneda",
                [{"tipo": "moneda", "id": moneda}],
                {"banco": t["banco"], "contable": t["contable"], "diferencia": t["diferencia"]},
                "Identificar el movimiento faltante o sobrante antes de cualquier cierre.",
                hoy,
            ))
            idx += 1

    # 2. Movimientos sin pareja
    for mid, motivo in sorted(resultado.pendientes.items()):
        m = por_id.get(mid)
        if m is None:
            continue
        expedientes.append(_nuevo(
            idx, "movimiento_sin_pareja",
            f"{'Movimiento bancario' if m.lado == 'banco' else 'Registro contable'} {mid} sin pareja",
            "media", m.importe, m.moneda, cfg, "R7_sin_candidato",
            [{"tipo": m.lado, "id": mid, "importe": money_str(m.importe), "moneda": m.moneda}],
            {
                "motivo": motivo, "referencia": m.referencia, "fecha": m.fecha.isoformat(),
                "descripcion": m.descripcion, "contraparte": m.contraparte,
                "huella_fuente": m.sha256_fuente,
            },
            "Buscar el soporte del movimiento o registrar el asiento faltante.",
            hoy,
        ))
        idx += 1

    # 3. Ambigüedades
    vistos = set()
    for mid, info in sorted(resultado.ambiguos.items()):
        clave = tuple(sorted([mid] + list(info.get("candidatos", []))))
        if clave in vistos:
            continue
        vistos.add(clave)
        m = por_id.get(mid)
        expedientes.append(_nuevo(
            idx, "ambiguedad",
            f"Empate equivalente sin selección automática ({mid})",
            "alta", m.importe if m else ZERO, info.get("moneda", ""), cfg,
            info.get("regla", "R5_empate_equivalente"),
            [{"tipo": "movimiento", "id": x} for x in clave],
            {"motivo": info["motivo"], "candidatos": info.get("candidatos", []),
             "importe": info.get("importe")},
            "Una persona debe elegir la combinación correcta con evidencia documental.",
            hoy,
        ))
        idx += 1

    # 4. Filas inválidas
    for fila in resultado.invalidos:
        expedientes.append(_nuevo(
            idx, "fila_invalida", f"Fila inválida en origen: {fila.id}",
            "alta", ZERO, "", cfg, "R_validacion_ingesta",
            [{"tipo": fila.lado, "id": fila.id}],
            {"motivo": fila.motivo, "origen": fila.origen},
            "Corregir la fuente en origen; el sistema no modifica el archivo original.",
            hoy,
        ))
        idx += 1

    # 5. Facturas que exigen persona
    for f in facturas:
        if not f.requiere_revision:
            continue
        alerta = f.alertas[0] if f.alertas else None
        categoria = {
            "duplicado": "factura_duplicada",
            "aritmetica_inconsistente": "factura_aritmetica",
        }.get(f.estado_primario, "factura_inconsistente")
        total = Decimal(f.comparacion["aritmetica"]["total_declarado"])
        expedientes.append(_nuevo(
            idx, categoria,
            f"Factura {f.invoice_id}: {f.estado_primario}",
            "alta" if any(a.severidad == "critica" for a in f.alertas) else "media",
            total, f.comparacion.get("moneda", ""), cfg,
            "R_comparacion_tres_vias",
            [{"tipo": "factura", "id": f.invoice_id},
             {"tipo": "pedido", "id": f.comparacion.get("po_id")}],
            {
                "estado_primario": f.estado_primario,
                "alertas": [a.a_json() for a in f.alertas],
                "comparacion": f.comparacion,
                "dian": f.dian,
                "mensaje_principal": alerta.mensaje if alerta else "",
            },
            "Confrontar con el proveedor y decidir con evidencia antes de pagar.",
            hoy,
        ))
        idx += 1

    return expedientes


def abiertas_criticas(expedientes):
    return [e for e in expedientes if e.critica and e.estado != "resuelta"]


def exposicion(expedientes, cfg):
    """Exposición por moneda y prioridad, sólo con expedientes no resueltos."""
    por_moneda = {}
    for e in expedientes:
        if e.estado == "resuelta" or not e.moneda:
            continue
        casilla = por_moneda.setdefault(e.moneda, {
            "monto_absoluto": ZERO, "cantidad": 0, "materiales": 0, "criticas": 0
        })
        casilla["monto_absoluto"] += abs(e.monto)
        casilla["cantidad"] += 1
        casilla["materiales"] += 1 if e.material else 0
        casilla["criticas"] += 1 if e.critica else 0
    return {
        m: {
            "monto_absoluto": money_str(v["monto_absoluto"]),
            "cantidad": v["cantidad"],
            "materiales": v["materiales"],
            "criticas": v["criticas"],
            "umbral_materialidad": money_str(cfg.materialidad.get(m, ZERO)),
        }
        for m, v in sorted(por_moneda.items())
    }
