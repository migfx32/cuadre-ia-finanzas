"""Motor determinista de conciliación banco ↔ contabilidad.

Analogía del modo aprendizaje: emparejar medias de un cesto. Cada media se usa
una sola vez; si dos son idénticas y no se sabe cuál va con cuál, no se inventa
un par: se deja el caso a una persona.

Orden de reglas, de la más precisa a la menos precisa:

1. `exacto_1_a_1`  — cuenta, moneda, importe y referencia idénticos y únicos.
2. `ambiguo`       — empate equivalente detectado antes de agrupar.
3. `sugerido_1_a_1`— importe exacto, ventana de fecha y similitud ≥ umbral.
4. `grupo_1_a_n`   — una fila banco contra N contables de la misma referencia.
5. `grupo_n_a_1`   — N filas banco contra una contable de la misma referencia.
6. `grupo_n_a_n`   — búsqueda acotada por referencia, máximo N por lado.
7. `pendiente`     — sin candidato único.

Invariantes verificadas por `verificar_invariantes`:

* cada fila queda clasificada exactamente una vez;
* ninguna fila pertenece a dos grupos activos;
* filas de entrada = conciliadas + ambiguas + pendientes + inválidas;
* toda comparación monetaria usa `Decimal` y separa monedas.
"""

from __future__ import annotations

import difflib
import itertools
from dataclasses import dataclass, field
from decimal import Decimal

from ..money import ZERO, money_str, suma

# Techo de seguridad de la búsqueda de grupos. Con `maximum_group_size_per_side`
# = 4 no se alcanza jamás en el escenario; existe para que una referencia con
# cientos de filas no bloquee la corrida. Si se alcanza, el caso se declara
# ambiguo: preferimos decir «no lo sé» a emparejar sin haber mirado todo.
MAX_COMBINACIONES_EXAMINADAS = 200_000

ESTADOS_AUTOMATICOS = ("exacto_1_a_1",)
ESTADOS_REVISION_HUMANA = (
    "sugerido_1_a_1",
    "grupo_1_a_n",
    "grupo_n_a_1",
    "grupo_n_a_n",
    "ambiguo",
)


@dataclass
class Coincidencia:
    """Un grupo activo: uno o varios movimientos por lado, con su evidencia."""

    match_id: str
    tipo: str
    regla: str
    version_regla: str
    moneda: str
    cuenta: str
    ids_banco: list
    ids_contables: list
    importe_banco: Decimal
    importe_contable: Decimal
    diferencia: Decimal
    puntaje: Decimal
    componentes_puntaje: dict
    razon: str
    requiere_revision: bool
    huellas: dict
    estado_revision: str = "pendiente_revision"
    candidatos: list = field(default_factory=list)

    def a_json(self):
        return {
            "match_id": self.match_id,
            "tipo": self.tipo,
            "regla": self.regla,
            "version_regla": self.version_regla,
            "moneda": self.moneda,
            "cuenta": self.cuenta,
            "ids_banco": list(self.ids_banco),
            "ids_contables": list(self.ids_contables),
            "importe_banco": money_str(self.importe_banco),
            "importe_contable": money_str(self.importe_contable),
            "diferencia": money_str(self.diferencia),
            "puntaje": str(self.puntaje),
            "componentes_puntaje": self.componentes_puntaje,
            "razon": self.razon,
            "requiere_revision": self.requiere_revision,
            "estado_revision": self.estado_revision,
            "huellas": self.huellas,
            "candidatos": self.candidatos,
        }


@dataclass
class ResultadoConciliacion:
    coincidencias: list
    ambiguos: dict           # id -> {motivo, candidatos}
    pendientes: dict         # id -> motivo
    invalidos: list
    totales: dict            # moneda -> {banco, contable, diferencia}
    cobertura: dict
    clasificacion: dict      # id de movimiento -> estado
    version_regla: str
    huellas: dict


def similitud(a, b):
    """Similitud textual estable (difflib), independiente del orden de lectura."""
    return round(difflib.SequenceMatcher(None, a, b).ratio(), 4)


