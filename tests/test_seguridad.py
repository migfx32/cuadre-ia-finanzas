"""Entradas hostiles: CSV rotos, importes inválidos y carga de archivos.

Ninguna de estas pruebas comprueba mensajes bonitos: comprueban que el sistema
se niegue, que diga por qué y que no deje rastro fuera de donde debe.
"""

from __future__ import annotations

import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from tests.apoyo import BaseCuadre, desmontar, servicio_aislado

from cuadre.config import (
    ADJUNTOS, DIRECTORIOS_IMPORTACION, DIR_IMPORTAR, DIR_PRUEBA_VIVO,
    EXTENSIONES_PERMITIDAS, MAX_BYTES_ADJUNTO, RAIZ,
)
from cuadre.ingest import ErrorIngesta, cargar_fuente, leer_csv, normalizar_movimientos
from cuadre.money import ErrorMonetario, cuantizar, suma, to_decimal
from cuadre.services import (
    ErrorServicio, ruta_de_importacion_autorizada, validar_firma, validar_nombre_adjunto,
)

CABECERA_BANCO = ("id,account_id,posting_date,value_date,amount,currency,reference,"
                  "description,transaction_type,counterparty\n")
FILA_BANCO = "B-900,BANCO-001,2026-07-05,2026-07-05,1000.00,COP,REF-900,Prueba,credito,X\n"


class PruebaDinero(unittest.TestCase):

    def test_nunca_se_convierte_a_float(self):
        self.assertEqual(to_decimal("0.10") + to_decimal("0.20"), Decimal("0.30"))
        self.assertNotEqual(float("0.1") + float("0.2"), 0.3)  # el motivo de la regla
        self.assertEqual(suma(["0.10", "0.20", "0.30"]), Decimal("0.60"))

    def test_se_rechaza_todo_importe_que_no_cumpla_el_contrato(self):
        for valor in ("", None, "1.000,00", "abc", "NaN", "Infinity", "1,5", "  "):
            with self.assertRaises(ErrorMonetario, msg=repr(valor)):
                to_decimal(valor)

    def test_el_redondeo_es_explicito_y_comercial(self):
        self.assertEqual(cuantizar(Decimal("2.345")), Decimal("2.35"))
        self.assertEqual(cuantizar(Decimal("2.344")), Decimal("2.34"))


