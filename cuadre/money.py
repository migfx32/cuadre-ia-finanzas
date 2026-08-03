"""Aritmética financiera determinista.

Regla única del proyecto: todo importe entra como texto y se convierte a
`Decimal`. Nunca se usa `float` para dinero. Cada moneda se controla por
separado; sumar monedas distintas es un error del programa, no un redondeo.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

CENTS = Decimal("0.01")
ZERO = Decimal("0.00")

MONEDAS_SOPORTADAS = ("COP", "USD")


class ErrorMonetario(ValueError):
    """Importe, moneda o combinación no representable."""


def to_decimal(texto, campo="importe"):
    """Convierte texto de origen a Decimal sin pasar por float."""
    if isinstance(texto, Decimal):
        return texto
    if texto is None:
        raise ErrorMonetario(f"{campo}: valor ausente")
    crudo = str(texto).strip()
    if crudo == "":
        raise ErrorMonetario(f"{campo}: valor vacío")
    # Se acepta solamente el formato del contrato: decimal con punto.
    if "," in crudo:
        raise ErrorMonetario(f"{campo}: separador de miles no permitido ({crudo!r})")
    try:
        valor = Decimal(crudo)
    except InvalidOperation as exc:  # pragma: no cover - mensaje defensivo
        raise ErrorMonetario(f"{campo}: no es un decimal válido ({crudo!r})") from exc
    if not valor.is_finite():
        raise ErrorMonetario(f"{campo}: valor no finito ({crudo!r})")
    return valor


def cuantizar(valor):
    """Normaliza a dos decimales con redondeo comercial explícito."""
    with localcontext() as ctx:
        ctx.prec = 34
        return Decimal(valor).quantize(CENTS, rounding=ROUND_HALF_UP)


def money_str(valor):
    """Representación canónica y estable para JSON, huellas y comparaciones."""
    return str(cuantizar(valor))


def suma(valores):
    """Suma exacta de una secuencia de Decimal."""
    total = ZERO
    for v in valores:
        total += Decimal(v)
    return cuantizar(total)


def validar_moneda(codigo, campo="currency"):
    codigo = (codigo or "").strip().upper()
    if codigo not in MONEDAS_SOPORTADAS:
        raise ErrorMonetario(f"{campo}: moneda no soportada ({codigo!r})")
    return codigo


def formato_humano(valor, moneda):
    """Formato de lectura para la interfaz. No se usa para calcular."""
    v = cuantizar(valor)
    signo = "-" if v < 0 else ""
    entero, _, dec = str(abs(v)).partition(".")
    grupos = []
    while len(entero) > 3:
        grupos.insert(0, entero[-3:])
        entero = entero[:-3]
    grupos.insert(0, entero)
    if moneda == "COP":
        return f"{signo}{'.'.join(grupos)},{dec} COP"
    return f"{signo}{','.join(grupos)}.{dec} {moneda}"
