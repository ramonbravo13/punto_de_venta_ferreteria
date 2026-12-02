# AUDITORÍA TÉCNICA INTEGRAL DE PRO-VISION ERP/POS
## Informe Multidisciplinario: Ciberseguridad, Arquitectura, Calidad de Código, Bugs Funcionales e Integridad Financiera

**Fecha de Auditoría:** 26 de noviembre de 2026  
**Sistema Auditado:** Pro-Vision ERP/POS (`Rios Tools` — Python 3.14, PyQt6 6.11, SQLite3)  
**Modo de Auditoría:** Estricto de Solo Diagnóstico (Cero modificaciones a código fuente, esquema o base de datos de producción `provision.db`)

---

## 1. RESUMEN EJECUTIVO

Se llevó a cabo una auditoría forense y funcional exhaustiva sobre la totalidad del código fuente, esquema relacional SQLite, motor de cálculo fiscal (`Sales Tax`), flujos de Punto de Venta (POS), Inventario (FIFO/Kardex), Compras, Caja, Finanzas y Reportes de **Pro-Vision ERP/POS**.

El sistema cuenta con una cobertura funcional amplia y una suite existente de 34 pruebas automatizadas que validan los flujos felices (*happy paths*). Sin embargo, al someter la arquitectura y las reglas contables a pruebas de estrés, casos extremos, auditoría de seguridad OWASP para aplicaciones de escritorio y verificación cruzada de partidas financieras, nuestro equipo multidisciplinario identificó **28 hallazgos técnicos reales y reproducibles** (**4 Críticos**, **9 Altos**, **10 Medios** y **5 Bajos**).

### Tabla Resumen de Hallazgos por Categoría

| Categoría | Hallazgos críticos | Altos | Medios | Bajos | Total |
|---|---:|---:|---:|---:|---:|
| **Seguridad** | 2 | 2 | 2 | 1 | **7** |
| **Bugs** | 1 | 3 | 2 | 1 | **7** |
| **Funcionalidad** | 1 | 2 | 3 | 1 | **7** |
| **Base de datos** | 0 | 2 | 2 | 1 | **5** |
| **Rendimiento** | 0 | 0 | 1 | 1 | **2** |
| **TOTAL** | **4** | **9** | **10** | **5** | **28** |

---

### Top 10 Problemas Más Importantes que Deben Resolverse Primero

1. **[AUD-BUG-01] (CRÍTICO — Bugs / Caja)** `AttributeError` fatal al pulsar **"👁️ Ver"** o **"✖ Anular"** en el **Buscador Histórico de Tickets** (`CajaHistoryAndTicketsDialog`), ya que invoca métodos inexistentes en `MainWindow` (`view_ticket_details` y `cancel_sale_action`).
2. **[AUD-SEC-01] (CRÍTICO — Seguridad)** Ausencia total de **Autenticación, Control de Sesiones y Autorización basada en Roles (RBAC)**: cualquier cajero u operador tiene acceso irrestricto a **Borrar y Reiniciar Base de Datos (Fábrica)**, anular tickets, modificar tasas de impuestos, alterar stock/mermas y exportar la base de datos completa.
3. **[AUD-FIN-01] (CRÍTICO — Funcionalidad / Finanzas)** Error matemático en **Devoluciones Parciales de Ventas con Descuento (`return_sale_items`)**: reembolsa el precio de lista completo sin descontar la proporción del descuento aplicado en la venta, permitiendo que el cliente reciba más dinero del que pagó.
4. **[AUD-SEC-02] (CRÍTICO — Seguridad / Base de Datos)** Corrupción o suplantación de base de datos en **Importar Base de Datos (`import_database_action`)**: copia cualquier archivo externo sobre `provision.db` sin validar cabecera SQLite, sin ejecutar `PRAGMA integrity_check`, sin cerrar conexiones activas y sin crear un backup automático previo.
5. **[AUD-DB-01] (ALTO — Base de Datos / Concurrencia)** Fuga de descriptores de conexión SQLite (`with sqlite3.connect(...) as conn:` **no cierra** la conexión en Python `sqlite3`, solo hace commit/rollback) combinada con la ausencia de `PRAGMA journal_mode=WAL` y `busy_timeout`, provocando errores `sqlite3.OperationalError: database is locked`.
6. **[AUD-FIN-02] (ALTO — Funcionalidad / Caja)** Doble afectación contable en **Devoluciones Parciales (`return_sale_items`) de ventas pertenecientes a cajas cerradas**: modifica retroactivamente `sales.total_amount` de la caja ya cerrada (alterando su cuadre histórico) y simultáneamente inserta un retiro de efectivo en la caja abierta actual.
7. **[AUD-BUG-02] (ALTO — Bugs / Inventario)** Error silencioso en subconsulta SQL de `EditProductDialog.load_product_data()`: consulta la columna inexistente `cost_price` dentro de `inventory_batches` (donde la columna real es `actual_unit_cost`), resolviendo por accidente a `p.cost_price` de la tabla externa e ignorando el costo real de los lotes FIFO.
8. **[AUD-FIN-03] (ALTO — Funcionalidad / Finanzas)** Desconexión entre **Pagos de Cuentas por Pagar (`PayDebtDialog` / `DebtDetailDialog`)** y los módulos de **Gastos y Caja**: liquidar una cuenta por pagar en Efectivo no descuenta dinero de la Caja abierta ni actualiza el medio de pago real utilizado en la liquidación.
9. **[AUD-FIN-04] (ALTO — Funcionalidad / Compras)** Inflación de inversión histórica en `get_financial_health_data()`: suma órdenes de compra con estado `'Cancelada'` o `'Rechazada / Devuelta'` sin descontar devoluciones ni reembolsos confirmados.
10. **[AUD-BUG-03] (ALTO — Bugs / Impresión)** Hilo secundario (`threading.Thread`) en `TicketDetailDialog.reprint_ticket()` accede a la instancia compartida `printer` y al spooler de Windows sin sincronización (`Lock`) y silencia cualquier fallo de hardware mostrando siempre *"Enviado a imprimir correctamente"*.

---

## 2. ESTADO GENERAL DEL SISTEMA

### Fortalezas Observadas
- **Cobertura Funcional Completa:** El sistema integra de extremo a extremo Catálogo de Inventario, Lotes FIFO, Kardex de Mermas, Punto de Venta con Lector HID, Motor de Sales Tax Multijurisdicción a 3 decimales (`Decimal` con `ROUND_HALF_UP`), Compras Individuales y por Paquete/Combo con presupuesto descontable, Recepción Parcial, Devoluciones a Proveedor, Caja y Finanzas.
- **Inmutabilidad Fiscal en Ventas:** La tabla `sale_tax_details` almacena snapshots históricos de las tasas aplicadas al momento de cada venta, protegiendo las ventas históricas ante cambios futuros de tasas.
- **Estética y Ergonomía Visual:** Implementación funcional de Modo Claro y Modo Oscuro en caliente (`ui_components.py` y `main.py`) y ocultamiento visual por defecto (`••••••••`) del costo de adquisición en el POS.

### Debilidades Estructurales Detectadas
- **Monolito Acoplado en `main.py` (5,645 líneas) y `database.py` (5,157 líneas):** Coexistencia de código activo con métodos heredados/muertos (`init_combo_ui`, `register_purchase`, `add_purchase`, `add_combo_purchase`, `CajaHistoryDialog`) que ya fueron reemplazados por `PurchasesTab` y `CajaHistoryAndTicketsDialog`, pero siguen presentes en `MainWindow` y `DatabaseManager`.
- **Coexistencia de Dos Modelos de Compras (`purchases` vs `purchase_orders`):** Algunas consultas del sistema leen de ambas tablas (`get_debts_total`, `get_financial_health_data`, `get_detailed_debts`), mientras que el módulo moderno de finanzas (`get_unified_expenses_by_period`, `get_financial_refund_summary`) opera sobre `purchase_orders`, `expenses` y `accounts_payable`.
- **Seguridad Confiada a la Interfaz Gráfica:** No existe capa de autenticación ni validación de permisos en la lógica de negocio (`DatabaseManager`).

---

## 3. AUDITORÍA DE CIBERSEGURIDAD (FASE 2 — OWASP DESKTOP & ERP)

### 3.1. Protección de Datos y Archivos Locales
- **Base de datos SQLite en texto claro (`provision.db`):** Almacena información de clientes (nombres, teléfonos, correos en `customers`), precios de costo, márgenes de utilidad, ventas, cuentas por pagar y últimos 4 dígitos de tarjetas corporativas (`credit_cards.last_digits`) sin cifrado en reposo y dentro del directorio de trabajo actual.
- **Respaldos y Archivos Temporales en el Directorio Raíz:** En el directorio del proyecto coexisten múltiples bases de datos y archivos de prueba con datos reales o históricos (`provision.db`, `provision_old.db.bak`, `test_audit.db`, `test_combo_flow.db`, `Reporte_Dashboard.pdf`, `Reporte_Dashboard.xlsx`), accesibles para cualquier usuario local del equipo Windows.
- **Bitácora Fiscal con Usuario Fijo Hardcodeado:** Todas las operaciones en `tax_audit_log`, `tax_exemptions` y `tax_remittances` registran por defecto `user_name = 'Administrador'` o `authorized_by = 'Administrador'`, impidiendo atribuir responsabilidades reales en caso de fraude interno o modificación no autorizada de tasas fiscales.

