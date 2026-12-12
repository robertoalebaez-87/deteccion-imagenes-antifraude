# Vendor de visualización

Bibliotecas servidas localmente para mantener CSP `script-src 'self'` y el
despliegue en un solo proceso, sin CDNs ni build step.

| Archivo | Proyecto | Licencia |
|---------|----------|----------|
| `echarts.min.js` | [Apache ECharts](https://echarts.apache.org/) 5.x | Apache-2.0 |
| `apexcharts.min.js` | [ApexCharts](https://apexcharts.com/) 3.x | MIT |
| `plotly-basic.min.js` | [Plotly.js](https://plotly.com/javascript/) 2.x (bundle básico) | MIT |
| `bootstrap-grid.min.css` | [Bootstrap](https://getbootstrap.com/) 5.x (solo grid) | MIT |

Se cargan bajo demanda desde `web/js/bi.js`; si una biblioteca no está disponible,
la vista muestra un estado vacío en lugar de romper la página. Al actualizar un
archivo, conserva el nombre y verifica el flujo E2E (`make test-e2e`).