def _clave_exacta(m):
    return (m.cuenta, m.moneda, money_str(m.importe), m.referencia)


def _huellas(movs):
    return {m.origen: m.sha256_fuente for m in movs}


def _crear(match_id, tipo, regla, banco, contables, cfg, puntaje, componentes, razon,
           requiere_revision=True, candidatos=None):
    imp_b = suma(m.importe for m in banco)
    imp_l = suma(m.importe for m in contables)
    return Coincidencia(
        match_id=match_id,
        tipo=tipo,
        regla=regla,
        version_regla=cfg.version_reglas,
        moneda=banco[0].moneda,
        cuenta=banco[0].cuenta,
        ids_banco=[m.id for m in banco],
        ids_contables=[m.id for m in contables],
        importe_banco=imp_b,
        importe_contable=imp_l,
        diferencia=imp_b - imp_l,
        puntaje=puntaje,
        componentes_puntaje=componentes,
        razon=razon,
        requiere_revision=requiere_revision,
        huellas=_huellas(list(banco) + list(contables)),
        estado_revision="automatico_confirmado" if not requiere_revision else "pendiente_revision",
        candidatos=candidatos or [],
    )


def conciliar(movimientos_banco, movimientos_contables, cfg, invalidos=None, prefijo="M"):
    """Ejecuta el motor completo. Determinista para las mismas entradas."""
    banco = sorted(movimientos_banco, key=lambda m: m.id)
    libro = sorted(movimientos_contables, key=lambda m: m.id)
    invalidos = list(invalidos or [])

    libres_b = {m.id: m for m in banco}
    libres_l = {m.id: m for m in libro}
    coincidencias = []
    ambiguos = {}
    contador = itertools.count(1)

    def nuevo_id():
        return f"{prefijo}-{next(contador):04d}"

    # --- Regla 1 y 2: exacto 1:1 y detección de empates equivalentes ---------
    indice_l = {}
    for m in libro:
        indice_l.setdefault(_clave_exacta(m), []).append(m)
    indice_b = {}
    for m in banco:
        indice_b.setdefault(_clave_exacta(m), []).append(m)

    for clave in sorted(indice_b, key=lambda k: (k[0], k[1], k[3], k[2])):
        lote_b = [m for m in indice_b[clave] if m.id in libres_b]
        lote_l = [m for m in indice_l.get(clave, []) if m.id in libres_l]
        if not lote_b or not lote_l:
            continue
        if len(lote_b) == 1 and len(lote_l) == 1:
            b, l = lote_b[0], lote_l[0]
            coincidencias.append(
                _crear(
                    nuevo_id(), "exacto_1_a_1", "R1_exacto_cuenta_moneda_importe_referencia",
                    [b], [l], cfg, Decimal("1.0000"),
                    {"importe": "1.0000", "referencia": "1.0000", "fecha": "1.0000"},
                    "Cuenta, moneda, importe y referencia idénticos, y el par es único en ambos lados.",
                    requiere_revision=False,
                )
            )
            del libres_b[b.id]
            del libres_l[l.id]
        else:
            # Empate equivalente: varias filas indistinguibles. No se elige.
            motivo = (
                f"{len(lote_b)} movimientos bancarios y {len(lote_l)} registros contables comparten "
                f"cuenta, moneda, importe {money_str(lote_b[0].importe)} y referencia "
                f"{clave[3]!r}. Ninguna combinación es preferible: decide una persona."
            )
            for m in lote_b + lote_l:
                ambiguos[m.id] = {
                    "motivo": motivo,
                    "regla": "R5_empate_equivalente",
                    "candidatos": sorted(x.id for x in (lote_l if m.lado == "banco" else lote_b)),
                    "moneda": m.moneda,
                    "importe": money_str(m.importe),
                }
                (libres_b if m.lado == "banco" else libres_l).pop(m.id, None)

    # --- Regla 3: sugerido 1:1 ---------------------------------------------
    for bid in sorted(libres_b):
        b = libres_b.get(bid)
        if b is None:
            continue
        candidatos = []
        for lid in sorted(libres_l):
            l = libres_l[lid]
            if l.cuenta != b.cuenta or l.moneda != b.moneda:
                continue
            if abs(b.importe - l.importe) > cfg.tolerancia(b.moneda):
                continue
            dias = abs((b.fecha - l.fecha).days)
            if dias > cfg.ventana_dias:
                continue
            sim = similitud(b.texto_evidencia, l.texto_evidencia)
            if sim < cfg.umbral_similitud:
                continue
            candidatos.append((sim, -dias, l))
        if not candidatos:
            continue
        candidatos.sort(key=lambda t: (-t[0], -t[1], t[2].id))
        mejor = candidatos[0]
        empatados = [c for c in candidatos if c[0] == mejor[0] and c[1] == mejor[1]]
        detalle = [
            {
                "id": c[2].id,
                "similitud": f"{c[0]:.4f}",
                "dias": -c[1],
                "importe": money_str(c[2].importe),
                "referencia": c[2].referencia,
                "descripcion": c[2].descripcion,
            }
            for c in candidatos
        ]
        if len(empatados) > 1:
            motivo = (
                f"{len(empatados)} registros contables empatan con idéntico puntaje "
                f"({mejor[0]:.4f}) y la misma distancia de fecha. No se selecciona automáticamente."
            )
            ambiguos[b.id] = {
                "motivo": motivo, "regla": "R5_empate_equivalente",
                "candidatos": [c[2].id for c in empatados],
                "moneda": b.moneda, "importe": money_str(b.importe),
            }
            del libres_b[b.id]
            for c in empatados:
                ambiguos[c[2].id] = {
                    "motivo": motivo, "regla": "R5_empate_equivalente",
                    "candidatos": [b.id], "moneda": c[2].moneda,
                    "importe": money_str(c[2].importe),
                }
                libres_l.pop(c[2].id, None)
            continue
        sim, negdias, l = mejor
        dias = -negdias
        componentes = {
            "importe": "1.0000",
            "similitud_texto": f"{sim:.4f}",
            "distancia_dias": str(dias),
            "umbral_similitud": f"{cfg.umbral_similitud:.4f}",
            "ventana_dias": str(cfg.ventana_dias),
        }
        coincidencias.append(
            _crear(
                nuevo_id(), "sugerido_1_a_1", "R2_sugerido_importe_fecha_similitud",
                [b], [l], cfg, Decimal(f"{sim:.4f}"), componentes,
                f"Importe exacto, {dias} día(s) de diferencia y similitud textual "
                f"{sim:.4f} ≥ {cfg.umbral_similitud:.2f}. La referencia difiere, por eso exige revisión.",
                requiere_revision=True, candidatos=detalle,
            )
        )
        del libres_b[b.id]
        del libres_l[l.id]

    # --- Reglas 4-6: grupos por referencia + cuenta + moneda -----------------
    # La partición es exacta: una búsqueda que se agota en (ref, cuenta, moneda)
    # jamás puede volver ambiguas filas de otra cuenta u otra moneda, aunque
    # compartan referencia. Cada partición corre su propia búsqueda 1:N, N:1,
    # N:N con su propio contador de combinaciones examinadas.
    particiones = sorted({
        (m.referencia, m.cuenta, m.moneda)
        for m in list(libres_b.values()) + list(libres_l.values())
        if m.referencia
    })
    for ref, cuenta, moneda in particiones:
        for tipo, regla, nb, nl in (
            ("grupo_1_a_n", "R3_uno_a_varios_referencia_suma_exacta", 1, None),
            ("grupo_n_a_1", "R4_varios_a_uno_referencia_suma_exacta", None, 1),
            ("grupo_n_a_n", "R6_varios_a_varios_busqueda_acotada", None, None),
        ):
            while True:
                candidatas, truncado = _buscar_grupos_candidatos(
                    ref, cuenta, moneda, libres_b, libres_l, cfg, nb, nl)
                if not candidatas:
                    if truncado:
                        # La búsqueda se agotó sin examinar todas las combinaciones
                        # y no halló ninguna candidata: no puede afirmarse que no
                        # exista una agrupación válida. Tratarlo como "pendiente"
                        # ordinario insinuaría una certeza que no existe. Solo se
                        # marcan las filas de esta partición exacta.
                        _marcar_busqueda_inconclusa(ref, cuenta, moneda, libres_b, libres_l, ambiguos)
                    break
                elegida = candidatas[0]
                rivales = _rivales(elegida, candidatas)
                if rivales or truncado:
                    # Empate equivalente entre agrupaciones: no se elige ninguna.
                    implicadas = [elegida] + rivales
                    filas = {m.id: m for combo in implicadas for m in combo[0] + combo[1]}
                    descripciones = [_describir_combinacion(c) for c in implicadas]
                    if truncado:
                        motivo = (
                            f"La búsqueda de grupos para la referencia {ref!r}, cuenta {cuenta!r} "
                            f"y moneda {moneda!r} superó el límite de "
                            f"{MAX_COMBINACIONES_EXAMINADAS} combinaciones examinadas: no puede "
                            "afirmarse que la agrupación encontrada sea la única posible. "
                            "Se deja a revisión humana en lugar de emparejar sin certeza."
                        )
                    else:
                        motivo = (
                            f"{len(implicadas)} agrupaciones distintas suman exactamente lo mismo "
                            f"con la referencia {ref!r} y se disputan las mismas filas "
                            f"({' | '.join('+'.join(d['banco']) + ' ↔ ' + '+'.join(d['contable']) for d in descripciones)}). "
                            "Ninguna es preferible: decide una persona."
                        )
                    for mid, m in sorted(filas.items()):
                        ambiguos[mid] = {
                            "motivo": motivo,
                            "regla": "R5_empate_equivalente",
                            "candidatos": sorted(x for x in filas if x != mid),
                            "moneda": m.moneda,
                            "cuenta": m.cuenta,
                            "referencia": ref,
                            "importe": money_str(m.importe),
                            "combinaciones": descripciones,
                        }
                        (libres_b if m.lado == "banco" else libres_l).pop(mid, None)
                    continue
                lado_b, lado_l = elegida
                componentes = {
                    "referencia_compartida": ref,
                    "suma_banco": money_str(suma(m.importe for m in lado_b)),
                    "suma_contable": money_str(suma(m.importe for m in lado_l)),
                    "tolerancia_grupo": money_str(cfg.tolerancia_grupo),
                    "filas_banco": str(len(lado_b)),
                    "filas_contables": str(len(lado_l)),
                }
                coincidencias.append(
                    _crear(
                        nuevo_id(), tipo, regla, lado_b, lado_l, cfg,
                        Decimal("0.9000"), componentes,
                        f"{len(lado_b)} movimiento(s) bancario(s) y {len(lado_l)} registro(s) contable(s) "
                        f"comparten la referencia {ref!r} y suman exactamente lo mismo "
                        f"(tolerancia {money_str(cfg.tolerancia_grupo)}). Todo grupo exige revisión humana.",
                        requiere_revision=True,
                    )
                )
                for m in lado_b:
                    del libres_b[m.id]
                for m in lado_l:
                    del libres_l[m.id]

    # --- Regla 7: pendientes ------------------------------------------------
    pendientes = {}
    for mid, m in sorted(libres_b.items()):
        pendientes[mid] = _motivo_pendiente(m, libro)
    for mid, m in sorted(libres_l.items()):
        pendientes[mid] = _motivo_pendiente(m, banco)

    clasificacion = {}
    for c in coincidencias:
        for mid in c.ids_banco + c.ids_contables:
            clasificacion[mid] = c.tipo
    for mid in ambiguos:
        clasificacion[mid] = "ambiguo"
    for mid in pendientes:
        clasificacion[mid] = "pendiente"
    for f in invalidos:
        clasificacion[f.id] = "invalido"

    totales = _totales(banco, libro)
    cobertura = _cobertura(banco, libro, coincidencias, clasificacion)

    return ResultadoConciliacion(
        coincidencias=coincidencias,
        ambiguos=ambiguos,
        pendientes=pendientes,
        invalidos=invalidos,
        totales=totales,
        cobertura=cobertura,
        clasificacion=clasificacion,
        version_regla=cfg.version_reglas,
        huellas=_huellas(banco + libro),
    )


