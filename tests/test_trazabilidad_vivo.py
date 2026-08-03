"""Trazabilidad de una cifra e importación en vivo.

La importación en vivo es el momento más delicado de la demostración: entra un
lote nuevo y nada de lo anterior puede perderse, reescribirse ni renumerarse.
"""

from __future__ import annotations

import unittest

from tests.apoyo import BaseCuadre, desmontar, servicio_aislado

from cuadre.config import DIR_PRUEBA_VIVO
from cuadre.services import ErrorServicio


class PruebaTrazabilidad(BaseCuadre):

    def test_se_traza_un_movimiento_hasta_su_archivo(self):
        traza = self.servicio.trazar("B-001")
        self.assertEqual(traza["identificador"], "B-001")
        self.assertTrue(traza["encontrado"])
        pasos = traza["cadena"]
        self.assertEqual(len(pasos), 5)
        self.assertEqual([p["paso"][:2] for p in pasos],
                         ["1.", "2.", "3.", "4.", "5."])
        for paso in pasos:
            self.assertTrue(paso["detalle"], paso["paso"])
            self.assertTrue(paso["valor"], paso["paso"])

        # El paso «fuente» debe llevar al archivo real y a su huella.
        fuente = pasos[1]
        self.assertIn("bank.csv", fuente["detalle"])
        self.assertEqual(fuente["valor"], self.servicio.fuentes["bank"].sha256)
        # Y la última decisión debe estar sellada en la cadena.
        self.assertTrue(traza["eventos"])
        self.assertTrue(traza["verificacion_cadena"]["valida"])

    def test_se_traza_cada_familia_de_entidad(self):
        candidatos = [
            self.servicio.movimientos[0].id,
            self.resultado.coincidencias[0].match_id,
            self.servicio.facturas[0].invoice_id,
            self.servicio.sugerencias[0].sku,
            sorted(self.servicio.expedientes)[0],
        ]
        for identificador in candidatos:
            traza = self.servicio.trazar(identificador)
            self.assertTrue(traza["encontrado"], identificador)
            self.assertTrue(traza["cadena"], identificador)

    def test_un_identificador_inexistente_no_inventa_traza(self):
        traza = self.servicio.trazar("NO-EXISTE-999")
        self.assertFalse(traza["encontrado"])
        self.assertFalse(traza.get("cadena"))

    def test_la_traza_recoge_los_eventos_sellados(self):
        mid = next(c.match_id for c in self.resultado.coincidencias if c.requiere_revision)
        self.servicio.revisar_coincidencia("ana", mid, "proponer", motivo="propuesta trazable")
        traza = self.servicio.trazar(mid)
        self.assertTrue(traza["eventos"], "la traza debe mostrar la decisión sellada")
        self.assertTrue(any(e["motivo"] == "propuesta trazable" for e in traza["eventos"]))


