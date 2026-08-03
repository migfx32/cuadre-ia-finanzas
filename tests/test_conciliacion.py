"""Conciliación contra el oráculo y contra los CSV de origen.

El oráculo dice cuántos casos se diseñaron; los CSV dicen cuánto suman. Ambos
se comprueban por separado para que un motor no pueda "acertar" copiando uno.
"""

from __future__ import annotations

import time
import unittest
from datetime import date
from decimal import Decimal

from tests.apoyo import BaseCuadre, cfg, fuentes, oraculo, suma_por_moneda

from cuadre.domain.reconciliation import (
    ESTADOS_AUTOMATICOS, MAX_COMBINACIONES_EXAMINADAS, conciliar,
    resumen_por_tipo, verificar_invariantes,
)
from cuadre.ingest import Movimiento, normalizar_movimientos
from cuadre.money import money_str


class PruebaConciliacion(BaseCuadre):

    # -- conteos y totales -------------------------------------------------

    def test_conteos_reproducen_los_casos_disenados(self):
        d = self.oraculo["reconciliation"]["designed_cases"]
        r = resumen_por_tipo(self.resultado)
        self.assertEqual(r.get("exacto_1_a_1", 0), d["exact_1_to_1_pairs"])
        self.assertEqual(r.get("sugerido_1_a_1", 0), d["suggested_1_to_1_pairs"])
        self.assertEqual(r.get("grupo_1_a_n", 0), d["one_to_many_groups"])
        self.assertEqual(r.get("grupo_n_a_1", 0), d["many_to_one_groups"])
        self.assertEqual(r.get("grupo_n_a_n", 0), d["many_to_many_groups"])
        self.assertEqual(
            r.get("ambiguo", 0),
            d["ambiguous_bank_rows"] + d["ambiguous_ledger_rows"],
        )
        self.assertEqual(
            r.get("pendiente", 0),
            d["unmatched_bank_rows"] + d["unmatched_ledger_rows"],
        )
        self.assertEqual(r.get("invalido", 0), 0)

    def test_numero_de_filas_de_entrada(self):
        rec = self.oraculo["reconciliation"]
        banco = [m for m in self.servicio.movimientos if m.lado == "banco"]
        libro = [m for m in self.servicio.movimientos if m.lado == "contabilidad"]
        self.assertEqual(len(banco), rec["bank_rows"])
        self.assertEqual(len(libro), rec["ledger_rows"])

    def test_totales_por_moneda_salen_del_archivo(self):
        """Oráculo, archivo y motor deben decir exactamente lo mismo."""
        rec = self.oraculo["reconciliation"]
        crudo_banco = suma_por_moneda("bank.csv")
        crudo_libro = suma_por_moneda("ledger.csv")

        for moneda, esperado in rec["bank_totals_by_currency"].items():
            self.assertEqual(money_str(crudo_banco[moneda]), esperado)
            self.assertEqual(
                money_str(self.resultado.totales[moneda]["banco"]), esperado,
                f"total de banco en {moneda}")
        for moneda, esperado in rec["ledger_totals_by_currency"].items():
            self.assertEqual(money_str(crudo_libro[moneda]), esperado)
            self.assertEqual(
                money_str(self.resultado.totales[moneda]["contable"]), esperado,
                f"total contable en {moneda}")

    def test_las_monedas_no_se_suman_entre_si(self):
        self.assertIn("COP", self.resultado.totales)
        self.assertIn("USD", self.resultado.totales)
        total_cop = self.resultado.totales["COP"]["banco"]
        total_usd = self.resultado.totales["USD"]["banco"]
        # Si el motor sumara monedas, el total COP absorbería los 854.85 USD.
        self.assertNotEqual(total_cop, total_cop + total_usd)
        for c in self.resultado.coincidencias:
            monedas = {m.moneda for m in self.servicio.movimientos
                       if m.id in c.ids_banco + c.ids_contables}
            self.assertEqual(len(monedas), 1, f"{c.match_id} mezcla monedas: {monedas}")
            self.assertEqual(monedas.pop(), c.moneda)

    # -- conservación de filas --------------------------------------------

    def test_invariantes_del_motor(self):
        banco = [m for m in self.servicio.movimientos if m.lado == "banco"]
        libro = [m for m in self.servicio.movimientos if m.lado == "contabilidad"]
        self.assertEqual(verificar_invariantes(self.resultado, banco, libro), [])

    def test_cada_fila_se_clasifica_exactamente_una_vez(self):
        entradas = [m.id for m in self.servicio.movimientos] + \
                   [f.id for f in self.servicio.invalidos]
        self.assertEqual(len(entradas), len(set(entradas)))
        self.assertEqual(set(entradas), set(self.resultado.clasificacion))

        vistos = {}
        for c in self.resultado.coincidencias:
            for mid in c.ids_banco + c.ids_contables:
                vistos[mid] = vistos.get(mid, 0) + 1
        repetidos = [mid for mid, n in vistos.items() if n > 1]
        self.assertEqual(repetidos, [], "una fila no puede pertenecer a dos grupos")
        self.assertEqual(set(vistos) & set(self.resultado.ambiguos), set())
        self.assertEqual(set(vistos) & set(self.resultado.pendientes), set())

    def test_la_cobertura_suma_el_total_de_entradas(self):
        conteos = self.resultado.cobertura["conteos"]
        total = (conteos["conciliados"] + conteos["ambiguos"]
                 + conteos["pendientes"] + conteos["invalidos"])
        self.assertEqual(total, len(self.resultado.clasificacion))
        rec = self.oraculo["reconciliation"]
        self.assertEqual(total, rec["bank_rows"] + rec["ledger_rows"])

    def test_ninguna_fila_desaparece_ni_se_reescribe(self):
        """Cada movimiento conserva la huella del archivo del que salió."""
        huellas = {v.sha256 for k, v in self.servicio.fuentes.items()
                   if k in ("bank", "ledger")}
        for m in self.servicio.movimientos:
            self.assertIn(m.sha256_fuente, huellas)
            self.assertEqual(m.lote, "principal")

    # -- calidad de los grupos --------------------------------------------

    def test_todo_grupo_activo_cuadra_en_cero(self):
        for c in self.resultado.coincidencias:
            self.assertEqual(
                c.diferencia, Decimal("0.00"),
                f"{c.match_id} tiene diferencia {money_str(c.diferencia)}")
            self.assertEqual(c.importe_banco, c.importe_contable)

    def test_los_grupos_no_exceden_cuatro_filas_por_lado(self):
        for c in self.resultado.coincidencias:
            self.assertLessEqual(len(c.ids_banco), 4, c.match_id)
            self.assertLessEqual(len(c.ids_contables), 4, c.match_id)

    def test_solo_la_coincidencia_exacta_es_automatica(self):
        for c in self.resultado.coincidencias:
            if c.tipo in ESTADOS_AUTOMATICOS:
                self.assertFalse(c.requiere_revision, c.match_id)
            else:
                self.assertTrue(
                    c.requiere_revision,
                    f"{c.match_id} ({c.tipo}) debe pasar por una persona")

    def test_la_ambiguedad_no_se_resuelve_sola(self):
        self.assertTrue(self.resultado.ambiguos)
        emparejados = set()
        for c in self.resultado.coincidencias:
            emparejados.update(c.ids_banco + c.ids_contables)
        for mid, dato in self.resultado.ambiguos.items():
            self.assertNotIn(mid, emparejados, f"{mid} ambiguo pero emparejado")
            self.assertGreaterEqual(
                len(dato.get("candidatos", [])), 2,
                f"{mid} se declaró ambiguo sin al menos dos candidatos")
            self.assertEqual(self.resultado.clasificacion[mid], "ambiguo")

    def test_cada_pendiente_explica_su_motivo(self):
        self.assertTrue(self.resultado.pendientes)
        for mid, motivo in self.resultado.pendientes.items():
            self.assertTrue(str(motivo).strip(), f"{mid} sin motivo")
            self.assertEqual(self.resultado.clasificacion[mid], "pendiente")

    def test_toda_coincidencia_declara_regla_y_huellas(self):
        for c in self.resultado.coincidencias:
            self.assertTrue(c.regla)
            self.assertEqual(c.version_regla, self.cfg.version_reglas)
            self.assertTrue(c.huellas, f"{c.match_id} sin huellas de origen")
            self.assertTrue(c.razon.strip())

    # -- determinismo y tiempo --------------------------------------------

    def test_el_resultado_es_deterministico(self):
        f = fuentes()
        banco, inv_b = normalizar_movimientos(f["bank"], "banco")
        libro, inv_l = normalizar_movimientos(f["ledger"], "contabilidad")
        primero = conciliar(banco, libro, cfg(), inv_b + inv_l)
        segundo = conciliar(banco, libro, cfg(), inv_b + inv_l)
        self.assertEqual(
            [c.a_json() for c in primero.coincidencias],
            [c.a_json() for c in segundo.coincidencias],
        )
        self.assertEqual(primero.clasificacion, segundo.clasificacion)
        self.assertEqual(primero.ambiguos, segundo.ambiguos)

        # El orden de lectura no puede alterar la clasificación.
        invertido = conciliar(list(reversed(banco)), list(reversed(libro)),
                              cfg(), inv_b + inv_l)
        self.assertEqual(primero.clasificacion, invertido.clasificacion)

    def test_la_conciliacion_tarda_menos_de_dos_segundos(self):
        ms = self.resumen["metricas"]["ms_conciliacion"]
        self.assertLess(ms, 2000, f"conciliación en {ms} ms")
        self.assertLess(self.resumen["metricas"]["ms_total"], 2000)