### 3.2. Autenticación y Autorización
- **Hallazgo Crítico (`AUD-SEC-01`):** No existe inicio de sesión (Login), ni contraseñas, ni roles (`Administrador`, `Supervisor`, `Cajero`).
- **Acceso a Funciones Destructivas:** La pestaña **Configuración -> Base de Datos** expone el botón **"🗑️ Borrar y Reiniciar Base de Datos (Fábrica)"** (`reset_database_action` -> `db.factory_reset()`), que ejecuta `DELETE FROM` sobre las 21 tablas operativas del negocio con solo dos clics de confirmación en `QMessageBox`, sin exigir contraseña de administrador.
- **Protección del Costo de Adquisición:** El botón de ojo (`👁`) en el POS cumple su función de privacidad visual frente al cliente en mostrador, pero al no existir roles de usuario, cualquier cajero puede presionarlo o abrir el módulo de Inventario/Compras para consultar todos los costos.

### 3.3. Seguridad en SQLite e Inyección SQL
- **Consultas Parametrizadas:** El 99% de las consultas DML (`SELECT`, `INSERT`, `UPDATE`, `DELETE`) utilizan correctamente marcadores `?` parametrizados.
- **Construcción Dinámica de SQL (`database.py`):**
  - En `factory_reset()` ([database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L704-L705)): se interpola `f"DELETE FROM {table}"` desde una lista interna constante (`tables_to_clear`). No es explotable externamente hoy, pero en `DELETE FROM sqlite_sequence WHERE name='{table}'` debe usarse parámetro `?`.
  - En `get_sales_tax_payable_summary()` y `get_sales_tax_report()` ([database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L4915-L5133)): se ensamblan cláusulas `WHERE` dinámicas mediante f-strings (`{sale_filters}`, `{where_std}`), aunque los valores de usuario se pasan en la lista `params`.
- **Inyección de Comodines `LIKE` (`%` y `_`) en Búsquedas (`AUD-POS-01`):** En `get_product_for_pos()` ([database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L1441-L1469)) y `get_product_by_sku_or_name()`, si el operador ingresa `%` o `_` en la barra de código de barras del POS y presiona `Enter`, la cláusula `OR name LIKE ?` evalúa `LIKE '%%%'` y **agrega automáticamente el primer producto del catálogo al carrito de venta**.

### 3.4. Seguridad de Archivos y Exportaciones
- **Vulnerabilidad de Inyección de Fórmulas CSV/Excel (`AUD-SEC-04`):** Al exportar tablas a Excel en `export_dashboard_excel()`, `export_table_to_excel()` y `export_tax_report_excel()`, los campos de texto libre (`concepto`, `notas`, `nombre de cliente`, `referencia`) se escriben en celdas `.xlsx` sin sanitizar prefijos peligrosos (`=`, `+`, `-`, `@`), lo que podría permitir ejecución de fórmulas si se importan datos externos.
- **Sobrescritura Insegura al Importar Base de Datos (`AUD-SEC-02`):** `import_database_action()` ([main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L2715-L2734)) ejecuta `shutil.copy(file_path, self.db.db_path)` directamente sobre `provision.db` sin verificar que el archivo seleccionado sea realmente una base de datos SQLite válida con el esquema de Pro-Vision, y luego termina abruptamente el proceso con `sys.exit(0)`.

