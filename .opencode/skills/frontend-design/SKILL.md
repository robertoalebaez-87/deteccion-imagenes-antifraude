---
name: frontend-design
description: Dirección de diseño y revisión de la SPA antifraude (HTML/CSS/JS vanilla servida por FastAPI). Úsala al crear o rediseñar una vista, panel, tarjeta, gráfico o formulario; al auditar jerarquía, tipografía, color, estados de carga/vacío/error, accesibilidad o responsive; o cuando pidan "mejora la interfaz", "rediseña el front", "revisa cómo se ve", "UI/UX", "hazlo más claro" o "ajusta el diseño". Respeta los tokens y restricciones del proyecto y cierra con make check y make test-e2e.
license: Complete terms in LICENSE.txt
---

# Diseño de interfaz · SPA antifraude

Esta skill adapta el criterio de dirección de arte al producto real: una
herramienta operativa donde el analista decide sobre evidencia. El diseño no es
decoración; es la superficie donde se lee un score, se compara riesgo y se
documenta una decisión. La identidad visual ya existe (papel cálido, titulares
serif, burdeos institucional): el trabajo es **jerarquía, claridad y craft de
estados**, no reinventar la marca en cada tarea.

> Basada en la skill `frontend-design` original (Apache-2.0). Ver `LICENSE.txt`.

## Cuándo usarla

- Crear una vista, sección, tarjeta, tabla, gráfico o formulario nuevos.
- Rediseñar o "limpiar" una pantalla existente sin cambiar el stack.
- Revisar accesibilidad, responsive o consistencia con el sistema visual.
- Antes de un piloto o demo: la UI debe verse terminada, no de plantilla.

## Restricciones duras del proyecto

| Restricción | Consecuencia práctica |
|---|---|
| SPA vanilla, sin framework ni bundler | Nada de React/Vue/Tailwind/npm. HTML en plantillas JS, CSS en `styles.css`. |
| CSP estricta (`api/security_headers.py`) | `script-src 'self'`, `font-src 'self'`, `img-src 'self' data: blob:`. Sin CDN, Google Fonts, `<script>` inline ni imágenes remotas. |
| Un solo proceso y sin build | No agregues dependencias de frontend; los gráficos son SVG propios (`charts.js`). |
| Todo dato dinámico se escapa | `esc()` de `components.js` o `textContent`; nunca `innerHTML` con datos sin escapar. |
| Permisos centralizados | La UI oculta con `PERMISSIONS`; el servidor niega. No muestres controles muertos ni confíes en ocultar. |
| Idioma | UI, textos y comentarios en español; identificadores en inglés; cifras y fechas con `fmt*`. |
| Tokens | Colores, radios y sombras desde `:root` en `styles.css`; no hardcodees hex nuevos en componentes. |
| E2E obligatorio | Cada vista falla ante error JS, consola o HTTP 4xx/5xx; los `h1` se verifican por texto. |

## Mapa del sistema visual (inventario vivo)

