# Decisiones, adaptaciones y supuestos

Registro de toda decisión que no venía dada literalmente por los insumos, y de
cada punto donde una fuente hubo de adaptarse a otra. Se aplica la precedencia
única de `CLAUDE.md`. Ninguna adaptación cambió el significado ni las huellas de
los datos fuente.

## 1. Adaptaciones por precedencia

### 1.1 Nombres reales de los archivos de conciliación

- **Fuentes en conflicto:** la documentación se refiere a «movimientos bancarios»
  y «movimientos contables»; el paquete `03_DATOS_SINTETICOS/` contiene
  `bank.csv` y `ledger.csv`.
- **Resolución:** manda el paquete de datos (precedencia 3). Los nombres reales
  se declaran una sola vez en `MAPEOS` (`cuadre/ingest.py`) y todo el sistema los
  consume desde ahí. Los archivos no se renombraron.
- **Efecto:** ninguno sobre las cifras; las huellas SHA-256 se conservan.

### 1.2 Regla `R5` no produce coincidencias

- **Situación:** la numeración de reglas salta de `R4` a `R6` en la salida.
- **Decisión:** `R5_empate_equivalente` existe y se aplica, pero su resultado es
  **marcar ambigüedad**, no emparejar. Aparece en la evidencia de las filas
  ambiguas, no en la lista de coincidencias.
- **Motivo:** un empate es información, no un defecto de cobertura. Fusionarlo
  con «pendiente» habría borrado la distinción entre *no hay contraparte* y *hay
  dos contrapartes igual de válidas*, que exigen conversaciones distintas.

### 1.3 Tolerancia y materialidad como supuestos propios

- **Origen:** `00_FICHA_RETO_Y_DECISIONES.md` declara que Smart Ranks no publicó
  tolerancias, contratos de columnas ni política de pedidos.
- **Decisión:** los valores de `demo_configuration.json`
  (tolerancia monetaria cero en grupos, ventana de fecha, umbral de similitud,
  materialidad `500000.00` COP) se tratan como **supuestos demostrativos
  explícitos y versionados** (`CUADRE-RULES-1.0`), nunca como reglas atribuidas a
  Smart Ranks. La interfaz y el README lo dicen con esas palabras.

## 2. Decisiones de exactitud

### 2.1 La ambigüedad no se desempata

- **Alternativa descartada:** desempatar por fecha más cercana cuando dos
  candidatos encajan igual de bien.
- **Evidencia que lo impidió:** `EXPECTED_RESULTS.json` espera que `AMB-01`
  permanezca ambiguo, con dos filas por lado.
- **Decisión:** el motor no elige. Abre expediente y espera a una persona.
- **Alcance:** la misma lógica gobierna `sin_politica` en reposición y el bloqueo
  de cierre con diferencia cero.

### 2.2 Grupos acotados a 4 filas por lado

- **Decisión:** `max_grupo_por_lado = 4` en la búsqueda N:N.
- **Motivo:** conservador por exactitud, no por rendimiento. Un grupo mayor
  produce combinaciones que suman igual por casualidad y que ninguna persona
  puede verificar a ojo durante una revisión.

### 2.3 Los totales iguales no autorizan el cierre

- **Decisión:** las cinco condiciones de cierre son conjuntivas. En el escenario,
  la diferencia por moneda es `0.00` en COP y USD y el cierre sigue bloqueado por
  11 filas sin conciliar y 12 excepciones críticas abiertas.
- **Motivo:** es el error que el sistema existe para evitar; convertirlo en
  atajo habría vaciado el resto del control.

### 2.4 Las filas inválidas se conservan

- **Decisión:** una fila que no supera la validación no se descarta: se guarda
  con su contenido original y el motivo exacto del rechazo, y cuenta en el
  invariante de conservación.
- **Motivo:** «entradas = conciliadas + ambiguas + pendientes + inválidas» sólo
  es comprobable si nada desaparece por el camino.

## 3. Decisiones de control humano

### 3.1 Segregación por identidad, no por rol

- **Decisión:** `roles.exigir_segregacion(usuario, preparado_por, accion)` compara
  identidades. Carlos tiene el rol para confirmar y aun así no puede confirmar su
  propia propuesta.
- **Consecuencia comprobada en pruebas:** el rol `revisor` no incluye `proponer`,
  de modo que el camino «Carlos propone y Carlos confirma» es inalcanzable por
  dos controles independientes.

### 3.2 El control vive en el servidor