def _buscar_grupos_candidatos(ref, cuenta, moneda, libres_b, libres_l, cfg, fijo_b, fijo_l):
    """Recopila **todas** las combinaciones de suma exacta para una partición
    exacta `(referencia, cuenta, moneda)`.

    No devuelve la primera que encaje: devolver la primera equivale a elegir por
    orden alfabético cuando hay varias igual de válidas, que es exactamente la
    decisión que este sistema no tiene autoridad para tomar. Quien llama compara
    las candidatas y, si hay empate, abre expediente en vez de emparejar.

    `fijo_b`/`fijo_l` fuerzan el tamaño de un lado (1:N y N:1). Cuando ambos son
    None se hace la búsqueda acotada N:N. En todos los casos el máximo por lado
    es `maximum_group_size_per_side` y la suma debe ser exacta dentro de
    `group_amount_tolerance`. La partición ya fija cuenta y moneda, así que jamás
    se mezclan entre sí ni con otra partición.

    Devuelve `(candidatas, truncado)`. `truncado` indica que se alcanzó
    `MAX_COMBINACIONES_EXAMINADAS` **dentro de esta partición** y por tanto la
    lista puede estar incompleta: quien llama debe tratar ese caso como
    ambiguo, nunca como grupo único, y solo para las filas de esta partición.
    """
    cb = sorted(
        (m for m in libres_b.values()
         if m.referencia == ref and m.cuenta == cuenta and m.moneda == moneda),
        key=lambda m: m.id,
    )
    cl = sorted(
        (m for m in libres_l.values()
         if m.referencia == ref and m.cuenta == cuenta and m.moneda == moneda),
        key=lambda m: m.id,
    )
    if not cb or not cl:
        return [], False
    tope = cfg.max_grupo_por_lado
    rango_b = [fijo_b] if fijo_b else range(2, tope + 1)
    rango_l = [fijo_l] if fijo_l else range(2, tope + 1)
    tol = cfg.tolerancia_grupo
    candidatas = []
    examinadas = 0
    for nb in rango_b:
        if nb > len(cb) or nb > tope:
            continue
        for combo_b in itertools.combinations(cb, nb):
            total_b = suma(m.importe for m in combo_b)
            for nl in rango_l:
                if nl > len(cl) or nl > tope:
                    continue
                if nb == 1 and nl == 1:
                    continue  # ya cubierto por reglas 1:1
                for combo_l in itertools.combinations(cl, nl):
                    examinadas += 1
                    if examinadas > MAX_COMBINACIONES_EXAMINADAS:
                        return candidatas, True
                    if abs(total_b - suma(m.importe for m in combo_l)) <= tol:
                        candidatas.append((list(combo_b), list(combo_l)))
    return candidatas, False


