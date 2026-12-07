# Mesa de ayuda

Una cola de incidencias local para registrar problemas, asignar responsables y consultar qué se hizo para resolverlos.

**Python 3.12+ · SQLite · HTTP · HTML/CSS · Sin dependencias externas**

## Caso de uso

En un equipo pequeño, los problemas de soporte suelen quedar repartidos entre mensajes: una impresora atascada, una VPN que no conecta o un equipo sin acceso a la red. La aplicación reúne esas solicitudes en una cola priorizada y conserva un historial de cada cambio.

## Ejecutar

```sh
git clone https://github.com/grandoghp/mesa-ayuda.git
cd mesa-ayuda
python -m soporte
```

Abre **http://127.0.0.1:8080**. La base `soporte.sqlite3` se crea en la carpeta actual y queda fuera de Git.

```sh
python -m soporte --port 8090 --db mi-equipo.sqlite3
```

## Recorrido de demostración

1. Registra «VPN sin conexión» con prioridad alta y un responsable ficticio.
2. Abre la incidencia desde la cola.
3. Cambia el estado a «en curso» y añade una nota de diagnóstico.
4. Márcala como resuelta y revisa el historial.
5. Reinicia la aplicación: los datos permanecen en SQLite.

## Funciones

| Función | Comportamiento |
| --- | --- |
| Prioridades | Alta, media y baja; las solicitudes pendientes aparecen antes que las resueltas |
| Búsqueda | Título, descripción o responsable, sin distinguir mayúsculas |
| Estados | Abierta, en curso y resuelta; la reapertura es explícita |
| Seguimiento | Notas y cambios guardados junto con la incidencia en una transacción |
| Edición simultánea | Una revisión antigua devuelve un conflicto en vez de sobrescribir cambios |
| Consulta JSON | `GET /api/tickets?estado=abierta&q=vpn` |

## Decisiones técnicas

- SQLite con consultas parametrizadas y conexiones por operación.
- Actualización e historial confirmados en la misma transacción.
- Control de revisiones para evitar pérdida de actualizaciones desde dos ventanas.
- Formularios con token CSRF y límites de tamaño.
- Texto escapado en las vistas y política de contenido sin JavaScript.
- Servicio limitado a `127.0.0.1`, con validación del encabezado Host.
- Interfaz adaptable a móvil y controles con etiquetas y foco visible.

```text
soporte/store.py      Persistencia, validación y cambios de estado
soporte/web.py        Rutas HTTP y vistas
soporte/__main__.py   Inicio del servicio
tests/               Pruebas de reglas y peticiones HTTP reales
```

## Verificar

```sh
python -m unittest discover -s tests -v
```

Las pruebas usan bases temporales y un puerto local libre. Cubren persistencia, prioridad, búsqueda, transiciones, conflictos, CSRF, HTML escapado y el recorrido HTTP de creación y seguimiento.

## Alcance

Es una herramienta local y una demostración de desarrollo web con la biblioteca estándar. No incluye cuentas, roles, correo ni adjuntos. El campo «responsable» es una etiqueta, no una identidad autenticada. No expongas el servidor HTTP de desarrollo a Internet. Para usarla como servicio compartido harían falta autenticación, autorización y un servidor de producción.
