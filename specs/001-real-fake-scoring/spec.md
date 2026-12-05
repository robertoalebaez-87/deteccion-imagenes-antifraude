# Feature Specification: Scoring Auditable Real/Fake

**Feature Branch**: `001-real-fake-scoring`

**Created**: 2026-12-04

**Status**: Draft

**Input**: User description: "Clasificar una imagen como real o falsa y devolver un score auditable que priorice la revisión humana en antifraude, sin emitir decisiones automáticas."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Obtener un score auditable de una imagen (Priority: P1)

Un analista antifraude toma una imagen recibida en un caso y solicita su evaluación. El sistema
devuelve una etiqueta (`real`/`fake`), un score en `[0, 1]` y la versión del modelo usado, para
que el analista lo use como insumo —no como veredicto— al decidir si escala el caso.

**Why this priority**: es el núcleo del producto; sin un score utilizable no hay valor entregable.

**Independent Test**: con una imagen válida de prueba, ejecutar la evaluación y verificar que la
salida contiene etiqueta, score en rango y versión del modelo.

**Acceptance Scenarios**:

1. **Given** una imagen válida y un umbral configurado, **When** el analista solicita la
   evaluación, **Then** el sistema devuelve etiqueta, score en `[0, 1]` y versión del modelo.
2. **Given** un score obtenido, **When** el analista lo compara con el umbral, **Then** la
   recomendación (revisar con prioridad / seguir flujo normal) es coherente con dicho umbral.
3. **Given** una evaluación completada, **When** el analista revisa la salida, **Then** el sistema
   NO ha ejecutado ninguna acción irreversible sobre el caso.

---

### User Story 2 - Auditar el resultado de una evaluación (Priority: P2)

Un supervisor necesita reconstruir por qué el sistema produjo cierto resultado. Solicita el
registro de la evaluación y obtiene los metadatos que la respaldan.

**Why this priority**: la auditabilidad es la garantía de confianza y la razón de ser antifraude
del producto; sin ella el score no es defendible.

**Independent Test**: realizar una evaluación, recuperar su registro y verificar que contiene
hash de la imagen, versión del modelo, umbral y marca de tiempo.

**Acceptance Scenarios**:

1. **Given** una evaluación completada, **When** el supervisor consulta su registro, **Then**
   el registro contiene hash de imagen, versión del modelo, umbral y timestamp.
2. **Given** dos evaluaciones de la misma imagen, **When** se comparan sus registros, **Then**
   ambos comparten el mismo hash de imagen y difieren en timestamp.

---

### User Story 3 - Integrar la evaluación en un flujo de revisión (Priority: P3)

Un equipo de operaciones integra la evaluación en su proceso existente y necesita una salida
consumible por herramientas (estructurada) además de una legible por personas.

**Why this priority**: habilita la adopción real, pero depende de que exista la evaluación base.

**Independent Test**: solicitar una evaluación en modo estructurado y validar que el resultado se
puede consumir de forma automática por otra herramienta.

**Acceptance Scenarios**:

1. **Given** una solicitud de evaluación, **When** se pide salida estructurada, **Then** el
   resultado es válido, consistente y contiene los mismos datos que la salida legible.
2. **Given** una imagen inválida o ilegible, **When** se solicita la evaluación, **Then** el
   sistema informa el error con un mensaje claro y un código de salida distinto de éxito.

---

### Edge Cases

- Imagen corrupta, truncada o en un formato no soportado: el sistema informa el error sin generar
  un score ficticio.
- Resolución muy baja o imagen no relacionada con personas: el sistema evalúa igualmente y marca
  el resultado con una advertencia de baja confiabilidad (no rechaza la solicitud).
- Procesamiento local no disponible: si el respaldo externo está habilitado explícitamente, el
  sistema puede recurrir a él como alternativa y, si lo usa, lo indica en el resultado.
- Ambas fuentes no disponibles: el sistema falla de forma controlada, sin registro parcial que
  parezca una evaluación válida.
- Imagen repetida: el hash permite reconocerla; no se duplica silenciosamente el registro.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema MUST aceptar la ubicación de una imagen en formatos comunes de imagen
  (JPEG, PNG, WebP).
- **FR-002**: El sistema MUST clasificar la imagen como `real` o `fake`.
- **FR-003**: El sistema MUST devolver un score numérico en `[0, 1]`, la etiqueta y la versión del
  modelo usado.