def _rivales(elegida, candidatas):
    """Combinaciones que compiten realmente con la elegida.

    Compite la que reclama al menos un movimiento de la elegida: dos grupos
    disjuntos pueden coexistir y se resuelven en la vuelta siguiente del bucle,
    pero dos grupos que se disputan la misma fila no pueden formarse ambos y
    ninguna regla del paquete dice cuál prefiere.
    """
    ids_elegida = {m.id for m in elegida[0] + elegida[1]}
    rivales = []
    for combo in candidatas:
        if combo is elegida:
            continue
        if ids_elegida & {m.id for m in combo[0] + combo[1]}:
            rivales.append(combo)
    return rivales


def _marcar_busqueda_inconclusa(ref, cuenta, moneda, libres_b, libres_l, ambiguos):
    """Filas libres de la partición `(ref, cuenta, moneda)` cuando su búsqueda
    de grupos se truncó sin candidata.

    Superar `MAX_COMBINACIONES_EXAMINADAS` sin hallar una agrupación no prueba
    que no exista: solo prueba que no se terminó de mirar. Dejar estas filas
    en "pendiente" (regla 7) afirmaría implícitamente esa certeza inexistente,
    por eso se declaran aparte, con su propia regla y evidencia. Solo se marcan
    las filas libres de esta partición exacta (misma referencia, cuenta y
    moneda) — nunca las de otra cuenta u otra moneda que comparta referencia,
    ni las de otra partición cuyo truncamiento sea independiente.
    """
    afectadas = sorted(
        [m for m in libres_b.values()
         if m.referencia == ref and m.cuenta == cuenta and m.moneda == moneda]
        + [m for m in libres_l.values()
           if m.referencia == ref and m.cuenta == cuenta and m.moneda == moneda],
        key=lambda m: m.id,
    )
    if not afectadas:
        return
    ids_todos = [m.id for m in afectadas]
    for m in afectadas:
        motivo = (
            f"La búsqueda de agrupaciones para la referencia {ref!r}, cuenta {m.cuenta!r} "
            f"y moneda {m.moneda!r} superó el límite de {MAX_COMBINACIONES_EXAMINADAS} "
            "combinaciones examinadas sin haber encontrado todavía ninguna candidata. "
            "No se demostró que no exista una agrupación válida: la búsqueda quedó "
            "inconclusa y debe intervenir una persona."
        )
        ambiguos[m.id] = {
            "motivo": motivo,
            "regla": "R6_busqueda_acotada_inconclusa",
            "candidatos": [x for x in ids_todos if x != m.id],
            "moneda": m.moneda,
            "cuenta": m.cuenta,
            "referencia": ref,
            "limite_combinaciones": MAX_COMBINACIONES_EXAMINADAS,
            "importe": money_str(m.importe),
        }
    for m in afectadas:
        (libres_b if m.lado == "banco" else libres_l).pop(m.id, None)