- **Decisión:** cada acción se valida en `services.py`/`roles.py` antes de tocar
  nada. La interfaz oculta lo que no corresponde, pero la negativa la emite el
  servidor con `403`.
- **Prueba:** `tests/test_http.py` envía la escritura de Elena por HTTP directo,
  sin pasar por la interfaz.

### 3.3 Ninguna sugerencia crea una orden

- **Decisión:** la acción máxima del módulo de reposición es
  `preparar_solicitud_de_cotizacion`; `crea_orden` es `false` en toda sugerencia.
  El simulador de escenarios compara contra el caso base sin modificarlo ni
  persistir nada.

## 4. Decisiones sobre la IA

### 4.1 Un solo modo: asistente explicativo local basado en reglas

- **Decisión:** el componente tiene **un único modo** (`offline`, el valor que
  `demo_configuration.json` fija en `ai_policy.default_mode`). El texto lo arma
  una plantilla del propio programa con las cifras que ya calculó el motor. No se
  invoca ningún modelo de lenguaje ni servicio externo, y pedir otro modo levanta
  `ValueError` en lugar de aceptarse en silencio.
- **Motivo:** una demostración que dependa de una llamada externa no es
  reproducible por un lector en incógnito; y un modo que se acepta pero no se
  ejecuta es una afirmación falsa. Ver § 8.7.

### 4.2 Neutralización en la salida, no sólo en el prompt

- **Decisión:** toda explicación pasa por `ai.neutralizar`, que descarta las
  oraciones que ejercen autoridad y registra la infracción con su etiqueta.
- **Motivo:** confiar en que el texto «se comporte» no es un control. La barrera
  se aplica sobre lo que sale, provenga de donde provenga, incluido un texto
  externo pegado por la persona usuaria.

### 4.3 De la credencial sólo se consulta su presencia

- **Decisión:** `AIExplainer.credencial_presente()` comprueba únicamente si
  existe `ANTHROPIC_API_KEY`. Su valor no se lee, no se muestra, no se guarda y
  no se exporta. `audit.sanitizar` redacta cualquier clave sensible antes de
  persistir, de forma recursiva.

## 5. Decisiones técnicas menores

| Decisión | Motivo |
|---|---|
| SQLite local en `resultados/cuadre.sqlite3` | evidencia persistente de la demostración, sin servidor externo |
| Base temporal por clase de prueba | la evidencia de la demo nunca se contamina con datos de prueba |
| `Connection: close` en toda respuesta de error | un rechazo puede ocurrir antes de leer el cuerpo; sin cerrar, esos bytes se interpretarían como la petición siguiente |
| Cierre de la conexión SQLite al terminar cada conexión HTTP | evita acumular descriptores en una sesión larga de demostración |
| Registro HTTP desactivable (`registrar=False`) | consola limpia durante la suite; el registro sigue activo en la demostración |
| `INICIAR_CUADRE.ps1` guardado en UTF-8 **con BOM** | Windows PowerShell 5.1 interpreta los `.ps1` sin BOM como ANSI y rompe los acentos |
| `PYTHONIOENCODING=utf-8` fijado por el iniciador | la consola de Windows es cp1252 y el proyecto imprime `−`, `≠` y acentos |
| Adjuntos renombrados y guardados fuera de `static/` | la aplicación no debe servir jamás un archivo cargado por una persona usuaria |
| `python -m cuadre.ingest --verificar` | el iniciador comprueba las 26 huellas antes de arrancar; si una fuente cambió, no se demuestra |

## 6. Supuestos residuales

Todos resueltos con la opción conservadora, según la regla de `CLAUDE.md`:

1. **Periodo único.** El escenario cubre julio de 2026. No se implementó
   multi-periodo: habría exigido reglas de arrastre que ningún insumo define.
2. **Dos monedas.** COP y USD, las presentes en los datos. El código no asume su
   número, pero no se demuestra una tercera.
3. **Sin concurrencia real.** SQLite local con candado único. Suficiente para una
   demostración local; insuficiente para varios usuarios simultáneos, y así se
   declara en las limitaciones.
4. **Sin autenticación.** El selector de persona es una conveniencia de
   demostración. Se rotula «roles simulados: no son autenticación» en la interfaz
   y en el README.
5. **DIAN simulada.** Ningún campo se valida contra un servicio real; no se
   calcula CUFE ni se valida UBL. La advertencia es permanente, no opcional.

## 7. Puntos que no requirieron decisión

Smart Ranks no publicó archivos adicionales. Conforme a `CLAUDE.md`, no se
detuvo la construcción para solicitarlos ni se marcó como pendiente nada que ya
estuviera fijado en el paquete. No se presentó ningún conflicto oficial
irresoluble ni ninguna acción externa irreversible, de modo que no fue necesario
elevar ninguna decisión.

