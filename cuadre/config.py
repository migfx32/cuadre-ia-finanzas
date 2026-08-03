"""Configuración y rutas del escenario.

Toda tolerancia, materialidad y política de IA proviene de
`03_DATOS_SINTETICOS/demo_configuration.json`. El código no inventa
tolerancias ni las deriva: si el archivo no las trae, falla de forma visible.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from .money import to_decimal

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "03_DATOS_SINTETICOS"
INSUMOS = RAIZ / "04_INSUMOS_CONSTRUCCION"
RESULTADOS = RAIZ / "resultados"
ADJUNTOS = RESULTADOS / "adjuntos"
BASE_DATOS = RESULTADOS / "cuadre.sqlite3"
ESTATICOS = RAIZ / "static"

ARCHIVO_CONFIG = DATOS / "demo_configuration.json"
ARCHIVO_ORACULO = DATOS / "EXPECTED_RESULTS.json"
ARCHIVO_MANIFIESTO = DATOS / "MANIFIESTO_SHA256.txt"
DIR_PRUEBA_VIVO = DATOS / "prueba_en_vivo"
DIR_SOPORTES = DATOS / "soportes"
DIR_IMPORTAR = RESULTADOS / "importar"

# Únicas carpetas desde las que la interfaz puede pedir un CSV por ruta. Una
# ruta escrita en un formulario es entrada no confiable: sin esta lista, un
# `..\..\Windows\...` haría que la aplicación leyera cualquier archivo de la
# máquina y lo mostrara en pantalla. Quien necesite otro archivo lo carga por
# contenido, que nunca toca una ruta elegida por la persona usuaria.
DIRECTORIOS_IMPORTACION = (DIR_PRUEBA_VIVO, DIR_IMPORTAR)

# Límites de carga de adjuntos (OWASP File Upload Cheat Sheet).
MAX_BYTES_ADJUNTO = 5 * 1024 * 1024
MAX_ADJUNTOS = 20
EXTENSIONES_PERMITIDAS = {".pdf", ".png", ".jpg", ".jpeg", ".txt"}
FIRMAS = {
    ".pdf": (b"%PDF-",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
}


class ErrorConfiguracion(RuntimeError):
    """La configuración oficial falta o es inconsistente."""


class Configuracion:
    """Vista tipada e inmutable de `demo_configuration.json`."""

    def __init__(self, crudo):
        self.crudo = crudo
        try:
            self.dataset_id = crudo["dataset_id"]
            self.clasificacion = crudo["classification"]
            self.periodo = crudo["period"]
            self.cuentas = crudo["accounts"]
            self.usuarios = crudo["users"]
            reglas = crudo["rules"]
            self.version_reglas = reglas["version"]
            self.tolerancia_importe = {
                m: to_decimal(v, f"amount_tolerance.{m}")
                for m, v in reglas["amount_tolerance"].items()
                if m in ("COP", "USD")
            }
            self.ventana_dias = int(reglas["date_tolerance_days"]["value"])
            self.umbral_similitud = float(reglas["textual_similarity_threshold"]["value"])
            self.max_grupo_por_lado = int(reglas["maximum_group_size_per_side"])
            self.tolerancia_grupo = to_decimal(reglas["group_amount_tolerance"], "group_amount_tolerance")
            self.materialidad = {
                m: to_decimal(v, f"materiality.{m}")
                for m, v in reglas["materiality"].items()
                if m in ("COP", "USD")
            }
            self.estados_automaticos = tuple(reglas["automatic_statuses"])
            self.revision_humana_obligatoria = tuple(reglas["mandatory_human_review"])
            self.condiciones_cierre = tuple(crudo["close_conditions"])
            self.politica_ia = crudo["ai_policy"]
        except KeyError as exc:
            raise ErrorConfiguracion(f"demo_configuration.json: falta la clave {exc}") from exc

        self.roles_por_usuario = {u["user_id"]: u["role"] for u in self.usuarios}
        self.nombres_por_usuario = {u["user_id"]: u["display_name"] for u in self.usuarios}

    def tolerancia(self, moneda):
        if moneda not in self.tolerancia_importe:
            raise ErrorConfiguracion(f"sin tolerancia configurada para {moneda}")
        return self.tolerancia_importe[moneda]

    def es_material(self, importe, moneda):
        umbral = self.materialidad.get(moneda)
        if umbral is None:
            return True
        return abs(Decimal(importe)) >= umbral

    def rol(self, usuario):
        return self.roles_por_usuario.get(usuario)


_cache = None


def cargar_configuracion(ruta=None, recargar=False):
    global _cache
    if _cache is not None and ruta is None and not recargar:
        return _cache
    destino = Path(ruta) if ruta else ARCHIVO_CONFIG
    if not destino.exists():
        raise ErrorConfiguracion(f"no se encuentra {destino}")
    with destino.open("r", encoding="utf-8") as fh:
        cfg = Configuracion(json.load(fh))
    if ruta is None:
        _cache = cfg
    return cfg


def cargar_oraculo():
    """`EXPECTED_RESULTS.json` sólo lo consumen las pruebas, nunca el motor."""
    with ARCHIVO_ORACULO.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def asegurar_resultados():
    RESULTADOS.mkdir(parents=True, exist_ok=True)
    ADJUNTOS.mkdir(parents=True, exist_ok=True)
    DIR_IMPORTAR.mkdir(parents=True, exist_ok=True)
    return RESULTADOS
