"""Reposición: cifras contra el oráculo, tránsito recalculado y simulador sin efectos.

La comprobación central de este archivo no es aritmética sino de autoridad: por
mucho que se mueva el simulador, el sistema no crea ninguna orden de compra.
"""

from __future__ import annotations

import unittest
from decimal import Decimal

from tests.apoyo import BaseCuadre, cfg, filas_crudas, fuentes

from cuadre.domain.replenishment import (
    ACCION_MAXIMA, ESTADOS_PO_EN_TRANSITO, LIMITES_SIMULADOR, _entero,
    calcular_reposicion, calcular_transito, comparar_escenarios,
)


class PruebaReposicion(BaseCuadre):

    def setUp(self):
        self.por_sku = {s.sku: s for s in self.servicio.sugerencias}
        self.esperado = self.oraculo["replenishment"]

    def test_se_evalua_cada_sku_del_inventario(self):
        skus_csv = {f["sku"] for f in filas_crudas("inventory.csv")}
        self.assertEqual(set(self.por_sku), skus_csv)
        self.assertEqual(set(self.por_sku), set(self.esperado))

    def test_cifras_por_sku_coinciden_con_el_oraculo(self):
        equivalencias = {
            "average_daily_demand": "demanda_diaria",
            "in_transit": "en_transito",
            "inventory_position": "posicion_inventario",
            "reorder_point": "punto_reorden",
            "target_inventory": "inventario_objetivo",
            "suggestion": "cantidad_sugerida",
            "estimated_cost": "costo_estimado",
        }
        for sku, esperado in self.esperado.items():
            sugerencia = self.por_sku[sku]
            self.assertEqual(sugerencia.estado, esperado["status"], sku)
            for clave_oraculo, clave_motor in equivalencias.items():
                if clave_oraculo not in esperado:
                    continue
                valor_esperado = esperado[clave_oraculo]
                obtenido = sugerencia.detalle.get(clave_motor)
                if valor_esperado is None:
                    self.assertIsNone(obtenido, f"{sku}/{clave_motor}")
                else:
                    self.assertEqual(
                        str(obtenido), str(valor_esperado),
                        f"{sku}/{clave_motor}: {obtenido!r} ≠ {valor_esperado!r}")

    def test_el_transito_se_recalcula_desde_pedidos_y_recepciones(self):
        """En tránsito = pedido en PO abiertos/parciales − recibido contra ese PO."""
        recibido = {}
        for r in filas_crudas("receipts.csv"):
            recibido[r["po_id"]] = recibido.get(r["po_id"], 0) + int(r["quantity"])
        esperado = {}
        for po in filas_crudas("purchase_orders.csv"):
            if po["status"] not in ESTADOS_PO_EN_TRANSITO:
                continue
            pendiente = int(po["quantity"]) - recibido.get(po["po_id"], 0)
            if pendiente > 0:
                esperado[po["sku"]] = esperado.get(po["sku"], 0) + pendiente

        transito, _desglose = calcular_transito(fuentes())
        for sku in set(esperado) | set(transito):
            self.assertEqual(transito.get(sku, 0), esperado.get(sku, 0), sku)
            if sku in self.esperado and "in_transit" in self.esperado[sku]:
                self.assertEqual(transito.get(sku, 0), self.esperado[sku]["in_transit"], sku)

    def test_la_demanda_diaria_sale_de_la_ventana_declarada(self):
        for sku, sugerencia in self.por_sku.items():
            if sugerencia.estado == "sin_politica":
                continue
            ventana = sugerencia.evidencia["ventana_demanda"]
            total = sum(int(f["quantity"]) for f in filas_crudas("demand.csv")
                        if f["sku"] == sku)
            self.assertEqual(ventana["demanda_total"], total, sku)
            calculada = Decimal(ventana["demanda_total"]) / Decimal(ventana["dias_con_datos"])
            self.assertEqual(Decimal(sugerencia.detalle["demanda_diaria"]), calculada, sku)

    def test_sin_politica_no_se_infiere_nada(self):
        sin_politica = [s for s in self.servicio.sugerencias if s.estado == "sin_politica"]
        self.assertTrue(sin_politica, "el escenario incluye un SKU sin política")
        for s in sin_politica:
            self.assertIsNone(s.detalle.get("cantidad_sugerida"), s.sku)
            self.assertIsNone(s.version_politica, s.sku)
            self.assertIn("negativa_segura", s.evidencia, s.sku)
            self.assertTrue(s.requiere_revision, s.sku)

    def test_toda_sugerencia_muestra_su_formula_y_su_politica(self):
        for s in self.servicio.sugerencias:
            self.assertTrue(s.formula, s.sku)
            self.assertTrue(s.evidencia.get("huellas"), f"{s.sku} sin huellas de origen")
            if s.estado != "sin_politica":
                self.assertEqual(s.version_politica,
                                 s.evidencia["politica"]["version"], s.sku)

    # -- autoridad ---------------------------------------------------------

    def test_ninguna_sugerencia_crea_una_orden(self):
        for s in self.servicio.sugerencias:
            datos = s.a_json()
            self.assertFalse(datos["crea_orden"], s.sku)
            self.assertEqual(datos["accion_maxima"], ACCION_MAXIMA, s.sku)
            self.assertTrue(s.requiere_revision, s.sku)

    def test_el_simulador_no_altera_el_caso_base(self):
        antes = {s.sku: s.a_json() for s in self.servicio.sugerencias}
        comparacion = self.servicio.escenario_pedidos("ana", demanda_pct=50,
                                                      plazo_dias_extra=15)
        despues = {s.sku: s.a_json() for s in self.servicio.sugerencias}
        self.assertEqual(antes, despues, "el simulador tocó el caso base")
        self.assertTrue(comparacion["caso_base_sin_cambios"])
        self.assertTrue(comparacion["base_intacta_tras_simular"])
        self.assertFalse(comparacion["persistido"])
        self.assertEqual(comparacion["ordenes_creadas"], 0)

    def test_el_escenario_extremo_cambia_al_menos_una_sugerencia(self):
        """Si nada cambiara, la simulación no demostraría nada."""
        comparacion = self.servicio.escenario_pedidos("ana", demanda_pct=50,
                                                      plazo_dias_extra=15)
        self.assertTrue(any(f["cambia"] for f in comparacion["filas"]))
        for fila in comparacion["filas"]:
            base = self.por_sku[fila["sku"]]
            self.assertEqual(fila["base"]["cantidad"],
                             base.detalle.get("cantidad_sugerida"), fila["sku"])
            self.assertEqual(fila["base"]["estado"], base.estado, fila["sku"])

    def test_el_simulador_rechaza_valores_fuera_de_limite(self):
        fuera = [
            {"demanda_pct": LIMITES_SIMULADOR["demanda_pct_max"] + 1, "plazo_dias_extra": 0},
            {"demanda_pct": LIMITES_SIMULADOR["demanda_pct_min"] - 1, "plazo_dias_extra": 0},
            {"demanda_pct": 0, "plazo_dias_extra": LIMITES_SIMULADOR["plazo_dias_extra_max"] + 1},
            {"demanda_pct": 0, "plazo_dias_extra": -1},
        ]
        for escenario in fuera:
            with self.assertRaises(ValueError, msg=str(escenario)):
                comparar_escenarios(fuentes(), cfg(), escenario)

    def test_el_calculo_base_es_deterministico(self):
        primero = {s.sku: s.a_json() for s in calcular_reposicion(fuentes(), cfg())}
        segundo = {s.sku: s.a_json() for s in calcular_reposicion(fuentes(), cfg())}
        self.assertEqual(primero, segundo)