## 8. Correcciones posteriores a una auditoría independiente

Una revisión externa señaló siete defectos confirmados (§ 8.1–8.7). Se
corrigieron todos sin tocar los datos oficiales, sin debilitar ninguna prueba y
sin refactorizaciones ajenas. Cada corrección quedó fijada por pruebas nuevas.
§ 8.8 no es uno de los siete: es un refinamiento posterior, pedido en una
corrección posauditoría propia, sobre un caso límite que la corrección de § 8.3
no cubría.

### 8.1 `[hidden]` debe ganar a cualquier `display` de clase

- **Causa:** `.modal { display: flex }` (especificidad 0,1,0) vencía al
  `[hidden] { display: none }` del navegador (0,0,1), de modo que la capa modal
  tapaba la aplicación desde la carga.
- **Decisión:** una sola regla global `[hidden] { display: none !important; }`,
  en lugar de parchear cada componente. La regla de impresión
  `.vista[hidden] { display: block !important; }` (0,2,0) sigue ganando, así que
  imprimir todas las vistas continúa funcionando.

### 8.2 La cadena de auditoría es un libro único, no una cadena por corrida

- **Conflicto:** los eventos se encadenaban globalmente en `store.py`, pero la
  verificación filtraba por corrida y exigía empezar en la secuencia 1. Con dos
  corridas, la segunda se declaraba rota.
- **Decisión:** **verificación global completa**. La secuencia es un
  `AUTOINCREMENT` global y `verificar_cadena()` recorre siempre el libro entero;
  la corrida es sólo una proyección de lectura. La respuesta lo declara con
  `ambito: "libro_completo"`, `corridas` y `eventos_corrida`, y la exportación y
  la interfaz usan esa misma semántica.
- **Alternativa descartada:** una cadena independiente por corrida. Habría hecho
  indetectable el borrado de una corrida completa.

### 8.3 Un empate entre agrupaciones no se resuelve solo

- **Causa:** la búsqueda 1:N, N:1 y N:N devolvía la **primera** combinación cuya
  suma coincidía. Con dos combinaciones equivalentes, el motor elegía.
- **Decisión:** se recogen todas las combinaciones exactas dentro del límite
  configurado (`max_grupo_por_lado = 4`, tope de exploración
  `MAX_COMBINACIONES_EXAMINADAS = 200 000`). Una candidata es **rival** si
  comparte al menos un movimiento con la elegida; con una o más rivales —o si se
  agota el tope de exploración— no se empareja nada: las filas quedan
  `ambiguo` con `R5_empate_equivalente`. Se conservan el orden determinista, la
  no reutilización de movimientos y la separación por moneda.
- **Efecto sobre el oráculo:** ninguno. Los conteos siguen coincidiendo con
  `EXPECTED_RESULTS.json` (85/12/5/4/2, 2+2 ambiguas, 4+3 pendientes).

### 8.4 Una cantidad fraccionaria se rechaza, no se trunca

- **Decisión:** donde el contrato exige unidades enteras (cantidades de factura,
  recepción y reposición, días de plazo del simulador), un valor fraccionario se
  rechaza con el nombre del campo y el valor recibido. Un `Decimal` de valor
  entero (`3.00`) sigue siendo válido.
- **Motivo:** convertir `1.5` en `1` fabrica una diferencia de media unidad que
  después nadie puede rastrear.

### 8.5 Las rutas CSV de la interfaz quedan contenidas

- **Decisión:** una ruta recibida por la interfaz debe resolverse dentro de una
  carpeta autorizada (`prueba_en_vivo/` o `resultados/importar/`) y terminar en
  `.csv`. Cualquier otra —absoluta, con `..`, con byte nulo o de otra extensión—
  se rechaza antes de abrir el archivo. La carga por **contenido** sigue siendo
  el camino preferente y no cambió.
- **Motivo:** una ruta arbitraria convierte un importador en un lector de
  archivos del equipo.

### 8.6 El ancho de la ventana manda sobre el ancho del contenido

- **Causa:** un elemento de rejilla nace con `min-width: auto`, es decir, su
  mínimo es el de su contenido. Una tabla ancha dentro de `.desplazable` estiraba
  la columna hasta 633 px en una ventana de 390 px y arrastraba la página entera.
