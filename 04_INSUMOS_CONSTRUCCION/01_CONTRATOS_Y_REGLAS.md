# Contratos de datos y reglas — Cuadre

La fuente exacta de columnas son los encabezados de cada CSV. Este documento explica su significado; no autoriza renombrar o sobrescribir los archivos fuente.

## Movimientos

`bank.csv`: `id,account_id,posting_date,value_date,amount,currency,reference,description,transaction_type,counterparty`.

`ledger.csv`: `id,account_id,entry_date,value_date,amount,currency,reference,description,entry_type,counterparty`.

- `amount`: decimal con punto; positivo = entrada/crédito, negativo = salida/débito.
- `currency`: `COP` o `USD`; nunca sumar monedas diferentes.
- `id`: identidad de origen inmutable.
- `reference`, descripción y contraparte: evidencia de matching, no autoridad para cambiar importes.

Orden de matching:

1. 1:1 exacto: cuenta, moneda, importe y referencia idénticos y únicos.
2. 1:1 sugerido: importe exacto, máximo tres días y similitud textual ≥0,72.
3. 1:N y N:1: referencia compartida, misma moneda y suma exacta.
4. N:N: grupos de máximo cuatro filas por lado, referencia compartida y suma exacta.
5. Empates equivalentes: `ambiguo`, sin selección automática.
6. Sin candidato: `pendiente`.

La tolerancia monetaria es `0.00` para COP y USD. El algoritmo es estable por identificador y una fila no puede reutilizarse.

## Pedido, recepción, factura y soporte

- `purchase_orders.csv`: `po_id,vendor_id,vendor_name,sku,order_date,expected_date,quantity,unit_price,currency,status`.
- `receipts.csv`: `receipt_id,po_id,sku,receipt_date,quantity,condition_status`.
- `invoices.csv`: identificadores de factura/proveedor/pedido, fecha, SKU, cantidad, precio, subtotal, impuesto, total, moneda, soporte y campos DIAN simulados.
- `supports.csv`: identificador, nombre, tipo, factura, tamaño y SHA-256.

Validar en este orden: duplicado → pedido → recepción → proveedor/moneda/SKU → cantidades → precio → aritmética → soporte → estado DIAN simulado. Para duplicados, ordenar por fecha e identificador: la primera aparición conserva su estado funcional y las posteriores se marcan `duplicado`.

El sistema puede conservar varias alertas, pero muestra un estado primario estable. `duplicado` tiene máxima prioridad; `simulado_rechazado` produce `pendiente_revision`; después siguen ausencia de pedido/recepción/soporte, cantidad, precio y recepción parcial. Así, `INV-011` queda `pendiente_revision` y conserva como evidencia secundaria que `PO-008` tiene recepción parcial.

La aritmética esperada es:

`subtotal = cantidad × precio_unitario`  
`impuesto = subtotal × tasa`  
`total = subtotal + impuesto`

Todos los cálculos usan `Decimal`. Los NIT, CUFE, XML y estados DIAN son ficticios; no calcular CUFE ni validar UBL.

## Inventario y reposición

- `inventory.csv`: existencia y costo por SKU.
- `demand.csv`: demanda diaria.
- `replenishment_policy.csv`: política versionada.
- Pedidos y recepciones determinan el inventario en tránsito.

Fórmulas:

`tránsito = cantidades de pedidos abiertos/parciales − recepciones`  
`posición = existencia + tránsito`  
`demanda_diaria = demanda de la ventana ÷ días de la ventana`  
`punto_reorden = demanda_diaria × plazo + seguridad`  
`objetivo = demanda_diaria × (plazo + periodo_revision) + seguridad`  
`cantidad_base = max(0, objetivo − posición)`

Si `cantidad_base > 0`, aplicar mínimo y redondear hacia arriba al múltiplo. Sin política, devolver `sin_politica`; nunca inferirla. El simulador puede variar demanda entre −20 % y +50 % y sumar de 0 a 15 días de plazo sin persistir el escenario.

## Control humano y cierre

- Solo exactos 1:1 pueden clasificarse automáticamente.
- Sugerencias, grupos, facturas inconsistentes, excepciones y pedidos requieren persona.
- Ana no aprueba lo que preparó; Carlos revisa; Elena no escribe.
- Resolver o cerrar exige motivo y evidencia.
- Igualdad de totales no basta: deben estar clasificadas todas las filas y no existir excepciones críticas abiertas.

Los valores completos, versiones y materialidad están en `03_DATOS_SINTETICOS/demo_configuration.json`.
