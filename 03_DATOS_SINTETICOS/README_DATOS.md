# Paquete sintético Cuadre

## Naturaleza

`CUADRE-SYNTH-2026-07-V2` es un caso ficticio, realista y reproducible creado para demostrar el reto Cuadre. Smart Ranks no publicó archivos adicionales para esta competencia. Ningún nombre, NIT, CUFE, soporte, importe o movimiento pertenece a una empresa o persona real.

El escenario principal está en CSV para que la aplicación lo procese con biblioteca estándar. `DATOS_SINTETICOS_CUADRE.xlsx` es una vista humana de los mismos datos y contiene una hoja `Checks`; no es la fuente autoritativa del motor.

## Inventario

| Archivo | Filas | Función |
|---|---:|---|
| `bank.csv` | 120 | Movimientos bancarios |
| `ledger.csv` | 120 | Registros contables |
| `purchase_orders.csv` | 12 | Pedidos de compra |
| `receipts.csv` | 9 | Recepciones |
| `invoices.csv` | 12 | Facturas demostrativas |
| `supports.csv` | 11 | Metadatos y huellas de soportes |
| `inventory.csv` | 8 | Existencias |
| `demand.csv` | 240 | Demanda diaria por SKU |
| `replenishment_policy.csv` | 7 | Políticas versionadas; `SKU-008` queda sin política deliberadamente |
| `demo_configuration.json` | — | Periodo, usuarios, reglas, supuestos y límites |
| `EXPECTED_RESULTS.json` | — | Oráculo de pruebas independiente |
| `prueba_en_vivo/live_bank.csv` | 1 | Movimiento nuevo para demostración |
| `prueba_en_vivo/live_ledger.csv` | 1 | Contrapartida nueva para demostración |
| `soportes/*.txt` | 11 | Evidencia ficticia; `INV-007` carece de soporte deliberadamente |
| `MANIFIESTO_SHA256.txt` | — | Huellas de integridad |

## Casos diseñados

- 85 coincidencias exactas 1:1.
- 12 sugerencias 1:1 por importe exacto, fecha cercana y texto relacionado.
- 5 grupos 1:N, 4 grupos N:1 y 2 grupos N:N.
- 2 filas ambiguas por fuente.
- 4 movimientos bancarios y 3 contables sin pareja.
- Totales iguales por moneda aunque existan pendientes: el cierre debe permanecer bloqueado.
- Facturas completas, parciales, con diferencia de cantidad o precio, sin pedido, sin recepción, sin soporte, duplicadas y pendientes de revisión.
- Pedidos con recomendación, sin necesidad y sin política.

## Totales de control

| Fuente | COP | USD |
|---|---:|---:|
| Banco | 22.583.640,00 | 854,85 |
| Contabilidad | 22.583.640,00 | 854,85 |

La igualdad de totales no demuestra que la conciliación esté completa. Es análoga a tener el mismo número de pasajeros al inicio y al final: todavía debe comprobarse que cada persona sea la correcta.

## Reglas de uso

1. Leer los CSV como UTF-8 y no modificarlos.
2. Calcular dinero con `Decimal` desde texto.
3. Verificar las huellas antes de procesar.
4. Crear una copia de trabajo o persistir resultados en SQLite.
5. Contrastar la implementación con `EXPECTED_RESULTS.json`.
6. No presentar campos DIAN como reales: son simulados y no acreditan cumplimiento tributario.