- **Decisión:** `min-width: 0` en los elementos de rejilla, `minmax(min(Xrem,
  100%), 1fr)` en las plantillas, `minmax(0, 1fr)` en la consulta móvil y
  `max-width: 100%` en los controles de formulario. Las tablas se desplazan
  dentro de su caja, que es para lo que existe `.desplazable`.
- **Se conservaron** el foco visible, la navegación por teclado y el estado
  comunicado con texto además de color.

### 8.7 El asistente se presenta por lo que es

- **Causa:** el componente redactaba con plantillas locales y, si existía una
  variable de entorno, anunciaba un modo y un nombre de modelo que nunca se
  invocaba.
- **Decisión:** se presenta como **«Asistente explicativo local basado en
  reglas»** en la interfaz, en la API y en la documentación; `modelo` es siempre
  `None`, `modelo_externo_invocado` siempre `false` y
  `llamadas_a_servicios_externos` siempre `0`. La presencia de la credencial no
  altera el comportamiento (`credencial_altera_el_comportamiento: false`). No se
  añadieron dependencias, credenciales ni servicios externos.
- **Prueba de comportamiento, no de texto:** con `socket.socket` inutilizado la
  explicación se produce igual, porque nunca sale del proceso.

### 8.8 Una búsqueda truncada sin candidata no es lo mismo que «no hay pareja»

- **Causa:** `_buscar_grupos_candidatos()` devuelve `(candidatas, truncado)`. El
  bucle de `conciliar()` hacía `if not candidatas: break` sin mirar `truncado`:
  si el tope de `MAX_COMBINACIONES_EXAMINADAS = 200 000` se agotaba sin haber
  examinado todas las combinaciones y sin haber hallado ninguna, las filas
  libres de esa referencia terminaban en `pendiente`. `pendiente` afirma que se
  buscó y no hay pareja; una búsqueda truncada no puede afirmar eso.
- **Decisión:** si `truncado` es verdadero y `candidatas` está vacía, las filas
  libres de esa referencia, cuenta y moneda pasan a `ambiguo` con una regla
  propia y honesta, `R6_busqueda_acotada_inconclusa` — distinta de
  `R5_empate_equivalente`, que es para cuando sí hay rivales, no para cuando la
  búsqueda no terminó. La evidencia de cada fila declara la referencia, la
  cuenta, la moneda, el límite de combinaciones y que la búsqueda quedó
  inconclusa y exige intervención de una persona. El caso ya cubierto —
  candidata hallada pero con `truncado` en verdadero— seguía sin confirmarse
  solo (`if rivales or truncado:` en el bloque siguiente) y no requirió cambio.
- **Se conservaron:** el orden determinista, la separación por moneda y cuenta,
  la no reutilización de movimientos, el máximo de 4 movimientos por lado y el
  tope combinatorio en sí — no se elevó ni se retiró la protección contra
  explosión combinatoria.
- **Prueba:** `test_conciliacion.PruebaBusquedaAcotadaInconclusa` (3): un
  escenario de 20 + 20 filas con una misma referencia fuerza el truncamiento
  sin hallar candidata (cero coincidencias automáticas, las 40 filas quedan
  `ambiguo` con `R6_busqueda_acotada_inconclusa`, nunca `pendiente`, resultado
  invariante al orden de entrada); un segundo escenario fuerza el truncamiento
  **después** de hallar una candidata exacta, que tampoco se confirma sola.
- **Motivo:** clasificar como `pendiente` algo que la búsqueda no llegó a
  descartar habría insinuado una certeza que el motor no tiene. Es el mismo
  principio de § 2.1: el motor no elige ni concluye sin evidencia suficiente.

### 8.9 La partición truncada era por referencia, no por referencia+cuenta+moneda

- **Causa:** § 8.8 declaraba (correctamente, como intención) que el truncamiento
  debía aislarse por cuenta y moneda, pero la implementación no lo hacía.
  `_buscar_grupos_candidatos()` recibía solo `ref`, agrupaba internamente por
  moneda y cuenta dentro de un único contador `examinadas` **acumulado entre
  particiones**, y `_marcar_busqueda_inconclusa()` marcaba **todas** las filas
  libres con esa `referencia` — de cualquier cuenta o moneda — apenas se agotaba
  el tope en la primera partición examinada (orden alfabético de moneda, luego
  cuenta). Con una referencia compartida por una cuenta/moneda concurrida (20+20
  filas sin candidata posible) y otra cuenta/moneda con un grupo N:N inequívoco
  (2+2 filas), las 4 filas inequívocas quedaban ambiguas sin motivo: el
  truncamiento de la primera partición contaminaba a la segunda, que nunca llegó
  a examinarse.
