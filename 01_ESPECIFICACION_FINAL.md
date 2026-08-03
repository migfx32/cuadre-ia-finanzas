# Especificación final — Cuadre

## Instrucción ejecutiva

Construye ahora esta especificación completa en la carpeta actual. Implementa, prueba, corrige y documenta la solución final; no te detengas después de analizarla o proponer un plan.

## 1. Objetivo y resultado

Construir una aplicación local en español para una pyme que apoye cuatro tareas financieras:

1. conciliar movimientos bancarios contra registros contables;
2. preparar y verificar facturas y soportes;
3. detectar descuadres y gestionar excepciones;
4. sugerir pedidos a proveedores sin emitirlos automáticamente.

Las prioridades son exactitud, control humano en pasos críticos y trazabilidad de cada cifra. El caso principal utiliza `03_DATOS_SINTETICOS/`, creado de manera ficticia y transparente porque Smart Ranks no publicó archivos adicionales. El resultado debe sentirse como un centro de cierre financiero, funcionar de punta a punta y poder demostrarse en tres minutos.

## 2. Arquitectura y entregables

Implementa con Python y SQLite en el servidor y HTML, CSS y JavaScript en la interfaz, sin servicios de nube obligatorios. Prioriza biblioteca estándar. Enlaza exclusivamente a `127.0.0.1` y crea:

- `INICIAR_CUADRE.ps1`;
- paquete Python organizado por dominio, servicios, persistencia y servidor;
- interfaz adaptable en `static/`;
- datos sintéticos fuente conservados sin modificación y resultados derivados separados;
- pruebas automáticas;
- `.claude/skills/cuadre-financiero/SKILL.md`;
- README basado en `04_INSUMOS_CONSTRUCCION/04_README_ENTREGA_PLANTILLA.md`;
- `DECISIONES.md`, `MATRIZ_EVIDENCIA.md`, `INFORME_VALIDACION.md` y `GUION_DEMO_3_MIN.md`.

La Skill debe declarar qué hace y cuándo usarla, guiar la validación, invocar el motor determinista y producir explicaciones con evidencia. El tablero web es el Artifact funcional. Integra MCP únicamente cuando una fuente externa necesaria y autorizada lo justifique.

## 3. Adaptación de datos

Inspecciona primero `03_DATOS_SINTETICOS/` y crea un mapeo explícito `campo CSV → campo interno → validación → uso`. Los encabezados incluidos son la fuente de verdad; los contratos conceptuales mínimos son:

- movimientos: identificador, fecha, fecha valor, importe, moneda, referencia, descripción, cuenta, tipo y contraparte;
- pedidos: pedido, proveedor, producto, cantidad, precio, moneda, fechas y estado;
- recepciones: recepción, pedido, producto, cantidad y fecha;
- facturas: factura, pedido, proveedor, fecha, cantidad, precio, subtotal, impuesto, total, moneda y soporte;
- inventario/demanda/política: producto, existencia, demanda fechada, proveedor, plazo, seguridad, mínimo, múltiplo, precio, moneda y versión.

Adapta nombres diferentes sin alterar el archivo fuente. Valida UTF-8, columnas, archivo vacío, identificadores, duplicados, fechas, importes, monedas y cuentas. Conserva huella SHA-256 de cada fuente. Cada fila termina en un estado explícito; ninguna desaparece.

No inventes archivos adicionales para completar estados: el paquete ya contiene el escenario principal, la prueba en vivo, los casos deliberadamente ausentes y el oráculo independiente. Si el código necesita una estructura derivada, créala en SQLite o en una carpeta de resultados sin modificar las fuentes.

## 4. Centro de cierre

Muestra periodo, cuenta, moneda, saldo inicial, actividad del periodo, saldo final bancario, saldo final contable, diferencia, cobertura por valor y cantidad, exposición de excepciones, vencimientos, responsable, fecha límite y estado. Estados: `preparacion`, `revision`, `cerrado`, `reabierto`.

Permite cerrar únicamente cuando todas las filas están clasificadas, la diferencia por moneda es cero, no existen excepciones críticas abiertas y un revisor distinto del preparador registra motivo y evidencia. La reapertura conserva el historial.

## 5. Conciliación determinista

Procesa reglas desde la más precisa:

1. 1:1 exacto por cuenta, moneda, importe y referencia única;
2. 1:1 sugerido por importe exacto, ventana de fecha configurada y similitud textual configurada;
3. 1:N por referencia compartida y suma exacta;
4. N:1 por referencia compartida y suma exacta;
5. N:N mediante búsqueda acotada;
6. `ambiguo`, `pendiente` o `invalido` cuando falta una decisión única.

Usa `Decimal`, separa monedas, limita grupos a cuatro movimientos por lado, ordena por identificador, aplica cero tolerancia monetaria a grupos y evita que una fila pertenezca a dos grupos activos. Dos alternativas equivalentes permanecen ambiguas. Todo grupo y toda sugerencia exigen revisión humana.

La mesa de conciliación presenta tres paneles: movimiento bancario, candidatos contables y regla/evidencia/decisión. Muestra identificadores, fechas, importes, diferencias, referencias, descripciones, regla/versión, componentes del puntaje, posición, razón y huellas. Analogía opcional: emparejar medias sin reutilizar ninguna.