class PruebaAgrupacionesEquivalentes(unittest.TestCase):
    """Empate entre agrupaciones: 100 = 40 + 60, dos veces.

    Con cuatro filas contables de 40, 60, 40 y 60 contra un movimiento bancario
    de 100, existen cuatro grupos 1:N que suman exactamente igual. Elegir el
    primero en orden alfabético sería inventar una decisión que ningún insumo
    autoriza. El motor debe declarar el caso ambiguo.
    """

    def _mov(self, mid, lado, importe, ref="REF-EMPATE", cuenta="BANCO-001",
             moneda="COP", descripcion="pago consolidado"):
        return Movimiento(
            id=mid, lado=lado, cuenta=cuenta,
            fecha=date(2026, 7, 10), fecha_valor=date(2026, 7, 10),
            importe=Decimal(importe), moneda=moneda, referencia=ref,
            descripcion=descripcion, tipo="transferencia", contraparte="ACME",
            origen="prueba", sha256_fuente="0" * 64,
        )

    def setUp(self):
        self.cfg = cfg()
        self.banco = [self._mov("B-100", "banco", "100.00")]
        self.libro = [
            self._mov("L-40A", "contabilidad", "40.00"),
            self._mov("L-60A", "contabilidad", "60.00"),
            self._mov("L-40B", "contabilidad", "40.00"),
            self._mov("L-60B", "contabilidad", "60.00"),
        ]

    def test_dos_combinaciones_equivalentes_no_se_emparejan(self):
        r = conciliar(self.banco, self.libro, self.cfg, [])
        self.assertEqual(r.coincidencias, [],
                         "no puede formarse un grupo cuando hay empate")
        for mid in ("B-100", "L-40A", "L-60A", "L-40B", "L-60B"):
            self.assertEqual(r.clasificacion[mid], "ambiguo", mid)
            dato = r.ambiguos[mid]
            self.assertEqual(dato["regla"], "R5_empate_equivalente")
            self.assertGreaterEqual(len(dato["candidatos"]), 2, mid)
            self.assertNotIn(mid, dato["candidatos"])
            self.assertGreaterEqual(len(dato["combinaciones"]), 2, mid)
        # La evidencia nombra las combinaciones en disputa, no un veredicto.
        combinaciones = r.ambiguos["B-100"]["combinaciones"]
        contables = {tuple(c["contable"]) for c in combinaciones}
        self.assertIn(("L-40A", "L-60A"), contables)
        self.assertIn(("L-40B", "L-60B"), contables)
        for c in combinaciones:
            self.assertEqual(c["suma"], "100.00")

    def test_el_empate_conserva_los_invariantes(self):
        r = conciliar(self.banco, self.libro, self.cfg, [])
        self.assertEqual(verificar_invariantes(r, self.banco, self.libro), [])
        self.assertEqual(r.cobertura["conteos"]["ambiguos"], 5)
        self.assertEqual(r.cobertura["conteos"]["conciliados"], 0)

    def test_el_empate_no_depende_del_orden_de_lectura(self):
        directo = conciliar(self.banco, self.libro, self.cfg, [])
        inverso = conciliar(list(reversed(self.banco)), list(reversed(self.libro)),
                            self.cfg, [])
        self.assertEqual(directo.clasificacion, inverso.clasificacion)
        self.assertEqual(directo.ambiguos, inverso.ambiguos)

    def test_sin_empate_el_grupo_si_se_forma(self):
        """Control negativo: quitada la duplicación, queda un único grupo 1:N."""
        libro = [m for m in self.libro if m.id in ("L-40A", "L-60A")]
        r = conciliar(self.banco, libro, self.cfg, [])
        self.assertEqual(len(r.coincidencias), 1)
        grupo = r.coincidencias[0]
        self.assertEqual(grupo.tipo, "grupo_1_a_n")
        self.assertEqual(grupo.ids_banco, ["B-100"])
        self.assertEqual(sorted(grupo.ids_contables), ["L-40A", "L-60A"])
        self.assertEqual(grupo.diferencia, Decimal("0.00"))
        self.assertTrue(grupo.requiere_revision)
        self.assertEqual(r.ambiguos, {})

    def test_un_grupo_disjunto_no_estorba_al_otro(self):
        """Dos grupos que no se disputan ninguna fila no son un empate."""
        banco = [self._mov("B-100", "banco", "100.00"),
                 self._mov("B-200", "banco", "70.00", ref="REF-OTRA")]
        libro = [self._mov("L-40A", "contabilidad", "40.00"),
                 self._mov("L-60A", "contabilidad", "60.00"),
                 self._mov("L-30X", "contabilidad", "30.00", ref="REF-OTRA"),
                 self._mov("L-40X", "contabilidad", "40.00", ref="REF-OTRA")]
        r = conciliar(banco, libro, self.cfg, [])
        self.assertEqual(r.ambiguos, {})
        self.assertEqual(len(r.coincidencias), 2)
        self.assertEqual({c.tipo for c in r.coincidencias}, {"grupo_1_a_n"})

    def test_el_empate_separa_monedas(self):
        """Un 40+60 en otra moneda no compite: la moneda nunca se mezcla."""
        libro = [
            self._mov("L-40A", "contabilidad", "40.00"),
            self._mov("L-60A", "contabilidad", "60.00"),
            self._mov("L-40U", "contabilidad", "40.00", moneda="USD"),
            self._mov("L-60U", "contabilidad", "60.00", moneda="USD"),
        ]
        r = conciliar(self.banco, libro, self.cfg, [])
        self.assertEqual(len(r.coincidencias), 1)
        self.assertEqual(sorted(r.coincidencias[0].ids_contables), ["L-40A", "L-60A"])
        self.assertEqual(r.coincidencias[0].moneda, "COP")
        self.assertEqual(r.clasificacion["L-40U"], "pendiente")


