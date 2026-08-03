# Prueba en vivo y guion de demostración

## Objetivo

Demostrar que un dato nuevo atraviesa validación, cálculo determinista, explicación, decisión humana y trazabilidad sin modificar las fuentes originales.

## Preparación

- Ejecutar previamente el escenario principal.
- Mantener el sistema en modo local, con Ana seleccionada.
- Tener disponibles `03_DATOS_SINTETICOS/prueba_en_vivo/live_bank.csv` y `live_ledger.csv`.
- No alterar los CSV principales.

## Secuencia de máximo tres minutos

| Tiempo | Acción | Evidencia |
|---|---|---|
| 0:00–0:25 | Mostrar centro de cierre | periodo, totales, cobertura y bloqueo por pendientes |
| 0:25–0:55 | Abrir mesa de conciliación | exacto, sugerido, grupo y ambigüedad |
| 0:55–1:20 | Mostrar factura `INV-004` | diferencia de precio y revisión humana |
| 1:20–1:40 | Mostrar `SKU-001` y `SKU-008` | sugerencia explicable y negativa sin política |
| 1:40–2:20 | Importar los dos CSV de prueba en vivo | nuevo match `LIVE-001` por 438.500 COP |
| 2:20–2:40 | Cambiar de Ana a Carlos y confirmar con motivo | segregación de funciones |
| 2:40–2:52 | Abrir trazabilidad `LIVE-001` | fuente → regla → decisión → huella |
| 2:52–3:00 | Cierre verbal | IA explica; código calcula; persona decide |

## Resultado esperado

- Una fila nueva por fuente, sin reutilización.
- Coincidencia exacta 1:1 por `BANCO-001`, COP, `438500.00` y `LIVE-001`.
- La importación no sobrescribe la corrida principal.
- La decisión de Carlos incluye motivo, fecha, rol y evidencia.
- La cadena de auditoría sigue válida.

## Plan de contingencia

Si la carga falla, mostrar el error y su evidencia; no editar la base durante la demo. Reiniciar con `INICIAR_CUADRE.ps1` y usar nuevamente los archivos originales. La falla nunca se oculta ni se reemplaza con una captura.

