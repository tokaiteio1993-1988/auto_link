# auto_link

[English](README.md) | **Español**

**Auditor de enlaces rotos, generador de informes y limpiador de HTML para Python, rápido y multihilo.**

`auto_link` analiza archivos HTML sueltos o carpetas completas de un sitio web, comprueba enlaces y recursos multimedia en paralelo, exporta informes en **JSON**, **CSV** o **Markdown**, y limpia o repara las referencias rotas de forma segura sin estropear la codificación de los archivos.

---

## Inicio rápido

```bash
pip install https://github.com/tokaiteio1993-1988/auto_link/archive/refs/heads/main.zip
auto_link ./sitio_web/ -r --check --only-broken
```

---

## Instalación y actualización

Requiere **Python 3.10 o superior**.

### Instalar directamente desde GitHub (no hace falta `git`)

```bash
pip install https://github.com/tokaiteio1993-1988/auto_link/archive/refs/heads/main.zip
```

Para una instalación global y aislada del comando (recomendado en Debian/Ubuntu con PEP 668), usa [pipx](https://pipx.pypa.io/):

```bash
pipx install https://github.com/tokaiteio1993-1988/auto_link/archive/refs/heads/main.zip
```

### Instalar desde una copia local

```bash
pip install .
```

Para desarrollar y ejecutar los tests (instalación editable, así el comando instalado siempre coincide con tu copia de trabajo):

```bash
pip install -e ".[dev]"
```

Tras la instalación, el comando `auto_link` está disponible en **Windows, Linux y macOS**. También puedes ejecutarlo con `python -m auto_link` o `python auto_link.py`.

### Idioma (inglés y español)

La primera vez que ejecutas `auto_link` en una terminal te pide elegir **English** o **Español** y recuerda tu elección.

```bash
auto_link --set-lang          # volver a elegir
auto_link --set-lang es       # guardar español
auto_link index.html --lang en   # solo esta ejecución
```

Prioridad: `--lang` > variable de entorno `AUTO_LINK_LANG` > elección guardada > idioma del sistema. Las ejecuciones no interactivas (scripts, tuberías) nunca preguntan y usan el idioma del sistema. La elección se guarda en `%APPDATA%\auto_link\config.json` en Windows y en `~/.config/auto_link/config.json` en Linux/macOS.

### Actualizar desde la v1.x

Si tienes una instalación antigua v1.x de un solo archivo, ejecuta:

```bash
auto_link --update
```

Tu script local se sustituye por el lanzador ligero de migración v2 (`auto_link.py`), que instala el paquete modular v2.x completo en la siguiente ejecución.

### `error: externally-managed-environment` (Kali, Debian, Ubuntu)

Estos sistemas protegen su Python (PEP 668), así que `pip` no puede instalar en él. Desde la v2.2.0, `auto_link --update` lo detecta e instala con **pipx** automáticamente. Si no tienes pipx, o tienes una versión antigua cuya actualización falla con este error, ejecuta una vez:

```bash
sudo apt install pipx
pipx ensurepath
which -a auto_link              # muestra cualquier lanzador antiguo de auto_link
sudo rm /ruta/al/auto_link/antiguo  # borra el lanzador antiguo que mostró (no ~/.local/bin/auto_link)
pipx install --force https://github.com/tokaiteio1993-1988/auto_link/archive/refs/heads/main.zip
```

Después abre una terminal nueva. Las siguientes ejecuciones de `auto_link --update` seguirán funcionando, porque el entorno propio de pipx sí acepta `pip`.

---

## Ejemplos de uso

### 1. Comprobación interactiva de un archivo
```bash
auto_link index.html
```

### 2. Analizar un sitio de forma recursiva (mostrar solo problemas)
```bash
auto_link ./mi_sitio/ -r --only-broken
```

### 3. Auditoría de solo lectura con informe
Se ejecuta sin preguntar, no modifica ningún archivo y sale con código `1` si encuentra enlaces rotos:
```bash
auto_link ./mi_sitio/ -r --check --report auditoria.md
auto_link ./mi_sitio/ -r --dry-run --report auditoria.json
auto_link ./mi_sitio/ -r --check --report auditoria.csv -q
```

### 4. Auditar todos los recursos y archivos locales
Comprueba `<a>`, `<img>` (`src` y cada candidato de `srcset`), `<link>`, `<script>`, `<iframe>`, `<source>` (`src`/`srcset`), `<audio>`, `<video>` (`src`/`poster`), `<track>`, `<embed>` y `<object data>`, resolviendo `<base href>`, rutas relativas a la raíz y nombres de archivo codificados en la URL:
```bash
auto_link ./mi_sitio/ -r --all-tags --check-local --check
```

### 5. Omitir dominios que bloquean bots y patrones de URL
```bash
auto_link ./mi_sitio/ -r \
  --exclude-domain linkedin.com \
  --exclude-domain x.com \
  --ignore "localhost|127\.0\.0\.1|/borradores/" \
  --check
```

### 6. Limpiar los enlaces rotos en el propio archivo (con copia de seguridad)
```bash
auto_link index.html --in-place --unwrap
```
Cada ejecución guarda antes una copia nueva (`index.html.bak`, luego `index.html.bak.1`, `index.html.bak.2`…), así que el primer `.bak` siempre contiene el archivo original.

### 7. Exportar una copia limpia completa a otra carpeta
Conserva todo el árbol de subcarpetas. Los archivos con enlaces rotos se limpian; los que no cambian (o los que se omiten al limpiar) se copian byte a byte, de modo que la carpeta de salida siempre refleja todos los HTML analizados:
```bash
auto_link ./mi_sitio/ -r --unwrap -o ./sitio_limpio/
```

### 8. Buscar actualizaciones y actualizar
```bash
auto_link --update
```

---

## Modos de limpieza

| Modo | Opción | Comportamiento | Ejemplo (`<a href="404">Leer más</a>`) |
|---|---|---|---|
| **Desenvolver** | `--unwrap` | Quita las etiquetas `<a>`/`<object>` rotas pero conserva su contenido; elimina las etiquetas de recursos rotas (`<img>`, `<script>`, etc.) | `Leer más` |
| **Eliminar** | `--decompose` | Borra la etiqueta rota entera y todo su contenido | *(eliminado)* |
| **Sustituir** | Opción interactiva `3` | Pregunta una vez por cada URL rota única para sustituir todas sus apariciones, desenvolver u omitir | `<a href="nueva-url">Leer más</a>` |
| **Comprobar / simulación** | `--check` / `--dry-run` | Auditoría de solo lectura; no modifica archivos y sale con `1` si hay enlaces rotos | *(sin cambios)* |

Los atributos opcionales se tratan con cuidado en todos los modos: un candidato roto de `srcset` se quita de la lista (la imagen conserva sus demás candidatos) y un `poster` roto se quita sin borrar el `<video>`. Un `<picture><source>` que se queda sin candidatos se elimina.

---

## Referencia de opciones

| Opción | Por defecto | Descripción |
|---|---|---|
| `target` | *(obligatorio)* | Ruta a un archivo HTML o a una carpeta con archivos HTML |
| `-r, --recursive` | `false` | Busca también archivos `.html`/`.htm` en las subcarpetas (omite `cleaned_*.html`) |
| `-w, --workers <N>` | `10` | Número de hilos de comprobación simultáneos |
| `-t, --timeout <S>` | `8` | Tiempo máximo de espera HTTP en segundos |
| `--retries <N>` | `2` | Reintentos con espera exponencial ante errores temporales y HTTP `429` |
| `-o, --output <RUTA>` | *(ninguno)* | Archivo o carpeta de salida (conserva subcarpetas; no se puede combinar con `-i`) |
| `-i, --in-place` | `false` | Sobrescribe los archivos originales tras guardar una copia exacta (`.bak`, `.bak.1`, … nunca se sobrescriben) |
| `--check-local` | `false` | Comprueba que las rutas locales y relativas existen en disco |
| `--all-tags` | `false` | Comprueba también imágenes y recursos: `<img>` `src`/`srcset`, `<link>`, `<script>`, `<iframe>`, `<source>` `src`/`srcset`, `<audio>`, `<video>` `src`/`poster`, `<track>`, `<embed>`, `<object data>` |
| `--ignore <REGEX>` | *(ninguno)* | Omite las URL que coincidan con una expresión regular (se puede repetir) |
| `--exclude-domain <DOMINIO>` | *(ninguno)* | Omite un dominio y todos sus subdominios (se puede repetir) |
| `--unwrap` | *(ninguno)* | No interactivo: desenvuelve los enlaces `<a>` rotos y elimina las etiquetas de recursos rotas |
| `--decompose` | *(ninguno)* | No interactivo: elimina las etiquetas rotas y su contenido |
| `--check`, `--dry-run` | *(ninguno)* | Auditoría no interactiva de solo lectura |
| `--report <RUTA>` | *(ninguno)* | Exporta un informe (formato según la extensión `.json`, `.csv`, `.md`) |
| `--report-format <FMT>` | *(según extensión)* | Formato del informe explícito (`json`, `csv`, `md`) |
| `--only-broken` | `false` | Oculta los enlaces que funcionan en la salida de la consola |
| `-q, --quiet` | `false` | Salida mínima (solo errores y resúmenes de archivos con enlaces rotos) |
| `--no-survey` | `false` | Desactiva la encuesta de opinión al final |
| `--lang <en\|es>` | *(elección guardada)* | Idioma de la interfaz solo para esta ejecución |
| `--set-lang [en\|es]` | N/A | Guarda el idioma predeterminado (pregunta si no se indica) y sale |
| `--update` | `false` | Busca una versión nueva en GitHub y actualiza con `pip` |
| `-v, --version` | N/A | Muestra la versión instalada y sale |

---

## Códigos de salida

Cada tipo de fallo tiene su propio código (también disponible en Python como `auto_link.ExitCode`). Si en una ejecución ocurren varios problemas, **gana el código más alto**; `70`, `130` y `141` detienen la ejecución de inmediato.

| Código | Nombre | Significado |
|---|---|---|
| `0` | `OK` | Terminó correctamente (y sin enlaces rotos en modo `--check`) |
| `1` | `BROKEN_LINKS` | Se encontraron enlaces rotos en modo `--check`/`--dry-run` |
| `2` | `USAGE` | Argumentos no válidos o incompatibles, falta el objetivo, o `-o` es un archivo cuando el objetivo es una carpeta |
| `3` | `NO_INPUT` | El objetivo no existe, no es un archivo `.html`/`.htm`, o la carpeta no tiene archivos HTML |
| `4` | `READ_ERROR` | No se pudo leer o analizar un archivo HTML (los demás se siguen procesando) |
| `5` | `WRITE_ERROR` | No se pudo escribir un archivo limpio, una copia de seguridad o una copia de `-o` (los originales nunca quedan a medio escribir) |
| `6` | `REPORT_ERROR` | No se pudo escribir el archivo de `--report` |
| `7` | `UPDATE_ERROR` | Falló `--update` (error de red o de `pip`) |
| `8` | `CONFIG_ERROR` | No se pudo guardar la preferencia de idioma (`--set-lang`) |
| `70` | `INTERNAL_ERROR` | Fallo inesperado: vuelve a ejecutarlo con `AUTO_LINK_DEBUG=1` para ver el detalle y repórtalo, por favor |
| `130` | `INTERRUPTED` | Cancelado con `Ctrl+C` (se descartan las comprobaciones pendientes) |
| `141` | `OUTPUT_CLOSED` | La salida estándar se cerró antes de tiempo (por ejemplo `auto_link ... \| head`) |

> **Cambio en esta versión:** antes, los fallos de lectura, escritura y actualización salían con `1`. Ahora tienen su propio código (`4`, `5`, `7`), y ejecutar sin objetivo sale con `2`.

---

## Arquitectura y garantías de seguridad

* **Concurrencia en todo el sitio y reutilización de sesiones:** primero se recogen los enlaces de *todos* los archivos y luego se comprueban juntos en un único `ThreadPoolExecutor` compartido, así que los sitios con muchas páginas pequeñas aprovechan todos los hilos. Las páginas analizadas se descartan entre fases para limitar el uso de memoria. Las URL repetidas se comprueban una sola vez aunque estén en archivos distintos, las peticiones simultáneas a la misma URL se unifican en una, se reutiliza un grupo limitado de sesiones `requests.Session` y hay un límite de conexiones simultáneas por servidor.
* **Detección inteligente y respeto de los límites de peticiones:** primero envía peticiones `HEAD` ligeras y, si el servidor las rechaza, recurre a un `GET` en streaming. Los errores temporales `502`/`503`/`504`, los tiempos de espera agotados y las respuestas `429` se reintentan con una espera limitada. Las respuestas `429` persistentes se muestran como **avisos** y nunca se modifican ni se eliminan. Una URL mal formada se marca como rota y nunca detiene la ejecución.
* **Integridad de la codificación y de las copias:** conserva la codificación original del archivo (`UTF-8`, `UTF-8 con BOM`, `<meta charset>`, `Windows-1252`, `Latin-1`) y sus saltos de línea. Los documentos editados los serializa BeautifulSoup (`html.parser`), por lo que puede haber pequeñas normalizaciones de espacios o entidades HTML. Los archivos se escriben de forma atómica (archivo temporal + renombrado), y los caracteres que la codificación no admite se guardan como referencias de carácter HTML (`&#8364;`) en lugar de `?`. `--in-place` siempre guarda antes una copia exacta nueva y cancela si no puede hacerlo.
* **Preparado para automatizar y multiplataforma:** desactiva los colores ANSI cuando la salida no es una terminal o cuando está definida `NO_COLOR`, configura la consola en UTF-8 en Windows, no hace preguntas en ejecuciones no interactivas e informa de cada tipo de fallo con un código de salida distinto.

---

## Desarrollo y tests

Instala las dependencias de desarrollo y ejecuta los tests sin conexión (usan un servidor HTTP local, así que no hace falta internet):

```bash
pip install -e ".[dev]"
pytest
```

Los tests solo se ejecutan en local, así que ejecuta `pytest` antes de cada push.

---

## Estructura del repositorio

```text
auto_link/
├── pyproject.toml           # Metadatos del paquete, dependencias y comando
├── auto_link.py             # Lanzador de migración desde v1.x (--update) y ejecución directa
├── LICENSE                  # Licencia MIT
├── README.md                # Documentación (inglés)
├── README.es.md             # Documentación (español)
├── src/auto_link/
│   ├── __init__.py          # Versión única del paquete y API pública
│   ├── __main__.py          # Punto de entrada de `python -m auto_link`
│   ├── checker.py           # Comprobador HTTP con sesiones, reintentos, exclusiones y caché
│   ├── processor.py         # Análisis HTML, srcset, comprobación de todo el sitio y limpieza
│   ├── reporters.py         # Exportadores de informes JSON, CSV y Markdown
│   ├── updater.py           # Comparación de versiones PEP 440 y autoactualización con pip
│   ├── console.py           # Colores ANSI y consola UTF-8 en Windows
│   ├── i18n.py              # Mensajes en inglés/español y preferencia de idioma guardada
│   ├── exit_codes.py        # Enum ExitCode (un código por tipo de fallo)
│   ├── project.py           # URL del repositorio (definidas en un solo sitio)
│   └── cli.py               # Opciones, gestión de errores y punto de entrada
└── tests/
    ├── conftest.py          # Servidor HTTP local para los tests
    ├── test_checker.py      # Comprobador, reintentos, caché y exclusiones
    ├── test_processor.py    # Análisis, srcset, copias de seguridad, codificación y salida
    ├── test_reporters.py    # Exportación JSON, CSV y Markdown
    ├── test_updater.py      # Actualizador SemVer/PEP 440 y lanzador de migración
    ├── test_i18n.py         # Selección de idioma, persistencia y traducciones
    └── test_cli.py          # CLI de principio a fin y códigos de salida
```

---

## Licencia y opiniones

Publicado bajo la [Licencia MIT](LICENSE).

| **¿Te ha resultado útil auto_link?** | **Informa de un error o sugiere una mejora** |
|:---:|:---:|
| Apoya el proyecto dándole una estrella en GitHub:<br><br>[Dar una estrella en GitHub](https://github.com/tokaiteio1993-1988/auto_link) | Consulta las incidencias existentes o abre una nueva:<br><br>[Ver incidencias](https://github.com/tokaiteio1993-1988/auto_link/issues) \| [Abrir incidencia](https://github.com/tokaiteio1993-1988/auto_link/issues/new) |
