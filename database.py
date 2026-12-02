import sqlite3
import os
import shutil
import contextlib
import hashlib
import secrets
import threading
import gc
from datetime import datetime
import app_paths

CURRENT_SCHEMA_VERSION = 14

class DatabaseManager:
    """
    Gestiona la conexión y operaciones de la base de datos SQLite para Pro-Vision POS.
    Incluye soporte para transacciones, cierre garantizado de conexiones, modo WAL real,
    durabilidad synchronous=FULL, respaldos consistentes vía SQLite Online Backup API,
    restauración atómica en 10 pasos con rollback automático y versionado de esquema.
    """
    SCHEMA_VERSION = CURRENT_SCHEMA_VERSION

    def __init__(self, db_path=None):
        self._maintenance_lock = threading.RLock()
        self._active_connections = set()
        self.last_migration_report = None

        if db_path is None:
            self.last_migration_report = app_paths.migrate_legacy_data_if_needed()
            self.db_path = app_paths.get_database_path()
        else:
            self.db_path = db_path
            parent_dir = os.path.dirname(os.path.abspath(self.db_path))
            if parent_dir:
                os.makedirs(parent_dir, exist_ok=True)

        self.init_db()

    @contextlib.contextmanager
    def get_connection(self):
        """Retorna una conexión transaccional con cierre garantizado, durabilidad y soporte para claves foráneas."""
        with self._maintenance_lock:
            conn = sqlite3.connect(self.db_path, timeout=30.0)
            self._active_connections.add(conn)
            try:
                conn.execute("PRAGMA foreign_keys = ON;")
                try:
                    conn.execute("PRAGMA busy_timeout = 30000;")
                    conn.execute("PRAGMA synchronous = FULL;")
                except sqlite3.Error:
                    pass
                yield conn
                conn.commit()
            except Exception:
                try:
                    conn.rollback()
                except sqlite3.Error:
                    pass
                raise
            finally:
                self._active_connections.discard(conn)
                try:
                    conn.close()
                except sqlite3.Error:
                    pass

    def _pre_init_schema_version_check(self):
        """
        Verifica compatibilidad de PRAGMA user_version antes de abrir/migrar la base de datos.
        - Si la BD pertenece a una versión FUTURA incompatible, aborta para evitar corrupción.
        - Si la BD existente tiene datos y es de una versión anterior, crea un respaldo automático pre-migración.
        """
        if not os.path.exists(self.db_path) or os.path.getsize(self.db_path) < 100:
            return 0
        existing_version = 0
        has_operational_data = False
        chk_conn = sqlite3.connect(self.db_path, timeout=15.0)
        try:
            cur = chk_conn.cursor()
            cur.execute("PRAGMA user_version;")
            row = cur.fetchone()
            existing_version = int(row[0] or 0) if row else 0

            if existing_version > self.SCHEMA_VERSION:
                raise RuntimeError(
                    f"La base de datos actual corresponde a una versión más reciente del software "
                    f"(esquema v{existing_version}, versión soportada v{self.SCHEMA_VERSION}). "
                    f"Actualice el ejecutable para abrirla de forma segura."
                )

            if existing_version < self.SCHEMA_VERSION:
                cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('products', 'sales')")
                existing_tables = {r[0] for r in cur.fetchall()}
                for tbl in existing_tables:
                    cur.execute(f"SELECT 1 FROM {tbl} LIMIT 1")
                    if cur.fetchone():
                        has_operational_data = True
                        break
        finally:
            chk_conn.close()

        if existing_version < self.SCHEMA_VERSION and has_operational_data:
            self.backup_db(reason=f"Pre-migración automática de esquema v{existing_version} -> v{self.SCHEMA_VERSION}")
        return existing_version

    def init_db(self):
        """Crea y migra las tablas necesarias de forma segura, activando WAL y registrando versión de esquema."""
        prev_version = self._pre_init_schema_version_check()
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                try:
                    cursor.execute("PRAGMA journal_mode = WAL;")
                    cursor.execute("PRAGMA wal_autocheckpoint = 1000;")
                except sqlite3.Error as wal_err:
                    print(f"Advertencia al activar WAL: {wal_err}")
                
                # Tabla de Productos
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS products (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        sku TEXT UNIQUE NOT NULL,
                        name TEXT NOT NULL,
                        description TEXT,
                        category TEXT,
                        image_path TEXT,
                        min_stock INTEGER DEFAULT 5,
                        current_stock INTEGER DEFAULT 0,
                        cost_price REAL NOT NULL,
                        selling_price REAL NOT NULL,
                        tax_percentage REAL DEFAULT 0,
                        marca TEXT DEFAULT '',
                        modelo TEXT DEFAULT '',
                        voltaje TEXT DEFAULT ''
                    )
                """)

                # Tabla de Proveedores
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS suppliers (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT UNIQUE NOT NULL
                    )
                """)

                # Tabla de Brand Prefixes
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS brand_prefixes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        brand TEXT UNIQUE NOT NULL,
                        prefix TEXT UNIQUE NOT NULL
                    )
                """)

                # Insertar proveedores por defecto si no existen
                cursor.execute("INSERT OR IGNORE INTO suppliers (name) VALUES ('Home Depot'), ('Lowe''s'), ('General')")

                try:
                    cursor.execute("ALTER TABLE sales ADD COLUMN caja_id INTEGER")
                except: pass
                try:
                    cursor.execute("ALTER TABLE sales ADD COLUMN status TEXT DEFAULT 'completada'")
                except: pass
                
                try: cursor.execute("ALTER TABLE products ADD COLUMN marca TEXT DEFAULT ''")
                except: pass
                try: cursor.execute("ALTER TABLE products ADD COLUMN modelo TEXT DEFAULT ''")
                except: pass
                try: cursor.execute("ALTER TABLE products ADD COLUMN voltaje TEXT DEFAULT ''")
                except: pass
                
                # Tabla de Clientes
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS customers (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        phone TEXT,
                        email TEXT,
                        address TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                
                try:
                    cursor.execute("ALTER TABLE sales ADD COLUMN customer_id INTEGER")
                except: pass
                try:
                    cursor.execute("ALTER TABLE sales ADD COLUMN discount_applied REAL DEFAULT 0")
                except: pass
                
                try:
                    cursor.execute("ALTER TABLE purchases ADD COLUMN combo_reference TEXT")
                except: pass
                try:
                    cursor.execute("ALTER TABLE purchases ADD COLUMN combo_name TEXT")
                except: pass
                try:
                    cursor.execute("ALTER TABLE purchases ADD COLUMN distribution_method TEXT")
                except: pass
                
                # Tabla de Compras
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS purchases (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        product_id INTEGER NOT NULL,
                        quantity INTEGER NOT NULL,
                        unit_cost REAL NOT NULL,
                        total_cost REAL NOT NULL,
                        supplier_id INTEGER NOT NULL,
                        payment_method TEXT NOT NULL, -- Cash/Credit
                        buyer_tag TEXT,               -- David/Stacey
                        date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        is_return BOOLEAN DEFAULT 0,
                        card_name TEXT,               -- Nombre de la tarjeta si es crédito
                        is_paid BOOLEAN DEFAULT 1,    -- 1=Pagado, 0=Deuda
                        due_date TIMESTAMP,           -- Fecha límite de pago
                        origin_state TEXT,            -- Estado de origen (USA)
                        tax_percentage REAL DEFAULT 0, -- Porcentaje de impuesto
                        purchase_type TEXT DEFAULT 'Física', -- Física, En Línea
                        delivery_date TIMESTAMP,
                        delivery_status TEXT DEFAULT 'Entregado',
                        shipping_cost REAL DEFAULT 0.0,
                        FOREIGN KEY (product_id) REFERENCES products(id),
                        FOREIGN KEY (supplier_id) REFERENCES suppliers(id)
                    )
                """)

                # Migración manual por si la tabla ya existe sin las columnas nuevas
                try:
                    cursor.execute("ALTER TABLE purchases ADD COLUMN card_name TEXT")
                except: pass
                try:
                    cursor.execute("ALTER TABLE purchases ADD COLUMN is_paid BOOLEAN DEFAULT 1")
                except: pass
                try:
                    cursor.execute("ALTER TABLE purchases ADD COLUMN due_date TIMESTAMP")
                except: pass
                try:
                    cursor.execute("ALTER TABLE purchases ADD COLUMN origin_state TEXT")
                except: pass
                try:
                    cursor.execute("ALTER TABLE purchases ADD COLUMN tax_percentage REAL DEFAULT 0")
                except: pass
                try:
                    cursor.execute("ALTER TABLE products ADD COLUMN tax_percentage REAL DEFAULT 0")
                except: pass
                try:
                    cursor.execute("ALTER TABLE purchases ADD COLUMN purchase_type TEXT DEFAULT 'Física'")
                except: pass
                try:
                    cursor.execute("ALTER TABLE purchases ADD COLUMN delivery_date TIMESTAMP")
                except: pass
                try:
                    cursor.execute("ALTER TABLE purchases ADD COLUMN delivery_status TEXT DEFAULT 'Entregado'")
                except: pass
                try:
                    cursor.execute("ALTER TABLE purchases ADD COLUMN shipping_cost REAL DEFAULT 0.0")
                except: pass

                # --- NUEVAS TABLAS FASE B ---
                # Tabla de Órdenes de Compra
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS purchase_orders (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        order_number TEXT UNIQUE,
                        date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        supplier_id INTEGER NOT NULL,
                        purchase_type TEXT DEFAULT 'Tienda', -- Tienda, Online, Marketplace
                        marketplace_name TEXT,
                        seller_name TEXT,
                        tracking_number TEXT,
                        shipping_provider TEXT,
                        status TEXT DEFAULT 'Borrador', -- Borrador, Ordenada, Confirmada, Enviada, En_Transito, Recibida, Validada, Cancelada
                        subtotal REAL DEFAULT 0,
                        tax REAL DEFAULT 0,
                        shipping REAL DEFAULT 0,
                        total REAL DEFAULT 0,
                        estimated_delivery_date TIMESTAMP,
                        actual_delivery_date TIMESTAMP,
                        notes TEXT,
                        payment_method TEXT DEFAULT 'Efectivo',
                        card_id INTEGER,
                        origin_state TEXT,
                        FOREIGN KEY (supplier_id) REFERENCES suppliers(id)
                    )
                """)

                # Tabla de Detalles de Orden de Compra
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS purchase_order_details (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        order_id INTEGER NOT NULL,
                        product_id INTEGER NOT NULL,
                        ordered_quantity INTEGER NOT NULL,
                        received_quantity INTEGER DEFAULT 0,
                        original_unit_cost REAL NOT NULL,
                        allocated_tax REAL DEFAULT 0,
                        allocated_shipping REAL DEFAULT 0,
                        actual_unit_cost REAL NOT NULL,
                        combo_reference TEXT,
                        combo_name TEXT,
                        FOREIGN KEY (order_id) REFERENCES purchase_orders(id),
                        FOREIGN KEY (product_id) REFERENCES products(id)
                    )
                """)

                # Tabla de Lotes/Entradas de Inventario
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS inventory_batches (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        product_id INTEGER NOT NULL,
                        order_detail_id INTEGER,
                        quantity INTEGER NOT NULL,
                        remaining_quantity INTEGER NOT NULL,
                        actual_unit_cost REAL NOT NULL,
                        received_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        condition TEXT DEFAULT 'Buenas Condiciones',
                        FOREIGN KEY (product_id) REFERENCES products(id),
                        FOREIGN KEY (order_detail_id) REFERENCES purchase_order_details(id)
                    )
                """)

                # Tabla de Bitácora / Kardex de Ajustes Manuales de Stock y Mermas
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS inventory_adjustments (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        product_id INTEGER NOT NULL,
                        previous_stock INTEGER NOT NULL,
                        new_stock INTEGER NOT NULL,
                        delta INTEGER NOT NULL,
                        reason TEXT NOT NULL,
                        notes TEXT,
                        unit_cost_ref REAL DEFAULT 0,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (product_id) REFERENCES products(id)
                    )
                """)
                # -----------------------------


                # Migraciones para users Ventas
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS sales (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        ticket_number TEXT UNIQUE NOT NULL,
                        total_amount REAL NOT NULL,
                        payment_method TEXT NOT NULL,
                        date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        notes TEXT,
                        caja_id INTEGER,
                        status TEXT DEFAULT 'completada',
                        FOREIGN KEY (caja_id) REFERENCES cajas(id)
                    )
                """)
                # Add caja_id to sales if it doesn't exist
                try:
                    cursor.execute("ALTER TABLE sales ADD COLUMN caja_id INTEGER")
                except: pass
                try:
                    cursor.execute("ALTER TABLE sales ADD COLUMN status TEXT DEFAULT 'completada'")
                except: pass
                
                # Tabla de Clientes
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS customers (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        phone TEXT,
                        email TEXT,
                        address TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                
                try:
                    cursor.execute("ALTER TABLE sales ADD COLUMN customer_id INTEGER")
                except: pass
                try:
                    cursor.execute("ALTER TABLE sales ADD COLUMN discount_applied REAL DEFAULT 0")
                except: pass
                try:
                    cursor.execute("ALTER TABLE sales ADD COLUMN status TEXT DEFAULT 'completada'")
                except: pass
                
                try:
                    cursor.execute("ALTER TABLE purchases ADD COLUMN combo_reference TEXT")
                except: pass
                try:
                    cursor.execute("ALTER TABLE purchases ADD COLUMN combo_name TEXT")
                except: pass
                try:
                    cursor.execute("ALTER TABLE purchases ADD COLUMN distribution_method TEXT")
                except: pass
                # Add total to sales if it doesn't exist (from the diff, it seems total_amount is used, but the diff also adds 'total')
                # Assuming 'total_amount' is the intended 'total' and no new 'total' column is needed if 'total_amount' exists.
                # If 'total' is meant to be a separate column, it should be added here.
                # For now, I'll assume total_amount covers it, and the diff's 'total REAL NOT NULL' was a mistake or redundancy.
                # If the user truly wants a separate 'total' column, they should clarify.
                # Given the diff's `total REAL NOT NULL` and `total_amount REAL NOT NULL`, I'll assume `total_amount` is the primary total.
                # The diff's `add_sale` uses `total` as a parameter, which maps to `total_amount` in the existing table.

                # Tabla de Sesiones de Caja
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS cajas (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        monto_inicial REAL NOT NULL,
                        fecha_apertura TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        fecha_cierre TIMESTAMP,
                        estado TEXT DEFAULT 'abierta',
                        diferencia REAL DEFAULT 0,
                        resumen_json TEXT
                    )
                """)

                # Tabla de Movimientos de Caja
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS movimientos_caja (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        caja_id INTEGER NOT NULL,
                        tipo TEXT NOT NULL, -- 'ingreso' o 'retiro'
                        monto REAL NOT NULL,
                        motivo TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (caja_id) REFERENCES cajas(id)
                    )
                """)

                # Tabla de Detalles de Venta
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS sale_details (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        sale_id INTEGER NOT NULL,
                        product_id INTEGER NOT NULL,
                        quantity INTEGER NOT NULL,
                        price_at_sale REAL NOT NULL,
                        unit_cost_at_sale REAL DEFAULT 0,
                        FOREIGN KEY (sale_id) REFERENCES sales(id),
                        FOREIGN KEY (product_id) REFERENCES products(id)
                    )
                """)
                try:
                    cursor.execute("ALTER TABLE sale_details ADD COLUMN unit_cost_at_sale REAL DEFAULT 0")
                except sqlite3.OperationalError:
                    pass

                # Tabla de Tarjetas de Crédito
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS credit_cards (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT UNIQUE NOT NULL,
                        cut_day INTEGER,
                        payment_day INTEGER,
                        bank TEXT,
                        last_digits TEXT,
                        credit_limit REAL DEFAULT 0,
                        is_active BOOLEAN DEFAULT 1
                    )
                """)
                
                try: cursor.execute("ALTER TABLE credit_cards ADD COLUMN cut_day INTEGER")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE credit_cards ADD COLUMN payment_day INTEGER")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE credit_cards ADD COLUMN bank TEXT")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE credit_cards ADD COLUMN last_digits TEXT")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE credit_cards ADD COLUMN credit_limit REAL DEFAULT 0")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE credit_cards ADD COLUMN is_active BOOLEAN DEFAULT 1")
                except sqlite3.OperationalError: pass
                
                try: cursor.execute("ALTER TABLE purchase_orders ADD COLUMN payment_method TEXT DEFAULT 'Efectivo'")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE purchase_orders ADD COLUMN card_id INTEGER")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE purchase_orders ADD COLUMN origin_state TEXT")
                except sqlite3.OperationalError: pass
                
                try: cursor.execute("ALTER TABLE accounts_payable ADD COLUMN card_id INTEGER")
                except sqlite3.OperationalError: pass

                # Insertar tarjetas por defecto si no existen
                cursor.execute("INSERT OR IGNORE INTO credit_cards (name) VALUES ('Visa - 1234'), ('MasterCard - 5678'), ('Amex - 9012')")

                # Tabla de Categorías
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS categories (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT UNIQUE NOT NULL
                    )
                """)

                # Insertar categorías por defecto si no existen
                cursor.execute("INSERT OR IGNORE INTO categories (name) VALUES ('Herramientas'), ('Accesorios'), ('Ferretería'), ('General')")
                
                # Tabla de Personal
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS personnel (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT UNIQUE NOT NULL
                    )
                """)

                # Insertar personal por defecto si no existe
                cursor.execute("INSERT OR IGNORE INTO personnel (name) VALUES ('David'), ('Stacey'), ('Dueño'), ('Encargado')")

                # Tabla de Gastos (Expenses)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS expenses (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        category TEXT NOT NULL,
                        description TEXT,
                        amount REAL NOT NULL,
                        tax_included BOOLEAN DEFAULT 0,
                        payment_method TEXT NOT NULL,
                        is_paid BOOLEAN DEFAULT 1
                    )
                """)

                # Tabla de Cuentas por Pagar (Accounts Payable)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS accounts_payable (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        provider_name TEXT NOT NULL,
                        description TEXT,
                        total_amount REAL NOT NULL,
                        amount_paid REAL DEFAULT 0,
                        due_date TIMESTAMP,
                        status TEXT DEFAULT 'Pendiente',
                        payment_method TEXT DEFAULT 'Efectivo',
                        card_id INTEGER,
                        shipping_cost REAL DEFAULT 0,
                        purchase_type TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                
                # Migrate existing databases
                try: cursor.execute("ALTER TABLE accounts_payable ADD COLUMN payment_method TEXT DEFAULT 'Efectivo'")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE accounts_payable ADD COLUMN card_name TEXT")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE accounts_payable ADD COLUMN shipping_cost REAL DEFAULT 0")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE accounts_payable ADD COLUMN purchase_type TEXT")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE accounts_payable ADD COLUMN payment_date TIMESTAMP")
                except sqlite3.OperationalError: pass

                # --- Migraciones No Destructivas MÓDULO D (Recepción Parcial y Reembolsos) ---
                try: cursor.execute("ALTER TABLE purchase_order_details ADD COLUMN rejected_quantity INTEGER DEFAULT 0")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE purchase_order_details ADD COLUMN item_status TEXT DEFAULT 'Pendiente'")
                except sqlite3.OperationalError: pass

                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS purchase_order_receptions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        order_id INTEGER NOT NULL,
                        detail_id INTEGER NOT NULL,
                        product_id INTEGER NOT NULL,
                        received_qty INTEGER DEFAULT 0,
                        rejected_qty INTEGER DEFAULT 0,
                        item_status TEXT,
                        batch_id INTEGER,
                        notes TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (order_id) REFERENCES purchase_orders(id),
                        FOREIGN KEY (detail_id) REFERENCES purchase_order_details(id),
                        FOREIGN KEY (product_id) REFERENCES products(id)
                    )
                """)

                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS purchase_refunds (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        order_id INTEGER NOT NULL,
                        detail_id INTEGER,
                        product_id INTEGER,
                        refund_amount REAL NOT NULL,
                        status TEXT DEFAULT 'Pendiente de reembolso',
                        refund_method TEXT,
                        bank_or_account TEXT,
                        reference TEXT,
                        notes TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        confirmed_at TIMESTAMP,
                        FOREIGN KEY (order_id) REFERENCES purchase_orders(id),
                        FOREIGN KEY (detail_id) REFERENCES purchase_order_details(id),
                        FOREIGN KEY (product_id) REFERENCES products(id)
                    )
                """)

                # --- Migraciones No Destructivas MÓDULO E (Historial de Gastos y Cuentas por Pagar) ---
                try: cursor.execute("ALTER TABLE expenses ADD COLUMN bank_name TEXT")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE expenses ADD COLUMN card_id INTEGER")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE expenses ADD COLUMN reference TEXT")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE expenses ADD COLUMN notes TEXT")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE expenses ADD COLUMN movement_type TEXT DEFAULT 'Gasto Operativo'")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE expenses ADD COLUMN status TEXT DEFAULT 'Pagado'")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE expenses ADD COLUMN order_id INTEGER")
                except sqlite3.OperationalError: pass

                try: cursor.execute("ALTER TABLE accounts_payable ADD COLUMN bank_name TEXT")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE accounts_payable ADD COLUMN reference TEXT")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE accounts_payable ADD COLUMN notes TEXT")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE accounts_payable ADD COLUMN movement_type TEXT DEFAULT 'Compra a Crédito'")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE accounts_payable ADD COLUMN order_id INTEGER")
                except sqlite3.OperationalError: pass

                # --- MÓDULO TAX MANAGEMENT (SALES TAX) ---
                try: cursor.execute("ALTER TABLE products ADD COLUMN is_taxable INTEGER DEFAULT 1")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE products ADD COLUMN tax_category TEXT DEFAULT 'Standard'")
                except sqlite3.OperationalError: pass

                try: cursor.execute("ALTER TABLE sales ADD COLUMN subtotal_amount REAL DEFAULT 0")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE sales ADD COLUMN tax_amount REAL DEFAULT 0")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE sales ADD COLUMN tax_mode TEXT DEFAULT 'NO_TAX'")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE sales ADD COLUMN tax_config_id INTEGER")
                except sqlite3.OperationalError: pass
                try: cursor.execute("ALTER TABLE sales ADD COLUMN branch_name TEXT DEFAULT 'Sucursal Principal'")
                except sqlite3.OperationalError: pass

                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS tax_configurations (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        branch_name TEXT DEFAULT 'Sucursal Principal',
                        country TEXT DEFAULT 'USA',
                        state TEXT NOT NULL,
                        county TEXT DEFAULT '',
                        city TEXT DEFAULT '',
                        zip_code TEXT DEFAULT '',
                        currency TEXT DEFAULT 'USD',
                        is_active INTEGER DEFAULT 1,
                        is_default INTEGER DEFAULT 0,
                        effective_from TEXT,
                        effective_until TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)

                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS tax_rates (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        configuration_id INTEGER NOT NULL,
                        tax_name TEXT NOT NULL,
                        tax_type TEXT NOT NULL,
                        rate REAL NOT NULL,
                        calculation_type TEXT DEFAULT 'Additive',
                        application_order INTEGER DEFAULT 1,
                        is_active INTEGER DEFAULT 1,
                        effective_from TEXT,
                        effective_until TEXT,
                        FOREIGN KEY (configuration_id) REFERENCES tax_configurations(id)
                    )
                """)

                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS sale_tax_details (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        sale_id INTEGER NOT NULL,
                        configuration_id INTEGER,
                        tax_rate_id INTEGER,
                        tax_name_snapshot TEXT NOT NULL,
                        tax_type_snapshot TEXT DEFAULT 'State Sales Tax',
                        jurisdiction_snapshot TEXT NOT NULL,
                        state_snapshot TEXT DEFAULT '',
                        county_snapshot TEXT DEFAULT '',
                        city_snapshot TEXT DEFAULT '',
                        rate_snapshot REAL NOT NULL,
                        calculation_type_snapshot TEXT DEFAULT 'Additive',
                        taxable_amount REAL NOT NULL,
                        tax_amount REAL NOT NULL,
                        is_reversed INTEGER DEFAULT 0,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (sale_id) REFERENCES sales(id)
                    )
                """)

                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS tax_exemptions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        sale_id INTEGER NOT NULL,
                        exemption_reason TEXT NOT NULL,
                        certificate_reference TEXT DEFAULT '',
                        authorized_by TEXT DEFAULT 'Administrador',
                        notes TEXT DEFAULT '',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (sale_id) REFERENCES sales(id)
                    )
                """)

                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS tax_remittances (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        configuration_id INTEGER,
                        branch_name TEXT DEFAULT 'Sucursal Principal',
                        jurisdiction TEXT DEFAULT '',
                        tax_type TEXT DEFAULT 'Todos',
                        amount REAL NOT NULL,
                        payment_method TEXT DEFAULT 'Transferencia',
                        reference TEXT DEFAULT '',
                        notes TEXT DEFAULT '',
                        remitted_by TEXT DEFAULT 'Administrador',
                        remittance_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (configuration_id) REFERENCES tax_configurations(id)
                    )
                """)

                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS tax_audit_log (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        action TEXT NOT NULL,
                        entity_type TEXT NOT NULL,
                        entity_id INTEGER,
                        user_name TEXT DEFAULT 'Administrador',
                        previous_data TEXT DEFAULT '',
                        new_data TEXT DEFAULT '',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)

                # Inicializar subtotal_amount en ventas históricas si está en 0
                cursor.execute("""
                    UPDATE sales
                    SET subtotal_amount = total_amount - IFNULL(tax_amount, 0)
                    WHERE (subtotal_amount IS NULL OR subtotal_amount = 0) AND total_amount > 0
                """)

                # Saneamiento no destructivo de estados en accounts_payable y purchase_order_details
                cursor.execute("""
                    UPDATE accounts_payable
                    SET status = 'Pagado',
                        payment_date = COALESCE(payment_date, CURRENT_TIMESTAMP)
                    WHERE amount_paid >= (total_amount - 0.005)
                      AND total_amount > 0
                      AND status NOT IN ('Pagado', 'Cancelado')
                """)
                cursor.execute("""
                    UPDATE accounts_payable
                    SET status = 'Pago parcial'
                    WHERE amount_paid > 0.005
                      AND amount_paid < (total_amount - 0.005)
                      AND status = 'Pendiente'
                """)
                cursor.execute("""
                    UPDATE purchase_order_details
                    SET item_status = CASE
                        WHEN received_quantity >= ordered_quantity AND ordered_quantity > 0 THEN 'Recibido completamente'
                        WHEN received_quantity > 0 AND received_quantity < ordered_quantity THEN 'Parcialmente recibido'
                        ELSE COALESCE(item_status, 'Pendiente')
                    END
                    WHERE item_status IS NULL OR item_status = 'Pendiente'
                """)

                # Tabla de Seguridad / Configuración del Sistema (PIN Administrativo Hasheado PBKDF2-HMAC-SHA256)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS system_security (
                        key TEXT PRIMARY KEY,
                        value_hash TEXT NOT NULL,
                        salt TEXT NOT NULL,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)

                # --- ESQUEMA v14: Tablas de Historial de Devoluciones de Clientes y Abonos Globales a Tarjetas ---
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS sale_returns (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        sale_id INTEGER NOT NULL,
                        ticket_number TEXT NOT NULL,
                        return_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        return_type TEXT NOT NULL DEFAULT 'Parcial',
                        customer_name TEXT DEFAULT 'Mostrador',
                        payment_method TEXT DEFAULT 'Efectivo',
                        returned_subtotal REAL NOT NULL DEFAULT 0.0,
                        reversed_discount REAL NOT NULL DEFAULT 0.0,
                        reversed_tax REAL NOT NULL DEFAULT 0.0,
                        refunded_total REAL NOT NULL DEFAULT 0.0,
                        reason TEXT DEFAULT '',
                        caja_id INTEGER,
                        FOREIGN KEY (sale_id) REFERENCES sales(id)
                    )
                """)

                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS sale_return_items (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        return_id INTEGER NOT NULL,
                        product_id INTEGER NOT NULL,
                        sku TEXT DEFAULT '',
                        product_name TEXT NOT NULL,
                        quantity INTEGER NOT NULL,
                        unit_price REAL NOT NULL DEFAULT 0.0,
                        line_total REAL NOT NULL DEFAULT 0.0,
                        FOREIGN KEY (return_id) REFERENCES sale_returns(id) ON DELETE CASCADE,
                        FOREIGN KEY (product_id) REFERENCES products(id)
                    )
                """)

                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS credit_card_payments (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        card_id INTEGER NOT NULL,
                        amount REAL NOT NULL,
                        payment_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        payment_method TEXT DEFAULT 'Transferencia',
                        reference TEXT DEFAULT '',
                        notes TEXT DEFAULT '',
                        deducted_from_caja_id INTEGER,
                        status TEXT DEFAULT 'Aplicado',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (card_id) REFERENCES credit_cards(id)
                    )
                """)

                # Backfill no destructivo de ventas históricas canceladas hacia sale_returns (sin alterar sales)
                cursor.execute("""
                    SELECT s.id, s.ticket_number, s.date, IFNULL(c.name, 'Mostrador'),
                           IFNULL(s.payment_method, 'Efectivo'),
                           IFNULL(s.subtotal_amount, s.total_amount - IFNULL(s.tax_amount, 0.0)),
                           IFNULL(s.discount_applied, 0.0),
                           IFNULL(s.tax_amount, 0.0),
                           IFNULL(s.total_amount, 0.0),
                           IFNULL(s.notes, ''), s.caja_id
                    FROM sales s
                    LEFT JOIN customers c ON s.customer_id = c.id
                    WHERE s.status = 'cancelada'
                      AND NOT EXISTS (
                          SELECT 1 FROM sale_returns sr
                          WHERE sr.sale_id = s.id AND sr.return_type = 'Total'
                      )
                """)
                legacy_cancelled = cursor.fetchall()
                for lc in legacy_cancelled:
                    (lc_sale_id, lc_tk, lc_date, lc_cust, lc_pm, lc_sub, lc_disc, lc_tax, lc_tot, lc_notes, lc_caja) = lc
                    cursor.execute("""
                        INSERT INTO sale_returns (
                            sale_id, ticket_number, return_date, return_type, customer_name,
                            payment_method, returned_subtotal, reversed_discount, reversed_tax,
                            refunded_total, reason, caja_id
                        ) VALUES (?, ?, ?, 'Total', ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        lc_sale_id, lc_tk, lc_date, lc_cust, lc_pm,
                        float(lc_sub or 0.0), float(lc_disc or 0.0), float(lc_tax or 0.0),
                        float(lc_tot or 0.0), lc_notes or "Anulación histórica", lc_caja
                    ))
                    new_ret_id = cursor.lastrowid
                    cursor.execute("""
                        SELECT sd.product_id, IFNULL(p.sku, ''), p.name, sd.quantity, sd.price_at_sale
                        FROM sale_details sd
                        JOIN products p ON sd.product_id = p.id
                        WHERE sd.sale_id = ? AND sd.quantity > 0
                    """, (lc_sale_id,))
                    for it_pid, it_sku, it_name, it_qty, it_price in cursor.fetchall():
                        q_int = int(it_qty or 0)
                        p_flt = float(it_price or 0.0)
                        cursor.execute("""
                            INSERT INTO sale_return_items (
                                return_id, product_id, sku, product_name, quantity, unit_price, line_total
                            ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        """, (new_ret_id, it_pid, it_sku, it_name, q_int, p_flt, round(q_int * p_flt, 3)))

                # Tabla formal de Control de Versiones y Migraciones de Esquema
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        version INTEGER PRIMARY KEY,
                        description TEXT NOT NULL,
                        applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                if prev_version < self.SCHEMA_VERSION:
                    cursor.execute(f"PRAGMA user_version = {int(self.SCHEMA_VERSION)};")
                    cursor.execute("""
                        INSERT OR IGNORE INTO schema_migrations (version, description)
                        VALUES (?, ?)
                    """, (
                        int(self.SCHEMA_VERSION),
                        f"Esquema v{self.SCHEMA_VERSION} (Reporte Histórico de Devoluciones + Abonos Globales a Tarjetas de Crédito)"
                    ))

                conn.commit()
                print("Base de datos inicializada correctamente.")
        except sqlite3.Error as e:
            print(f"Error al inicializar la base de datos: {e}")

    # --- SEGURIDAD ADMINISTRATIVA Y VALIDACIÓN DE ARCHIVOS SQLITE (AUD-SEC-01 y AUD-SEC-02) ---
    def has_admin_pin(self):
        """Retorna True si existe un PIN/contraseña de administrador configurado."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT 1 FROM system_security WHERE key = 'admin_pin' LIMIT 1")
                return cursor.fetchone() is not None
        except sqlite3.Error:
            return False

    def set_admin_pin(self, new_pin: str):
        """Establece o actualiza el PIN/contraseña de administrador usando PBKDF2-HMAC-SHA256 con salt aleatorio."""
        pin_clean = str(new_pin or "").strip()
        if len(pin_clean) < 4:
            return False, "El PIN o contraseña de administrador debe tener al menos 4 caracteres."
        salt = secrets.token_hex(16)
        dk = hashlib.pbkdf2_hmac("sha256", pin_clean.encode("utf-8"), salt.encode("utf-8"), 120000)
        pin_hash = dk.hex()
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO system_security (key, value_hash, salt, updated_at)
                    VALUES ('admin_pin', ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(key) DO UPDATE SET
                        value_hash = excluded.value_hash,
                        salt = excluded.salt,
                        updated_at = CURRENT_TIMESTAMP
                """, (pin_hash, salt))
                self._log_tax_audit(cursor, "SET_ADMIN_PIN", "system_security", 1, "", "PIN administrativo configurado/actualizado")
                conn.commit()
            return True, "PIN de Administrador guardado de forma segura (PBKDF2-SHA256)."
        except sqlite3.Error as e:
            return False, f"Error al guardar PIN administrativo: {e}"

    def verify_admin_pin(self, candidate_pin: str) -> bool:
        """Verifica en tiempo constante un PIN/contraseña contra el hash PBKDF2 almacenado."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT value_hash, salt FROM system_security WHERE key = 'admin_pin' LIMIT 1")
                row = cursor.fetchone()
                if not row:
                    return True
                stored_hash, salt = row
                cand = str(candidate_pin or "").strip().encode("utf-8")
                dk = hashlib.pbkdf2_hmac("sha256", cand, str(salt).encode("utf-8"), 120000).hex()
                return secrets.compare_digest(stored_hash, dk)
        except sqlite3.Error:
            return False

    @staticmethod
    def _compute_file_sha256(file_path: str) -> str:
        h = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    @staticmethod
    def _remove_wal_shm_files(base_db_path: str):
        """Elimina de forma segura archivos auxiliares -wal y -shm para evitar corrupción al sustituir la BD."""
        for suffix in ("-wal", "-shm"):
            aux_path = f"{base_db_path}{suffix}"
            if os.path.exists(aux_path):
                try:
                    os.remove(aux_path)
                except OSError as e:
                    raise RuntimeError(f"No se pudo limpiar archivo auxiliar '{os.path.basename(aux_path)}': {e}")

    def inspect_sqlite_backup_file(self, candidate_path: str):
        """
        Audita un archivo candidato de respaldo SQLite sin modificarlo:
        1. Verifica existencia, tamaño mínimo (>= 100 bytes) y cabecera mágica 'SQLite format 3\\x00'.
        2. Ejecuta PRAGMA integrity_check == 'ok'.
        3. Verifica que contenga las tablas esenciales del POS ('products', 'sales', 'cajas').
        4. Verifica compatibilidad de versión de esquema (PRAGMA user_version <= SCHEMA_VERSION).
        Retorna (True, mensaje, info_dict) o (False, mensaje_error, {}).
        """
        if not candidate_path or not os.path.isfile(candidate_path):
            return False, "El archivo seleccionado no existe o no es un archivo válido.", {}
        try:
            file_size = os.path.getsize(candidate_path)
            if file_size < 100:
                return False, f"El archivo está vacío o incompleto ({file_size} bytes). No es una base de datos válida.", {}
            with open(candidate_path, "rb") as f:
                header = f.read(16)
            if header != b"SQLite format 3\x00":
                return False, "El archivo seleccionado no tiene un formato SQLite3 válido.", {}

            chk_conn = sqlite3.connect(candidate_path, timeout=15.0)
            try:
                cur = chk_conn.cursor()
                cur.execute("PRAGMA integrity_check;")
                res = cur.fetchone()
                if not res or str(res[0]).lower() != "ok":
                    return False, f"El archivo de base de datos está corrupto (integrity_check: {res}).", {}

                cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
                tables = {r[0] for r in cur.fetchall()}
                required = {"products", "sales", "cajas"}
                missing = required - tables
                if missing:
                    return False, f"El archivo SQLite no pertenece a Pro-Vision ERP/POS (faltan tablas: {', '.join(sorted(missing))}).", {}

                cur.execute("PRAGMA user_version;")
                uv_row = cur.fetchone()
                cand_version = int(uv_row[0] or 0) if uv_row else 0
                if cand_version > self.SCHEMA_VERSION:
                    return (
                        False,
                        f"El respaldo pertenece a una versión más reciente del sistema "
                        f"(esquema v{cand_version} > soportado v{self.SCHEMA_VERSION}). Actualice el programa antes de restaurarlo.",
                        {}
                    )

                cur.execute("SELECT COUNT(*) FROM products")
                products_count = int(cur.fetchone()[0] or 0)
                cur.execute("SELECT COUNT(*) FROM sales")
                sales_count = int(cur.fetchone()[0] or 0)
            finally:
                chk_conn.close()

            info = {
                "file_path": os.path.abspath(candidate_path),
                "file_size": file_size,
                "sha256": self._compute_file_sha256(candidate_path),
                "schema_version": cand_version,
                "tables_count": len(tables),
                "products_count": products_count,
                "sales_count": sales_count,
            }
            return True, "Archivo SQLite verificado correctamente.", info
        except Exception as e:
            return False, f"Error al validar el archivo de base de datos: {e}", {}

    def validate_sqlite_backup_file(self, candidate_path: str):
        """
        AUD-SEC-02: Valida rigurosamente un archivo antes de importarlo sobre la base de datos.
        Retorna (True, 'OK') o (False, mensaje_error).
        """
        ok, msg, _ = self.inspect_sqlite_backup_file(candidate_path)
        return ok, msg

    def checkpoint_and_prepare_shutdown(self):
        """
        Consolida el archivo WAL hacia la base de datos principal (PRAGMA wal_checkpoint(TRUNCATE))
        y cierra conexiones activas antes de apagar la aplicación o realizar mantenimiento.
        """
        with self._maintenance_lock:
            for c in list(self._active_connections):
                try:
                    c.close()
                except Exception:
                    pass
            self._active_connections.clear()
            gc.collect()

            if not os.path.exists(self.db_path):
                return True, "Sin base de datos activa."
            conn = None
            try:
                conn = sqlite3.connect(self.db_path, timeout=30.0)
                conn.execute("PRAGMA busy_timeout = 30000;")
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                conn.commit()
                return True, "Checkpoint WAL completado correctamente."
            except sqlite3.Error as e:
                return False, f"Advertencia durante checkpoint WAL: {e}"
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
                gc.collect()

    def verify_database_health(self) -> dict:
        """Ejecuta diagnóstico completo de integridad, modo WAL, durabilidad y versión de esquema."""
        wal_path = f"{self.db_path}-wal"
        info = {
            "ok": False,
            "integrity_check": "error",
            "journal_mode": "unknown",
            "synchronous": "unknown",
            "foreign_keys": 0,
            "schema_version": 0,
            "file_size_bytes": os.path.getsize(self.db_path) if os.path.exists(self.db_path) else 0,
            "wal_size_bytes": os.path.getsize(wal_path) if os.path.exists(wal_path) else 0,
            "db_path": os.path.abspath(self.db_path),
            "backups_dir": app_paths.get_backups_dir(self.db_path),
        }
        try:
            with self.get_connection() as conn:
                cur = conn.cursor()
                cur.execute("PRAGMA integrity_check;")
                res = cur.fetchone()
                info["integrity_check"] = str(res[0]) if res else "error"
                cur.execute("PRAGMA journal_mode;")
                jm = cur.fetchone()
                info["journal_mode"] = str(jm[0]).lower() if jm else "unknown"
                cur.execute("PRAGMA synchronous;")
                sy = cur.fetchone()
                info["synchronous"] = str(sy[0]) if sy else "unknown"
                cur.execute("PRAGMA foreign_keys;")
                fk = cur.fetchone()
                info["foreign_keys"] = int(fk[0] or 0) if fk else 0
                cur.execute("PRAGMA user_version;")
                uv = cur.fetchone()
                info["schema_version"] = int(uv[0] or 0) if uv else 0
                info["ok"] = (info["integrity_check"].lower() == "ok")
        except Exception as e:
            info["integrity_check"] = f"Error: {e}"
        return info

    def create_consistent_backup(self, destination_path: str, action: str = "BACKUP_AUTO", reason: str = ""):
        """
        Genera una copia de seguridad 100% consistente y autocontenida usando SQLite Online Backup API
        (sqlite3.Connection.backup), verificando integridad sobre un archivo temporal antes de promoverlo
        atómicamente al destino final y registrándolo en la bitácora persistente.
        Retorna (True, destination_path, metadata_dict) o (False, error_msg, {}).
        """
        if not destination_path:
            return False, "Ruta de destino de respaldo inválida.", {}
        dest_abs = os.path.abspath(destination_path)
        src_abs = os.path.abspath(self.db_path)
        if dest_abs == src_abs:
            return False, "La ruta de respaldo no puede ser igual a la base de datos activa.", {}

        parent_dir = os.path.dirname(dest_abs)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)

        tmp_path = f"{dest_abs}.backup_tmp"
        with self._maintenance_lock:
            src_conn = None
            dst_conn = None
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
                self._remove_wal_shm_files(tmp_path)

                src_conn = sqlite3.connect(self.db_path, timeout=30.0)
                src_conn.execute("PRAGMA busy_timeout = 30000;")
                dst_conn = sqlite3.connect(tmp_path, timeout=30.0)
                src_conn.backup(dst_conn, pages=100, sleep=0.01)
                dst_conn.commit()
            except Exception as e:
                if os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        pass
                app_paths.append_maintenance_log({
                    "action": action,
                    "status": "ERROR",
                    "source": src_abs,
                    "destination": dest_abs,
                    "reason": reason,
                    "message": str(e),
                }, db_path=self.db_path)
                return False, f"Error durante respaldo consistente SQLite: {e}", {}
            finally:
                if dst_conn is not None:
                    try:
                        dst_conn.close()
                    except Exception:
                        pass
                if src_conn is not None:
                    try:
                        src_conn.close()
                    except Exception:
                        pass

            # Validar integridad del archivo temporal recién creado
            ok_val, val_msg, info = self.inspect_sqlite_backup_file(tmp_path)
            if not ok_val:
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
                app_paths.append_maintenance_log({
                    "action": action,
                    "status": "ERROR",
                    "source": src_abs,
                    "destination": dest_abs,
                    "reason": reason,
                    "message": f"Respaldo temporal falló verificación: {val_msg}",
                }, db_path=self.db_path)
                return False, f"El respaldo generado no superó la verificación de integridad: {val_msg}", {}

            # Asegurar que no existan -wal/-shm en el destino y promover atómicamente
            self._remove_wal_shm_files(tmp_path)
            os.replace(tmp_path, dest_abs)

            meta = {
                "destination": dest_abs,
                "file_size": info["file_size"],
                "sha256": info["sha256"],
                "schema_version": info["schema_version"],
                "products_count": info["products_count"],
                "sales_count": info["sales_count"],
            }
            app_paths.append_maintenance_log({
                "action": action,
                "status": "OK",
                "source": src_abs,
                "destination": dest_abs,
                "sha256": info["sha256"],
                "file_size": info["file_size"],
                "schema_version": info["schema_version"],
                "reason": reason,
                "message": "Respaldo consistente creado vía SQLite Online Backup API y verificado con PRAGMA integrity_check.",
            }, db_path=self.db_path)
            return True, dest_abs, meta

    def backup_db(self, reason: str = "Respaldo automático"):
        """Crea una copia de seguridad consistente (Online Backup API) en el directorio persistente de respaldos."""
        backups_dir = app_paths.get_backups_dir(self.db_path)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        backup_name = os.path.join(backups_dir, f"provision_backup_{timestamp}.db")
        ok, res, _ = self.create_consistent_backup(backup_name, action="BACKUP_AUTO", reason=reason)
        if ok:
            print(f"Backup consistente creado: {res}")
            return res
        print(f"Error al crear backup: {res}")
        return None

    def restore_database_safely(self, source_backup_path: str, reason: str = "Restauración manual", _inject_swap_error=False):
        """
        Ejecuta el protocolo seguro de restauración en 10 pasos:
          1-2. Verifica existencia, formato y cabecera del archivo de respaldo.
          3. Valida compatibilidad de esquema, tablas esenciales y PRAGMA user_version.
          4. Crea respaldo automático obligatorio de la BD actual vía Online Backup API.
          5. Adquiere lock exclusivo, cierra conexiones activas y ejecuta wal_checkpoint(TRUNCATE).
          6. Restaura el respaldo en un archivo temporal staging mediante Online Backup API.
          7. Ejecuta PRAGMA integrity_check y validaciones en el staging antes de tocar la BD activa.
          8. Respalda la BD activa en .prev_rollback, limpia -wal/-shm antiguos y promueve staging con os.replace().
          9. Ante cualquier error, ejecuta rollback automático conservando la BD original intacta.
          10. Reabre conexiones, ejecuta migraciones pendientes (si aplica) y verifica integridad final.
        Retorna (True, mensaje, detalles_dict) o (False, mensaje_error, detalles_dict).
        """
        details = {"source": source_backup_path, "pre_restore_backup": None, "rolled_back": False}

        # Paso 1, 2 y 3: Verificar archivo, formato, integridad y compatibilidad de esquema
        if not source_backup_path or not os.path.isfile(source_backup_path):
            return False, "El archivo de respaldo seleccionado no existe.", details
        if os.path.abspath(source_backup_path) == os.path.abspath(self.db_path):
            return False, "No puede restaurar la base de datos activa sobre sí misma.", details

        ok_src, msg_src, src_info = self.inspect_sqlite_backup_file(source_backup_path)
        if not ok_src:
            app_paths.append_maintenance_log({
                "action": "RESTORE",
                "status": "REJECTED",
                "source": os.path.abspath(source_backup_path),
                "reason": reason,
                "message": msg_src,
            }, db_path=self.db_path)
            return False, msg_src, details

        # Paso 4: Respaldo automático obligatorio de la BD actual antes de modificar nada
        pre_backup_path = self.backup_db(reason=f"Respaldo automático previo a restauración ({reason})")
        if not pre_backup_path or not os.path.isfile(pre_backup_path):
            err = "No se pudo crear la copia de seguridad previa de la base de datos actual. Restauración abortada por seguridad."
            app_paths.append_maintenance_log({
                "action": "RESTORE",
                "status": "ERROR",
                "source": os.path.abspath(source_backup_path),
                "reason": reason,
                "message": err,
            }, db_path=self.db_path)
            return False, err, details
        details["pre_restore_backup"] = pre_backup_path

        staging_path = f"{self.db_path}.restore_tmp"
        rollback_path = f"{self.db_path}.prev_rollback"

        with self._maintenance_lock:
            # Paso 5: Cerrar conexiones activas y consolidar WAL
            self.checkpoint_and_prepare_shutdown()

            # Paso 6: Restaurar el respaldo en un archivo temporal staging vía Online Backup API
            src_conn = None
            stg_conn = None
            try:
                if os.path.exists(staging_path):
                    os.remove(staging_path)
                self._remove_wal_shm_files(staging_path)

                src_conn = sqlite3.connect(source_backup_path, timeout=30.0)
                stg_conn = sqlite3.connect(staging_path, timeout=30.0)
                src_conn.backup(stg_conn, pages=100, sleep=0.01)
                stg_conn.commit()
            except Exception as e:
                if os.path.exists(staging_path):
                    try:
                        os.remove(staging_path)
                    except OSError:
                        pass
                err = f"Error al preparar archivo temporal de restauración: {e}"
                app_paths.append_maintenance_log({
                    "action": "RESTORE",
                    "status": "ERROR",
                    "source": os.path.abspath(source_backup_path),
                    "pre_restore_backup": pre_backup_path,
                    "reason": reason,
                    "message": err,
                }, db_path=self.db_path)
                return False, err, details
            finally:
                if stg_conn is not None:
                    try:
                        stg_conn.close()
                    except Exception:
                        pass
                if src_conn is not None:
                    try:
                        src_conn.close()
                    except Exception:
                        pass

            # Paso 7: Ejecutar verificaciones de integridad sobre el archivo staging
            ok_stg, msg_stg, stg_info = self.inspect_sqlite_backup_file(staging_path)
            if not ok_stg:
                try:
                    os.remove(staging_path)
                    self._remove_wal_shm_files(staging_path)
                except Exception:
                    pass
                err = f"La copia temporal de restauración no superó la verificación de integridad: {msg_stg}"
                app_paths.append_maintenance_log({
                    "action": "RESTORE",
                    "status": "ERROR",
                    "source": os.path.abspath(source_backup_path),
                    "pre_restore_backup": pre_backup_path,
                    "reason": reason,
                    "message": err,
                }, db_path=self.db_path)
                return False, err, details

            # Paso 8 y 9: Sustitución atómica con limpieza obligatoria de -wal/-shm y rollback automático ante fallos
            swapped = False
            try:
                if os.path.exists(rollback_path):
                    os.remove(rollback_path)
                self._remove_wal_shm_files(rollback_path)

                if os.path.exists(self.db_path):
                    os.replace(self.db_path, rollback_path)

                # Limpiar archivos auxiliares antiguos (-wal y -shm) para evitar corrupción al abrir la nueva BD
                self._remove_wal_shm_files(self.db_path)
                self._remove_wal_shm_files(staging_path)

                if _inject_swap_error:
                    raise RuntimeError("Fallo simulado durante el intercambio atómico de base de datos.")

                os.replace(staging_path, self.db_path)
                swapped = True

                # Paso 10: Reiniciar conexiones, aplicar migraciones compatibles si era versión anterior y verificar salud
                self.init_db()
                health = self.verify_database_health()
                if not health.get("ok"):
                    raise RuntimeError(f"Verificación post-restauración fallida: {health.get('integrity_check')}")

                # Éxito confirmado: limpiar archivo temporal .prev_rollback (el respaldo formal permanece en backups/auto/)
                if os.path.exists(rollback_path):
                    try:
                        os.remove(rollback_path)
                    except OSError:
                        pass

                details.update({
                    "sha256": stg_info["sha256"],
                    "source_schema_version": src_info["schema_version"],
                    "active_schema_version": health["schema_version"],
                    "journal_mode": health["journal_mode"],
                    "products_count": stg_info["products_count"],
                    "sales_count": stg_info["sales_count"],
                })
                app_paths.append_maintenance_log({
                    "action": "RESTORE",
                    "status": "OK",
                    "source": os.path.abspath(source_backup_path),
                    "destination": os.path.abspath(self.db_path),
                    "pre_restore_backup": pre_backup_path,
                    "sha256": stg_info["sha256"],
                    "source_schema_version": src_info["schema_version"],
                    "active_schema_version": health["schema_version"],
                    "reason": reason,
                    "message": "Base de datos restaurada y verificada correctamente mediante protocolo seguro de 10 pasos.",
                }, db_path=self.db_path)
                return True, "Base de datos restaurada, migrada y verificada correctamente.", details

            except Exception as e:
                # Paso 9: Rollback automático conservando la base de datos original intacta
                details["rolled_back"] = True
                try:
                    self.checkpoint_and_prepare_shutdown()
                    self._remove_wal_shm_files(self.db_path)
                    if os.path.exists(rollback_path):
                        os.replace(rollback_path, self.db_path)
                    elif os.path.isfile(pre_backup_path):
                        shutil.copy2(pre_backup_path, self.db_path)
                    self._remove_wal_shm_files(self.db_path)
                    self.init_db()
                except Exception as rb_err:
                    print(f"Error crítico durante rollback: {rb_err}")
                finally:
                    if os.path.exists(staging_path):
                        try:
                            os.remove(staging_path)
                        except OSError:
                            pass
                    try:
                        self._remove_wal_shm_files(staging_path)
                    except Exception:
                        pass

                err_msg = f"La restauración falló ({e}). Se ejecutó rollback automático y tu base de datos original permanece intacta."
                app_paths.append_maintenance_log({
                    "action": "RESTORE_ROLLBACK",
                    "status": "ERROR",
                    "source": os.path.abspath(source_backup_path),
                    "pre_restore_backup": pre_backup_path,
                    "swapped_before_error": swapped,
                    "reason": reason,
                    "message": err_msg,
                }, db_path=self.db_path)
                return False, err_msg, details

    def get_maintenance_log(self, limit: int = 30) -> list:
        """Retorna las entradas más recientes de la bitácora persistente de respaldos y restauraciones."""
        return app_paths.read_maintenance_log(limit=limit, db_path=self.db_path)

    def factory_reset(self):
        """Elimina todos los datos operativos pero conserva la configuración base, creando antes un respaldo automático."""
        backup_path = self.backup_db(reason="Respaldo automático previo a Reinicio de Fábrica")
        if not backup_path:
            return False, "No se pudo crear el respaldo de seguridad previo al reinicio de fábrica."
        tables_to_clear = [
            'sale_tax_details', 'tax_exemptions', 'tax_remittances', 'tax_audit_log',
            'tax_rates', 'tax_configurations',
            'sale_return_items', 'sale_returns',
            'sale_details', 'sales', 'purchase_order_receptions', 'purchase_refunds',
            'inventory_adjustments', 'inventory_batches', 'purchase_order_details',
            'purchase_orders', 'purchases', 'products', 'movimientos_caja',
            'cajas', 'expenses', 'credit_card_payments', 'accounts_payable', 'customers'
        ]
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA foreign_keys = OFF;")
                for table in tables_to_clear:
                    try:
                        cursor.execute(f"DELETE FROM {table}")
                        cursor.execute("DELETE FROM sqlite_sequence WHERE name=?", (table,))
                    except sqlite3.OperationalError:
                        pass # Ignore if table doesn't exist
                conn.commit()
                cursor.execute("PRAGMA foreign_keys = ON;")
            app_paths.append_maintenance_log({
                "action": "FACTORY_RESET",
                "status": "OK",
                "pre_reset_backup": backup_path,
                "message": "Base de datos reiniciada a valores de fábrica con respaldo previo verificado.",
            }, db_path=self.db_path)
            return True, None
        except sqlite3.Error as e:
            return False, str(e)

    def get_sales_data(self, days=30):
        """Obtiene ventas diarias netas (excluyendo Sales Tax recaudado) en el rango de días especificado."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT date(sales.date) as day, SUM(total_amount - IFNULL(tax_amount, 0)) 
                    FROM sales 
                    WHERE sales.date >= date('now', ?) AND (sales.status IS NULL OR sales.status != 'cancelada')
                    GROUP BY day 
                    ORDER BY day
                """, (f'-{days} days',))
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener datos de ventas: {e}")
            return []

    def get_inventory_investment_report(self):
        """
        Obtiene el reporte completo de inversión de inventario vinculando todos los productos
        con sus lotes FIFO activos (inventory_batches), órdenes de compra y compras históricas.
        Identifica explícitamente los productos sin costo registrado (has_cost=False) sin inventar valores.
        """
        report = []
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT 
                        p.id,
                        p.sku,
                        p.name,
                        p.current_stock,
                        p.cost_price,
                        p.selling_price,
                        p.tax_percentage,
                        IFNULL((
                            SELECT SUM(b.remaining_quantity)
                            FROM inventory_batches b
                            WHERE b.product_id = p.id AND b.remaining_quantity > 0
                        ), 0) as batch_qty,
                        IFNULL((
                            SELECT SUM(b.remaining_quantity * b.actual_unit_cost)
                            FROM inventory_batches b
                            WHERE b.product_id = p.id AND b.remaining_quantity > 0 AND b.actual_unit_cost > 0
                        ), 0.0) as batch_val,
                        (
                            SELECT MAX(c) FROM (
                                SELECT actual_unit_cost as c FROM inventory_batches WHERE product_id = p.id AND actual_unit_cost > 0
                                UNION
                                SELECT actual_unit_cost as c FROM purchase_order_details WHERE product_id = p.id AND actual_unit_cost > 0
                                UNION
                                SELECT (total_cost * 1.0 / quantity) as c FROM purchases WHERE product_id = p.id AND quantity > 0 AND total_cost > 0
                            )
                        ) as hist_cost
                    FROM products p
                    ORDER BY p.name ASC
                """)
                rows = cursor.fetchall()
                for row in rows:
                    p_id, sku, name, stock, cost_price, selling_price, tax_pct, batch_qty, batch_val, hist_cost = row
                    stock = int(stock or 0)
                    cost_price = float(cost_price or 0.0)
                    selling_price = float(selling_price or 0.0)
                    tax_pct = float(tax_pct or 0.0)
                    batch_qty = int(batch_qty or 0)
                    batch_val = float(batch_val or 0.0)
                    hist_cost = float(hist_cost) if hist_cost is not None else 0.0

                    fallback_cost = cost_price if cost_price > 0 else hist_cost
                    has_cost = (batch_val > 0) or (fallback_cost > 0)

                    if not has_cost:
                        effective_unit_cost = None
                        total_investment = None
                        cost_source = "⚠️ Sin costo registrado"
                    else:
                        if stock <= 0:
                            effective_unit_cost = fallback_cost if fallback_cost > 0 else (batch_val / batch_qty if batch_qty > 0 else 0.0)
                            total_investment = 0.0
                            cost_source = "Catálogo / Histórico (Sin existencias)"
                        elif batch_qty > 0 and batch_val > 0:
                            if stock == batch_qty:
                                total_investment = batch_val
                                effective_unit_cost = batch_val / stock
                                cost_source = "Lotes FIFO Activos"
                            elif stock < batch_qty:
                                effective_unit_cost = batch_val / batch_qty
                                total_investment = stock * effective_unit_cost
                                cost_source = "Lotes FIFO Activos"
                            else:
                                extra_qty = stock - batch_qty
                                unit_for_extra = fallback_cost if fallback_cost > 0 else (batch_val / batch_qty)
                                total_investment = batch_val + (extra_qty * unit_for_extra)
                                effective_unit_cost = total_investment / stock
                                cost_source = "Lotes FIFO + Catálogo"
                        else:
                            effective_unit_cost = fallback_cost
                            total_investment = stock * fallback_cost
                            cost_source = "Costo Base / Compra Histórica"

                    report.append({
                        'product_id': p_id,
                        'sku': sku or f"ID-{p_id}",
                        'name': name,
                        'current_stock': stock,
                        'cost_price': cost_price,
                        'effective_unit_cost': effective_unit_cost,
                        'selling_price': selling_price,
                        'tax_percentage': tax_pct,
                        'batch_qty': batch_qty,
                        'total_investment': total_investment,
                        'has_cost': has_cost,
                        'cost_source': cost_source
                    })
            return report
        except sqlite3.Error as e:
            print(f"Error al generar reporte de inversión de inventario: {e}")
            return []

    def get_investment_data(self):
        """Calcula el valor total de inversión actual del inventario sincronizado con el reporte detallado."""
        try:
            report = self.get_inventory_investment_report()
            total = sum(
                item['total_investment']
                for item in report
                if item['has_cost'] and item['total_investment'] is not None and item['current_stock'] > 0
            )
            return round(total, 2)
        except Exception as e:
            print(f"Error al obtener inversión: {e}")
            return 0.0

    def _get_card_net_pending_totals(self, cursor):
        """
        Calcula de forma unificada el saldo pendiente real por tarjeta y el total de deuda
        en accounts_payable, descontando los abonos globales registrados en credit_card_payments
        con tope en 0 por tarjeta para evitar saldos negativos.
        """
        # 1. Cuentas por pagar SIN tarjeta asignada (proveedores directos / efectivo / crédito simple)
        cursor.execute("""
            SELECT IFNULL(SUM(total_amount - amount_paid), 0.0)
            FROM accounts_payable
            WHERE card_id IS NULL
              AND status IN ('Pendiente', 'Pago parcial')
              AND (total_amount - amount_paid) > 0.005
        """)
        non_card_debt = float(cursor.fetchone()[0] or 0.0)

        # 2. Cuentas por pagar CON tarjeta asignada (agrupadas por card_id, excluyendo Cancelado)
        cursor.execute("""
            SELECT
                a.card_id,
                COALESCE(c.name, a.card_name, a.payment_method, 'Tarjeta') as card_label,
                IFNULL(SUM(a.total_amount), 0.0) as total_charges,
                IFNULL(SUM(a.amount_paid), 0.0) as indiv_paid
            FROM accounts_payable a
            LEFT JOIN credit_cards c ON a.card_id = c.id
            WHERE a.card_id IS NOT NULL
              AND IFNULL(a.status, 'Pendiente') != 'Cancelado'
            GROUP BY a.card_id
        """)
        card_rows = cursor.fetchall()

        cursor.execute("""
            SELECT card_id, IFNULL(SUM(amount), 0.0)
            FROM credit_card_payments
            WHERE IFNULL(status, 'Aplicado') != 'Cancelado'
            GROUP BY card_id
        """)
        global_pay_map = {int(r[0]): float(r[1] or 0.0) for r in cursor.fetchall()}

        card_debt_total = 0.0
        by_card = []
        for cid, label, charges, indiv_paid in card_rows:
            g_paid = global_pay_map.get(int(cid), 0.0)
            pending = max(0.0, round(float(charges or 0.0) - float(indiv_paid or 0.0) - g_paid, 2))
            if pending > 0.005:
                card_debt_total += pending
                by_card.append((label, pending))

        return round(non_card_debt + card_debt_total, 2), by_card

    def get_investment_owed_data(self):
        """Devuelve cuánto del dinero invertido se debe (Cuentas por pagar pendientes netas de abonos globales a tarjetas)."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                ap_debt, _ = self._get_card_net_pending_totals(cursor)
                return round(ap_debt, 2)
        except sqlite3.Error as e:
            print(f"Error al calcular deuda de inversión: {e}")
            return 0.0

    def get_debts_total(self):
        """Obtiene la deuda total neta de compras no pagadas descontando abonos globales a tarjetas."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT IFNULL(SUM(total_cost), 0) FROM purchases WHERE is_paid = 0")
                legacy_unpaid = float(cursor.fetchone()[0] or 0.0)
                ap_debt, _ = self._get_card_net_pending_totals(cursor)
                return round(legacy_unpaid + ap_debt, 2)
        except sqlite3.Error as e:
            print(f"Error al obtener deuda total: {e}")
            return 0.0

    def get_debts_by_card(self):
        """Obtiene el desglose de deudas resumido por tarjeta de crédito (neto de abonos globales)."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                debt_map = {}

                cursor.execute("""
                    SELECT IFNULL(card_name, payment_method) as card, IFNULL(SUM(total_cost), 0) as debt
                    FROM purchases
                    WHERE (payment_method = 'Credit' OR payment_method LIKE 'Tarjeta%') AND is_paid = 0
                    GROUP BY card
                """)
                for card_lbl, d_val in cursor.fetchall():
                    if float(d_val or 0.0) > 0.005:
                        debt_map[card_lbl] = debt_map.get(card_lbl, 0.0) + float(d_val)

                # Cuentas por pagar sin card_id pero que no sean Efectivo
                cursor.execute("""
                    SELECT COALESCE(card_name, payment_method) as card, IFNULL(SUM(total_amount - amount_paid), 0) as debt
                    FROM accounts_payable
                    WHERE card_id IS NULL
                      AND payment_method != 'Efectivo'
                      AND status IN ('Pendiente', 'Pago parcial')
                      AND (total_amount - amount_paid) > 0.005
                    GROUP BY card
                """)
                for card_lbl, d_val in cursor.fetchall():
                    if float(d_val or 0.0) > 0.005:
                        debt_map[card_lbl] = debt_map.get(card_lbl, 0.0) + float(d_val)

                # Cuentas con card_id ya descontando credit_card_payments
                _, by_card = self._get_card_net_pending_totals(cursor)
                for card_lbl, d_val in by_card:
                    debt_map[card_lbl] = debt_map.get(card_lbl, 0.0) + float(d_val)

                return [(k, round(v, 2)) for k, v in debt_map.items() if v > 0.005]
        except sqlite3.Error as e:
            print(f"Error al obtener deudas por tarjeta: {e}")
            return []

    def get_top_sold_products(self, limit=5):
        """Obtiene los productos más vendidos históricamente."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT p.name, SUM(sd.quantity) as total_qty
                    FROM sale_details sd
                    JOIN products p ON sd.product_id = p.id
                    GROUP BY p.id
                    ORDER BY total_qty DESC
                    LIMIT ?
                """, (limit,))
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener top productos: {e}")
            return []

    def get_top_sold_product_week(self):
        """Obtiene el producto más vendido en los últimos 7 días."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT p.name, SUM(sd.quantity) as total_qty
                    FROM sale_details sd
                    JOIN sales s ON sd.sale_id = s.id
                    JOIN products p ON sd.product_id = p.id
                    WHERE s.date >= date('now', '-7 days') AND (s.status IS NULL OR s.status != 'cancelada')
                    GROUP BY p.id
                    ORDER BY total_qty DESC
                    LIMIT 1
                """)
                return cursor.fetchone()
        except sqlite3.Error as e:
            print(f"Error al obtener top semanal: {e}")
            return None

    def get_financial_health_data(self):
        """Inversión (Compras netas activas) vs Ventas vs Ganancia (AUD-FIN-04)."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                # Total Compras Netas (excluyendo órdenes canceladas/rechazadas y restando reembolsos confirmados)
                cursor.execute("""
                    SELECT MAX(0.0, (
                        IFNULL((SELECT SUM(total_cost) FROM purchases WHERE IFNULL(is_return, 0) = 0), 0) + 
                        IFNULL((
                            SELECT SUM(total) FROM purchase_orders
                            WHERE IFNULL(status, '') NOT IN ('Cancelada', 'Cancelado', 'Rechazada / Devuelta')
                        ), 0) -
                        IFNULL((
                            SELECT SUM(r.refund_amount)
                            FROM purchase_refunds r
                            JOIN purchase_orders po ON r.order_id = po.id
                            WHERE r.status IN ('Reembolsado', 'Aplicado a deuda')
                              AND IFNULL(po.status, '') NOT IN ('Cancelada', 'Cancelado', 'Rechazada / Devuelta')
                        ), 0)
                    ))
                """)
                purchases = cursor.fetchone()[0] or 0.0
                # Total Ventas Netas (sin contabilizar Sales Tax como ingreso propio)
                cursor.execute("SELECT SUM(total_amount - IFNULL(tax_amount, 0)) FROM sales WHERE (status IS NULL OR status != 'cancelada')")
                sales = cursor.fetchone()[0] or 0.0
                return purchases, sales
        except sqlite3.Error as e:
            print(f"Error al obtener salud financiera: {e}")
            return 0.0, 0.0

    def get_profit_data(self, period="month"):
        """Calcula ganancia estimada (Venta - Costo c/Imp - Descuentos) en un periodo."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                if period == "today":
                    date_filter = "date(s.date) = date('now', 'localtime')"
                elif period == "week":
                    date_filter = "s.date >= date('now', '-7 days', 'localtime')"
                else:
                    date_filter = "s.date >= date('now', '-30 days', 'localtime')"
                    
                query_margin = f"""
                    SELECT SUM(
                        (sd.price_at_sale - sd.unit_cost_at_sale) * sd.quantity
                    )
                    FROM sale_details sd
                    JOIN products p ON sd.product_id = p.id
                    JOIN sales s ON sd.sale_id = s.id
                    WHERE {date_filter} AND (s.status IS NULL OR s.status != 'cancelada')
                """
                cursor.execute(query_margin)
                margin = cursor.fetchone()[0] or 0.0

                query_discount = f"""
                    SELECT SUM(IFNULL(s.discount_applied, 0))
                    FROM sales s
                    WHERE {date_filter} AND (s.status IS NULL OR s.status != 'cancelada')
                """
                cursor.execute(query_discount)
                discount = cursor.fetchone()[0] or 0.0

                return max(0.0, margin - discount)
        except sqlite3.Error as e:
            print(f"Error al calcular ganancia: {e}")
            return 0.0

    def get_monthly_profits(self, months=6):
        """Obtiene historial de ganancias por mes considerando costos reales y descuentos."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT 
                        m.month,
                        MAX(0.0, IFNULL(m.gross_margin, 0.0) - IFNULL(d.total_discount, 0.0)) as profit
                    FROM (
                        SELECT strftime('%Y-%m', s.date) as month,
                               SUM((sd.price_at_sale - COALESCE(sd.unit_cost_at_sale, p.cost_price)) * sd.quantity) as gross_margin
                        FROM sale_details sd
                        JOIN products p ON sd.product_id = p.id
                        JOIN sales s ON sd.sale_id = s.id
                        WHERE s.date >= date('now', ?) AND (s.status IS NULL OR s.status != 'cancelada')
                        GROUP BY month
                    ) m
                    LEFT JOIN (
                        SELECT strftime('%Y-%m', date) as month,
                               SUM(IFNULL(discount_applied, 0)) as total_discount
                        FROM sales
                        WHERE date >= date('now', ?) AND (status IS NULL OR status != 'cancelada')
                        GROUP BY month
                    ) d ON m.month = d.month
                    ORDER BY m.month ASC
                """, (f'-{months} months', f'-{months} months'))
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener ganancias mensuales: {e}")
            return []

    def get_detailed_debts(self):
        """Obtiene el listado detallado de todas las deudas (pagadas y pendientes) combinando cuentas por pagar y compras a crédito."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT 
                        'ap_' || a.id as unique_id,
                        a.created_at as debt_date,
                        COALESCE(a.description, a.provider_name) as concept,
                        a.total_amount as amount,
                        COALESCE(c.name, a.card_name, a.payment_method) as card_or_method,
                        CASE WHEN a.status = 'Pagado' THEN 1 ELSE 0 END as is_paid,
                        a.due_date as due_date,
                        'ap' as source_type,
                        a.id as raw_id
                    FROM accounts_payable a
                    LEFT JOIN credit_cards c ON a.card_id = c.id
                    
                    UNION ALL
                    
                    SELECT 
                        'p_' || p.id as unique_id,
                        p.date as debt_date,
                        pr.name as concept,
                        p.total_cost as amount,
                        p.card_name as card_or_method,
                        p.is_paid as is_paid,
                        p.due_date as due_date,
                        'p' as source_type,
                        p.id as raw_id
                    FROM purchases p
                    JOIN products pr ON p.product_id = pr.id
                    WHERE (p.payment_method = 'Credit' OR p.payment_method LIKE 'Tarjeta%' OR p.is_paid = 0)
                    
                    ORDER BY debt_date DESC
                """)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener deudas detalladas: {e}")
            return []

    def get_upcoming_debts(self):
        """Obtiene deudas que vencen en las próximas 24 horas."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT pr.name, p.total_cost, p.due_date 
                    FROM purchases p
                    JOIN products pr ON p.product_id = pr.id
                    WHERE p.is_paid = 0 AND p.due_date IS NOT NULL 
                    AND p.due_date <= date('now', '+1 day')
                    AND p.due_date >= date('now')
                """)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener deudas próximas: {e}")
            return []

    def mark_purchase_as_paid(self, purchase_id):
        """Marca una compra a crédito como pagada."""
        return self.set_purchase_paid_status(purchase_id, 1)

    def set_purchase_paid_status(self, purchase_id, status):
        """Cambia el estado de pago de una compra (1=Pagado, 0=Pendiente)."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("UPDATE purchases SET is_paid = ? WHERE id = ?", (status, purchase_id))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al actualizar estado de la deuda: {e}")
            return False

    def get_stock_alerts(self):
        """Obtiene productos con stock bajo o agotado."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT name, current_stock, min_stock FROM products WHERE current_stock <= min_stock")
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener alertas: {e}")
            return []

    def get_all_products(self):
        """Obtiene todos los productos para la tabla de inventario."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT p.id, p.image_path, p.sku, p.name, 
                           IFNULL((SELECT CASE WHEN combo_reference IS NOT NULL AND combo_reference != '' THEN 'Combo' ELSE 'Individual' END FROM purchases WHERE product_id = p.id AND is_return = 0 ORDER BY date DESC LIMIT 1), 'Individual') as purchase_type, 
                           p.current_stock, p.cost_price, p.selling_price, p.min_stock, p.tax_percentage,
                           IFNULL((SELECT MAX(c) FROM (SELECT (total_cost * 1.0 / quantity) as c FROM purchases WHERE product_id = p.id AND quantity > 0 UNION SELECT actual_unit_cost as c FROM purchase_order_details WHERE product_id = p.id UNION SELECT actual_unit_cost as c FROM inventory_batches WHERE product_id = p.id UNION SELECT p.cost_price * (1 + IFNULL(p.tax_percentage, 0) / 100.0) as c)), p.cost_price * (1 + p.tax_percentage / 100.0)) as max_cost,
                           (
                               IFNULL((SELECT SUM(quantity) FROM purchases WHERE product_id = p.id AND delivery_status = 'Pendiente' AND is_return = 0), 0) +
                               IFNULL((SELECT SUM(pod.ordered_quantity - pod.received_quantity) FROM purchase_order_details pod JOIN purchase_orders po ON pod.order_id = po.id WHERE pod.product_id = p.id AND po.status LIKE 'Pendiente%'), 0)
                           ) as incoming_stock,
                           (
                               SELECT MIN(d) FROM (
                                   SELECT delivery_date as d FROM purchases WHERE product_id = p.id AND delivery_status = 'Pendiente' AND is_return = 0
                                   UNION
                                   SELECT po.estimated_delivery_date as d FROM purchase_order_details pod JOIN purchase_orders po ON pod.order_id = po.id WHERE pod.product_id = p.id AND po.status LIKE 'Pendiente%'
                               )
                           ) as next_delivery,
                           p.marca, p.modelo, p.voltaje,
                           IFNULL((SELECT SUM(quantity) FROM purchases WHERE product_id = p.id AND is_return = 0 AND (combo_reference IS NOT NULL AND combo_reference != '')), 0) as combo_qty,
                           IFNULL((SELECT SUM(quantity) FROM purchases WHERE product_id = p.id AND is_return = 0 AND (combo_reference IS NULL OR combo_reference = '')), 0) as indiv_qty
                    FROM products p
                """)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener productos: {e}")
            return []

    def add_product(self, sku, name, category, cost, price, min_stock, stock=0, description="", image_path=None, tax_percentage=0, marca="", modelo="", voltaje="", is_taxable=1, tax_category="Standard"):
        """Inserta un nuevo producto en la base de datos."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO products (sku, name, category, cost_price, selling_price, min_stock, current_stock, description, image_path, tax_percentage, marca, modelo, voltaje, is_taxable, tax_category)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (sku, name, category, cost, price, min_stock, stock, description, image_path, tax_percentage, marca, modelo, voltaje, 1 if is_taxable else 0, tax_category))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al añadir producto: {e}")
            return False

    def _sync_fifo_batches_for_stock_change(
        self, cursor, product_id, prev_stock, new_stock, unit_cost_ref=0.0,
        reason="Ajuste manual en catálogo", notes=""
    ):
        """
        Sincroniza los lotes FIFO (inventory_batches) cuando se modifica manualmente la existencia
        de un producto y registra el movimiento en la bitácora inventory_adjustments (Kardex).
        """
        prev_stock = int(prev_stock or 0)
        new_stock = int(new_stock or 0)
        delta = new_stock - prev_stock
        if delta == 0:
            return

        from datetime import datetime
        now_local = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        unit_cost_ref = float(unit_cost_ref or 0.0)

        if delta < 0:
            # Reducción de stock (merma, ajuste o salida manual): descontar de lotes activos (FIFO)
            rem_to_deduct = abs(delta)
            cursor.execute("""
                SELECT id, remaining_quantity
                FROM inventory_batches
                WHERE product_id = ? AND remaining_quantity > 0
                ORDER BY received_date ASC, id ASC
            """, (product_id,))
            batches = cursor.fetchall()
            for b_id, b_rem in batches:
                if rem_to_deduct <= 0:
                    break
                take = min(rem_to_deduct, int(b_rem or 0))
                if take > 0:
                    cursor.execute(
                        "UPDATE inventory_batches SET remaining_quantity = remaining_quantity - ? WHERE id = ?",
                        (take, b_id)
                    )
                    rem_to_deduct -= take
        elif delta > 0:
            # Incremento manual de stock: crear lote de ajuste por la diferencia si los lotes actuales son menores al nuevo stock
            cursor.execute("""
                SELECT IFNULL(SUM(remaining_quantity), 0)
                FROM inventory_batches
                WHERE product_id = ? AND remaining_quantity > 0
            """, (product_id,))
            current_batch_sum = int(cursor.fetchone()[0] or 0)
            missing_in_batches = max(0, min(delta, new_stock - current_batch_sum))
            if missing_in_batches > 0 and unit_cost_ref > 0:
                cursor.execute("""
                    INSERT INTO inventory_batches (
                        product_id, order_detail_id, quantity, remaining_quantity,
                        actual_unit_cost, received_date, condition
                    ) VALUES (?, NULL, ?, ?, ?, ?, ?)
                """, (product_id, missing_in_batches, missing_in_batches, unit_cost_ref, now_local, f"Ajuste: {reason}"))

        cursor.execute("""
            INSERT INTO inventory_adjustments (
                product_id, previous_stock, new_stock, delta, reason, notes, unit_cost_ref, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (product_id, prev_stock, new_stock, delta, reason, notes or "", unit_cost_ref, now_local))

    def adjust_product_stock(self, product_id, new_stock, reason="Ajuste de inventario / Conteo físico", notes="", unit_cost_override=None):
        """
        Ajusta la existencia de un producto por merma, daño, conteo físico o uso interno,
        sincronizando automáticamente sus lotes FIFO y registrando la trazabilidad en el Kardex.
        """
        try:
            new_stock = int(new_stock)
            if new_stock < 0:
                return False, "La existencia no puede ser negativa."

            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT current_stock, cost_price, tax_percentage, name FROM products WHERE id = ?",
                    (product_id,)
                )
                row = cursor.fetchone()
                if not row:
                    return False, "Producto no encontrado."

                prev_stock, cost_price, tax_pct, prod_name = row
                prev_stock = int(prev_stock or 0)
                if new_stock == prev_stock:
                    return False, "La nueva existencia es igual a la existencia actual."

                base_cost = float(cost_price or 0.0) * (1.0 + float(tax_pct or 0.0) / 100.0)
                eff_cost = float(unit_cost_override) if unit_cost_override is not None else base_cost

                cursor.execute("UPDATE products SET current_stock = ? WHERE id = ?", (new_stock, product_id))
                self._sync_fifo_batches_for_stock_change(
                    cursor, product_id, prev_stock, new_stock,
                    unit_cost_ref=eff_cost, reason=reason, notes=notes
                )
                conn.commit()
                delta = new_stock - prev_stock
                sign = f"+{delta}" if delta > 0 else str(delta)
                return True, f"Stock de '{prod_name}' ajustado ({prev_stock} → {new_stock}, {sign}) y lotes FIFO sincronizados."
        except Exception as e:
            print(f"Error al ajustar stock: {e}")
            return False, str(e)

    def get_inventory_adjustments(self, product_id=None, limit=200):
        """Obtiene el historial (Kardex) de ajustes manuales de stock y mermas."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                query = """
                    SELECT a.id, a.created_at, p.sku, p.name, a.previous_stock,
                           a.new_stock, a.delta, a.reason, IFNULL(a.notes, ''), a.unit_cost_ref
                    FROM inventory_adjustments a
                    JOIN products p ON a.product_id = p.id
                """
                params = []
                if product_id:
                    query += " WHERE a.product_id = ?"
                    params.append(product_id)
                query += " ORDER BY a.created_at DESC, a.id DESC LIMIT ?"
                params.append(limit)
                cursor.execute(query, params)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener bitácora de ajustes de inventario: {e}")
            return []

    def update_product(self, product_id, sku, name, category, cost, price, min_stock, stock, image_path=None, tax_percentage=0, marca="", modelo="", voltaje="", adjustment_reason="Edición manual en Catálogo", adjustment_notes="", is_taxable=None, tax_category=None):
        """Actualiza un producto existente en la base de datos y sincroniza sus lotes FIFO si cambia el stock."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT current_stock, IFNULL(is_taxable, 1), IFNULL(tax_category, 'Standard') FROM products WHERE id = ?", (product_id,))
                prev_row = cursor.fetchone()
                prev_stock = int(prev_row[0] or 0) if prev_row else int(stock or 0)
                eff_taxable = (1 if is_taxable else 0) if is_taxable is not None else (int(prev_row[1]) if prev_row else 1)
                eff_tax_cat = tax_category if tax_category is not None else (prev_row[2] if prev_row else "Standard")

                cursor.execute("""
                    UPDATE products 
                    SET sku=?, name=?, category=?, cost_price=?, selling_price=?, min_stock=?, current_stock=?, image_path=?, tax_percentage=?, marca=?, modelo=?, voltaje=?, is_taxable=?, tax_category=?
                    WHERE id=?
                """, (sku, name, category, cost, price, min_stock, stock, image_path, tax_percentage, marca, modelo, voltaje, eff_taxable, eff_tax_cat, product_id))

                if int(stock or 0) != prev_stock:
                    eff_cost = float(cost or 0.0) * (1.0 + float(tax_percentage or 0.0) / 100.0)
                    self._sync_fifo_batches_for_stock_change(
                        cursor, product_id, prev_stock, int(stock or 0),
                        unit_cost_ref=eff_cost, reason=adjustment_reason, notes=adjustment_notes
                    )

                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al actualizar producto: {e}")
            return False

    def get_product_taxable_status(self, product_id):
        """Devuelve True si el producto es gravable (Taxable: Yes) o False si es exento (Taxable: No)."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT IFNULL(is_taxable, 1) FROM products WHERE id = ?", (product_id,))
                r = cursor.fetchone()
                return bool(int(r[0])) if r else True
        except sqlite3.Error:
            return True

    def set_product_taxable_status(self, product_id, is_taxable, tax_category="Standard"):
        """Establece si un producto es gravable (Taxable: Yes/No)."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE products SET is_taxable = ?, tax_category = ? WHERE id = ?",
                    (1 if is_taxable else 0, tax_category, product_id)
                )
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al actualizar clasificación fiscal del producto: {e}")
            return False

    def delete_product_completely(self, product_id):
        """
        AUD-SEC-03: Elimina un producto y sus registros de catálogo/compras SOLO si no tiene ventas históricas registradas.
        Protege la integridad de tickets y reportes financieros históricos.
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT COUNT(*) FROM sale_details WHERE product_id = ?", (product_id,))
                sales_count = int(cursor.fetchone()[0] or 0)
                if sales_count > 0:
                    print(f"Eliminación bloqueada: el producto #{product_id} tiene {sales_count} ventas históricas asociadas.")
                    return False

                cursor.execute("DELETE FROM purchase_order_receptions WHERE product_id = ?", (product_id,))
                cursor.execute("DELETE FROM purchase_refunds WHERE product_id = ?", (product_id,))
                cursor.execute("DELETE FROM inventory_adjustments WHERE product_id = ?", (product_id,))
                cursor.execute("DELETE FROM inventory_batches WHERE product_id = ?", (product_id,))
                cursor.execute("DELETE FROM purchase_order_details WHERE product_id = ?", (product_id,))
                cursor.execute("DELETE FROM purchases WHERE product_id = ?", (product_id,))
                cursor.execute("DELETE FROM products WHERE id = ?", (product_id,))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al eliminar producto completamente: {e}")
            return False

    def delete_product(self, product_id):
        return self.delete_product_completely(product_id)

    def get_product_batches(self, product_id):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT id, remaining_quantity, actual_unit_cost, received_date
                    FROM inventory_batches
                    WHERE product_id = ? AND remaining_quantity > 0
                    ORDER BY received_date ASC
                """, (product_id,))
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener lotes del producto {product_id}: {e}")
            return []

    @staticmethod
    def _escape_like_query(text: str) -> str:
        """AUD-POS-01: Escapa caracteres comodín SQL (% y _) para búsquedas LIKE seguras."""
        return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    def get_product_by_sku_or_name(self, query):
        """Busca un producto priorizando coincidencia exacta de código de barras / SKU (Módulo F + AUD-POS-01)."""
        if not query:
            return None
        clean_q = str(query).strip()
        if not clean_q or not any(ch.isalnum() for ch in clean_q):
            return None
        esc_q = self._escape_like_query(clean_q)
        like_pat = f"%{esc_q}%"
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT id, name, cost_price, selling_price, sku 
                    FROM products 
                    WHERE UPPER(sku) = UPPER(?)
                       OR name LIKE ? ESCAPE '\\'
                       OR marca LIKE ? ESCAPE '\\'
                       OR modelo LIKE ? ESCAPE '\\'
                    ORDER BY CASE 
                        WHEN UPPER(sku) = UPPER(?) THEN 0 
                        WHEN UPPER(name) = UPPER(?) THEN 1 
                        ELSE 2 
                    END, id ASC
                    LIMIT 1
                """, (clean_q, like_pat, like_pat, like_pat, clean_q, clean_q))
                return cursor.fetchone()
        except sqlite3.Error as e:
            print(f"Error al buscar producto: {e}")
            return None

    def get_product_for_pos(self, query):
        """Busca un producto para el POS priorizando coincidencia exacta de código de barras / SKU (Módulo F + AUD-POS-01)."""
        if not query:
            return None
        clean_q = str(query).strip()
        if not clean_q or not any(ch.isalnum() for ch in clean_q):
            return None
        esc_q = self._escape_like_query(clean_q)
        like_pat = f"%{esc_q}%"
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT id, name, cost_price, selling_price, sku, current_stock,
                           IFNULL((SELECT MAX(c) FROM (
                               SELECT (total_cost * 1.0 / quantity) as c FROM purchases WHERE product_id = products.id AND quantity > 0
                               UNION 
                               SELECT actual_unit_cost as c FROM purchase_order_details WHERE product_id = products.id
                               UNION
                               SELECT actual_unit_cost as c FROM inventory_batches WHERE product_id = products.id
                               UNION
                               SELECT cost_price as c
                           )), cost_price) as max_cost
                    FROM products 
                    WHERE UPPER(sku) = UPPER(?)
                       OR name LIKE ? ESCAPE '\\'
                       OR marca LIKE ? ESCAPE '\\'
                       OR modelo LIKE ? ESCAPE '\\'
                    ORDER BY CASE 
                        WHEN UPPER(sku) = UPPER(?) THEN 0 
                        WHEN UPPER(name) = UPPER(?) THEN 1 
                        ELSE 2 
                    END, id ASC
                    LIMIT 1
                """, (clean_q, like_pat, like_pat, like_pat, clean_q, clean_q))
                return cursor.fetchone()
        except sqlite3.Error as e:
            print(f"Error al buscar producto: {e}")
            return None

    def search_products(self, query, limit=15):
        """Busca múltiples productos que coincidan parcialmente por SKU, nombre, marca o modelo (para autocompletado)."""
        if not query:
            return []
        clean_q = str(query).strip()
        if not clean_q or not any(ch.isalnum() for ch in clean_q):
            return []
        esc_q = self._escape_like_query(clean_q)
        like_pat = f"%{esc_q}%"
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT sku, name, cost_price, tax_percentage, selling_price, marca, modelo 
                    FROM products 
                    WHERE sku LIKE ? ESCAPE '\\'
                       OR name LIKE ? ESCAPE '\\'
                       OR marca LIKE ? ESCAPE '\\'
                       OR modelo LIKE ? ESCAPE '\\'
                    ORDER BY CASE WHEN UPPER(sku) = UPPER(?) THEN 0 ELSE 1 END, name ASC
                    LIMIT ?
                """, (like_pat, like_pat, like_pat, like_pat, clean_q, limit))
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al buscar productos: {e}")
            return []

    def create_purchase_order(self, order_number, supplier_id, purchase_type,
                              marketplace_name=None, seller_name=None, tracking_number=None,
                              shipping_provider=None, status='Borrador',
                              subtotal=0, tax=0, shipping=0, total=0,
                              estimated_delivery_date=None, notes=None, payment_method='Efectivo', card_id=None,
                              origin_state=None):
        """Crea una nueva orden de compra y registra el movimiento financiero trazable."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO purchase_orders (
                        order_number, supplier_id, purchase_type, marketplace_name,
                        seller_name, tracking_number, shipping_provider, status,
                        subtotal, tax, shipping, total, estimated_delivery_date, notes,
                        payment_method, card_id, origin_state
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (order_number, supplier_id, purchase_type, marketplace_name,
                      seller_name, tracking_number, shipping_provider, status,
                      subtotal, tax, shipping, total, estimated_delivery_date, notes, payment_method, card_id, origin_state))
                order_id = cursor.lastrowid
                
                cursor.execute("SELECT name FROM suppliers WHERE id = ?", (supplier_id,))
                supp_row = cursor.fetchone()
                supplier_name = supp_row[0] if supp_row else (marketplace_name or f"Proveedor {supplier_id}")
                
                bank_name = ""
                card_label = ""
                if card_id:
                    cursor.execute("SELECT name, IFNULL(bank, ''), IFNULL(last_digits, '') FROM credit_cards WHERE id = ?", (card_id,))
                    c_row = cursor.fetchone()
                    if c_row:
                        card_label = c_row[0]
                        bank_name = c_row[1] or c_row[0]

                track_desc = f" (Tracking: {tracking_number})" if tracking_number else ""
                desc = f"Orden de Compra {order_id}{track_desc}"
                ref_str = order_number or f"PO-{order_id}"
                
                from datetime import datetime
                now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                
                if payment_method == "A crédito":
                    cursor.execute("""
                        INSERT INTO accounts_payable (
                            provider_name, description, total_amount, status, purchase_type,
                            payment_method, card_id, card_name, bank_name, reference, notes,
                            movement_type, order_id, created_at
                        )
                        VALUES (?, ?, ?, 'Pendiente', ?, ?, ?, ?, ?, ?, ?, 'Compra a Crédito', ?, ?)
                    """, (supplier_name, desc, total, purchase_type, payment_method, card_id, card_label, bank_name, ref_str, notes, order_id, now_str))
                elif payment_method == "Tarjeta":
                    cursor.execute("""
                        INSERT INTO accounts_payable (
                            provider_name, description, total_amount, amount_paid, status, purchase_type,
                            payment_method, card_id, card_name, bank_name, reference, notes,
                            movement_type, order_id, created_at, payment_date
                        )
                        VALUES (?, ?, ?, ?, 'Pagado', ?, ?, ?, ?, ?, ?, ?, 'Compra de Inventario', ?, ?, ?)
                    """, (supplier_name, desc, total, total, purchase_type, payment_method, card_id, card_label, bank_name, ref_str, notes, order_id, now_str, now_str))
                else:
                    cursor.execute("""
                        INSERT INTO expenses (
                            category, description, amount, payment_method, tax_included, is_paid,
                            date, bank_name, card_id, reference, notes, movement_type, status, order_id
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Compra de Inventario', 'Pagado', ?)
                    """, (supplier_name, f"Compra a {supplier_name} - {desc}", total, payment_method, 0, 1, now_str, "Caja / Efectivo", card_id, ref_str, notes, order_id))
                
                conn.commit()
                return order_id
        except sqlite3.Error as e:
            print(f"Error al crear orden de compra: {e}")
            return None

    def add_purchase_order_details(self, order_id, items, total_tax=0, total_shipping=0):
        """
        Agrega detalles a una orden de compra, distribuyendo impuestos y envío (FASE E).
        items: [{'product_id': id, 'quantity': q, 'unit_cost': c, 'combo_ref': ref, 'combo_name': name}]
        """
        try:
            subtotal = sum(item['quantity'] * item['unit_cost'] for item in items)
            
            with self.get_connection() as conn:
                cursor = conn.cursor()
                for item in items:
                    p_id = item['product_id']
                    qty = item['quantity']
                    u_cost = item['unit_cost']
                    total_p_cost = qty * u_cost
                    
                    weight = (total_p_cost / subtotal) if subtotal > 0 else (1.0 / len(items))
                    
                    allocated_tax = total_tax * weight
                    allocated_shipping = total_shipping * weight
                    
                    actual_unit_cost = (total_p_cost + allocated_tax + allocated_shipping) / qty if qty > 0 else u_cost
                    
                    cursor.execute("""
                        INSERT INTO purchase_order_details (
                            order_id, product_id, ordered_quantity, original_unit_cost,
                            allocated_tax, allocated_shipping, actual_unit_cost,
                            combo_reference, combo_name, rejected_quantity, item_status
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'Pendiente')
                    """, (order_id, p_id, qty, u_cost, allocated_tax, allocated_shipping,
                          actual_unit_cost, item.get('combo_ref'), item.get('combo_name')))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al agregar detalles de orden: {e}")
            return False

    def receive_purchase_order_items(self, order_id, items_payload, notes=""):
        """
        MÓDULO D: Recepción individual y parcial por producto dentro de una orden de compra.
        items_payload: Lista de dicts:
            {
                'detail_id': int,
                'receive_now_qty': int,    # Cantidad recibida en este evento (o 'received_qty' por compatibilidad)
                'reject_now_qty': int,     # Cantidad rechazada en este evento
                'request_refund': bool,    # Si aplica reembolso financiero por unidades rechazadas/no entregadas
                'cancel_remaining': bool,  # Si se cancela el saldo pendiente del producto
                'condition': str,
                'notes': str
            }
        Reglas aplicadas:
        - Incrementa inventario y crea lote FIFO únicamente por las unidades efectivamente recibidas en este evento.
        - Evita duplicar recepciones validando contra (ordered_quantity - received_quantity - rejected_quantity).
        - Registra trazabilidad en purchase_order_receptions.
        - Si corresponde reembolso, registra en purchase_refunds con estado 'Pendiente de reembolso' (o 'Aplicado a deuda' si era crédito no pagado), NUNCA como dinero recibido hasta que se confirme su devolución.
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT status, payment_method, order_number FROM purchase_orders WHERE id = ?", (order_id,))
                po_row = cursor.fetchone()
                if not po_row:
                    return False
                current_po_status, po_payment_method, po_number = po_row
                if current_po_status in ('Cancelada', 'Cancelado'):
                    return False

                for item in items_payload:
                    detail_id = item['detail_id']
                    cursor.execute("""
                        SELECT product_id, ordered_quantity, IFNULL(received_quantity, 0),
                               IFNULL(rejected_quantity, 0), actual_unit_cost, IFNULL(item_status, 'Pendiente')
                        FROM purchase_order_details
                        WHERE id = ? AND order_id = ?
                    """, (detail_id, order_id))
                    d_row = cursor.fetchone()
                    if not d_row:
                        continue

                    p_id, ord_qty, prev_rec, prev_rej, act_cost, prev_status = d_row
                    ord_qty = int(ord_qty or 0)
                    prev_rec = int(prev_rec or 0)
                    prev_rej = int(prev_rej or 0)
                    act_cost = float(act_cost or 0.0)
                    pending_before = max(0, ord_qty - prev_rec - prev_rej)

                    # Compatibilidad con llamadas que pasan 'received_qty' como delta
                    if 'receive_now_qty' in item:
                        rec_now = int(item.get('receive_now_qty', 0))
                    else:
                        # Si se llamó desde código legado pasando el total o delta
                        raw_rec = int(item.get('received_qty', 0))
                        rec_now = raw_rec if prev_rec == 0 else max(0, raw_rec - prev_rec)

                    rej_now = int(item.get('reject_now_qty', 0))
                    cancel_rem = bool(item.get('cancel_remaining', False))
                    req_refund = bool(item.get('request_refund', rej_now > 0))
                    condition = item.get('condition', 'Buenas Condiciones')
                    item_note = item.get('notes', notes) or ""

                    if rec_now < 0 or rej_now < 0:
                        raise ValueError("Las cantidades recibidas o rechazadas no pueden ser negativas.")

                    # Evitar registrar dos veces una misma recepción
                    if pending_before == 0 and (rec_now > 0 or rej_now > 0):
                        continue
                    if rec_now + rej_now > pending_before:
                        raise ValueError(
                            f"La suma de cantidad a recibir ({rec_now}) y rechazar ({rej_now}) "
                            f"excede la cantidad pendiente ({pending_before}) del detalle #{detail_id}."
                        )

                    new_rec = prev_rec + rec_now
                    new_rej = prev_rej + rej_now
                    new_pending = max(0, ord_qty - new_rec - new_rej)

                    if cancel_rem and new_pending > 0:
                        if new_rec == 0 and new_rej == 0:
                            new_item_status = 'Cancelado'
                        else:
                            new_item_status = 'Parcialmente recibido'
                    elif new_rec >= ord_qty:
                        new_item_status = 'Recibido completamente'
                    elif new_rec == 0 and new_rej >= ord_qty:
                        new_item_status = 'Rechazado'
                    elif new_rec > 0 or new_rej > 0:
                        new_item_status = 'Parcialmente recibido'
                    else:
                        new_item_status = prev_status or 'Pendiente'

                    batch_id = None
                    # Incrementar existencias únicamente por los productos efectivamente recibidos ahora
                    if rec_now > 0:
                        cursor.execute("""
                            INSERT INTO inventory_batches (
                                product_id, order_detail_id, quantity, remaining_quantity,
                                actual_unit_cost, condition
                            ) VALUES (?, ?, ?, ?, ?, ?)
                        """, (p_id, detail_id, rec_now, rec_now, act_cost, condition))
                        batch_id = cursor.lastrowid

                        cursor.execute(
                            "UPDATE products SET current_stock = current_stock + ? WHERE id = ?",
                            (rec_now, p_id)
                        )

                    cursor.execute("""
                        UPDATE purchase_order_details
                        SET received_quantity = ?,
                            rejected_quantity = ?,
                            item_status = ?
                        WHERE id = ?
                    """, (new_rec, new_rej, new_item_status, detail_id))

                    if rec_now > 0 or rej_now > 0 or cancel_rem:
                        cursor.execute("""
                            INSERT INTO purchase_order_receptions (
                                order_id, detail_id, product_id, received_qty, rejected_qty,
                                item_status, batch_id, notes
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """, (order_id, detail_id, p_id, rec_now, rej_now, new_item_status, batch_id, item_note))

                    # Integración Financiera de Reembolsos por productos rechazados o no entregados
                    refund_units = rej_now + (new_pending if (cancel_rem and req_refund) else 0)
                    if req_refund and refund_units > 0 and act_cost > 0:
                        refund_amount = round(refund_units * act_cost, 2)
                        ref_code = f"{po_number or f'PO-{order_id}'}-DET-{detail_id}"

                        # Verificar si es cuenta por pagar aún no pagada o dinero ya pagado
                        cursor.execute("""
                            SELECT id, total_amount, amount_paid, status
                            FROM accounts_payable
                            WHERE (order_id = ? OR description LIKE ?)
                            ORDER BY id DESC LIMIT 1
                        """, (order_id, f"Orden de Compra {order_id}%"))
                        ap_row = cursor.fetchone()

                        if ap_row and ap_row[3] in ('Pendiente', 'Pago parcial'):
                            ap_id, ap_total, ap_paid, ap_st = ap_row
                            unpaid_balance = max(0.0, float(ap_total) - float(ap_paid))
                            if unpaid_balance >= refund_amount - 0.005:
                                # Ajustar deuda pendiente y registrar como Aplicado a deuda
                                new_ap_total = max(float(ap_paid), round(float(ap_total) - refund_amount, 2))
                                if new_ap_total <= 0.005 and float(ap_paid) <= 0.005:
                                    new_ap_st = 'Cancelado'
                                elif float(ap_paid) >= new_ap_total - 0.005 and new_ap_total > 0:
                                    new_ap_st = 'Pagado'
                                elif float(ap_paid) > 0.005:
                                    new_ap_st = 'Pago parcial'
                                else:
                                    new_ap_st = 'Pendiente'
                                cursor.execute("""
                                    UPDATE accounts_payable
                                    SET total_amount = ?, status = ?
                                    WHERE id = ?
                                """, (new_ap_total, new_ap_st, ap_id))
                                cursor.execute("""
                                    INSERT INTO purchase_refunds (
                                        order_id, detail_id, product_id, refund_amount, status,
                                        refund_method, reference, notes, confirmed_at
                                    ) VALUES (?, ?, ?, ?, 'Aplicado a deuda', 'Descuento en Cuenta por Pagar', ?, ?, CURRENT_TIMESTAMP)
                                """, (order_id, detail_id, p_id, refund_amount, ref_code, f"Ajuste sobre deuda AP-{ap_id}. {item_note}"))
                            else:
                                # Parte aplica a deuda y el resto queda Pendiente de reembolso
                                cash_refund = round(refund_amount - unpaid_balance, 2)
                                if unpaid_balance > 0.005:
                                    cursor.execute("""
                                        UPDATE accounts_payable
                                        SET total_amount = amount_paid, status = 'Pagado', payment_date = COALESCE(payment_date, CURRENT_TIMESTAMP)
                                        WHERE id = ?
                                    """, (ap_id,))
                                cursor.execute("""
                                    INSERT INTO purchase_refunds (
                                        order_id, detail_id, product_id, refund_amount, status,
                                        refund_method, reference, notes
                                    ) VALUES (?, ?, ?, ?, 'Pendiente de reembolso', ?, ?, ?)
                                """, (order_id, detail_id, p_id, cash_refund, po_payment_method, ref_code, item_note or "Reembolso pendiente de confirmación por proveedor"))
                        else:
                            # El importe ya fue pagado (Efectivo, Tarjeta o Crédito liquidado):
                            # IMPORTANTE: Se registra como 'Pendiente de reembolso', NUNCA como dinero recibido hasta confirmarse.
                            cursor.execute("""
                                INSERT INTO purchase_refunds (
                                    order_id, detail_id, product_id, refund_amount, status,
                                    refund_method, reference, notes
                                ) VALUES (?, ?, ?, ?, 'Pendiente de reembolso', ?, ?, ?)
                            """, (order_id, detail_id, p_id, refund_amount, po_payment_method, ref_code, item_note or "Producto no entregado / rechazado"))

                # Recalcular estado global de la orden según el estado de todos sus productos
                cursor.execute("""
                    SELECT SUM(ordered_quantity), SUM(IFNULL(received_quantity, 0)),
                           SUM(IFNULL(rejected_quantity, 0)),
                           SUM(CASE WHEN item_status = 'Cancelado' THEN 1 ELSE 0 END),
                           COUNT(*)
                    FROM purchase_order_details
                    WHERE order_id = ?
                """, (order_id,))
                agg = cursor.fetchone()
                tot_ord = int(agg[0] or 0)
                tot_rec = int(agg[1] or 0)
                tot_rej = int(agg[2] or 0)
                canc_cnt = int(agg[3] or 0)
                total_rows = int(agg[4] or 0)

                if total_rows > 0 and canc_cnt == total_rows and tot_rec == 0:
                    overall_status = "Cancelada"
                elif tot_rec == 0 and tot_rej >= tot_ord and tot_ord > 0:
                    overall_status = "Rechazada / Devuelta"
                elif tot_rec >= tot_ord and tot_ord > 0:
                    overall_status = "Recibida"
                elif tot_rec > 0 or tot_rej > 0:
                    overall_status = "Parcialmente recibido"
                else:
                    overall_status = "Pendiente de recibir"

                if tot_rec > 0:
                    cursor.execute("UPDATE purchase_orders SET actual_delivery_date = CURRENT_TIMESTAMP WHERE id = ?", (order_id,))
                cursor.execute("UPDATE purchase_orders SET status = ? WHERE id = ?", (overall_status, order_id))
                if overall_status == "Cancelada":
                    cursor.execute("UPDATE expenses SET status = 'Cancelado' WHERE order_id = ?", (order_id,))
                    cursor.execute("UPDATE accounts_payable SET status = 'Cancelado' WHERE order_id = ? AND IFNULL(amount_paid, 0) <= 0.005", (order_id,))
                conn.commit()
                return True
        except Exception as e:
            print(f"Error en receive_purchase_order_items: {e}")
            return False

    def update_purchase_order_status(self, order_id, new_status, received_items=None, payment_method='Efectivo', is_paid=False):
        """
        Actualiza el estado de una orden de compra. Delega en receive_purchase_order_items cuando
        se reciben artículos, manteniendo compatibilidad total con llamadas existentes.
        """
        try:
            if new_status in ('Recibida', 'Parcialmente recibido') and received_items:
                return self.receive_purchase_order_items(order_id, received_items)

            with self.get_connection() as conn:
                cursor = conn.cursor()
                if new_status in ('Rechazada / Devuelta', 'Rechazado', 'Cancelada', 'Cancelado'):
                    cursor.execute("""
                        SELECT id, product_id, ordered_quantity, IFNULL(received_quantity, 0),
                               IFNULL(rejected_quantity, 0), actual_unit_cost
                        FROM purchase_order_details
                        WHERE order_id = ?
                    """, (order_id,))
                    rows = cursor.fetchall()
                    is_cancel = 'Cancel' in new_status
                    payload = []
                    for d_id, p_id, ord_q, rec_q, rej_q, act_c in rows:
                        rem = max(0, int(ord_q or 0) - int(rec_q or 0) - int(rej_q or 0))
                        if rem > 0:
                            payload.append({
                                'detail_id': d_id,
                                'receive_now_qty': 0,
                                'reject_now_qty': 0 if is_cancel else rem,
                                'cancel_remaining': is_cancel,
                                'request_refund': True,
                                'notes': f"Orden marcada como {new_status}"
                            })
                    if payload:
                        return self.receive_purchase_order_items(order_id, payload, notes=f"Orden {new_status}")

                cursor.execute("UPDATE purchase_orders SET status = ? WHERE id = ?", (new_status, order_id))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al actualizar estado de la orden: {e}")
            return False

    def get_purchase_orders(self, status=None, limit=50):
        """Obtiene las órdenes de compra. Si status='Pendiente de recibir', incluye también 'Parcialmente recibido'."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                query = """
                    SELECT po.id, po.order_number, po.date, s.name, po.purchase_type, 
                           po.status, po.total, po.tracking_number, po.origin_state
                    FROM purchase_orders po
                    JOIN suppliers s ON po.supplier_id = s.id
                """
                params = []
                if status == "Pendiente de recibir":
                    query += """
                        WHERE po.status IN ('Pendiente de recibir', 'Parcialmente recibido', 'Pendiente')
                          AND EXISTS (
                              SELECT 1 FROM purchase_order_details pod
                              WHERE pod.order_id = po.id
                                AND (pod.ordered_quantity - IFNULL(pod.received_quantity, 0) - IFNULL(pod.rejected_quantity, 0)) > 0
                                AND IFNULL(pod.item_status, 'Pendiente') != 'Cancelado'
                          )
                    """
                elif status:
                    query += " WHERE po.status = ?"
                    params.append(status)
                query += " ORDER BY po.date DESC LIMIT ?"
                params.append(limit)
                
                cursor.execute(query, params)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener órdenes de compra: {e}")
            return []

    def get_purchase_order_by_id(self, order_id):
        """Obtiene una orden de compra por su ID interno."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT po.id, po.order_number, po.date, s.name, po.purchase_type, 
                           po.status, po.total, po.tracking_number, po.origin_state
                    FROM purchase_orders po
                    JOIN suppliers s ON po.supplier_id = s.id
                    WHERE po.id = ?
                """, (order_id,))
                return cursor.fetchone()
        except sqlite3.Error as e:
            print(f"Error al obtener orden de compra: {e}")
            return None

    def get_purchase_order_details(self, order_id):
        """
        Obtiene los detalles (artículos) de una orden de compra incluyendo cantidades rechazadas y estado por producto.
        Índices 0..9 conservan compatibilidad exacta; índice 10 = rejected_quantity, índice 11 = item_status.
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT pod.id, pod.product_id, p.name, p.sku, pod.ordered_quantity, 
                           IFNULL(pod.received_quantity, 0), pod.original_unit_cost, pod.actual_unit_cost,
                           pod.combo_reference, pod.combo_name,
                           IFNULL(pod.rejected_quantity, 0) as rejected_quantity,
                           IFNULL(pod.item_status, 'Pendiente') as item_status
                    FROM purchase_order_details pod
                    JOIN products p ON pod.product_id = p.id
                    WHERE pod.order_id = ?
                """, (order_id,))
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener detalles de la orden: {e}")
            return []

    def get_purchase_order_receptions(self, order_id):
        """Obtiene la bitácora histórica de recepciones parciales/totales de una orden de compra."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT r.id, r.created_at, p.sku, p.name, r.received_qty, r.rejected_qty,
                           r.item_status, r.batch_id, IFNULL(r.notes, '')
                    FROM purchase_order_receptions r
                    JOIN products p ON r.product_id = p.id
                    WHERE r.order_id = ?
                    ORDER BY r.created_at DESC, r.id DESC
                """, (order_id,))
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener historial de recepciones: {e}")
            return []

    def get_purchase_refunds(self, status=None, order_id=None, purchase_type=None):
        """Obtiene los reembolsos de órdenes de compra (Pendiente de reembolso, Reembolsado, Aplicado a deuda) con modalidad Física/En Línea."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                query = """
                    SELECT r.id, r.order_id, po.order_number, COALESCE(s.name, 'Proveedor') as supplier_name,
                           p.sku, p.name as product_name, r.refund_amount, r.status,
                           IFNULL(r.refund_method, po.payment_method) as refund_method,
                           IFNULL(r.bank_or_account, '') as bank_or_account,
                           IFNULL(r.reference, '') as reference,
                           IFNULL(r.notes, '') as notes,
                           r.created_at, r.confirmed_at,
                           IFNULL(po.purchase_type, 'Física') as purchase_type,
                           IFNULL(pod.actual_unit_cost, 0.0) as actual_unit_cost
                    FROM purchase_refunds r
                    LEFT JOIN purchase_orders po ON r.order_id = po.id
                    LEFT JOIN purchase_order_details pod ON r.detail_id = pod.id
                    LEFT JOIN suppliers s ON po.supplier_id = s.id
                    LEFT JOIN products p ON r.product_id = p.id
                    WHERE 1=1
                """
                params = []
                if status and status != "Todos":
                    query += " AND r.status = ?"
                    params.append(status)
                if order_id:
                    query += " AND r.order_id = ?"
                    params.append(order_id)
                if purchase_type and purchase_type != "Todas":
                    query += " AND po.purchase_type = ?"
                    params.append(purchase_type)
                query += " ORDER BY r.created_at DESC, r.id DESC"
                cursor.execute(query, params)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener reembolsos: {e}")
            return []

    def confirm_purchase_refund(self, refund_id, refund_method=None, bank_or_account="", reference="", notes=""):
        """
        Confirma la devolución efectiva del dinero de un reembolso que estaba 'Pendiente de reembolso'.
        Evita duplicar confirmaciones si ya fue marcado como 'Reembolsado'.
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT status, refund_amount, order_id FROM purchase_refunds WHERE id = ?", (refund_id,))
                row = cursor.fetchone()
                if not row:
                    return False, "Reembolso no encontrado."
                current_status, amount, order_id = row
                if current_status == 'Reembolsado':
                    return False, "Este reembolso ya fue confirmado previamente."
                if current_status != 'Pendiente de reembolso':
                    return False, f"El reembolso tiene estado '{current_status}' y no puede confirmarse como efectivo recibido."

                cursor.execute("""
                    UPDATE purchase_refunds
                    SET status = 'Reembolsado',
                        refund_method = COALESCE(?, refund_method),
                        bank_or_account = CASE WHEN ? != '' THEN ? ELSE bank_or_account END,
                        reference = CASE WHEN ? != '' THEN ? ELSE reference END,
                        notes = CASE WHEN ? != '' THEN ? ELSE notes END,
                        confirmed_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                """, (refund_method, bank_or_account, bank_or_account, reference, reference, notes, notes, refund_id))
                conn.commit()
                return True, "Reembolso confirmado correctamente como dinero devuelto."
        except sqlite3.Error as e:
            print(f"Error al confirmar reembolso: {e}")
            return False, str(e)

    def return_received_purchase_items(
        self,
        order_id,
        return_items,
        refund_mode="immediate",
        refund_method=None,
        bank_or_account="",
        notes="",
        add_to_open_caja=False
    ):
        """
        Devolución post-compra de productos físicos o ya recibidos a proveedor.
        return_items: Lista de dicts [{'detail_id': int, 'return_qty': int}]
        refund_mode:
          - 'immediate': Registra el reembolso como 'Reembolsado' (dinero ya devuelto por el proveedor).
          - 'pending': Registra el reembolso como 'Pendiente de reembolso' (para confirmar después en Finanzas).
        Efectos atómicos:
          1. Valida que return_qty <= received_quantity y return_qty <= products.current_stock.
          2. Descuenta return_qty de products.current_stock y de los lotes FIFO en inventory_batches.
          3. Actualiza purchase_order_details (disminuye received_quantity, incrementa rejected_quantity).
          4. Registra bitácora en purchase_order_receptions.
          5. Ajusta Finanzas:
             - Si existe cuenta por pagar con saldo insoluto, descuenta primero de la deuda ('Aplicado a deuda').
             - Por la parte ya pagada, registra el reembolso en purchase_refunds ('Reembolsado' o 'Pendiente de reembolso').
             - Si refund_mode == 'immediate' y add_to_open_caja=True con caja abierta, registra movimiento de ingreso en caja.
          6. Actualiza el estado de la orden en purchase_orders.
        Retorna: (bool, str, dict) -> (éxito, mensaje, resumen)
        """
        if not return_items:
            return False, "No se seleccionaron productos para devolver.", {}

        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT status, payment_method, order_number, total FROM purchase_orders WHERE id = ?",
                    (order_id,)
                )
                po_row = cursor.fetchone()
                if not po_row:
                    return False, f"No se encontró la orden de compra #{order_id}.", {}

                po_status, po_payment_method, po_number, po_total = po_row
                if po_status in ("Cancelada", "Cancelado"):
                    return False, "No se pueden devolver productos de una orden cancelada.", {}

                effective_method = refund_method or po_payment_method or "Efectivo"
                total_units_returned = 0
                total_refund_amount = 0.0
                total_debt_adjusted = 0.0
                total_cash_refunded = 0.0
                total_pending_refund = 0.0

                # 1. Validación previa de todos los renglones antes de modificar
                validated_rows = []
                for item in return_items:
                    detail_id = int(item.get("detail_id", 0))
                    ret_qty = int(item.get("return_qty", 0))
                    if ret_qty <= 0:
                        continue

                    cursor.execute("""
                        SELECT pod.product_id, p.name, p.sku, p.current_stock,
                               pod.ordered_quantity, IFNULL(pod.received_quantity, 0),
                               IFNULL(pod.rejected_quantity, 0), pod.actual_unit_cost
                        FROM purchase_order_details pod
                        JOIN products p ON pod.product_id = p.id
                        WHERE pod.id = ? AND pod.order_id = ?
                    """, (detail_id, order_id))
                    d_row = cursor.fetchone()
                    if not d_row:
                        return False, f"El detalle #{detail_id} no pertenece a la orden #{order_id}.", {}

                    p_id, p_name, p_sku, cur_stock, ord_qty, rec_qty, rej_qty, act_cost = d_row
                    cur_stock = int(cur_stock or 0)
                    rec_qty = int(rec_qty or 0)
                    rej_qty = int(rej_qty or 0)
                    act_cost = float(act_cost or 0.0)

                    if ret_qty > rec_qty:
                        return (
                            False,
                            f"No puede devolver {ret_qty} unidades de '{p_name}' porque solo hay {rec_qty} unidades recibidas en esta compra.",
                            {}
                        )
                    if ret_qty > cur_stock:
                        return (
                            False,
                            f"Stock insuficiente en inventario para '{p_name}': intenta devolver {ret_qty} unidades, pero solo hay {cur_stock} disponibles en existencia.",
                            {}
                        )

                    validated_rows.append({
                        "detail_id": detail_id,
                        "product_id": p_id,
                        "product_name": p_name,
                        "sku": p_sku,
                        "current_stock": cur_stock,
                        "ordered_qty": int(ord_qty or 0),
                        "received_qty": rec_qty,
                        "rejected_qty": rej_qty,
                        "actual_unit_cost": act_cost,
                        "return_qty": ret_qty
                    })

                if not validated_rows:
                    return False, "Ingrese una cantidad a devolver mayor a 0 en al menos un producto.", {}

                from datetime import datetime
                now_local = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

                # 2. Procesar devolución de inventario, lotes FIFO y finanzas
                for v in validated_rows:
                    detail_id = v["detail_id"]
                    p_id = v["product_id"]
                    ret_qty = v["return_qty"]
                    rec_qty = v["received_qty"]
                    rej_qty = v["rejected_qty"]
                    act_cost = v["actual_unit_cost"]

                    # 2.1 Descontar de existencias del producto
                    cursor.execute(
                        "UPDATE products SET current_stock = current_stock - ? WHERE id = ?",
                        (ret_qty, p_id)
                    )

                    # 2.2 Descontar de lotes FIFO (priorizando el lote de este detail_id)
                    rem_to_deduct = ret_qty
                    last_batch_id = None
                    cursor.execute("""
                        SELECT id, remaining_quantity
                        FROM inventory_batches
                        WHERE order_detail_id = ? AND remaining_quantity > 0
                        ORDER BY id DESC
                    """, (detail_id,))
                    specific_batches = cursor.fetchall()
                    for b_id, b_rem in specific_batches:
                        if rem_to_deduct <= 0:
                            break
                        take = min(rem_to_deduct, int(b_rem or 0))
                        if take > 0:
                            cursor.execute(
                                "UPDATE inventory_batches SET remaining_quantity = remaining_quantity - ? WHERE id = ?",
                                (take, b_id)
                            )
                            rem_to_deduct -= take
                            last_batch_id = b_id

                    if rem_to_deduct > 0:
                        cursor.execute("""
                            SELECT id, remaining_quantity
                            FROM inventory_batches
                            WHERE product_id = ? AND remaining_quantity > 0
                            ORDER BY id DESC
                        """, (p_id,))
                        fallback_batches = cursor.fetchall()
                        for b_id, b_rem in fallback_batches:
                            if rem_to_deduct <= 0:
                                break
                            take = min(rem_to_deduct, int(b_rem or 0))
                            if take > 0:
                                cursor.execute(
                                    "UPDATE inventory_batches SET remaining_quantity = remaining_quantity - ? WHERE id = ?",
                                    (take, b_id)
                                )
                                rem_to_deduct -= take
                                last_batch_id = b_id

                    # 2.3 Actualizar purchase_order_details
                    new_rec = rec_qty - ret_qty
                    new_rej = rej_qty + ret_qty
                    new_item_status = "Devuelto a proveedor" if new_rec == 0 else "Parcialmente recibido"

                    cursor.execute("""
                        UPDATE purchase_order_details
                        SET received_quantity = ?,
                            rejected_quantity = ?,
                            item_status = ?
                        WHERE id = ?
                    """, (new_rec, new_rej, new_item_status, detail_id))

                    # 2.4 Bitácora en purchase_order_receptions
                    note_text = f"Devolución a proveedor ({ret_qty} u.): {notes}".strip(": ")
                    cursor.execute("""
                        INSERT INTO purchase_order_receptions (
                            order_id, detail_id, product_id, received_qty, rejected_qty,
                            item_status, batch_id, notes
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (order_id, detail_id, p_id, -ret_qty, ret_qty, "Devuelto a proveedor", last_batch_id, note_text))

                    # 2.5 Ajuste Financiero
                    refund_amount = round(ret_qty * act_cost, 2)
                    total_units_returned += ret_qty
                    total_refund_amount = round(total_refund_amount + refund_amount, 2)
                    ref_code = f"{po_number or f'PO-{order_id}'}-DEV-{detail_id}"

                    if refund_amount > 0:
                        cursor.execute("""
                            SELECT id, total_amount, amount_paid, status
                            FROM accounts_payable
                            WHERE (order_id = ? OR description LIKE ?)
                            ORDER BY id DESC LIMIT 1
                        """, (order_id, f"Orden de Compra {order_id}%"))
                        ap_row = cursor.fetchone()

                        remaining_refund_to_process = refund_amount

                        # Si hay saldo insoluto en cuentas por pagar, reducir primero la deuda
                        if ap_row and ap_row[3] in ("Pendiente", "Pago parcial"):
                            ap_id, ap_total, ap_paid, ap_st = ap_row
                            unpaid_balance = max(0.0, round(float(ap_total or 0.0) - float(ap_paid or 0.0), 2))
                            if unpaid_balance > 0.005:
                                debt_reduction = min(unpaid_balance, remaining_refund_to_process)
                                new_ap_total = max(float(ap_paid or 0.0), round(float(ap_total or 0.0) - debt_reduction, 2))
                                if new_ap_total <= 0.005 and float(ap_paid or 0.0) <= 0.005:
                                    new_ap_st = "Cancelado"
                                elif float(ap_paid or 0.0) >= new_ap_total - 0.005 and new_ap_total > 0:
                                    new_ap_st = "Pagado"
                                elif float(ap_paid or 0.0) > 0.005:
                                    new_ap_st = "Pago parcial"
                                else:
                                    new_ap_st = "Pendiente"

                                cursor.execute("""
                                    UPDATE accounts_payable
                                    SET total_amount = ?, status = ?
                                    WHERE id = ?
                                """, (new_ap_total, new_ap_st, ap_id))

                                cursor.execute("""
                                    INSERT INTO purchase_refunds (
                                        order_id, detail_id, product_id, refund_amount, status,
                                        refund_method, bank_or_account, reference, notes, created_at, confirmed_at
                                    ) VALUES (?, ?, ?, ?, 'Aplicado a deuda', 'Descuento en Cuenta por Pagar', ?, ?, ?, ?, ?)
                                """, (
                                    order_id, detail_id, p_id, debt_reduction,
                                    bank_or_account, ref_code,
                                    f"Devolución física descontada de deuda AP-{ap_id}. {notes}".strip(),
                                    now_local, now_local
                                ))
                                total_debt_adjusted = round(total_debt_adjusted + debt_reduction, 2)
                                remaining_refund_to_process = round(remaining_refund_to_process - debt_reduction, 2)

                        # Si queda monto por reembolsar (porque ya había sido pagado en Efectivo, Tarjeta o abono)
                        if remaining_refund_to_process > 0.005:
                            if refund_mode == "immediate":
                                cursor.execute("""
                                    INSERT INTO purchase_refunds (
                                        order_id, detail_id, product_id, refund_amount, status,
                                        refund_method, bank_or_account, reference, notes, created_at, confirmed_at
                                    ) VALUES (?, ?, ?, ?, 'Reembolsado', ?, ?, ?, ?, ?, ?)
                                """, (
                                    order_id, detail_id, p_id, remaining_refund_to_process,
                                    effective_method, bank_or_account, ref_code,
                                    notes or "Devolución física a proveedor con reembolso inmediato",
                                    now_local, now_local
                                ))
                                total_cash_refunded = round(total_cash_refunded + remaining_refund_to_process, 2)
                            else:
                                cursor.execute("""
                                    INSERT INTO purchase_refunds (
                                        order_id, detail_id, product_id, refund_amount, status,
                                        refund_method, bank_or_account, reference, notes, created_at
                                    ) VALUES (?, ?, ?, ?, 'Pendiente de reembolso', ?, ?, ?, ?, ?)
                                """, (
                                    order_id, detail_id, p_id, remaining_refund_to_process,
                                    effective_method, bank_or_account, ref_code,
                                    notes or "Devolución física a proveedor pendiente de reembolso",
                                    now_local
                                ))
                                total_pending_refund = round(total_pending_refund + remaining_refund_to_process, 2)

                # 3. Si hubo reembolso inmediato en efectivo y se solicitó ingresar a Caja Abierta
                if add_to_open_caja and total_cash_refunded > 0.005:
                    cursor.execute("SELECT id FROM cajas WHERE estado = 'abierta' ORDER BY id DESC LIMIT 1")
                    open_caja_row = cursor.fetchone()
                    if open_caja_row:
                        caja_id = open_caja_row[0]
                        cursor.execute("""
                            INSERT INTO movimientos_caja (caja_id, tipo, monto, motivo)
                            VALUES (?, 'ingreso', ?, ?)
                        """, (
                            caja_id,
                            total_cash_refunded,
                            f"Reembolso de proveedor por devolución Orden #{po_number or order_id}"
                        ))

                # 4. Recalcular estado global de la orden
                cursor.execute("""
                    SELECT SUM(ordered_quantity), SUM(IFNULL(received_quantity, 0)), SUM(IFNULL(rejected_quantity, 0))
                    FROM purchase_order_details
                    WHERE order_id = ?
                """, (order_id,))
                agg = cursor.fetchone()
                tot_ord = int(agg[0] or 0)
                tot_rec = int(agg[1] or 0)
                tot_rej = int(agg[2] or 0)

                if tot_rec == 0 and tot_rej > 0:
                    overall_status = "Rechazada / Devuelta"
                elif tot_rec > 0 and tot_rec < tot_ord:
                    overall_status = "Parcialmente recibido"
                elif tot_rec >= tot_ord and tot_ord > 0:
                    overall_status = "Recibida"
                else:
                    overall_status = po_status

                cursor.execute("UPDATE purchase_orders SET status = ? WHERE id = ?", (overall_status, order_id))
                conn.commit()

                summary = {
                    "order_id": order_id,
                    "new_order_status": overall_status,
                    "units_returned": total_units_returned,
                    "total_refund_amount": total_refund_amount,
                    "debt_adjusted": total_debt_adjusted,
                    "cash_refunded": total_cash_refunded,
                    "pending_refund": total_pending_refund
                }
                return True, "Devolución registrada correctamente en inventario y finanzas.", summary
        except Exception as e:
            print(f"Error en return_received_purchase_items: {e}")
            return False, f"Error al procesar la devolución: {e}", {}

    def get_financial_refund_summary(self, start_date=None, end_date=None):
        """
        Distingue claramente entre:
        - Dinero efectivamente pagado (neto de reembolsos ya devueltos)
        - Pendiente de reembolso (NO contabilizado como dinero recibido)
        - Dinero reembolsado (confirmado)
        - Aplicado a deuda
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                date_cond_exp = " AND date(date) BETWEEN date(?) AND date(?)" if (start_date and end_date) else ""
                date_cond_ap = " AND date(created_at) BETWEEN date(?) AND date(?)" if (start_date and end_date) else ""
                date_cond_ref = " AND date(created_at) BETWEEN date(?) AND date(?)" if (start_date and end_date) else ""
                params = [start_date, end_date] if (start_date and end_date) else []

                cursor.execute(f"SELECT IFNULL(SUM(amount), 0) FROM expenses WHERE is_paid = 1 AND IFNULL(status, 'Pagado') != 'Cancelado'{date_cond_exp}", params)
                paid_expenses = float(cursor.fetchone()[0] or 0.0)

                cursor.execute(f"SELECT IFNULL(SUM(amount_paid), 0) FROM accounts_payable WHERE IFNULL(status, 'Pendiente') != 'Cancelado'{date_cond_ap}", params)
                paid_ap = float(cursor.fetchone()[0] or 0.0)

                date_cond_ccp = " AND date(payment_date) BETWEEN date(?) AND date(?)" if (start_date and end_date) else ""
                cursor.execute(f"SELECT IFNULL(SUM(amount), 0) FROM credit_card_payments WHERE IFNULL(status, 'Aplicado') != 'Cancelado'{date_cond_ccp}", params)
                paid_cc_global = float(cursor.fetchone()[0] or 0.0)

                cursor.execute(f"SELECT IFNULL(SUM(refund_amount), 0) FROM purchase_refunds WHERE status = 'Pendiente de reembolso'{date_cond_ref}", params)
                pending_refund = float(cursor.fetchone()[0] or 0.0)

                cursor.execute(f"SELECT IFNULL(SUM(refund_amount), 0) FROM purchase_refunds WHERE status = 'Reembolsado'{date_cond_ref}", params)
                refunded_money = float(cursor.fetchone()[0] or 0.0)

                cursor.execute(f"SELECT IFNULL(SUM(refund_amount), 0) FROM purchase_refunds WHERE status = 'Aplicado a deuda'{date_cond_ref}", params)
                applied_debt = float(cursor.fetchone()[0] or 0.0)

                gross_paid = round(paid_expenses + paid_ap + paid_cc_global, 2)
                effectively_paid = round(max(0.0, gross_paid - refunded_money), 2)
                return {
                    'gross_paid': gross_paid,
                    'effectively_paid': effectively_paid,
                    'pending_refund': round(pending_refund, 2),
                    'refunded_money': round(refunded_money, 2),
                    'applied_to_debt': round(applied_debt, 2)
                }
        except sqlite3.Error as e:
            print(f"Error al calcular resumen financiero de reembolsos: {e}")
            return {
                'gross_paid': 0.0,
                'effectively_paid': 0.0,
                'pending_refund': 0.0,
                'refunded_money': 0.0,
                'applied_to_debt': 0.0
            }

    def delete_purchase_order(self, order_id):
        """Elimina una orden de compra, sus detalles y sus registros financieros asociados. Útil para rollbacks atómicos."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM purchase_order_receptions WHERE order_id = ?", (order_id,))
                cursor.execute("DELETE FROM purchase_refunds WHERE order_id = ?", (order_id,))
                cursor.execute("DELETE FROM purchase_order_details WHERE order_id = ?", (order_id,))
                cursor.execute("DELETE FROM purchase_orders WHERE id = ?", (order_id,))
                cursor.execute("DELETE FROM accounts_payable WHERE order_id = ? OR description LIKE ?", (order_id, f"Orden de Compra {order_id}%",))
                cursor.execute("DELETE FROM expenses WHERE description LIKE ?", (f"%Orden de Compra {order_id}%",))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al eliminar orden de compra: {e}")
            return False

    def add_purchase(self, product_id, qty, unit_cost, supplier_id, payment_method, buyer_tag, 
                     origin_state=None, tax_percentage=0, new_selling_price=None,
                     purchase_type='Física', delivery_date=None, delivery_status='Entregado',
                     shipping_cost=0.0, is_return=False, card_name=None, is_paid=True, due_date=None):
        """
        Registra una compra, actualiza el stock y opcionalmente el precio de venta del producto.
        El costo total incluye el impuesto aplicado.
        """
        # Calcular costo total con impuesto. El costo de envío no afecta el costo unitario para la venta.
        base_cost = qty * unit_cost
        tax_amount = base_cost * (tax_percentage / 100.0)
        total_cost_with_tax = base_cost + tax_amount
        total_debt_or_expense = total_cost_with_tax + shipping_cost
        # Costo unitario real sin envío
        actual_unit_cost = (total_cost_with_tax / qty) if qty > 0 else unit_cost

        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                # 1. Insertar compra
                cursor.execute("""
                    INSERT INTO purchases (
                        product_id, quantity, unit_cost, total_cost, supplier_id, 
                        payment_method, buyer_tag, is_return, card_name, is_paid, 
                        due_date, origin_state, tax_percentage, purchase_type, delivery_date, delivery_status, shipping_cost
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (product_id, qty, actual_unit_cost, total_cost_with_tax, supplier_id, 
                      payment_method, buyer_tag, is_return, card_name, is_paid, 
                      due_date, origin_state, tax_percentage, purchase_type, delivery_date, delivery_status, shipping_cost))
                
                # 2. Actualizar stock
                if delivery_status != 'Pendiente':
                    stock_change = -qty if is_return else qty
                    cursor.execute("UPDATE products SET current_stock = current_stock + ? WHERE id = ?", 
                                   (stock_change, product_id))
                
                # 3. Actualizar impuesto y opcionalmente precio de venta (FASE H: NO sobrescribir costo)
                if not is_return:
                    if new_selling_price is not None:
                        # Se cambia por acción explícita
                        cursor.execute("UPDATE products SET tax_percentage = ?, selling_price = ? WHERE id = ?", 
                                       (tax_percentage, new_selling_price, product_id))
                    else:
                        cursor.execute("UPDATE products SET tax_percentage = ? WHERE id = ?", 
                                       (tax_percentage, product_id))

                    # 4. Integrar con Finanzas (Gastos / Cuentas por Pagar)
                    cursor.execute("SELECT name FROM suppliers WHERE id = ?", (supplier_id,))
                    supp_row = cursor.fetchone()
                    supplier_name = supp_row[0] if supp_row else f"Proveedor {supplier_id}"

                    desc_extra = f" - Tarjeta: {card_name}" if card_name else ""
                    if is_paid:
                        cursor.execute("""
                            INSERT INTO expenses (category, description, amount, payment_method, tax_included, is_paid)
                            VALUES (?, ?, ?, ?, ?, ?)
                        """, ("Compra de Inventario", f"Compra a {supplier_name}{desc_extra}", total_debt_or_expense, payment_method, int(tax_percentage > 0), 1))
                    else:
                        cursor.execute("""
                            INSERT INTO accounts_payable (provider_name, description, total_amount, due_date, status, payment_method, card_name, shipping_cost, purchase_type)
                            VALUES (?, ?, ?, ?, 'Pendiente', ?, ?, ?, ?)
                        """, (supplier_name, "Compra de Inventario", total_debt_or_expense, due_date, payment_method, card_name, shipping_cost, purchase_type))
                
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al registrar compra: {e}")
            return False



    def add_combo_purchase(self, combo_name, total_cost, distribution_method, items, 
                           supplier_id, payment_method, buyer_tag, origin_state, 
                           purchase_type, delivery_date, delivery_status, shipping_cost=0.0):
        """
        Registra una compra tipo combo exclusivamente con cálculo manual de costos.
        Conserva intacto el costo original/histórico registrado en inventario (products.cost_price).
        items es una lista de diccionarios:
        [{'product_id': id, 'quantity': q, 'unit_cost': c, 'new_selling_price': sp}]
        """
        import uuid
        combo_ref = str(uuid.uuid4())
        distribution_method = "Manual ($)"
        
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                calc_total = sum(it['quantity'] * it['unit_cost'] for it in items)
                base_total = total_cost if total_cost > 0 else calc_total
                for item in items:
                    p_id = item['product_id']
                    qty = item['quantity']
                    u_cost = item['unit_cost']
                    total_p_cost = qty * u_cost
                    n_price = item.get('new_selling_price')
                    # Allocate shipping cost proportionally for the total, but keep unit cost unchanged
                    weight = (total_p_cost / base_total) if base_total > 0 else (1.0 / len(items) if items else 1.0)
                    allocated_shipping = shipping_cost * weight
                    actual_u_cost = u_cost
                    actual_total_p_cost = total_p_cost + allocated_shipping

                    cursor.execute("""
                        INSERT INTO purchases (
                            product_id, quantity, unit_cost, total_cost, supplier_id, 
                            payment_method, buyer_tag, is_return, origin_state,
                            purchase_type, delivery_date, delivery_status,
                            combo_reference, combo_name, distribution_method, shipping_cost
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (p_id, qty, actual_u_cost, actual_total_p_cost, supplier_id, payment_method, 
                          buyer_tag, 0, origin_state, purchase_type, delivery_date, 
                          delivery_status, combo_ref, combo_name, distribution_method, allocated_shipping))
                    
                    # Stock y Lote FIFO si se entrega inmediatamente
                    if delivery_status != 'Pendiente':
                        cursor.execute("UPDATE products SET current_stock = current_stock + ? WHERE id = ?", (qty, p_id))
                        cursor.execute("""
                            INSERT INTO inventory_batches (
                                product_id, order_detail_id, quantity, remaining_quantity,
                                actual_unit_cost, condition
                            ) VALUES (?, NULL, ?, ?, ?, ?)
                        """, (p_id, qty, qty, actual_u_cost, f"Combo: {combo_name}"))
                    
                    # Regla Módulo A: NO alterar el costo de compra registrado en inventario (products.cost_price)
                    # al armar paquetes. Solo actualizar precio de venta si se indicó explícitamente.
                    if n_price is not None and str(n_price).strip() != "":
                        try:
                            price_val = float(n_price)
                            if price_val > 0:
                                cursor.execute("UPDATE products SET selling_price = ? WHERE id = ?", (price_val, p_id))
                        except ValueError:
                            pass
                        
                # Integrar con Finanzas (Gastos / Cuentas por Pagar)
                cursor.execute("SELECT name FROM suppliers WHERE id = ?", (supplier_id,))
                supp_row = cursor.fetchone()
                supplier_name = supp_row[0] if supp_row else f"Proveedor {supplier_id}"
                
                is_credit = ("crédito" in str(payment_method).lower() or "credito" in str(payment_method).lower()) and "tarjeta" not in str(payment_method).lower()

                if not is_credit:
                    cursor.execute("""
                        INSERT INTO expenses (category, description, amount, payment_method, tax_included, is_paid)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, ("Compra de Inventario (Combo)", f"Combo '{combo_name}' a {supplier_name}", base_total + shipping_cost, payment_method, 0, 1))
                else:
                    cursor.execute("""
                        INSERT INTO accounts_payable (provider_name, description, total_amount, due_date, status, payment_method, shipping_cost, purchase_type)
                        VALUES (?, ?, ?, ?, 'Pendiente', ?, ?, ?)
                    """, (supplier_name, f"Combo '{combo_name}'", base_total + shipping_cost, delivery_date, payment_method, shipping_cost, purchase_type))

                conn.commit()
                return combo_ref
        except sqlite3.Error as e:
            print(f"Error al registrar compra combo: {e}")
            return None

    def get_pending_orders(self):
        """Obtiene detalles de los productos pendientes de recibir desde órdenes 'En Línea'."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT 
                        IFNULL(pod.combo_name, pr.name) as product_name,
                        (pod.ordered_quantity - pod.received_quantity) as pending_qty,
                        s.name as supplier,
                        po.date as order_date,
                        pod.actual_unit_cost as cost,
                        po.order_number,
                        po.tracking_number,
                        po.estimated_delivery_date
                    FROM purchase_order_details pod
                    JOIN purchase_orders po ON pod.order_id = po.id
                    JOIN products pr ON pod.product_id = pr.id
                    JOIN suppliers s ON po.supplier_id = s.id
                    WHERE po.status = 'Pendiente de recibir' AND po.purchase_type = 'En Línea'
                    ORDER BY po.date ASC
                """)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener productos pendientes: {e}")
            return []

    def receive_purchase(self, purchase_id):
        """Marca una orden pendiente como entregada y suma el stock."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                # 1. Obtener detalles
                cursor.execute("SELECT product_id, quantity, delivery_status FROM purchases WHERE id = ?", (purchase_id,))
                row = cursor.fetchone()
                if not row or row[2] != 'Pendiente':
                    return False
                
                product_id, quantity, _ = row
                
                # 2. Marcar como entregado
                cursor.execute("UPDATE purchases SET delivery_status = 'Entregado' WHERE id = ?", (purchase_id,))
                
                # 3. Sumar el stock físicamente
                cursor.execute("UPDATE products SET current_stock = current_stock + ? WHERE id = ?", (quantity, product_id))
                
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al recibir compra: {e}")
            return False

    def add_sale(
        self,
        total_amount,
        payment_method,
        items,
        caja_id=None,
        notes=None,
        customer_id=None,
        discount=0.0,
        tax_mode="NO_TAX",
        tax_config_id=None,
        branch_name="Sucursal Principal",
        exemption_reason="",
        certificate_reference="",
        authorized_by="Administrador"
    ):
        """
        Registra una venta completa de manera atómica junto con sus registros fiscales (Sales Tax).
        items: Lista de tuplas (product_id, quantity, price)
        Si tax_mode == 'TAX':
          - Calcula con precisión Decimal cada componente fiscal activo de la configuración fiscal vigente.
          - Guarda el snapshot inmutable en sale_tax_details.
          - Incrementa la obligación en Sales Tax Payable (sin mezclar el impuesto como ganancia).
        Si tax_mode == 'NO_TAX':
          - Guarda el registro de exención / motivo en tax_exemptions cuando corresponda.
        """
        try:
            from decimal import Decimal, ROUND_HALF_UP
            tax_mode = "TAX" if str(tax_mode).upper() == "TAX" else "NO_TAX"

            # Calcular impuestos antes de abrir la transacción de escritura o usando el motor Decimal
            tax_calc = self.calculate_sale_taxes(
                items=items,
                discount=discount,
                tax_mode=tax_mode,
                config_id=tax_config_id,
                branch_name=branch_name
            )
            if tax_mode == "TAX" and not tax_calc.get("has_active_config"):
                raise ValueError("No existe una configuración fiscal activa para aplicar TAX.")

            subtotal_net = float(tax_calc["subtotal_amount"])
            tax_total = float(tax_calc["total_tax"])
            computed_total = float(tax_calc["total_amount"])
            effective_cfg_id = tax_calc.get("configuration_id")
            tax_breakdown = tax_calc.get("tax_breakdown", [])

            # Si se llamó con tax_mode='TAX', el total cobrado incluye los impuestos calculados;
            # si se llamó con código legado sin impuestos, conserva compatibilidad con total_amount pasado
            final_total = computed_total if (tax_mode == "TAX" or total_amount is None) else float(total_amount)
            final_subtotal = subtotal_net if (tax_mode == "TAX" or subtotal_net > 0) else final_total

            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                # 1. Generar ticket secuencial sin colisión
                cursor.execute("SELECT seq FROM sqlite_sequence WHERE name='sales'")
                seq_row = cursor.fetchone()
                seq_val = int(seq_row[0] or 0) if seq_row else 0
                cursor.execute("SELECT IFNULL(MAX(id), 0) FROM sales")
                max_id_val = int(cursor.fetchone()[0] or 0)
                next_id = max(seq_val, max_id_val) + 1
                while True:
                    ticket_number = f"TK-{next_id:06d}"
                    cursor.execute("SELECT 1 FROM sales WHERE ticket_number = ?", (ticket_number,))
                    if not cursor.fetchone():
                        break
                    next_id += 1
                
                # 2. Insertar venta principal con desglose de subtotal e impuesto
                cursor.execute("""
                    INSERT INTO sales (
                        ticket_number, subtotal_amount, tax_amount, total_amount,
                        payment_method, caja_id, notes, customer_id, discount_applied,
                        status, tax_mode, tax_config_id, branch_name
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'completada', ?, ?, ?)
                """, (
                    ticket_number, final_subtotal, tax_total, final_total,
                    payment_method, caja_id, notes, customer_id, discount,
                    tax_mode, effective_cfg_id, branch_name
                ))
                sale_id = cursor.lastrowid
                
                # 3. Insertar detalles y actualizar stock (Lógica FIFO)
                for p_id, qty, price in items:
                    cursor.execute("SELECT IFNULL(cost_price, 0.0), IFNULL(tax_percentage, 0.0) FROM products WHERE id = ?", (p_id,))
                    p_row = cursor.fetchone()
                    default_cost = float(p_row[0] or 0.0) * (1.0 + float(p_row[1] or 0.0) / 100.0) if p_row else 0.0
                    
                    qty_needed = qty
                    total_cost = 0.0
                    
                    cursor.execute("SELECT id, remaining_quantity, IFNULL(actual_unit_cost, 0.0) FROM inventory_batches WHERE product_id = ? AND remaining_quantity > 0 ORDER BY received_date ASC", (p_id,))
                    batches = cursor.fetchall()
                    
                    for b_id, b_qty, b_cost in batches:
                        if qty_needed <= 0:
                            break
                        if b_qty >= qty_needed:
                            cursor.execute("UPDATE inventory_batches SET remaining_quantity = remaining_quantity - ? WHERE id = ?", (qty_needed, b_id))
                            total_cost += (qty_needed * b_cost)
                            qty_needed = 0
                        else:
                            cursor.execute("UPDATE inventory_batches SET remaining_quantity = 0 WHERE id = ?", (b_id,))
                            total_cost += (b_qty * b_cost)
                            qty_needed -= b_qty
                            
                    if qty_needed > 0:
                        total_cost += (qty_needed * default_cost)
                        
                    unit_cost_at_sale = (total_cost / qty) if qty > 0 else default_cost

                    cursor.execute("""
                        INSERT INTO sale_details (sale_id, product_id, quantity, price_at_sale, unit_cost_at_sale)
                        VALUES (?, ?, ?, ?, ?)
                    """, (sale_id, p_id, qty, price, unit_cost_at_sale))
                    
                    cursor.execute("""
                        UPDATE products SET current_stock = current_stock - ? WHERE id = ?
                    """, (qty, p_id))

                # 4. Guardar snapshot inmutable de cada componente fiscal en sale_tax_details
                if tax_mode == "TAX":
                    if tax_total > 0 and not tax_breakdown:
                        raise sqlite3.IntegrityError("No se permite registrar una venta con impuesto calculado sin desglose contable.")
                    for tb in tax_breakdown:
                        cursor.execute("""
                            INSERT INTO sale_tax_details (
                                sale_id, configuration_id, tax_rate_id, tax_name_snapshot,
                                tax_type_snapshot, jurisdiction_snapshot, state_snapshot,
                                county_snapshot, city_snapshot, rate_snapshot,
                                calculation_type_snapshot, taxable_amount, tax_amount, is_reversed
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                        """, (
                            sale_id,
                            effective_cfg_id,
                            tb.get("tax_rate_id"),
                            tb["tax_name"],
                            tb["tax_type"],
                            tb["jurisdiction"],
                            tb.get("state", ""),
                            tb.get("county", ""),
                            tb.get("city", ""),
                            tb["rate"],
                            tb.get("calculation_type", "Additive"),
                            tb["taxable_amount"],
                            tb["tax_amount"]
                        ))
                else:
                    # Venta NO_TAX: registrar motivo de exención si se indicó o si existe configuración fiscal activa
                    if exemption_reason or certificate_reference or tax_calc.get("has_active_config"):
                        cursor.execute("""
                            INSERT INTO tax_exemptions (
                                sale_id, exemption_reason, certificate_reference, authorized_by, notes
                            ) VALUES (?, ?, ?, ?, ?)
                        """, (
                            sale_id,
                            exemption_reason or "Exempt Sale",
                            certificate_reference or "",
                            authorized_by or "Administrador",
                            notes or ""
                        ))
                
                conn.commit()
                return ticket_number
        except Exception as e:
            print(f"Error al registrar venta: {e}")
            return None

    def cancel_sale(self, ticket_number, reason="Cancelación de venta"):
        """
        Anula un ticket de venta de manera transaccional:
        1. Valida que el ticket exista y no esté previamente cancelado.
        2. Reintegra el stock a products.current_stock.
        3. Crea lotes de restitución en inventory_batches para preservar la integridad FIFO.
        4. Si la venta fue cobrada en Efectivo:
           - Si pertenece a una caja ABIERTA actual: al marcar status='cancelada',
             get_caja_totals() la excluye automáticamente.
           - Si pertenece a una caja ya cerrada Y hay una caja abierta actualmente:
             registra un movimiento de retiro en la caja abierta actual por concepto de reembolso.
        5. Actualiza sales.status = 'cancelada' y registra motivo en notes.
        Retorna (True, mensaje) o (False, mensaje).
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT s.id, s.total_amount, s.payment_method, s.caja_id, IFNULL(s.status, 'completada'),
                           s.notes, IFNULL(c.name, 'Mostrador'),
                           IFNULL(s.subtotal_amount, s.total_amount - IFNULL(s.tax_amount, 0.0)),
                           IFNULL(s.discount_applied, 0.0), IFNULL(s.tax_amount, 0.0)
                    FROM sales s
                    LEFT JOIN customers c ON s.customer_id = c.id
                    WHERE s.ticket_number = ?
                """, (str(ticket_number).strip(),))
                sale = cursor.fetchone()
                if not sale:
                    return False, f"Ticket '{ticket_number}' no encontrado en el sistema."

                sale_id, total_amount, payment_method, sale_caja_id, status, notes, cust_name, sub_amt, disc_amt, tax_amt = sale
                if status == 'cancelada':
                    return False, f"El ticket '{ticket_number}' ya se encuentra cancelado."

                # 1. Obtener detalles de la venta (incluyendo SKU y nombre para bitácora histórica de devoluciones)
                cursor.execute("""
                    SELECT sd.product_id, sd.quantity, sd.unit_cost_at_sale, sd.price_at_sale,
                           IFNULL(p.sku, ''), p.name
                    FROM sale_details sd
                    JOIN products p ON sd.product_id = p.id
                    WHERE sd.sale_id = ?
                """, (sale_id,))
                details = cursor.fetchall()

                # 2. Reintegrar stock y reinsertar lote FIFO
                active_returned_items = []
                for p_id, qty, cost, price_sale, p_sku, p_name in details:
                    if int(qty or 0) <= 0:
                        continue
                    active_returned_items.append((p_id, p_sku, p_name, int(qty), float(price_sale or 0.0)))
                    cursor.execute("""
                        UPDATE products 
                        SET current_stock = current_stock + ? 
                        WHERE id = ?
                    """, (qty, p_id))

                    cursor.execute("""
                        INSERT INTO inventory_batches (
                            product_id, quantity, remaining_quantity, 
                            actual_unit_cost, received_date, condition
                        ) VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP, ?)
                    """, (p_id, qty, qty, cost, f"Devolución Ticket #{ticket_number}"))

                # 3. Ajuste de efectivo en caja si aplica
                active_caja_id = sale_caja_id
                if payment_method in ('Efectivo', 'Cash'):
                    cursor.execute("SELECT id FROM cajas WHERE estado = 'abierta' LIMIT 1")
                    open_caja = cursor.fetchone()
                    if open_caja:
                        active_caja_id = open_caja[0]
                    if open_caja and sale_caja_id != open_caja[0]:
                        # Reembolso de caja actual por venta originada en una caja previa cerrada
                        cursor.execute("""
                            INSERT INTO movimientos_caja (caja_id, tipo, monto, motivo)
                            VALUES (?, 'retiro', ?, ?)
                        """, (open_caja[0], total_amount, f"Reembolso por anulación ticket #{ticket_number} (Caja anterior #{sale_caja_id})"))

                # 4. Revertir impuestos de la venta cancelada en sale_tax_details
                cursor.execute("UPDATE sale_tax_details SET is_reversed = 1 WHERE sale_id = ?", (sale_id,))

                # 5. Actualizar estado del ticket
                new_notes = f"{notes or ''} [Cancelada: {reason}]".strip()
                cursor.execute("""
                    UPDATE sales 
                    SET status = 'cancelada', notes = ?
                    WHERE id = ?
                """, (new_notes, sale_id))

                # 6. Registrar movimiento histórico estructurado en sale_returns y sale_return_items
                ret_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                cursor.execute("""
                    INSERT INTO sale_returns (
                        sale_id, ticket_number, return_date, return_type, customer_name,
                        payment_method, returned_subtotal, reversed_discount, reversed_tax,
                        refunded_total, reason, caja_id
                    ) VALUES (?, ?, ?, 'Total', ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    sale_id, str(ticket_number).strip(), ret_now, cust_name or "Mostrador",
                    payment_method or "Efectivo", float(sub_amt or 0.0), float(disc_amt or 0.0),
                    float(tax_amt or 0.0), float(total_amount or 0.0), str(reason or "Cancelación de venta"),
                    active_caja_id
                ))
                ret_id = cursor.lastrowid
                for p_id, p_sku, p_name, q_int, p_flt in active_returned_items:
                    cursor.execute("""
                        INSERT INTO sale_return_items (
                            return_id, product_id, sku, product_name, quantity, unit_price, line_total
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (ret_id, p_id, p_sku, p_name, q_int, p_flt, round(q_int * p_flt, 3)))

                conn.commit()
                return True, f"Ticket {ticket_number} cancelado con éxito. Stock e impuestos restituidos correctamente."
        except sqlite3.Error as e:
            print(f"Error al cancelar venta {ticket_number}: {e}")
            return False, f"Error en base de datos al cancelar ticket: {str(e)}"

    # Métodos para Proveedores
    def get_all_suppliers(self):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT id, name FROM suppliers ORDER BY name")
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener proveedores: {e}")
            return []

    def add_supplier(self, name):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT INTO suppliers (name) VALUES (?)", (name,))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al añadir proveedor: {e}")
            return False

    def delete_supplier(self, supplier_id):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM suppliers WHERE id = ?", (supplier_id,))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al eliminar proveedor: {e}")
            return False

    # Métodos para Tarjetas de Crédito
    def get_all_credit_cards(self):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT id, name, cut_day, payment_day, bank, last_digits, credit_limit, is_active FROM credit_cards ORDER BY name")
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener tarjetas: {e}")
            return []

    def add_credit_card(self, name, cut_day=None, payment_day=None, bank="", last_digits="", credit_limit=0.0, is_active=1):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO credit_cards (name, cut_day, payment_day, bank, last_digits, credit_limit, is_active) 
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (name, cut_day, payment_day, bank, last_digits, credit_limit, is_active))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al añadir tarjeta: {e}")
            return False

    def delete_credit_card(self, card_id):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM credit_cards WHERE id = ?", (card_id,))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al eliminar tarjeta: {e}")
            return False

    def get_credit_card_summaries(self):
        """
        Retorna el resumen financiero de cada tarjeta activa combinando:
        - Compras originales no canceladas en accounts_payable (total_gastado)
        - Pagos individuales previos (accounts_payable.amount_paid) + Abonos globales (credit_card_payments.amount)
        - Saldo pendiente real = MAX(0, total_gastado - total_pagado)
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT
                        c.id,
                        c.name,
                        c.bank,
                        c.last_digits,
                        c.credit_limit,
                        c.cut_day,
                        c.payment_day,
                        IFNULL(ap.total_gastado, 0.0) as total_gastado,
                        MAX(0.0, ROUND(
                            IFNULL(ap.total_gastado, 0.0)
                            - IFNULL(ap.indiv_pagado, 0.0)
                            - IFNULL(cp.global_pagado, 0.0),
                            2
                        )) as total_pendiente,
                        ROUND(IFNULL(ap.indiv_pagado, 0.0) + IFNULL(cp.global_pagado, 0.0), 2) as total_pagado,
                        IFNULL(ap.num_purchases, 0) as num_purchases
                    FROM credit_cards c
                    LEFT JOIN (
                        SELECT
                            card_id,
                            SUM(total_amount) as total_gastado,
                            SUM(amount_paid) as indiv_pagado,
                            COUNT(id) as num_purchases
                        FROM accounts_payable
                        WHERE card_id IS NOT NULL
                          AND IFNULL(status, 'Pendiente') != 'Cancelado'
                        GROUP BY card_id
                    ) ap ON c.id = ap.card_id
                    LEFT JOIN (
                        SELECT
                            card_id,
                            SUM(amount) as global_pagado
                        FROM credit_card_payments
                        WHERE IFNULL(status, 'Aplicado') != 'Cancelado'
                        GROUP BY card_id
                    ) cp ON c.id = cp.card_id
                    WHERE c.is_active = 1
                    ORDER BY c.name
                """)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener resumen de tarjetas: {e}")
            return []

    def get_credit_card_balance(self, card_id):
        """Retorna el detalle exacto de cargos, pagos individuales, abonos globales y saldo pendiente de una tarjeta."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT id, name, IFNULL(bank, ''), IFNULL(last_digits, ''), IFNULL(credit_limit, 0.0)
                    FROM credit_cards
                    WHERE id = ?
                """, (card_id,))
                card = cursor.fetchone()
                if not card:
                    return None

                cursor.execute("""
                    SELECT IFNULL(SUM(total_amount), 0.0), IFNULL(SUM(amount_paid), 0.0), COUNT(id)
                    FROM accounts_payable
                    WHERE card_id = ? AND IFNULL(status, 'Pendiente') != 'Cancelado'
                """, (card_id,))
                charges, indiv_paid, num_purchases = cursor.fetchone()

                cursor.execute("""
                    SELECT IFNULL(SUM(amount), 0.0), COUNT(id)
                    FROM credit_card_payments
                    WHERE card_id = ? AND IFNULL(status, 'Aplicado') != 'Cancelado'
                """, (card_id,))
                global_paid, num_payments = cursor.fetchone()

                charges = round(float(charges or 0.0), 2)
                indiv_paid = round(float(indiv_paid or 0.0), 2)
                global_paid = round(float(global_paid or 0.0), 2)
                total_paid = round(indiv_paid + global_paid, 2)
                pending = max(0.0, round(charges - total_paid, 2))

                return {
                    "card_id": card[0],
                    "name": card[1],
                    "bank": card[2],
                    "last_digits": card[3],
                    "credit_limit": float(card[4] or 0.0),
                    "total_charges": charges,
                    "individual_paid": indiv_paid,
                    "global_payments": global_paid,
                    "total_paid": total_paid,
                    "pending_balance": pending,
                    "num_purchases": int(num_purchases or 0),
                    "num_global_payments": int(num_payments or 0),
                }
        except sqlite3.Error as e:
            print(f"Error al consultar saldo de tarjeta: {e}")
            return None

    def add_credit_card_payment(
        self,
        card_id,
        amount,
        payment_method="Transferencia",
        reference="",
        notes="",
        deduct_from_open_caja=False,
        payment_date=None
    ):
        """
        Registra un abono global independiente a una tarjeta de crédito:
        - NO modifica ni elimina compras originales.
        - NO inserta un nuevo gasto en expenses ni una nueva compra en purchases.
        - Valida que 0 < amount <= saldo pendiente actual de la tarjeta.
        - Opcionalmente registra retiro de efectivo en la caja abierta si payment_method es Efectivo.
        Retorna (True, mensaje, resumen_dict) o (False, mensaje_error, {}).
        """
        try:
            pay_amt = round(float(amount or 0.0), 2)
            if pay_amt <= 0.0:
                return False, "El importe del abono debe ser mayor a $0.00.", {}

            bal = self.get_credit_card_balance(card_id)
            if not bal:
                return False, "La tarjeta de crédito seleccionada no existe.", {}

            pending_before = bal["pending_balance"]
            if pending_before <= 0.005:
                return False, f"La tarjeta '{bal['name']}' no tiene saldo pendiente por pagar ($0.00).", {}

            if pay_amt > pending_before + 0.005:
                return (
                    False,
                    f"El importe a abonar (${pay_amt:,.2f}) supera el saldo pendiente actual de la tarjeta "
                    f"'{bal['name']}' (${pending_before:,.2f}).",
                    {}
                )

            pay_amt = min(pay_amt, pending_before)
            now_str = str(payment_date).strip() if payment_date else datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            eff_pm = str(payment_method or "Transferencia").strip() or "Transferencia"
            ref_txt = str(reference or "").strip()
            notes_txt = str(notes or "").strip()

            with self.get_connection() as conn:
                cursor = conn.cursor()
                deducted_caja_id = None
                if deduct_from_open_caja and eff_pm in ("Efectivo", "Cash"):
                    cursor.execute("SELECT id FROM cajas WHERE estado = 'abierta' ORDER BY id DESC LIMIT 1")
                    open_c = cursor.fetchone()
                    if open_c:
                        deducted_caja_id = open_c[0]
                        motivo = f"Abono global a tarjeta {bal['name']}" + (f" ({ref_txt})" if ref_txt else "")
                        cursor.execute(
                            "INSERT INTO movimientos_caja (caja_id, tipo, monto, motivo) VALUES (?, 'retiro', ?, ?)",
                            (deducted_caja_id, pay_amt, motivo)
                        )

                cursor.execute("""
                    INSERT INTO credit_card_payments (
                        card_id, amount, payment_date, payment_method, reference, notes,
                        deducted_from_caja_id, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'Aplicado')
                """, (card_id, pay_amt, now_str, eff_pm, ref_txt, notes_txt, deducted_caja_id))
                pay_id = cursor.lastrowid
                conn.commit()

            new_bal = self.get_credit_card_balance(card_id)
            return True, f"Abono de ${pay_amt:,.2f} aplicado correctamente a '{bal['name']}'.", {
                "payment_id": pay_id,
                "card_id": card_id,
                "card_name": bal["name"],
                "amount": pay_amt,
                "previous_balance": pending_before,
                "new_balance": new_bal["pending_balance"] if new_bal else max(0.0, round(pending_before - pay_amt, 2)),
                "payment_date": now_str,
                "payment_method": eff_pm,
                "deducted_from_caja_id": deducted_caja_id,
            }
        except Exception as e:
            print(f"Error al registrar abono global a tarjeta: {e}")
            return False, f"Error al registrar abono: {e}", {}

    def get_credit_card_payments(self, card_id=None, start_date=None, end_date=None):
        """Obtiene el historial auditable de todos los abonos globales realizados a tarjetas de crédito."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                sql = """
                    SELECT
                        p.id,
                        p.payment_date,
                        p.card_id,
                        c.name,
                        IFNULL(c.bank, ''),
                        IFNULL(c.last_digits, ''),
                        p.amount,
                        IFNULL(p.payment_method, 'Transferencia'),
                        IFNULL(p.reference, ''),
                        IFNULL(p.notes, ''),
                        IFNULL(p.status, 'Aplicado')
                    FROM credit_card_payments p
                    JOIN credit_cards c ON p.card_id = c.id
                    WHERE IFNULL(p.status, 'Aplicado') != 'Cancelado'
                """
                params = []
                if card_id is not None:
                    sql += " AND p.card_id = ?"
                    params.append(card_id)
                if start_date and end_date:
                    sql += " AND date(p.payment_date) BETWEEN date(?) AND date(?)"
                    params.extend([start_date, end_date])
                sql += " ORDER BY p.payment_date DESC, p.id DESC"
                cursor.execute(sql, params)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener historial de pagos de tarjeta: {e}")
            return []

    def get_total_credit_card_global_payments(self):
        """Retorna el total acumulado de abonos globales activos aplicados a tarjetas de crédito."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT IFNULL(SUM(amount), 0.0)
                    FROM credit_card_payments
                    WHERE IFNULL(status, 'Aplicado') != 'Cancelado'
                """)
                return round(float(cursor.fetchone()[0] or 0.0), 2)
        except sqlite3.Error:
            return 0.0

    def get_card_purchases(self, card_id):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT 
                        created_at as fecha,
                        provider_name as proveedor,
                        description as concepto,
                        total_amount as importe,
                        status as estado,
                        payment_date as fecha_pago
                    FROM accounts_payable
                    WHERE card_id = ? AND IFNULL(status, 'Pendiente') != 'Cancelado'
                    ORDER BY created_at DESC
                """, (card_id,))
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener compras de tarjeta: {e}")
            return []

    # Métodos para Categorías
    def get_all_categories(self):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT id, name FROM categories ORDER BY name")
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener categorías: {e}")
            return []

    def add_category(self, name):
        """Añade una nueva categoría."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT INTO categories (name) VALUES (?)", (name,))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al añadir categoría: {e}")
            return False

    def get_all_brand_prefixes(self):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT id, brand, prefix FROM brand_prefixes ORDER BY brand")
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener prefijos: {e}")
            return []

    def add_brand_prefix(self, brand, prefix):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT INTO brand_prefixes (brand, prefix) VALUES (?, ?)", (brand.strip().upper(), prefix.strip().upper()))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al añadir prefijo de marca: {e}")
            return False

    def delete_brand_prefix(self, prefix_id):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM brand_prefixes WHERE id = ?", (prefix_id,))
                conn.commit()
                return True
        except sqlite3.Error as e:
            return False

    def get_prefix_for_brand(self, brand):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT prefix FROM brand_prefixes WHERE UPPER(brand) = UPPER(?)", (brand.strip(),))
                result = cursor.fetchone()
                return result[0] if result else None
        except sqlite3.Error as e:
            return None

    def get_next_sku_sequence(self, prefix):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT sku FROM products WHERE UPPER(sku) LIKE ?", (f"{prefix.upper()}%",))
                results = cursor.fetchall()
                max_seq = 0
                for row in results:
                    sku = row[0]
                    if sku.upper().startswith(prefix.upper()):
                        num_part = sku[len(prefix):]
                        if num_part.isdigit():
                            max_seq = max(max_seq, int(num_part))
                
                next_seq = max_seq + 1
                return f"{prefix.upper()}{next_seq:07d}"
        except sqlite3.Error as e:
            print(f"Error calculando secuencia de SKU: {e}")
            return f"{prefix.upper()}0000001"

    def delete_category(self, category_id):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM categories WHERE id = ?", (category_id,))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al eliminar categoría: {e}")
            return False

    # Métodos para Personal (Responsables)
    def get_all_personnel(self):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT id, name FROM personnel ORDER BY name")
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener personal: {e}")
            return []

    def add_personnel(self, name):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT INTO personnel (name) VALUES (?)", (name,))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al añadir personal: {e}")
            return False

    def delete_personnel(self, personnel_id):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM personnel WHERE id = ?", (personnel_id,))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al eliminar personal: {e}")
            return False

    # --- MÉTODOS DE CAJA ---
    def get_open_caja(self):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM cajas WHERE estado = 'abierta' LIMIT 1")
                return cursor.fetchone()
        except sqlite3.Error as e:
            print(f"Error al obtener caja abierta: {e}")
            return None

    def open_caja(self, monto_inicial):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT id FROM cajas WHERE estado = 'abierta' LIMIT 1")
                existing = cursor.fetchone()
                if existing:
                    return existing[0]
                cursor.execute("INSERT INTO cajas (monto_inicial) VALUES (?)", (monto_inicial,))
                conn.commit()
                return cursor.lastrowid
        except sqlite3.Error as e:
            print(f"Error al abrir caja: {e}")
            return False

    def add_caja_movement(self, caja_id, tipo, monto, motivo):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT INTO movimientos_caja (caja_id, tipo, monto, motivo) VALUES (?, ?, ?, ?)",
                               (caja_id, tipo, monto, motivo))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al agregar movimiento: {e}")
            return False

    def close_caja(self, caja_id, diferencia, resumen_json):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE cajas 
                    SET fecha_cierre = CURRENT_TIMESTAMP, estado = 'cerrada', diferencia = ?, resumen_json = ?
                    WHERE id = ?
                """, (diferencia, resumen_json, caja_id))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al cerrar caja: {e}")
            return False

    def get_caja_totals(self, caja_id):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                # Ventas por método de pago (excluyendo ventas canceladas)
                cursor.execute("""
                    SELECT payment_method, SUM(total_amount) 
                    FROM sales 
                    WHERE caja_id = ? AND (status IS NULL OR status != 'cancelada') 
                    GROUP BY payment_method
                """, (caja_id,))
                sales_summary = dict(cursor.fetchall())
                
                # Movimientos (ingresos/retiros)
                cursor.execute("SELECT tipo, SUM(monto) FROM movimientos_caja WHERE caja_id = ? GROUP BY tipo", (caja_id,))
                movements_summary = dict(cursor.fetchall())
                
                return {
                    'sales': sales_summary,
                    'movements': movements_summary
                }
        except sqlite3.Error as e:
            print(f"Error al obtener totales de caja: {e}")
            return None

    def get_caja_sales(self, caja_id):
        """Obtiene todas las ventas realizadas en una caja específica."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT 
                        s.date, 
                        s.ticket_number, 
                        IFNULL(c.name, 'Mostrador'), 
                        s.discount_applied, 
                        s.payment_method, 
                        s.total_amount,
                        IFNULL((
                            SELECT SUM(sd.quantity * p.cost_price * (1 + p.tax_percentage / 100.0))
                            FROM sale_details sd
                            JOIN products p ON sd.product_id = p.id
                            WHERE sd.sale_id = s.id
                        ), 0) as total_cost_with_tax,
                        IFNULL(s.status, 'completada') as status
                    FROM sales s
                    LEFT JOIN customers c ON s.customer_id = c.id
                    WHERE s.caja_id = ? 
                    ORDER BY s.date DESC
                """, (caja_id,))
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener ventas de caja: {e}")
            return []

    def get_sale_details_by_ticket(self, ticket_number):
        """Obtiene los detalles de los productos activos de un ticket específico."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT p.sku, p.name, sd.quantity, sd.price_at_sale
                    FROM sale_details sd
                    JOIN sales s ON sd.sale_id = s.id
                    JOIN products p ON sd.product_id = p.id
                    WHERE s.ticket_number = ? AND sd.quantity > 0
                """, (ticket_number,))
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener detalles del ticket: {e}")
            return []

    def get_sale_items_for_return(self, ticket_number):
        """Obtiene la cabecera, líneas activas (con product_id) y desglose fiscal de un ticket para procesar devoluciones."""
        try:
            tk = str(ticket_number or "").strip()
            if not tk:
                return None
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT s.id, s.ticket_number, s.date, IFNULL(c.name, 'Mostrador'),
                           s.payment_method, IFNULL(s.status, 'completada'), IFNULL(s.notes, ''),
                           s.caja_id, IFNULL(s.subtotal_amount, s.total_amount - IFNULL(s.tax_amount, 0)),
                           IFNULL(s.tax_amount, 0.0), IFNULL(s.total_amount, 0.0),
                           IFNULL(s.discount_applied, 0.0), IFNULL(s.tax_mode, 'NO_TAX')
                    FROM sales s
                    LEFT JOIN customers c ON s.customer_id = c.id
                    WHERE UPPER(s.ticket_number) = UPPER(?)
                    LIMIT 1
                """, (tk,))
                row = cursor.fetchone()
                if not row:
                    return None

                sale_id = row[0]
                cursor.execute("""
                    SELECT sd.id, sd.product_id, IFNULL(p.sku, ''), p.name, sd.quantity,
                           sd.price_at_sale, sd.unit_cost_at_sale, IFNULL(p.is_taxable, 1)
                    FROM sale_details sd
                    JOIN products p ON sd.product_id = p.id
                    WHERE sd.sale_id = ? AND sd.quantity > 0
                    ORDER BY sd.id ASC
                """, (sale_id,))
                items = [
                    {
                        "sale_detail_id": r[0],
                        "product_id": r[1],
                        "sku": r[2],
                        "name": r[3],
                        "quantity": int(r[4] or 0),
                        "price_at_sale": float(r[5] or 0.0),
                        "unit_cost_at_sale": float(r[6] or 0.0),
                        "is_taxable": int(r[7] if r[7] is not None else 1),
                    }
                    for r in cursor.fetchall()
                ]

                cursor.execute("""
                    SELECT tax_name_snapshot, rate_snapshot, calculation_type_snapshot, taxable_amount, tax_amount
                    FROM sale_tax_details
                    WHERE sale_id = ? AND IFNULL(is_reversed, 0) = 0 AND tax_amount > 0
                    ORDER BY id ASC
                """, (sale_id,))
                tax_details = [
                    {
                        "tax_name": tr[0],
                        "rate": float(tr[1] or 0.0),
                        "calculation_type": tr[2] or "Additive",
                        "taxable_amount": float(tr[3] or 0.0),
                        "tax_amount": float(tr[4] or 0.0),
                    }
                    for tr in cursor.fetchall()
                ]

                return {
                    "sale_id": sale_id,
                    "ticket_number": row[1],
                    "date": row[2],
                    "cliente": row[3],
                    "payment_method": row[4] or "Efectivo",
                    "status": row[5] or "completada",
                    "notes": row[6] or "",
                    "caja_id": row[7],
                    "subtotal_amount": float(row[8] or 0.0),
                    "tax_amount": float(row[9] or 0.0),
                    "total_amount": float(row[10] or 0.0),
                    "discount_applied": float(row[11] or 0.0),
                    "tax_mode": row[12] or "NO_TAX",
                    "items": items,
                    "tax_details": tax_details,
                }
        except sqlite3.Error as e:
            print(f"Error al obtener ticket para devolución: {e}")
            return None

    def get_full_ticket_data(self, ticket_number):
        """Retorna todos los datos de un ticket (cabecera, detalles y desglose de Sales Tax) para impresión."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                # Obtener cabecera
                cursor.execute("""
                    SELECT s.ticket_number, s.date, s.total_amount, s.payment_method, 
                           s.discount_applied, IFNULL(c.name, 'Mostrador'),
                           IFNULL(s.status, 'completada'), s.notes,
                           s.id, IFNULL(s.subtotal_amount, s.total_amount - IFNULL(s.tax_amount, 0)),
                           IFNULL(s.tax_amount, 0.0), IFNULL(s.tax_mode, 'NO_TAX')
                    FROM sales s
                    LEFT JOIN customers c ON s.customer_id = c.id
                    WHERE s.ticket_number = ?
                """, (ticket_number,))
                header = cursor.fetchone()
                
                if not header:
                    return None

                sale_id = header[8]
                    
                # Obtener detalles
                cursor.execute("""
                    SELECT p.name, sd.quantity, sd.price_at_sale, (sd.quantity * sd.price_at_sale) as importe
                    FROM sale_details sd
                    JOIN sales s ON sd.sale_id = s.id
                    JOIN products p ON sd.product_id = p.id
                    WHERE s.ticket_number = ? AND sd.quantity > 0
                """, (ticket_number,))
                details = cursor.fetchall()

                # Obtener desglose de impuestos (snapshot histórico de la venta)
                cursor.execute("""
                    SELECT tax_name_snapshot, tax_type_snapshot, rate_snapshot, taxable_amount, tax_amount, jurisdiction_snapshot
                    FROM sale_tax_details
                    WHERE sale_id = ? AND IFNULL(is_reversed, 0) = 0
                    ORDER BY id ASC
                """, (sale_id,))
                tax_rows = cursor.fetchall()
                tax_breakdown = [
                    {
                        "tax_name": tr[0],
                        "tax_type": tr[1],
                        "rate": float(tr[2] or 0.0),
                        "taxable_amount": float(tr[3] or 0.0),
                        "tax_amount": float(tr[4] or 0.0),
                        "jurisdiction": tr[5] or ""
                    }
                    for tr in tax_rows
                ]
                
                return {
                    "ticket": header[0],
                    "fecha": header[1],
                    "total": header[2],
                    "metodo_pago": header[3],
                    "descuento": header[4],
                    "cliente": header[5],
                    "status": header[6],
                    "notes": header[7] or "",
                    "subtotal": float(header[9] or 0.0),
                    "tax_amount": float(header[10] or 0.0),
                    "tax_mode": header[11] or "NO_TAX",
                    "tax_breakdown": tax_breakdown,
                    "items": details
                }
        except sqlite3.Error as e:
            print(f"Error al obtener data completa del ticket: {e}")
            return None

    def get_all_cajas_history(self, limit=100):
        """
        Obtiene el historial completo de cortes y sesiones de caja (abiertas y cerradas)
        con el desglose de ventas en efectivo, ventas en tarjeta/transferencia, ingresos y retiros.
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT
                        c.id,
                        c.monto_inicial,
                        c.fecha_apertura,
                        c.fecha_cierre,
                        c.estado,
                        IFNULL(c.diferencia, 0.0) as diferencia,
                        IFNULL(c.resumen_json, '') as resumen_json,
                        IFNULL((
                            SELECT SUM(s.total_amount)
                            FROM sales s
                            WHERE s.caja_id = c.id
                              AND (s.status IS NULL OR s.status != 'cancelada')
                              AND s.payment_method IN ('Cash', 'Efectivo')
                        ), 0.0) as ventas_efectivo,
                        IFNULL((
                            SELECT SUM(s.total_amount)
                            FROM sales s
                            WHERE s.caja_id = c.id
                              AND (s.status IS NULL OR s.status != 'cancelada')
                              AND s.payment_method NOT IN ('Cash', 'Efectivo')
                        ), 0.0) as ventas_otros,
                        IFNULL((
                            SELECT SUM(m.monto)
                            FROM movimientos_caja m
                            WHERE m.caja_id = c.id AND m.tipo = 'ingreso'
                        ), 0.0) as total_ingresos,
                        IFNULL((
                            SELECT SUM(m.monto)
                            FROM movimientos_caja m
                            WHERE m.caja_id = c.id AND m.tipo = 'retiro'
                        ), 0.0) as total_retiros,
                        IFNULL((
                            SELECT COUNT(*)
                            FROM sales s
                            WHERE s.caja_id = c.id AND (s.status IS NULL OR s.status != 'cancelada')
                        ), 0) as num_tickets
                    FROM cajas c
                    ORDER BY c.id DESC
                    LIMIT ?
                """, (limit,))
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener historial de cortes de caja: {e}")
            return []

    def get_caja_movements(self, caja_id):
        """Obtiene los movimientos de ingreso y retiro de una sesión de caja."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT id, created_at, tipo, monto, IFNULL(motivo, '')
                    FROM movimientos_caja
                    WHERE caja_id = ?
                    ORDER BY id DESC
                """, (caja_id,))
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener movimientos de caja: {e}")
            return []

    def search_all_sales_history(self, query="", start_date=None, end_date=None, status_filter="Todos", limit=200):
        """
        Busca ventas históricamente en todas las sesiones de caja por número de ticket,
        nombre de cliente, método de pago, rango de fechas y estado.
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                sql = """
                    SELECT
                        s.id,
                        s.date,
                        s.ticket_number,
                        IFNULL(c.name, 'Mostrador') as customer_name,
                        IFNULL(s.discount_applied, 0.0) as discount_applied,
                        s.payment_method,
                        s.total_amount,
                        IFNULL(s.status, 'completada') as status,
                        s.caja_id,
                        IFNULL(s.notes, '') as notes
                    FROM sales s
                    LEFT JOIN customers c ON s.customer_id = c.id
                    WHERE 1=1
                """
                params = []
                if start_date and end_date:
                    sql += " AND date(s.date) BETWEEN date(?) AND date(?)"
                    params.extend([start_date, end_date])
                if status_filter and status_filter != "Todos":
                    if status_filter == "Completadas":
                        sql += " AND IFNULL(s.status, 'completada') != 'cancelada'"
                    elif status_filter == "Anuladas":
                        sql += " AND s.status = 'cancelada'"
                if query and query.strip():
                    q = f"%{query.strip()}%"
                    sql += " AND (s.ticket_number LIKE ? OR IFNULL(c.name, 'Mostrador') LIKE ? OR s.payment_method LIKE ?)"
                    params.extend([q, q, q])
                sql += " ORDER BY s.date DESC, s.id DESC LIMIT ?"
                params.append(limit)
                cursor.execute(sql, params)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al buscar historial de ventas: {e}")
            return []

    def get_daily_sales_summary(self, filter_type='all'):
        """Obtiene un resumen de ventas agrupado por día, con filtro opcional."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                query = """
                    SELECT 
                        date(date) as day, 
                        COUNT(id) as total_tickets,
                        SUM(CASE WHEN payment_method IN ('Efectivo', 'Cash') THEN total_amount ELSE 0 END) as efectivo,
                        SUM(CASE WHEN payment_method IN ('Tarjeta', 'Card', 'Transfer', 'Transferencia') THEN total_amount ELSE 0 END) as tarjeta,
                        SUM(total_amount) as total
                    FROM sales 
                    WHERE (status IS NULL OR status != 'cancelada')
                """
                
                params = []
                if filter_type == 'week':
                    query += " AND date >= date('now', '-7 days')"
                elif filter_type == 'month':
                    query += " AND date >= date('now', '-1 month')"
                elif filter_type == 'today':
                    query += " AND date(date) = date('now', 'localtime')"
                    
                query += " GROUP BY day ORDER BY day DESC"
                
                cursor.execute(query, params)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener resumen de ventas diario: {e}")
            return []

    def get_caja_history(self):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM cajas ORDER BY fecha_apertura DESC")
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener historial de caja: {e}")
            return []


    # --- METODOS DE CLIENTES ---
    def get_all_customers(self):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT c.id, c.name, c.phone, c.email,
                           COUNT(s.id) as total_visits,
                           IFNULL(SUM(s.total_amount), 0) as total_spent,
                           IFNULL(SUM(s.discount_applied), 0) as total_discounts
                    FROM customers c
                    LEFT JOIN sales s ON c.id = s.customer_id AND (s.status IS NULL OR s.status != 'cancelada')
                    GROUP BY c.id
                    ORDER BY c.name
                """)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener clientes: {e}")
            return []

    def add_customer(self, name, phone="", email="", address=""):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT INTO customers (name, phone, email, address) VALUES (?, ?, ?, ?)",
                               (name, phone, email, address))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al añadir cliente: {e}")
            return False

    def update_customer(self, c_id, name, phone, email, address):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE customers 
                    SET name=?, phone=?, email=?, address=?
                    WHERE id=?
                """, (name, phone, email, address, c_id))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al actualizar cliente: {e}")
            return False

    def delete_customer(self, c_id):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                # Opcionalmente, desligar ventas del cliente en lugar de borrar para que no haya FK errors
                cursor.execute("UPDATE sales SET customer_id = NULL WHERE customer_id = ?", (c_id,))
                cursor.execute("DELETE FROM customers WHERE id = ?", (c_id,))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al eliminar cliente: {e}")
            return False

    def get_top_customers_by_spent(self, limit=10):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT c.name, SUM(s.total_amount) as total
                    FROM customers c JOIN sales s ON c.id = s.customer_id
                    WHERE (s.status IS NULL OR s.status != 'cancelada')
                    GROUP BY c.id ORDER BY total DESC LIMIT ?
                """, (limit,))
                return cursor.fetchall()
        except sqlite3.Error: return []

    def get_top_customers_by_frequency(self, limit=10):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT c.name, COUNT(s.id) as freq
                    FROM customers c JOIN sales s ON c.id = s.customer_id
                    WHERE (s.status IS NULL OR s.status != 'cancelada')
                    GROUP BY c.id ORDER BY freq DESC LIMIT ?
                """, (limit,))
                return cursor.fetchall()
        except sqlite3.Error: return []

    def get_top_customers_by_promotions(self, limit=10):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT c.name, SUM(s.discount_applied) as discounts
                    FROM customers c JOIN sales s ON c.id = s.customer_id
                    WHERE s.discount_applied > 0 AND (s.status IS NULL OR s.status != 'cancelada')
                    GROUP BY c.id ORDER BY discounts DESC LIMIT ?
                """, (limit,))
                return cursor.fetchall()
        except sqlite3.Error: return []

    def get_customer_history(self, customer_id):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT date, ticket_number, total_amount, discount_applied, IFNULL(status, 'completada')
                    FROM sales WHERE customer_id = ? ORDER BY date DESC
                """, (customer_id,))
                return cursor.fetchall()
        except sqlite3.Error: return []

    def get_purchase_history(self, product_id, purchase_mode=None):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                query = """
                    SELECT date, quantity, unit_cost, total_cost, supplier_name, buyer_tag, 
                           purchase_type, delivery_status, combo_reference, combo_name, order_id
                    FROM (
                        SELECT p.date, p.quantity, p.unit_cost, p.total_cost, s.name as supplier_name, p.buyer_tag, 
                               p.purchase_type, p.delivery_status, p.combo_reference, p.combo_name, p.product_id, NULL as order_id
                        FROM purchases p
                        LEFT JOIN suppliers s ON p.supplier_id = s.id
                        WHERE p.is_return = 0
                        
                        UNION ALL
                        
                        SELECT po.date as date, pod.ordered_quantity as quantity, pod.actual_unit_cost as unit_cost, 
                               (pod.ordered_quantity * pod.actual_unit_cost) as total_cost, s.name as supplier_name, 
                               '-' as buyer_tag, po.purchase_type, po.status as delivery_status, pod.combo_reference, pod.combo_name, pod.product_id, po.id as order_id
                        FROM purchase_order_details pod
                        JOIN purchase_orders po ON pod.order_id = po.id
                        LEFT JOIN suppliers s ON po.supplier_id = s.id
                    )
                    WHERE product_id = ?
                """
                params = [product_id]
                
                if purchase_mode == 'combo':
                    query += " AND (combo_reference IS NOT NULL AND combo_reference != '')"
                elif purchase_mode == 'individual':
                    query += " AND (combo_reference IS NULL OR combo_reference = '')"
                    
                query += " ORDER BY date DESC"
                
                cursor.execute(query, params)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener historial de compras: {e}")
            return []

    # ==========================================
    # GASTOS Y CUENTAS POR PAGAR (FINANZAS - MÓDULO E)
    # ==========================================
    def add_expense(self, category, description, amount, payment_method, tax_included=False, is_paid=True,
                    bank_name="", card_id=None, reference="", notes="", movement_type="Gasto Operativo",
                    status=None, order_id=None):
        try:
            exp_status = status if status else ("Pagado" if is_paid else "Pendiente")
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO expenses (
                        category, description, amount, payment_method, tax_included, is_paid,
                        bank_name, card_id, reference, notes, movement_type, status, order_id
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (category, description, amount, payment_method, tax_included, is_paid,
                      bank_name, card_id, reference, notes, movement_type, exp_status, order_id))
                conn.commit()
                return cursor.lastrowid
        except sqlite3.Error as e:
            print(f"Error al registrar gasto: {e}")
            return None

    def get_unified_expenses_by_period(self, start_date, end_date, provider_filter=None, bank_filter=None,
                                       card_filter=None, payment_method_filter=None, status_filter=None,
                                       movement_type_filter=None):
        """
        Obtiene el historial detallado y unificado de gastos, compras y reembolsos con filtros avanzados:
        - Fecha inicial y final
        - Tienda o proveedor (ej. Amazon, PayPal, Home Depot, etc.)
        - Banco
        - Cuenta o tarjeta
        - Método de pago
        - Estado del pago (Pendiente, Pago parcial, Pagado, Cancelado, Pendiente de reembolso, Reembolsado)
        - Tipo de movimiento
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                query = """
                    SELECT 
                        id, fecha, proveedor_categoria, concepto_ref, importe, impuestos,
                        tarjeta_metodo, digitos, estado, fecha_pago,
                        banco, referencia, observaciones, tipo_movimiento, metodo_pago_raw
                    FROM (
                        SELECT 
                            'EXP-' || e.id as id,
                            e.date as fecha,
                            e.category as proveedor_categoria,
                            e.description as concepto_ref,
                            e.amount as importe,
                            0 as impuestos,
                            COALESCE(c.name, e.payment_method) as tarjeta_metodo,
                            COALESCE(c.last_digits, '') as digitos,
                            COALESCE(e.status, CASE WHEN e.is_paid = 1 THEN 'Pagado' ELSE 'Pendiente' END) as estado,
                            e.date as fecha_pago,
                            COALESCE(NULLIF(e.bank_name, ''), c.bank, CASE WHEN e.payment_method = 'Efectivo' THEN 'Caja / Efectivo' ELSE e.payment_method END) as banco,
                            COALESCE(e.reference, '') as referencia,
                            COALESCE(e.notes, '') as observaciones,
                            COALESCE(e.movement_type, 'Gasto Operativo') as tipo_movimiento,
                            e.payment_method as metodo_pago_raw
                        FROM expenses e
                        LEFT JOIN credit_cards c ON e.card_id = c.id
                        WHERE date(e.date) BETWEEN date(?) AND date(?)

                        UNION ALL

                        SELECT 
                            'AP-' || ap.id as id,
                            ap.created_at as fecha,
                            ap.provider_name as proveedor_categoria,
                            ap.description as concepto_ref,
                            ap.total_amount as importe,
                            0 as impuestos,
                            COALESCE(c.name, ap.card_name, ap.payment_method) as tarjeta_metodo,
                            COALESCE(c.last_digits, '') as digitos,
                            CASE 
                                WHEN ap.status = 'Cancelado' THEN 'Cancelado'
                                WHEN ap.amount_paid >= (ap.total_amount - 0.005) AND ap.total_amount > 0 THEN 'Pagado'
                                WHEN ap.amount_paid > 0.005 AND ap.amount_paid < (ap.total_amount - 0.005) THEN 'Pago parcial'
                                ELSE COALESCE(ap.status, 'Pendiente')
                            END as estado,
                            ap.payment_date as fecha_pago,
                            COALESCE(NULLIF(ap.bank_name, ''), c.bank, ap.card_name, ap.payment_method) as banco,
                            COALESCE(ap.reference, '') as referencia,
                            COALESCE(ap.notes, '') as observaciones,
                            COALESCE(ap.movement_type, CASE WHEN ap.payment_method = 'A crédito' THEN 'Compra a Crédito' ELSE 'Compra de Inventario' END) as tipo_movimiento,
                            ap.payment_method as metodo_pago_raw
                        FROM accounts_payable ap
                        LEFT JOIN credit_cards c ON ap.card_id = c.id
                        WHERE date(ap.created_at) BETWEEN date(?) AND date(?)

                        UNION ALL

                        SELECT
                            'REF-' || r.id as id,
                            r.created_at as fecha,
                            COALESCE(s.name, 'Proveedor Orden #' || r.order_id) as proveedor_categoria,
                            'Reembolso ' || COALESCE(po.order_number, 'PO-' || r.order_id) || ' (' || COALESCE(p.name, 'Artículo') || ')' as concepto_ref,
                            r.refund_amount as importe,
                            0 as impuestos,
                            COALESCE(r.refund_method, po.payment_method, 'Reembolso') as tarjeta_metodo,
                            '' as digitos,
                            r.status as estado,
                            r.confirmed_at as fecha_pago,
                            COALESCE(NULLIF(r.bank_or_account, ''), po.payment_method, 'Proveedor') as banco,
                            COALESCE(r.reference, po.order_number, 'PO-' || r.order_id) as referencia,
                            COALESCE(r.notes, '') as observaciones,
                            'Reembolso de Compra' as tipo_movimiento,
                            COALESCE(r.refund_method, po.payment_method, 'Reembolso') as metodo_pago_raw
                        FROM purchase_refunds r
                        LEFT JOIN purchase_orders po ON r.order_id = po.id
                        LEFT JOIN suppliers s ON po.supplier_id = s.id
                        LEFT JOIN products p ON r.product_id = p.id
                        WHERE date(r.created_at) BETWEEN date(?) AND date(?)
                    ) unified
                    WHERE 1=1
                """
                params = [start_date, end_date, start_date, end_date, start_date, end_date]

                if provider_filter and provider_filter.strip() and provider_filter != "Todos":
                    query += " AND (UPPER(proveedor_categoria) LIKE UPPER(?) OR UPPER(concepto_ref) LIKE UPPER(?))"
                    pf = f"%{provider_filter.strip()}%"
                    params.extend([pf, pf])

                if bank_filter and bank_filter.strip() and bank_filter != "Todos":
                    query += " AND (UPPER(banco) LIKE UPPER(?) OR UPPER(tarjeta_metodo) LIKE UPPER(?))"
                    bf = f"%{bank_filter.strip()}%"
                    params.extend([bf, bf])

                if card_filter and card_filter.strip() and card_filter != "Todas":
                    query += " AND (UPPER(tarjeta_metodo) LIKE UPPER(?) OR UPPER(digitos) LIKE UPPER(?))"
                    cf = f"%{card_filter.strip()}%"
                    params.extend([cf, cf])

                if payment_method_filter and payment_method_filter.strip() and payment_method_filter != "Todos":
                    query += " AND (UPPER(metodo_pago_raw) LIKE UPPER(?) OR UPPER(tarjeta_metodo) LIKE UPPER(?))"
                    pmf = f"%{payment_method_filter.strip()}%"
                    params.extend([pmf, pmf])

                if status_filter and status_filter.strip() and status_filter != "Todos":
                    query += " AND UPPER(estado) = UPPER(?)"
                    params.append(status_filter.strip())

                if movement_type_filter and movement_type_filter.strip() and movement_type_filter != "Todos":
                    query += " AND UPPER(tipo_movimiento) LIKE UPPER(?)"
                    params.append(f"%{movement_type_filter.strip()}%")

                query += " ORDER BY fecha DESC"
                cursor.execute(query, params)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener gastos: {e}")
            return []

    def get_total_expenses(self, start_date, end_date):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT IFNULL(SUM(amount), 0) FROM expenses
                    WHERE date(date) BETWEEN date(?) AND date(?) AND is_paid = 1 AND IFNULL(status, 'Pagado') != 'Cancelado'
                """, (start_date, end_date))
                exp_sum = float(cursor.fetchone()[0] or 0.0)
                cursor.execute("""
                    SELECT IFNULL(SUM(refund_amount), 0) FROM purchase_refunds
                    WHERE date(created_at) BETWEEN date(?) AND date(?) AND status = 'Reembolsado'
                """, (start_date, end_date))
                ref_sum = float(cursor.fetchone()[0] or 0.0)
                return max(0.0, round(exp_sum - ref_sum, 2))
        except sqlite3.Error as e:
            print(f"Error al obtener total de gastos: {e}")
            return 0.0

    def get_accounts_payable(self, status=None):
        """
        Obtiene cuentas por pagar.
        - Si status='Pendiente' o 'Pendientes': devuelve aquellas con estado 'Pendiente' o 'Pago parcial' con saldo > 0.
          De esta forma, cuando una cuenta queda completamente pagada ('Pagado') o 'Cancelado', deja de aparecer en la vista de pendientes,
          pero permanece disponible en el historial ('Pagado' / 'Todos').
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                query = """
                    SELECT a.id, a.provider_name, a.description, a.total_amount, a.amount_paid, 
                           a.due_date,
                           CASE 
                               WHEN a.status = 'Cancelado' THEN 'Cancelado'
                               WHEN a.amount_paid >= (a.total_amount - 0.005) AND a.total_amount > 0 THEN 'Pagado'
                               WHEN a.amount_paid > 0.005 AND a.amount_paid < (a.total_amount - 0.005) THEN 'Pago parcial'
                               ELSE COALESCE(a.status, 'Pendiente')
                           END as computed_status,
                           a.payment_method, COALESCE(c.name, a.card_name) as card_name, a.shipping_cost, a.purchase_type 
                    FROM accounts_payable a
                    LEFT JOIN credit_cards c ON a.card_id = c.id
                """
                if status in ("Pendiente", "Pendientes"):
                    query += """
                        WHERE a.status IN ('Pendiente', 'Pago parcial')
                          AND (a.total_amount - a.amount_paid) > 0.005
                    """
                    query += " ORDER BY a.due_date ASC, a.created_at DESC"
                    cursor.execute(query)
                elif status in ("Pagado", "Pagadas"):
                    query += """
                        WHERE a.status = 'Pagado'
                           OR (a.amount_paid >= (a.total_amount - 0.005) AND a.total_amount > 0)
                    """
                    query += " ORDER BY a.payment_date DESC, a.created_at DESC"
                    cursor.execute(query)
                elif status and status != "Todos":
                    query += " WHERE a.status = ? ORDER BY a.created_at DESC"
                    cursor.execute(query, (status,))
                else:
                    query += " ORDER BY a.created_at DESC"
                    cursor.execute(query)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener cuentas por pagar: {e}")
            return []

    def add_account_payable(self, provider_name, description, total_amount, due_date, payment_method="Efectivo",
                            card_id=None, shipping_cost=0.0, purchase_type=None, bank_name="", reference="", notes=""):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                card_label = None
                if card_id:
                    cursor.execute("SELECT name, IFNULL(bank, '') FROM credit_cards WHERE id = ?", (card_id,))
                    crow = cursor.fetchone()
                    if crow:
                        card_label = crow[0]
                        if not bank_name:
                            bank_name = crow[1] or crow[0]
                cursor.execute("""
                    INSERT INTO accounts_payable (
                        provider_name, description, total_amount, due_date, status,
                        payment_method, card_id, card_name, shipping_cost, purchase_type,
                        bank_name, reference, notes
                    )
                    VALUES (?, ?, ?, ?, 'Pendiente', ?, ?, ?, ?, ?, ?, ?, ?)
                """, (provider_name, description, total_amount, due_date, payment_method,
                      card_id, card_label, shipping_cost, purchase_type, bank_name, reference, notes))
                conn.commit()
                return cursor.lastrowid
        except sqlite3.Error as e:
            print(f"Error al agregar cuenta por pagar: {e}")
            return None

    def add_payment_to_account(self, account_id, payment_amount, payment_method=None, deduct_from_open_caja=False):
        """
        AUD-FIN-03: Registra un abono o liquidación de una cuenta por pagar.
        Distingue entre 'Pendiente', 'Pago parcial', 'Pagado' y 'Cancelado'.
        Si se especifica payment_method, actualiza el medio de pago utilizado.
        Si deduct_from_open_caja=True y el pago es en Efectivo con caja abierta, registra el retiro en Caja.
        """
        try:
            if payment_amount <= 0:
                return False
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT total_amount, amount_paid, status, provider_name, description, payment_method, card_id FROM accounts_payable WHERE id = ?",
                    (account_id,)
                )
                res = cursor.fetchone()
                if res:
                    total, paid, curr_status, prov_name, desc_text, prev_pm, ap_card_id = res
                    if curr_status == 'Cancelado':
                        return False
                    total = float(total or 0.0)
                    paid = float(paid or 0.0)
                    max_allowed_for_row = max(0.0, round(total - paid, 2))
                    if ap_card_id is not None:
                        cursor.execute("""
                            SELECT IFNULL(SUM(total_amount - amount_paid), 0.0)
                            FROM accounts_payable
                            WHERE card_id = ? AND IFNULL(status, 'Pendiente') != 'Cancelado'
                        """, (ap_card_id,))
                        ap_card_rem = float(cursor.fetchone()[0] or 0.0)
                        cursor.execute("""
                            SELECT IFNULL(SUM(amount), 0.0)
                            FROM credit_card_payments
                            WHERE card_id = ? AND IFNULL(status, 'Aplicado') != 'Cancelado'
                        """, (ap_card_id,))
                        cc_glob = float(cursor.fetchone()[0] or 0.0)
                        card_real_rem = max(0.0, round(ap_card_rem - cc_glob, 2))
                        if float(payment_amount) > card_real_rem + 0.005:
                            return False
                    actual_pay = min(float(payment_amount), max_allowed_for_row)
                    new_paid = round(paid + float(payment_amount), 2)
                    eff_pm = str(payment_method).strip() if payment_method else (prev_pm or "Efectivo")

                    if new_paid >= total - 0.005:
                        new_paid = round(total, 2)
                        status = 'Pagado'
                    elif new_paid > 0.005:
                        status = 'Pago parcial'
                    else:
                        status = 'Pendiente'
                    
                    from datetime import datetime
                    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    if status == 'Pagado':
                        cursor.execute("""
                            UPDATE accounts_payable
                            SET amount_paid = ?, status = ?, payment_date = ?, payment_method = ?
                            WHERE id = ?
                        """, (new_paid, status, now_str, eff_pm, account_id))
                    else:
                        cursor.execute("""
                            UPDATE accounts_payable
                            SET amount_paid = ?, status = ?, payment_method = ?
                            WHERE id = ?
                        """, (new_paid, status, eff_pm, account_id))

                    if deduct_from_open_caja and eff_pm in ("Efectivo", "Cash") and actual_pay > 0.005:
                        cursor.execute("SELECT id FROM cajas WHERE estado = 'abierta' ORDER BY id DESC LIMIT 1")
                        open_c = cursor.fetchone()
                        if open_c:
                            motivo_caja = f"Pago Cuenta por Pagar #{account_id}: {prov_name} ({desc_text or 'Abono'})"
                            cursor.execute(
                                "INSERT INTO movimientos_caja (caja_id, tipo, monto, motivo) VALUES (?, 'retiro', ?, ?)",
                                (open_c[0], actual_pay, motivo_caja)
                            )

                    conn.commit()
                    return True
                return False
        except sqlite3.Error as e:
            print(f"Error al abonar a cuenta por pagar: {e}")
            return False

    def cancel_account_payable(self, account_id, reason=""):
        """Cancela una cuenta por pagar sin eliminar su registro financiero histórico."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT notes FROM accounts_payable WHERE id = ?", (account_id,))
                row = cursor.fetchone()
                if not row:
                    return False
                prev_notes = row[0] or ""
                new_notes = f"{prev_notes} | Cancelado: {reason}".strip(" |") if reason else prev_notes
                cursor.execute("""
                    UPDATE accounts_payable
                    SET status = 'Cancelado', notes = ?
                    WHERE id = ?
                """, (new_notes, account_id))
                conn.commit()
                return True
        except sqlite3.Error as e:
            print(f"Error al cancelar cuenta por pagar: {e}")
            return False

    def get_inventory_valuation(self):
        """Obtiene el desglose de lotes activos para calcular el valor total del inventario."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT p.sku, p.name, b.id, b.remaining_quantity, b.actual_unit_cost, 
                           (b.remaining_quantity * b.actual_unit_cost) as total_value, 
                           b.received_date, b.condition
                    FROM inventory_batches b
                    JOIN products p ON b.product_id = p.id
                    WHERE b.remaining_quantity > 0
                    ORDER BY p.name, b.received_date ASC
                ''')
                return cursor.fetchall()
        except Exception as e:
            print(f"Error al obtener valorización de inventario: {e}")
            return []

    # =========================================================================
    # MÓDULO TAX MANAGEMENT Y SALES TAX REPORTS (ESTADOS UNIDOS / MULTIJURISDICCIÓN)
    # =========================================================================

    def _log_tax_audit(self, cursor, action, entity_type, entity_id, previous_data="", new_data="", user_name="Administrador"):
        from datetime import datetime
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("""
            INSERT INTO tax_audit_log (action, entity_type, entity_id, user_name, previous_data, new_data, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (action, entity_type, entity_id, user_name or "Administrador", str(previous_data), str(new_data), now_str))

    def _validate_tax_config_payload(self, name, state, rates_list=None, effective_from=None, effective_until=None):
        from decimal import Decimal, InvalidOperation
        if not name or not str(name).strip():
            return False, "El nombre de la configuración fiscal es obligatorio."
        if not state or not str(state).strip():
            return False, "El Estado (State) es obligatorio."
        if effective_from and effective_until and str(effective_until).strip():
            if str(effective_until).strip() < str(effective_from).strip():
                return False, "La fecha de finalización de vigencia no puede ser anterior a la fecha de inicio."

        if rates_list is not None:
            for idx, r in enumerate(rates_list, start=1):
                r_name = str(r.get("tax_name", "")).strip()
                r_type = str(r.get("tax_type", "")).strip()
                if not r_name or not r_type:
                    return False, f"El componente fiscal #{idx} requiere nombre y tipo de impuesto."
                try:
                    rate_dec = Decimal(str(r.get("rate", 0)))
                except (InvalidOperation, ValueError, TypeError):
                    return False, f"El porcentaje del componente '{r_name}' no es un número válido."
                if rate_dec < Decimal("0") or rate_dec > Decimal("100"):
                    return False, f"El porcentaje de '{r_name}' ({rate_dec}%) no puede ser negativo ni mayor a 100%."
        return True, "OK"

    def create_tax_configuration(
        self,
        name,
        state,
        country="USA",
        county="",
        city="",
        zip_code="",
        currency="USD",
        is_active=True,
        is_default=False,
        effective_from=None,
        effective_until=None,
        branch_name="Sucursal Principal",
        rates_list=None,
        user_name="Administrador"
    ):
        """
        Crea una configuración fiscal multijurisdiccional y sus componentes en tax_rates.
        Retorna (True, config_id, mensaje) o (False, None, error).
        """
        from datetime import datetime
        ok, msg = self._validate_tax_config_payload(name, state, rates_list, effective_from, effective_until)
        if not ok:
            return False, None, msg

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        today_str = datetime.now().strftime("%Y-%m-%d")
        eff_from = (str(effective_from).strip() if effective_from else today_str)
        eff_until = (str(effective_until).strip() if effective_until else "")
        branch = (str(branch_name).strip() if branch_name else "Sucursal Principal")

        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                # Verificar duplicidad inconsistente en la misma sucursal
                cursor.execute("""
                    SELECT id FROM tax_configurations
                    WHERE UPPER(TRIM(name)) = UPPER(TRIM(?))
                      AND UPPER(TRIM(IFNULL(branch_name, 'Sucursal Principal'))) = UPPER(TRIM(?))
                """, (name, branch))
                if cursor.fetchone():
                    return False, None, f"Ya existe una configuración fiscal llamada '{name}' para la sucursal '{branch}'."

                if is_default and is_active:
                    cursor.execute("""
                        UPDATE tax_configurations
                        SET is_default = 0
                        WHERE UPPER(TRIM(IFNULL(branch_name, 'Sucursal Principal'))) = UPPER(TRIM(?))
                    """, (branch,))

                cursor.execute("""
                    INSERT INTO tax_configurations (
                        name, branch_name, country, state, county, city, zip_code,
                        currency, is_active, is_default, effective_from, effective_until,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    str(name).strip(), branch, str(country or "USA").strip(),
                    str(state).strip(), str(county or "").strip(), str(city or "").strip(),
                    str(zip_code or "").strip(), str(currency or "USD").strip(),
                    1 if is_active else 0, 1 if (is_default and is_active) else 0,
                    eff_from, eff_until, now_str, now_str
                ))
                config_id = cursor.lastrowid

                if rates_list:
                    self._insert_tax_rates_in_tx(cursor, config_id, rates_list, eff_from, eff_until)

                self._log_tax_audit(
                    cursor, "CREATE_CONFIG", "tax_configurations", config_id,
                    previous_data="",
                    new_data=f"Name={name}, Branch={branch}, State={state}, County={county}, City={city}, ZIP={zip_code}, Active={is_active}, Default={is_default}",
                    user_name=user_name
                )
                conn.commit()
                return True, config_id, "Configuración fiscal creada correctamente."
        except sqlite3.Error as e:
            print(f"Error al crear configuración fiscal: {e}")
            return False, None, str(e)

    def _insert_tax_rates_in_tx(self, cursor, config_id, rates_list, default_from="", default_until=""):
        for idx, r in enumerate(rates_list, start=1):
            t_name = str(r.get("tax_name", "")).strip()
            t_type = str(r.get("tax_type", "State Sales Tax")).strip()
            t_rate = float(r.get("rate", 0.0) or 0.0)
            c_type = str(r.get("calculation_type", "Additive") or "Additive").strip()
            app_order = int(r.get("application_order", idx) or idx)
            r_active = 1 if r.get("is_active", True) else 0
            r_from = str(r.get("effective_from") or default_from or "").strip()
            r_until = str(r.get("effective_until") or default_until or "").strip()
            cursor.execute("""
                INSERT INTO tax_rates (
                    configuration_id, tax_name, tax_type, rate, calculation_type,
                    application_order, is_active, effective_from, effective_until
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (config_id, t_name, t_type, t_rate, c_type, app_order, r_active, r_from, r_until))

    def update_tax_configuration(
        self,
        config_id,
        name,
        state,
        country="USA",
        county="",
        city="",
        zip_code="",
        currency="USD",
        is_active=True,
        is_default=False,
        effective_from=None,
        effective_until=None,
        branch_name="Sucursal Principal",
        rates_list=None,
        user_name="Administrador"
    ):
        """
        Actualiza una configuración fiscal y sus tasas sin alterar las ventas históricas
        (las ventas pasadas conservan su snapshot en sale_tax_details).
        """
        from datetime import datetime
        ok, msg = self._validate_tax_config_payload(name, state, rates_list, effective_from, effective_until)
        if not ok:
            return False, msg

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        branch = (str(branch_name).strip() if branch_name else "Sucursal Principal")
        eff_from = str(effective_from or "").strip()
        eff_until = str(effective_until or "").strip()

        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT name, state, county, city, zip_code, is_active, is_default FROM tax_configurations WHERE id = ?", (config_id,))
                prev_cfg = cursor.fetchone()
                if not prev_cfg:
                    return False, "Configuración fiscal no encontrada."

                cursor.execute("""
                    SELECT id FROM tax_configurations
                    WHERE UPPER(TRIM(name)) = UPPER(TRIM(?))
                      AND UPPER(TRIM(IFNULL(branch_name, 'Sucursal Principal'))) = UPPER(TRIM(?))
                      AND id != ?
                """, (name, branch, config_id))
                if cursor.fetchone():
                    return False, f"Ya existe otra configuración llamada '{name}' en la sucursal '{branch}'."

                prev_rates = self.get_tax_rates(config_id, active_only=False)

                if is_default and is_active:
                    cursor.execute("""
                        UPDATE tax_configurations
                        SET is_default = 0
                        WHERE UPPER(TRIM(IFNULL(branch_name, 'Sucursal Principal'))) = UPPER(TRIM(?))
                          AND id != ?
                    """, (branch, config_id))

                cursor.execute("""
                    UPDATE tax_configurations
                    SET name = ?, branch_name = ?, country = ?, state = ?, county = ?,
                        city = ?, zip_code = ?, currency = ?, is_active = ?, is_default = ?,
                        effective_from = ?, effective_until = ?, updated_at = ?
                    WHERE id = ?
                """, (
                    str(name).strip(), branch, str(country or "USA").strip(),
                    str(state).strip(), str(county or "").strip(), str(city or "").strip(),
                    str(zip_code or "").strip(), str(currency or "USD").strip(),
                    1 if is_active else 0, 1 if (is_default and is_active) else 0,
                    eff_from, eff_until, now_str, config_id
                ))

                if rates_list is not None:
                    cursor.execute("DELETE FROM tax_rates WHERE configuration_id = ?", (config_id,))
                    self._insert_tax_rates_in_tx(cursor, config_id, rates_list, eff_from, eff_until)

                self._log_tax_audit(
                    cursor, "UPDATE_CONFIG", "tax_configurations", config_id,
                    previous_data=f"Cfg={prev_cfg}, Rates={prev_rates}",
                    new_data=f"Name={name}, Branch={branch}, State={state}, County={county}, City={city}, ZIP={zip_code}, Active={is_active}, Default={is_default}, Rates={rates_list}",
                    user_name=user_name
                )
                conn.commit()
                return True, "Configuración fiscal actualizada correctamente."
        except sqlite3.Error as e:
            print(f"Error al actualizar configuración fiscal: {e}")
            return False, str(e)

    def calculate_combined_tax_rate(self, config_id, active_only=True):
        """
        Calcula la tasa combinada (%) de una configuración fiscal usando Decimal,
        soportando tanto componentes acumulables ('Additive') como compuestos ('Compounded').
        """
        from decimal import Decimal, ROUND_HALF_UP
        rates = self.get_tax_rates(config_id, active_only=active_only)
        if not rates:
            return 0.0

        # Simulamos sobre una base de 100.0000 para soportar tanto Additive como Compounded con precisión exacta
        base = Decimal("100.0000")
        accumulated = Decimal("0.0000")
        for r in rates:
            rate_dec = Decimal(str(r["rate"]))
            calc_type = r.get("calculation_type", "Additive")
            if calc_type == "Compounded":
                comp = (base + accumulated) * (rate_dec / Decimal("100"))
            else:
                comp = base * (rate_dec / Decimal("100"))
            accumulated += comp

        combined = accumulated.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        return float(combined.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))

    def get_tax_rates(self, config_id, active_only=False, as_of_date=None):
        """Obtiene los componentes fiscales (tax_rates) de una configuración."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                sql = """
                    SELECT id, configuration_id, tax_name, tax_type, rate,
                           IFNULL(calculation_type, 'Additive'), IFNULL(application_order, 1),
                           IFNULL(is_active, 1), IFNULL(effective_from, ''), IFNULL(effective_until, '')
                    FROM tax_rates
                    WHERE configuration_id = ?
                """
                params = [config_id]
                if active_only:
                    sql += " AND IFNULL(is_active, 1) = 1"
                sql += " ORDER BY IFNULL(application_order, 1) ASC, id ASC"
                cursor.execute(sql, params)
                rows = cursor.fetchall()

                result = []
                for row in rows:
                    r_from = row[8] or ""
                    r_until = row[9] or ""
                    if as_of_date:
                        if r_from and str(as_of_date) < r_from:
                            continue
                        if r_until and str(as_of_date) > r_until:
                            continue
                    result.append({
                        "id": row[0],
                        "configuration_id": row[1],
                        "tax_name": row[2],
                        "tax_type": row[3],
                        "rate": float(row[4] or 0.0),
                        "calculation_type": row[5] or "Additive",
                        "application_order": int(row[6] or 1),
                        "is_active": bool(row[7]),
                        "effective_from": r_from,
                        "effective_until": r_until
                    })
                return result
        except sqlite3.Error as e:
            print(f"Error al obtener tax_rates: {e}")
            return []

    def get_tax_configurations(self, branch_name=None, active_only=False):
        """
        AUD-PERF-01: Obtiene todas las configuraciones fiscales con su tasa combinada vigente y sus componentes
        en una sola conexión SQLite sin consultas N+1.
        """
        from decimal import Decimal, ROUND_HALF_UP
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                sql = """
                    SELECT id, name, IFNULL(branch_name, 'Sucursal Principal'), IFNULL(country, 'USA'),
                           state, IFNULL(county, ''), IFNULL(city, ''), IFNULL(zip_code, ''),
                           IFNULL(currency, 'USD'), IFNULL(is_active, 1), IFNULL(is_default, 0),
                           IFNULL(effective_from, ''), IFNULL(effective_until, ''),
                           IFNULL(created_at, ''), IFNULL(updated_at, '')
                    FROM tax_configurations
                    WHERE 1=1
                """
                params = []
                if branch_name and branch_name != "Todas":
                    sql += " AND UPPER(TRIM(IFNULL(branch_name, 'Sucursal Principal'))) = UPPER(TRIM(?))"
                    params.append(branch_name)
                if active_only:
                    sql += " AND IFNULL(is_active, 1) = 1"
                sql += " ORDER BY is_default DESC, is_active DESC, id DESC"
                cursor.execute(sql, params)
                rows = cursor.fetchall()

                if not rows:
                    return []

                cfg_ids = [r[0] for r in rows]
                placeholders = ",".join("?" for _ in cfg_ids)
                cursor.execute(f"""
                    SELECT id, configuration_id, tax_name, tax_type, rate,
                           IFNULL(calculation_type, 'Additive'), IFNULL(application_order, 1),
                           IFNULL(is_active, 1), IFNULL(effective_from, ''), IFNULL(effective_until, '')
                    FROM tax_rates
                    WHERE configuration_id IN ({placeholders})
                    ORDER BY IFNULL(application_order, 1) ASC, id ASC
                """, cfg_ids)
                all_rate_rows = cursor.fetchall()

            rates_by_cfg = {cid: [] for cid in cfg_ids}
            for r_row in all_rate_rows:
                cid = r_row[1]
                if cid in rates_by_cfg:
                    rates_by_cfg[cid].append({
                        "id": r_row[0],
                        "configuration_id": cid,
                        "tax_name": r_row[2],
                        "tax_type": r_row[3],
                        "rate": float(r_row[4] or 0.0),
                        "calculation_type": r_row[5] or "Additive",
                        "application_order": int(r_row[6] or 1),
                        "is_active": bool(r_row[7]),
                        "effective_from": r_row[8] or "",
                        "effective_until": r_row[9] or ""
                    })

            configs = []
            for row in rows:
                cid = row[0]
                rates = rates_by_cfg.get(cid, [])
                base = Decimal("100.0000")
                accumulated = Decimal("0.0000")
                for r in rates:
                    if not r["is_active"]:
                        continue
                    rate_dec = Decimal(str(r["rate"]))
                    if r.get("calculation_type") == "Compounded":
                        comp = (base + accumulated) * (rate_dec / Decimal("100"))
                    else:
                        comp = base * (rate_dec / Decimal("100"))
                    accumulated += comp
                combined = float(accumulated.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))

                configs.append({
                    "id": cid,
                    "name": row[1],
                    "branch_name": row[2],
                    "country": row[3],
                    "state": row[4],
                    "county": row[5],
                    "city": row[6],
                    "zip_code": row[7],
                    "currency": row[8],
                    "is_active": bool(row[9]),
                    "is_default": bool(row[10]),
                    "effective_from": row[11],
                    "effective_until": row[12],
                    "created_at": row[13],
                    "updated_at": row[14],
                    "combined_rate": combined,
                    "rates": rates
                })
            return configs
        except sqlite3.Error as e:
            print(f"Error al obtener configuraciones fiscales: {e}")
            return []

    def get_tax_configuration_by_id(self, config_id):
        configs = self.get_tax_configurations()
        for c in configs:
            if c["id"] == config_id:
                return c
        return None

    def get_default_tax_configuration(self, branch_name=None, as_of_date=None):
        """
        Obtiene la configuración fiscal activa y vigente para la sucursal solicitada.
        Si branch_name se especifica explícitamente, filtra estrictamente por esa sucursal.
        Si branch_name es None (llamada general desde el POS), prioriza 'Sucursal Principal'
        y si el usuario nombró a su sucursal de otra forma (ej. 'MAIN'), toma la activa predeterminada.
        """
        from datetime import datetime
        check_date = str(as_of_date or datetime.now().strftime("%Y-%m-%d"))[:10]

        def _filter_valid(cfg_list):
            res = []
            for c in cfg_list:
                ef_from = (c.get("effective_from") or "")[:10]
                ef_until = (c.get("effective_until") or "")[:10]
                if ef_from and check_date < ef_from:
                    continue
                if ef_until and check_date > ef_until:
                    continue
                res.append(c)
            return res

        if branch_name is not None:
            branch = str(branch_name).strip() or "Sucursal Principal"
            valid_configs = _filter_valid(self.get_tax_configurations(branch_name=branch, active_only=True))
        else:
            valid_configs = _filter_valid(self.get_tax_configurations(branch_name="Sucursal Principal", active_only=True))
            if not valid_configs:
                valid_configs = _filter_valid(self.get_tax_configurations(branch_name=None, active_only=True))

        if not valid_configs:
            return None

        for c in valid_configs:
            if c.get("is_default"):
                return c
        return valid_configs[0]

    def set_tax_configuration_active(self, config_id, is_active, is_default=None, user_name="Administrador"):
        from datetime import datetime
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT name, branch_name, is_active, is_default FROM tax_configurations WHERE id = ?", (config_id,))
                row = cursor.fetchone()
                if not row:
                    return False, "Configuración fiscal no encontrada."
                name, branch, prev_act, prev_def = row

                new_act = 1 if is_active else 0
                new_def = (1 if is_default else 0) if is_default is not None else (prev_def if new_act else 0)

                if new_def and new_act:
                    cursor.execute("""
                        UPDATE tax_configurations
                        SET is_default = 0
                        WHERE UPPER(TRIM(IFNULL(branch_name, 'Sucursal Principal'))) = UPPER(TRIM(?))
                          AND id != ?
                    """, (branch or "Sucursal Principal", config_id))

                cursor.execute("""
                    UPDATE tax_configurations
                    SET is_active = ?, is_default = ?, updated_at = ?
                    WHERE id = ?
                """, (new_act, new_def, now_str, config_id))

                self._log_tax_audit(
                    cursor, "TOGGLE_ACTIVE", "tax_configurations", config_id,
                    previous_data=f"Active={prev_act}, Default={prev_def}",
                    new_data=f"Active={new_act}, Default={new_def}",
                    user_name=user_name
                )
                conn.commit()
                st_txt = "activada" if new_act else "desactivada"
                return True, f"Configuración '{name}' {st_txt} correctamente."
        except sqlite3.Error as e:
            return False, str(e)

    def duplicate_tax_configuration(self, config_id, new_name=None, branch_name=None, user_name="Administrador"):
        """Duplica una configuración fiscal existente junto con todos sus componentes fiscales."""
        src = self.get_tax_configuration_by_id(config_id)
        if not src:
            return False, None, "Configuración origen no encontrada."

        dup_name = new_name or f"{src['name']} (Copia)"
        dup_branch = branch_name or src["branch_name"]
        ok, new_id, msg = self.create_tax_configuration(
            name=dup_name,
            state=src["state"],
            country=src["country"],
            county=src["county"],
            city=src["city"],
            zip_code=src["zip_code"],
            currency=src["currency"],
            is_active=True,
            is_default=False,
            effective_from=src["effective_from"],
            effective_until=src["effective_until"],
            branch_name=dup_branch,
            rates_list=src["rates"],
            user_name=user_name
        )
        return ok, new_id, msg

    def delete_tax_configuration(self, config_id, user_name="Administrador"):
        """
        Elimina una configuración fiscal SOLO si no tiene ventas/operaciones relacionadas.
        Si tiene operaciones relacionadas, impide su eliminación física y únicamente la desactiva.
        """
        from datetime import datetime
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT name FROM tax_configurations WHERE id = ?", (config_id,))
                row = cursor.fetchone()
                if not row:
                    return False, "Configuración fiscal no encontrada."
                cfg_name = row[0]

                cursor.execute("SELECT COUNT(*) FROM sale_tax_details WHERE configuration_id = ?", (config_id,))
                used_details = int(cursor.fetchone()[0] or 0)
                cursor.execute("SELECT COUNT(*) FROM sales WHERE tax_config_id = ?", (config_id,))
                used_sales = int(cursor.fetchone()[0] or 0)

                if (used_details + used_sales) > 0:
                    cursor.execute("""
                        UPDATE tax_configurations
                        SET is_active = 0, is_default = 0, updated_at = ?
                        WHERE id = ?
                    """, (now_str, config_id))
                    self._log_tax_audit(
                        cursor, "DEACTIVATE_PROTECTED_DELETE", "tax_configurations", config_id,
                        previous_data=f"Name={cfg_name}, SalesCount={used_sales}",
                        new_data="is_active=0 (Eliminación física bloqueada por tener operaciones asociadas)",
                        user_name=user_name
                    )
                    conn.commit()
                    return (
                        False,
                        f"La configuración '{cfg_name}' tiene ventas registradas y no puede eliminarse físicamente. "
                        f"Se ha desactivado automáticamente para proteger la integridad histórica."
                    )

                cursor.execute("DELETE FROM tax_rates WHERE configuration_id = ?", (config_id,))
                cursor.execute("DELETE FROM tax_configurations WHERE id = ?", (config_id,))
                self._log_tax_audit(
                    cursor, "DELETE_CONFIG", "tax_configurations", config_id,
                    previous_data=f"Name={cfg_name}",
                    new_data="DELETED",
                    user_name=user_name
                )
                conn.commit()
                return True, f"Configuración '{cfg_name}' eliminada correctamente."
        except sqlite3.Error as e:
            return False, str(e)

    def calculate_sale_taxes(
        self,
        items,
        discount=0.0,
        tax_mode="TAX",
        config_id=None,
        branch_name=None,
        as_of_date=None
    ):
        """
        Motor de cálculo fiscal con precisión Decimal a 3 decimales (ROUND_HALF_UP).
        Política de redondeo:
          - Cada subtotal, porcentaje e importe de impuesto por jurisdicción se redondea a 3 decimales (0.001) con ROUND_HALF_UP.
          - Si existe descuento en la venta, se distribuye proporcionalmente entre la base gravable y no gravable.
          - Soporta componentes 'Additive' (tasa sobre base gravable) y 'Compounded' (tasa sobre base + impuestos previos).
        items: Lista de tuplas (product_id, qty, price) o dicts {'product_id', 'quantity', 'price', 'is_taxable'}.
        """
        from decimal import Decimal, ROUND_HALF_UP
        from datetime import datetime

        THREE_PLACES = Decimal("0.001")
        check_date = str(as_of_date or datetime.now().strftime("%Y-%m-%d"))[:10]

        gross_taxable = Decimal("0.000")
        gross_non_taxable = Decimal("0.000")

        with self.get_connection() as conn:
            cursor = conn.cursor()
            for it in (items or []):
                if isinstance(it, dict):
                    p_id = it.get("product_id")
                    qty = Decimal(str(it.get("quantity", 0) or 0))
                    price = Decimal(str(it.get("price", 0) or 0))
                    explicit_taxable = it.get("is_taxable")
                else:
                    p_id = it[0]
                    qty = Decimal(str(it[1] or 0))
                    price = Decimal(str(it[2] or 0))
                    explicit_taxable = it[3] if len(it) > 3 and isinstance(it[3], bool) else None

                line_total = (qty * price).quantize(THREE_PLACES, rounding=ROUND_HALF_UP)
                if explicit_taxable is not None:
                    is_taxable = bool(explicit_taxable)
                elif p_id is not None:
                    cursor.execute("SELECT IFNULL(is_taxable, 1) FROM products WHERE id = ?", (p_id,))
                    r = cursor.fetchone()
                    is_taxable = bool(int(r[0])) if r else True
                else:
                    is_taxable = True

                if is_taxable:
                    gross_taxable += line_total
                else:
                    gross_non_taxable += line_total

        gross_subtotal = (gross_taxable + gross_non_taxable).quantize(THREE_PLACES, rounding=ROUND_HALF_UP)
        disc_dec = max(Decimal("0.000"), Decimal(str(discount or 0.0))).quantize(THREE_PLACES, rounding=ROUND_HALF_UP)
        if disc_dec > gross_subtotal:
            disc_dec = gross_subtotal

        net_subtotal = (gross_subtotal - disc_dec).quantize(THREE_PLACES, rounding=ROUND_HALF_UP)

        if gross_subtotal > Decimal("0.000"):
            taxable_ratio = gross_taxable / gross_subtotal
            taxable_discount = (disc_dec * taxable_ratio).quantize(THREE_PLACES, rounding=ROUND_HALF_UP)
            net_taxable = max(Decimal("0.000"), (gross_taxable - taxable_discount).quantize(THREE_PLACES, rounding=ROUND_HALF_UP))
            net_non_taxable = max(Decimal("0.000"), (net_subtotal - net_taxable).quantize(THREE_PLACES, rounding=ROUND_HALF_UP))
        else:
            net_taxable = Decimal("0.000")
            net_non_taxable = Decimal("0.000")

        # Obtener configuración fiscal aplicable
        cfg = None
        if config_id:
            cand = self.get_tax_configuration_by_id(config_id)
            if cand and cand.get("is_active"):
                ef_from = (cand.get("effective_from") or "")[:10]
                ef_until = (cand.get("effective_until") or "")[:10]
                if (not ef_from or check_date >= ef_from) and (not ef_until or check_date <= ef_until):
                    cfg = cand
        else:
            cfg = self.get_default_tax_configuration(branch_name=branch_name, as_of_date=check_date)

        has_active_config = cfg is not None
        eff_mode = "TAX" if (str(tax_mode).upper() == "TAX" and has_active_config) else "NO_TAX"

        tax_breakdown = []
        total_tax = Decimal("0.000")
        combined_rate = 0.0

        if eff_mode == "TAX" and cfg:
            active_rates = self.get_tax_rates(cfg["id"], active_only=True, as_of_date=check_date)
            combined_rate = self.calculate_combined_tax_rate(cfg["id"], active_only=True)
            accumulated_tax = Decimal("0.000")

            jurisdiction_parts = [p for p in [cfg.get("state", ""), cfg.get("county", ""), cfg.get("city", ""), cfg.get("zip_code", "")] if p]
            jurisdiction_str = " / ".join(jurisdiction_parts) if jurisdiction_parts else cfg.get("name", "US Jurisdiction")

            for r in active_rates:
                rate_dec = Decimal(str(r["rate"])).quantize(THREE_PLACES, rounding=ROUND_HALF_UP)
                calc_type = r.get("calculation_type", "Additive")
                if net_taxable > Decimal("0.000"):
                    base_for_rate = (net_taxable + accumulated_tax) if calc_type == "Compounded" else net_taxable
                    t_amt = (base_for_rate * rate_dec / Decimal("100")).quantize(THREE_PLACES, rounding=ROUND_HALF_UP)
                else:
                    base_for_rate = Decimal("0.000")
                    t_amt = Decimal("0.000")

                accumulated_tax += t_amt
                tax_breakdown.append({
                    "tax_rate_id": r["id"],
                    "tax_name": r["tax_name"],
                    "tax_type": r["tax_type"],
                    "rate": float(rate_dec),
                    "calculation_type": calc_type,
                    "taxable_amount": float(base_for_rate),
                    "tax_amount": float(t_amt),
                    "state": cfg.get("state", ""),
                    "county": cfg.get("county", ""),
                    "city": cfg.get("city", ""),
                    "jurisdiction": jurisdiction_str
                })

            total_tax = accumulated_tax.quantize(THREE_PLACES, rounding=ROUND_HALF_UP)

        total_amount = (net_subtotal + total_tax).quantize(THREE_PLACES, rounding=ROUND_HALF_UP)

        return {
            "tax_mode": eff_mode,
            "has_active_config": has_active_config,
            "configuration_id": cfg["id"] if cfg else None,
            "configuration_name": cfg["name"] if cfg else "Sin Configuración Activa",
            "combined_rate": combined_rate,
            "gross_subtotal": float(gross_subtotal),
            "discount_applied": float(disc_dec),
            "subtotal_amount": float(net_subtotal),
            "taxable_amount": float(net_taxable),
            "non_taxable_amount": float(net_non_taxable),
            "total_tax": float(total_tax),
            "total_amount": float(total_amount),
            "tax_breakdown": tax_breakdown
        }

    def preview_return_sale_items(self, ticket_number, return_items):
        """
        Calcula de forma exacta (solo lectura, sin modificar la BD) el reembolso esperado
        al devolver las unidades seleccionadas de un ticket de venta.
        """
        from decimal import Decimal, ROUND_HALF_UP
        TWO_PLACES = Decimal("0.001")

        try:
            tk_info = self.get_sale_items_for_return(ticket_number)
            if not tk_info:
                return False, f"Ticket '{ticket_number}' no encontrado.", {}
            if tk_info["status"] == "cancelada":
                return False, "El ticket ya está completamente cancelado.", {}

            sd_map = {it["product_id"]: it for it in tk_info["items"]}
            total_current_qty = sum(int(it["quantity"]) for it in tk_info["items"])
            total_return_req = 0

            for it in (return_items or []):
                pid = int(it.get("product_id", 0))
                rq = int(it.get("return_qty", 0))
                if rq <= 0:
                    continue
                if pid not in sd_map:
                    return False, f"El producto ID #{pid} no pertenece al ticket {tk_info['ticket_number']}.", {}
                if rq > int(sd_map[pid]["quantity"]):
                    return False, f"No puede devolver {rq} unidades de '{sd_map[pid]['name']}' (disponibles en ticket: {sd_map[pid]['quantity']}).", {}
                total_return_req += rq

            if total_return_req <= 0:
                return True, "Seleccione al menos 1 unidad para devolver.", {
                    "is_full_return": False,
                    "total_return_qty": 0,
                    "total_ticket_qty": total_current_qty,
                    "returned_gross_total": 0.0,
                    "reversed_discount": 0.0,
                    "returned_subtotal": 0.0,
                    "reversed_tax": 0.0,
                    "refunded_total": 0.0,
                    "new_sale_total": float(tk_info["total_amount"]),
                    "payment_method": tk_info["payment_method"],
                }

            if total_return_req == total_current_qty:
                gross_all = sum(
                    (Decimal(str(it["quantity"])) * Decimal(str(it["price_at_sale"]))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                    for it in tk_info["items"]
                )
                return True, "Devolución total del ticket.", {
                    "is_full_return": True,
                    "total_return_qty": total_return_req,
                    "total_ticket_qty": total_current_qty,
                    "returned_gross_total": float(gross_all),
                    "reversed_discount": float(tk_info["discount_applied"]),
                    "returned_subtotal": float(tk_info["subtotal_amount"]),
                    "reversed_tax": float(tk_info["tax_amount"]),
                    "refunded_total": float(tk_info["total_amount"]),
                    "new_sale_total": 0.0,
                    "payment_method": tk_info["payment_method"],
                }

            current_gross_sub = sum(
                (Decimal(str(it["quantity"])) * Decimal(str(it["price_at_sale"]))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                for it in tk_info["items"]
            )
            current_disc = max(Decimal("0.000"), Decimal(str(tk_info["discount_applied"] or 0.0))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            if current_gross_sub > Decimal("0.000") and current_disc > Decimal("0.000"):
                effective_net_ratio = max(Decimal("0.000"), (current_gross_sub - current_disc) / current_gross_sub)
            else:
                effective_net_ratio = Decimal("1.000")

            returned_gross_taxable = Decimal("0.000")
            returned_gross_non_taxable = Decimal("0.000")
            for it in (return_items or []):
                pid = int(it.get("product_id", 0))
                rq = int(it.get("return_qty", 0))
                if rq <= 0:
                    continue
                row = sd_map[pid]
                line_ret = (Decimal(str(rq)) * Decimal(str(row["price_at_sale"]))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                if int(row["is_taxable"]) == 1:
                    returned_gross_taxable += line_ret
                else:
                    returned_gross_non_taxable += line_ret

            returned_gross_total = (returned_gross_taxable + returned_gross_non_taxable).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            returned_taxable_sub = (returned_gross_taxable * effective_net_ratio).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            returned_non_taxable_sub = (returned_gross_non_taxable * effective_net_ratio).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            returned_subtotal = (returned_taxable_sub + returned_non_taxable_sub).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            reversed_discount = max(Decimal("0.000"), (returned_gross_total - returned_subtotal).quantize(TWO_PLACES, rounding=ROUND_HALF_UP))

            reversed_tax_total = Decimal("0.000")
            if tk_info["tax_mode"] == "TAX" and returned_taxable_sub > Decimal("0.000"):
                acc_rev_tax = Decimal("0.000")
                for ot in tk_info["tax_details"]:
                    rate_dec = Decimal(str(ot["rate"]))
                    base_ret = (returned_taxable_sub + acc_rev_tax) if ot["calculation_type"] == "Compounded" else returned_taxable_sub
                    rev_t = (base_ret * rate_dec / Decimal("100")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                    rev_t = min(Decimal(str(ot["tax_amount"])), rev_t)
                    acc_rev_tax += rev_t
                reversed_tax_total = acc_rev_tax

            refund_to_customer = (returned_subtotal + reversed_tax_total).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            new_sale_tot = max(Decimal("0.000"), Decimal(str(tk_info["total_amount"] or 0.0)) - refund_to_customer)

            return True, "Cálculo de devolución parcial listo.", {
                "is_full_return": False,
                "total_return_qty": total_return_req,
                "total_ticket_qty": total_current_qty,
                "returned_gross_total": float(returned_gross_total),
                "reversed_discount": float(reversed_discount),
                "returned_subtotal": float(returned_subtotal),
                "reversed_tax": float(reversed_tax_total),
                "refunded_total": float(refund_to_customer),
                "new_sale_total": float(new_sale_tot),
                "payment_method": tk_info["payment_method"],
            }
        except Exception as e:
            print(f"Error en preview_return_sale_items: {e}")
            return False, str(e), {}

    def return_sale_items(self, ticket_number, return_items, reason="Devolución parcial de cliente"):
        """
        Procesa una devolución parcial o total sobre un ticket de venta:
        1. Restituye el stock y lote FIFO de las unidades devueltas.
        2. Revierte proporcionalmente los impuestos originalmente cobrados (usando el snapshot de sale_tax_details).
        3. Reduce el saldo de Sales Tax Payable por el impuesto revertido.
        4. Registra la trazabilidad en sales.notes y ajusta caja cuando corresponde.
        return_items: Lista de dicts [{'product_id': int, 'return_qty': int}]
        """
        from decimal import Decimal, ROUND_HALF_UP
        from datetime import datetime
        TWO_PLACES = Decimal("0.001")

        full_cancel_payload = None

        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT id, ticket_number, subtotal_amount, tax_amount, total_amount, payment_method,
                           caja_id, IFNULL(status, 'completada'), IFNULL(tax_mode, 'NO_TAX'),
                           tax_config_id, IFNULL(discount_applied, 0.0), IFNULL(notes, '')
                    FROM sales
                    WHERE UPPER(ticket_number) = UPPER(?)
                """, (str(ticket_number).strip(),))
                sale = cursor.fetchone()
                if not sale:
                    return False, f"Ticket '{ticket_number}' no encontrado.", {}

                sale_id, real_ticket_number, sub_amt, tax_amt, tot_amt, pay_method, sale_caja_id, status, tax_mode, cfg_id, disc, orig_notes = sale
                if status == "cancelada":
                    return False, "El ticket ya está completamente cancelado.", {}

                # Obtener detalles actuales activos de la venta
                cursor.execute("""
                    SELECT sd.id, sd.product_id, sd.quantity, sd.price_at_sale, sd.unit_cost_at_sale,
                           IFNULL(p.is_taxable, 1), p.name, IFNULL(p.sku, '')
                    FROM sale_details sd
                    JOIN products p ON sd.product_id = p.id
                    WHERE sd.sale_id = ? AND sd.quantity > 0
                """, (sale_id,))
                sd_rows = cursor.fetchall()
                sd_map = {r[1]: r for r in sd_rows}

                # Si la devolución cubre todas las unidades restantes del ticket, delegar a cancel_sale tras cerrar esta conexión
                total_current_qty = sum(int(r[2] or 0) for r in sd_rows)
                total_return_req = sum(int(it.get("return_qty", 0)) for it in return_items if int(it.get("return_qty", 0)) > 0)
                if total_return_req <= 0:
                    return False, "Seleccione al menos 1 unidad para devolver.", {}

                returned_items_detail = []
                for it in return_items:
                    pid = int(it.get("product_id", 0))
                    rq = int(it.get("return_qty", 0))
                    if rq <= 0:
                        continue
                    if pid not in sd_map:
                        return False, f"El producto ID #{pid} no pertenece al ticket {real_ticket_number}.", {}
                    if rq > int(sd_map[pid][2]):
                        return False, f"No puede devolver {rq} unidades de '{sd_map[pid][6]}' (vendidas: {sd_map[pid][2]}).", {}
                    returned_items_detail.append({
                        "product_id": pid,
                        "sku": sd_map[pid][7],
                        "name": sd_map[pid][6],
                        "return_qty": rq,
                        "unit_price": float(sd_map[pid][3] or 0.0),
                        "line_total": float((Decimal(str(rq)) * Decimal(str(sd_map[pid][3] or 0.0))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP))
                    })

                if total_return_req == total_current_qty:
                    full_cancel_payload = {
                        "ticket_number": real_ticket_number,
                        "returned_subtotal": float(sub_amt if (sub_amt is not None and float(sub_amt) > 0) else (float(tot_amt or 0.0) - float(tax_amt or 0.0))),
                        "reversed_tax": float(tax_amt or 0.0),
                        "reversed_discount": float(disc or 0.0),
                        "refunded_total": float(tot_amt or 0.0),
                        "new_sale_total": 0.0,
                        "is_full_return": True,
                        "payment_method": pay_method or "Efectivo",
                        "returned_items_detail": returned_items_detail,
                    }
                else:
                    # Devolución parcial: calcular subtotal bruto actual y descuento proporcional (AUD-FIN-01)
                    current_gross_sub = sum(
                        (Decimal(str(r[2] or 0)) * Decimal(str(r[3] or 0))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                        for r in sd_rows
                    )
                    current_disc = max(Decimal("0.000"), Decimal(str(disc or 0.0))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                    if current_gross_sub > Decimal("0.000") and current_disc > Decimal("0.000"):
                        effective_net_ratio = max(Decimal("0.000"), (current_gross_sub - current_disc) / current_gross_sub)
                    else:
                        effective_net_ratio = Decimal("1.000")

                    returned_gross_taxable = Decimal("0.000")
                    returned_gross_non_taxable = Decimal("0.000")

                    for it in return_items:
                        pid = int(it.get("product_id", 0))
                        rq = int(it.get("return_qty", 0))
                        if rq <= 0:
                            continue
                        sd_id, _, cur_q, price_sale, cost_sale, is_taxable, pname, psku = sd_map[pid]
                        line_ret = (Decimal(str(rq)) * Decimal(str(price_sale))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                        if int(is_taxable) == 1:
                            returned_gross_taxable += line_ret
                        else:
                            returned_gross_non_taxable += line_ret

                        # Actualizar sale_details y restituir stock + lote FIFO
                        new_q = int(cur_q) - rq
                        cursor.execute("UPDATE sale_details SET quantity = ? WHERE id = ?", (new_q, sd_id))
                        cursor.execute("UPDATE products SET current_stock = current_stock + ? WHERE id = ?", (rq, pid))
                        cursor.execute("""
                            INSERT INTO inventory_batches (
                                product_id, quantity, remaining_quantity, actual_unit_cost, condition
                            ) VALUES (?, ?, ?, ?, ?)
                        """, (pid, rq, rq, cost_sale, f"Devolución parcial {real_ticket_number}"))

                    returned_gross_total = (returned_gross_taxable + returned_gross_non_taxable).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                    returned_taxable_sub = (returned_gross_taxable * effective_net_ratio).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                    returned_non_taxable_sub = (returned_gross_non_taxable * effective_net_ratio).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                    returned_subtotal = (returned_taxable_sub + returned_non_taxable_sub).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                    reversed_discount = max(Decimal("0.000"), (returned_gross_total - returned_subtotal).quantize(TWO_PLACES, rounding=ROUND_HALF_UP))
                    new_sale_disc = max(Decimal("0.000"), (current_disc - reversed_discount).quantize(TWO_PLACES, rounding=ROUND_HALF_UP))

                    # Revertir proporcionalmente cada componente fiscal en sale_tax_details usando las tasas originales
                    reversed_tax_total = Decimal("0.000")
                    if tax_mode == "TAX" and returned_taxable_sub > Decimal("0.000"):
                        cursor.execute("""
                            SELECT id, tax_rate_id, tax_name_snapshot, tax_type_snapshot,
                                   jurisdiction_snapshot, state_snapshot, county_snapshot,
                                   city_snapshot, rate_snapshot, calculation_type_snapshot,
                                   taxable_amount, tax_amount
                            FROM sale_tax_details
                            WHERE sale_id = ? AND IFNULL(is_reversed, 0) = 0 AND tax_amount > 0
                            ORDER BY id ASC
                        """, (sale_id,))
                        orig_taxes = cursor.fetchall()
                        acc_rev_tax = Decimal("0.000")
                        for ot in orig_taxes:
                            (ot_id, tr_id, t_name, t_type, jur, st_s, co_s, ci_s,
                             rate_s, calc_s, orig_taxable, orig_t_amt) = ot
                            rate_dec = Decimal(str(rate_s))
                            base_ret = (returned_taxable_sub + acc_rev_tax) if calc_s == "Compounded" else returned_taxable_sub
                            rev_t = (base_ret * rate_dec / Decimal("100")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                            rev_t = min(Decimal(str(orig_t_amt)), rev_t)
                            acc_rev_tax += rev_t

                            new_taxable = max(Decimal("0.000"), Decimal(str(orig_taxable)) - base_ret)
                            new_t_amt = max(Decimal("0.000"), Decimal(str(orig_t_amt)) - rev_t)
                            cursor.execute("""
                                UPDATE sale_tax_details
                                SET taxable_amount = ?, tax_amount = ?
                                WHERE id = ?
                            """, (float(new_taxable), float(new_t_amt), ot_id))

                        reversed_tax_total = acc_rev_tax

                    refund_to_customer = (returned_subtotal + reversed_tax_total).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                    eff_prev_sub = Decimal(str(sub_amt if (sub_amt is not None and float(sub_amt) > 0) else (float(tot_amt or 0.0) - float(tax_amt or 0.0))))
                    new_sale_sub = max(Decimal("0.000"), eff_prev_sub - returned_subtotal)
                    new_sale_tax = max(Decimal("0.000"), Decimal(str(tax_amt or 0.0)) - reversed_tax_total)
                    new_sale_tot = max(Decimal("0.000"), Decimal(str(tot_amt or 0.0)) - refund_to_customer)

                    items_txt = ", ".join(f"{d['return_qty']}x {d['name']}" for d in returned_items_detail)
                    ts_note = datetime.now().strftime("%Y-%m-%d %H:%M")
                    ret_note = f"[Devolución parcial {ts_note}: {items_txt} | Reembolso: ${float(refund_to_customer):,.3f} | Motivo: {reason}]"
                    updated_notes = f"{orig_notes} {ret_note}".strip()

                    cursor.execute("""
                        UPDATE sales
                        SET subtotal_amount = ?, tax_amount = ?, total_amount = ?, discount_applied = ?, notes = ?
                        WHERE id = ?
                    """, (float(new_sale_sub), float(new_sale_tax), float(new_sale_tot), float(new_sale_disc), updated_notes, sale_id))

                    ret_caja_id = sale_caja_id
                    if pay_method in ("Efectivo", "Cash") and refund_to_customer > Decimal("0.000"):
                        cursor.execute("SELECT id FROM cajas WHERE estado = 'abierta' LIMIT 1")
                        open_caja = cursor.fetchone()
                        if open_caja:
                            ret_caja_id = open_caja[0]
                        if open_caja and sale_caja_id != open_caja[0]:
                            # AUD-FIN-02: Si la venta pertenecía a una caja anterior YA CERRADA, compensamos en la caja cerrada
                            # con un movimiento de ajuste de registro para que su corte histórico cerrado no se descuadre,
                            # mientras el efectivo físico sale de la caja abierta actual.
                            if sale_caja_id:
                                cursor.execute("SELECT estado FROM cajas WHERE id = ?", (sale_caja_id,))
                                orig_c_row = cursor.fetchone()
                                if orig_c_row and orig_c_row[0] == "cerrada":
                                    cursor.execute("""
                                        INSERT INTO movimientos_caja (caja_id, tipo, monto, motivo)
                                        VALUES (?, 'ingreso', ?, ?)
                                    """, (sale_caja_id, float(refund_to_customer), f"Compensación contable corte cerrado por devolución parcial en Caja #{open_caja[0]} ({real_ticket_number})"))
                            cursor.execute("""
                                INSERT INTO movimientos_caja (caja_id, tipo, monto, motivo)
                                VALUES (?, 'retiro', ?, ?)
                            """, (open_caja[0], float(refund_to_customer), f"Devolución parcial ticket #{real_ticket_number}"))

                    # Registrar movimiento histórico estructurado en sale_returns y sale_return_items
                    cursor.execute("""
                        SELECT IFNULL(c.name, 'Mostrador')
                        FROM sales s
                        LEFT JOIN customers c ON s.customer_id = c.id
                        WHERE s.id = ?
                    """, (sale_id,))
                    cust_row = cursor.fetchone()
                    ret_cust_name = cust_row[0] if cust_row else "Mostrador"
                    ret_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    cursor.execute("""
                        INSERT INTO sale_returns (
                            sale_id, ticket_number, return_date, return_type, customer_name,
                            payment_method, returned_subtotal, reversed_discount, reversed_tax,
                            refunded_total, reason, caja_id
                        ) VALUES (?, ?, ?, 'Parcial', ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        sale_id, real_ticket_number, ret_now, ret_cust_name,
                        pay_method or "Efectivo", float(returned_subtotal), float(reversed_discount),
                        float(reversed_tax_total), float(refund_to_customer),
                        str(reason or "Devolución parcial de cliente"), ret_caja_id
                    ))
                    partial_ret_id = cursor.lastrowid
                    for d_item in returned_items_detail:
                        cursor.execute("""
                            INSERT INTO sale_return_items (
                                return_id, product_id, sku, product_name, quantity, unit_price, line_total
                            ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        """, (
                            partial_ret_id, d_item["product_id"], d_item["sku"], d_item["name"],
                            int(d_item["return_qty"]), float(d_item["unit_price"]), float(d_item["line_total"])
                        ))

                    conn.commit()
                    return True, "Devolución parcial de venta e impuestos procesada correctamente.", {
                        "return_id": partial_ret_id,
                        "ticket_number": real_ticket_number,
                        "returned_subtotal": float(returned_subtotal),
                        "reversed_tax": float(reversed_tax_total),
                        "reversed_discount": float(reversed_discount),
                        "refunded_total": float(refund_to_customer),
                        "new_sale_total": float(new_sale_tot),
                        "is_full_return": False,
                        "payment_method": pay_method or "Efectivo",
                        "returned_items_detail": returned_items_detail,
                    }

            if full_cancel_payload is not None:
                ok, msg = self.cancel_sale(full_cancel_payload["ticket_number"], reason=reason)
                return ok, msg, full_cancel_payload
            return False, "No se pudo procesar la devolución.", {}
        except Exception as e:
            print(f"Error en return_sale_items: {e}")
            return False, str(e), {}

    def get_sale_returns_report(self, start_date=None, end_date=None, return_type="Todas", search_query=""):
        """
        Consulta histórica de solo lectura de devoluciones de clientes (Parciales y Totales).
        Permite filtrar por fecha/rango personalizado, tipo y texto sin alterar ningún registro.
        Retorna dict con 'rows' y 'summary' (totales acumulados del período).
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                sql = """
                    SELECT
                        sr.id,
                        sr.sale_id,
                        sr.ticket_number,
                        sr.return_date,
                        sr.return_type,
                        IFNULL(sr.customer_name, 'Mostrador'),
                        IFNULL(sr.payment_method, 'Efectivo'),
                        IFNULL(sr.returned_subtotal, 0.0),
                        IFNULL(sr.reversed_discount, 0.0),
                        IFNULL(sr.reversed_tax, 0.0),
                        IFNULL(sr.refunded_total, 0.0),
                        IFNULL(sr.reason, ''),
                        IFNULL((SELECT SUM(sri.quantity) FROM sale_return_items sri WHERE sri.return_id = sr.id), 0) as total_qty,
                        IFNULL((
                            SELECT GROUP_CONCAT(sri.quantity || 'x ' || sri.product_name, ', ')
                            FROM sale_return_items sri
                            WHERE sri.return_id = sr.id
                        ), '') as items_summary
                    FROM sale_returns sr
                    WHERE 1=1
                """
                params = []
                if start_date and end_date:
                    sql += " AND date(sr.return_date) BETWEEN date(?) AND date(?)"
                    params.extend([str(start_date), str(end_date)])
                if return_type and return_type in ("Parcial", "Total"):
                    sql += " AND sr.return_type = ?"
                    params.append(return_type)
                if search_query and str(search_query).strip():
                    q_like = f"%{str(search_query).strip().lower()}%"
                    sql += """
                        AND (
                            LOWER(sr.ticket_number) LIKE ?
                            OR LOWER(IFNULL(sr.customer_name, '')) LIKE ?
                            OR LOWER(IFNULL(sr.reason, '')) LIKE ?
                            OR EXISTS (
                                SELECT 1 FROM sale_return_items sri2
                                WHERE sri2.return_id = sr.id
                                  AND (LOWER(sri2.product_name) LIKE ? OR LOWER(IFNULL(sri2.sku, '')) LIKE ?)
                            )
                        )
                    """
                    params.extend([q_like, q_like, q_like, q_like, q_like])
                sql += " ORDER BY sr.return_date DESC, sr.id DESC"
                cursor.execute(sql, params)
                rows = cursor.fetchall()

                summary = {
                    "count": len(rows),
                    "total_units": sum(int(r[12] or 0) for r in rows),
                    "total_subtotal": round(sum(float(r[7] or 0.0) for r in rows), 3),
                    "total_discount": round(sum(float(r[8] or 0.0) for r in rows), 3),
                    "total_tax": round(sum(float(r[9] or 0.0) for r in rows), 3),
                    "total_refunded": round(sum(float(r[10] or 0.0) for r in rows), 3),
                }
                return {"rows": rows, "summary": summary}
        except sqlite3.Error as e:
            print(f"Error al consultar reporte histórico de devoluciones: {e}")
            return {
                "rows": [],
                "summary": {
                    "count": 0, "total_units": 0, "total_subtotal": 0.0,
                    "total_discount": 0.0, "total_tax": 0.0, "total_refunded": 0.0
                }
            }

    def get_sale_return_items(self, return_id):
        """Obtiene el desglose exacto de artículos devueltos para un movimiento de devolución."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT id, product_id, IFNULL(sku, ''), product_name, quantity, unit_price, line_total
                    FROM sale_return_items
                    WHERE return_id = ?
                    ORDER BY id ASC
                """, (return_id,))
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener artículos de devolución #{return_id}: {e}")
            return []

    def register_tax_remittance(
        self,
        amount,
        configuration_id=None,
        branch_name="Sucursal Principal",
        jurisdiction="",
        tax_type="Todos",
        payment_method="Transferencia",
        reference="",
        notes="",
        remitted_by="Administrador"
    ):
        """
        Registra un pago o remisión de impuestos recaudados a las autoridades fiscales,
        disminuyendo el saldo pasivo de 'Sales Tax Payable / Impuestos por Pagar'.
        NO se registra como gasto operativo ordinario ni altera las ganancias comerciales.
        """
        from decimal import Decimal, ROUND_HALF_UP
        from datetime import datetime
        try:
            amt_dec = Decimal(str(amount or 0)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
            if amt_dec <= Decimal("0.000"):
                return False, "El monto a remitir debe ser mayor a $0.000."

            summary = self.get_sales_tax_payable_summary(
                configuration_id=configuration_id,
                branch_name=branch_name if branch_name and branch_name != "Todas" else None
            )
            payable_balance = Decimal(str(summary["sales_tax_payable_balance"])).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
            if amt_dec > payable_balance:
                return (
                    False,
                    f"El monto a pagar (${float(amt_dec):,.2f}) excede el saldo pendiente de Sales Tax Payable (${float(payable_balance):,.2f})."
                )

            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO tax_remittances (
                        configuration_id, branch_name, jurisdiction, tax_type,
                        amount, payment_method, reference, notes, remitted_by, remittance_date
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    configuration_id,
                    branch_name or "Sucursal Principal",
                    jurisdiction or "General",
                    tax_type or "Todos",
                    float(amt_dec),
                    payment_method or "Transferencia",
                    reference or "",
                    notes or "",
                    remitted_by or "Administrador",
                    now_str
                ))
                rem_id = cursor.lastrowid
                self._log_tax_audit(
                    cursor, "TAX_REMITTANCE", "tax_remittances", rem_id,
                    previous_data=f"PayableBalance={float(payable_balance)}",
                    new_data=f"Remitted=${float(amt_dec)}, Ref={reference}, NewBalance=${float(payable_balance - amt_dec)}",
                    user_name=remitted_by
                )
                conn.commit()
                return True, f"Pago de impuestos por ${float(amt_dec):,.2f} registrado en Sales Tax Payable."
        except Exception as e:
            print(f"Error al registrar remisión de impuestos: {e}")
            return False, str(e)

    def get_tax_remittances(self, start_date=None, end_date=None, configuration_id=None, branch_name=None):
        """Obtiene el historial de pagos / remisiones de impuestos realizados a la autoridad fiscal."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                sql = """
                    SELECT r.id, r.remittance_date, COALESCE(tc.name, 'General'),
                           IFNULL(r.branch_name, 'Sucursal Principal'), IFNULL(r.jurisdiction, ''),
                           IFNULL(r.tax_type, 'Todos'), r.amount, r.payment_method,
                           IFNULL(r.reference, ''), IFNULL(r.notes, ''), IFNULL(r.remitted_by, 'Administrador')
                    FROM tax_remittances r
                    LEFT JOIN tax_configurations tc ON r.configuration_id = tc.id
                    WHERE 1=1
                """
                params = []
                if start_date and end_date:
                    sql += " AND date(r.remittance_date) BETWEEN date(?) AND date(?)"
                    params.extend([start_date, end_date])
                if configuration_id:
                    sql += " AND r.configuration_id = ?"
                    params.append(configuration_id)
                if branch_name and branch_name != "Todas":
                    sql += " AND UPPER(TRIM(IFNULL(r.branch_name, 'Sucursal Principal'))) = UPPER(TRIM(?))"
                    params.append(branch_name)
                sql += " ORDER BY r.remittance_date DESC, r.id DESC"
                cursor.execute(sql, params)
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener remisiones de impuestos: {e}")
            return []

    def get_sales_tax_payable_summary(
        self,
        start_date=None,
        end_date=None,
        configuration_id=None,
        branch_name=None,
        tax_type=None
    ):
        """
        Calcula el estado financiero de la cuenta pasiva 'Sales Tax Payable / Impuestos por Pagar'
        y el desglose por tipo de jurisdicción (State, County, City, Special District, Other).
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                sale_filters = " AND (s.status IS NULL OR s.status != 'cancelada')"
                sale_params = []
                if start_date and end_date:
                    sale_filters += " AND date(s.date) BETWEEN date(?) AND date(?)"
                    sale_params.extend([start_date, end_date])
                if configuration_id:
                    sale_filters += " AND s.tax_config_id = ?"
                    sale_params.append(configuration_id)
                if branch_name and branch_name != "Todas":
                    sale_filters += " AND UPPER(TRIM(IFNULL(s.branch_name, 'Sucursal Principal'))) = UPPER(TRIM(?))"
                    sale_params.append(branch_name)

                # Ventas gravadas (TAX) vs Ventas sin impuesto (NO_TAX)
                cursor.execute(f"""
                    SELECT
                        IFNULL(SUM(CASE WHEN s.tax_mode = 'TAX' THEN IFNULL(s.subtotal_amount, s.total_amount - IFNULL(s.tax_amount, 0)) ELSE 0 END), 0),
                        IFNULL(SUM(CASE WHEN IFNULL(s.tax_mode, 'NO_TAX') != 'TAX' THEN IFNULL(s.subtotal_amount, s.total_amount) ELSE 0 END), 0),
                        IFNULL(SUM(IFNULL(s.subtotal_amount, s.total_amount - IFNULL(s.tax_amount, 0))), 0),
                        IFNULL(SUM(s.total_amount), 0)
                    FROM sales s
                    WHERE 1=1 {sale_filters}
                """, sale_params)
                s_row = cursor.fetchone()
                taxable_sales = float(s_row[0] or 0.0)
                exempt_sales = float(s_row[1] or 0.0)
                net_sales_revenue = float(s_row[2] or 0.0)
                gross_collected_from_customers = float(s_row[3] or 0.0)

                # Impuestos recaudados por tipo desde sale_tax_details
                std_filters = " AND IFNULL(std.is_reversed, 0) = 0 AND (s.status IS NULL OR s.status != 'cancelada')"
                std_params = []
                if start_date and end_date:
                    std_filters += " AND date(s.date) BETWEEN date(?) AND date(?)"
                    std_params.extend([start_date, end_date])
                if configuration_id:
                    std_filters += " AND std.configuration_id = ?"
                    std_params.append(configuration_id)
                if branch_name and branch_name != "Todas":
                    std_filters += " AND UPPER(TRIM(IFNULL(s.branch_name, 'Sucursal Principal'))) = UPPER(TRIM(?))"
                    std_params.append(branch_name)
                if tax_type and tax_type != "Todos":
                    std_filters += " AND std.tax_type_snapshot = ?"
                    std_params.append(tax_type)

                cursor.execute(f"""
                    SELECT std.tax_type_snapshot, IFNULL(SUM(std.tax_amount), 0)
                    FROM sale_tax_details std
                    JOIN sales s ON std.sale_id = s.id
                    WHERE 1=1 {std_filters}
                    GROUP BY std.tax_type_snapshot
                """, std_params)
                by_type = dict(cursor.fetchall())

                total_tax_collected = round(sum(float(v or 0.0) for v in by_type.values()), 3)

                # Impuestos ya remitidos/pagados
                rem_filters = ""
                rem_params = []
                if start_date and end_date:
                    rem_filters += " AND date(remittance_date) BETWEEN date(?) AND date(?)"
                    rem_params.extend([start_date, end_date])
                if configuration_id:
                    rem_filters += " AND configuration_id = ?"
                    rem_params.append(configuration_id)
                if branch_name and branch_name != "Todas":
                    rem_filters += " AND UPPER(TRIM(IFNULL(branch_name, 'Sucursal Principal'))) = UPPER(TRIM(?))"
                    rem_params.append(branch_name)
                if tax_type and tax_type != "Todos":
                    rem_filters += " AND (tax_type = ? OR tax_type = 'Todos')"
                    rem_params.append(tax_type)

                cursor.execute(f"SELECT IFNULL(SUM(amount), 0) FROM tax_remittances WHERE 1=1 {rem_filters}", rem_params)
                total_tax_remitted = round(float(cursor.fetchone()[0] or 0.0), 3)

                payable_balance = round(max(0.0, total_tax_collected - total_tax_remitted), 3)

                return {
                    "net_sales_revenue": round(net_sales_revenue, 3),
                    "taxable_sales_total": round(taxable_sales, 3),
                    "exempt_sales_total": round(exempt_sales, 3),
                    "gross_collected": round(gross_collected_from_customers, 3),
                    "state_tax_collected": round(float(by_type.get("State Sales Tax", 0.0)), 3),
                    "county_tax_collected": round(float(by_type.get("County Sales Tax", 0.0)), 3),
                    "city_tax_collected": round(float(by_type.get("City Sales Tax", 0.0)), 3),
                    "special_district_tax_collected": round(float(by_type.get("Special District Tax", 0.0)), 3),
                    "other_tax_collected": round(float(by_type.get("Other Tax", 0.0)), 3),
                    "total_tax_collected": total_tax_collected,
                    "total_tax_remitted": total_tax_remitted,
                    "sales_tax_payable_balance": payable_balance
                }
        except sqlite3.Error as e:
            print(f"Error al calcular resumen Sales Tax Payable: {e}")
            return {
                "net_sales_revenue": 0.0,
                "taxable_sales_total": 0.0,
                "exempt_sales_total": 0.0,
                "gross_collected": 0.0,
                "state_tax_collected": 0.0,
                "county_tax_collected": 0.0,
                "city_tax_collected": 0.0,
                "special_district_tax_collected": 0.0,
                "other_tax_collected": 0.0,
                "total_tax_collected": 0.0,
                "total_tax_remitted": 0.0,
                "sales_tax_payable_balance": 0.0
            }

    def get_sales_tax_report(
        self,
        start_date=None,
        end_date=None,
        group_by="transaction",
        branch_name=None,
        configuration_id=None,
        tax_type=None
    ):
        """
        Genera reportes detallados y agrupados para 'Sales Tax Reports':
        group_by:
          - 'transaction': Desglose por venta/transacción (con TAX y NO_TAX)
          - 'day': Impuestos recaudados por día
          - 'week': Impuestos recaudados por semana
          - 'month': Impuestos recaudados por mes
          - 'year': Impuestos recaudados por año
          - 'state': Impuestos por Estado
          - 'county': Impuestos por Condado
          - 'city': Impuestos por Ciudad
          - 'jurisdiction_type': Impuestos por Tipo de Jurisdicción (State, County, City, Special District, Other)
        """
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                where_std = " WHERE IFNULL(std.is_reversed, 0) = 0 AND (s.status IS NULL OR s.status != 'cancelada')"
                params = []
                if start_date and end_date:
                    where_std += " AND date(s.date) BETWEEN date(?) AND date(?)"
                    params.extend([start_date, end_date])
                if branch_name and branch_name != "Todas":
                    where_std += " AND UPPER(TRIM(IFNULL(s.branch_name, 'Sucursal Principal'))) = UPPER(TRIM(?))"
                    params.append(branch_name)
                if configuration_id:
                    where_std += " AND std.configuration_id = ?"
                    params.append(configuration_id)
                if tax_type and tax_type != "Todos":
                    where_std += " AND std.tax_type_snapshot = ?"
                    params.append(tax_type)

                if group_by in ("day", "week", "month", "year"):
                    fmt_map = {
                        "day": "date(s.date)",
                        "week": "strftime('%Y-W%W', s.date)",
                        "month": "strftime('%Y-%m', s.date)",
                        "year": "strftime('%Y', s.date)"
                    }
                    grp_expr = fmt_map[group_by]
                    cursor.execute(f"""
                        SELECT
                            {grp_expr} as periodo,
                            COUNT(DISTINCT s.id) as num_ventas,
                            ROUND(SUM(std.tax_amount), 2) as total_impuesto,
                            ROUND(SUM(CASE WHEN std.tax_type_snapshot = 'State Sales Tax' THEN std.tax_amount ELSE 0 END), 2) as state_tax,
                            ROUND(SUM(CASE WHEN std.tax_type_snapshot = 'County Sales Tax' THEN std.tax_amount ELSE 0 END), 2) as county_tax,
                            ROUND(SUM(CASE WHEN std.tax_type_snapshot = 'City Sales Tax' THEN std.tax_amount ELSE 0 END), 2) as city_tax,
                            ROUND(SUM(CASE WHEN std.tax_type_snapshot IN ('Special District Tax', 'Other Tax') THEN std.tax_amount ELSE 0 END), 2) as special_other_tax
                        FROM sale_tax_details std
                        JOIN sales s ON std.sale_id = s.id
                        {where_std}
                        GROUP BY periodo
                        ORDER BY periodo DESC
                    """, params)
                    return cursor.fetchall()

                elif group_by in ("state", "county", "city", "jurisdiction_type"):
                    col_map = {
                        "state": "COALESCE(NULLIF(std.state_snapshot, ''), 'N/A')",
                        "county": "COALESCE(NULLIF(std.county_snapshot, ''), 'N/A')",
                        "city": "COALESCE(NULLIF(std.city_snapshot, ''), 'N/A')",
                        "jurisdiction_type": "std.tax_type_snapshot"
                    }
                    grp_col = col_map[group_by]
                    cursor.execute(f"""
                        SELECT
                            {grp_col} as jurisdiccion,
                            std.tax_type_snapshot as tipo_impuesto,
                            COUNT(DISTINCT s.id) as num_transacciones,
                            ROUND(AVG(std.rate_snapshot), 4) as tasa_promedio,
                            ROUND(SUM(std.taxable_amount), 2) as base_gravable_acum,
                            ROUND(SUM(std.tax_amount), 2) as impuesto_recaudado
                        FROM sale_tax_details std
                        JOIN sales s ON std.sale_id = s.id
                        {where_std}
                        GROUP BY {grp_col}, std.tax_type_snapshot
                        ORDER BY impuesto_recaudado DESC
                    """, params)
                    return cursor.fetchall()

                else:
                    # 'transaction': Todas las ventas (TAX y NO_TAX) en el periodo
                    where_s = " WHERE (s.status IS NULL OR s.status != 'cancelada')"
                    s_params = []
                    if start_date and end_date:
                        where_s += " AND date(s.date) BETWEEN date(?) AND date(?)"
                        s_params.extend([start_date, end_date])
                    if branch_name and branch_name != "Todas":
                        where_s += " AND UPPER(TRIM(IFNULL(s.branch_name, 'Sucursal Principal'))) = UPPER(TRIM(?))"
                        s_params.append(branch_name)
                    if configuration_id:
                        where_s += " AND s.tax_config_id = ?"
                        s_params.append(configuration_id)

                    cursor.execute(f"""
                        SELECT
                            s.date,
                            s.ticket_number,
                            IFNULL(s.branch_name, 'Sucursal Principal'),
                            IFNULL(s.tax_mode, 'NO_TAX'),
                            COALESCE(tc.name, CASE WHEN s.tax_mode = 'TAX' THEN 'Config. Histórica' ELSE 'Exenta / NO TAX' END),
                            ROUND(IFNULL(s.subtotal_amount, s.total_amount - IFNULL(s.tax_amount, 0)), 2) as subtotal,
                            ROUND(IFNULL(s.tax_amount, 0.0), 2) as tax_amount,
                            ROUND(s.total_amount, 2) as total_amount,
                            COALESCE(
                                (SELECT GROUP_CONCAT(std.tax_name_snapshot || ': $' || printf('%.2f', std.tax_amount), ' | ')
                                 FROM sale_tax_details std WHERE std.sale_id = s.id AND IFNULL(std.is_reversed, 0) = 0),
                                (SELECT 'Motivo NO TAX: ' || te.exemption_reason || CASE WHEN te.certificate_reference != '' THEN ' (Cert: ' || te.certificate_reference || ')' ELSE '' END
                                 FROM tax_exemptions te WHERE te.sale_id = s.id LIMIT 1),
                                '-'
                            ) as desglose_o_motivo
                        FROM sales s
                        LEFT JOIN tax_configurations tc ON s.tax_config_id = tc.id
                        {where_s}
                        ORDER BY s.date DESC, s.id DESC
                    """, s_params)
                    return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al generar reporte de impuestos: {e}")
            return []

    def get_tax_audit_logs(self, limit=150):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT id, created_at, action, entity_type, entity_id, user_name, previous_data, new_data
                    FROM tax_audit_log
                    ORDER BY id DESC
                    LIMIT ?
                """, (limit,))
                return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Error al obtener bitácora fiscal: {e}")
            return []

if __name__ == "__main__":

    db = DatabaseManager()
    db.backup_db()
