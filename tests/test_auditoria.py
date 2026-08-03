"""Auditoría encadenada, redacción de secretos y huellas de las fuentes.

La prueba decisiva es la de manipulación: se altera un evento ya sellado en la
base y se exige que el sistema no sólo lo detecte, sino que señale la posición
exacta en que la cadena deja de encajar.
"""

from __future__ import annotations

import json
import os
import unittest

from tests.apoyo import BaseCuadre, desmontar, servicio_aislado

from cuadre import audit
from cuadre.config import ARCHIVO_MANIFIESTO, DATOS
from cuadre.ingest import verificar_manifiesto


class PruebaAuditoria(BaseCuadre):

    def test_la_corrida_sella_sus_eventos(self):
        eventos = self.servicio.almacen.eventos(self.servicio.corrida_id)
        self.assertGreater(len(eventos), 1)
        tipos = {e["tipo"] for e in eventos}
        self.assertIn("corrida_ejecutada", tipos)
        for e in eventos:
            self.assertTrue(e["event_hash"])
            self.assertTrue(e["previous_hash"])
            self.assertEqual(e["version_regla"], self.cfg.version_reglas)

    def test_la_cadena_es_valida_y_reproducible(self):
        verificacion = self.servicio.verificar_auditoria("elena")
        self.assertTrue(verificacion["valida"], verificacion.get("motivo"))
        self.assertIsNone(verificacion["roto_en"])

        # Recalcular desde cero, sin usar el veredicto del almacén.
        eventos = self.servicio.almacen.eventos(self.servicio.corrida_id)
        previo = audit.HASH_GENESIS
        for ev in eventos:
            self.assertEqual(ev["previous_hash"], previo)
            self.assertEqual(
                audit.calcular_hash(audit.campos_sellables(ev), ev["previous_hash"]),
                ev["event_hash"], f"evento {ev['secuencia']}")
            previo = ev["event_hash"]

    def test_cada_decision_humana_deja_evento_con_motivo(self):
        mid = next(c.match_id for c in self.resultado.coincidencias if c.requiere_revision)
        antes = len(self.servicio.almacen.eventos(self.servicio.corrida_id))
        self.servicio.revisar_coincidencia("ana", mid, "proponer",
                                           motivo="cotejado contra el extracto")
        eventos = self.servicio.almacen.eventos(self.servicio.corrida_id)
        self.assertEqual(len(eventos), antes + 1)
        ultimo = eventos[-1]
        self.assertEqual(ultimo["entidad_id"], mid)
        self.assertEqual(ultimo["usuario"], "ana")
        self.assertEqual(ultimo["rol"], "preparadora")
        self.assertEqual(ultimo["motivo"], "cotejado contra el extracto")
        self.assertTrue(self.servicio.verificar_auditoria("elena")["valida"])

    def test_las_fuentes_conservan_su_huella_declarada(self):
        verificacion = self.servicio.verificar_auditoria("elena")
        self.assertTrue(verificacion["fuentes_sin_alterar"])
        filas = verificar_manifiesto(ARCHIVO_MANIFIESTO, DATOS)
        self.assertGreaterEqual(len(filas), 20)
        for fila in filas:
            self.assertEqual(fila["estado"], "coincide", fila.get("archivo"))

    # -- exportación -------------------------------------------------------

    def test_la_exportacion_csv_y_json_cubre_todos_los_eventos(self):
        eventos = self.servicio.almacen.eventos(self.servicio.corrida_id)
        csv_texto, tipo_csv, nombre_csv = self.servicio.exportar_auditoria("elena", "csv")
        self.assertIn("text/csv", tipo_csv)
        self.assertTrue(nombre_csv.endswith(".csv"))
        self.assertEqual(len(csv_texto.strip().splitlines()) - 1, len(eventos))

        json_texto, tipo_json, _nombre = self.servicio.exportar_auditoria("elena", "json")
        self.assertIn("application/json", tipo_json)
        datos = json.loads(json_texto)
        self.assertEqual(len(datos["eventos"]), len(eventos))
        self.assertTrue(datos["verificacion"]["valida"])

    def test_ningun_secreto_llega_a_la_auditoria(self):
        """Se intenta introducir credenciales por la puerta de la evidencia."""
        eid = sorted(self.servicio.expedientes)[3]
        veneno = {
            "api_key": "sk-ant-valor-de-prueba",
            "ANTHROPIC_API_KEY": "sk-ant-otro-valor",
            "password": "clave123",
            "authorization": "Bearer abc.def",
            "nota": "este campo sí es legítimo",
        }
        self.servicio.flujo_excepcion("ana", eid, "investigar",
                                      motivo="prueba de redacción", evidencia=veneno)
        texto, _tipo, _nombre = self.servicio.exportar_auditoria("elena", "json")
        for valor in ("sk-ant-valor-de-prueba", "sk-ant-otro-valor", "clave123",
                      "Bearer abc.def"):
            self.assertNotIn(valor, texto, "un secreto llegó a la exportación")
        self.assertIn(audit.REDACTADO, texto)
        self.assertIn("este campo sí es legítimo", texto)

    def test_la_variable_del_entorno_nunca_se_copia(self):
        os.environ["ANTHROPIC_API_KEY"] = "sk-ant-no-debe-aparecer"
        try:
            contexto = json.dumps(self.servicio.contexto(), ensure_ascii=False, default=str)
            texto, _t, _n = self.servicio.exportar_auditoria("elena", "json")
            self.assertNotIn("sk-ant-no-debe-aparecer", contexto)
            self.assertNotIn("sk-ant-no-debe-aparecer", texto)
        finally:
            os.environ.pop("ANTHROPIC_API_KEY", None)

    def test_sanitizar_no_destruye_la_evidencia_legitima(self):
        limpio = audit.sanitizar({"token": "abc", "importe": "1000.00",
                                  "anidado": {"secret": "s", "moneda": "COP"}})
        self.assertEqual(limpio["token"], audit.REDACTADO)
        self.assertEqual(limpio["importe"], "1000.00")
        self.assertEqual(limpio["anidado"]["secret"], audit.REDACTADO)
        self.assertEqual(limpio["anidado"]["moneda"], "COP")


