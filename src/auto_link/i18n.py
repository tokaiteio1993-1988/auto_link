"""Language support (English / Spanish) and persisted language preference.

Resolution order for the active language:
    1. ``--lang`` flag (one run only)
    2. ``AUTO_LINK_LANG`` environment variable
    3. Saved preference in the user config file
    4. Interactive first-run chooser (only on a real terminal; the choice is saved)
    5. System locale (Spanish if the OS is in Spanish, otherwise English)
"""

from __future__ import annotations

import json
import locale
import os
import sys
from typing import Dict, Optional

SUPPORTED_LANGUAGES = ("en", "es")
DEFAULT_LANGUAGE = "en"
LANGUAGE_NAMES = {"en": "English", "es": "Español"}

ENV_LANG = "AUTO_LINK_LANG"
ENV_CONFIG_DIR = "AUTO_LINK_CONFIG_DIR"
CONFIG_FILENAME = "config.json"

MESSAGES: Dict[str, Dict[str, str]] = {
    "en": {
        # Language chooser
        "lang.saved": "Language set to {name}. Change it anytime with: auto_link --set-lang",
        "lang.save_failed": "[!] Could not save language preference ({error}).",
        # Satisfaction survey
        "survey.title": " Was auto_link useful to you?",
        "survey.yes_key": "y",
        "survey.yes": "Yes",
        "survey.no": "No",
        "survey.skip_key": "s / skip",
        "survey.skip": "Skip (or press Enter)",
        "survey.prompt": "\nYour answer: ",
        "survey.thanks": "Thanks for using auto_link!",
        "survey.star": "If you liked it, consider giving it a star on GitHub:",
        "survey.sorry": "Sorry it wasn't useful.",
        "survey.report": "Please report issues or suggest improvements on GitHub:",
        "survey.new_issue": "Or open a new issue directly:",
        # Argument parser
        "arg.usage": "usage: ",
        "arg.positionals": "positional arguments",
        "arg.options": "options",
        "arg.error": "{prog}: error: {message}\n",
        "arg.invalid_int": "'{value}' is not a valid integer",
        "arg.min1": "value must be >= 1",
        "arg.description": "Fast, multi-threaded broken link checker, auditor, and cleaner for HTML files.",
        "arg.examples": "Examples:",
        "help.help": "Show this help message and exit",
        "help.target": "Path to an HTML file or a directory containing HTML files",
        "help.recursive": "Recursively scan subdirectories for HTML files",
        "help.workers": "Number of concurrent checking threads (default: 10)",
        "help.timeout": "HTTP request timeout in seconds (default: 8)",
        "help.retries": "Number of retries for transient errors / HTTP 429 (default: 2)",
        "help.output": "Output destination path or directory",
        "help.in_place": "Overwrite target HTML file in place (creates .bak backup)",
        "help.check_local": "Verify if local relative files referenced by links exist on disk",
        "help.all_tags": "Also check images and assets: <img> src/srcset, <link>, <script>, <iframe>, <source> src/srcset, <audio>, <video> src/poster, <track>, <embed>, <object data>",
        "help.ignore": "Skip URLs matching this regular expression (can be repeated)",
        "help.exclude_domain": "Skip links pointing to this domain or its subdomains (can be repeated)",
        "help.unwrap": "Non-interactive: automatically unwrap broken links (keeps anchor text)",
        "help.decompose": "Non-interactive: automatically remove broken tags completely",
        "help.check": "Non-interactive audit mode: check links without modifying files (exits 1 if broken links exist)",
        "help.report": "Export audit report to a file (format inferred from .json, .csv, .md)",
        "help.report_format": "Explicit report format (overrides extension inference)",
        "help.only_broken": "Only print broken and rate-limited links (hide working links)",
        "help.quiet": "Suppress detailed output (only print errors and broken file summaries)",
        "help.no_survey": "Disable the interactive feedback prompt at the end of execution",
        "help.update": "Check GitHub for updates and upgrade auto_link",
        "help.lang": "Interface language for this run (en = English, es = Spanish)",
        "help.set_lang": "Save the default interface language (asks if no value is given) and exit",
        "help.version": "Show the installed version and exit",
        "err.retries": "--retries must be >= 0",
        "err.report_format": "--report-format requires --report <PATH>",
        "err.ignore_regex": "Invalid --ignore regex '{pattern}': {error}",
        # Main run
        "main.output_is_file": "[!] Error: Output path '{output}' is an existing file, but target is a directory.",
        "main.no_files": "[!] No HTML files found to process at '{target}'.",
        "main.found": "[+] Found {count} HTML file(s) to process.",
        "main.report_ok": "[i] Report exported ({fmt}) to: {path}",
        "main.report_fail": "[!] Failed to write report to '{path}': {error}",
        "main.finished": "[OK] Finished processing all files!",
        "main.interrupted": "[!] Cancelled by the user (Ctrl+C).",
        "main.out_of_memory": "[!] Out of memory. Try scanning fewer files at once or lowering --workers.",
        "main.internal_error": "[!] Unexpected internal error: {error}",
        "main.internal_hint": "    This is a bug in auto_link. Run again with AUTO_LINK_DEBUG=1 for details and report it at: {url}",
        # Processor
        "proc.walk_error": "[!] Could not read folder: {error}",
        "proc.checking_all": "[+] Checking {count} unique link(s) across {files} file(s) with {workers} parallel workers...",
        "proc.not_html": "[!] Error: File '{path}' does not have an HTML extension (.html, .htm).",
        "proc.not_found": "[!] Error: Path '{path}' was not found.",
        "proc.copied": "[i] Copied unchanged document to: {path}",
        "proc.copy_error": "[!] Error copying unchanged file to output: {error}",
        "proc.analyzing": "Analyzing: ",
        "proc.read_error": "[!] Error reading '{path}': {error}",
        "proc.base_href": "Document <base href>: ",
        "proc.total_links": "Total links to check: {total} ({unique} unique)",
        "proc.skipped_local": "Local/relative links skipped: {count} (use --check-local to verify them)",
        "proc.no_links": "[OK] No links to verify in this document.",
        "proc.checking": "[+] Checking {count} unique link(s) with {workers} parallel workers...",
        "status.ok": "OK",
        "status.warning": "WARNING",
        "status.ignored": "IGNORED",
        "status.broken": "BROKEN",
        "proc.summary": "[+] Summary for {name}:",
        "proc.sum_broken": "    - Broken links:  ",
        "proc.sum_warnings": "    - Warnings:      ",
        "proc.sum_ignored": "    - Ignored links: ",
        "proc.sum_working": "    - Working links: ",
        "proc.quiet_broken": "[BROKEN] {path}: {count} broken link(s)",
        "proc.no_broken": "[OK] No broken links found. No changes needed.",
        "proc.check_only": "[i] Check-only mode: no files were modified.",
        "proc.non_interactive": "[i] Non-interactive input detected without --unwrap/--decompose; skipping modifications.",
        "proc.menu_title": "\nCleaning options:",
        "proc.menu_1": " 1. Unwrap (remove link tag, keep anchor text) [Recommended]",
        "proc.menu_2": " 2. Decompose (delete entire broken tag and its contents)",
        "proc.menu_3": " 3. Replace broken URLs interactively",
        "proc.menu_n": " n. Do not modify file [Default]",
        "proc.menu_prompt": "\nChoose an option (1/2/3/n) [n]: ",
        "proc.interrupted": "\n[+] Interrupted. No modifications made to file.",
        "proc.unwrapped": "[+] Cleaned/unwrapped {count} broken link(s).",
        "proc.removed": "[+] Removed {count} broken tag(s).",
        "proc.occurrences": " ({count} occurrences)",
        "proc.broken_link": "\nBroken link: {url} ({reason}){note}",
        "proc.replace_prompt": "Enter replacement URL (Enter to unwrap, 's' to skip): ",
        "proc.replace_interrupted": "\n[+] Interrupted. Remaining links left unchanged.",
        "proc.skipped": "-> Skipped.",
        "proc.replaced": "-> Replaced {count} occurrence(s) with: {url}",
        "proc.unwrapped_n": "-> Unwrapped {count} occurrence(s).",
        "proc.no_changes": "[+] No modifications made to file.",
        "proc.output_error": "[!] Error preparing output path: {error}",
        "proc.backup": "[i] Backup created at: {path}",
        "proc.backup_fail": "[!] Could not create backup file ({error}). Aborting in-place overwrite.",
        "proc.saved": "[OK] Saved cleaned document to: {path}",
        "proc.write_error": "[!] Error writing output file: {error}",
        # Checker reasons
        "reason.ignored_pattern": "Ignored by pattern ({pattern})",
        "reason.excluded_domain": "Excluded domain ({domain})",
        "reason.local_skipped": "Local/relative link (skipped)",
        "reason.cached": "{reason} (cached)",
        "reason.local_exists": "Local file exists",
        "reason.local_missing": "Local file not found ({path})",
        "reason.request_failed": "Request failed",
        "reason.rate_limited": "HTTP 429 Rate Limited (not modified)",
        "reason.timeout": "Timeout after {seconds}s",
        "reason.redirects": "Too many redirects",
        "reason.ssl": "SSL Certificate Error",
        "reason.connection": "Connection / DNS Error",
        "reason.request_failed_exc": "Request failed ({exc})",
        "reason.invalid_url": "Invalid URL ({exc})",
        "reason.check_crashed": "Could not check link ({exc})",
        # Updater
        "upd.checking": "[+] Checking for updates from GitHub...",
        "upd.http_fail": "[!] Failed to check for updates from GitHub (HTTP {code}).",
        "upd.no_version": "[!] Could not determine remote version from GitHub.",
        "upd.current": "Current version: ",
        "upd.latest": "Latest version:  ",
        "upd.up_to_date": "[OK] auto_link is already up to date!",
        "upd.updating": "[*] Newer version ({version}) available! Updating via pip...",
        "upd.success": "[OK] Successfully updated auto_link to version {version}!",
        "upd.pip_fail": "[!] pip failed to install the update (exit code {code}).",
        "upd.manual": "[i] You can update manually with:",
        "upd.network": "[!] Network error while checking for updates: {error}",
        "upd.externally_managed": "[!] This system Python is managed by the OS (PEP 668), so pip cannot install into it, and pipx is not installed.",
        "upd.install_pipx": "[i] Install pipx and auto_link with:",
        "upd.using_pipx": "[i] System Python is managed by the OS (PEP 668): installing with pipx instead of pip...",
        "upd.pipx_path_hint": "[i] Installed with pipx. If `auto_link` still runs the old version, run `pipx ensurepath`, open a new terminal, and check `which -a auto_link`.",
        "upd.pipx_fail": "[!] pipx failed to install the update (exit code {code}).",
        "upd.pip_fail_try_pipx": "[!] pip failed (exit code {code}); trying pipx instead...",
        "upd.launch_fail": "[!] Could not start the installer: {error}",
        # Markdown report
        "md.title": "# auto_link Audit Report",
        "md.summary": "## Summary",
        "md.metric_header": "| Metric | Count |",
        "md.files": "Files scanned",
        "md.total": "Total links",
        "md.working": "Working",
        "md.broken": "Broken",
        "md.warnings": "Warnings",
        "md.ignored": "Ignored",
        "md.issues": "## Issues",
        "md.issues_header": "| File | Tag | URL | Status | Reason |",
        "md.healthy": "All checked links are healthy.",
    },
    "es": {
        "lang.saved": "Idioma establecido: {name}. Puedes cambiarlo cuando quieras con: auto_link --set-lang",
        "lang.save_failed": "[!] No se pudo guardar la preferencia de idioma ({error}).",
        "survey.title": " ¿Te ha resultado útil auto_link?",
        "survey.yes_key": "s",
        "survey.yes": "Sí",
        "survey.no": "No",
        "survey.skip_key": "Enter",
        "survey.skip": "Saltar",
        "survey.prompt": "\nTu respuesta: ",
        "survey.thanks": "¡Gracias por usar auto_link!",
        "survey.star": "Si te ha gustado, considera darle una estrella en GitHub:",
        "survey.sorry": "Sentimos que no te haya resultado útil.",
        "survey.report": "Puedes informar de errores o sugerir mejoras en GitHub:",
        "survey.new_issue": "O abrir una incidencia nueva directamente:",
        "arg.usage": "uso: ",
        "arg.positionals": "argumentos posicionales",
        "arg.options": "opciones",
        "arg.error": "{prog}: error: {message}\n",
        "arg.invalid_int": "'{value}' no es un número entero válido",
        "arg.min1": "el valor debe ser >= 1",
        "arg.description": "Comprobador, auditor y limpiador de enlaces rotos en archivos HTML, rápido y multihilo.",
        "arg.examples": "Ejemplos:",
        "help.help": "Muestra esta ayuda y sale",
        "help.target": "Ruta a un archivo HTML o a una carpeta con archivos HTML",
        "help.recursive": "Busca archivos HTML también en las subcarpetas",
        "help.workers": "Número de hilos de comprobación simultáneos (por defecto: 10)",
        "help.timeout": "Tiempo máximo de espera HTTP en segundos (por defecto: 8)",
        "help.retries": "Número de reintentos ante errores temporales / HTTP 429 (por defecto: 2)",
        "help.output": "Ruta o carpeta de destino",
        "help.in_place": "Sobrescribe el archivo HTML original (crea una copia .bak)",
        "help.check_local": "Comprueba si existen en disco los archivos locales/relativos enlazados",
        "help.all_tags": "Comprueba también imágenes y recursos: <img> src/srcset, <link>, <script>, <iframe>, <source> src/srcset, <audio>, <video> src/poster, <track>, <embed>, <object data>",
        "help.ignore": "Omite las URL que coincidan con esta expresión regular (se puede repetir)",
        "help.exclude_domain": "Omite los enlaces a este dominio y sus subdominios (se puede repetir)",
        "help.unwrap": "No interactivo: desenvuelve los enlaces rotos (conserva el texto del enlace)",
        "help.decompose": "No interactivo: elimina por completo las etiquetas rotas",
        "help.check": "Modo auditoría no interactivo: comprueba sin modificar archivos (sale con 1 si hay enlaces rotos)",
        "help.report": "Exporta un informe a un archivo (formato según la extensión .json, .csv, .md)",
        "help.report_format": "Formato del informe explícito (ignora la extensión)",
        "help.only_broken": "Muestra solo los enlaces rotos y limitados (oculta los que funcionan)",
        "help.quiet": "Salida mínima (solo errores y resúmenes de archivos con enlaces rotos)",
        "help.no_survey": "Desactiva la encuesta de opinión al final de la ejecución",
        "help.update": "Busca actualizaciones en GitHub y actualiza auto_link",
        "help.lang": "Idioma de la interfaz para esta ejecución (en = inglés, es = español)",
        "help.set_lang": "Guarda el idioma predeterminado (pregunta si no se indica) y sale",
        "help.version": "Muestra la versión instalada y sale",
        "err.retries": "--retries debe ser >= 0",
        "err.report_format": "--report-format requiere --report <RUTA>",
        "err.ignore_regex": "Expresión regular de --ignore no válida '{pattern}': {error}",
        "main.output_is_file": "[!] Error: la ruta de salida '{output}' es un archivo existente, pero el objetivo es una carpeta.",
        "main.no_files": "[!] No se encontraron archivos HTML que procesar en '{target}'.",
        "main.found": "[+] Encontrados {count} archivo(s) HTML para procesar.",
        "main.report_ok": "[i] Informe exportado ({fmt}) en: {path}",
        "main.report_fail": "[!] No se pudo escribir el informe en '{path}': {error}",
        "main.finished": "[OK] ¡Todos los archivos procesados!",
        "main.interrupted": "[!] Cancelado por el usuario (Ctrl+C).",
        "main.out_of_memory": "[!] Memoria insuficiente. Prueba con menos archivos a la vez o baja --workers.",
        "main.internal_error": "[!] Error interno inesperado: {error}",
        "main.internal_hint": "    Es un fallo de auto_link. Vuelve a ejecutarlo con AUTO_LINK_DEBUG=1 para ver los detalles y repórtalo en: {url}",
        "proc.walk_error": "[!] No se pudo leer la carpeta: {error}",
        "proc.checking_all": "[+] Comprobando {count} enlace(s) único(s) en {files} archivo(s) con {workers} hilos en paralelo...",
        "proc.not_html": "[!] Error: el archivo '{path}' no tiene extensión HTML (.html, .htm).",
        "proc.not_found": "[!] Error: no se encontró la ruta '{path}'.",
        "proc.copied": "[i] Documento sin cambios copiado en: {path}",
        "proc.copy_error": "[!] Error al copiar el archivo sin cambios a la salida: {error}",
        "proc.analyzing": "Analizando: ",
        "proc.read_error": "[!] Error al leer '{path}': {error}",
        "proc.base_href": "<base href> del documento: ",
        "proc.total_links": "Enlaces a comprobar: {total} ({unique} únicos)",
        "proc.skipped_local": "Enlaces locales/relativos omitidos: {count} (usa --check-local para comprobarlos)",
        "proc.no_links": "[OK] No hay enlaces que comprobar en este documento.",
        "proc.checking": "[+] Comprobando {count} enlace(s) único(s) con {workers} hilos en paralelo...",
        "status.ok": "OK",
        "status.warning": "AVISO",
        "status.ignored": "IGNORADO",
        "status.broken": "ROTO",
        "proc.summary": "[+] Resumen de {name}:",
        "proc.sum_broken": "    - Enlaces rotos:      ",
        "proc.sum_warnings": "    - Avisos:             ",
        "proc.sum_ignored": "    - Enlaces ignorados:  ",
        "proc.sum_working": "    - Enlaces correctos:  ",
        "proc.quiet_broken": "[ROTO] {path}: {count} enlace(s) roto(s)",
        "proc.no_broken": "[OK] No hay enlaces rotos. No hace falta ningún cambio.",
        "proc.check_only": "[i] Modo solo comprobación: no se ha modificado ningún archivo.",
        "proc.non_interactive": "[i] Entrada no interactiva sin --unwrap/--decompose; no se harán cambios.",
        "proc.menu_title": "\nOpciones de limpieza:",
        "proc.menu_1": " 1. Desenvolver (quita la etiqueta del enlace y conserva el texto) [Recomendado]",
        "proc.menu_2": " 2. Eliminar (borra la etiqueta rota y todo su contenido)",
        "proc.menu_3": " 3. Sustituir las URL rotas una a una",
        "proc.menu_n": " n. No modificar el archivo [Por defecto]",
        "proc.menu_prompt": "\nElige una opción (1/2/3/n) [n]: ",
        "proc.interrupted": "\n[+] Interrumpido. No se ha modificado el archivo.",
        "proc.unwrapped": "[+] Limpiados/desenvueltos {count} enlace(s) roto(s).",
        "proc.removed": "[+] Eliminadas {count} etiqueta(s) rota(s).",
        "proc.occurrences": " ({count} apariciones)",
        "proc.broken_link": "\nEnlace roto: {url} ({reason}){note}",
        "proc.replace_prompt": "Nueva URL (Enter para desenvolver, 's' para saltar): ",
        "proc.replace_interrupted": "\n[+] Interrumpido. Los enlaces restantes no se han cambiado.",
        "proc.skipped": "-> Saltado.",
        "proc.replaced": "-> Sustituida(s) {count} aparición(es) por: {url}",
        "proc.unwrapped_n": "-> Desenvuelta(s) {count} aparición(es).",
        "proc.no_changes": "[+] No se ha modificado el archivo.",
        "proc.output_error": "[!] Error al preparar la ruta de salida: {error}",
        "proc.backup": "[i] Copia de seguridad creada en: {path}",
        "proc.backup_fail": "[!] No se pudo crear la copia de seguridad ({error}). Se cancela la sobrescritura.",
        "proc.saved": "[OK] Documento limpio guardado en: {path}",
        "proc.write_error": "[!] Error al escribir el archivo de salida: {error}",
        "reason.ignored_pattern": "Ignorado por patrón ({pattern})",
        "reason.excluded_domain": "Dominio excluido ({domain})",
        "reason.local_skipped": "Enlace local/relativo (omitido)",
        "reason.cached": "{reason} (en caché)",
        "reason.local_exists": "El archivo local existe",
        "reason.local_missing": "Archivo local no encontrado ({path})",
        "reason.request_failed": "La petición falló",
        "reason.rate_limited": "HTTP 429 Límite de peticiones (no modificado)",
        "reason.timeout": "Sin respuesta tras {seconds}s",
        "reason.redirects": "Demasiadas redirecciones",
        "reason.ssl": "Error de certificado SSL",
        "reason.connection": "Error de conexión / DNS",
        "reason.request_failed_exc": "La petición falló ({exc})",
        "reason.invalid_url": "URL no válida ({exc})",
        "reason.check_crashed": "No se pudo comprobar el enlace ({exc})",
        "upd.checking": "[+] Buscando actualizaciones en GitHub...",
        "upd.http_fail": "[!] No se pudieron buscar actualizaciones en GitHub (HTTP {code}).",
        "upd.no_version": "[!] No se pudo determinar la versión publicada en GitHub.",
        "upd.current": "Versión actual:  ",
        "upd.latest": "Última versión:  ",
        "upd.up_to_date": "[OK] ¡auto_link ya está actualizado!",
        "upd.updating": "[*] ¡Hay una versión nueva ({version})! Actualizando con pip...",
        "upd.success": "[OK] ¡auto_link actualizado a la versión {version}!",
        "upd.pip_fail": "[!] pip no pudo instalar la actualización (código de salida {code}).",
        "upd.manual": "[i] Puedes actualizar manualmente con:",
        "upd.network": "[!] Error de red al buscar actualizaciones: {error}",
        "upd.externally_managed": "[!] El Python del sistema lo gestiona el sistema operativo (PEP 668), así que pip no puede instalar en él, y pipx no está instalado.",
        "upd.install_pipx": "[i] Instala pipx y auto_link con:",
        "upd.using_pipx": "[i] El Python del sistema lo gestiona el sistema operativo (PEP 668): se instala con pipx en lugar de pip...",
        "upd.pipx_path_hint": "[i] Instalado con pipx. Si `auto_link` sigue ejecutando la versión antigua, ejecuta `pipx ensurepath`, abre una terminal nueva y revisa `which -a auto_link`.",
        "upd.pipx_fail": "[!] pipx no pudo instalar la actualización (código de salida {code}).",
        "upd.pip_fail_try_pipx": "[!] pip falló (código de salida {code}); se intenta con pipx...",
        "upd.launch_fail": "[!] No se pudo iniciar el instalador: {error}",
        "md.title": "# Informe de auditoría de auto_link",
        "md.summary": "## Resumen",
        "md.metric_header": "| Métrica | Total |",
        "md.files": "Archivos analizados",
        "md.total": "Enlaces totales",
        "md.working": "Correctos",
        "md.broken": "Rotos",
        "md.warnings": "Avisos",
        "md.ignored": "Ignorados",
        "md.issues": "## Problemas",
        "md.issues_header": "| Archivo | Etiqueta | URL | Estado | Motivo |",
        "md.healthy": "Todos los enlaces comprobados funcionan.",
    },
}

