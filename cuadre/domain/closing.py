"""Centro de cierre: el tablero que decide si el periodo puede cerrarse.

La igualdad de totales **no** autoriza el cierre. Es como contar el mismo número
de pasajeros al inicio y al final del vuelo: falta comprobar que cada persona
sea la correcta. Por eso las condiciones son acumulativas y todas obligatorias:

1. todas las filas clasificadas;
2. diferencia por moneda igual a cero;
3. sin excepciones críticas abiertas;
4. revisor distinto del preparador;
5. motivo y evidencia registrados.

Estados: `preparacion → revision → cerrado`, y `reabierto` conserva el historial.
"""

from __future__ import annotations

from decimal import Decimal

from ..money import ZERO, money_str, suma
from .exceptions import abiertas_criticas, exposicion

ESTADOS_CIERRE = ("preparacion", "revision", "cerrado", "reabierto")


def saldos(movimientos, periodo):
    """Saldo inicial, actividad y saldo final por moneda y lado.

    El escenario entrega los movimientos del periodo, de modo que el saldo
    inicial demostrativo es cero y el final equivale a la actividad. Se declara
    explícitamente para que ninguna cifra parezca salida de la nada.
    """
    salida = {}
    inicio, fin = periodo["start"], periodo["end"]
    for moneda in sorted({m.moneda for m in movimientos}):
        for lado in ("banco", "contabilidad"):
            filas = [m for m in movimientos if m.moneda == moneda and m.lado == lado]
            dentro = [m for m in filas if inicio <= m.fecha.isoformat() <= fin]
            fuera = [m for m in filas if not (inicio <= m.fecha.isoformat() <= fin)]
            actividad = suma(m.importe for m in dentro)
            salida.setdefault(moneda, {})[lado] = {
                "saldo_inicial": money_str(ZERO),
                "actividad_periodo": money_str(actividad),
                "saldo_final": money_str(actividad),
                "filas_en_periodo": len(dentro),
                "filas_fuera_de_periodo": len(fuera),
                "entradas": money_str(suma(m.importe for m in dentro if m.importe > 0)),
                "salidas": money_str(suma(m.importe for m in dentro if m.importe < 0)),
                "nota_saldo_inicial": (
                    "El escenario sintético entrega únicamente los movimientos del periodo; "
                    "el saldo inicial demostrativo es 0.00 y se declara de forma explícita."
                ),
            }
    return salida