class PruebaCadenaConVariasCorridas(unittest.TestCase):
    """Dos escenarios consecutivos sobre el mismo libro.

    `secuencia` es un contador único del libro y cada evento sella al anterior
    sin importar su corrida. Verificar sólo el tramo de la segunda corrida daría
    un falso «cadena rota»: ese tramo no empieza en 1. La verificación, la
    exportación y la interfaz han de mirar el libro completo.
    """

    def setUp(self):
        self.servicio, self.carpeta = servicio_aislado()
        self.servicio.ejecutar_demo("ana")
        self.primera = self.servicio.corrida_id
        self.servicio.ejecutar_demo("ana")
        self.segunda = self.servicio.corrida_id

    def tearDown(self):
        desmontar(self.servicio, self.carpeta)

    def test_dos_corridas_dejan_dos_tramos_en_un_solo_libro(self):
        self.assertNotEqual(self.primera, self.segunda)
        libro = self.servicio.almacen.eventos()
        corridas = {e["corrida_id"] for e in libro}
        self.assertEqual(corridas, {self.primera, self.segunda})
        # Contador global y contiguo: nada se reinicia al empezar la segunda.
        self.assertEqual([e["secuencia"] for e in libro],
                         list(range(1, len(libro) + 1)))
        primeros_de_la_segunda = [e for e in libro if e["corrida_id"] == self.segunda]
        self.assertGreater(primeros_de_la_segunda[0]["secuencia"], 1,
                           "la segunda corrida no arranca en la secuencia 1")

    def test_la_cadena_sigue_valida_tras_la_segunda_corrida(self):
        verificacion = self.servicio.verificar_auditoria("elena")
        self.assertTrue(verificacion["valida"], verificacion.get("motivo"))
        self.assertIsNone(verificacion["roto_en"])
        self.assertEqual(verificacion["ambito"], "libro_completo")
        self.assertEqual(verificacion["corridas"], 2)
        self.assertEqual(verificacion["eventos"], len(self.servicio.almacen.eventos()))
        self.assertLess(verificacion["eventos_corrida"], verificacion["eventos"],
                        "la proyección por corrida no puede ser el libro entero")

    def test_verificar_solo_un_tramo_no_es_la_semantica_del_sistema(self):
        """Comprobación explícita del defecto corregido: el tramo aislado de la
        segunda corrida es —correctamente— irreconocible como cadena completa, y
        por eso el sistema jamás lo usa para dictaminar."""
        tramo = self.servicio.almacen.eventos(self.segunda)
        self.assertFalse(audit.verificar(tramo)["valida"])
        self.assertTrue(self.servicio.verificar_auditoria("elena")["valida"])

    def test_la_exportacion_cubre_el_libro_y_se_reverifica_sola(self):
        libro = self.servicio.almacen.eventos()
        texto, _tipo, _nombre = self.servicio.exportar_auditoria("elena", "json")
        datos = json.loads(texto)
        self.assertEqual(len(datos["eventos"]), len(libro))
        self.assertTrue(datos["verificacion"]["valida"])
        self.assertEqual({e["corrida_id"] for e in datos["eventos"]},
                         {self.primera, self.segunda})
        # Re-verificación independiente, sólo con lo exportado.
        self.assertTrue(audit.verificar(datos["eventos"])["valida"])

        csv_texto, _t, _n = self.servicio.exportar_auditoria("elena", "csv")
        self.assertEqual(len(csv_texto.strip().splitlines()) - 1, len(libro))

    def test_una_alteracion_real_en_la_primera_corrida_se_detecta(self):
        objetivo = next(e for e in self.servicio.almacen.eventos()
                        if e["corrida_id"] == self.primera and e["motivo"])
        self.servicio.almacen.ejecutar(
            "UPDATE eventos SET motivo=? WHERE secuencia=?",
            ("motivo reescrito a mano tras la segunda corrida", objetivo["secuencia"]))
        verificacion = self.servicio.verificar_auditoria("elena")
        self.assertFalse(verificacion["valida"])
        self.assertEqual(verificacion["roto_en"], objetivo["secuencia"])
        self.assertIn("alterado", verificacion["motivo"])
        # Y la exportación arrastra el mismo veredicto, no uno más benévolo.
        texto, _t, _n = self.servicio.exportar_auditoria("elena", "json")
        self.assertFalse(json.loads(texto)["verificacion"]["valida"])