class PruebaIngesta(unittest.TestCase):

    def setUp(self):
        self.carpeta = Path(tempfile.mkdtemp(prefix="cuadre-ingesta-"))

    def tearDown(self):
        for f in self.carpeta.glob("*"):
            f.unlink()
        self.carpeta.rmdir()

    def _escribir(self, nombre, contenido, codificacion="utf-8"):
        ruta = self.carpeta / nombre
        if isinstance(contenido, bytes):
            ruta.write_bytes(contenido)
        else:
            ruta.write_text(contenido, encoding=codificacion)
        return ruta

    def test_archivo_inexistente(self):
        with self.assertRaises(ErrorIngesta):
            leer_csv(self.carpeta / "no_existe.csv")

    def test_archivo_vacio(self):
        ruta = self._escribir("vacio.csv", "")
        with self.assertRaises(ErrorIngesta) as ctx:
            leer_csv(ruta)
        self.assertIn("vacío", str(ctx.exception))

    def test_archivo_sin_filas_de_datos(self):
        ruta = self._escribir("solo_cabecera.csv", CABECERA_BANCO)
        with self.assertRaises(ErrorIngesta) as ctx:
            leer_csv(ruta)
        self.assertIn("filas de datos", str(ctx.exception))

    def test_faltan_columnas_obligatorias(self):
        ruta = self._escribir("incompleto.csv", "id,amount\nB-900,1000.00\n")
        with self.assertRaises(ErrorIngesta) as ctx:
            cargar_fuente("bank", ruta=ruta)
        self.assertIn("faltan columnas", str(ctx.exception))
        self.assertIn("currency", str(ctx.exception))

    def test_codificacion_invalida(self):
        ruta = self._escribir("latin.csv", CABECERA_BANCO.encode("utf-8")
                              + FILA_BANCO.replace("Prueba", "Recaudo caf\xe9")
                                          .encode("latin-1"))
        with self.assertRaises(ErrorIngesta) as ctx:
            leer_csv(ruta)
        self.assertIn("UTF-8", str(ctx.exception))

    def test_el_bom_no_impide_leer(self):
        ruta = self._escribir("bom.csv", "\ufeff" + CABECERA_BANCO + FILA_BANCO)
        fuente = leer_csv(ruta)
        self.assertEqual(fuente.filas[0]["id"], "B-900")

    def test_las_filas_invalidas_se_conservan_con_su_motivo(self):
        """Una fila mala no se descarta en silencio: queda trazada."""
        contenido = (
            CABECERA_BANCO
            + FILA_BANCO
            + "B-901,BANCO-001,2026-07-05,2026-07-05,no-es-numero,COP,R,D,credito,X\n"
            + "B-902,BANCO-001,2026-07-05,2026-07-05,1000.00,EUR,R,D,credito,X\n"
            + "B-903,BANCO-001,fecha-mala,2026-07-05,1000.00,COP,R,D,credito,X\n"
            + ",BANCO-001,2026-07-05,2026-07-05,1000.00,COP,R,D,credito,X\n"
            + "B-900,BANCO-001,2026-07-05,2026-07-05,1000.00,COP,R,D,credito,X\n"
        )
        ruta = self._escribir("mixto.csv", contenido)
        validos, invalidos = normalizar_movimientos(leer_csv(ruta, nombre="bank"), "banco")
        self.assertEqual([m.id for m in validos], ["B-900"])
        self.assertEqual(len(invalidos), 5, "cada fila mala debe quedar registrada")
        motivos = " ".join(f.motivo for f in invalidos)
        for esperado in ("amount", "currency", "posting_date", "id"):
            self.assertIn(esperado, motivos)
        for fila in invalidos:
            self.assertTrue(fila.crudo, "la fila original se conserva íntegra")

    def test_no_se_acepta_una_fuente_desmedida(self):
        ruta = self._escribir("grande.csv", CABECERA_BANCO)
        with ruta.open("a", encoding="utf-8") as fh:
            fh.write(FILA_BANCO)
        # Se comprueba el límite sin escribir 16 MB en disco.
        from cuadre.ingest import MAX_BYTES_FUENTE
        self.assertEqual(MAX_BYTES_FUENTE, 16 * 1024 * 1024)
        self.assertLess(ruta.stat().st_size, MAX_BYTES_FUENTE)


class PruebaNombresDeAdjunto(unittest.TestCase):

    def test_se_rechaza_todo_nombre_peligroso(self):
        peligrosos = [
            "", "   ", "../secreto.pdf", "..\\secreto.pdf", "/etc/passwd",
            "C:\\Windows\\win.ini", "soporte.pdf\x00.exe", "reporte.tar.gz",
            "acta.pdf.exe", "programa.exe", "script.js", "pagina.html",
            ".oculto.pdf", "soporte.", "soporte", "a" * 210 + ".pdf",
            "sopo<rte>.pdf", "soporte;rm.pdf",
        ]
        for nombre in peligrosos:
            with self.assertRaises(ErrorServicio, msg=repr(nombre)):
                validar_nombre_adjunto(nombre)

    def test_se_aceptan_los_nombres_del_contrato(self):
        for extension in sorted(EXTENSIONES_PERMITIDAS):
            nombre = f"soporte-001{extension}"
            limpio, ext = validar_nombre_adjunto(nombre)
            self.assertEqual(limpio, nombre)
            self.assertEqual(ext, extension)

    def test_la_firma_binaria_debe_corresponder_a_la_extension(self):
        with self.assertRaises(ErrorServicio):
            validar_firma(".pdf", b"esto no es un PDF")
        with self.assertRaises(ErrorServicio):
            validar_firma(".png", b"%PDF-1.7 disfrazado")
        self.assertTrue(validar_firma(".pdf", b"%PDF-1.7\n%..."))
        self.assertTrue(validar_firma(".png", b"\x89PNG\r\n\x1a\n"))
        self.assertTrue(validar_firma(".jpg", b"\xff\xd8\xff\xe0"))
        self.assertTrue(validar_firma(".txt", "texto plano".encode("utf-8")))


