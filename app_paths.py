import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime

APP_DIR_NAME = "RiosToolsPOS"
LEGACY_DB_FILENAME = "provision.db"


def get_executable_dir() -> str:
    """Retorna el directorio donde reside el ejecutable (.exe) o script principal."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def get_data_dir() -> str:
    """
    Retorna la carpeta persistente de datos de usuario del sistema POS.
    - En Windows: %LOCALAPPDATA%\\RiosToolsPOS
    - Puede sobrescribirse mediante la variable de entorno RIOS_POS_DATA_DIR (útil para pruebas o despliegues custom).
    Crea automáticamente la estructura de subdirectorios segura si no existe.
    """
    override = os.environ.get("RIOS_POS_DATA_DIR", "").strip()
    if override:
        base_dir = os.path.abspath(override)
    else:
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app_data:
            base_dir = os.path.join(local_app_data, APP_DIR_NAME)
        else:
            base_dir = os.path.join(os.path.expanduser("~"), f".{APP_DIR_NAME}")

    for sub in ("", "config", os.path.join("backups", "auto"), "images", "logs"):
        target = os.path.join(base_dir, sub) if sub else base_dir
        os.makedirs(target, exist_ok=True)
    return base_dir


def get_database_path() -> str:
    return os.path.join(get_data_dir(), "provision.db")


def get_backups_dir(db_path: str = None) -> str:
    """
    Retorna el directorio de respaldos automáticos.
    Si db_path corresponde a la BD persistente estándar, usa <data_dir>/backups/auto.
    Si db_path es una ruta explícita (p. ej. pruebas aisladas), usa <dir_de_db>/backups/auto.
    """
    if db_path:
        std_db = os.path.abspath(get_database_path())
        cur_db = os.path.abspath(db_path)
        if cur_db != std_db:
            bdir = os.path.join(os.path.dirname(cur_db), "backups", "auto")
            os.makedirs(bdir, exist_ok=True)
            return bdir
    bdir = os.path.join(get_data_dir(), "backups", "auto")
    os.makedirs(bdir, exist_ok=True)
    return bdir


def get_logs_dir(db_path: str = None) -> str:
    if db_path:
        std_db = os.path.abspath(get_database_path())
        cur_db = os.path.abspath(db_path)
        if cur_db != std_db:
            ldir = os.path.join(os.path.dirname(cur_db), "logs")
            os.makedirs(ldir, exist_ok=True)
            return ldir
    ldir = os.path.join(get_data_dir(), "logs")
    os.makedirs(ldir, exist_ok=True)
    return ldir


def get_maintenance_log_path(db_path: str = None) -> str:
    return os.path.join(get_logs_dir(db_path), "db_maintenance_log.jsonl")


def get_print_log_path() -> str:
    return os.path.join(get_logs_dir(), "print_logs.txt")


def get_config_dir() -> str:
    cdir = os.path.join(get_data_dir(), "config")
    os.makedirs(cdir, exist_ok=True)
    return cdir


def get_preferences_path() -> str:
    return os.path.join(get_config_dir(), "app_preferences.json")


def get_printer_config_path() -> str:
    return os.path.join(get_config_dir(), "printer_config.json")


def get_images_dir() -> str:
    idir = os.path.join(get_data_dir(), "images")
    os.makedirs(idir, exist_ok=True)
    return idir


def get_lock_file_path() -> str:
    return os.path.join(get_data_dir(), "app.lock")


def append_maintenance_log(event: dict, db_path: str = None):
    """Registra una entrada estructurada JSON Lines en la bitácora persistente de mantenimiento de BD."""
    try:
        log_path = get_maintenance_log_path(db_path)
        entry = {"timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
        entry.update(event or {})
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"Advertencia: no se pudo escribir en bitácora de mantenimiento: {e}")


def read_maintenance_log(limit: int = 50, db_path: str = None) -> list:
    """Lee las entradas más recientes de la bitácora persistente de mantenimiento de BD."""
    log_path = get_maintenance_log_path(db_path)
    if not os.path.exists(log_path):
        return []
    entries = []
    try:
        with open(log_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except Exception:
                    continue
    except Exception:
        return []
    return list(reversed(entries[-limit:]))


def _is_valid_legacy_sqlite(path: str) -> bool:
    if not path or not os.path.isfile(path):
        return False
    try:
        if os.path.getsize(path) < 100:
            return False
        with open(path, "rb") as f:
            if f.read(16) != b"SQLite format 3\x00":
                return False
        conn = sqlite3.connect(path, timeout=10.0)
        try:
            cur = conn.cursor()
            cur.execute("PRAGMA integrity_check;")
            res = cur.fetchone()
            return bool(res and str(res[0]).lower() == "ok")
        finally:
            conn.close()
    except Exception:
        return False


def _copy_sqlite_online(src_path: str, dst_path: str):
    """Copia una base de datos SQLite usando la Online Backup API sobre un archivo temporal con promoción atómica."""
    tmp_path = f"{dst_path}.migrate_tmp"
    if os.path.exists(tmp_path):
        os.remove(tmp_path)
    src_conn = sqlite3.connect(src_path, timeout=30.0)
    dst_conn = sqlite3.connect(tmp_path, timeout=30.0)
    try:
        src_conn.backup(dst_conn, pages=100, sleep=0.01)
        dst_conn.commit()
    finally:
        dst_conn.close()
        src_conn.close()

    # Verificar integridad en el archivo temporal antes de promover
    chk_conn = sqlite3.connect(tmp_path, timeout=10.0)
    try:
        cur = chk_conn.cursor()
        cur.execute("PRAGMA integrity_check;")
        res = cur.fetchone()
        if not res or str(res[0]).lower() != "ok":
            raise RuntimeError(f"Fallo de integridad tras migración legacy: {res}")
    finally:
        chk_conn.close()

    os.replace(tmp_path, dst_path)


def migrate_legacy_data_if_needed(legacy_search_dirs=None) -> dict:
    """
    Migración transparente y NO destructiva desde versiones anteriores donde provision.db,
    printer_config.json, app_preferences.json y data/images residían junto al ejecutable.
    - Nunca sobrescribe datos ya existentes en el directorio persistente.
    - Conserva intactos los archivos originales en su carpeta anterior como copia histórica.
    """
    report = {"migrated_db": False, "migrated_files": [], "source_dir": None}
    target_db = get_database_path()
    target_prefs = get_preferences_path()
    target_printer = get_printer_config_path()
    target_images = get_images_dir()
    persistent_root = os.path.abspath(get_data_dir())

    if legacy_search_dirs is None:
        candidates = []
        for d in (get_executable_dir(), os.getcwd()):
            abs_d = os.path.abspath(d)
            if abs_d != persistent_root and abs_d not in candidates:
                candidates.append(abs_d)
    else:
        candidates = [os.path.abspath(d) for d in legacy_search_dirs if os.path.abspath(d) != persistent_root]

    # 1. Migrar provision.db si aún no existe en la ubicación persistente
    if not os.path.exists(target_db):
        for cand_dir in candidates:
            legacy_db = os.path.join(cand_dir, LEGACY_DB_FILENAME)
            if _is_valid_legacy_sqlite(legacy_db):
                try:
                    _copy_sqlite_online(legacy_db, target_db)
                    report["migrated_db"] = True
                    report["source_dir"] = cand_dir
                    report["migrated_files"].append("provision.db")
                    append_maintenance_log({
                        "action": "LEGACY_MIGRATION_DB",
                        "source": legacy_db,
                        "destination": target_db,
                        "status": "OK",
                        "message": "Base de datos legacy migrada de forma segura mediante Online Backup API."
                    })
                except Exception as e:
                    append_maintenance_log({
                        "action": "LEGACY_MIGRATION_DB",
                        "source": legacy_db,
                        "destination": target_db,
                        "status": "ERROR",
                        "message": str(e)
                    })
                break

    # 2. Migrar archivos de configuración JSON si aún no existen en config/
    for cand_dir in candidates:
        legacy_prefs = os.path.join(cand_dir, "app_preferences.json")
        if not os.path.exists(target_prefs) and os.path.isfile(legacy_prefs):
            try:
                shutil.copy2(legacy_prefs, target_prefs)
                report["migrated_files"].append("app_preferences.json")
            except Exception:
                pass

        legacy_printer = os.path.join(cand_dir, "printer_config.json")
        if not os.path.exists(target_printer) and os.path.isfile(legacy_printer):
            try:
                shutil.copy2(legacy_printer, target_printer)
                report["migrated_files"].append("printer_config.json")
            except Exception:
                pass

        # 3. Copiar imágenes legacy si existen y no están aún en persistent images/
        for img_sub in (os.path.join(cand_dir, "data", "images"), os.path.join(cand_dir, "images")):
            if os.path.isdir(img_sub):
                try:
                    for fname in os.listdir(img_sub):
                        src_img = os.path.join(img_sub, fname)
                        dst_img = os.path.join(target_images, fname)
                        if os.path.isfile(src_img) and not os.path.exists(dst_img):
                            shutil.copy2(src_img, dst_img)
                            report["migrated_files"].append(f"images/{fname}")
                except Exception:
                    pass

    return report