class PruebaManipulacion(unittest.TestCase):
    """Cada caso trabaja sobre una base propia: la manipulación es destructiva."""

    def setUp(self):
        self.servicio, self.carpeta = servicio_aislado()
        self.servicio.ejecutar_demo("ana")

    def tearDown(self):
        desmontar(self.servicio, self.carpeta)

    def _secuencia_intermedia(self):
        eventos = self.servicio.almacen.eventos()
        self.assertGreater(len(eventos), 3)
        return eventos[len(eventos) // 2]["secuencia"], len(eventos)

    def test_alterar_el_contenido_de_un_evento_rompe_la_cadena(self):
        secuencia, _total = self._secuencia_intermedia()
        self.servicio.almacen.ejecutar(
            "UPDATE eventos SET motivo=? WHERE secuencia=?",
            ("motivo reescrito a mano en la base", secuencia))
        verificacion = self.servicio.verificar_auditoria("elena")
        self.assertFalse(verificacion["valida"])
        self.assertEqual(verificacion["roto_en"], secuencia)
        self.assertIn("alterado", verificacion["motivo"])

    def test_alterar_el_usuario_de_un_evento_tambien_se_detecta(self):
        secuencia, _total = self._secuencia_intermedia()
        self.servicio.almacen.ejecutar(
            "UPDATE eventos SET usuario=? WHERE secuencia=?", ("elena", secuencia))
        verificacion = self.servicio.verificar_auditoria("elena")
        self.assertFalse(verificacion["valida"])
        self.assertEqual(verificacion["roto_en"], secuencia)

    def test_borrar_un_evento_intermedio_se_detecta(self):
        secuencia, total = self._secuencia_intermedia()
        self.servicio.almacen.ejecutar("DELETE FROM eventos WHERE secuencia=?", (secuencia,))
        verificacion = self.servicio.verificar_auditoria("elena")
        self.assertFalse(verificacion["valida"])
        self.assertEqual(verificacion["roto_en"], secuencia + 1)
        self.assertEqual(verificacion["eventos"], total - 1)

    def test_reescribir_el_hash_no_salva_la_cadena(self):
        """Recalcular el hash del evento alterado rompe el enlace del siguiente."""
        eventos = self.servicio.almacen.eventos()
        objetivo = eventos[2]
        alterado = dict(objetivo)
        alterado["motivo"] = "contenido sustituido"
        nuevo_hash = audit.calcular_hash(audit.campos_sellables(alterado),
                                         alterado["previous_hash"])
        self.servicio.almacen.ejecutar(
            "UPDATE eventos SET motivo=?, event_hash=? WHERE secuencia=?",
            ("contenido sustituido", nuevo_hash, objetivo["secuencia"]))
        verificacion = self.servicio.verificar_auditoria("elena")
        self.assertFalse(verificacion["valida"])
        self.assertEqual(verificacion["roto_en"], objetivo["secuencia"] + 1)
        self.assertIn("previous_hash", verificacion["motivo"])


if __name__ == "__main__":
    unittest.main()
