"""Ingesta validada de las fuentes CSV inmutables.

Principios:

* Los archivos de `03_DATOS_SINTETICOS/` se abren en modo lectura y nunca se
  reescriben. Todo resultado derivado vive en SQLite o en `resultados/`.
* Cada archivo deja una huella SHA-256 que acompaña a cada cifra derivada.
* Cada fila termina en un estado explícito: si no se puede normalizar, se
  conserva como `invalido` con su motivo. Ninguna fila desaparece.

Mapeo `campo CSV → campo interno → validación → uso` declarado en MAPEOS.
"""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from .money import ErrorMonetario, to_decimal, validar_moneda

MAX_BYTES_FUENTE = 16 * 1024 * 1024


class ErrorIngesta(ValueError):
    """La fuente no cumple su contrato mínimo (columnas, codificación, vacío)."""


# ---------------------------------------------------------------------------
# Mapeo declarativo. Es la documentación viva del contrato de datos.
# ---------------------------------------------------------------------------

MAPEOS = {
    "bank": {
        "archivo": "bank.csv",
        "columnas": [
            "id", "account_id", "posting_date", "value_date", "amount",
            "currency", "reference", "description", "transaction_type", "counterparty",
        ],
        "clave": "id",
        "campos": {
            "id": ("id", "no vacío y único", "identidad de origen inmutable"),
            "account_id": ("cuenta", "no vacío", "segmenta la conciliación"),
            "posting_date": ("fecha", "ISO-8601", "ventana de fecha y periodo"),
            "value_date": ("fecha_valor", "ISO-8601", "evidencia secundaria"),
            "amount": ("importe", "Decimal desde texto", "igualdad exacta y totales"),
            "currency": ("moneda", "COP o USD", "nunca se suman monedas distintas"),
            "reference": ("referencia", "texto", "clave de regla exacta y de grupo"),
            "description": ("descripcion", "texto", "similitud textual"),
            "transaction_type": ("tipo", "texto", "evidencia"),
            "counterparty": ("contraparte", "texto", "similitud textual"),
        },
    },
    "ledger": {
        "archivo": "ledger.csv",
        "columnas": [
            "id", "account_id", "entry_date", "value_date", "amount",
            "currency", "reference", "description", "entry_type", "counterparty",
        ],
        "clave": "id",
        "campos": {
            "id": ("id", "no vacío y único", "identidad de origen inmutable"),
            "account_id": ("cuenta", "no vacío", "segmenta la conciliación"),
            "entry_date": ("fecha", "ISO-8601", "ventana de fecha y periodo"),
            "value_date": ("fecha_valor", "ISO-8601", "evidencia secundaria"),
            "amount": ("importe", "Decimal desde texto", "igualdad exacta y totales"),
            "currency": ("moneda", "COP o USD", "nunca se suman monedas distintas"),
            "reference": ("referencia", "texto", "clave de regla exacta y de grupo"),
            "description": ("descripcion", "texto", "similitud textual"),
            "entry_type": ("tipo", "texto", "evidencia"),
            "counterparty": ("contraparte", "texto", "similitud textual"),
        },
    },
    "purchase_orders": {
        "archivo": "purchase_orders.csv",
        "columnas": [
            "po_id", "vendor_id", "vendor_name", "sku", "order_date",
            "expected_date", "quantity", "unit_price", "currency", "status",
        ],
        "clave": "po_id",
    },
    "receipts": {
        "archivo": "receipts.csv",
        "columnas": ["receipt_id", "po_id", "sku", "receipt_date", "quantity", "condition_status"],
        "clave": "receipt_id",
    },
    "invoices": {
        "archivo": "invoices.csv",
        "columnas": [
            "invoice_id", "vendor_invoice_number", "vendor_id", "vendor_name", "po_id",
            "issue_date", "sku", "quantity", "unit_price", "subtotal", "tax_rate",
            "tax", "total", "currency", "support_id", "cufe", "issuer_nit",
            "receiver_nit", "dian_status", "xml_file_name",
        ],
        "clave": "invoice_id",
    },
    "supports": {
        "archivo": "supports.csv",
        "columnas": [
            "support_id", "file_name", "document_type", "related_invoice_id",
            "declared_size_bytes", "sha256",
        ],
        "clave": "support_id",
    },
    "inventory": {
        "archivo": "inventory.csv",
        "columnas": ["sku", "description", "on_hand", "unit_cost", "currency", "preferred_vendor_id"],
        "clave": "sku",
    },
    "demand": {
        "archivo": "demand.csv",
        "columnas": ["demand_id", "sku", "date", "quantity"],
        "clave": "demand_id",
    },
    "replenishment_policy": {
        "archivo": "replenishment_policy.csv",
        "columnas": [
            "sku", "policy_version", "effective_date", "demand_window_days",
            "lead_time_days", "review_period_days", "safety_stock", "min_order_qty",
            "order_multiple", "preferred_vendor_id", "unit_price", "currency",
        ],
        "clave": "sku",
    },
}