def _describir_combinacion(combo):
    lado_b, lado_l = combo
    return {
        "banco": sorted(m.id for m in lado_b),
        "contable": sorted(m.id for m in lado_l),
        "suma": money_str(suma(m.importe for m in lado_b)),
    }


def _motivo_pendiente(m, contraparte):
    """Explica por qué una fila quedó sin pareja, con evidencia comprobable."""
    mismos_importe = [x.id for x in contraparte if x.importe == m.importe and x.moneda == m.moneda]
    misma_ref = [x.id for x in contraparte if x.referencia == m.referencia and m.referencia]
    if misma_ref:
        return (
            f"Existe la referencia {m.referencia!r} en el otro lado ({', '.join(sorted(misma_ref)[:4])}) "
            "pero ninguna combinación suma exactamente. Queda pendiente sin forzar."
        )
    if mismos_importe:
        return (
            f"Hay importes iguales en el otro lado ({', '.join(sorted(mismos_importe)[:4])}) pero no "
            "cumplen ventana de fecha ni similitud textual mínima."
        )
    return (
        f"No existe contraparte con la misma moneda e importe {money_str(m.importe)} "
        f"y referencia {m.referencia or '(sin referencia)'!r}."
    )


def _totales(banco, libro):
    totales = {}
    for moneda in sorted({m.moneda for m in banco} | {m.moneda for m in libro}):
        tb = suma(m.importe for m in banco if m.moneda == moneda)
        tl = suma(m.importe for m in libro if m.moneda == moneda)
        totales[moneda] = {
            "banco": money_str(tb),
            "contable": money_str(tl),
            "diferencia": money_str(tb - tl),
            "filas_banco": sum(1 for m in banco if m.moneda == moneda),
            "filas_contables": sum(1 for m in libro if m.moneda == moneda),
        }
    return totales


