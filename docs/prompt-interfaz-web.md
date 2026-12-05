# Prompt: interfaz web del scoring antifraude

Prompt autocontenido para pedir a un agente (OpenCode) el diseño y la
implementación de la interfaz web de triage. Está anclado al contrato real de
`Evaluation` (`score` = probabilidad de fake, `threshold`, `low_confidence`,
`recommendation` con solo dos valores) para que el agente no invente bandas de
riesgo ni veredictos automáticos.

> Uso: pegar el bloque completo en una sesión de OpenCode abierta en la raíz del
> repositorio. El agente cargará la skill `frontend-design` y entregará primero el
> plan de diseño, antes de escribir código.

---

# Tarea: diseñar e implementar la interfaz web del scoring antifraude

Activa la skill `frontend-design` antes de empezar y sigue su proceso: primero un
plan de diseño, crítica contra este brief, y solo después el código.

## 1. Contexto del producto

Estoy construyendo el prototipo de apoyo a la decisión para evaluar el desempeño de
`king1oo1/deepfake-model` en la clasificación de imágenes Real/Fake y su utilidad
como **mecanismo de priorización** en procesos antifraude.

La solución es un microservicio en **FastAPI** (despliegue con Docker) que recibe una
imagen, ejecuta la clasificación y devuelve un **puntaje de confianza (score) en [0,1]**
que permite priorizar la revisión de casos potencialmente sospechosos por parte de un
analista de fraud.

**Principio no negociable del producto:** la herramienta *prioriza*, no decide. No
emite veredictos automáticos de fraude. La decisión final siempre es humana.

## 2. Usuarios y trabajo a resolver

**Usuario primario:** analista de fraud de una entidad financiera. No es experto en
ML. Procesa casos en serie, con presión de tiempo, y debe poder justificar cada
decisión ante auditoría.

**Trabajos principales:**
1. Cargar una imagen y obtener rápidamente su nivel de riesgo.
2. Entender *por qué* ese nivel: score, umbral aplicado, confianza del modelo.
3. Decidir si el caso sube a revisión prioritaria o sigue el flujo estándar.
4. Dejar constancia verificable de lo que vio (hash, versión de modelo, fecha, umbral).

**Contexto de uso:** escritorio, jornada completa, muchos casos. No es una landing
de marketing ni una demo para inversores.

## 3. Alcance

Dentro:
- Vista de triage: cargar imagen (arrastrar/soltar y selector de archivo), vista previa,
  y panel de resultado.
- Explicación legible del score y del umbral.
- Metadatos de auditoría del resultado.
- Estados vacío, cargando, error y resultado.

Fuera de alcance (no lo implementes):
- Entrenamiento, ajuste del modelo o métricas de calidad del modelo.
- Detección de video o audio.
- Gestión de usuarios, login, roles o multitenancy.
- Base de datos. No inventes persistencia que el backend no tiene.
- Paneles de administración, gráficas históricas o dashboards analíticos.

## 4. Contrato de datos real (no inventes campos)

El resultado de una evaluación tiene exactamente estos campos:

| Campo | Tipo | Significado |
|---|---|---|
| `image_hash` | string (SHA-256 hex, 64) | Identidad estable de la imagen |
| `label` | `"real"` \| `"fake"` | Etiqueta derivada de comparar `score` con `threshold` |
| `score` | float [0,1] | Probabilidad estimada de que la imagen sea sintética/generada |
| `model_version` | string | Versión del modelo usado |
| `threshold` | float [0,1] | Tau (umbral) aplicado en esta evaluación |
| `source` | `"local"` \| `"external"` | `external` = la imagen se envió a un Space externo (MaaS) |
| `low_confidence` | boolean | `true` si la probabilidad máxima del modelo < `confidence_floor` (0.6) |
| `recommendation` | `"review_priority"` \| `"standard_flow"` | Recomendación de priorización |
| `created_at` | string ISO-8601 UTC | Momento de la evaluación |
| `retention_days` | integer | Retención declarada del registro |

Reglas de presentación derivadas del contrato:
- `score` es la probabilidad de **fake**, no un "riesgo" absoluto ni una certeza.
- `recommendation` solo tiene dos valores. **No inventes bandas verde/ámbar/rojo ni
  niveles "medio" o "crítico".** Si necesitas jerarquía visual, derívala únicamente
  de `recommendation` y muestra `low_confidence` como bandera independiente.
- `label` es una consecuencia del umbral, no una verdad del modelo. Si el analista
  cambia el umbral, la etiqueta cambia: hazlo explícito en la interfaz.
- Cuando `source` sea `external`, adviértele: la imagen salió del perímetro.
- `low_confidence: true` debe ser visible y explicar que el modelo dudó.

Contrato HTTP propuesto (si el endpoint aún no existe, crea el mínimo necesario y
documéntalo; no cambies los nombres de los campos):
- `POST /api/evaluate` — `multipart/form-data` con `image` (jpeg/png/webp) y `tau` opcional.
  Responde el objeto de la tabla.
- `GET /api/health` — estado del servicio.
- Errores: JSON `{"error": "...", "code": 0}` consistente con la CLI.

Incluye un **modo demo** con respuestas de ejemplo (fixtures JSON con los campos de la
tabla) para poder revisar el diseño sin cargar el modelo ni torch. Debe estar
claramente rotulado como demostración.

