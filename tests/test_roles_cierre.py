"""Separación de funciones, expedientes y condiciones de cierre.

Lo que se prueba aquí no es que la interfaz oculte un botón, sino que el
servidor rechace la acción aunque llegue directamente al servicio.
"""

from __future__ import annotations

import unittest
from decimal import Decimal

from tests.apoyo import BaseCuadre

from cuadre.domain.exceptions import CATEGORIAS_CRITICAS, TransicionInvalida
from cuadre.roles import PermisoDenegado, exigir_segregacion
from cuadre.services import ErrorServicio


class PruebaRoles(BaseCuadre):

    def _match_revisable(self):
        return next(c.match_id for c in self.resultado.coincidencias if c.requiere_revision)

    # -- matriz de permisos ------------------------------------------------

    def test_la_auditora_no_escribe(self):
        mid = self._match_revisable()
        with self.assertRaises(PermisoDenegado):
            self.servicio.revisar_coincidencia("elena", mid, "proponer",
                                               motivo="intento indebido")
        with self.assertRaises(PermisoDenegado):
            self.servicio.revisar_cierre("elena", "cerrar", motivo="x",
                                         evidencia={"acta": "A-1"})
        # Pero sí consulta y exporta: ese es su papel.
        self.assertTrue(self.servicio.verificar_auditoria("elena")["valida"])
        cuerpo, _tipo, _nombre = self.servicio.exportar_auditoria("elena", "json")
        self.assertTrue(cuerpo)

    def test_la_preparadora_no_confirma_ni_cierra(self):
        mid = self._match_revisable()
        with self.assertRaises(PermisoDenegado):
            self.servicio.revisar_cierre("ana", "cerrar", motivo="cierre de julio",
                                         evidencia={"acta": "ACTA-1"})
        self.servicio.revisar_coincidencia("ana", mid, "proponer",
                                           motivo="revisado contra el extracto")
        with self.assertRaises(PermisoDenegado):
            self.servicio.revisar_coincidencia("ana", mid, "confirmar",
                                               motivo="me confirmo a mí misma")

    def test_la_segregacion_se_comprueba_por_identidad_no_por_rol(self):
        """Aunque el rol habilite la acción, nadie aprueba su propia propuesta."""
        with self.assertRaises(PermisoDenegado) as ctx:
            exigir_segregacion("carlos", "carlos", "confirmar")
        self.assertIn("segregación", str(ctx.exception).lower())
        # Con preparador distinto, la misma llamada no objeta nada.
        self.assertIsNone(exigir_segregacion("carlos", "ana", "confirmar"))

    def test_el_revisor_confirma_lo_que_otra_persona_propuso(self):
        mid = next(c.match_id for c in self.resultado.coincidencias
                   if c.requiere_revision and c.estado_revision == "pendiente_revision")
        self.servicio.revisar_coincidencia("ana", mid, "proponer", motivo="propuesta")
        salida = self.servicio.revisar_coincidencia("carlos", mid, "confirmar",
                                                    motivo="verificado con el extracto")
        self.assertEqual(salida["coincidencia"]["estado_revision"], "confirmado_por_revisor")

    def test_una_decision_siempre_exige_motivo(self):
        mid = self._match_revisable()
        with self.assertRaises(ErrorServicio):
            self.servicio.revisar_coincidencia("ana", mid, "proponer", motivo="   ")

    def test_la_coincidencia_exacta_no_admite_decision(self):
        """Lo que el motor resolvió con certeza no se somete a votación."""
        mid = next(c.match_id for c in self.resultado.coincidencias
                   if not c.requiere_revision)
        with self.assertRaises(ErrorServicio) as ctx:
            self.servicio.revisar_coincidencia("carlos", mid, "confirmar",
                                               motivo="innecesario")
        self.assertIn("exacta", str(ctx.exception))

    # -- expedientes -------------------------------------------------------

    def test_hay_un_expediente_por_cada_descuadre(self):
        expedientes = list(self.servicio.expedientes.values())
        self.assertTrue(expedientes)
        cubiertos = set()
        for e in expedientes:
            self.assertTrue(e.registros, f"{e.expediente_id} sin registros de origen")
            self.assertTrue(e.regla, e.expediente_id)
            self.assertIn(e.prioridad, ("alta", "media", "baja"))
            self.assertTrue(e.vence_en, e.expediente_id)
            cubiertos.update(r["id"] for r in e.registros)
        for mid in self.resultado.ambiguos:
            self.assertIn(mid, cubiertos, f"{mid} ambiguo sin expediente")
        for mid in self.resultado.pendientes:
            self.assertIn(mid, cubiertos, f"{mid} pendiente sin expediente")

    def test_resolver_exige_motivo_y_evidencia(self):
        eid = sorted(self.servicio.expedientes)[2]
        with self.assertRaises(PermisoDenegado):
            self.servicio.flujo_excepcion("carlos", eid, "resolver", motivo="sin evidencia")
        with self.assertRaises(PermisoDenegado):
            self.servicio.flujo_excepcion("carlos", eid, "resolver",
                                          evidencia={"acta": "A-9"})

    def test_el_flujo_del_expediente_respeta_sus_transiciones(self):
        eid = sorted(self.servicio.expedientes)[0]
        self.servicio.flujo_excepcion("ana", eid, "investigar", motivo="en análisis")
        self.servicio.flujo_excepcion("carlos", eid, "resolver",
                                      motivo="conciliado contra el extracto",
                                      evidencia={"acta": "ACTA-EXC-1"})
        self.assertEqual(self.servicio.expedientes[eid].estado, "resuelta")
        with self.assertRaises(TransicionInvalida):
            # Desde «resuelta» sólo cabe reabrir; no se vuelve a investigar.
            self.servicio.flujo_excepcion("carlos", eid, "investigar",
                                          motivo="salto no permitido")

    def test_el_historial_del_expediente_no_se_trunca(self):
        eid = sorted(self.servicio.expedientes)[1]
        antes = len(self.servicio.expedientes[eid].historial)
        self.servicio.flujo_excepcion("ana", eid, "comentar", comentario="primer comentario")
        self.servicio.flujo_excepcion("ana", eid, "comentar", comentario="segundo comentario")
        self.assertEqual(len(self.servicio.expedientes[eid].historial), antes + 2)

    # -- cierre ------------------------------------------------------------

    def test_el_cierre_queda_bloqueado_y_explica_por_que(self):
        salida = self.servicio.revisar_cierre(
            "carlos", "cerrar", motivo="cierre de julio",
            evidencia={"acta": "ACTA-CIERRE-2026-07"})
        self.assertFalse(salida["cerrado"])
        evaluacion = salida["evaluacion"]
        self.assertFalse(evaluacion["puede_cerrar"])
        condiciones = {b["condicion"] for b in evaluacion["bloqueos"]}
        self.assertIn("todas_las_filas_clasificadas", condiciones)
        self.assertIn("sin_excepciones_criticas_abiertas", condiciones)
        for bloqueo in evaluacion["bloqueos"]:
            self.assertTrue(bloqueo["detalle"].strip(), bloqueo["condicion"])

    def test_la_igualdad_de_totales_no_autoriza_el_cierre(self):
        """El invariante explícito del oráculo, comprobado sobre el escenario."""
        for moneda, totales in self.resultado.totales.items():
            self.assertEqual(Decimal(totales["diferencia"]), Decimal("0.00"),
                             f"{moneda}: el escenario parte de diferencia cero")
        salida = self.servicio.revisar_cierre(
            "carlos", "cerrar", motivo="los totales cuadran",
            evidencia={"acta": "ACTA-2"})
        self.assertFalse(salida["cerrado"])
        self.assertIn("igualdad de totales", salida["evaluacion"]["aviso"])

    def test_hay_excepciones_criticas_abiertas_que_bloquean(self):
        criticas = [e for e in self.servicio.expedientes.values()
                    if e.categoria in CATEGORIAS_CRITICAS and e.estado != "resuelta"]
        self.assertTrue(criticas, "el escenario debe traer descuadres críticos")

    def test_no_se_puede_reabrir_lo_que_no_esta_cerrado(self):
        with self.assertRaises(ErrorServicio):
            self.servicio.revisar_cierre("carlos", "reabrir", motivo="sin cierre previo",
                                         evidencia={"acta": "A-3"})


if __name__ == "__main__":
    unittest.main()
