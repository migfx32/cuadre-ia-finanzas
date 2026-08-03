"""Facturas y soportes: estado esperado, aritmética recalculada y límites DIAN."""

from __future__ import annotations

import unittest
from decimal import Decimal

from tests.apoyo import BaseCuadre, filas_crudas

from cuadre.config import DIR_SOPORTES
from cuadre.domain.invoices import ESTADOS_QUE_EXIGEN_PERSONA, _entero
from cuadre.ingest import sha256_archivo


class PruebaFacturas(BaseCuadre):

    def setUp(self):
        self.por_id = {f.invoice_id: f for f in self.servicio.facturas}

    def test_se_evaluan_todas_las_facturas(self):
        self.assertEqual(len(self.servicio.facturas), self.oraculo["invoices"]["total_rows"])
        self.assertEqual(len(self.por_id), len(self.servicio.facturas))

    def test_estado_primario_coincide_con_el_oraculo(self):
        esperados = self.oraculo["invoices"]["expected_primary_state"]
        obtenidos = {i: f.estado_primario for i, f in self.por_id.items()}
        self.assertEqual(obtenidos, esperados)

    def test_toda_factura_no_completa_exige_persona(self):
        for f in self.servicio.facturas:
            if f.estado_primario == "completo":
                continue
            self.assertIn(f.estado_primario, ESTADOS_QUE_EXIGEN_PERSONA)
            self.assertTrue(f.requiere_revision, f.invoice_id)
            self.assertTrue(f.alertas, f"{f.invoice_id} sin alerta que lo justifique")

    def test_cada_alerta_lleva_evidencia_y_mensaje(self):
        for f in self.servicio.facturas:
            for a in f.alertas:
                self.assertTrue(a.mensaje.strip(), f.invoice_id)
                self.assertIn(a.severidad, ("critica", "alta", "media", "informativa"))
                self.assertTrue(a.evidencia, f"{f.invoice_id}/{a.codigo} sin evidencia")

    # -- aritmética --------------------------------------------------------

    def test_la_aritmetica_se_recalcula_desde_el_csv(self):
        """El motor no puede aceptar el total declarado sin comprobarlo."""
        for cruda in filas_crudas("invoices.csv"):
            fid = cruda["invoice_id"]
            cantidad = Decimal(cruda["quantity"])
            precio = Decimal(cruda["unit_price"])
            tasa = Decimal(cruda["tax_rate"])
            subtotal = (cantidad * precio).quantize(Decimal("0.01"))
            impuesto = (subtotal * tasa).quantize(Decimal("0.01"))
            total = subtotal + impuesto

            aritmetica = self.por_id[fid].comparacion["aritmetica"]
            self.assertEqual(aritmetica["subtotal_recalculado"], f"{subtotal}", fid)
            self.assertEqual(aritmetica["impuesto_recalculado"], f"{impuesto}", fid)
            self.assertEqual(aritmetica["total_recalculado"], f"{total}", fid)
            self.assertEqual(
                aritmetica["cuadra"],
                Decimal(cruda["total"]) == total and Decimal(cruda["subtotal"]) == subtotal,
                fid,
            )

    def test_las_monedas_de_la_factura_no_se_convierten(self):
        crudas = {c["invoice_id"]: c["currency"] for c in filas_crudas("invoices.csv")}
        for fid, f in self.por_id.items():
            self.assertEqual(f.comparacion["moneda"], crudas[fid])

    # -- casos diseñados ---------------------------------------------------

    def test_el_duplicado_apunta_a_la_factura_original(self):
        duplicada = next(f for f in self.servicio.facturas
                         if f.estado_primario == "duplicado")
        alerta = next(a for a in duplicada.alertas if a.codigo == "duplicado")
        self.assertTrue(alerta.evidencia, "el duplicado debe señalar contra qué duplica")
        texto = f"{alerta.mensaje} {alerta.evidencia}"
        self.assertRegex(texto, r"INV-\d{3}")

    def test_la_factura_sin_pedido_no_inventa_pedido(self):
        f = self.por_id["INV-009"]
        self.assertEqual(f.estado_primario, "sin_pedido")
        self.assertIn(f.comparacion.get("po_id") or "", ("", None))
        self.assertIsNone(f.comparacion.get("cantidad_pedida"))

    def test_la_factura_sin_soporte_lo_declara(self):
        f = self.por_id["INV-007"]
        self.assertEqual(f.estado_primario, "sin_soporte")
        self.assertFalse(f.comparacion.get("soporte"))

    def test_el_soporte_presente_conserva_la_huella_del_archivo(self):
        """La huella del soporte debe reproducir el archivo real, byte a byte."""
        declaradas = {s["support_id"]: s for s in filas_crudas("supports.csv")}
        con_soporte = [f for f in self.servicio.facturas if f.comparacion.get("soporte")]
        self.assertGreaterEqual(len(con_soporte), 10)
        for f in con_soporte:
            soporte = f.comparacion["soporte"]
            fila = declaradas[soporte["support_id"]]
            self.assertEqual(soporte["sha256"], fila["sha256"], f.invoice_id)
            ruta = DIR_SOPORTES / fila["file_name"]
            self.assertTrue(ruta.exists(), f"falta el soporte {ruta.name}")
            self.assertEqual(sha256_archivo(ruta), fila["sha256"],
                             f"{ruta.name} no coincide con su huella declarada")

    # -- límites DIAN ------------------------------------------------------

    def test_dian_es_simulado_y_no_acredita_cumplimiento(self):
        for f in self.servicio.facturas:
            self.assertIn("estado_simulado", f.dian, f.invoice_id)
            self.assertFalse(f.dian.get("acredita_cumplimiento_tributario", True),
                             f.invoice_id)
            self.assertFalse(f.dian.get("cufe_calculado", True), f.invoice_id)
            self.assertIn("simulad", str(f.dian.get("aviso", "")).lower(), f.invoice_id)

    def test_el_estado_dian_se_copia_del_csv_sin_interpretarlo(self):
        crudas = {c["invoice_id"]: c["dian_status"] for c in filas_crudas("invoices.csv")}
        for fid, f in self.por_id.items():
            self.assertEqual(f.dian["estado_simulado"], crudas[fid])

    def test_toda_factura_declara_regla_y_huellas(self):
        for f in self.servicio.facturas:
            self.assertEqual(f.version_regla, self.cfg.version_reglas)
            self.assertTrue(f.huellas, f"{f.invoice_id} sin huellas de origen")


