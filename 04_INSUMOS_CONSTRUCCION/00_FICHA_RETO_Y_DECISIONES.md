# Ficha de trabajo consolidada — Cuadre

## Fuente del alcance

La introducción autenticada de Smart Ranks establece que las finanzas operativas consumen tiempo en facturación, conciliación banco–contabilidad, cierres y pedidos, y que los errores generan descuadres, reprocesos y decisiones equivocadas.

El reto es construir una solución de software con IA que apoye cuatro funciones:

1. conciliar movimientos;
2. preparar facturas y soportes;
3. detectar descuadres;
4. sugerir pedidos.

Las prioridades literales son exactitud, control humano en pasos críticos y trazabilidad de cada cifra. Se espera un sistema demostrable para una pyme, sobre un caso realista y genérico, sin datos privados.

## Decisión sobre los datos

Smart Ranks no publicó un paquete descargable, contratos de columnas, tolerancias, plantilla README ni prueba en vivo adicional. Por tanto:

- el paquete `03_DATOS_SINTETICOS/` es el escenario principal autorizado para esta construcción;
- todos sus datos se declaran ficticios y generados por el participante;
- sus tolerancias, materialidad y política de pedidos son supuestos demostrativos explícitos, no reglas atribuidas a Smart Ranks;
- la demostración en vivo definida aquí es una prueba propia, transparente y reproducible;
- no se debe pedir otro paquete ni detener la construcción esperando materiales inexistentes.

## Precedencia única

1. Alcance literal de los cuatro flujos y prioridades de Smart Ranks.
2. `CLAUDE.md`.
3. `03_DATOS_SINTETICOS/demo_configuration.json` y este documento.
4. `01_ESPECIFICACION_FINAL.md`.
5. `02_CRITERIOS_ACEPTACION.md`.
6. Los restantes documentos de `04_INSUMOS_CONSTRUCCION/`.

## Decisiones cerradas

- Aplicación local en español, sin autenticación productiva.
- Python, SQLite, HTML, CSS y JavaScript, priorizando biblioteca estándar.
- Motor determinista para todas las cifras.
- IA local por reglas como funcionamiento predeterminado; cualquier integración real es opcional.
- Ana prepara, Carlos revisa y Elena audita.
- Cero tolerancia monetaria en el escenario principal; ventana de fecha y similitud textual solo para candidatos sugeridos.
- Todos los grupos y sugerencias exigen revisión humana.
- Ninguna sugerencia crea una orden de compra.
- DIAN siempre se identifica como simulada.
- El código final se construye y prueba durante la sesión registrada de Claude Code.