_active: Optional[str] = None


def normalize_language(value: Optional[str]) -> Optional[str]:
    """Map values like 'es_ES.UTF-8', 'Spanish_Spain', 'ES', 'english' to 'es'/'en'."""
    if not value:
        return None
    v = value.strip().lower().replace("-", "_")
    if v.startswith(("es", "spanish", "español", "espanol")):
        return "es"
    if v.startswith(("en", "english", "inglés", "ingles")):
        return "en"
    return None


def config_path() -> str:
    """Per-user config file: %APPDATA%\\auto_link on Windows, ~/.config/auto_link elsewhere."""
    base = os.environ.get(ENV_CONFIG_DIR)
    if not base:
        if os.name == "nt":
            root = os.environ.get("APPDATA") or os.path.expanduser("~")
        else:
            root = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        base = os.path.join(root, "auto_link")
    return os.path.join(base, CONFIG_FILENAME)


def load_saved_language() -> Optional[str]:
    try:
        with open(config_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return normalize_language(data.get("language")) if isinstance(data, dict) else None


def save_language(lang: str) -> None:
    """Persist the preferred language, keeping any other keys in the config file."""
    path = config_path()
    data: dict = {}
    try:
        with open(path, encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            data = loaded
    except (OSError, ValueError):
        pass
    data["language"] = lang
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def detect_system_language() -> str:
    """Guess the language from the OS (environment variables, locale, Windows UI language)."""
    for var in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        lang = normalize_language(os.environ.get(var))
        if lang:
            return lang
    if os.name == "nt":
        try:
            import ctypes

            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            return "es" if (lang_id & 0x3FF) == 0x0A else "en"  # LANG_SPANISH primary id
        except Exception:
            pass
    try:
        lang = normalize_language(locale.getlocale()[0])
        if lang:
            return lang
    except Exception:
        pass
    return DEFAULT_LANGUAGE


def is_interactive() -> bool:
    return bool(
        hasattr(sys.stdin, "isatty") and sys.stdin.isatty()
        and hasattr(sys.stdout, "isatty") and sys.stdout.isatty()
    )


def choose_language_interactively(default: Optional[str] = None) -> str:
    """Bilingual prompt asking the user to pick English or Spanish."""
    default = default or detect_system_language()
    default_num = "2" if default == "es" else "1"
    print("\n" + "-" * 60)
    print(" auto_link - Choose your language / Elige tu idioma")
    print("-" * 60)
    print(" 1. English")
    print(" 2. Español")
    while True:
        try:
            answer = input(f"\nOption / Opción [1/2] ({default_num}): ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return default
        if not answer:
            return default
        if answer in ("1",):
            return "en"
        if answer in ("2",):
            return "es"
        lang = normalize_language(answer)
        if lang:
            return lang
        print(" Please type 1 or 2 / Escribe 1 o 2")


def prompt_and_save_language(default: Optional[str] = None) -> str:
    """Ask for the language, save it, and make it active."""
    lang = choose_language_interactively(default)
    set_language(lang)
    try:
        save_language(lang)
        print(t("lang.saved", name=LANGUAGE_NAMES[lang]))
    except OSError as exc:
        print(t("lang.save_failed", error=exc))
    return lang


def resolve_language(cli_lang: Optional[str] = None, allow_prompt: bool = False) -> str:
    """Decide the active language following the documented resolution order."""
    lang = normalize_language(cli_lang) or normalize_language(os.environ.get(ENV_LANG))
    if not lang:
        lang = load_saved_language()
    if not lang:
        if allow_prompt and is_interactive():
            return prompt_and_save_language()
        lang = detect_system_language()
    set_language(lang)
    return lang


def set_language(lang: str) -> None:
    global _active
    _active = normalize_language(lang) or DEFAULT_LANGUAGE


def get_language() -> str:
    if _active is None:
        resolve_language()
    return _active or DEFAULT_LANGUAGE


def t(key: str, **kwargs: object) -> str:
    """Translate a message key into the active language."""
    lang = get_language()
    template = MESSAGES.get(lang, {}).get(key) or MESSAGES[DEFAULT_LANGUAGE].get(key, key)
    return template.format(**kwargs) if kwargs else template
