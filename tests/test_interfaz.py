"""Invariantes de la interfaz estática.

Estas pruebas no abren un navegador: fijan en el código las condiciones que la
comprobación real en navegador (Edge sin interfaz, 1440x900 y 390x844) verificó,
para que una edición futura del CSS no las deshaga en silencio. Lo que un
archivo de texto puede demostrar se demuestra aquí; lo que sólo demuestra un
navegador está declarado como tal en `INFORME_VALIDACION.md`.
"""

from __future__ import annotations

import re
import unittest

from cuadre.config import ESTATICOS

HTML = (ESTATICOS / "index.html").read_text(encoding="utf-8")
CSS = (ESTATICOS / "styles.css").read_text(encoding="utf-8")
JS = (ESTATICOS / "app.js").read_text(encoding="utf-8")


def _bloque(selector):
    """Devuelve el cuerpo de la primera regla cuyo selector coincide."""
    patron = re.compile(
        r"(?:^|[};])\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", re.MULTILINE)
    coincidencia = patron.search(CSS)
    return coincidencia.group(1) if coincidencia else None


class PruebaModalOculto(unittest.TestCase):
    """El modal no puede tapar la aplicación desde la carga (defecto 1)."""

    def test_hidden_gana_a_cualquier_display_de_clase(self):
        cuerpo = _bloque("[hidden]")
        self.assertIsNotNone(cuerpo, "falta la regla global [hidden]")
        normalizado = re.sub(r"\s+", "", cuerpo)
        self.assertIn("display:none!important", normalizado)

    def test_la_capa_modal_nace_oculta_en_el_html(self):
        self.assertRegex(HTML, r'<div class="modal" id="modal" hidden>')

    def test_la_clase_modal_sigue_siendo_una_capa_centrada(self):
        """La corrección no debe haber destruido el diseño del modal."""
        cuerpo = _bloque(".modal")
        self.assertIsNotNone(cuerpo)
        self.assertIn("display: flex", cuerpo)
        self.assertIn("position: fixed", cuerpo)

    def test_la_impresion_sigue_pudiendo_revelar_las_vistas(self):
        """`.vista[hidden]` (0,2,0) debe seguir ganando a `[hidden]` (0,1,0)."""
        self.assertIn(".vista[hidden] { display: block !important; }", CSS)

    def test_el_javascript_abre_y_cierra_por_el_atributo_hidden(self):
        self.assertIn("$('#modal').hidden = false;", JS)
        self.assertIn("$('#modal').hidden = true;", JS)


class PruebaAnchoMovil(unittest.TestCase):
    """Nada debe empujar la página más allá del ancho de la ventana (defecto 6)."""

    def test_los_elementos_de_rejilla_no_imponen_su_ancho_de_contenido(self):
        cuerpo = _bloque(".rejilla-2 > *, .mesa > *, .tarjetas > *")
        self.assertIsNotNone(cuerpo, "sin esta regla la tabla estira la columna")
        self.assertIn("min-width: 0", cuerpo)

    def test_ningun_minimo_fijo_de_columna_puede_superar_el_ancho_disponible(self):
        fijos = re.findall(r"minmax\(\s*\d+(?:\.\d+)?rem", CSS)
        self.assertEqual(fijos, [], f"minmax con mínimo fijo sin min(): {fijos}")
        for selector in (".rejilla-2", ".mesa", ".tarjetas"):
            self.assertIn("minmax(min(", _bloque(selector), selector)

    def test_en_movil_la_columna_unica_admite_encogerse(self):
        movil = re.search(r"@media \(max-width: 640px\) \{(.+?)\n\}", CSS, re.S)
        self.assertIsNotNone(movil)
        self.assertIn("grid-template-columns: minmax(0, 1fr)", movil.group(1))

    def test_ningun_control_es_mas_ancho_que_su_caja(self):
        cuerpo = _bloque("select, input, textarea")
        self.assertIsNotNone(cuerpo)
        self.assertIn("max-width: 100%", cuerpo)

    def test_toda_tabla_vive_en_un_contenedor_que_desplaza(self):
        """Las tablas anchas se desplazan dentro de su caja, no en la página."""
        contenedores = re.findall(r'<div class="([^"]*)" id="tabla-[\w-]+"></div>', HTML)
        self.assertTrue(contenedores)
        for clase in contenedores:
            self.assertIn("desplazable", clase)
        self.assertIn("overflow: auto", _bloque(".desplazable"))
        self.assertIn("max-width: 100%", _bloque(".desplazable"))

    def test_el_foco_visible_no_se_perdio_en_la_corrección(self):
        cuerpo = _bloque(":focus-visible")
        self.assertIsNotNone(cuerpo, "la navegación por teclado quedaría a ciegas")
        self.assertIn("outline: 3px solid", cuerpo)

    def test_el_estado_se_comunica_con_texto_ademas_de_color(self):
        """`.marca-estado` lleva el nombre del estado; el color sólo acompaña."""
        self.assertIn("texto: String(valor ?? '—')", JS)
        for clase in (".e-ok", ".e-alerta", ".e-error", ".e-neutro"):
            self.assertIsNotNone(_bloque(clase), clase)


class PruebaHonestidadDelAsistente(unittest.TestCase):
    """La interfaz no puede atribuirse una IA que no invoca (defecto 7)."""

    ETIQUETA = "Asistente explicativo local basado en reglas"

    def test_la_interfaz_nombra_el_asistente_por_lo_que_es(self):
        self.assertIn("asistente local basado en reglas", HTML)
        self.assertIn(self.ETIQUETA, JS)

    def test_no_se_anuncia_ningun_modelo_ni_ia_en_vivo(self):
        for texto, nombre in ((HTML, "index.html"), (JS, "app.js"), (CSS, "styles.css")):
            bajo = texto.lower()
            for prohibido in ("claude-opus", "claude-sonnet", "ia en vivo",
                              "modelo externo (", "gpt-", "anthropic"):
                self.assertNotIn(prohibido, bajo, f"{nombre} afirma {prohibido!r}")

    def test_la_ficha_de_la_explicacion_declara_que_no_hubo_modelo(self):
        self.assertIn("['Modelo externo invocado'", JS)
        self.assertIn("x.modelo_externo_invocado ? 'sí' : 'no — ninguno'", JS)


if __name__ == "__main__":
    unittest.main()