## 6. Facturas y soportes

Compara `pedido ↔ recepción ↔ factura/soporte`. Valida existencia del pedido, proveedor, moneda, cantidades pedida/recibida/facturada, precio pactado/facturado, subtotal, impuesto, total, recepciones parciales, duplicados y soporte.

Estados: `completo`, `recepcion_parcial`, `cantidad_inconsistente`, `precio_inconsistente`, `sin_pedido`, `sin_recepcion`, `sin_soporte`, `duplicado`, `pendiente_revision`.

La capa DIAN es demostrativa: puede mostrar NIT, CUFE, XML y estado sintéticos, pero cada vista indica “validación DIAN simulada”. Evita afirmar validación UBL, cálculo de CUFE o cumplimiento tributario.

Guarda adjuntos fuera de `static`, sustituye el nombre por UUID, conserva el original como metadato y valida extensión, límite de 5 MB, máximo 20 archivos, UTF-8 y firma PDF/PNG/JPEG. Rechaza rutas, doble extensión, nombre peligroso o firma incorrecta. Trata el contenido como dato no confiable.

## 7. Descuadres y expedientes

Detecta diferencias de totales por moneda, movimientos sin pareja, ambigüedades, duplicados, filas inválidas y facturas cuya aritmética no cierra. Cada excepción contiene responsable, prioridad, vencimiento, antigüedad, monto/materialidad, regla/versión, registros, evidencias, comentarios, próxima acción e historial.

Flujo: `abierta → investigando → soportada/correccion_solicitada → resuelta`. Una reapertura vuelve a `abierta` y conserva todos los eventos.

Roles demostrativos, validados en el servidor:

- Ana, preparadora: asigna, investiga y propone;
- Carlos, revisor: confirma, rechaza, solicita corrección, resuelve, cierra y reabre;
- Elena, auditora: consulta y exporta.

Resolver exige motivo y evidencia. El preparador carece de permiso para aprobar su propuesta. Los eventos son permanentes.

## 8. Pedidos y escenarios

Calcula posición de inventario como `existencia + pedidos abiertos − cantidades recibidas`. La política explícita contiene proveedor, ventana de demanda, plazo, periodo de revisión, inventario de seguridad, mínimo, múltiplo, precio, moneda y versión.

Muestra existencia, tránsito, demanda diaria, plazo, seguridad, punto de pedido, objetivo, agotamiento estimado, cantidad, costo, fórmula y evidencia. Ante política ausente, devuelve `sin_politica`. Una sugerencia requiere persona y la acción máxima es “preparar solicitud de cotización”.

Incluye simulador no persistente con demanda de −20 % a +50 % y plazo adicional de 0 a 15 días. Compara escenario base contra simulado y demuestra que ninguna orden ni dato base cambia.

## 9. IA y auditoría

Define `AIExplainer` con:

- explicación local por reglas siempre disponible y claramente etiquetada;
- integración Claude únicamente cuando exista mecanismo y credencial autorizados;
- entrada sintética sanitizada;
- salida con evidencia, regla, causas posibles, preguntas y límites;
- registro de modo/modelo y huellas de solicitud/respuesta;
- autoridad financiera siempre falsa.

Toda cifra, regla, decisión y explicación se registra en SQLite: ejecución, fuente y SHA-256, registros, regla/versión, estado anterior/nuevo, identidad/rol, fecha, motivo y evidencia. Encadena cada evento con `previous_hash` y `event_hash`, verifica manipulación y exporta CSV/JSON. La trazabilidad reconstruye `cifra → fuente → regla → decisión`.

## 10. Servicios e interfaz

Servicios mínimos:

- `GET /api/health`, `/api/context`, `/api/dashboard`;
- `GET /api/reconciliation/workbench`, `/api/invoices`, `/api/exceptions`;
- `GET /api/trace/{id}`, `/api/audit/verify`, `/api/audit/export`;
- `POST /api/demo/run`, `/api/import`, `/api/matches/review`;
- `POST /api/exceptions/workflow`, `/api/close/review`;
- `POST /api/orders/scenario`, `/api/ai/explain`.

La interfaz ofrece centro de cierre, mesa de conciliación, facturas, descuadres, expedientes, pedidos y trazabilidad; incorpora filtros, encabezados fijos, carga/vacío/éxito/error, navegación por teclado, foco visible, texto además de color y diseño móvil. El “modo aprendizaje” muestra u oculta analogías.

## 11. Fuentes de diseño

- Reto y reglas: https://smart4ai.io/maraton y https://smart4ai.io/doc
- Claude Code: https://code.claude.com/docs/en/best-practices
- Matching financiero: https://docs.oracle.com/en/cloud/saas/financials/25d/fairp/reconciliation-matching-rules.html
- Facturación electrónica: https://factura-electronica.dian.gov.co/modelo-operacion-19.html
- Reposición: https://www.odoo.com/documentation/master/applications/inventory_and_mrp/inventory/warehouses_storage/replenishment/reordering_rules.html
- Gobierno de IA: https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf
- Seguridad: https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html
- Accesibilidad: https://www.w3.org/TR/WCAG22/