@dataclass
class Fuente:
    """Un CSV leído, validado y con huella."""

    nombre: str
    ruta: str
    sha256: str
    bytes_totales: int
    filas: list = field(default_factory=list)
    invalidas: list = field(default_factory=list)

    @property
    def total_leidas(self):
        return len(self.filas) + len(self.invalidas)


def sha256_bytes(datos):
    return hashlib.sha256(datos).hexdigest()


def sha256_archivo(ruta):
    h = hashlib.sha256()
    with Path(ruta).open("rb") as fh:
        for bloque in iter(lambda: fh.read(65536), b""):
            h.update(bloque)
    return h.hexdigest()


def _decodificar(datos, ruta):
    if datos.startswith(b"\xef\xbb\xbf"):
        datos = datos[3:]
    try:
        return datos.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ErrorIngesta(f"{ruta}: la fuente no es UTF-8 válido ({exc.reason})") from exc


def leer_csv(ruta, nombre=None, columnas_esperadas=None):
    """Lee un CSV validando tamaño, codificación, cabecera y no vacío."""
    ruta = Path(ruta)
    nombre = nombre or ruta.stem
    if not ruta.exists():
        raise ErrorIngesta(f"{ruta}: la fuente no existe")
    datos = ruta.read_bytes()
    if len(datos) == 0:
        raise ErrorIngesta(f"{ruta}: archivo vacío")
    if len(datos) > MAX_BYTES_FUENTE:
        raise ErrorIngesta(f"{ruta}: excede el límite de {MAX_BYTES_FUENTE} bytes")
    texto = _decodificar(datos, ruta)
    lector = csv.DictReader(io.StringIO(texto, newline=""))
    cabecera = lector.fieldnames or []
    if not cabecera:
        raise ErrorIngesta(f"{ruta}: archivo sin cabecera")
    if columnas_esperadas:
        faltantes = [c for c in columnas_esperadas if c not in cabecera]
        if faltantes:
            raise ErrorIngesta(f"{ruta}: faltan columnas obligatorias {faltantes}")
    filas = [dict(f) for f in lector]
    if not filas:
        raise ErrorIngesta(f"{ruta}: la fuente no contiene filas de datos")
    return Fuente(
        nombre=nombre,
        ruta=str(ruta),
        sha256=sha256_bytes(datos),
        bytes_totales=len(datos),
        filas=filas,
    )


def cargar_fuente(clave, base=None, ruta=None):
    """Carga una fuente declarada en MAPEOS aplicando su contrato."""
    mapeo = MAPEOS[clave]
    if ruta is None:
        from .config import DATOS

        ruta = Path(base or DATOS) / mapeo["archivo"]
    return leer_csv(ruta, nombre=clave, columnas_esperadas=mapeo["columnas"])


# ---------------------------------------------------------------------------
# Normalización de movimientos
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Movimiento:
    """Fila normalizada de banco o contabilidad. Inmutable por diseño."""

    id: str
    lado: str            # "banco" | "contabilidad"
    cuenta: str
    fecha: date
    fecha_valor: date
    importe: Decimal
    moneda: str
    referencia: str
    descripcion: str
    tipo: str
    contraparte: str
    origen: str          # nombre de la fuente
    sha256_fuente: str
    lote: str = "principal"

    @property
    def texto_evidencia(self):
        return f"{self.descripcion} {self.contraparte}".strip().lower()


@dataclass
class FilaInvalida:
    id: str
    lado: str
    motivo: str
    crudo: dict
    origen: str


