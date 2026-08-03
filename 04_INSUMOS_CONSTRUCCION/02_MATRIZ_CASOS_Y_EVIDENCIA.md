# Matriz de requisitos, casos y evidencia

| ID | Requisito | Caso incluido | Resultado verificable | Evidencia final |
|---|---|---|---|---|
| R1 | Conciliar 1:1 | `EX-*`, `SG*` | 85 exactos y 12 sugeridos | panel + pruebas |
| R2 | Conciliar grupos | `G1N-*`, `GN1-*`, `GNN-*` | 5 grupos 1:N, 4 N:1 y 2 N:N | grupo, suma y regla |
| R3 | No forzar ambigüedad | `AMB-01` | dos filas por lado permanecen ambiguas | expediente humano |
| R4 | Conservar pendientes | `P-B-*`, `P-L-*` | 4 bancarios y 3 contables sin pareja | conteo y trazabilidad |
| R5 | Separar monedas | COP y USD | totales independientes | controles por moneda |
| R6 | No cerrar por totales iguales | pendientes con efecto neto igual | cierre bloqueado | razón de bloqueo |
| R7 | Factura completa | `INV-001`, `006`, `008`, `010` | `completo` | comparación 3 vías |
| R8 | Recepción parcial | `INV-002` | `recepcion_parcial` | pedido y recepción |
| R9 | Cantidad/precio | `INV-003`, `INV-004` | estados inconsistentes | diferencia visible |
| R10 | Faltantes | `INV-005`, `007`, `009` | sin recepción/soporte/pedido | expediente |
| R11 | Duplicado | `INV-012` respecto de `INV-008` | segunda aparición `duplicado` | regla y IDs |
| R12 | DIAN simulada | `INV-011` y todos los CUFE | advertencia permanente | interfaz + README |
| R13 | Sugerir pedido | `SKU-001`, `003`, `004` | cantidad, costo y fórmula | módulo pedidos |
| R14 | No sugerir innecesario | `SKU-002`, `005`, `006`, `007` | cantidad cero | evidencia de posición |
| R15 | Rechazar sin política | `SKU-008` | `sin_politica` | negativa segura |
| R16 | Roles | Ana/Carlos/Elena | segregación validada en servidor | pruebas de permisos |
| R17 | Auditoría | toda decisión | cadena SHA-256 verificable | exportación CSV/JSON |
| R18 | IA sin autoridad | explicación manipuladora simulada | cifras y estados no cambian | prueba automática |
| R19 | Rendimiento | 240 movimientos | <2 segundos local | medición repetible |
| R20 | Prueba en vivo | `prueba_en_vivo/*.csv` | coincidencia nueva trazable | video antes de 2:45 |

## Oráculo

`03_DATOS_SINTETICOS/EXPECTED_RESULTS.json` es el resultado esperado independiente. Las pruebas deben recalcularlo desde los CSV; no deben copiar sus resultados dentro del motor.

## Totales mínimos de aceptación

- Banco: 120 filas.
- Contabilidad: 120 filas.
- COP por fuente: `22583640.00`.
- USD por fuente: `854.85`.
- Facturas: 12.
- Pedidos: 12.
- Demanda: 240 filas.
- Soportes presentes: 11.
- Políticas: 7 para 8 SKU.