- **Decisión:** la partición ahora es explícita y externa al bucle de búsqueda.
  `conciliar()` construye el conjunto de particiones `(referencia, cuenta,
  moneda)` ordenado de forma determinista y, para cada una, ejecuta 1:N, N:1 y
  N:N con su propio contador de combinaciones examinadas.
  `_buscar_grupos_candidatos(ref, cuenta, moneda, …)` y
  `_marcar_busqueda_inconclusa(ref, cuenta, moneda, …)` reciben ya la partición
  exacta y solo pueden leer o marcar filas de esa misma referencia, cuenta y
  moneda. Una partición que se agota — con o sin candidata hallada — nunca
  vuelve ambiguas filas de otra cuenta ni de otra moneda, y no impide que otra
  partición con la misma referencia forme su propio grupo.
- **Se conservaron:** `Decimal` en toda comparación monetaria, el máximo de
  4 filas por lado, el tope de `MAX_COMBINACIONES_EXAMINADAS = 200 000`, el
  orden determinista, la no reutilización de movimientos, la conservación de
  filas y la revisión humana obligatoria para todo grupo. El tope combinatorio
  no se subió ni se retiró.
- **Prueba:** `test_conciliacion.PruebaBusquedaAcotadaInconclusa` amplía sus 3
  pruebas originales con 5 pruebas cruzadas — total 8 en la clase, 195 en la
  suite: (A) separación por moneda — una partición COP concurrida se trunca sin
  candidata mientras una partición USD con la misma referencia forma su grupo
  N:N, y ninguna fila USD aparece entre los candidatos COP; (B) separación por
  cuenta — misma referencia y moneda, cuenta `A-CROWDED` se trunca y cuenta
  `Z-CLEAR` se resuelve; (C) determinismo — invertir el orden de entrada produce
  idéntica clasificación y los mismos grupos; (D) truncamiento tras hallar
  candidata — una partición que trunca después de encontrar una combinación
  exacta tampoco la confirma, y una segunda partición independiente sí continúa
  y forma su grupo; (E) invariantes en un escenario con tres particiones
  simultáneas (una truncada, una separada por moneda, una separada por cuenta) —
  conservación total, no reutilización, cero coincidencias automáticas dentro de
  la partición truncada, y evidencia con regla y límite en cada fila afectada.
- **Motivo:** una partición agotada solo prueba que no se terminó de mirar
  *esa* partición. Extender esa incertidumbre a cuentas o monedas que nunca se
  examinaron habría afirmado una duda que no existe sobre ellas, exactamente el
  error opuesto al que corrige § 8.8.

## 9. Preparación del repositorio y puertos (corrección posauditoría)

- **Control de versiones.** No existía `.git` en la carpeta; se inicializó con
  `git init` sin configurar remotos, sin publicar y sin hacer push. Se creó
  `.gitignore` para excluir bytecode, la base SQLite de ejecución real
  (`resultados/*.sqlite3*`), los adjuntos subidos en pruebas manuales y
  `.claude/settings.local.json`. `03_DATOS_SINTETICOS/` y
  `.claude/skills/cuadre-financiero/SKILL.md` se dejaron deliberadamente fuera
  del `.gitignore`: son insumos y entregable, no artefactos generados.
  Verificado con `git status --ignored=matching`: nada del código ni de los
  datos oficiales quedó ignorado por accidente.
- **Puerto 8765 ocupado.** Al validar, el puerto por omisión estaba tomado por
  un proceso `python.exe` previo a esta sesión (PID `38020`, iniciado el
  2026-08-01, confirmado con `Get-Process`). Conforme a la instrucción de no
  terminar procesos que esta sesión no creó, no se cerró. `crear_servidor()`
  ya busca automáticamente el siguiente puerto libre (`_puerto_libre`, hasta 20
  puertos por delante del pedido) cuando el preferido está ocupado, de modo que
  `.\INICIAR_CUADRE.ps1` sin argumentos habría arrancado igual en otro puerto.
  Para que la validación de esta corrección fuera explícita y reproducible, se
  fijó el puerto a mano: `.\INICIAR_CUADRE.ps1 -Puerto 8899 -SinNavegador`,
  confirmado con el PID en escucha y una petición real. Antes de la
  demostración, la persona debe cerrar ese proceso previo (`Stop-Process -Id
  38020`, o el PID que muestre `Get-NetTCPConnection -LocalPort 8765` en su
  equipo) si quiere el puerto 8765 exacto, o simplemente dejar que el iniciador
  use el siguiente puerto libre.