def _fecha(texto, campo):
    crudo = (texto or "").strip()
    if not crudo:
        raise ErrorIngesta(f"{campo}: fecha ausente")
    try:
        return datetime.strptime(crudo, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ErrorIngesta(f"{campo}: fecha no ISO-8601 ({crudo!r})") from exc


def normalizar_movimientos(fuente, lado, lote="principal"):
    """Convierte filas crudas en `Movimiento`; las que fallan quedan trazadas."""
    campo_fecha = "posting_date" if lado == "banco" else "entry_date"
    validos, invalidos, vistos = [], [], set()
    for cruda in fuente.filas:
        ident = (cruda.get("id") or "").strip()
        try:
            if not ident:
                raise ErrorIngesta("id: identificador ausente")
            if ident in vistos:
                raise ErrorIngesta(f"id: identificador duplicado en la fuente ({ident})")
            cuenta = (cruda.get("account_id") or "").strip()
            if not cuenta:
                raise ErrorIngesta("account_id: cuenta ausente")
            moneda = validar_moneda(cruda.get("currency"))
            importe = to_decimal(cruda.get("amount"), "amount")
            mov = Movimiento(
                id=ident,
                lado=lado,
                cuenta=cuenta,
                fecha=_fecha(cruda.get(campo_fecha), campo_fecha),
                fecha_valor=_fecha(cruda.get("value_date") or cruda.get(campo_fecha), "value_date"),
                importe=importe,
                moneda=moneda,
                referencia=(cruda.get("reference") or "").strip(),
                descripcion=(cruda.get("description") or "").strip(),
                tipo=(cruda.get("transaction_type") or cruda.get("entry_type") or "").strip(),
                contraparte=(cruda.get("counterparty") or "").strip(),
                origen=fuente.nombre,
                sha256_fuente=fuente.sha256,
                lote=lote,
            )
        except (ErrorIngesta, ErrorMonetario) as exc:
            invalidos.append(
                FilaInvalida(
                    id=ident or f"SIN-ID-{len(invalidos) + 1}",
                    lado=lado,
                    motivo=str(exc),
                    crudo=dict(cruda),
                    origen=fuente.nombre,
                )
            )
            continue
        vistos.add(ident)
        validos.append(mov)
    validos.sort(key=lambda m: m.id)
    return validos, invalidos


def huellas_de(rutas):
    """Huella SHA-256 por archivo, para acompañar cualquier cifra derivada."""
    return {Path(r).name: sha256_archivo(r) for r in rutas if Path(r).exists()}


def verificar_manifiesto(ruta_manifiesto, base):
    """Compara las huellas declaradas con las reales. Nunca corrige la fuente."""
    base = Path(base)
    resultados = []
    texto = Path(ruta_manifiesto).read_text(encoding="utf-8")
    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea or "  " not in linea:
            continue
        esperado, _, relativo = linea.partition("  ")
        destino = base / relativo.strip()
        if not destino.exists():
            resultados.append({"archivo": relativo.strip(), "estado": "ausente", "esperado": esperado})
            continue
        real = sha256_archivo(destino)
        resultados.append(
            {
                "archivo": relativo.strip(),
                "estado": "coincide" if real == esperado else "difiere",
                "esperado": esperado,
                "real": real,
            }
        )
    return resultados


def main(argv=None):
    """Verificación de integridad para el iniciador. Devuelve 0 si todo coincide."""
    import argparse

    from .config import ARCHIVO_MANIFIESTO, DATOS

    parser = argparse.ArgumentParser(
        prog="python -m cuadre.ingest",
        description="Comprueba las huellas SHA-256 de las fuentes sintéticas.")
    parser.add_argument("--verificar", action="store_true",
                        help="compara 03_DATOS_SINTETICOS/ contra su manifiesto")
    args = parser.parse_args(argv)
    if not args.verificar:
        parser.print_help()
        return 0

    filas = verificar_manifiesto(ARCHIVO_MANIFIESTO, DATOS)
    malas = [f for f in filas if f["estado"] != "coincide"]
    for fila in malas:
        print(f"[cuadre] {fila['estado']}: {fila['archivo']}")
    if malas:
        print(f"[cuadre] {len(malas)} de {len(filas)} archivos no coinciden con el manifiesto.")
        return 1
    print(f"[cuadre] {len(filas)} archivos verificados: las fuentes conservan su huella.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
