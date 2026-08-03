"""Sugerencia de pedidos a proveedores. Nunca emite una orden.

Fórmulas del contrato, todas con `Decimal`:

    tránsito       = cantidades de pedidos abiertos/parciales − recepciones
    posición       = existencia + tránsito
    demanda_diaria = demanda de la ventana ÷ días de la ventana
    punto_reorden  = demanda_diaria × plazo + seguridad
    objetivo       = demanda_diaria × (plazo + periodo_revisión) + seguridad
    cantidad_base  = max(0, objetivo − posición)

Si `cantidad_base > 0` se aplica el mínimo y se redondea hacia arriba al
múltiplo. Sin política explícita se devuelve `sin_politica`: la política jamás
se infiere. La acción máxima que habilita el sistema es
«preparar solicitud de cotización», y siempre la ejecuta una persona.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP

from ..money import ZERO, cuantizar, money_str, to_decimal

ESTADOS_PO_EN_TRANSITO = ("abierto", "parcial")
ACCION_MAXIMA = "preparar_solicitud_de_cotizacion"

LIMITES_SIMULADOR = {
    "demanda_pct_min": -20,
    "demanda_pct_max": 50,
    "plazo_dias_extra_min": 0,
    "plazo_dias_extra_max": 15,
}


@dataclass
class Sugerencia:
    sku: str
    estado: str
    detalle: dict
    formula: dict
    evidencia: dict
    requiere_revision: bool
    version_politica: str = None
    accion_maxima: str = ACCION_MAXIMA

    def a_json(self):
        return {
            "sku": self.sku,
            "estado": self.estado,
            "detalle": self.detalle,
            "formula": self.formula,
            "evidencia": self.evidencia,
            "requiere_revision": self.requiere_revision,
            "version_politica": self.version_politica,
            "accion_maxima": self.accion_maxima,
            "crea_orden": False,
        }


def _entero(texto, campo, defecto=None):
    """Valor entero estricto (unidades, días, múltiplos).

    Existencias, demanda y parámetros de política son enteros por contrato.
    Truncar `1.5` a `1` habría inventado una cifra que nadie escribió y que
    alimentaría un cálculo de reposición sin dejar rastro. Se rechaza en su
    lugar. `10.00` sigue siendo válido: su valor es entero.
    """
    crudo = (texto or "").strip()
    if crudo == "":
        if defecto is not None:
            return defecto
        raise ValueError(f"{campo}: valor ausente")
    try:
        valor = Decimal(crudo)
    except InvalidOperation as exc:
        raise ValueError(f"{campo}: valor no numérico ({crudo!r})") from exc
    if valor != valor.to_integral_value():
        raise ValueError(
            f"{campo}: el contrato exige unidades enteras y llegó {crudo!r}. "
            "No se redondea ni se trunca: la fila se rechaza para revisión humana."
        )
    return int(valor)


def _redondear_multiplo(cantidad, multiplo):
    if multiplo <= 0:
        return cantidad
    return int((Decimal(cantidad) / Decimal(multiplo)).to_integral_value(rounding=ROUND_CEILING) * multiplo)


def calcular_transito(fuentes):
    """tránsito por SKU = pedidos abiertos/parciales − recepciones de esos pedidos."""
    recibido_por_po = {}
    for r in fuentes["receipts"].filas:
        recibido_por_po[r["po_id"]] = recibido_por_po.get(r["po_id"], 0) + _entero(r.get("quantity"), "quantity")

    transito = {}
    desglose = {}
    for po in sorted(fuentes["purchase_orders"].filas, key=lambda r: r["po_id"]):
        estado = (po.get("status") or "").strip().lower()
        if estado not in ESTADOS_PO_EN_TRANSITO:
            continue  # `recibido` ya está en existencia; `cancelado` no llegará nunca
        sku = (po.get("sku") or "").strip()
        pedido = _entero(po.get("quantity"), "quantity")
        recibido = recibido_por_po.get(po["po_id"], 0)
        pendiente = max(0, pedido - recibido)
        transito[sku] = transito.get(sku, 0) + pendiente
        desglose.setdefault(sku, []).append({
            "po_id": po["po_id"],
            "estado": estado,
            "pedido": pedido,
            "recibido": recibido,
            "en_transito": pendiente,
        })
    return transito, desglose


def _demanda_por_sku(fuentes):
    total, dias, rango = {}, {}, {}
    for d in fuentes["demand"].filas:
        sku = (d.get("sku") or "").strip()
        total[sku] = total.get(sku, 0) + _entero(d.get("quantity"), "quantity")
        dias[sku] = dias.get(sku, 0) + 1
        fecha = (d.get("date") or "").strip()
        lo, hi = rango.get(sku, (fecha, fecha))
        rango[sku] = (min(lo, fecha), max(hi, fecha))
    return total, dias, rango


def calcular_reposicion(fuentes, cfg, escenario=None):
    """Calcula la sugerencia por SKU. `escenario` no persiste ni altera la base."""
    escenario = escenario or {}
    pct_demanda = Decimal(str(escenario.get("demanda_pct", 0)))
    # Los días son enteros: `int(1.5)` habría simulado 1 día sin decirlo.
    dias_extra = _entero(str(escenario.get("plazo_dias_extra", 0)),
                         "plazo_dias_extra", defecto=0)
    _validar_escenario(pct_demanda, dias_extra)

    politicas = {p["sku"]: p for p in fuentes["replenishment_policy"].filas}
    transito, desglose_transito = calcular_transito(fuentes)
    total_dem, dias_dem, rango_dem = _demanda_por_sku(fuentes)

    huellas = {k: v.sha256 for k, v in fuentes.items()
               if k in ("inventory", "demand", "replenishment_policy", "purchase_orders", "receipts")}

    sugerencias = []
    for inv in sorted(fuentes["inventory"].filas, key=lambda r: r["sku"]):
        sku = inv["sku"]
        existencia = _entero(inv.get("on_hand"), "on_hand")
        en_transito = transito.get(sku, 0)
        posicion = existencia + en_transito
        pol = politicas.get(sku)

        base_evidencia = {
            "existencia": existencia,
            "en_transito": en_transito,
            "detalle_transito": desglose_transito.get(sku, []),
            "posicion_inventario": posicion,
            "huellas": huellas,
            "ventana_demanda": {
                "dias_con_datos": dias_dem.get(sku, 0),
                "demanda_total": total_dem.get(sku, 0),
                "desde": rango_dem.get(sku, (None, None))[0],
                "hasta": rango_dem.get(sku, (None, None))[1],
            },
        }

        if pol is None:
            sugerencias.append(Sugerencia(
                sku=sku,
                estado="sin_politica",
                detalle={
                    "cantidad_sugerida": None,
                    "posicion_inventario": posicion,
                    "existencia": existencia,
                    "en_transito": en_transito,
                    "moneda": (inv.get("currency") or "").strip().upper(),
                },
                formula={"motivo": "No existe política de reposición versionada para este SKU."},
                evidencia=base_evidencia | {
                    "negativa_segura": (
                        "El sistema no infiere plazo, seguridad, mínimo ni múltiplo. Sin política "
                        "explícita no se sugiere ninguna cantidad."
                    )
                },
                requiere_revision=True,
                version_politica=None,
            ))
            continue

        ventana = _entero(pol.get("demand_window_days"), "demand_window_days")
        plazo = _entero(pol.get("lead_time_days"), "lead_time_days") + dias_extra
        revision = _entero(pol.get("review_period_days"), "review_period_days")
        seguridad = _entero(pol.get("safety_stock"), "safety_stock")
        minimo = _entero(pol.get("min_order_qty"), "min_order_qty")
        multiplo = _entero(pol.get("order_multiple"), "order_multiple")
        precio = to_decimal(pol.get("unit_price"), "unit_price")
        moneda = (pol.get("currency") or "").strip().upper()

        dias_ventana = min(ventana, dias_dem.get(sku, 0)) or ventana
        demanda_total = Decimal(total_dem.get(sku, 0)) * (Decimal(1) + pct_demanda / Decimal(100))
        demanda_diaria = (demanda_total / Decimal(dias_ventana))

        punto_reorden = demanda_diaria * Decimal(plazo) + Decimal(seguridad)
        objetivo = demanda_diaria * Decimal(plazo + revision) + Decimal(seguridad)
        base = objetivo - Decimal(posicion)
        cantidad_base = base if base > 0 else ZERO

        if cantidad_base > 0:
            con_minimo = max(cantidad_base, Decimal(minimo))
            cantidad = _redondear_multiplo(
                con_minimo.to_integral_value(rounding=ROUND_CEILING), multiplo
            )
            estado = "sugerir"
        else:
            cantidad = 0
            estado = "sin_necesidad"

        costo = cuantizar(Decimal(cantidad) * precio)
        agotamiento = (
            int((Decimal(posicion) / demanda_diaria).to_integral_value(rounding=ROUND_HALF_UP))
            if demanda_diaria > 0 else None
        )

        sugerencias.append(Sugerencia(
            sku=sku,
            estado=estado,
            detalle={
                "existencia": existencia,
                "en_transito": en_transito,
                "posicion_inventario": posicion,
                "demanda_diaria": _num(demanda_diaria),
                "plazo_dias": plazo,
                "periodo_revision_dias": revision,
                "inventario_seguridad": seguridad,
                "punto_reorden": _num(punto_reorden),
                "inventario_objetivo": _num(objetivo),
                "dias_agotamiento_estimado": agotamiento,
                "cantidad_base": _num(cantidad_base),
                "minimo": minimo,
                "multiplo": multiplo,
                "cantidad_sugerida": cantidad,
                "precio_unitario": money_str(precio),
                "costo_estimado": money_str(costo),
                "moneda": moneda,
                "proveedor": (pol.get("preferred_vendor_id") or "").strip(),
            },
            formula={
                "transito": "pedidos abiertos/parciales − recepciones",
                "posicion": f"{existencia} + {en_transito} = {posicion}",
                "demanda_diaria": f"{_num(demanda_total)} ÷ {dias_ventana} = {_num(demanda_diaria)}",
                "punto_reorden": f"{_num(demanda_diaria)} × {plazo} + {seguridad} = {_num(punto_reorden)}",
                "objetivo": f"{_num(demanda_diaria)} × ({plazo} + {revision}) + {seguridad} = {_num(objetivo)}",
                "cantidad_base": f"max(0, {_num(objetivo)} − {posicion}) = {_num(cantidad_base)}",
                "cantidad_final": (
                    f"redondear_arriba(max({_num(cantidad_base)}, mínimo {minimo}), múltiplo {multiplo}) = {cantidad}"
                    if cantidad_base > 0 else "cantidad_base = 0 → no se sugiere"
                ),
                "costo": f"{cantidad} × {money_str(precio)} = {money_str(costo)} {moneda}",
            },
            evidencia=base_evidencia | {
                "politica": {
                    "version": pol.get("policy_version"),
                    "vigencia": pol.get("effective_date"),
                    "ventana_demanda_dias": ventana,
                    "plazo_base_dias": _entero(pol.get("lead_time_days"), "lead_time_days"),
                    "plazo_aplicado_dias": plazo,
                },
                "escenario": {"demanda_pct": str(pct_demanda), "plazo_dias_extra": dias_extra},
            },
            requiere_revision=True,
            version_politica=pol.get("policy_version"),
        ))
    return sugerencias


def _validar_escenario(pct, dias_extra):
    lim = LIMITES_SIMULADOR
    if not (Decimal(lim["demanda_pct_min"]) <= pct <= Decimal(lim["demanda_pct_max"])):
        raise ValueError(
            f"demanda_pct fuera del rango permitido "
            f"[{lim['demanda_pct_min']}, {lim['demanda_pct_max']}]"
        )
    if not (lim["plazo_dias_extra_min"] <= dias_extra <= lim["plazo_dias_extra_max"]):
        raise ValueError(
            f"plazo_dias_extra fuera del rango permitido "
            f"[{lim['plazo_dias_extra_min']}, {lim['plazo_dias_extra_max']}]"
        )


def _num(valor):
    """Texto estable para un Decimal no monetario (demanda, puntos de pedido).

    Los enteros se muestran sin decimales y **sin notación exponencial**:
    `Decimal("90.0000").normalize()` devuelve `9E+1`, que no sirve ni para la
    interfaz ni para comparar contra el oráculo.
    """
    d = Decimal(valor).quantize(Decimal("0.0001"))
    if d == d.to_integral_value():
        return str(d.quantize(Decimal(1)))
    return str(d.normalize())


def comparar_escenarios(fuentes, cfg, escenario):
    """Compara base vs. simulado y demuestra que la base no cambia."""
    base = {s.sku: s for s in calcular_reposicion(fuentes, cfg)}
    simulado = {s.sku: s for s in calcular_reposicion(fuentes, cfg, escenario)}
    base_2 = {s.sku: s for s in calcular_reposicion(fuentes, cfg)}

    filas = []
    for sku in sorted(base):
        b, s = base[sku], simulado[sku]
        filas.append({
            "sku": sku,
            "base": {"estado": b.estado, "cantidad": b.detalle.get("cantidad_sugerida"),
                     "costo": b.detalle.get("costo_estimado")},
            "simulado": {"estado": s.estado, "cantidad": s.detalle.get("cantidad_sugerida"),
                         "costo": s.detalle.get("costo_estimado")},
            "cambia": b.detalle.get("cantidad_sugerida") != s.detalle.get("cantidad_sugerida"),
        })
    base_intacta = all(
        base[k].detalle.get("cantidad_sugerida") == base_2[k].detalle.get("cantidad_sugerida")
        and base[k].estado == base_2[k].estado
        for k in base
    )
    return {
        "escenario": escenario,
        "limites": LIMITES_SIMULADOR,
        "filas": filas,
        "base_intacta_tras_simular": base_intacta,
        "persistido": False,
        "ordenes_creadas": 0,
        "aviso": "El simulador no persiste el escenario ni crea órdenes de compra.",
    }