class PruebaBusquedaAcotadaInconclusa(unittest.TestCase):
    """Referencia con 20+20 filas: la búsqueda de grupos supera el límite de
    combinaciones antes de poder afirmar nada.

    Objetivo posauditoría: cuando `_buscar_grupos_candidatos` se trunca sin
    haber hallado ninguna candidata, las filas libres de esa referencia no
    pueden caer en "pendiente" como si la ausencia de pareja estuviera
    demostrada. Deben quedar en revisión humana (ambiguas), con evidencia que
    diga honestamente que la búsqueda quedó inconclusa.
    """

    def _mov(self, mid, lado, importe, ref, cuenta="BANCO-900", moneda="COP"):
        return Movimiento(
            id=mid, lado=lado, cuenta=cuenta,
            fecha=date(2026, 7, 10), fecha_valor=date(2026, 7, 10),
            importe=Decimal(importe), moneda=moneda, referencia=ref,
            descripcion="pago consolidado", tipo="transferencia",
            contraparte="ACME", origen="prueba", sha256_fuente="0" * 64,
        )

    def _escenario_sin_candidata(self, ref, cuenta="BANCO-900", moneda="COP", prefijo="B-", prefijo_l="L-"):
        # Potencias de dos: la suma de cualquier subconjunto de 2 a 4 filas es
        # única y como máximo 2^19+2^18+2^17+2^16 = 983.040. Los importes
        # contables (10.000.000+i) están muy por encima de ese techo, así que
        # ninguna combinación de ningún tamaño puede sumar igual jamás.
        banco = [self._mov(f"{prefijo}{i:04d}", "banco", str(2 ** i), ref, cuenta, moneda)
                 for i in range(20)]
        libro = [self._mov(f"{prefijo_l}{i:04d}", "contabilidad", str(10_000_000 + i), ref, cuenta, moneda)
                 for i in range(20)]
        return banco, libro

    def _grupo_claro(self, ref, cuenta, moneda, prefijo_b, prefijo_l):
        # 40 + 60 = 30 + 70: único grupo N:N posible, sin ambigüedad.
        banco = [
            self._mov(f"{prefijo_b}-01", "banco", "40", ref, cuenta, moneda),
            self._mov(f"{prefijo_b}-02", "banco", "60", ref, cuenta, moneda),
        ]
        libro = [
            self._mov(f"{prefijo_l}-01", "contabilidad", "30", ref, cuenta, moneda),
            self._mov(f"{prefijo_l}-02", "contabilidad", "70", ref, cuenta, moneda),
        ]
        return banco, libro

    def test_truncamiento_sin_candidata_no_se_clasifica_pendiente(self):
        banco, libro = self._escenario_sin_candidata("REF-INCONCLUSA-A")
        inicio = time.perf_counter()
        r = conciliar(banco, libro, cfg(), [])
        transcurrido = time.perf_counter() - inicio

        self.assertEqual(r.coincidencias, [], "no debe confirmarse ninguna coincidencia automática")
        self.assertEqual(r.pendientes, {}, "ninguna fila afectada debe quedar como pendiente ordinario")
        todas = {m.id for m in banco} | {m.id for m in libro}
        self.assertEqual(set(r.clasificacion), todas)
        for mid in todas:
            self.assertEqual(r.clasificacion[mid], "ambiguo", mid)

        # conservación de filas y no reutilización
        self.assertEqual(len(r.clasificacion), 40)
        self.assertEqual(verificar_invariantes(r, banco, libro), [])

        reglas = {dato["regla"] for dato in r.ambiguos.values()}
        self.assertEqual(reglas, {"R6_busqueda_acotada_inconclusa"})
        for mid, dato in r.ambiguos.items():
            self.assertEqual(dato["referencia"], "REF-INCONCLUSA-A")
            self.assertEqual(dato["cuenta"], "BANCO-900")
            self.assertEqual(dato["moneda"], "COP")
            self.assertEqual(dato["limite_combinaciones"], MAX_COMBINACIONES_EXAMINADAS)
            self.assertGreaterEqual(len(dato["candidatos"]), 2, mid)
            self.assertNotIn(mid, dato["candidatos"])
            self.assertIn(str(MAX_COMBINACIONES_EXAMINADAS), dato["motivo"])
            self.assertIn("persona", dato["motivo"])

        self.assertLess(transcurrido, 15.0, f"la búsqueda truncada tardó {transcurrido:.2f}s")

    def test_truncamiento_sin_candidata_es_invariante_al_orden(self):
        banco, libro = self._escenario_sin_candidata("REF-INCONCLUSA-A2")
        directo = conciliar(banco, libro, cfg(), [])
        inverso = conciliar(list(reversed(banco)), list(reversed(libro)), cfg(), [])
        self.assertEqual(directo.clasificacion, inverso.clasificacion)
        self.assertEqual(set(directo.ambiguos), set(inverso.ambiguos))
        for mid in directo.ambiguos:
            self.assertEqual(directo.ambiguos[mid]["regla"], inverso.ambiguos[mid]["regla"])

    def test_truncamiento_tras_hallar_candidata_tampoco_la_confirma(self):
        """La primera combinación examinada sí suma igual, pero la búsqueda del
        resto de la referencia se trunca: tampoco se confirma automáticamente.
        """
        ref = "REF-INCONCLUSA-B"
        banco = [self._mov(f"B-{i:04d}", "banco", str(2 ** i), ref) for i in range(20)]
        libro = []
        for i in range(20):
            importe = "1.50" if i in (0, 1) else str(10_000_000 + i)
            libro.append(self._mov(f"L-{i:04d}", "contabilidad", importe, ref))

        r = conciliar(banco, libro, cfg(), [])

        self.assertEqual(r.coincidencias, [], "una candidata hallada bajo truncamiento no puede confirmarse sola")
        todas = {m.id for m in banco} | {m.id for m in libro}
        self.assertEqual(set(r.clasificacion), todas)
        for mid in todas:
            self.assertEqual(r.clasificacion[mid], "ambiguo", mid)
        self.assertEqual(len(r.clasificacion), 40)
        self.assertEqual(verificar_invariantes(r, banco, libro), [])

        reglas = {dato["regla"] for dato in r.ambiguos.values()}
        self.assertTrue(reglas & {"R5_empate_equivalente", "R6_busqueda_acotada_inconclusa"})
        self.assertTrue(
            any(str(MAX_COMBINACIONES_EXAMINADAS) in dato["motivo"] for dato in r.ambiguos.values()),
            "la evidencia debe explicar que la búsqueda se truncó",
        )

    # -- partición exacta referencia + cuenta + moneda ----------------------
    # Objetivo posauditoría: una partición (referencia, cuenta, moneda) que
    # agota el límite jamás debe volver ambiguas filas de otra cuenta u otra
    # moneda que comparten solo la referencia, ni impedir que otra partición
    # forme su propia coincidencia.

    def test_a_separacion_por_moneda(self):
        ref = "REF-COMPARTIDA-MONEDA"
        banco_cop, libro_cop = self._escenario_sin_candidata(
            ref, cuenta="A-CROWDED", moneda="COP", prefijo="B-COP-", prefijo_l="L-COP-")
        banco_usd, libro_usd = self._grupo_claro(
            ref, cuenta="A-CROWDED", moneda="USD", prefijo_b="B-USD", prefijo_l="L-USD")

        banco = banco_cop + banco_usd
        libro = libro_cop + libro_usd
        inicio = time.perf_counter()
        r = conciliar(banco, libro, cfg(), [])
        transcurrido = time.perf_counter() - inicio

        # Las 40 filas COP concurridas quedan inconclusas.
        for m in banco_cop + libro_cop:
            self.assertEqual(r.clasificacion[m.id], "ambiguo", m.id)
            dato = r.ambiguos[m.id]
            self.assertEqual(dato["regla"], "R6_busqueda_acotada_inconclusa")
            self.assertEqual(dato["moneda"], "COP")
            self.assertEqual(dato["cuenta"], "A-CROWDED")
            # Ninguna fila USD aparece entre los candidatos COP.
            self.assertTrue(all(c.startswith(("B-COP-", "L-COP-")) for c in dato["candidatos"]))

        # Las cuatro USD forman exactamente un grupo N:N, sin ambigüedad.
        grupos_usd = [c for c in r.coincidencias if c.moneda == "USD"]
        self.assertEqual(len(grupos_usd), 1)
        grupo = grupos_usd[0]
        self.assertEqual(grupo.tipo, "grupo_n_a_n")
        self.assertEqual(sorted(grupo.ids_banco), ["B-USD-01", "B-USD-02"])
        self.assertEqual(sorted(grupo.ids_contables), ["L-USD-01", "L-USD-02"])
        self.assertTrue(grupo.requiere_revision)
        for mid in grupo.ids_banco + grupo.ids_contables:
            self.assertNotIn(mid, r.ambiguos)

        # Conservación total y sin reutilización.
        todas = {m.id for m in banco} | {m.id for m in libro}
        self.assertEqual(set(r.clasificacion), todas)
        self.assertEqual(len(r.clasificacion), 44)
        self.assertEqual(verificar_invariantes(r, banco, libro), [])
        self.assertLess(transcurrido, 15.0, f"la búsqueda truncada tardó {transcurrido:.2f}s")

    def test_b_separacion_por_cuenta(self):
        ref = "REF-COMPARTIDA-CUENTA"
        banco_crowded, libro_crowded = self._escenario_sin_candidata(
            ref, cuenta="A-CROWDED", moneda="COP", prefijo="B-CRW-", prefijo_l="L-CRW-")
        banco_clear, libro_clear = self._grupo_claro(
            ref, cuenta="Z-CLEAR", moneda="COP", prefijo_b="B-CLR", prefijo_l="L-CLR")

        banco = banco_crowded + banco_clear
        libro = libro_crowded + libro_clear
        r = conciliar(banco, libro, cfg(), [])

        # Únicamente A-CROWDED queda inconclusa.
        for m in banco_crowded + libro_crowded:
            self.assertEqual(r.clasificacion[m.id], "ambiguo", m.id)
            dato = r.ambiguos[m.id]
            self.assertEqual(dato["regla"], "R6_busqueda_acotada_inconclusa")
            self.assertEqual(dato["cuenta"], "A-CROWDED")
            self.assertTrue(all(c.startswith(("B-CRW-", "L-CRW-")) for c in dato["candidatos"]))

        # Z-CLEAR se procesa normalmente y forma su grupo N:N.
        grupos_clear = [c for c in r.coincidencias if c.cuenta == "Z-CLEAR"]
        self.assertEqual(len(grupos_clear), 1)
        grupo = grupos_clear[0]
        self.assertEqual(grupo.tipo, "grupo_n_a_n")
        self.assertEqual(sorted(grupo.ids_banco), ["B-CLR-01", "B-CLR-02"])
        self.assertEqual(sorted(grupo.ids_contables), ["L-CLR-01", "L-CLR-02"])

        todas = {m.id for m in banco} | {m.id for m in libro}
        self.assertEqual(set(r.clasificacion), todas)
        self.assertEqual(verificar_invariantes(r, banco, libro), [])

    def test_c_determinismo_de_la_particion(self):
        ref = "REF-COMPARTIDA-DET"
        banco_crowded, libro_crowded = self._escenario_sin_candidata(
            ref, cuenta="A-CROWDED", moneda="COP", prefijo="B-CRW-", prefijo_l="L-CRW-")
        banco_clear, libro_clear = self._grupo_claro(
            ref, cuenta="Z-CLEAR", moneda="COP", prefijo_b="B-CLR", prefijo_l="L-CLR")

        banco = banco_crowded + banco_clear
        libro = libro_crowded + libro_clear
        directo = conciliar(banco, libro, cfg(), [])
        inverso = conciliar(list(reversed(banco)), list(reversed(libro)), cfg(), [])

        self.assertEqual(directo.clasificacion, inverso.clasificacion)
        self.assertEqual(set(directo.ambiguos), set(inverso.ambiguos))
        for mid in directo.ambiguos:
            self.assertEqual(directo.ambiguos[mid]["regla"], inverso.ambiguos[mid]["regla"])
        grupos_directo = {tuple(sorted(c.ids_banco + c.ids_contables)) for c in directo.coincidencias}
        grupos_inverso = {tuple(sorted(c.ids_banco + c.ids_contables)) for c in inverso.coincidencias}
        self.assertEqual(grupos_directo, grupos_inverso)

    def test_d_truncamiento_con_candidata_no_bloquea_otra_particion(self):
        ref = "REF-COMPARTIDA-D"
        banco_a = [self._mov(f"B-A-{i:04d}", "banco", str(2 ** i), ref, "A-CROWDED", "COP")
                   for i in range(20)]
        libro_a = []
        for i in range(20):
            importe = "1.50" if i in (0, 1) else str(10_000_000 + i)
            libro_a.append(self._mov(f"L-A-{i:04d}", "contabilidad", importe, ref, "A-CROWDED", "COP"))
        banco_b, libro_b = self._grupo_claro(ref, cuenta="Z-CLEAR", moneda="COP",
                                              prefijo_b="B-B", prefijo_l="L-B")

        banco = banco_a + banco_b
        libro = libro_a + libro_b
        r = conciliar(banco, libro, cfg(), [])

        # La partición A-CROWDED, aunque halló una candidata, no se confirma
        # automáticamente porque la búsqueda del resto se truncó.
        for m in banco_a + libro_a:
            self.assertEqual(r.clasificacion[m.id], "ambiguo", m.id)
        ids_a = {m.id for m in banco_a + libro_a}
        for c in r.coincidencias:
            self.assertFalse(set(c.ids_banco + c.ids_contables) & ids_a,
                              "la partición truncada no puede confirmar coincidencias")

        # La partición independiente Z-CLEAR sí continúa y forma su grupo.
        grupos_b = [c for c in r.coincidencias if c.cuenta == "Z-CLEAR"]
        self.assertEqual(len(grupos_b), 1)
        self.assertEqual(sorted(grupos_b[0].ids_banco), ["B-B-01", "B-B-02"])
        self.assertEqual(sorted(grupos_b[0].ids_contables), ["L-B-01", "L-B-02"])

        self.assertEqual(verificar_invariantes(r, banco, libro), [])

    def test_e_invariantes_en_escenario_mixto(self):
        """Tres particiones con la misma referencia: una se trunca, dos son
        claras (una por moneda distinta, otra por cuenta distinta). Verifica
        conservación, no reutilización, separación y explicación completa.
        """
        ref = "REF-COMPARTIDA-E"
        banco_crowded, libro_crowded = self._escenario_sin_candidata(
            ref, cuenta="A-CROWDED", moneda="COP", prefijo="B-CRW-", prefijo_l="L-CRW-")
        banco_usd, libro_usd = self._grupo_claro(
            ref, cuenta="A-CROWDED", moneda="USD", prefijo_b="B-USD", prefijo_l="L-USD")
        banco_clear, libro_clear = self._grupo_claro(
            ref, cuenta="Z-CLEAR", moneda="COP", prefijo_b="B-CLR", prefijo_l="L-CLR")

        banco = banco_crowded + banco_usd + banco_clear
        libro = libro_crowded + libro_usd + libro_clear
        inicio = time.perf_counter()
        r = conciliar(banco, libro, cfg(), [])
        transcurrido = time.perf_counter() - inicio

        # Conservación total.
        todas = {m.id for m in banco} | {m.id for m in libro}
        self.assertEqual(set(r.clasificacion), todas)
        self.assertEqual(len(r.clasificacion), len(todas))
        self.assertEqual(verificar_invariantes(r, banco, libro), [])

        # No reutilización: ninguna fila aparece en más de un grupo ni en
        # ambiguos y coincidencias a la vez (ya cubierto por invariantes,
        # se reafirma explícitamente aquí).
        en_grupo = {mid for c in r.coincidencias for mid in c.ids_banco + c.ids_contables}
        self.assertEqual(en_grupo & set(r.ambiguos), set())

        # Separación por moneda y por cuenta: cero coincidencias automáticas
        # dentro de la partición truncada (A-CROWDED, COP).
        ids_crowded = {m.id for m in banco_crowded + libro_crowded}
        self.assertEqual(en_grupo & ids_crowded, set())
        for mid in ids_crowded:
            self.assertEqual(r.clasificacion[mid], "ambiguo")
            self.assertEqual(r.ambiguos[mid]["regla"], "R6_busqueda_acotada_inconclusa")
            self.assertEqual(r.ambiguos[mid]["limite_combinaciones"], MAX_COMBINACIONES_EXAMINADAS)
            self.assertIn(str(MAX_COMBINACIONES_EXAMINADAS), r.ambiguos[mid]["motivo"])
            self.assertIn("persona", r.ambiguos[mid]["motivo"])

        # Las otras dos particiones forman sus grupos N:N de forma independiente.
        self.assertEqual(len(r.coincidencias), 2)
        cuentas_monedas = {(c.cuenta, c.moneda) for c in r.coincidencias}
        self.assertEqual(cuentas_monedas, {("A-CROWDED", "USD"), ("Z-CLEAR", "COP")})

        self.assertLess(transcurrido, 20.0, f"el escenario mixto tardó {transcurrido:.2f}s")


if __name__ == "__main__":
    unittest.main()