| Pieza | Dónde | Qué respetar |
|---|---|---|
| Tokens | `styles.css` · `:root` | `--ink`, `--paper`, `--surface`, `--line`, `--accent` (#8b1a28), `--gold`, estados `--ok/warn/danger/info`, `--radius`, sombras, `--sans/--serif/--mono`. |
| Layout | `index.html` + `.app/.shell` | Sidebar 252 px, topbar 72 px, `#view` con `tabindex="-1"`; el foco se mueve al cambiar de vista. |
| Componentes | `styles.css` | `.btn` (primary/ghost/sm/block), `.field/.input`, `.card` (head/body), `.table`, `.badge--*`, `.pill`, `.modal`, `.toast`, `.skeleton`, `.empty`, `.heatmap`, `.chart`. |
| Utilidades | `js/components.js` | `esc`, `icon`, `pageHeader`, `badgeStatus/Risk/Result`, `fmtDate/DateTime/Relative/Number/Pct/Bytes/Ms/Duration`, `openModal`, `toast`, `setBusy`, `hasPermission`. |
| Gráficos | `js/charts.js` | SVG accesible: título, leyenda y alternativa textual; reutiliza la paleta semántica. |
| Rutas y vistas | `js/app.js` · `js/views/*.js` | `ROUTES` define título, grupo, permiso y render; el `h1` de cada vista está fijado en `tests/test_ui_e2e.py` (`_HEADINGS`). |
| Referencia visual | `web/index.html` (login) y `views/dashboard.js` | Ahí vive el tono editorial de la marca; úsalo como punto de partida, no lo copies a ciegas. |

## Proceso: decidir, planear, construir, criticar

1. **Entiende la tarea del usuario**, no la pantalla. En este producto suele ser:
   decidir un caso, comparar riesgo, revisar evidencia o demostrar trazabilidad.
   Identifica el dato que sostiene esa tarea y el que solo decora.
2. **Plan corto antes de codificar** (una página, no un documento):

   ```text
   Vista: ...
   Tarea: ...
   Jerarquía: 1) ... 2) ... 3) ...
   Layout:   [ASCII: sidebar | contenido | acciones]
   Tokens:   fondo ..., superficie ..., acento ..., señal de riesgo ...
   Estados:  carga / vacío / error / sin permiso / éxito
   Riesgo de diseño: ¿qué haría que esto se viera como cualquier panel?
   ```

3. **Contrasta el plan con el brief**. Si el layout, la paleta o los componentes
   podrían pertenecer a cualquier dashboard de administración, revisa esa parte
   y di qué cambiaste y por qué. La singularidad aquí viene de la **información**
   (score, umbral, confianza, evidencia, decisión humana), no de un efecto.
4. **Implementa el diff mínimo**. Reutiliza componentes y clases existentes;
   agrega una clase nueva solo si se repetirá. Mantén `styles.css` ordenado por
   secciones y evita estilos de una sola pantalla.
5. **Verifica con el navegador**, no solo con el ojo en el código:

   ```bash
   make serve
   make shots
   ```

   `make shots` ejecuta la suite E2E con `QA_SCREENSHOTS_DIR` y guarda una captura
   por vista y ancho (`dashboard-1440.png`, `dashboard-390.png`, …) en
   `.deteccion/qa/`. Revisa ambas columnas: escritorio y móvil. `.deteccion/` está
   ignorado por Git: úsalo para artefactos, no para código.
6. **Cierra con la suite**: `make check` y `make test-e2e`. Si el flujo es nuevo,
   agrega una prueba E2E en `tests/test_ui_e2e.py` con el patrón existente.

## Principios de dirección

- **Jerarquía antes que decoración.** Una vista debe responder en 3 segundos:
  qué es, cuál es el estado y cuál es la siguiente acción. Un solo elemento
  memorable por pantalla; el resto, disciplinado.
- **El dato manda.** Cifras alineadas, `font-variant-numeric: tabular-nums`,
  precisión consistente, unidades explícitas y contexto (denominador, periodo,
  umbral). Un porcentaje sin base es ruido.
- **Tipografía con oficio.** Serif para titulares, sans para cuerpo y mono para
  hashes/IDs. Escala clara y pesos intencionales. No pongas `eyebrow` sobre cada
  sección ni destaques una sola palabra del titular cambiando color o estilo.
- **Color semántico, nunca único.** Bajo/medio/alto/crítico tienen tokens fijos;
  el color siempre va acompañado de texto o forma. No inventes una paleta
  paralela para una vista nueva.
- **Densidad de operación.** Tablas y listas compactas para comparar; tarjetas
  solo cuando cada elemento es una unidad de decisión. Evita la "sopa de cards"
  y el mismo `border-radius`/sombra para todo.
- **Estructura con información.** Numeración solo si hay secuencia real (llegó,
  se revisó, se auditó). Divisores y bordes agrupan; no decoran.
- **Movimiento con propósito.** Respeta `prefers-reduced-motion` (ya hay bloque
  global). Anima lo que confirma una acción o muestra un cambio; nada de
  `fade-and-slide-up` en cada sección ni hover en cada tarjeta.
- **Escritura de interfaz.** Voz activa y verbos consistentes: "Publicar" →
  "Publicado". Errores que dicen qué pasó y cómo seguir; vacíos que invitan a
  actuar; sin jerga técnica ni certezas falsas ("el score prioriza; la decisión
  es humana"). Nada de emojis: los iconos son SVG (`icon()`).
- **Restricción.** Antes de entregar, quita un accesorio. Si una sombra, un
  gradiente o una etiqueta no ayudan a decidir, sobran.

## Tells de diseño generado que debes evitar

La marca del proyecto ya usa papel cálido, serif y acento burdeos: **no es un
tell aquí, es la identidad**. El riesgo es añadirle la capa genérica encima:

- Tarjetas idénticas para todo, con el mismo radio y la misma sombra suave.
- Gradientes decorativos, "glows" y fondos con manchas sin función.
- `eyebrow` en mayúsculas sobre cada bloque, cadenas "A · B · C", etiquetas
  "PALABRA — fragmento" y `→` pegado a botones y enlaces.
- Marcadores 01/02/03 en contenido que no es una secuencia.
- Monospace decorativo para etiquetas pequeñas y negros tintados (#0B0B0B) en
  lugar de los tokens.
- Entradas animadas sección por sección y hover en cada card.
- Un "hero" de landing dentro de un panel operativo: el primer pantallazo de una
  vista es su superficie de decisión, no un escaparate.

## Accesibilidad y estados

- **Teclado**: todo control alcanzable; foco visible (`:focus-visible` ya está);
  modales con foco atrapado y `Esc`; pestañas con flechas/Home/End.
- **Semántica**: `button` para acciones, `a` para navegación, tablas con `th`,
  formularios con `label`, diálogos con `role="dialog"` y nombre accesible.
- **Contraste**: AA (4.5:1 en texto normal, 3:1 en texto grande). El rojo y el
  verde no pueden ser la única señal.
- **Estados completos**: `skeleton` al cargar, `.empty` con siguiente paso,
  error accionable con `role="alert"`, éxito con `toast`, `setBusy` para enviar.
- **Responsive real**: probado a 390 px sin desbordamiento horizontal; objetivos
  táctiles de al menos 40 px; el menú lateral se abre/cierra como ya lo hace.
- **Gráficos**: título y descripción, leyenda legible y una alternativa textual
  o tabla cuando el dato es crítico; no dependas del color.

## Checklist de cierre

- [ ] `make check` en verde.
- [ ] `make test-e2e` en verde; si el flujo es nuevo, tiene su prueba.
- [ ] Capturas revisadas en 1440 px y 390 px (`QA_SCREENSHOTS_DIR`).
- [ ] Sin errores de consola, JS ni respuestas 4xx/5xx en el flujo.
- [ ] Navegación solo con teclado y foco visible en todo el recorrido.
- [ ] Estados de carga, vacío, error y sin permiso resueltos.
- [ ] Colores/radios/sombras desde tokens; sin hex sueltos nuevos.
- [ ] Todo dato dinámico pasa por `esc()` o `textContent`.
- [ ] Textos en español, consistentes y sin promesas que el modelo no sostiene.
- [ ] Sin dependencias, fuentes ni recursos externos (CSP).
- [ ] Sin desbordamiento horizontal a 390 px.

## Errores comunes

- Trasladar el look de una landing al panel: aquí se opera, no se vende.
- Cambiar la paleta o las tipografías "para que se sienta nuevo": rompe la
  identidad y la confianza en una herramienta de auditoría.
- Cambiar el `h1` de una vista sin actualizar `_HEADINGS` en `test_ui_e2e.py`.
- Resolver un permiso ocultando el botón sin que el servidor lo niegue.
- Insertar datos de la API con `innerHTML` sin `esc()`.
- Cargar una fuente desde Google Fonts: la CSP la bloquea y la vista pierde el
  tipo sin avisar.
- Añadir un `<script>` inline o un handler `onclick="..."`: prohibido por CSP.
- Duplicar colores de gráficos a mano en cada vista en lugar de reutilizar la
  paleta semántica.
- Entregar sin mirar la captura: el código "correcto" puede verse mal.
