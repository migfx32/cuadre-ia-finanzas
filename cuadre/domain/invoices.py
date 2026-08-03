"""Comparación de tres vías: pedido ↔ recepción ↔ factura/soporte.

Orden de validación fijado por el contrato:

    duplicado → pedido → recepción → proveedor/moneda/SKU → cantidades →
    precio → aritmética → soporte → estado DIAN simulado

El sistema conserva **todas** las alertas encontradas, pero muestra un estado
primario estable elegido por prioridad. Así `INV-011` queda `pendiente_revision`
por DIAN simulado rechazado y conserva como evidencia secundaria que `PO-008`
tiene recepción parcial.

Advertencia permanente: los campos DIAN son **simulados**. No se calcula CUFE,
no se valida UBL y nada de esto acredita cumplimiento tributario.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation

from ..money import ZERO, cuantizar, money_str, to_decimal

AVISO_DIAN = "validación DIAN simulada"

# Prioridad descendente. `duplicado` gana siempre.
PRIORIDAD_ESTADOS = (
    "duplicado",
    "pendiente_revision",
    "sin_pedido",
    "sin_recepcion",
    "sin_soporte",
    "cantidad_inconsistente",
    "precio_inconsistente",
    "recepcion_parcial",
    "completo",
)

ESTADOS_QUE_EXIGEN_PERSONA = tuple(e for e in PRIORIDAD_ESTADOS if e != "completo")


@dataclass
class Alerta:
    codigo: str
    severidad: str          # "critica" | "alta" | "media" | "informativa"
    mensaje: str
    evidencia: dict = field(default_factory=dict)

    def a_json(self):
        return {
            "codigo": self.codigo,
            "severidad": self.severidad,
            "mensaje": self.mensaje,
            "evidencia": self.evidencia,
        }


@dataclass
class ResultadoFactura:
    invoice_id: str
    estado_primario: str
    alertas: list
    comparacion: dict
    dian: dict
    requiere_revision: bool
    huellas: dict
    version_regla: str

    def a_json(self):
        return {
            "invoice_id": self.invoice_id,
            "estado_primario": self.estado_primario,
            "estados_secundarios": [a.codigo for a in self.alertas if a.codigo != self.estado_primario],
            "alertas": [a.a_json() for a in self.alertas],
            "comparacion": self.comparacion,
            "dian": self.dian,
            "requiere_revision": self.requiere_revision,
            "huellas": self.huellas,
            "version_regla": self.version_regla,
        }


def _fecha(texto):
    try:
        return datetime.strptime((texto or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def _entero(texto, campo):
    """Cantidad entera estricta.

    El contrato de `invoices`, `purchase_orders` y `receipts` declara unidades
    enteras. Truncar `1.5` a `1` —lo que hacía `int(Decimal(...))`— habría
    fabricado en silencio una cifra que nadie escribió y que habría cuadrado sin
    ser cierta. Un valor fraccionario es un rechazo explícito, no un redondeo.
    `10.00` sigue siendo válido: su valor es entero.
    """
    crudo = (texto or "").strip()
    if crudo == "":
        raise ValueError(f"{campo}: cantidad ausente")
    try:
        valor = Decimal(crudo)
    except InvalidOperation as exc:
        raise ValueError(f"{campo}: cantidad no numérica ({crudo!r})") from exc
    if valor != valor.to_integral_value():
        raise ValueError(
            f"{campo}: el contrato exige unidades enteras y llegó {crudo!r}. "
            "No se redondea ni se trunca: la fila se rechaza para revisión humana."
        )
    return int(valor)


def evaluar_facturas(fuentes, cfg):
    """Evalúa las 12 facturas del escenario contra pedidos, recepciones y soportes."""
    facturas = fuentes["invoices"].filas
    pedidos = {r["po_id"]: r for r in fuentes["purchase_orders"].filas}
    soportes = {r["support_id"]: r for r in fuentes["supports"].filas}

    recepciones_por_po = {}
    for r in fuentes["receipts"].filas:
        recepciones_por_po.setdefault(r["po_id"], []).append(r)

    huellas = {k: v.sha256 for k, v in fuentes.items()
               if k in ("invoices", "purchase_orders", "receipts", "supports")}

    # Paso 1: duplicados. Orden estable por (fecha, invoice_id); la primera
    # aparición conserva su estado funcional, las posteriores son `duplicado`.
    vistos = {}
    duplicadas = {}
    for f in sorted(facturas, key=lambda r: ((r.get("issue_date") or ""), r.get("invoice_id") or "")):
        clave = ((f.get("vendor_id") or "").strip(), (f.get("vendor_invoice_number") or "").strip())
        if not clave[1]:
            continue
        if clave in vistos:
            duplicadas[f["invoice_id"]] = vistos[clave]
        else:
            vistos[clave] = f["invoice_id"]

    resultados = []
    for f in sorted(facturas, key=lambda r: r["invoice_id"]):
        resultados.append(
            _evaluar_una(f, pedidos, recepciones_por_po, soportes, duplicadas, cfg, huellas)
        )
    return resultados


def _evaluar_una(f, pedidos, recepciones_por_po, soportes, duplicadas, cfg, huellas):
    inv = f["invoice_id"]
    alertas = []
    comparacion = {"invoice_id": inv, "vendor_id": f.get("vendor_id"), "sku": f.get("sku")}

    moneda = (f.get("currency") or "").strip().upper()
    cantidad_fac = _entero(f.get("quantity"), "quantity")
    precio_fac = to_decimal(f.get("unit_price"), "unit_price")
    subtotal_dec = to_decimal(f.get("subtotal"), "subtotal")
    tasa = to_decimal(f.get("tax_rate"), "tax_rate")
    impuesto_dec = to_decimal(f.get("tax"), "tax")
    total_dec = to_decimal(f.get("total"), "total")

    # --- duplicado (máxima prioridad) --------------------------------------
    if inv in duplicadas:
        alertas.append(Alerta(
            "duplicado", "critica",
            f"Misma numeración de proveedor {f.get('vendor_invoice_number')!r} y mismo proveedor "
            f"{f.get('vendor_id')} que {duplicadas[inv]}. La primera aparición conserva su estado; "
            "esta se marca duplicado.",
            {"factura_original": duplicadas[inv], "numero_proveedor": f.get("vendor_invoice_number")},
        ))

    # --- pedido -------------------------------------------------------------
    po_id = (f.get("po_id") or "").strip()
    pedido = pedidos.get(po_id) if po_id else None
    if not po_id:
        alertas.append(Alerta(
            "sin_pedido", "alta",
            "La factura no referencia un pedido de compra. No hay precio ni cantidad pactada contra la cual comparar.",
            {"po_id": ""},
        ))
    elif pedido is None:
        alertas.append(Alerta(
            "sin_pedido", "alta",
            f"El pedido {po_id} referenciado por la factura no existe en purchase_orders.csv.",
            {"po_id": po_id},
        ))

    # --- recepción ----------------------------------------------------------
    recepciones = recepciones_por_po.get(po_id, []) if po_id else []
    recibido = sum(_entero(r.get("quantity"), "quantity") for r in recepciones)
    if pedido is not None and not recepciones:
        alertas.append(Alerta(
            "sin_recepcion", "alta",
            f"El pedido {po_id} no registra ninguna recepción. No se puede confirmar que la mercancía llegó.",
            {"po_id": po_id, "estado_pedido": pedido.get("status")},
        ))

    cantidad_ped = _entero(pedido.get("quantity"), "quantity") if pedido else None
    precio_ped = to_decimal(pedido.get("unit_price"), "unit_price") if pedido else None

    comparacion.update({
        "moneda": moneda,
        "cantidad_pedida": cantidad_ped,
        "cantidad_recibida": recibido if recepciones else (0 if pedido else None),
        "cantidad_facturada": cantidad_fac,
        "precio_pactado": money_str(precio_ped) if precio_ped is not None else None,
        "precio_facturado": money_str(precio_fac),
        "recepciones": [r["receipt_id"] for r in sorted(recepciones, key=lambda r: r["receipt_id"])],
        "po_id": po_id or None,
        "estado_pedido": pedido.get("status") if pedido else None,
    })

    # --- proveedor / moneda / SKU ------------------------------------------
    if pedido is not None:
        if (pedido.get("vendor_id") or "").strip() != (f.get("vendor_id") or "").strip():
            alertas.append(Alerta(
                "proveedor_inconsistente", "alta",
                f"Proveedor de la factura ({f.get('vendor_id')}) distinto del pedido ({pedido.get('vendor_id')}).",
                {"factura": f.get("vendor_id"), "pedido": pedido.get("vendor_id")},
            ))
        if (pedido.get("currency") or "").strip().upper() != moneda:
            alertas.append(Alerta(
                "moneda_inconsistente", "critica",
                f"Moneda de la factura ({moneda}) distinta de la del pedido ({pedido.get('currency')}). "
                "Nunca se comparan importes de monedas distintas.",
                {"factura": moneda, "pedido": pedido.get("currency")},
            ))
        if (pedido.get("sku") or "").strip() != (f.get("sku") or "").strip():
            alertas.append(Alerta(
                "sku_inconsistente", "alta",
                f"SKU de la factura ({f.get('sku')}) distinto del pedido ({pedido.get('sku')}).",
                {"factura": f.get("sku"), "pedido": pedido.get("sku")},
            ))

    # --- cantidades ---------------------------------------------------------
    if pedido is not None:
        if cantidad_fac > cantidad_ped:
            alertas.append(Alerta(
                "cantidad_inconsistente", "critica",
                f"Se facturan {cantidad_fac} unidades contra {cantidad_ped} pedidas "
                f"(diferencia {cantidad_fac - cantidad_ped}).",
                {"pedida": cantidad_ped, "facturada": cantidad_fac, "recibida": recibido},
            ))
        elif recepciones and cantidad_fac > recibido:
            alertas.append(Alerta(
                "cantidad_inconsistente", "critica",
                f"Se facturan {cantidad_fac} unidades contra {recibido} efectivamente recibidas.",
                {"pedida": cantidad_ped, "facturada": cantidad_fac, "recibida": recibido},
            ))
        elif recepciones and recibido < cantidad_ped:
            alertas.append(Alerta(
                "recepcion_parcial", "media",
                f"El pedido {po_id} pidió {cantidad_ped} y se recibieron {recibido}. "
                f"La factura por {cantidad_fac} corresponde a la entrega parcial.",
                {"pedida": cantidad_ped, "recibida": recibido, "facturada": cantidad_fac},
            ))

    # --- precio -------------------------------------------------------------
    if precio_ped is not None and precio_fac != precio_ped:
        diferencia = cuantizar(precio_fac - precio_ped)
        alertas.append(Alerta(
            "precio_inconsistente", "critica",
            f"Precio facturado {money_str(precio_fac)} {moneda} contra precio pactado "
            f"{money_str(precio_ped)} {moneda} (diferencia {money_str(diferencia)} por unidad, "
            f"{money_str(diferencia * cantidad_fac)} en la línea).",
            {
                "precio_pactado": money_str(precio_ped),
                "precio_facturado": money_str(precio_fac),
                "diferencia_unitaria": money_str(diferencia),
                "impacto_linea": money_str(diferencia * cantidad_fac),
            },
        ))

    # --- aritmética ---------------------------------------------------------
    subtotal_esp = cuantizar(precio_fac * Decimal(cantidad_fac))
    impuesto_esp = cuantizar(subtotal_esp * tasa)
    total_esp = cuantizar(subtotal_esp + impuesto_esp)
    aritmetica = {
        "subtotal_declarado": money_str(subtotal_dec),
        "subtotal_recalculado": money_str(subtotal_esp),
        "impuesto_declarado": money_str(impuesto_dec),
        "impuesto_recalculado": money_str(impuesto_esp),
        "total_declarado": money_str(total_dec),
        "total_recalculado": money_str(total_esp),
        "tasa": str(tasa),
        "formula": "subtotal = cantidad × precio_unitario; impuesto = subtotal × tasa; total = subtotal + impuesto",
    }
    desvios = []
    if cuantizar(subtotal_dec) != subtotal_esp:
        desvios.append(f"subtotal {money_str(subtotal_dec)} ≠ {money_str(subtotal_esp)}")
    if cuantizar(impuesto_dec) != impuesto_esp:
        desvios.append(f"impuesto {money_str(impuesto_dec)} ≠ {money_str(impuesto_esp)}")
    if cuantizar(total_dec) != total_esp:
        desvios.append(f"total {money_str(total_dec)} ≠ {money_str(total_esp)}")
    aritmetica["cuadra"] = not desvios
    if desvios:
        alertas.append(Alerta(
            "aritmetica_inconsistente", "critica",
            "La aritmética declarada no reproduce el recálculo con Decimal: " + "; ".join(desvios),
            aritmetica,
        ))
    comparacion["aritmetica"] = aritmetica

    # --- soporte ------------------------------------------------------------
    sup_id = (f.get("support_id") or "").strip()
    soporte = soportes.get(sup_id) if sup_id else None
    if not sup_id or soporte is None:
        alertas.append(Alerta(
            "sin_soporte", "alta",
            "La factura no tiene soporte asociado en supports.csv. Sin evidencia documental no se aprueba.",
            {"support_id": sup_id or None},
        ))
        comparacion["soporte"] = None
    else:
        comparacion["soporte"] = {
            "support_id": soporte["support_id"],
            "archivo": soporte["file_name"],
            "tipo": soporte["document_type"],
            "bytes_declarados": soporte["declared_size_bytes"],
            "sha256": soporte["sha256"],
        }
        if (soporte.get("related_invoice_id") or "").strip() != inv:
            alertas.append(Alerta(
                "soporte_inconsistente", "alta",
                f"El soporte {sup_id} declara pertenecer a {soporte.get('related_invoice_id')} y no a {inv}.",
                {"support_id": sup_id, "declara": soporte.get("related_invoice_id")},
            ))

    # --- estado DIAN simulado ----------------------------------------------
    dian_status = (f.get("dian_status") or "").strip()
    dian = {
        "aviso": AVISO_DIAN,
        "estado_simulado": dian_status,
        "cufe_simulado": f.get("cufe"),
        "nit_emisor_simulado": f.get("issuer_nit"),
        "nit_receptor_simulado": f.get("receiver_nit"),
        "xml_simulado": f.get("xml_file_name"),
        "cufe_calculado": False,
        "ubl_validado": False,
        "acredita_cumplimiento_tributario": False,
    }
    if dian_status == "simulado_rechazado":
        alertas.append(Alerta(
            "pendiente_revision", "critica",
            f"El estado DIAN simulado es 'simulado_rechazado' ({AVISO_DIAN}). La factura queda "
            "pendiente de revisión humana antes de cualquier pago.",
            {"estado_simulado": dian_status, "aviso": AVISO_DIAN},
        ))

    # --- estado primario ----------------------------------------------------
    codigos = {a.codigo for a in alertas}
    estado = "completo"
    for candidato in PRIORIDAD_ESTADOS:
        if candidato in codigos:
            estado = candidato
            break
    if estado == "completo" and codigos:
        # Alertas fuera de la escala de estados (proveedor, moneda, SKU, soporte
        # inconsistente, aritmética) nunca dejan una factura como completa.
        estado = "pendiente_revision"

    return ResultadoFactura(
        invoice_id=inv,
        estado_primario=estado,
        alertas=alertas,
        comparacion=comparacion,
        dian=dian,
        requiere_revision=estado != "completo",
        huellas=huellas,
        version_regla=cfg.version_reglas,
    )