class PruebaImportacionEnVivo(unittest.TestCase):

    def setUp(self):
        self.servicio, self.carpeta = servicio_aislado()
        self.servicio.ejecutar_demo("ana")
        self.antes = {
            "movimientos": len(self.servicio.movimientos),
            "clasificacion": dict(self.servicio.resultado.clasificacion),
            "corrida": self.servicio.corrida_id,
            "huellas": {self.servicio.fuentes["bank"].sha256,
                        self.servicio.fuentes["ledger"].sha256},
        }

    def tearDown(self):
        desmontar(self.servicio, self.carpeta)

    def test_el_lote_en_vivo_se_concilia_sin_borrar_lo_anterior(self):
        salida = self.servicio.importar_en_vivo("ana")
        self.assertGreater(salida["filas_importadas"], 0)
        self.assertEqual(self.servicio.corrida_id, self.antes["corrida"],
                         "la importación no crea otra corrida")
        self.assertGreater(len(self.servicio.movimientos), self.antes["movimientos"])

        # Ninguna clasificación previa desaparece.
        nueva = self.servicio.resultado.clasificacion
        for mid, estado in self.antes["clasificacion"].items():
            self.assertIn(mid, nueva, f"{mid} desapareció tras importar")
        self.assertTrue(self.servicio.verificar_auditoria("elena")["valida"])

    def test_las_filas_nuevas_llevan_su_propio_lote_y_su_huella(self):
        salida = self.servicio.importar_en_vivo("ana", lote="lote-de-prueba")
        nuevos = [m for m in self.servicio.movimientos if m.lote == "lote-de-prueba"]
        self.assertEqual(len(nuevos), salida["filas_importadas"])
        for m in nuevos:
            self.assertNotIn(m.sha256_fuente, self.antes["huellas"],
                             "una fila nueva no puede heredar la huella del archivo original")
        # Y las filas del escenario principal conservan la suya.
        principales = [m for m in self.servicio.movimientos if m.lote == "principal"]
        self.assertEqual(len(principales), self.antes["movimientos"])
        for m in principales:
            self.assertIn(m.sha256_fuente, self.antes["huellas"])

    def test_el_lote_en_vivo_produce_la_coincidencia_esperada(self):
        """El archivo de prueba trae una pareja exacta; debe quedar conciliada."""
        self.servicio.importar_en_vivo("ana")
        clasificacion = self.servicio.resultado.clasificacion
        ids_vivos = [m.id for m in self.servicio.movimientos if m.lote != "principal"]
        self.assertTrue(ids_vivos)
        conciliados = [i for i in ids_vivos if clasificacion[i] == "conciliado"]
        self.assertTrue(conciliados or any(
            i in {x for c in self.servicio.resultado.coincidencias
                  for x in c.ids_banco + c.ids_contables} for i in ids_vivos),
            "la fila en vivo debe emparejarse con su contraparte")

    def test_no_se_reutiliza_ni_se_sobrescribe_un_identificador(self):
        self.servicio.importar_en_vivo("ana", lote="primero")
        with self.assertRaises(ErrorServicio) as ctx:
            self.servicio.importar_en_vivo("ana", lote="segundo")
        self.assertIn("ya existen", str(ctx.exception))

    def test_no_se_repite_la_etiqueta_de_lote(self):
        self.servicio.importar_en_vivo("ana", lote="unico")
        with self.assertRaises(ErrorServicio):
            self.servicio.importar_en_vivo(
                "ana", lote="unico",
                contenido_banco=(DIR_PRUEBA_VIVO / "live_bank.csv").read_bytes(),
                contenido_contable=(DIR_PRUEBA_VIVO / "live_ledger.csv").read_bytes())

    def test_la_decision_humana_previa_sobrevive_a_la_importacion(self):
        mid = next(c.match_id for c in self.servicio.resultado.coincidencias
                   if c.requiere_revision)
        ids = set(next(c.ids_banco + c.ids_contables
                       for c in self.servicio.resultado.coincidencias
                       if c.match_id == mid))
        self.servicio.revisar_coincidencia("ana", mid, "proponer", motivo="decidido antes")
        self.servicio.importar_en_vivo("ana")
        posterior = next(
            (c for c in self.servicio.resultado.coincidencias
             if set(c.ids_banco + c.ids_contables) == ids), None)
        self.assertIsNotNone(posterior, "el grupo decidido debe seguir existiendo")
        self.assertEqual(posterior.estado_revision, "propuesta_por_preparador")

    def test_la_auditoria_registra_la_importacion(self):
        self.servicio.importar_en_vivo("ana", lote="auditado")
        eventos = self.servicio.almacen.eventos(self.servicio.corrida_id)
        importaciones = [e for e in eventos if "import" in e["tipo"]]
        self.assertTrue(importaciones)
        self.assertEqual(importaciones[-1]["usuario"], "ana")

    def test_la_auditora_no_puede_importar(self):
        from cuadre.roles import PermisoDenegado
        with self.assertRaises(PermisoDenegado):
            self.servicio.importar_en_vivo("elena")


if __name__ == "__main__":
    unittest.main()