def evaluar_cierre(resultado, expedientes, cfg, movimientos, preparado_por=None,
                   revisado_por=None, motivo=None, evidencia=None, estado_actual="preparacion"):
    """Evalúa las cinco condiciones y devuelve los bloqueos con su evidencia."""
    bloqueos = []

    # 1. todas las filas clasificadas
    total_filas = len(movimientos) + len(resultado.invalidos)
    clasificadas = len(resultado.clasificacion)
    if clasificadas != total_filas:
        bloqueos.append({
            "condicion": "todas_las_filas_clasificadas",
            "cumple": False,
            "detalle": f"{clasificadas} de {total_filas} filas clasificadas",
        })
    else:
        conteos = resultado.cobertura["conteos"]
        sin_conciliar = conteos["ambiguos"] + conteos["pendientes"] + conteos["invalidos"]
        if sin_conciliar:
            bloqueos.append({
                "condicion": "todas_las_filas_clasificadas",
                "cumple": False,
                "detalle": (
                    f"{sin_conciliar} fila(s) clasificadas pero sin conciliar: "
                    f"{conteos['ambiguos']} ambigua(s), {conteos['pendientes']} pendiente(s), "
                    f"{conteos['invalidos']} inválida(s). Toda fila debe quedar conciliada o "
                    "resuelta por una persona antes del cierre."
                ),
            })

    # 2. diferencia por moneda igual a cero
    diferencias = {m: t["diferencia"] for m, t in resultado.totales.items() if Decimal(t["diferencia"]) != ZERO}
    if diferencias:
        bloqueos.append({
            "condicion": "diferencia_por_moneda_igual_a_cero",
            "cumple": False,
            "detalle": "; ".join(f"{m}: {d}" for m, d in sorted(diferencias.items())),
        })

    # 3. sin excepciones críticas abiertas
    criticas = abiertas_criticas(expedientes)
    if criticas:
        bloqueos.append({
            "condicion": "sin_excepciones_criticas_abiertas",
            "cumple": False,
            "detalle": (
                f"{len(criticas)} excepción(es) crítica(s) abierta(s): "
                + ", ".join(e.expediente_id for e in criticas[:8])
                + ("…" if len(criticas) > 8 else "")
            ),
        })

    # 4. revisor distinto del preparador
    if not revisado_por:
        bloqueos.append({
            "condicion": "revisor_distinto_del_preparador",
            "cumple": False,
            "detalle": "Falta un revisor que confirme el cierre.",
        })
    elif preparado_por and revisado_por == preparado_por:
        bloqueos.append({
            "condicion": "revisor_distinto_del_preparador",
            "cumple": False,
            "detalle": f"{revisado_por} preparó el periodo y no puede aprobarlo.",
        })
    elif cfg.rol(revisado_por) != "revisor":
        bloqueos.append({
            "condicion": "revisor_distinto_del_preparador",
            "cumple": False,
            "detalle": f"{revisado_por} tiene rol {cfg.rol(revisado_por)!r}; el cierre corresponde al revisor.",
        })

    # 5. motivo y evidencia
    if not (motivo or "").strip() or not evidencia:
        bloqueos.append({
            "condicion": "motivo_y_evidencia_registrados",
            "cumple": False,
            "detalle": "Cerrar exige motivo escrito y evidencia registrada.",
        })

    cumplidas = [c for c in cfg.condiciones_cierre if c not in {b["condicion"] for b in bloqueos}]
    return {
        "puede_cerrar": not bloqueos,
        "estado_actual": estado_actual,
        "condiciones_evaluadas": list(cfg.condiciones_cierre),
        "condiciones_cumplidas": cumplidas,
        "bloqueos": bloqueos,
        "aviso": (
            "La igualdad de totales no autoriza el cierre: además deben estar todas las filas "
            "clasificadas y conciliadas, sin excepciones críticas abiertas, con revisor distinto "
            "del preparador y con motivo y evidencia."
        ),
    }


def tablero(resultado, expedientes, cfg, movimientos, cierre=None):
    """Todo lo que muestra el centro de cierre, ya calculado."""
    cierre = cierre or {}
    periodo = cfg.periodo
    evaluacion = evaluar_cierre(
        resultado, expedientes, cfg, movimientos,
        preparado_por=cierre.get("preparado_por"),
        revisado_por=cierre.get("revisado_por"),
        motivo=cierre.get("motivo"),
        evidencia=cierre.get("evidencia"),
        estado_actual=cierre.get("estado", "preparacion"),
    )
    vencidos = sorted(
        (e for e in expedientes if e.estado != "resuelta"),
        key=lambda e: (e.vence_en, e.expediente_id),
    )
    return {
        "dataset_id": cfg.dataset_id,
        "clasificacion_datos": cfg.clasificacion,
        "periodo": periodo,
        "cuentas": cfg.cuentas,
        "version_regla": cfg.version_reglas,
        "saldos": saldos(movimientos, periodo),
        "totales": resultado.totales,
        "cobertura": resultado.cobertura,
        "exposicion": exposicion(expedientes, cfg),
        "excepciones": {
            "total": len(expedientes),
            "abiertas": sum(1 for e in expedientes if e.estado != "resuelta"),
            "criticas_abiertas": len(abiertas_criticas(expedientes)),
            "resueltas": sum(1 for e in expedientes if e.estado == "resuelta"),
        },
        "vencimientos": [
            {
                "expediente_id": e.expediente_id, "titulo": e.titulo,
                "vence_en": e.vence_en, "prioridad": e.prioridad,
                "responsable": e.responsable, "estado": e.estado,
            }
            for e in vencidos[:10]
        ],
        "estado": cierre.get("estado", "preparacion"),
        "responsable": cierre.get("preparado_por") or "ana",
        "revisor": cierre.get("revisado_por"),
        "fecha_limite": periodo["end"],
        "cierre": evaluacion,
        "historial_cierre": cierre.get("historial", []),
    }
