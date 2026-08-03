# EJECUTAR AHORA — Cuadre final

Esta carpeta es un paquete autocontenido de construcción: incluye especificación, contratos, reglas, datos sintéticos, resultados esperados, plantilla README y prueba en vivo. Claude Code debe crear aquí la solución completa inmediatamente. No necesita solicitar otros insumos de Smart Ranks.

## Preparación en PowerShell

1. Copia completa esta carpeta al lugar de trabajo oficial, incluyendo `03_DATOS_SINTETICOS/` y `04_INSUMOS_CONSTRUCCION/`.
2. Confirma que `MANIFIESTO_SHA256.txt` y `EXPECTED_RESULTS.json` están presentes.
3. Configura en la terminal la dirección del proxy exactamente como la entrega Smart Ranks. Conserva ese valor únicamente en la variable de entorno de la sesión.
4. Entra en la carpeta oficial.
5. Inicia Claude Code:

   `claude --model opus`

6. Selecciona esfuerzo `high` con `/effort` y confirma modelo/conexión con `/status`.
7. Pega una sola vez el contenido de `PROMPT_UNICO.txt`.
8. Aprueba únicamente permisos necesarios para editar la carpeta, ejecutar la aplicación y correr pruebas.
9. Al finalizar revisa `/usage`, conserva la evidencia permitida y ejecuta `02_CRITERIOS_ACEPTACION.md`.

## Resultado esperado de la primera respuesta

Claude puede resumir en pocas líneas lo que encontró, pero debe comenzar a crear archivos y ejecutar pruebas en el mismo turno. La respuesta “esta carpeta sirve para analizar o preparar” es incorrecta. La interpretación válida es:

> Debo ensamblar y construir la solución final ahora, en esta carpeta, usando el paquete sintético incluido, hasta dejar pruebas y documentación completas.

## Modelo y consumo

Usa el alias `opus`, que selecciona el Opus más capaz permitido por la cuenta o el gateway. El esfuerzo `high` equilibra razonamiento y consumo. Mantén una sola sesión, una sola especificación y una sola suite final. Consulta `/usage` al inicio y al cierre.

Fuentes: [modelos de Claude Code](https://code.claude.com/docs/en/model-config), [costos y tokens](https://code.claude.com/docs/en/costs) y [prácticas recomendadas](https://code.claude.com/docs/en/best-practices).