class PruebaCantidadesEnteras(unittest.TestCase):
    """El contrato declara unidades enteras; `1.5` no es `1`."""

    def test_una_cantidad_fraccionaria_se_rechaza(self):
        for crudo in ("1.5", "0.5", "-2.25", "10.001"):
            with self.assertRaises(ValueError, msg=crudo) as ctx:
                _entero(crudo, "quantity")
            self.assertIn("enteras", str(ctx.exception))
            self.assertIn(crudo, str(ctx.exception))

    def test_un_decimal_de_valor_entero_sigue_siendo_valido(self):
        self.assertEqual(_entero("10.00", "quantity"), 10)
        self.assertEqual(_entero("  7 ", "quantity"), 7)
        self.assertEqual(_entero("-3.0", "quantity"), -3)

    def test_un_valor_no_numerico_se_rechaza_con_su_campo(self):
        with self.assertRaises(ValueError) as ctx:
            _entero("dos", "on_hand")
        self.assertIn("on_hand", str(ctx.exception))

    def test_el_ausente_conserva_su_comportamiento(self):
        self.assertEqual(_entero("", "order_multiple", defecto=0), 0)
        with self.assertRaises(ValueError):
            _entero("", "on_hand")

    def test_el_simulador_rechaza_dias_fraccionarios(self):
        with self.assertRaises(ValueError) as ctx:
            comparar_escenarios(fuentes(), cfg(),
                                {"demanda_pct": 0, "plazo_dias_extra": 1.5})
        self.assertIn("plazo_dias_extra", str(ctx.exception))
        self.assertIn("enteras", str(ctx.exception))
        # Y un entero dentro de rango sigue simulando con normalidad.
        salida = comparar_escenarios(fuentes(), cfg(),
                                     {"demanda_pct": 0, "plazo_dias_extra": 2})
        self.assertEqual(salida["escenario"]["plazo_dias_extra"], 2)


if __name__ == "__main__":
    unittest.main()