- **FR-004**: El sistema MUST permitir configurar el umbral de decisión (valor por defecto `0.5`)
  y reflejarlo en el resultado.
- **FR-005**: El sistema MUST persistir por cada evaluación un registro auditable con hash de la
  imagen, versión del modelo, umbral y timestamp, retenido de forma configurable con un valor por
  defecto de 1 año.
- **FR-006**: El sistema MUST ofrecer una salida legible por personas y una salida estructurada
  consumible por herramientas.
- **FR-007**: El sistema MUST procesar por defecto de forma local y MUST indicar la fuente de
  inferencia utilizada cuando recurra a una fuente externa como alternativa.
- **FR-008**: El sistema MUST NOT ejecutar acciones irreversibles (bloqueo, sanción, borrado) a
  partir del score.
- **FR-009**: El sistema MUST manejar errores de entrada (archivo inexistente, ilegible o formato
  no soportado) con un mensaje claro y un código de salida distinto de éxito.
- **FR-010**: El sistema MUST garantizar que todo resultado emitido es reconstruible a partir de
  su registro auditable.
- **FR-011**: El sistema MUST NOT enviar la imagen a ninguna fuente externa salvo que el respaldo
  externo esté habilitado de forma explícita por configuración (opt-in, deshabilitado por defecto).

### Key Entities

- **Evaluacion**: resultado de analizar una imagen. Atributos: etiqueta, score, versión del modelo,
  umbral aplicado, fuente de inferencia y timestamp.
- **ImagenAnalizada**: archivo de entrada identificado por un hash que permite reconocerlo y
  evitar duplicados silenciosos.
- **ConfiguracionDeUmbral**: política que traduce el score en recomendación de revisión; incluye
  el valor de umbral vigente al momento de la evaluación.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El analista obtiene etiqueta y score en menos de 15 segundos para una imagen de hasta
  1024×1024 píxeles en un equipo de escritorio estándar de 4 núcleos (sin GPU).
- **SC-002**: El 100% de las evaluaciones emitidas incluyen los metadatos auditables definidos en
  FR-005 (hash, modelo, umbral, timestamp).
- **SC-003**: El 100% de los scores emitidos están dentro de `[0, 1]`.
- **SC-004**: El sistema alcanza al menos 90% de exactitud de clasificación sobre el conjunto de
  imágenes de referencia etiquetadas (definido en T031).
- **SC-005**: 0 acciones irreversibles se ejecutan automáticamente a partir de un score (FR-008).
- **SC-006**: El 95% de las solicitudes válidas entrega un resultado (con fuente externa indicada)
  cuando el procesamiento local no está disponible y el respaldo externo está habilitado.
- **SC-007**: El sistema sostiene hasta 100 evaluaciones por día en el MVP sin incumplir SC-001.

## Assumptions

- Se parte de uno o más modelos preentrenados; no se entrena a gran escala en esta etapa.
- Las imágenes de entrada corresponden típicamente a personas/rostros; los casos que no lo sean
  se evalúan igualmente con advertencia de baja confiabilidad.
- El procesamiento es local por defecto; el respaldo externo es opt-in y se asume conectividad
  opcional cuando se habilita.
- El volumen esperado del MVP es de hasta 100 imágenes por día.
- Existe un conjunto de imágenes de referencia etiquetadas para medir exactitud.
- La evaluación se consume inicialmente vía línea de comandos y/o interfaz programática; la
  interfaz web de revisión queda fuera de alcance.
- El analista comprende que el score prioriza la revisión y no constituye un veredicto.

## Clarifications

### Session 2026-12-04

- Q: ¿Umbral por defecto para recomendar revisión? → A: 0.5, configurable (calibrar luego con ROC-AUC).
- Q: ¿Procesar local o enviar la imagen a un servicio externo? → A: Local-first; externo solo como fallback, indicando la fuente.
- Q: ¿Cuánto tiempo se retienen los registros auditables? → A: Configurable, por defecto 1 año.
- Q: ¿Qué hacer con imágenes que no son de personas? → A: Evaluar con advertencia de baja confiabilidad (no rechazar).
- Q: ¿Volumen esperado en el MVP? → A: ≤ 100 imágenes/día.