class PruebaCantidadesEnterasDeFactura(unittest.TestCase):
    """`quantity` de facturas, pedidos y recepciones es entero por contrato."""

    def test_una_cantidad_fraccionaria_no_se_trunca_en_silencio(self):
        for crudo in ("1.5", "2.999", "0.5"):
            with self.assertRaises(ValueError, msg=crudo) as ctx:
                _entero(crudo, "quantity")
            mensaje = str(ctx.exception)
            self.assertIn("enteras", mensaje)
            self.assertIn("No se redondea ni se trunca", mensaje)

    def test_un_decimal_de_valor_entero_se_acepta(self):
        self.assertEqual(_entero("4.00", "quantity"), 4)
        self.assertEqual(_entero(" 12 ", "quantity"), 12)

    def test_la_cantidad_ausente_o_no_numerica_se_distingue(self):
        with self.assertRaises(ValueError) as ausente:
            _entero("", "quantity")
        self.assertIn("ausente", str(ausente.exception))
        with self.assertRaises(ValueError) as texto:
            _entero("tres", "quantity")
        self.assertIn("no numérica", str(texto.exception))

    def test_las_cantidades_del_escenario_son_todas_enteras(self):
        """El rechazo no se demuestra sobre datos alterados: se comprueba que
        los CSV oficiales cumplen el contrato tal como están."""
        for archivo in ("invoices.csv", "purchase_orders.csv", "receipts.csv"):
            for fila in filas_crudas(archivo):
                crudo = (fila.get("quantity") or "").strip()
                if crudo == "":
                    continue
                self.assertEqual(_entero(crudo, "quantity"), int(Decimal(crudo)),
                                 f"{archivo}: {crudo!r}")


if __name__ == "__main__":
    unittest.main()
