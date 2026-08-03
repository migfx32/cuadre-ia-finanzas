"""Apoyo común de la suite.

Dos reglas gobiernan este módulo:

1. Las pruebas nunca escriben en `resultados/cuadre.sqlite3`. Cada clase recibe
   una base temporal propia, de modo que la evidencia de la demostración no se
   contamina con eventos de prueba.
2. Nada de lo que aquí se define relaja una comprobación. Los ayudantes sólo
   preparan escenarios y releen los CSV oficiales con `Decimal`.
"""

from __future__ import annotations

import csv
import io
import shutil
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from cuadre.config import DATOS, cargar_configuracion, cargar_oraculo  # noqa: E402
from cuadre.ingest import MAPEOS, cargar_fuente  # noqa: E402
from cuadre.services import ServicioCuadre  # noqa: E402
from cuadre.store import Almacen  # noqa: E402

_FUENTES = None
_CFG = None


def cfg():
    global _CFG
    if _CFG is None:
        _CFG = cargar_configuracion()
    return _CFG


def fuentes():
    """Las nueve fuentes oficiales, leídas una sola vez por proceso."""
    global _FUENTES
    if _FUENTES is None:
        _FUENTES = {clave: cargar_fuente(clave) for clave in MAPEOS}
    return _FUENTES


def oraculo():
    return cargar_oraculo()


def filas_crudas(nombre_archivo):
    """Lee un CSV oficial sin pasar por el motor: la prueba no hereda sus reglas."""
    ruta = DATOS / nombre_archivo
    texto = ruta.read_bytes().decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(texto, newline="")))


def suma_por_moneda(nombre_archivo, columna_importe="amount", columna_moneda="currency"):
    """Suma con `Decimal` directamente del archivo. Nunca mezcla monedas."""
    totales = {}
    for fila in filas_crudas(nombre_archivo):
        moneda = (fila[columna_moneda] or "").strip()
        importe = Decimal((fila[columna_importe] or "0").strip())
        totales[moneda] = totales.get(moneda, Decimal("0")) + importe
    return {m: v.quantize(Decimal("0.01")) for m, v in totales.items()}


def servicio_aislado():
    """Servicio con base temporal. Devuelve `(servicio, carpeta_temporal)`."""
    carpeta = tempfile.mkdtemp(prefix="cuadre-pruebas-")
    servicio = ServicioCuadre(almacen=Almacen(Path(carpeta) / "pruebas.sqlite3"))
    return servicio, carpeta


def desmontar(servicio, carpeta):
    try:
        servicio.almacen.cerrar()
    except Exception:
        pass
    shutil.rmtree(carpeta, ignore_errors=True)


class BaseCuadre(unittest.TestCase):
    """Ejecuta el escenario principal una vez por clase, sobre base temporal."""

    @classmethod
    def setUpClass(cls):
        cls.servicio, cls._carpeta = servicio_aislado()
        cls.resumen = cls.servicio.ejecutar_demo("ana")
        cls.cfg = cls.servicio.cfg
        cls.oraculo = oraculo()
        cls.resultado = cls.servicio.resultado

    @classmethod
    def tearDownClass(cls):
        desmontar(cls.servicio, cls._carpeta)
