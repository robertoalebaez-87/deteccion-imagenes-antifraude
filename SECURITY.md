# Política de seguridad

Este proyecto clasifica imágenes como **reales** o **falsas** y entrega un **score
auditable** para priorizar la revisión humana en procesos antifraude. La integridad
de la evidencia, la confidencialidad de los datos analizados y la trazabilidad son
parte del contrato del sistema, por lo que agradecemos cualquier reporte responsable
de vulnerabilidades.

## Versiones soportadas

| Versión | Soporte |
|---------|---------|
| `0.1.x` | ✅ Soportada |
| Anteriores | ❌ Sin soporte |

## Cómo reportar una vulnerabilidad

**No abras un issue público** para vulnerabilidades, ya que expondrías el detalle
antes de que exista una corrección. Usa una de estas vías privadas:

1. **GitHub Security Advisories** (preferido):
   <https://github.com/robertoalebaez-87/deteccion-imagenes-antifraude/security/advisories/new>
2. **Correo:** `roberto_ale.baez@uao.edu.co`

Incluye, cuando sea posible:

- Descripción del problema y su impacto esperado.
- Pasos de reproducción o prueba de concepto.
- Versión/commit afectado y configuración del despliegue.
- Cualquier mitigación sugerida.

## Qué puedes esperar

- **Acuse de recibo:** en un plazo de 48 horas hábiles.
- **Evaluación y severidad:** en un plazo de 5 días hábiles.
- **Coordinación de la divulgación:** acordaremos públicamente el detalle una vez
  publicada la corrección.

Por favor, otorga un plazo razonable para remediar el problema antes de divulgarlo.

## Alcance

Quedan dentro del alcance, entre otros:

- Autenticación, autorización y gestión de roles.
- Exposición de datos o secretos (credenciales, `JWT`, correo SMTP).
- Inyección, validación de entradas y carga de archivos.
- Seguridad del registro auditable y de la evidencia conservada.
- Configuración insegura del despliegue (API, SPA, SQLite, correo).

Quedan fuera del alcance:

- Ingeniería social y ataques físicos.
- Denegación de servicio contra infraestructura de terceros.
- Vulnerabilidades en dependencias sin un vector de explotación demostrable en este
  proyecto (repórtalas aguas arriba; Dependabot ya las vigila).