## 5. Pantallas y flujo

**Pantalla única de triage**, con tres zonas que se leen en orden:
1. **Carga** — zona de arrastre + botón, formatos aceptados (JPEG/PNG/WebP), límite de
   tamaño visible antes de fallar. Al cargar, vista previa de la imagen.
2. **Resultado** — el centro visual de la pantalla. Debe comunicar en un vistazo:
   score, umbral, etiqueta y recomendación. El score es un valor continuo con el
   umbral marcado encima (una escala con marca de tau, por ejemplo), no un donut
   genérico. Debe leerse sin depender solo del color.
3. **Evidencia** — tabla o bloque de metadatos: `model_version`, `source`,
   `created_at`, `retention_days`, `image_hash` (truncado, con acción de copiar).

Acciones del analista:
- "Marcar para revisión prioritaria" / "Enviar a flujo estándar". Si el backend no
  puede persistir esta decisión, dilo en la interfaz y no simules que se guardó.
- Ajustar `tau` antes de evaluar (y dejar claro que el registro oficial usa el umbral
  del servidor).

## 6. Estados que hay que diseñar (no solo el caso feliz)

- Vacío: explica qué hacer, sin relleno.
- Cargando: progreso real; nunca bloquees la interfaz sin feedback.
- Imagen inválida: formato no soportado, archivo demasiado grande, imagen corrupta.
- Error del servicio: timeout, 4xx y 5xx con mensajes distintos y accionables.
- `low_confidence: true`: el modelo no está seguro; sugiere revisión humana.
- `source: external`: advertencia de privacidad.
- Reintento tras error, sin perder la imagen ya cargada cuando sea posible.

## 7. Dirección de diseño

El sujeto es **investigación de fraude**: expedientes, evidencia, cadena de custodia,
priorización. El vocabulario visual debe venir de ahí, no del SaaS genérico.

Evita explícitamente los cinco tics que delatan una interfaz generada:
1. Fondo crema cálido + serif de alto contraste + acento terracota.
2. Fondo casi negro + un único acento ácido.
3. Layout tipo periódico con reglas finas y columnas densas.
4. Kit de tarjetas idénticas redondeadas con la misma sombra suave.
5. Chrome de plantilla: etiquetas en mayúsculas sobre cada título, cadenas con "·",
   `→` pegado a enlaces, monoespaciada para cualquier dato pequeño.

Reglas concretas:
- El elemento memorable es **la relación imagen ↔ score ↔ umbral**. Gasta ahí tu
  audacia y deja el resto disciplinado.
- Tipografía: una o dos familias elegidas para este brief, con escala clara. Nada de
  acentos de una sola palabra en el titular.
- Contraste y accesibilidad: foco de teclado visible, contraste AA, `prefers-reduced-motion`
  respetado, información nunca solo por color.
- Responsive hasta móvil, aunque el uso principal sea escritorio.
- Copy real en español, sin lorem ipsum. Voz activa, botones que dicen qué pasa
  ("Evaluar imagen", "Copiar hash"), errores que explican cómo arreglarlo.
- Nada de animaciones decorativas en cada sección; como mucho, un momento orquestado.

## 8. Restricciones técnicas

- El repo es Python 3.13 con `uv`; **prohibido `pip`, `requirements.txt` y toolchains
  de Node**. Nada de React/Vite salvo que justifiques por qué no se puede hacer con
  HTML/CSS/JS servido por FastAPI.
- Preferencia: plantillas Jinja2 + CSS y JS estáticos servidos por el mismo FastAPI.
- Si agregas dependencias: `uv add` y documenta el motivo en el README.
- Estilo del repo: Ruff, `line-length = 100`, comillas dobles. UI, comentarios y
  mensajes en español; identificadores en inglés.
- No modifiques la lógica de scoring ni el registro de auditoría. La interfaz consume,
  no reimplementa.

## 9. Entregables

1. `docs/diseno-interfaz-web.md` con el plan: paleta (4–6 hex con nombre), tipografías y
   roles, concepto de layout (con wireframe ASCII), y 3–5 principios que hagan esta
   pantalla específica de este brief.
2. Una sección de autocrítica: qué del plan era el default genérico y qué cambiaste.
3. Implementación funcionando en local (`uv run ...`) con el modo demo activable.
4. Capturas de los estados (vacío, cargando, resultado, error) si tu entorno puede
   tomarlas; si no, describe cómo verificarlos a mano.
5. Lista de verificación final de accesibilidad y responsive.

## 10. Criterios de aceptación

- [ ] Se entiende en 5 segundos qué tan prioritario es el caso y por qué.
- [ ] El umbral es visible y su efecto sobre la etiqueta es comprensible.
- [ ] `low_confidence` y `source: external` tienen tratamiento visual propio.
- [ ] La interfaz nunca afirma que la imagen "es fraude".
- [ ] Ningún campo mostrado contradice el contrato de la sección 4.
- [ ] Funciona sin JS roto, con teclado y con movimiento reducido.
- [ ] Copy en español, sin textos de relleno.
- [ ] `uv run ruff check .` y `uv run ruff format --check .` pasan.

Antes de escribir código, muéstrame el plan de diseño de la sección 9 y espera mi
confirmación.