def _cobertura(banco, libro, coincidencias, clasificacion):
    conciliados = {mid for c in coincidencias for mid in c.ids_banco + c.ids_contables}
    todos = list(banco) + list(libro)
    por_moneda = {}
    for moneda in sorted({m.moneda for m in todos}):
        del_lote = [m for m in todos if m.moneda == moneda]
        valor_total = suma(abs(m.importe) for m in del_lote)
        valor_conc = suma(abs(m.importe) for m in del_lote if m.id in conciliados)
        cant_total = len(del_lote)
        cant_conc = sum(1 for m in del_lote if m.id in conciliados)
        por_moneda[moneda] = {
            "valor_total": money_str(valor_total),
            "valor_conciliado": money_str(valor_conc),
            "porcentaje_valor": _pct(valor_conc, valor_total),
            "cantidad_total": cant_total,
            "cantidad_conciliada": cant_conc,
            "porcentaje_cantidad": _pct(Decimal(cant_conc), Decimal(cant_total)),
        }
    return {
        "por_moneda": por_moneda,
        "conteos": {
            "conciliados": len(conciliados),
            "ambiguos": sum(1 for v in clasificacion.values() if v == "ambiguo"),
            "pendientes": sum(1 for v in clasificacion.values() if v == "pendiente"),
            "invalidos": sum(1 for v in clasificacion.values() if v == "invalido"),
        },
    }