### 3.5. Auditoría de Dependencias (`requirements.txt` y Entorno Virtual)
- **`requirements.txt` sin versiones fijadas (Unpinned Dependencies):** El archivo [requirements.txt](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/requirements.txt#L1-L11) lista únicamente nombres de paquetes (`PyQt6`, `Pillow`, `pandas`, etc.) sin fijar versiones (`==`), lo que representa un riesgo de rotura o introducción de paquetes incompatibles al desplegar en otro entorno.
- **Dependencias Utilizadas en Código pero Omitidas en `requirements.txt` (`AUD-ARCH-03`):**
  - `pyserial` (importado como `import serial` en [printing/escpos_printer.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/printing/escpos_printer.py#L1)).
  - `qrcode` (importado como `import qrcode` en [printing/qr_generator.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/printing/qr_generator.py#L1)).

---

## 4. AUDITORÍA DE ARQUITECTURA Y CALIDAD DE CÓDIGO (FASE 1)

1. **Mal Uso del Context Manager de `sqlite3` (`with self.get_connection() as conn:`) — Fuga de Conexiones (`AUD-DB-01`):**
   - En la librería estándar `sqlite3` de Python, el bloque `with conn:` **únicamente administra la transacción** (`COMMIT` al salir sin error o `ROLLBACK` si hay excepción), **pero NO cierra la conexión (`conn.close()`)**.
   - En [database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L15-L20), `get_connection()` crea una nueva instancia `sqlite3.connect(self.db_path)` en cada llamada (más de 95 métodos). Al no cerrarse explícitamente, las conexiones quedan abiertas en memoria hasta que el recolector de basura (`GC`) de Python las destruye.
   - **Evidencia reproducida:** En nuestra prueba de diagnóstico aislada (`audit_diagnostics.py`), cuando una consulta intermedia lanzó una excepción o mantuvo un cursor referenciado en el frame, las llamadas subsecuentes fallaron inmediatamente con `Error al crear orden de compra: database is locked` y `Error al eliminar proveedor: database is locked`.
2. **Backend obsoleto `Qt5Agg` en Matplotlib sobre aplicación `PyQt6` (`AUD-ARCH-01`):**
   - En [logic.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/logic.py#L4-L7), se fuerza `from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg` y `matplotlib.use('Qt5Agg')` en lugar de `backend_qtagg` / `QtAgg`.
3. **Mutación Global de Estilo en Matplotlib (`plt.style.use('dark_background')`):**
   - En [logic.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/logic.py#L79), cada vez que se instancia `MplCanvas` (por ejemplo al abrir `ProfitDetailDialog`), se ejecuta `plt.style.use('dark_background')` a nivel global de Matplotlib.
4. **Código Duplicado en `NewProductDialog.init_ui` y `create_inventory` (`AUD-ARCH-04`):**
   - En [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L3676-L3688), los widgets `self.sku`, `self.name`, `self.marca`, `self.modelo`, `self.voltaje` y `self.category` se instancian **dos veces seguidas**, y en las líneas `3689-3723` `self.img_path_label` y `self.btn_img` también se crean y conectan dos veces.
   - En [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L670-L672), `self.inventory_table.setColumnWidth(0, 70)` está duplicado.
5. **Código Muerto / Huérfano en `main.py` (`AUD-ARCH-02`):**
   - Las líneas `1291-2033` de [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L1291-L2033) contienen toda la antigua interfaz de compras (`init_combo_ui`, `register_combo_purchase`, `update_compra_totals`, `register_purchase`, `handle_compra_scan`) que ya no se invoca desde `create_purchases()` (línea 1285), el cual ahora delega en `PurchasesTab`.
6. **Bloqueos `try: ... except: pass` Silenciosos:**
   - Existen más de 30 bloques `except: pass` o `except Exception: pass` que ocultan errores de base de datos o conversión de tipos sin registrarlos en un archivo de log del sistema.

---

## 5. BUGS CONFIRMADOS Y AUDITORÍA FUNCIONAL POR MÓDULO (FASES 3, 4 Y 5)

### 5.1. Módulo Punto de Venta (POS) y Tickets
- **Bug de Comodín `%` en Lector/Búsqueda POS (`AUD-POS-01`):** Ingresar `%` o `_` en `self.barcode_input` hace match con el primer producto de la base de datos debido a `OR name LIKE ?` en `get_product_for_pos()`.
- **Falta de Botón o Acción para Eliminar un Producto Individual del Carrito POS (`AUD-UX-01`):**
  - En `self.sale_table` ([main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L731-L737)), solo existen las columnas `["SKU", "Artículo", "Cant.", "Precio Venta", "Costo Ref.", "Subtotal"]`.
  - Si el cajero escanea por error un artículo equivocado dentro de un carrito de 10 productos, **no hay botón "❌ Quitar"** en la fila, y si intenta cambiar la cantidad a `0` en `on_sale_table_item_changed()` ([main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L1147-L1151)), el código lanza `if new_qty <= 0: raise ValueError()` y restaura la cantidad anterior. El cajero se ve obligado a presionar **"Cancelar Venta"** y volver a escanear todo el carrito.
- **Inconsistencia de Decimales en Líneas de Producto del Ticket Impreso (`AUD-POS-02`):**
  - En [ticket_printer.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/ticket_printer.py#L215), el precio unitario y el importe de cada producto se formatean a **2 decimales** (`f"${price:,.2f}"`), mientras que el Subtotal, Impuestos, Total, Recibido y Cambio (líneas 229-253) se formatean a **3 decimales** (`:,.3f`). Además, en papel de 58mm (`width = 32`), `col_precio = 8` y `col_imp = 8` desbordan la columna si un artículo cuesta `$1,000.00` (9 caracteres).

### 5.2. Módulo Inventario y Lotes FIFO
- **Bug en Subconsulta SQL de `EditProductDialog.load_product_data` (`AUD-BUG-02`):**
  - En [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L4024), la subconsulta hace:
    ```sql
    SELECT cost_price as c FROM inventory_batches WHERE product_id = p.id
    ```
  - La tabla `inventory_batches` **no tiene columna `cost_price`** (su columna se llama `actual_unit_cost`). SQLite no lanza error porque resuelve `cost_price` como una referencia correlacionada a `p.cost_price` de la tabla externa `products`. Como consecuencia, `EditProductDialog` **ignora por completo el costo real de los lotes en `inventory_batches`**.
- **Sobrescritura de Imágenes con el Mismo Nombre de Archivo (`AUD-INV-01`):**
  - En `BusinessLogic.resize_product_image()` ([logic.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/logic.py#L26-L32)), se guarda la imagen usando `filename = os.path.basename(image_path)` dentro de `data/images/`. Si dos productos distintos se cargan desde archivos llamados `image.jpg` o `foto1.png` ubicados en carpetas diferentes, el segundo producto sobrescribe la imagen del primero.
- **Método `delete_product()` Huérfano Falla por Clave Foránea:**
  - En [database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L1391-L1400), `delete_product()` intenta hacer `DELETE FROM products WHERE id = ?` directamente y falla con `FOREIGN KEY constraint failed` siempre que el producto tenga lotes, compras o ventas.

### 5.3. Módulo Compras y Recepción de Órdenes
- **Pérdida del Impuesto Individual del Producto (`in_item_tax`) en `PurchasesTab.save_order` (`AUD-FIN-05`):**
  - En `PurchasesTab` ([purchases_tab.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/purchases_tab.py#L389-L394)), el formulario de producto tiene un campo **"Impuesto: %"** (`self.in_item_tax`) que se usa para calcular el precio sugerido y se guarda en `products.tax_percentage`.
  - Sin embargo, al calcular `update_order_totals()` ([purchases_tab.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/purchases_tab.py#L1148-L1154)), el subtotal de la orden suma únicamente `i['quantity'] * i['unit_cost']` (sin el `in_item_tax`), y toma como impuesto de la orden únicamente el campo inferior `self.in_tax` (`$`). Si el operador capturó el `%` de impuesto arriba creyendo que se sumaría al total de la orden de compra, el impuesto de la orden queda en `$0.00`.
- **Cancelación de Orden de Compra Pagada en Efectivo o Tarjeta (`AUD-FIN-04`):**
  - Cuando se crea una orden de compra en línea (`create_purchase_order`) pagada con `"Efectivo"` o `"Tarjeta"`, el sistema inserta inmediatamente un registro `"Pagado"` en `expenses` (si fue Efectivo) o en `accounts_payable` (si fue Tarjeta).
  - Si posteriormente la orden nunca llega y el usuario entra a **Recibir Orden -> "Cancelar Saldo Pendiente"** (`update_purchase_order_status(order_id, "Cancelada")`), `receive_purchase_order_items` recibe `cancel_rem=True` y `req_refund=True`.
  - Si fue pagada en **Efectivo**, crea un `purchase_refund` por el monto, pero el registro original en `expenses` sigue activo como `"Pagado"` y `get_financial_health_data()` sigue sumando `purchase_orders.total` de la orden `'Cancelada'` como inversión activa.
  - Peor aún: si la orden fue pagada con **Tarjeta**, `create_purchase_order` la insertó en `accounts_payable` con `status='Pagado'` y `amount_paid=total`. Al cancelarla o devolverla, `get_financial_refund_summary()` suma `accounts_payable.amount_paid`, pero si el usuario cancela la cuenta por pagar desde Finanzas (`cancel_account_payable`), el `amount_paid` queda ignorado sin generar reembolso.

### 5.4. Módulo Caja y Buscador Histórico de Tickets
- **CRASH CRÍTICO en `CajaHistoryAndTicketsDialog` (`AUD-BUG-01`):**
  - En [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L5560-L5586):
    1. El botón **"👁️ Ver"** ejecuta `self.parent_window.view_ticket_details(tk, dt, cl, mt, ds, tot)`. **`MainWindow` no tiene ningún método llamado `view_ticket_details`** (el método real en la línea 2269 es `show_ticket_detail(self, ticket_number)`). Al hacer clic, lanza `AttributeError: 'MainWindow' object has no attribute 'view_ticket_details'`.
    2. El botón **"✖ Anular"** ejecuta `self.parent_window.cancel_sale_action(ticket_number)`. **`MainWindow` tampoco tiene ningún método llamado `cancel_sale_action`** (ese método existe únicamente dentro de `TicketDetailDialog` en la línea 4947). Al hacer clic, lanza `AttributeError: 'MainWindow' object has no attribute 'cancel_sale_action'`.
- **Validación de Monto Inicial y Movimientos Negativos en Caja (`AUD-CAJA-01`):**
  - En `open_caja_action()` ([main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L2277-L2288)) y `CajaMovementDialog.get_data()` ([main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L3389-L3393)), se convierte el texto a `float()` pero **no se valida que el monto sea `>= 0` (en apertura) o `> 0` (en ingresos/retiros)**. Un operador puede abrir caja con `-$500.00` o registrar un ingreso de `-$100.00`.

### 5.5. Módulo Finanzas, Cuentas por Pagar e Impuestos (`Sales Tax`)
- **Sobrerreembolso en Devoluciones Parciales de Ventas con Descuento (`AUD-FIN-01`):**
  - **Evidencia reproducida en `audit_diagnostics.py` (`TEST-1`):**
    - Se vende un artículo de `$100.00` x 2 unidades = `$200.00`, con descuento de `$20.00` (10%) y Sales Tax de 10% (`$18.00` sobre base neta de `$180.00`). El cliente paga en total **`$198.00`** (`$99.00` por unidad).
    - Cuando el cliente devuelve 1 unidad mediante `db.return_sale_items()`, el método calcula `line_ret = rq * price_sale = $100.00` (ignorando el descuento proporcional de `$10.00` de esa unidad) y revierte `$10.00` de impuesto.
    - Resultado real obtenido: **Reembolsa `$110.00` al cliente** (cuando solo pagó `$99.00` por esa unidad) y deja el total de la venta restante en `$88.00` (con los `$20.00` de descuento íntegros cargados a la única unidad restante).
- **Mutación Retroactiva de Cajas Cerradas en `return_sale_items` (`AUD-FIN-02`):**
  - **Evidencia reproducida en `audit_diagnostics.py` (`TEST-2`):**
    - Cuando se ejecuta una devolución parcial (`return_sale_items`) sobre un ticket cobrado en Efectivo en una sesión de caja anterior ya cerrada (`Caja #1`), el código hace dos cosas incompatibles entre sí:
      1. Ejecuta `UPDATE sales SET total_amount = new_sale_tot WHERE id = sale_id` (línea 4762), lo que **reduce las ventas en efectivo históricas de la `Caja #1` ya cerrada** en todas las consultas dinámicas (`get_caja_totals`, `get_all_cajas_history`).
      2. Además, en la línea 4772 inserta un movimiento de `'retiro'` por el efectivo devuelto en la `Caja #2` (abierta actualmente).
    - Esto descuadra el historial de la `Caja #1` y duplica la salida de efectivo en los reportes globales.
- **Inconsistencia en Liquidación de Cuentas por Pagar (`AUD-FIN-03`):**
  - En `PayDebtDialog` ([finances_tab.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/finances_tab.py#L258-L315)), el usuario selecciona un `"Medio de Pago"` (`Efectivo`, `Tarjeta de Débito/Crédito`, `Transferencia`), pero `process_payment()` llama a `self.db.add_payment_to_account(self.account_id, amount)` **sin pasarle el `payment_method` seleccionado** y sin registrar salida de caja si se pagó con efectivo de la caja abierta.
- **Filtro `"Estado Pago"` Sin Efecto en Sales Tax Reports (`AUD-TAX-01`):**
  - En `TaxManagementWidget` ([tax_management_widget.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/tax_management_widget.py#L632-L635)), se muestra el combo `self.rep_pay_status_combo` (`["Todos", "Con Saldo Pendiente", "Remitidos"]`) conectado a `self.load_tax_reports`. Sin embargo, dentro de `load_tax_reports()` (líneas 823-911), **`self.rep_pay_status_combo` nunca es leído ni aplicado**, por lo que cambiar ese filtro no tiene ningún efecto en la tabla.
- **Desincronización entre `SalesDetailDialog` del Dashboard y Tarjetas KPI (`AUD-REP-01`):**
  - Las tarjetas del Dashboard *"Ventas (7 días)"* y *"Ventas (30 días)"* usan `db.get_sales_data()`, que suma **ventas netas sin Sales Tax** (`SUM(total_amount - IFNULL(tax_amount, 0))`).
  - Al hacer clic en la tarjeta para abrir `SalesDetailDialog` ([main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L4283-L4306)), la consulta selecciona `total_amount` (**incluyendo Sales Tax**). Por lo tanto, el total que muestra la tarjeta del Dashboard no coincide con la suma de la tabla al hacer clic sobre ella cuando existen ventas con `TAX`.

---

## 6. MATRIZ COMPLETA DE RIESGOS Y CLASIFICACIÓN DE HALLAZGOS (FASE 8)

A continuación se documentan los **28 hallazgos** con su identificador, módulo, nivel de riesgo, archivo, función, líneas, pasos de reproducción, consecuencia, evidencia, solución recomendada y complejidad.

---

### HALLAZGOS CRÍTICOS (4)

#### 1. `AUD-BUG-01` — Crash (`AttributeError`) al Ver o Anular Tickets desde el Buscador Histórico de Caja
- **Módulo afectado:** Caja / Buscador Histórico de Tickets
- **Nivel de riesgo:** **CRÍTICO** (Error confirmado y reproducido)
- **Archivo involucrado:** [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L5560-L5586)
- **Función o método:** `CajaHistoryAndTicketsDialog.load_tickets_history()` y `cancel_ticket_from_history()`
- **Líneas de código:** `5560-5586`
- **Cómo reproducir:**
  1. Ir al módulo **Caja** y hacer clic en **"📜 Historial de Cortes y Buscador de Tickets"**.
  2. En la pestaña **"🔎 Buscador Histórico de Tickets de Venta"**, hacer clic en el botón **"👁️ Ver"** o en **"✖ Anular"** de cualquier ticket.
- **Consecuencia potencial:** Excepción no controlada (`AttributeError`) que aborta la operación o cierra abruptamente la aplicación en producción.
- **Evidencia del hallazgo:**
  - Línea 5563: `self.parent_window.view_ticket_details(tk, dt, cl, mt, ds, tot)` -> En `MainWindow` el método se llama `show_ticket_detail(self, ticket_number)` (línea 2269).
  - Línea 5584: `self.parent_window.cancel_sale_action(ticket_number)` -> `cancel_sale_action` no existe en `MainWindow` (solo existe en `TicketDetailDialog`, línea 4947).
- **Solución recomendada:** En `CajaHistoryAndTicketsDialog`, conectar el botón `"👁️ Ver"` a `self.parent_window.show_ticket_detail(tk)` (y refrescar las tablas al cerrar el diálogo), e implementar en `cancel_ticket_from_history(tk)` el diálogo de confirmación y llamada a `self.db.cancel_sale(tk, reason)` refrescando la vista.
- **Complejidad estimada:** Baja (15 minutos).

---

#### 2. `AUD-SEC-01` — Ausencia Total de Autenticación, Control de Sesiones y Roles de Usuario (RBAC)
- **Módulo afectado:** Global / Seguridad / Configuración / Base de Datos / Finanzas
- **Nivel de riesgo:** **CRÍTICO** (Vulnerabilidad arquitectónica confirmada)
- **Archivos involucrados:** [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L40-L136), [database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L688-L713)
- **Función o método:** `MainWindow.__init__()`, `reset_database_action()`, `import_database_action()`, `export_database_action()`, `cancel_sale()`
- **Líneas de código:** `main.py:40-136`, `2670-2766`; `database.py:688-713`
- **Cómo reproducir:** Abrir la aplicación. Sin ingresar usuario ni contraseña, navegar a **Configuración -> Base de Datos** y presionar **"🗑️ Borrar y Reiniciar Base de Datos (Fábrica)"** o **"⬇️ Exportar Base de Datos"**, o entrar a **Finanzas -> Tax Management** y eliminar/desactivar tasas fiscales.
- **Consecuencia potencial:** Cualquier empleado o persona con acceso físico momentáneo a la terminal POS puede vaciar toda la base de datos (`factory_reset`), robar una copia íntegra de `provision.db`, anular ventas en efectivo para sustraer dinero de caja, o revelar costos de adquisición.
- **Evidencia del hallazgo:** No existe tabla `users` con hashes de contraseña (`bcrypt`/`PBKDF2`) ni validación de sesión activa en `MainWindow` ni en `DatabaseManager`.
- **Solución recomendada:** Implementar autenticación con contraseñas hasheadas (`hashlib.pbkdf2_hmac` con `salt` aleatorio) o un PIN maestro de Administrador/Supervisor requerido en la lógica de negocio para: Reinicio de Fábrica, Importación/Exportación de BD, Anulación de Tickets, Ajustes de Kardex/Mermas, Modificación Fiscal y Visualización de Costos/Finanzas.
- **Complejidad estimada:** Media (2 a 4 horas).

---

#### 3. `AUD-FIN-01` — Cálculo Incorrecto en Devolución Parcial de Ventas con Descuento (`return_sale_items`)
- **Módulo afectado:** Ventas / Finanzas / Impuestos (`database.py`)
- **Nivel de riesgo:** **CRÍTICO** (Error financiero confirmado y reproducido)
- **Archivo involucrado:** [database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L4636-L4786)
- **Función o método:** `DatabaseManager.return_sale_items()`
- **Líneas de código:** `4696-4767`
- **Cómo reproducir:**
  1. Registrar una venta de 2 unidades de un producto de `$100.00` (`$200.00` bruto) con un descuento de `$20.00` (neto `$180.00`, es decir `$90.00` por unidad) más 10% de Sales Tax (`$18.00`), total cobrado = `$198.00` (`$99.00` por unidad).
  2. Llamar a `db.return_sale_items(ticket, [{"product_id": pid, "return_qty": 1}])`.
- **Consecuencia potencial:** Pérdida económica directa en caja y distorsión contable de `Sales Tax Payable`: el sistema calcula el reembolso sobre el precio bruto (`$100.00 + $10.00 tax = $110.00`) en lugar del precio neto efectivamente pagado (`$90.00 + $9.00 tax = $99.00`). Si el descuento de la venta fue alto, el reembolso parcial puede superar incluso el total pagado en toda la venta.
- **Evidencia del hallazgo:** Reproducido en `audit_diagnostics.py` (`[TEST-1]`): `Cobrado por 2 u: $198.00 ($99 c/u) -> Reembolsado por 1 u: $110.0, Nuevo Total Venta: $88.0`.
- **Solución recomendada:** En `return_sale_items()`, prorratear `sales.discount_applied` proporcionalmente al valor bruto de las unidades devueltas (`discount_ratio = ( gross_subtotal - discount ) / gross_subtotal`), reduciendo tanto el `returned_subtotal` como `sales.discount_applied` y revirtiendo el impuesto exactamente sobre la base gravable neta devuelta.
- **Complejidad estimada:** Media (1 hora).

---

#### 4. `AUD-SEC-02` — Sobrescritura Sin Validación ni Respaldo en Importación de Base de Datos (`import_database_action`)
- **Módulo afectado:** Configuración -> Base de Datos
- **Nivel de riesgo:** **CRÍTICO** (Riesgo crítico de pérdida total de datos confirmado)
- **Archivo involucrado:** [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L2715-L2734)
- **Función o método:** `MainWindow.import_database_action()`
- **Líneas de código:** `2715-2734`
- **Cómo reproducir:** En **Configuración -> Base de Datos**, hacer clic en **"⬆️ Importar Base de Datos"**, elegir cualquier archivo con extensión `.db` (incluso un archivo de 0 bytes como `pos_database.db` o `test_pos.db` presentes en la carpeta del proyecto) y confirmar.
- **Consecuencia potencial:** Destrucción inmediata e irreversible de `provision.db` sin copia de seguridad previa, dejando el sistema inoperante o vacío.
- **Evidencia del hallazgo:** La línea 2729 ejecuta `shutil.copy(file_path, self.db.db_path)` sin llamar primero a `self.db.backup_db()`, sin verificar que `os.path.getsize(file_path) > 0`, sin comprobar la cabecera mágica `"SQLite format 3\x00"` ni ejecutar `PRAGMA integrity_check` sobre el archivo candidato antes de reemplazar la base de datos productiva.
- **Solución recomendada:**
  1. Validar que el archivo origen exista, tenga tamaño > 0, posea cabecera SQLite3 válida, pase `PRAGMA integrity_check` y contenga las tablas esenciales (`products`, `sales`, `cajas`).
  2. Ejecutar obligatoriamente `self.db.backup_db()` antes de sobrescribir `provision.db`.
- **Complejidad estimada:** Baja (30 minutos).

---

### HALLAZGOS ALTOS (9)

#### 5. `AUD-DB-01` — Fuga de Conexiones SQLite (`with self.get_connection()`) y Bloqueos `database is locked`
- **Módulo afectado:** Capa de Persistencia (`database.py`)
- **Nivel de riesgo:** **ALTO** (Confirmado y reproducido)
- **Archivo involucrado:** [database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L15-L20)
- **Función o método:** `DatabaseManager.get_connection()` y todos los métodos que usan `with self.get_connection() as conn:`
- **Líneas de código:** `15-20` (y 95+ métodos en `database.py`, `main.py`, `purchases_tab.py`, `finances_tab.py`)
- **Cómo reproducir:** Ejecutar una secuencia de operaciones donde una consulta intermedia falla o mantiene una referencia de traceback activa (reproducido en `audit_diagnostics.py`). Las escrituras subsecuentes fallan con `sqlite3.OperationalError: database is locked`.
- **Consecuencia potencial:** Fallos intermitentes al guardar ventas, órdenes de compra o cuentas por pagar en producción debido a conexiones huérfanas que retienen bloqueos compartidos o exclusivos en SQLite.
- **Evidencia del hallazgo:** En Python `sqlite3`, `Connection.__exit__` hace `commit()` o `rollback()`, pero **no llama a `close()`**. Además, `get_connection()` no configura `timeout=30.0` ni `PRAGMA journal_mode = WAL;`.
- **Solución recomendada:** Implementar un `@contextlib.contextmanager` en `get_connection()` que haga `commit()` / `rollback()` y garantice siempre `conn.close()` en un bloque `finally:`, además de activar `sqlite3.connect(self.db_path, timeout=30.0)` y `PRAGMA journal_mode = WAL;`.
- **Complejidad estimada:** Baja (30 minutos).

---

#### 6. `AUD-FIN-02` — Mutación Retroactiva de Cajas Cerradas en Devoluciones Parciales (`return_sale_items`)
- **Módulo afectado:** Caja / Ventas / Finanzas
- **Nivel de riesgo:** **ALTO** (Confirmado y reproducido)
- **Archivo involucrado:** [database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L4757-L4776)
- **Función o método:** `DatabaseManager.return_sale_items()`
- **Líneas de código:** `4757-4776`
- **Cómo reproducir:**
  1. Realizar una venta en efectivo de `$200.00` en la `Caja #1` y cerrar la `Caja #1`.
  2. Abrir la `Caja #2` y procesar una devolución parcial de `$100.00` sobre el ticket de la `Caja #1`.
- **Consecuencia potencial:** El corte histórico de la `Caja #1` cambia retroactivamente sus ventas en efectivo de `$200.00` a `$100.00` en `get_all_cajas_history()` y `get_caja_totals(1)`, mientras que la `Caja #2` registra además un retiro de `$100.00`.
- **Evidencia del hallazgo:** Reproducido en `audit_diagnostics.py` (`[TEST-2]`): `Ventas Caja #1 antes: $288.0 -> después: $188.0 (¡mutó caja cerrada!) y Retiro en Caja #2: $100.0`.
- **Solución recomendada:** Cuando `sale_caja_id == open_caja[0]`, la reducción de `sales.total_amount` ya ajusta automáticamente el efectivo esperado de la caja abierta; pero si `sale_caja_id != open_caja[0]` (caja anterior ya cerrada), mantener intacto el snapshot del corte cerrado o contabilizar la devolución exclusivamente en la sesión activa sin descuadrar la sesión cerrada.
- **Complejidad estimada:** Media (45 minutos).

---

#### 7. `AUD-BUG-02` — Columna Inexistente `cost_price` en Subconsulta a `inventory_batches` dentro de `EditProductDialog`
- **Módulo afectado:** Inventario -> Editar Producto
- **Nivel de riesgo:** **ALTO** (Bug lógico-SQL confirmado)
- **Archivo involucrado:** [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L4014-L4030)
- **Función o método:** `EditProductDialog.load_product_data()`
- **Líneas de código:** `4024`
- **Cómo reproducir:** Crear un producto con `cost_price = 0`, recibir una Orden de Compra con `actual_unit_cost = 500.0` (que crea lote en `inventory_batches`), o tener un lote FIFO con costo mayor al `cost_price` base, y abrir `EditProductDialog`.
- **Consecuencia potencial:** La subconsulta `SELECT cost_price as c FROM inventory_batches WHERE product_id = p.id` evalúa `p.cost_price` en vez de `inventory_batches.actual_unit_cost`, mostrando un costo de compra o margen de utilidad erróneo si el costo provino de un lote de inventario o combo.
- **Evidencia del hallazgo:** En `main.py:4024` dice `SELECT cost_price as c FROM inventory_batches`, mientras que en `database.py:1155` y `1456` dice correctamente `SELECT actual_unit_cost as c FROM inventory_batches`.
- **Solución recomendada:** Cambiar `cost_price` por `actual_unit_cost` en la línea 4024 de `main.py`.
- **Complejidad estimada:** Baja (5 minutos).

---

#### 8. `AUD-FIN-03` — Pagos de Cuentas por Pagar (`PayDebtDialog` y `DebtDetailDialog`) No Afectan Caja ni Registran Método/Fecha de Pago Individual
- **Módulo afectado:** Finanzas -> Cuentas por Pagar / Dashboard -> Deudas / Caja
- **Nivel de riesgo:** **ALTO** (Inconsistencia financiera confirmada)
- **Archivos involucrados:** [finances_tab.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/finances_tab.py#L227-L316), [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L4436-L4480), [database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L3892-L3940)
- **Función o método:** `PayDebtDialog.process_payment()`, `DebtDetailDialog.pay_debt()`, `DatabaseManager.add_payment_to_account()`
- **Líneas de código:** `finances_tab.py:258-315`; `database.py:3892-3940`
- **Cómo reproducir:**
  1. Abrir Caja con `$1,000.00`.
  2. Ir a **Finanzas -> Cuentas por Pagar**, seleccionar una deuda de `$300.00`, hacer clic en **"💳 Pagar"**, elegir `"Efectivo"` en `PayDebtDialog` y confirmar.
- **Consecuencia potencial:**
  1. `PayDebtDialog` muestra el selector `self.payment_method` (`Efectivo`, `Tarjeta`, `Transferencia`), pero **nunca envía ese valor a `add_payment_to_account()`**. En la base de datos la cuenta sigue diciendo `payment_method = 'A crédito'`.
  2. A diferencia de `NewExpenseDialog` (que sí tiene la casilla *"Descontar de Caja Actual si es Efectivo"*), pagar una deuda en efectivo desde Cuentas por Pagar no descuenta el efectivo de la Caja abierta, provocando un faltante en el corte de caja.
- **Evidencia del hallazgo:** En `finances_tab.py:312`: `if self.db.add_payment_to_account(self.account_id, amount):` — `self.payment_method.currentText()` jamás se utiliza.
- **Solución recomendada:** Pasar `payment_method` a `add_payment_to_account()`, agregar la opción *"Descontar de Caja Actual (si es Efectivo)"* en `PayDebtDialog` y registrar el retiro en `movimientos_caja` cuando corresponda.
- **Complejidad estimada:** Baja (30 minutos).

---

#### 9. `AUD-FIN-04` — Inversión y Gastos Inflados al Cancelar o Rechazar Órdenes de Compra (`get_financial_health_data` y `expenses`)
- **Módulo afectado:** Compras / Finanzas / Reportes
- **Nivel de riesgo:** **ALTO** (Inconsistencia financiera confirmada y reproducida)
- **Archivo involucrado:** [database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L969-L989) y `1829-1869`
- **Función o método:** `DatabaseManager.get_financial_health_data()`, `update_purchase_order_status()`, `receive_purchase_order_items()`
- **Líneas de código:** `969-989`, `1552-1559`, `1840-1865`
- **Cómo reproducir:**
  1. Crear una orden de compra en línea por `$1,000.00` con método de pago `"Efectivo"`.
  2. Ir a **Recibir Orden** y seleccionar **"Cancelar Saldo Pendiente"** (`status = 'Cancelada'`).
- **Consecuencia potencial:**
  1. `get_financial_health_data()` ejecuta `SELECT SUM(total) FROM purchase_orders` **sin filtrar `WHERE status NOT IN ('Cancelada', 'Cancelado', 'Rechazada / Devuelta')`**, inflando permanentemente el total de compras del negocio.
  2. Cuando el usuario selecciona *"Cancelar Saldo Pendiente"* (`is_cancel = True` en `update_purchase_order_status`), en la línea 1856 se pasa `'reject_now_qty': 0` y `'cancel_remaining': True`. Si el usuario en `ReceiveOrderDialog` desmarcó `chk_refund` o canceló una orden no pagada/pagada, el registro original en `expenses` (`status='Pagado'`) creado en `create_purchase_order` nunca pasa a `'Cancelado'`.
- **Evidencia del hallazgo:** Líneas 976-980 de `database.py`: `SELECT SUM(total) FROM purchase_orders` no tiene cláusula `WHERE`.
- **Solución recomendada:** Excluir órdenes canceladas/rechazadas en `get_financial_health_data()` y, al cancelar una orden de compra completa, marcar o ajustar el registro asociado en `expenses` / `accounts_payable`.
- **Complejidad estimada:** Media (45 minutos).

---

#### 10. `AUD-BUG-03` — Condición de Carrera y Silenciamiento de Errores en Hilo de Reimpresión (`TicketDetailDialog.reprint_ticket`)
- **Módulo afectado:** Caja / Tickets (`main.py`)
- **Nivel de riesgo:** **ALTO** (Bug de concurrencia y UX confirmado)
- **Archivo involucrado:** [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L4992-L5010)
- **Función o método:** `TicketDetailDialog.reprint_ticket()`
- **Líneas de código:** `4997-5005`
- **Cómo reproducir:** Abrir el detalle de un ticket sin impresora térmica conectada (o con la impresora apagada) y presionar **"Reimprimir Ticket"**.
- **Consecuencia potencial:**
  1. El hilo secundario captura la excepción con `except Exception as e: print(...)`, mientras el hilo principal muestra inmediatamente `QMessageBox.information(self, "Impresión", "Enviado a imprimir correctamente.")`, engañando al operador cuando la impresora falló.
  2. Si el usuario hace clic varias veces seguidas, lanza múltiples hilos concurrentes sobre `win32print` y `printer_config.json` sin `threading.Lock()`.
- **Evidencia del hallazgo:** Líneas 4998-5005 de `main.py`. En contraste, `do_print_ticket_for_sale()` (líneas 1254-1278) sí maneja el error en el hilo principal con opción de Reintentar/Cancelar.
- **Solución recomendada:** Unificar `reprint_ticket()` con `do_print_ticket_for_sale()` (o usar señales de `QThread` / ejecución síncrona rápida con manejo de errores visible al usuario y un `threading.Lock()` en `TicketPrinter`).
- **Complejidad estimada:** Baja (20 minutos).

---

#### 11. `AUD-POS-01` — Inyección de Comodines SQL (`%` y `_`) en el Escáner del Punto de Venta Agrega Productos Arbitrarios
- **Módulo afectado:** Punto de Venta (POS) / Base de Datos
- **Nivel de riesgo:** **ALTO** (Confirmado y reproducido)
- **Archivo involucrado:** [database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L1417-L1473)
- **Función o método:** `DatabaseManager.get_product_for_pos()` y `get_product_by_sku_or_name()`
- **Líneas de código:** `1428-1435`, `1461-1468`
- **Cómo reproducir:** En el Punto de Venta, escribir `%` o `_` (o un símbolo que contenga `_`) en el campo de código de barras y presionar `Enter`.
- **Consecuencia potencial:** El sistema hace match con el primer producto de la tabla `products` y lo agrega al carrito de venta sin que corresponda a ningún código válido, pudiendo cobrar un artículo equivocado si el cajero presiona una tecla por error.
- **Evidencia del hallazgo:** Reproducido en `audit_diagnostics.py` (`[TEST-6]`): `get_product_for_pos('%') devolvió: Producto Audit 1`.
- **Solución recomendada:** Escapar los caracteres comodín `%` y `_` en `clean_q` para las cláusulas `LIKE` (usando `ESCAPE '\'`), y exigir al menos 2 caracteres alfanuméricos cuando la búsqueda no sea coincidencia exacta de `UPPER(sku) = UPPER(?)`.
- **Complejidad estimada:** Baja (15 minutos).

---

#### 12. `AUD-SEC-03` — Riesgo de Eliminación de Historial de Ventas al Borrar un Producto (`delete_product_completely`)
- **Módulo afectado:** Inventario -> Editar Producto -> Borrar Producto
- **Nivel de riesgo:** **ALTO** (Riesgo de integridad contable confirmado)
- **Archivos involucrados:** [database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L1373-L1390), [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L3953-L3969)
- **Función o método:** `DatabaseManager.delete_product_completely()`
- **Líneas de código:** `database.py:1379-1385`
- **Cómo reproducir:**
  1. Vender un producto en un ticket (`TK-000001`).
  2. Ir a **Inventario -> Editar Producto -> Borrar Producto** y confirmar.
- **Consecuencia potencial:**
  1. `delete_product_completely()` ejecuta `DELETE FROM sale_details WHERE product_id = ?`, **borrando los renglones de los tickets históricos ya vendidos**, pero dejando la cabecera `sales` con su `total_amount` original. Al consultar o reimprimir el ticket `TK-000001`, el ticket aparece sin productos o con una suma de productos que no cuadra con el total cobrado, y la utilidad histórica (`get_profit_data`) cae a `$0.00` para esas ventas.
  2. Si el producto tiene registros en `purchase_order_receptions` o `purchase_refunds`, la eliminación falla por `FOREIGN KEY constraint failed` porque esas dos tablas no están incluidas en `delete_product_completely()`.
- **Evidencia del hallazgo:** Líneas 1379-1385 de `database.py`.
- **Solución recomendada:** Impedir la eliminación física de productos que ya tengan ventas (`sale_details`) u órdenes de compra registradas (igual que se implementó la protección en `delete_tax_configuration`), o manejar baja lógica (`is_active = 0`).
- **Complejidad estimada:** Baja (30 minutos).

---

#### 13. `AUD-REP-01` — Discrepancia entre Tarjetas de Ventas del Dashboard (Neto sin Tax) y su Diálogo de Detalle (`SalesDetailDialog`, Bruto con Tax)
- **Módulo afectado:** Reportes (Dashboard)
- **Nivel de riesgo:** **ALTO** (Inconsistencia en reportes confirmada)
- **Archivos involucrados:** [database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L730-L745), [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L4271-L4326)
- **Función o método:** `DatabaseManager.get_sales_data()` vs `SalesDetailDialog.load_data()`
- **Líneas de código:** `database.py:736`; `main.py:4283-4324`
- **Cómo reproducir:** Realizar una venta con `TAX` (`Subtotal: $100.00`, `Tax: $8.70`, `Total: $108.70`). Observar la tarjeta **"Ventas (30 días)"** en el Dashboard (muestra `$100.00`) y hacer clic en ella para abrir `SalesDetailDialog` (muestra `$108.70`).
- **Consecuencia potencial:** Confusión contable para la dirección del negocio al ver dos cifras distintas para el mismo indicador de ventas del periodo.
- **Evidencia del hallazgo:** `get_sales_data()` suma `total_amount - IFNULL(tax_amount, 0)`, mientras que `SalesDetailDialog` suma `total_amount`.
- **Solución recomendada:** En `SalesDetailDialog`, mostrar columnas separadas para `Subtotal Neto`, `Sales Tax` y `Total Cobrado`, mostrando en el pie del diálogo tanto el `Total Ventas Netas (sin Tax)` (que cuadra al centavo con la tarjeta del Dashboard) como el `Total Bruto Cobrado`.
- **Complejidad estimada:** Baja (20 minutos).

---

### HALLAZGOS MEDIOS (10)

#### 14. `AUD-UX-01` — Imposibilidad de Eliminar un Producto Individual del Carrito en el Punto de Venta
- **Módulo afectado:** Punto de Venta (POS)
- **Nivel de riesgo:** **MEDIO**
- **Archivo involucrado:** [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L731-L737) y `1047-1164`
- **Función o método:** `MainWindow.create_pos()`, `update_cart_table()`, `on_sale_table_item_changed()`
- **Líneas de código:** `731-737`, `1059-1078`, `1140-1164`
- **Cómo reproducir:** Agregar 2 productos distintos al carrito POS. Intentar quitar solo uno de ellos sin cancelar toda la venta.
- **Consecuencia potencial:** Retrasos en fila de caja y frustración del cajero al tener que cancelar toda la venta con `"Cancelar Venta"` si escaneó un producto por error.
- **Evidencia del hallazgo:** `self.sale_table` no tiene columna de acción para eliminar fila, ni atajo `Delete`/`Supr`, y poner cantidad `0` es rechazado como `ValueError`.
- **Solución recomendada:** Permitir que ingresar `0` en la columna `Cant.` elimine el renglón del carrito (o agregar botón `"❌"` / tecla `Supr` para quitar el producto seleccionado).
- **Complejidad estimada:** Baja (20 minutos).

---

#### 15. `AUD-CAJA-01` — Apertura de Caja y Movimientos Manuales Permiten Montos Negativos o Cero
- **Módulo afectado:** Caja
- **Nivel de riesgo:** **MEDIO**
- **Archivo involucrado:** [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L2277-L2299) y `3365-3394`
- **Función o método:** `MainWindow.open_caja_action()`, `add_movement_action()`, `CajaMovementDialog.get_data()`
- **Líneas de código:** `2279-2298`, `3389-3393`
- **Cómo reproducir:** En **Caja**, escribir `-500` en el monto inicial de apertura o abrir `+ Ingreso` / `- Retiro` y escribir `-100` o dejar el monto vacío (`0.0`).
- **Consecuencia potencial:** Descuadre matemático del efectivo esperado en caja (`esperado = m_inicial + efectivo + ingresos - retiros`).
- **Evidencia del hallazgo:** `monto = float(self.monto_apertura.text())` no valida `if monto < 0:`. En `CajaMovementDialog`, si se ingresa texto inválido devuelve `0.0, ""` y `add_movement_action` inserta un movimiento de `$0.00` en la base de datos.
- **Solución recomendada:** Validar `monto >= 0` en apertura de caja y `monto > 0` con motivo obligatorio en `CajaMovementDialog` antes de aceptar el diálogo.
- **Complejidad estimada:** Baja (15 minutos).

---

#### 16. `AUD-TAX-01` — Filtro `"Estado Pago"` (`rep_pay_status_combo`) en Sales Tax Reports No Está Conectado a la Consulta
- **Módulo afectado:** Finanzas -> Tax Management & Sales Tax Reports
- **Nivel de riesgo:** **MEDIO**
- **Archivo involucrado:** [tax_management_widget.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/tax_management_widget.py#L632-L635) y `823-911`
- **Función o método:** `TaxManagementWidget.setup_reports_subtab()` y `load_tax_reports()`
- **Líneas de código:** `632-635`, `823-911`
- **Cómo reproducir:** Ir a **Finanzas -> Tax Management & Sales Tax -> Sales Tax Reports** y cambiar el combo `"Estado Pago:"` entre `"Todos"`, `"Con Saldo Pendiente"` y `"Remitidos"`.
- **Consecuencia potencial:** El usuario cree estar filtrando por estado de pago fiscal, pero la tabla muestra exactamente los mismos registros.
- **Evidencia del hallazgo:** `self.rep_pay_status_combo` se crea en la línea 632 pero no se referencia en ninguna parte de `load_tax_reports()`.
- **Solución recomendada:** Aplicar el filtro de `self.rep_pay_status_combo.currentText()` en `load_tax_reports()` (o filtrar las vistas según el saldo pendiente de `sales_tax_payable_balance` / cambiar automáticamente a la vista de `"remittances"` cuando se elija `"Remitidos"`).
- **Complejidad estimada:** Baja (15 minutos).

---

#### 17. `AUD-FIN-05` — Confusión entre Impuesto Individual por Artículo (`in_item_tax %`) e Impuesto de la Orden (`in_tax $`) en Compras
- **Módulo afectado:** Compras (`PurchasesTab`)
- **Nivel de riesgo:** **MEDIO**
- **Archivo involucrado:** [purchases_tab.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/purchases_tab.py#L389-L394) y `1148-1154`
- **Función o método:** `PurchasesTab.update_order_totals()` y `save_order()`
- **Líneas de código:** `389-394`, `1049-1050`, `1148-1154`
- **Cómo reproducir:** En **Compras -> Compra Rápida**, seleccionar un producto con costo `$100.00`, poner `Impuesto: 10 %` en la tarjeta del producto, agregarlo a la orden y dejar el campo inferior `Impuestos / Tax: $ 0.00`.
- **Consecuencia potencial:** El precio sugerido de venta sí incluye el 10%, pero el `Total` de la orden de compra y el gasto registrado en Finanzas quedan en `$100.00` (sin el 10% de impuesto), a menos que el usuario vuelva a escribir manualmente `$10.00` en el campo inferior `Impuestos / Tax`.
- **Evidencia del hallazgo:** `update_order_totals()` calcula `subtotal = sum(i['quantity'] * i['unit_cost'] for i in self.current_order_items)` e ignora `i['tax_percentage']`.
- **Solución recomendada:** Sincronizar o autocalcular `self.in_tax` con la suma de los impuestos por línea `sum(i['quantity'] * i['unit_cost'] * (i['tax_percentage']/100.0))` cuando el usuario capture porcentaje de impuesto por artículo, permitiendo ajuste manual si lo desea.
- **Complejidad estimada:** Baja (20 minutos).

---

#### 18. `AUD-POS-02` — Truncamiento y Desalineación en Líneas de Ticket Térmico de 58mm con Importes `>= $1,000.00` y Mezcla de 2 vs 3 Decimales
- **Módulo afectado:** Impresión de Tickets (`ticket_printer.py`)
- **Nivel de riesgo:** **MEDIO**
- **Archivo involucrado:** [ticket_printer.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/ticket_printer.py#L195-L219)
- **Función o método:** `TicketPrinter.formatear_ticket()`
- **Líneas de código:** `195-219`
- **Cómo reproducir:** Vender un equipo de `$1,250.00` (o con 3 decimales) con ancho de papel configurado en `58 mm` (`width = 32`).
- **Consecuencia potencial:** `f"${price:,.2f}"` para `$1,250.00` ocupa 9 caracteres (`$1,250.00`), excediendo `col_precio = 8` y `col_imp = 8`, lo que empuja el texto a la siguiente línea del rollo térmico de 58mm, además de mostrar 2 decimales en las líneas de producto y 3 decimales en el subtotal/total.
- **Evidencia del hallazgo:** Líneas 196-197 y 215 de `ticket_printer.py`.
- **Solución recomendada:** Ajustar el formato de renglón en 58mm (por ejemplo, línea 1: nombre del producto; línea 2: `Cant x $Precio = $Importe` alineado a la derecha) para soportar importes de miles de dólares y 3 decimales sin desbordar los 32 caracteres.
- **Complejidad estimada:** Baja (25 minutos).

---

#### 19. `AUD-INV-01` — Colisión de Nombres de Archivo de Imagen en `BusinessLogic.resize_product_image`
- **Módulo afectado:** Inventario (`logic.py`)
- **Nivel de riesgo:** **MEDIO**
- **Archivo involucrado:** [logic.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/logic.py#L15-L35)
- **Función o método:** `BusinessLogic.resize_product_image()`
- **Líneas de código:** `26-32`
- **Cómo reproducir:** Crear Producto A seleccionando `C:\Fotos\DeWalt\frontal.jpg` y luego crear Producto B seleccionando `C:\Fotos\Milwaukee\frontal.jpg`.
- **Consecuencia potencial:** Ambos productos quedan apuntando a `data/images/frontal.jpg` y la foto del Producto B sobrescribe la del Producto A.
- **Evidencia del hallazgo:** `filename = os.path.basename(image_path)` sin prefijo único ni SKU/UUID.
- **Solución recomendada:** Generar un nombre único de archivo usando el SKU o un hash/timestamp (ej. `f"{uuid.uuid4().hex[:8]}_{filename}"`).
- **Complejidad estimada:** Baja (10 minutos).

---

#### 20. `AUD-SEC-04` — Falta de Sanitización contra Inyección de Fórmulas (CSV/Excel Formula Injection) en Exportaciones `.xlsx`
- **Módulo afectado:** Reportes / Finanzas / Tax Reports
- **Nivel de riesgo:** **MEDIO**
- **Archivos involucrados:** [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L375-L429), [finances_tab.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/finances_tab.py#L1634-L1675), [tax_management_widget.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/tax_management_widget.py#L912-L944)
- **Función o método:** `export_dashboard_excel()`, `export_table_to_excel()`, `export_tax_report_excel()`
- **Líneas de código:** `finances_tab.py:1661-1669`
- **Cómo reproducir:** Registrar una nota o concepto que inicie con `=HYPERLINK(...)` o `=CMD|...` y exportar a Excel.
- **Consecuencia potencial:** Al abrir el archivo `.xlsx` en Microsoft Excel, cualquier celda de texto que comience con `=`, `+`, `-` o `@` puede ser interpretada como fórmula ejecutable.
- **Evidencia del hallazgo:** Los strings se pasan directamente a `pd.DataFrame` sin prefijar `'`.
- **Solución recomendada:** Sanitizar valores de tipo `str` que comiencen con `('=', '+', '@')` anteponiendo un apóstrofe `'` al construir el DataFrame de exportación.
- **Complejidad estimada:** Baja (15 minutos).

---

#### 21. `AUD-ARCH-03` — Dependencias `pyserial`, `qrcode` y Fijación de Versiones Ausentes en `requirements.txt`
- **Módulo afectado:** Configuración de Entorno / Despliegue
- **Nivel de riesgo:** **MEDIO**
- **Archivo involucrado:** [requirements.txt](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/requirements.txt#L1-L11)
- **Cómo reproducir:** Instalar el proyecto en una máquina limpia ejecutando `pip install -r requirements.txt` e invocar `EscPosPrinter` o `QRGenerator`.
- **Consecuencia potencial:** `ModuleNotFoundError: No module named 'serial'` o `'qrcode'`.
- **Evidencia del hallazgo:** `requirements.txt` solo tiene 11 líneas y no incluye `pyserial` ni `qrcode`, los cuales sí están instalados en `venv` y declarados en `main.spec`.
- **Solución recomendada:** Agregar `pyserial` y `qrcode` a `requirements.txt` con versiones compatibles documentadas.
- **Complejidad estimada:** Baja (5 minutos).

---

#### 22. `AUD-DB-02` — Eliminación de Categorías, Proveedores o Tarjetas en Configuración Falla Silenciosamente o Sin Explicación Clara cuando Tienen Registros Asociados
- **Módulo afectado:** Configuración (Proveedores, Tarjetas, Categorías, Personal)
- **Nivel de riesgo:** **MEDIO**
- **Archivos involucrados:** [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L2906-L2949), [database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L2909-L2955)
- **Función o método:** `MainWindow.delete_supplier()`, `delete_card()`, `delete_category()`, `delete_personnel()`
- **Líneas de código:** `main.py:2906-2913`, `2942-2949`, `3033-3039`, `3160-3167`
- **Cómo reproducir:** En **Configuración -> Proveedores**, seleccionar `"Home Depot"` (que tiene órdenes de compra asociadas) y hacer clic en **"Eliminar Seleccionado"**.
- **Consecuencia potencial:** `self.db.delete_supplier(s_id)` falla por `FOREIGN KEY constraint failed` y retorna `False`, pero `MainWindow.delete_supplier()` **no muestra ningún mensaje al usuario** (`if self.db.delete_supplier(s_id): ...` sin bloque `else:`), dando la impresión de que el botón no funciona. Además, para Categorías y Personal no hay clave foránea y se eliminan sin pedir confirmación (`QMessageBox.question`).
- **Evidencia del hallazgo:** Líneas 2906-2913 de `main.py`.
- **Solución recomendada:** Agregar diálogo de confirmación antes de eliminar y mostrar un aviso claro cuando un proveedor o tarjeta no pueda eliminarse por tener compras o cuentas por pagar vinculadas.
- **Complejidad estimada:** Baja (20 minutos).

---

#### 23. `AUD-PERF-01` — Consulta N+1 y Recálculo Completo de `get_tax_configurations()` en Cada Cambio del Carrito POS
- **Módulo afectado:** Punto de Venta (POS) / Tax Management (`database.py`)
- **Nivel de riesgo:** **MEDIO**
- **Archivo involucrado:** [database.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/database.py#L4275-L4372) y `4493-4634`
- **Función o método:** `DatabaseManager.calculate_sale_taxes()`, `get_default_tax_configuration()`, `get_tax_configurations()`
- **Líneas de código:** `4300-4323`, `4519-4586`
- **Cómo reproducir:** Agregar productos o escribir en el campo de descuento del POS (`self.pos_discount.textChanged.connect(self.update_cart_table)`).
- **Consecuencia potencial:** En cada tecla presionada en el campo de descuento o cambio de cantidad, `update_cart_table()` llama a `calculate_sale_taxes()`, que abre múltiples conexiones SQLite: una por producto para consultar `is_taxable`, luego carga **todas** las configuraciones fiscales de la base de datos (`get_tax_configurations`), y por cada configuración abre 2 conexiones adicionales (`calculate_combined_tax_rate` -> `get_tax_rates` y otra vez `get_tax_rates`).
- **Evidencia del hallazgo:** En `database.py:4300-4303`, el bucle `for row in rows:` ejecuta `self.calculate_combined_tax_rate(cid)` y `self.get_tax_rates(cid)` abriendo 2 conexiones nuevas por cada fila.
- **Solución recomendada:** Unificar la consulta de `is_taxable` y de la configuración fiscal predeterminada en una sola conexión SQLite dentro de `calculate_sale_taxes()`.
- **Complejidad estimada:** Baja (30 minutos).

---

### HALLAZGOS BAJOS (5)

#### 24. `AUD-ARCH-01` — Uso de Backend `Qt5Agg` en Matplotlib sobre Entorno `PyQt6` y `plt.style.use('dark_background')` Repetitivo
- **Módulo afectado:** Reportes / Gráficas (`logic.py`)
- **Nivel de riesgo:** **BAJO**
- **Archivo involucrado:** [logic.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/logic.py#L4-L7) y `79`
- **Función o método:** `MplCanvas.__init__()`
- **Líneas de código:** `4-7`, `79`
- **Consecuencia potencial:** Deprecación en Matplotlib al usar `backend_qt5agg` con `PyQt6` y sobrecarga al reconfigurar `plt.style.use` en cada instancia.
- **Solución recomendada:** Usar `from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas` y `matplotlib.use('QtAgg')`.
- **Complejidad estimada:** Baja (5 minutos).

---

#### 25. `AUD-UX-02` — Estilos Oscuros Fijos Remanentes en `PurchasesTab`, `CajaHistoryDialog` y `Customers` cuando se Activa el Modo Claro
- **Módulo afectado:** Experiencia de Usuario (Modo Claro / Modo Oscuro)
- **Nivel de riesgo:** **BAJO**
- **Archivos involucrados:** [purchases_tab.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/purchases_tab.py#L32-L36), `249-256`, `320-324`, `500`, `1071`; [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L3240-L3250), `3868`, `3876`, `4692`; [finances_tab.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/finances_tab.py#L357), `732-754`
- **Función o método:** `PurchasesTab.setup_ui()`, `MainWindow.create_customers()`, `EditProductDialog.init_ui()`, `CajaHistoryDialog.__init__()`, `FinancesTab.setup_debts_tab()`
- **Cómo reproducir:** Con el sistema en **Modo Claro**, entrar a **Clientes** (las listas de *"Top Clientes"* a la derecha tienen texto blanco `color: #F8FAFC` sobre tarjeta blanca `#FFFFFF`, haciéndolas invisibles), o entrar a **Compras** (las pestañas y tabla de resumen usan fondos oscuros fijos `#0F172A` y texto amarillo `Qt.GlobalColor.yellow`), o a **Finanzas -> Cuentas por Pagar** (`self.debt_table` tiene estilo oscuro fijo en líneas 732-754).
- **Consecuencia potencial:** Elementos con bajo contraste o texto blanco sobre fondo blanco en Modo Claro (especialmente `top_spent_list`, `top_freq_list` y `top_promo_list` en el módulo **Clientes**).
- **Evidencia del hallazgo:**
  - `main.py:3240`: `self.top_spent_list.setStyleSheet("background: transparent; color: #F8FAFC; font-size: 10pt; border: none;")` -> Texto blanco `#F8FAFC` sobre `ui.Card()` blanco en Modo Claro.
  - `purchases_tab.py:1807`: `question_lbl.setStyleSheet("font-size: 11pt; font-weight: bold; color: white;")` en `ReceiveOrderDialog`.
- **Solución recomendada:** Remover los `setStyleSheet` con colores oscuros/blancos fijos en esos widgets para que hereden automáticamente la paleta de `LIGHT_STYLE_SHEET` y `DARK_STYLE_SHEET`.
- **Complejidad estimada:** Baja (25 minutos).

---

#### 26. `AUD-ARCH-04` — Duplicación de Instancias de Widgets en `NewProductDialog.init_ui`
- **Módulo afectado:** Inventario -> Nuevo Producto (`main.py`)
- **Nivel de riesgo:** **BAJO**
- **Archivo involucrado:** [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L3675-L3723)
- **Función o método:** `NewProductDialog.init_ui()`
- **Líneas de código:** `3675-3723`
- **Consecuencia potencial:** Creación innecesaria de 16 objetos `QWidget` huérfanos en memoria cada vez que se abre el diálogo de nuevo producto.
- **Solución recomendada:** Eliminar las líneas duplicadas `3682-3690` y `3718-3722`.
- **Complejidad estimada:** Baja (5 minutos).

---

#### 27. `AUD-ARCH-02` — Código Legado Inactivo en `MainWindow` (`init_combo_ui`, `register_purchase`, `CajaHistoryDialog`)
- **Módulo afectado:** Arquitectura (`main.py`)
- **Nivel de riesgo:** **BAJO**
- **Archivo involucrado:** [main.py](file:///c:/Users/DIRECCION/Documents/proyectos/punto%20deventa/main.py#L1291-L2033)
- **Consecuencia potencial:** Incrementa la complejidad de mantenimiento al existir dos implementaciones del módulo de compras en archivos distintos (`main.py` vs `purchases_tab.py`).
- **Solución recomendada:** Documentar como deprecado o encapsular para evitar confusiones en mantenimientos futuros (respetando la regla de no eliminar código sin autorización).
- **Complejidad estimada:** Baja.

---

#### 28. `AUD-SEC-05` — Respaldos y Archivos `.db` de Prueba Expuestos en el Directorio Raíz del Proyecto
- **Módulo afectado:** Seguridad / Higiene del Entorno
- **Nivel de riesgo:** **BAJO**
- **Archivos involucrados:** `pos_database.db` (0 bytes), `pos_old.db` (0 bytes), `test_pos.db` (0 bytes), `provision_old.db.bak`, `test_audit.db`, `test_combo_flow.db`
- **Consecuencia potencial:** Riesgo de que el usuario seleccione por error una base de datos de prueba o de 0 bytes desde el diálogo de **Importar Base de Datos** (dado que el selector abre por defecto el directorio raíz del proyecto).
- **Solución recomendada:** Mover archivos `.db` de prueba o antiguos a una subcarpeta de archivo/respaldo y excluirlos del selector de importación si están vacíos.
- **Complejidad estimada:** Baja (10 minutos).

---

## 7. PLAN DE REMEDIACIÓN PRIORIZADO (FASE 10)

> [!IMPORTANT]
> **De acuerdo con tus instrucciones, NO se ha modificado ningún archivo del sistema durante esta auditoría.** A continuación se presenta el plan de trabajo estructurado por prioridades para ejecutar en cuanto otorgues tu autorización.

### Prioridad 1: Vulnerabilidades Críticas, Crashes y Riesgos de Pérdida de Datos
1. **Corregir `AUD-BUG-01` (Crash en Buscador Histórico de Tickets de Caja):**
   - **Archivo a modificar:** `main.py` (`CajaHistoryAndTicketsDialog`, líneas `5560-5586`).
   - **Prueba posterior:** Prueba automatizada `pytest-qt` haciendo clic en los botones `"👁️ Ver"` y `"✖ Anular"` dentro de `CajaHistoryAndTicketsDialog`.
2. **Corregir `AUD-SEC-02` (Blindaje de Importación y Respaldo Automático de Base de Datos):**
   - **Archivos a modificar:** `main.py` (`import_database_action`) y `database.py` (`validate_sqlite_backup_file`).
   - **Prueba posterior:** Intentar importar un archivo corrupto o de 0 bytes y verificar que sea rechazado sin tocar `provision.db`, además de confirmar la creación automática de un backup previo antes de cualquier importación válida o reinicio de fábrica.
3. **Corregir `AUD-FIN-01` (Cálculo Exacto con Descuento Proporcional en `return_sale_items`):**
   - **Archivo a modificar:** `database.py` (`return_sale_items`, líneas `4696-4767`).
   - **Prueba posterior:** Prueba unitaria de venta con descuento + Sales Tax seguida de devolución parcial de 1 unidad, verificando que el monto reembolsado sea exactamente lo que pagó el cliente por esa unidad.
4. **Corregir `AUD-SEC-01` (Control de Autorización por PIN/Contraseña de Administrador para Operaciones Críticas):**
   - **Archivos a modificar:** `database.py` y `main.py`.
   - **Prueba posterior:** Verificar que Reinicio de Fábrica, Importación de BD, Eliminación de Productos y Anulación de Ventas requieran validación de credencial administrativa.

### Prioridad 2: Errores que Afectan Ventas, Inventario, Caja y Finanzas
5. **Corregir `AUD-DB-01` (Cierre Garantizado de Conexiones SQLite + Modo WAL + Timeout):**
   - **Archivo a modificar:** `database.py` (`get_connection`).
   - **Prueba posterior:** Prueba de estrés con operaciones secuenciales y fallos inducidos verificando cero errores `database is locked`.
6. **Corregir `AUD-FIN-02` (Integridad de Cajas Cerradas ante Devoluciones Parciales):**
   - **Archivo a modificar:** `database.py` (`return_sale_items`).
   - **Prueba posterior:** Verificar que devolver parcialmente un ticket de una caja cerrada registre la salida de efectivo en la caja abierta actual sin alterar el corte histórico de la caja cerrada.
7. **Corregir `AUD-BUG-02` (Subconsulta SQL de `inventory_batches.actual_unit_cost` en `EditProductDialog`):**
   - **Archivo a modificar:** `main.py` (línea `4024`).
   - **Prueba posterior:** Prueba automatizada con producto cuyo costo proviene de un lote FIFO.
8. **Corregir `AUD-FIN-03`, `AUD-FIN-04`, `AUD-REP-01` y `AUD-SEC-03`:**
   - **Archivos a modificar:** `database.py`, `finances_tab.py`, `main.py`.
   - **Prueba posterior:** Pruebas de liquidación de cuenta por pagar con descuento en caja, exclusión de órdenes canceladas en `get_financial_health_data()`, protección de productos con ventas históricas y cuadre entre tarjeta del Dashboard y `SalesDetailDialog`.

### Prioridad 3: Problemas Funcionales, Validaciones y Estabilidad
9. **Corregir `AUD-POS-01` y `AUD-UX-01` (Escape de comodines `%`/`_` en POS y eliminación de renglón individual del carrito):**
   - **Archivos a modificar:** `database.py` (`get_product_for_pos`, `get_product_by_sku_or_name`) y `main.py` (`create_pos`, `update_cart_table`, `on_sale_table_item_changed`).
10. **Corregir `AUD-BUG-03`, `AUD-CAJA-01`, `AUD-TAX-01`, `AUD-FIN-05`, `AUD-POS-02` y `AUD-DB-02`:**
    - **Archivos a modificar:** `main.py`, `ticket_printer.py`, `tax_management_widget.py`, `purchases_tab.py`.

### Prioridad 4: Optimización, Rendimiento, Modo Claro y Calidad de Código
11. **Corregir `AUD-UX-02` (Legibilidad al 100% en Modo Claro para listas de Clientes, tablas de Compras/Deudas y diálogos):**
    - **Archivos a modificar:** `main.py`, `purchases_tab.py`, `finances_tab.py`.
12. **Corregir `AUD-PERF-01`, `AUD-INV-01`, `AUD-SEC-04`, `AUD-ARCH-01`, `AUD-ARCH-03` y `AUD-ARCH-04`:**
    - **Archivos a modificar:** `database.py`, `logic.py`, `main.py`, `finances_tab.py`, `tax_management_widget.py`, `requirements.txt`.