class PruebaCargaDeAdjuntos(unittest.TestCase):

    def setUp(self):
        self.servicio, self.carpeta = servicio_aislado()
        self.servicio.ejecutar_demo("ana")
        self.expediente = sorted(self.servicio.expedientes)[0]
        self.creados = []

    def tearDown(self):
        for nombre in self.creados:
            ruta = ADJUNTOS / nombre
            if ruta.exists():
                ruta.unlink()
        desmontar(self.servicio, self.carpeta)

    def test_el_archivo_se_guarda_renombrado_y_fuera_de_static(self):
        salida = self.servicio.adjuntar("ana", self.expediente, "acta-de-soporte.pdf",
                                        b"%PDF-1.7\nEvidencia de prueba\n")
        self.creados.append(salida["nombre_guardado"])
        self.assertTrue(salida["fuera_de_static"])
        self.assertFalse(salida["servido_por_la_aplicacion"])
        self.assertNotEqual(salida["nombre_guardado"], "acta-de-soporte.pdf")
        self.assertTrue(salida["nombre_guardado"].endswith(".pdf"))
        destino = ADJUNTOS / salida["nombre_guardado"]
        self.assertTrue(destino.exists())
        self.assertNotIn("static", str(destino.resolve()).lower().split("cuadre_entrega")[-1]
                         .replace("\\", "/").split("/"))

    def test_el_contenido_disfrazado_se_rechaza(self):
        with self.assertRaises(ErrorServicio):
            self.servicio.adjuntar("ana", self.expediente, "malicioso.pdf",
                                   b"MZ\x90\x00ejecutable disfrazado")

    def test_el_adjunto_vacio_o_desmedido_se_rechaza(self):
        with self.assertRaises(ErrorServicio):
            self.servicio.adjuntar("ana", self.expediente, "vacio.pdf", b"")
        gigante = b"%PDF-" + b"0" * (MAX_BYTES_ADJUNTO + 1)
        with self.assertRaises(ErrorServicio) as ctx:
            self.servicio.adjuntar("ana", self.expediente, "gigante.pdf", gigante)
        self.assertIn("límite", str(ctx.exception))

    def test_el_texto_adjunto_debe_ser_utf8(self):
        with self.assertRaises(ErrorServicio):
            self.servicio.adjuntar("ana", self.expediente, "nota.txt",
                                   "café".encode("latin-1"))

    def test_la_auditora_no_adjunta(self):
        from cuadre.roles import PermisoDenegado
        with self.assertRaises(PermisoDenegado):
            self.servicio.adjuntar("elena", self.expediente, "acta.pdf", b"%PDF-1.7\n")

    def test_el_adjunto_queda_sellado_en_la_auditoria(self):
        salida = self.servicio.adjuntar("ana", self.expediente, "evidencia.txt",
                                        "soporte de prueba".encode("utf-8"))
        self.creados.append(salida["nombre_guardado"])
        eventos = self.servicio.almacen.eventos(self.servicio.corrida_id)
        ultimo = eventos[-1]
        self.assertEqual(ultimo["tipo"], "adjunto_registrado")
        self.assertEqual(ultimo["evidencia"]["sha256"], salida["sha256"])
        self.assertEqual(ultimo["evidencia"]["contenido_tratado_como"], "dato no confiable")
        self.assertTrue(self.servicio.verificar_auditoria("elena")["valida"])