def _pct(parte, total):
    if total == 0:
        return "0.00"
    return str((Decimal(parte) / Decimal(total) * 100).quantize(Decimal("0.01")))


def verificar_invariantes(resultado, banco, libro):
    """Devuelve la lista de invariantes violadas. Vacía = motor sano."""
    fallos = []
    ids_entrada = [m.id for m in banco] + [m.id for m in libro] + [f.id for f in resultado.invalidos]

    apariciones = {}
    for c in resultado.coincidencias:
        for mid in c.ids_banco + c.ids_contables:
            apariciones[mid] = apariciones.get(mid, 0) + 1
    repetidos = sorted(mid for mid, n in apariciones.items() if n > 1)
    if repetidos:
        fallos.append(f"filas en más de un grupo activo: {repetidos}")

    solapados = sorted(set(apariciones) & set(resultado.ambiguos))
    solapados += sorted(set(apariciones) & set(resultado.pendientes))
    if solapados:
        fallos.append(f"filas clasificadas dos veces: {sorted(set(solapados))}")

    sin_clasificar = sorted(set(ids_entrada) - set(resultado.clasificacion))
    if sin_clasificar:
        fallos.append(f"filas sin clasificar: {sin_clasificar}")

    total = len(ids_entrada)
    conteos = resultado.cobertura["conteos"]
    suma_estados = conteos["conciliados"] + conteos["ambiguos"] + conteos["pendientes"] + conteos["invalidos"]
    if suma_estados != total:
        fallos.append(f"entradas {total} ≠ conciliadas+ambiguas+pendientes+inválidas {suma_estados}")

    for c in resultado.coincidencias:
        if c.diferencia != ZERO:
            fallos.append(f"{c.match_id}: diferencia {money_str(c.diferencia)} ≠ 0")
        if len(c.ids_banco) > 4 or len(c.ids_contables) > 4:
            fallos.append(f"{c.match_id}: grupo excede 4 filas por lado")
        monedas = {c.moneda}
        if len(monedas) != 1:
            fallos.append(f"{c.match_id}: mezcla de monedas")
    return fallos


def resumen_por_tipo(resultado):
    conteo = {}
    for c in resultado.coincidencias:
        conteo[c.tipo] = conteo.get(c.tipo, 0) + 1
    conteo["ambiguo"] = len(resultado.ambiguos)
    conteo["pendiente"] = len(resultado.pendientes)
    conteo["invalido"] = len(resultado.invalidos)
    return conteo