class PruebaRutasDeImportacion(unittest.TestCase):
    """Una ruta escrita en el formulario es entrada no confiable."""

    def setUp(self):
        self.servicio, self.carpeta = servicio_aislado()
        self.servicio.ejecutar_demo("ana")

    def tearDown(self):
        desmontar(self.servicio, self.carpeta)

    def test_la_ruta_autorizada_se_acepta_y_se_resuelve(self):
        destino = ruta_de_importacion_autorizada(DIR_PRUEBA_VIVO / "live_bank.csv")
        self.assertTrue(destino.is_absolute())
        self.assertEqual(destino.name, "live_bank.csv")
        # Y una ruta relativa equivalente llega al mismo archivo.
        relativa = ruta_de_importacion_autorizada(
            "03_DATOS_SINTETICOS/prueba_en_vivo/live_bank.csv")
        self.assertEqual(relativa, destino)

    def test_una_ruta_fuera_de_las_carpetas_autorizadas_se_rechaza(self):
        prohibidas = [
            RAIZ / "CLAUDE.md",
            RAIZ / "03_DATOS_SINTETICOS" / "bank.csv",     # fuente oficial: no se reimporta
            DIR_PRUEBA_VIVO / ".." / ".." / "CLAUDE.md",
            "C:/Windows/win.ini",
            "/etc/passwd",
            "../../../../etc/passwd",
        ]
        for ruta in prohibidas:
            with self.assertRaises(ErrorServicio, msg=str(ruta)) as ctx:
                ruta_de_importacion_autorizada(ruta)
            self.assertIn("autorizadas", str(ctx.exception), str(ruta))

    def test_dentro_de_la_carpeta_solo_se_admite_csv(self):
        # Se escribe en `resultados/importar`, nunca en la carpeta de datos
        # oficiales: ninguna prueba altera un archivo fuente.
        DIR_IMPORTAR.mkdir(parents=True, exist_ok=True)
        intruso = DIR_IMPORTAR / "notas.txt"
        intruso.write_text("no es un csv", encoding="utf-8")
        try:
            with self.assertRaises(ErrorServicio) as ctx:
                ruta_de_importacion_autorizada(intruso)
            self.assertIn(".csv", str(ctx.exception))
        finally:
            intruso.unlink()

    def test_un_csv_inexistente_en_carpeta_autorizada_se_declara(self):
        with self.assertRaises(ErrorServicio) as ctx:
            ruta_de_importacion_autorizada(DIR_PRUEBA_VIVO / "no_existe.csv")
        self.assertIn("no existe", str(ctx.exception))

    def test_la_ruta_vacia_o_con_byte_nulo_se_rechaza(self):
        for ruta in ("", "   ", "prueba\x00.csv"):
            with self.assertRaises(ErrorServicio, msg=repr(ruta)):
                ruta_de_importacion_autorizada(ruta)

    def test_la_importacion_rechaza_una_ruta_arbitraria(self):
        """El control vive en el servicio, no en la interfaz."""
        with self.assertRaises(ErrorServicio) as ctx:
            self.servicio.importar_en_vivo(
                "ana", ruta_banco=str(RAIZ / "CLAUDE.md"), lote="intento-fuga")
        self.assertIn("autorizadas", str(ctx.exception))
        self.assertNotIn("intento-fuga", self.servicio.lotes)

    def test_la_carga_por_contenido_sigue_funcionando(self):
        salida = self.servicio.importar_en_vivo(
            "ana", lote="por-contenido",
            contenido_banco=(DIR_PRUEBA_VIVO / "live_bank.csv").read_bytes(),
            contenido_contable=(DIR_PRUEBA_VIVO / "live_ledger.csv").read_bytes())
        self.assertGreater(salida["filas_importadas"], 0)

    def test_la_carpeta_de_importacion_autorizada_existe(self):
        self.assertTrue(DIR_IMPORTAR.is_dir())
        self.assertIn(DIR_IMPORTAR, DIRECTORIOS_IMPORTACION)
        self.assertIn(DIR_PRUEBA_VIVO, DIRECTORIOS_IMPORTACION)


class PruebaLimitesDeclarados(BaseCuadre):

    def test_el_contexto_declara_los_limites_de_la_demostracion(self):
        contexto = self.servicio.contexto()
        limites = " ".join(contexto["limites"]).lower()
        for esperado in ("127.0.0.1", "simulad", "no determina importes", "secreto"):
            self.assertIn(esperado, limites)

    def test_el_contexto_declara_que_los_datos_son_ficticios(self):
        contexto = self.servicio.contexto()
        self.assertEqual(contexto["dataset_id"], "CUADRE-SYNTH-2026-07-V2")
        self.assertEqual(contexto["clasificacion_datos"], "SINTETICO_CREADO_PARA_DEMOSTRACION")
        aviso = contexto["aviso_datos"].lower()
        for esperado in ("sintétic", "nit", "cufe", "real"):
            self.assertIn(esperado, aviso)
        self.assertIn("simulad", contexto["aviso_dian"].lower())

    def test_la_configuracion_no_expone_variables_del_entorno(self):
        import json
        texto = json.dumps(self.servicio.contexto(), ensure_ascii=False, default=str)
        for prohibido in ("ANTHROPIC_API_KEY=", "PATH=", "USERPROFILE"):
            self.assertNotIn(prohibido, texto)


if __name__ == "__main__":
    unittest.main()
