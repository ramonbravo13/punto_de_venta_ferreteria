from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
                             QPushButton, QTableWidget, QTableWidgetItem, QHeaderView, 
                             QDialog, QFormLayout, QLineEdit, QComboBox, QDoubleSpinBox, 
                             QCheckBox, QMessageBox, QTabWidget, QDateEdit, QScrollArea, QRadioButton,
                             QGridLayout, QCompleter, QFrame, QProgressBar)
from PyQt6.QtCore import Qt, QDate
from PyQt6.QtCore import QStringListModel
import ui_components as ui
from datetime import datetime
import uuid

class PurchasesTab(QWidget):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.main_window = parent
        self.current_order_items = []
        self._syncing_price = False
        self.combo_locked = False
        self.prev_purchase_mode = "Individual"
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)

        title = ui.QLabel("Módulo de Compras")
        title.setObjectName("Title")
        layout.addWidget(title)

        self.tabs = QTabWidget()

        # Tab 1: Registro de Compra Rápida
        self.tab_new_order = QWidget()
        self.setup_new_order_tab()
        self.tabs.addTab(self.tab_new_order, "⚡ Compra Rápida")

        # Tab 2: Órdenes (Historial)
        self.tab_history = QWidget()
        self.setup_history_tab()
        self.tabs.addTab(self.tab_history, "📋 Órdenes")

        # Tab 3: Recibir Orden
        self.tab_receive = QWidget()
        self.setup_receive_tab()
        self.tabs.addTab(self.tab_receive, "📦 Recibir Orden")

        layout.addWidget(self.tabs)
        self.tabs.currentChanged.connect(self.on_tab_changed)

    def on_payment_method_changed(self, text):
        visible = text in ["A crédito", "Tarjeta"]
        self.in_card.setVisible(visible)
        if hasattr(self, 'lbl_card'):
            self.lbl_card.setVisible(visible)

    def load_cards(self):
        self.in_card.clear()
        cards = self.db.get_all_credit_cards()
        for card in cards:
            c_id, name, cut_day, payment_day, bank, last_digits, limit, is_active = card
            if is_active:
                self.in_card.addItem(f"{name} ({bank} - {last_digits})", userData=c_id)

    def load_suppliers(self):
        self.in_supplier.clear()
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT id, name FROM suppliers")
                for sid, name in cursor.fetchall():
                    self.in_supplier.addItem(name, sid)
        except Exception as e:
            pass

    def setup_new_order_tab(self):
        main_layout = QVBoxLayout(self.tab_new_order)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        
        scroll_content = QWidget()
        layout = QVBoxLayout(scroll_content)
        layout.setSpacing(20)

        # Formulario Cabecera
        header_card = ui.Card()
        header_layout = QGridLayout(header_card)
        header_layout.setSpacing(15)
        
        self.in_supplier = QComboBox()
        self.load_suppliers()
        
        self.in_type = QComboBox()
        self.in_type.addItems(["Física", "En Línea"])
        self.in_type.currentTextChanged.connect(self.on_purchase_type_changed)
        
        self.in_mode = QComboBox()
        self.in_mode.addItems(["Individual", "Combo (Paquete)"])
        self.in_mode.currentTextChanged.connect(self.on_purchase_mode_changed)
        
        self.in_state = QComboBox()
        self.in_state.addItems([
            "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", 
            "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", 
            "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", 
            "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", 
            "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY"
        ])
        self.in_state.setCurrentText("TX") # Default optional
        self.in_tracking = QLineEdit()
        self.in_tracking.setPlaceholderText("Tracking Number (Solo En Línea)")
        self.in_tracking.setEnabled(False)
        
        self.in_delivery_date = QDateEdit()
        self.in_delivery_date.setCalendarPopup(True)
        self.in_delivery_date.setDate(QDate.currentDate().addDays(3))
        self.in_delivery_date.setEnabled(False)
        
        self.in_payment_method = QComboBox()
        self.in_payment_method.addItems(["Efectivo", "Tarjeta", "A crédito"])
        self.in_payment_method.currentTextChanged.connect(self.on_payment_method_changed)
        
        self.lbl_card = QLabel("Tarjeta:")
        self.lbl_card.setVisible(False)
        self.in_card = QComboBox()
        self.in_card.setVisible(False)
        self.load_cards()
        
        # Fila 0
        header_layout.addWidget(QLabel("Proveedor:"), 0, 0)
        header_layout.addWidget(self.in_supplier, 0, 1)
        
        header_layout.addWidget(QLabel("Modalidad:"), 0, 2)
        header_layout.addWidget(self.in_mode, 0, 3)
        
        header_layout.addWidget(QLabel("Tipo de Compra:"), 0, 4)
        header_layout.addWidget(self.in_type, 0, 5)
        
        header_layout.addWidget(QLabel("Estado de origen:"), 0, 6)
        header_layout.addWidget(self.in_state, 0, 7)
        
        # Fila 1
        header_layout.addWidget(QLabel("Tracking / Guía:"), 1, 0)
        header_layout.addWidget(self.in_tracking, 1, 1)
        
        header_layout.addWidget(QLabel("Fecha estimada entrega:"), 1, 2)
        header_layout.addWidget(self.in_delivery_date, 1, 3)
        
        header_layout.addWidget(QLabel("Método de Pago:"), 1, 4)
        header_layout.addWidget(self.in_payment_method, 1, 5)
        
        header_layout.addWidget(self.lbl_card, 1, 6)
        header_layout.addWidget(self.in_card, 1, 7)
        
        layout.addWidget(header_card)
        
        # Panel de Configuración y Monitor de Presupuesto del Paquete / Combo (Módulos A y B)
        self.combo_card = ui.Card()
        combo_layout = QVBoxLayout(self.combo_card)
        combo_layout.setContentsMargins(15, 12, 15, 12)
        combo_layout.setSpacing(12)

        # Header del Combo
        combo_header_row = QHBoxLayout()
        lbl_step1 = QLabel("📦 Configuración del Paquete / Combo (Cálculo Manual sobre Presupuesto Inicial)")
        lbl_step1.setStyleSheet("font-size: 11pt; font-weight: bold; color: #38BDF8;")
        combo_header_row.addWidget(lbl_step1)
        combo_header_row.addStretch()
        lbl_method_badge = QLabel("🔒 Método: Manual ($) — Costos de Inventario Protegidos")
        lbl_method_badge.setStyleSheet("background: #1E293B; color: #10B981; border: 1px solid #10B981; border-radius: 4px; padding: 3px 8px; font-weight: bold; font-size: 9pt;")
        combo_header_row.addWidget(lbl_method_badge)
        combo_layout.addLayout(combo_header_row)

        # Fila de Parámetros Base (Sin candado restrictivo entre métodos)
        form_combo_row = QHBoxLayout()
        form_combo_row.setSpacing(12)

        self.in_combo_name = QLineEdit()
        self.in_combo_name.setPlaceholderText("Ej: Paquete Herramientas Taller / Lote Laptops")
        self.in_combo_name.setMinimumHeight(36)

        self.in_combo_total = QDoubleSpinBox()
        self.in_combo_total.setRange(0, 999999)
        self.in_combo_total.setPrefix("$ ")
        self.in_combo_total.setDecimals(2)
        self.in_combo_total.setMinimumHeight(36)
        self.in_combo_total.valueChanged.connect(self.on_combo_total_changed)

        # Solo existe el método Manual ($) por requerimiento de negocio (Módulo A)
        self.in_combo_method = QComboBox()
        self.in_combo_method.addItems(["Manual ($)"])
        self.in_combo_method.setMinimumHeight(36)
        self.in_combo_method.setEnabled(False)
        self.in_combo_method.currentTextChanged.connect(self.on_combo_method_changed)

        form_combo_row.addWidget(QLabel("Nombre del Paquete:"))
        form_combo_row.addWidget(self.in_combo_name, 2)
        form_combo_row.addWidget(QLabel("Presupuesto Inicial ($):"))
        form_combo_row.addWidget(self.in_combo_total, 1)
        form_combo_row.addWidget(QLabel("Cálculo:"))
        form_combo_row.addWidget(self.in_combo_method, 1)

        # Se conservan referencias ocultas de botones por compatibilidad sin candado de bloqueo
        self.btn_lock_combo = ui.PrimaryButton("🔒 Aplicar Presupuesto")
        self.btn_lock_combo.setMinimumHeight(36)
        self.btn_lock_combo.clicked.connect(self.lock_combo_and_start)
        self.btn_lock_combo.hide()
        form_combo_row.addWidget(self.btn_lock_combo)

        self.btn_unlock_combo = QPushButton("🔓 Modificar Configuración")
        self.btn_unlock_combo.setMinimumHeight(36)
        self.btn_unlock_combo.clicked.connect(self.unlock_combo_for_editing)
        self.btn_unlock_combo.hide()
        form_combo_row.addWidget(self.btn_unlock_combo)

        # Botón Reiniciar / Cancelar Paquete
        self.btn_cancel_combo = QPushButton("✖ Limpiar Paquete")
        self.btn_cancel_combo.setMinimumHeight(36)
        self.btn_cancel_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel_combo.setStyleSheet("""
            QPushButton {
                background-color: #334155;
                color: #EF4444;
                border: 1px solid #EF4444;
                padding: 6px 12px;
                font-weight: bold;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #EF4444;
                color: white;
            }
        """)
        self.btn_cancel_combo.clicked.connect(self.cancel_combo)
        form_combo_row.addWidget(self.btn_cancel_combo)

        combo_layout.addLayout(form_combo_row)

        # Panel Permanente de Monitoreo de Presupuesto Descontable (Módulo B)
        self.combo_balance_frame = ui.Card()
        balance_vbox = QVBoxLayout(self.combo_balance_frame)
        balance_vbox.setContentsMargins(12, 8, 12, 8)
        balance_vbox.setSpacing(8)

        balance_layout = QHBoxLayout()
        balance_layout.setSpacing(18)

        self.lbl_combo_bal_total = QLabel("💰 Presupuesto Inicial: $0.00")
        self.lbl_combo_bal_total.setStyleSheet("font-weight: bold; color: #0284C7; font-size: 10pt;")

        self.lbl_combo_bal_assigned = QLabel("📉 Importe Acumulado: $0.00")
        self.lbl_combo_bal_assigned.setStyleSheet("font-weight: bold; color: #0EA5E9; font-size: 10pt;")

        self.lbl_combo_bal_diff = QLabel("💵 Saldo Disponible: $0.00")
        self.lbl_combo_bal_diff.setStyleSheet("font-weight: bold; color: #10B981; font-size: 11pt;")

        self.lbl_combo_pct_used = QLabel("📊 Utilizado: 0.0%")
        self.lbl_combo_pct_used.setStyleSheet("font-weight: bold; color: #A855F7; font-size: 10pt;")

        self.lbl_combo_items_count = QLabel("📦 Productos Seleccionados: 0 (0 pzas)")
        self.lbl_combo_items_count.setStyleSheet("font-weight: bold; color: #64748B; font-size: 10pt;")

        balance_layout.addWidget(self.lbl_combo_bal_total)
        balance_layout.addWidget(self.lbl_combo_bal_assigned)
        balance_layout.addWidget(self.lbl_combo_bal_diff)
        balance_layout.addWidget(self.lbl_combo_pct_used)
        balance_layout.addWidget(self.lbl_combo_items_count)
        balance_layout.addStretch()
        balance_vbox.addLayout(balance_layout)

        progress_row = QHBoxLayout()
        self.combo_progress_bar = QProgressBar()
        self.combo_progress_bar.setRange(0, 100)
        self.combo_progress_bar.setValue(0)
        self.combo_progress_bar.setMaximumHeight(14)
        self.combo_progress_bar.setStyleSheet("""
            QProgressBar {
                border: 1px solid #94A3B8;
                border-radius: 4px;
                background-color: #E2E8F0;
                text-align: center;
                color: #0F172A;
                font-size: 8pt;
                font-weight: bold;
            }
            QProgressBar::chunk {
                background-color: #0EA5E9;
                border-radius: 3px;
            }
        """)
        self.lbl_combo_status_msg = QLabel("ℹ️ Defina el Presupuesto Inicial y agregue artículos para descontar del saldo.")
        self.lbl_combo_status_msg.setStyleSheet("font-weight: bold; color: #0284C7; font-size: 9.5pt;")
        progress_row.addWidget(self.combo_progress_bar, 2)
        progress_row.addWidget(self.lbl_combo_status_msg, 3)
        balance_vbox.addLayout(progress_row)

        combo_layout.addWidget(self.combo_balance_frame)
        self.combo_card.hide()

        layout.addWidget(self.combo_card)

        # Módulo B: Dos pantallas claras (Pantalla 1: Seleccionar y Agregar | Pantalla 2: Resumen de Artículos Seleccionados)
        self.work_tabs = QTabWidget()

        # --- PANTALLA 1: SELECCIONAR Y AGREGAR PRODUCTOS ---
        self.tab_select_products = QWidget()
        select_tab_layout = QVBoxLayout(self.tab_select_products)
        select_tab_layout.setContentsMargins(10, 10, 10, 10)
        select_tab_layout.setSpacing(10)

        self.products_card = ui.Card()
        products_card_layout = QVBoxLayout(self.products_card)
        products_card_layout.setContentsMargins(15, 12, 15, 12)
        products_card_layout.setSpacing(10)
        
        step2_header = QHBoxLayout()
        lbl_step2 = QLabel("🛒 Selección de Producto, Costo de Adquisición y Precio de Venta")
        lbl_step2.setStyleSheet("font-size: 11pt; font-weight: bold; color: #38BDF8;")
        step2_header.addWidget(lbl_step2)
        step2_header.addStretch()

        # Indicador de Costo de Compra Más Alto Bloqueado (Regla de Control Financiero - Módulo A)
        self.lbl_max_ref_cost = QLabel("🔒 Costo Máx. Inventario (Protegido): $ 0.00")
        self.lbl_max_ref_cost.setToolTip(
            "Costo histórico más alto registrado para este artículo.\n"
            "Se mantiene bloqueado como referencia de control financiero y NO se altera al armar paquetes."
        )
        self.lbl_max_ref_cost.setStyleSheet(
            "background-color: #1E293B; color: #F59E0B; border: 1px solid #F59E0B; "
            "border-radius: 4px; padding: 4px 10px; font-weight: bold; font-size: 9.5pt;"
        )
        step2_header.addWidget(self.lbl_max_ref_cost)
        products_card_layout.addLayout(step2_header)

        self.current_product_max_cost = 0.0

        products_grid = QGridLayout()
        products_grid.setSpacing(10)
        
        self.in_product = QLineEdit()
        self.in_product.setPlaceholderText("Buscar por ID, SKU o nombre del producto...")
        
        self.product_completer_model = QStringListModel()
        self.product_completer = QCompleter(self.product_completer_model, self)
        self.product_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.product_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.product_completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.in_product.setCompleter(self.product_completer)
        
        self.in_product.textEdited.connect(self.on_product_text_edited)
        self.product_completer.activated.connect(self.on_product_selected)
        
        self.in_qty = QDoubleSpinBox()
        self.in_qty.setDecimals(0)
        self.in_qty.setRange(1, 9999)
        self.in_qty.valueChanged.connect(self.calculate_suggested_price)
        
        self.in_cost = QDoubleSpinBox()
        self.in_cost.setDecimals(2)
        self.in_cost.setRange(0, 999999)
        self.in_cost.setPrefix("$ ")
        self.in_cost.valueChanged.connect(self.calculate_suggested_price)
        
        self.lbl_combo_pct = QLabel("Costo Asignado:")
        self.lbl_combo_pct.hide()
        self.in_combo_pct = self.in_cost  # Alias para compatibilidad
        
        self.in_item_tax = QDoubleSpinBox()
        self.in_item_tax.setDecimals(2)
        self.in_item_tax.setRange(0, 100)
        self.in_item_tax.setSuffix(" %")
        self.in_item_tax.valueChanged.connect(self.calculate_suggested_price)
        
        self.in_item_margin = QDoubleSpinBox()
        self.in_item_margin.setDecimals(2)
        self.in_item_margin.setRange(0, 1000)
        self.in_item_margin.setSuffix(" %")
        self.in_item_margin.setValue(30.0) # Default margin
        self.in_item_margin.valueChanged.connect(self.calculate_suggested_price)
        
        self.lbl_sug_price = QLabel("$ 0.00")
        self.lbl_sug_price.setStyleSheet("color: #38BDF8; font-weight: bold; font-size: 11pt;")
        
        self.btn_apply_sug = QPushButton("Aplicar")
        self.btn_apply_sug.setToolTip("Aplicar precio sugerido a precio de venta")
        self.btn_apply_sug.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply_sug.setStyleSheet("""
            QPushButton {
                background-color: #334155;
                color: #38BDF8;
                border: 1px solid #0EA5E9;
                padding: 4px 10px;
                border-radius: 4px;
                font-size: 9pt;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #0EA5E9;
                color: white;
            }
        """)
        self.btn_apply_sug.clicked.connect(self.apply_suggested_price)
        
        sug_box = QHBoxLayout()
        sug_box.setContentsMargins(0, 0, 0, 0)
        sug_box.setSpacing(6)
        sug_box.addWidget(self.lbl_sug_price)
        sug_box.addWidget(self.btn_apply_sug)
        
        self.in_selling_price = QDoubleSpinBox()
        self.in_selling_price.setDecimals(2)
        self.in_selling_price.setRange(0, 999999)
        self.in_selling_price.setPrefix("$ ")
        
        btn_add_item = ui.PrimaryButton("➕ Añadir Producto a la Orden / Paquete")
        btn_add_item.setMinimumHeight(36)
        btn_add_item.clicked.connect(self.add_item_to_order)

        self.btn_go_summary = QPushButton("📋 Ver Resumen de Artículos Seleccionados (0) ➔")
        self.btn_go_summary.setMinimumHeight(36)
        self.btn_go_summary.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_go_summary.setStyleSheet("""
            QPushButton {
                background-color: #1E293B;
                color: #38BDF8;
                border: 1px solid #0EA5E9;
                padding: 6px 14px;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #0EA5E9;
                color: white;
            }
        """)
        self.btn_go_summary.clicked.connect(lambda: self.work_tabs.setCurrentIndex(1))
        
        btn_new_product = ui.PrimaryButton("+ Nuevo")
        btn_new_product.clicked.connect(self.open_new_product)
        
        # Fila 0
        products_grid.addWidget(QLabel("Producto:"), 0, 0)
        products_grid.addWidget(self.in_product, 0, 1, 1, 2) # Ocupa 2 columnas
        products_grid.addWidget(btn_new_product, 0, 3)
        products_grid.addWidget(QLabel("Cant:"), 0, 4)
        products_grid.addWidget(self.in_qty, 0, 5)
        products_grid.addWidget(QLabel("Costo Adquisición U.:"), 0, 6)
        products_grid.addWidget(self.in_cost, 0, 7)
        
        # Fila 1
        products_grid.addWidget(QLabel("Impuesto:"), 1, 0)
        products_grid.addWidget(self.in_item_tax, 1, 1)
        products_grid.addWidget(QLabel("Ganancia:"), 1, 2)
        products_grid.addWidget(self.in_item_margin, 1, 3)
        products_grid.addWidget(QLabel("Sugerido:"), 1, 4)
        products_grid.addLayout(sug_box, 1, 5)
        products_grid.addWidget(QLabel("Precio Venta:"), 1, 6)
        products_grid.addWidget(self.in_selling_price, 1, 7)

        # Previsualización de impacto en el presupuesto en tiempo real
        self.lbl_live_budget_preview = QLabel("💡 Importe del artículo actual: $0.00")
        self.lbl_live_budget_preview.setStyleSheet("color: #94A3B8; font-weight: bold; font-size: 9.5pt;")
        products_grid.addWidget(self.lbl_live_budget_preview, 2, 0, 1, 8)
        
        # Fila 3: Botones de acción
        products_grid.addWidget(btn_add_item, 3, 0, 1, 5)
        products_grid.addWidget(self.btn_go_summary, 3, 5, 1, 3)
        
        products_card_layout.addLayout(products_grid)
        select_tab_layout.addWidget(self.products_card)

        # Vista rápida de últimos productos agregados en Pantalla 1 para contexto inmediato
        lbl_quick = QLabel("📌 Vista Rápida de Artículos Agregados (Use la pestaña 'Resumen de Artículos Seleccionados' para vista ampliada y edición):")
        lbl_quick.setStyleSheet("color: #94A3B8; font-size: 9pt;")
        select_tab_layout.addWidget(lbl_quick)

        self.quick_summary_label = QLabel("Sin productos seleccionados aún.")
        self.quick_summary_label.setWordWrap(True)
        self.quick_summary_label.setStyleSheet("padding: 8px 12px; border: 1px solid #94A3B8; border-radius: 6px; font-size: 9.5pt;")
        select_tab_layout.addWidget(self.quick_summary_label)

        # --- PANTALLA 2: RESUMEN DE ARTÍCULOS SELECCIONADOS (AMPLIADA) ---
        self.tab_summary_products = QWidget()
        summary_tab_layout = QVBoxLayout(self.tab_summary_products)
        summary_tab_layout.setContentsMargins(10, 10, 10, 10)
        summary_tab_layout.setSpacing(10)

        summary_top_bar = QHBoxLayout()
        lbl_summary_title = QLabel("📋 Resumen Detallado de Artículos Seleccionados en la Orden / Paquete")
        lbl_summary_title.setStyleSheet("font-size: 11pt; font-weight: bold; color: #38BDF8;")
        summary_top_bar.addWidget(lbl_summary_title)
        summary_top_bar.addStretch()

        btn_back_select = QPushButton("⬅ Seguir Agregando Productos")
        btn_back_select.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_back_select.setStyleSheet("""
            QPushButton {
                background-color: #1E293B;
                color: #38BDF8;
                border: 1px solid #0EA5E9;
                padding: 5px 12px;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #0EA5E9;
                color: white;
            }
        """)
        btn_back_select.clicked.connect(lambda: self.work_tabs.setCurrentIndex(0))
        summary_top_bar.addWidget(btn_back_select)
        summary_tab_layout.addLayout(summary_top_bar)

        # Tabla ampliada de items de la orden (10 columnas para diferenciar Costo Inv. Ref., Costo Adquisición, Precio Venta y % Presupuesto)
        self.order_table = QTableWidget(0, 10)
        self.order_table.setMinimumHeight(320)
        self.order_table.setAlternatingRowColors(True)
        self.order_table.verticalHeader().setDefaultSectionSize(38)
        self.order_table.setHorizontalHeaderLabels([
            "ID", "Producto", "Cant.", "🔒 Costo Inv. Ref.", "Costo Adquisición U.",
            "Impuesto %", "Precio Venta", "Subtotal Costo", "% Presupuesto", "Acciones"
        ])
        self.order_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.order_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.order_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.order_table.horizontalHeader().setSectionResizeMode(9, QHeaderView.ResizeMode.Fixed)
        self.order_table.setColumnWidth(9, 105)
        self.order_table.cellDoubleClicked.connect(self.on_order_table_double_clicked)
        summary_tab_layout.addWidget(self.order_table)

        self.work_tabs.addTab(self.tab_select_products, "1️⃣ Pantalla 1: Seleccionar y Agregar Productos")
        self.work_tabs.addTab(self.tab_summary_products, "2️⃣ Pantalla 2: Resumen de Artículos Seleccionados (0)")
        layout.addWidget(self.work_tabs)
        
        # Totales y Costos Adicionales
        totals_card = ui.Card()
        totals_layout = QHBoxLayout(totals_card)
        self.in_tax = QDoubleSpinBox()
        self.in_tax.setRange(0, 999999)
        self.in_tax.setPrefix("$ ")
        self.in_tax.valueChanged.connect(self.update_order_totals)
        
        self.in_shipping = QDoubleSpinBox()
        self.in_shipping.setRange(0, 999999)
        self.in_shipping.setPrefix("$ ")
        self.in_shipping.valueChanged.connect(self.update_order_totals)
        
        self.lbl_subtotal = QLabel("$ 0.00")
        self.lbl_subtotal.setStyleSheet("font-weight: bold; font-size: 11pt;")
        self.lbl_total = QLabel("$ 0.00")
        self.lbl_total.setStyleSheet("font-weight: bold; font-size: 14pt; color: #0EA5E9;")
        
        totals_layout.addWidget(QLabel("Subtotal:"))
        totals_layout.addWidget(self.lbl_subtotal)
        totals_layout.addStretch()
        totals_layout.addWidget(QLabel("Impuestos / Tax:"))
        totals_layout.addWidget(self.in_tax)
        totals_layout.addWidget(QLabel("Costo Envío:"))
        totals_layout.addWidget(self.in_shipping)
        totals_layout.addStretch()
        
        lbl_tot_title = QLabel("TOTAL:")
        lbl_tot_title.setStyleSheet("font-weight: bold; font-size: 12pt;")
        totals_layout.addWidget(lbl_tot_title)
        totals_layout.addWidget(self.lbl_total)
        
        layout.addWidget(totals_card)

        # Acciones
        actions_layout = QHBoxLayout()
        btn_confirm = ui.PrimaryButton("Registrar Compra")
        btn_confirm.setMinimumHeight(40)
        btn_confirm.clicked.connect(self.save_order)
        
        actions_layout.addWidget(btn_confirm)
        layout.addLayout(actions_layout)
        
        scroll.setWidget(scroll_content)
        main_layout.addWidget(scroll)

    def open_new_product(self):
        if hasattr(self.main_window, 'open_new_product_dialog'):
            self.main_window.open_new_product_dialog()

    def on_purchase_mode_changed(self, mode):
        if self.current_order_items and mode != self.prev_purchase_mode:
            reply = QMessageBox.question(
                self, "Cambio de Modalidad",
                "Cambiar la modalidad de compra descartará los productos actuales en la orden.\n\n"
                "¿Desea continuar?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply != QMessageBox.StandardButton.Yes:
                self.in_mode.blockSignals(True)
                self.in_mode.setCurrentText(self.prev_purchase_mode)
                self.in_mode.blockSignals(False)
                return
            self.current_order_items.clear()
            self.refresh_order_table()
            
        self.prev_purchase_mode = mode
        if mode == "Combo (Paquete)":
            self.combo_card.show()
            # Sin candado que bloquee la captura (Módulo A)
            self.combo_locked = True
            self.in_combo_name.setEnabled(True)
            self.in_combo_total.setEnabled(True)
            self.in_combo_method.setCurrentText("Manual ($)")
            self.in_combo_method.setEnabled(False)
            self.products_card.setEnabled(True)
            self.in_cost.setEnabled(True)
            self.update_combo_balance_display()
            self.update_live_budget_preview()
        else:
            self.combo_card.hide()
            self.combo_locked = False
            self.products_card.setEnabled(True)
            self.in_cost.setEnabled(True)
            self.in_cost.setToolTip("")
            self.update_live_budget_preview()

    def lock_combo_and_start(self):
        """Mantenido por compatibilidad; en el nuevo flujo Manual ($) sin candado los campos permanecen accesibles."""
        self.combo_locked = True
        self.products_card.setEnabled(True)
        self.update_combo_inputs_for_method()
        self.recalculate_combo_costs()
        self.refresh_order_table()
        self.update_combo_balance_display()
        self.in_product.setFocus()

    def unlock_combo_for_editing(self):
        """Mantenido por compatibilidad; sin candado de métodos."""
        self.combo_locked = True
        self.in_combo_name.setEnabled(True)
        self.in_combo_total.setEnabled(True)
        self.products_card.setEnabled(True)
        self.update_combo_balance_display()

    def cancel_combo(self):
        if self.current_order_items or self.in_combo_name.text().strip() or self.in_combo_total.value() > 0:
            reply = QMessageBox.question(
                self, "Limpiar Paquete",
                "¿Está seguro de limpiar los datos y productos actuales del paquete?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
                
        self.current_order_items.clear()
        self.refresh_order_table()
        self.combo_locked = True
        self.in_combo_name.clear()
        self.in_combo_total.setValue(0)
        self.in_combo_method.setCurrentIndex(0)
        self.products_card.setEnabled(True)
        self.update_combo_balance_display()
        self.update_live_budget_preview()

    def update_combo_inputs_for_method(self):
        # Siempre Manual ($): el usuario asigna manualmente el costo de adquisición sin alterar el inventario
        self.in_cost.setEnabled(True)
        self.in_cost.setToolTip("Ingrese manualmente el costo unitario asignado dentro del paquete.")

    def update_combo_balance_display(self):
        total_investment = self.in_combo_total.value()
        total_assigned = sum(it['quantity'] * it['unit_cost'] for it in self.current_order_items)
        total_qty = sum(it['quantity'] for it in self.current_order_items)
        num_products = len(self.current_order_items)
        # Lógica de descuento sobre Presupuesto Inicial: Saldo Disponible = Presupuesto Inicial - Importe Acumulado
        saldo_disponible = total_investment - total_assigned
        pct_used = (total_assigned / total_investment * 100.0) if total_investment > 0 else 0.0

        self.lbl_combo_bal_total.setText(f"💰 Presupuesto Inicial: ${total_investment:,.2f}")
        self.lbl_combo_bal_assigned.setText(f"📉 Importe Acumulado: ${total_assigned:,.2f}")
        self.lbl_combo_bal_diff.setText(f"💵 Saldo Disponible: ${saldo_disponible:,.2f}")
        self.lbl_combo_pct_used.setText(f"📊 Utilizado: {pct_used:,.1f}%")
        self.lbl_combo_items_count.setText(f"📦 Productos Seleccionados: {num_products} ({total_qty} pzas)")

        bar_val = min(100, max(0, int(round(pct_used))))
        self.combo_progress_bar.setValue(bar_val)

        if total_investment <= 0:
            self.lbl_combo_status_msg.setText("⚠️ Ingrese el Presupuesto Inicial ($) para comenzar a descontar importes.")
            self.lbl_combo_status_msg.setStyleSheet("font-weight: bold; color: #F59E0B; font-size: 9.5pt;")
            self.lbl_combo_bal_diff.setStyleSheet("font-weight: bold; color: #94A3B8; font-size: 11pt;")
        elif not self.current_order_items:
            self.lbl_combo_status_msg.setText(f"ℹ️ Presupuesto listo (${total_investment:,.2f}). Agregue productos para ir descontando el saldo.")
            self.lbl_combo_status_msg.setStyleSheet("font-weight: bold; color: #38BDF8; font-size: 9.5pt;")
            self.lbl_combo_bal_diff.setStyleSheet("font-weight: bold; color: #10B981; font-size: 11pt;")
        elif abs(saldo_disponible) <= 0.01:
            self.lbl_combo_status_msg.setText("✅ Presupuesto 100% asignado ($0.00 saldo restante). Listo para registrar.")
            self.lbl_combo_status_msg.setStyleSheet("font-weight: bold; color: #10B981; font-size: 9.5pt;")
            self.lbl_combo_bal_diff.setStyleSheet("font-weight: bold; color: #10B981; font-size: 11pt;")
        elif saldo_disponible > 0.01:
            self.lbl_combo_status_msg.setText(f"📉 Descontando presupuesto: Quedan ${saldo_disponible:,.2f} disponibles por asignar.")
            self.lbl_combo_status_msg.setStyleSheet("font-weight: bold; color: #F59E0B; font-size: 9.5pt;")
            self.lbl_combo_bal_diff.setStyleSheet("font-weight: bold; color: #F59E0B; font-size: 11pt;")
        else:
            self.lbl_combo_status_msg.setText(f"❌ Presupuesto Excedido por ${abs(saldo_disponible):,.2f}. Ajuste importes o presupuesto.")
            self.lbl_combo_status_msg.setStyleSheet("font-weight: bold; color: #EF4444; font-size: 9.5pt;")
            self.lbl_combo_bal_diff.setStyleSheet("font-weight: bold; color: #EF4444; font-size: 11pt;")

    def update_live_budget_preview(self):
        qty = self.in_qty.value()
        cost = self.in_cost.value()
        line_importe = qty * cost
        if self.in_mode.currentText() == "Combo (Paquete)":
            presupuesto = self.in_combo_total.value()
            acumulado = sum(it['quantity'] * it['unit_cost'] for it in self.current_order_items)
            saldo_actual = presupuesto - acumulado
            nuevo_saldo = saldo_actual - line_importe
            if nuevo_saldo < -0.01 and presupuesto > 0:
                self.lbl_live_budget_preview.setText(
                    f"⚠️ Importe a descontar: ${line_importe:,.2f}  |  Saldo actual: ${saldo_actual:,.2f}  ➔  "
                    f"Nuevo saldo: -${abs(nuevo_saldo):,.2f} (¡EXCEDE EL PRESUPUESTO!)"
                )
                self.lbl_live_budget_preview.setStyleSheet("color: #EF4444; font-weight: bold; font-size: 9.5pt;")
            else:
                self.lbl_live_budget_preview.setText(
                    f"💡 Importe a descontar: ${line_importe:,.2f}  |  Saldo disponible actual: ${saldo_actual:,.2f}  ➔  "
                    f"Saldo tras agregar: ${nuevo_saldo:,.2f}"
                )
                self.lbl_live_budget_preview.setStyleSheet("color: #38BDF8; font-weight: bold; font-size: 9.5pt;")
        else:
            self.lbl_live_budget_preview.setText(
                f"💡 Subtotal del artículo actual: ${line_importe:,.2f}  |  "
                f"🔒 Costo Máx. Inventario (Referencia): ${self.current_product_max_cost:,.2f}"
            )
            self.lbl_live_budget_preview.setStyleSheet("color: #94A3B8; font-weight: bold; font-size: 9.5pt;")

    def on_combo_method_changed(self, method):
        if self.in_mode.currentText() != "Combo (Paquete)": return
        self.update_combo_inputs_for_method()
        self.recalculate_combo_costs()
        self.refresh_order_table()
        
    def on_combo_total_changed(self):
        if self.in_mode.currentText() == "Combo (Paquete)":
            self.recalculate_combo_costs()
            self.refresh_order_table()
            self.update_live_budget_preview()

    def on_purchase_type_changed(self, text):
        is_online = (text == "En Línea")
        self.in_tracking.setEnabled(is_online)
        self.in_delivery_date.setEnabled(is_online)

    def calculate_suggested_price(self):
        cost = self.in_cost.value()
        tax = self.in_item_tax.value() / 100.0
        margin = self.in_item_margin.value() / 100.0
        
        cost_with_tax = cost * (1.0 + tax)
        suggested = round(cost_with_tax * (1.0 + margin), 2)
        self.lbl_sug_price.setText(f"$ {suggested:,.2f}")
        self.in_selling_price.setValue(suggested)
        self.update_live_budget_preview()

    def apply_suggested_price(self):
        cost = self.in_cost.value()
        tax = self.in_item_tax.value() / 100.0
        margin = self.in_item_margin.value() / 100.0
        cost_with_tax = cost * (1.0 + tax)
        suggested = round(cost_with_tax * (1.0 + margin), 2)
        self.in_selling_price.setValue(suggested)
        self.lbl_sug_price.setText(f"$ {suggested:,.2f}")

    def on_product_text_edited(self, text):
        if not text or len(text) < 2:
            self.product_completer_model.setStringList([])
            return
            
        results = self.db.search_products(text, limit=15)
        suggestions = []
        for sku, name, _, _, _, marca, modelo in results:
            clean_sku = sku if sku else ""
            extra = []
            if marca: extra.append(marca)
            if modelo: extra.append(modelo)
            extra_str = f" | {' '.join(extra)}" if extra else ""
            suggestions.append(f"{clean_sku} | {name}{extra_str}")
            
        self.product_completer_model.setStringList(suggestions)
        self.product_completer.complete()

    def _get_product_highest_historical_cost(self, p_id):
        """Obtiene el costo histórico más alto de compra e inventario del producto (Regla de Control Financiero)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT p.cost_price, p.tax_percentage, p.selling_price,
                           IFNULL((
                               SELECT MAX(c) FROM (
                                   SELECT (total_cost * 1.0 / quantity) as c FROM purchases WHERE product_id = p.id AND quantity > 0
                                   UNION 
                                   SELECT actual_unit_cost as c FROM purchase_order_details WHERE product_id = p.id
                                   UNION
                                   SELECT actual_unit_cost as c FROM inventory_batches WHERE product_id = p.id
                                   UNION
                                   SELECT cost_price as c FROM products WHERE id = p.id
                               )
                           ), p.cost_price) as max_hist_cost
                    FROM products p WHERE p.id = ?
                """, (p_id,))
                row = cursor.fetchone()
                if row:
                    cost_p, tax_p, sell_p, max_c = row
                    highest = max(float(cost_p or 0.0), float(max_c or 0.0))
                    return highest, float(tax_p or 0.0), float(sell_p or 0.0)
        except Exception as e:
            print(f"Error consultando costo histórico máximo: {e}")
        return 0.0, 0.0, 0.0

    def on_product_selected(self, text):
        if " | " not in text: return
        parts = text.split(" | ")
        sku = parts[0].strip()
        name = parts[1].strip() if len(parts) > 1 else ""
        query = sku if sku else name
        self.in_product.setText(query)
        
        product = self.db.get_product_by_sku_or_name(query)
        if product:
            p_id = product[0]
            highest_cost, tax, price = self._get_product_highest_historical_cost(p_id)
            self.current_product_max_cost = highest_cost
            self.lbl_max_ref_cost.setText(f"🔒 Costo Máx. Inventario (Protegido): $ {highest_cost:,.2f}")
            
            self._syncing_price = True
            try:
                self.in_cost.setValue(highest_cost)
                self.in_item_tax.setValue(tax)
                self.in_selling_price.setValue(price)
                
                cost_with_tax = highest_cost * (1.0 + (tax / 100.0))
                if cost_with_tax > 0 and price > 0:
                    current_margin = ((price / cost_with_tax) - 1.0) * 100.0
                    self.in_item_margin.setValue(max(0.0, round(current_margin, 2)))
                else:
                    self.in_item_margin.setValue(30.0)
                    
                margin_val = self.in_item_margin.value() / 100.0
                suggested = round(cost_with_tax * (1.0 + margin_val), 2)
                self.lbl_sug_price.setText(f"$ {suggested:,.2f}")
            finally:
                self._syncing_price = False
                
            self.in_qty.setValue(1)
            self.update_live_budget_preview()

    def add_item_to_order(self):
        raw_query = self.in_product.text().strip()
        if not raw_query: return
        
        query = raw_query.split(" | ")[0].strip() if " | " in raw_query else raw_query
        if not query and " | " in raw_query:
            parts = raw_query.split(" | ")
            query = parts[1].strip() if len(parts) > 1 else raw_query
            
        product = self.db.get_product_by_sku_or_name(query)
        if not product:
            QMessageBox.warning(self, "Error", "Producto no encontrado.")
            return
            
        p_id, p_name, _, _, _ = product
        qty = int(self.in_qty.value())
        if qty <= 0:
            QMessageBox.warning(self, "Error", "La cantidad debe ser mayor a 0.")
            return
            
        is_combo = self.in_mode.currentText() == "Combo (Paquete)"
        cost = self.in_cost.value()
        if is_combo and cost <= 0:
            QMessageBox.warning(self, "Costo Requerido", "En el armado de paquetes debe ingresar un costo unitario manual mayor a $0.00.")
            self.in_cost.setFocus()
            return

        highest_cost, _, _ = self._get_product_highest_historical_cost(p_id)

        # Validación de Presupuesto Descontable (Módulo B): No permitir exceder el presupuesto sin advertencia clara
        if is_combo:
            presupuesto = self.in_combo_total.value()
            acumulado_actual = sum(it['quantity'] * it['unit_cost'] for it in self.current_order_items)
            importe_nuevo = qty * cost
            saldo_previo = presupuesto - acumulado_actual
            nuevo_saldo = saldo_previo - importe_nuevo
            if presupuesto > 0 and nuevo_saldo < -0.01:
                reply = QMessageBox.warning(
                    self, "⚠️ Advertencia: Presupuesto Excedido",
                    f"El importe de este producto (${importe_nuevo:,.2f}) supera el Saldo Disponible (${saldo_previo:,.2f}) "
                    f"del Presupuesto Inicial (${presupuesto:,.2f}).\n\n"
                    f"Excedente: ${abs(nuevo_saldo):,.2f}.\n\n"
                    f"¿Desea agregar el producto de todas formas para ajustar el presupuesto o los importes más adelante?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return

        tax = self.in_item_tax.value()
        selling_price = self.in_selling_price.value()

        # Validación para evitar duplicaciones involuntarias (Módulo B)
        existing_idx = next((idx for idx, it in enumerate(self.current_order_items) if it['product_id'] == p_id), None)
        if existing_idx is not None:
            existing_item = self.current_order_items[existing_idx]
            dup_reply = QMessageBox.question(
                self, "Producto Ya Seleccionado",
                f"El producto '{p_name}' ya se encuentra en la lista (Cantidad actual: {existing_item['quantity']}).\n\n"
                f"¿Desea sumar las {qty} unidades adicionales al registro existente para evitar duplicar filas?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes
            )
            if dup_reply == QMessageBox.StandardButton.Yes:
                existing_item['quantity'] += qty
                existing_item['unit_cost'] = cost
                existing_item['tax_percentage'] = tax
                existing_item['selling_price'] = selling_price
                existing_item['max_ref_cost'] = highest_cost
                existing_item['combo_pct'] = existing_item['quantity'] * existing_item['unit_cost']
                self.recalculate_combo_costs()
                self.refresh_order_table()
                self._clear_product_entry_fields()
                return
            else:
                return
        
        item = {
            'product_id': p_id,
            'name': p_name,
            'quantity': qty,
            'unit_cost': cost,
            'max_ref_cost': highest_cost,
            'tax_percentage': tax,
            'selling_price': selling_price,
            'combo_pct': cost * qty
        }
        self.current_order_items.append(item)
        self.recalculate_combo_costs()
        self.refresh_order_table()
        self._clear_product_entry_fields()

    def _clear_product_entry_fields(self):
        self._syncing_price = True
        try:
            self.in_product.clear()
            self.in_qty.setValue(1)
            self.in_cost.setValue(0)
            self.in_item_tax.setValue(0)
            self.in_item_margin.setValue(30.0)
            self.in_selling_price.setValue(0)
            self.lbl_sug_price.setText("$ 0.00")
            self.current_product_max_cost = 0.0
            self.lbl_max_ref_cost.setText("🔒 Costo Máx. Inventario (Protegido): $ 0.00")
        finally:
            self._syncing_price = False
        self.update_live_budget_preview()
        self.in_product.setFocus()
        
    def recalculate_combo_costs(self):
        # Exclusivamente cálculo manual (Módulo A): nunca sobreescribir unit_cost con prorrateo equitativo
        for item in self.current_order_items:
            item['combo_pct'] = item['unit_cost'] * item['quantity']
        if self.in_mode.currentText() == "Combo (Paquete)":
            self.update_combo_balance_display()

    def on_order_table_double_clicked(self, row, column):
        if column != 9:
            self.edit_order_item(row)

    def edit_order_item(self, index):
        if not (0 <= index < len(self.current_order_items)):
            return
        item = self.current_order_items[index]
        is_combo = self.in_mode.currentText() == "Combo (Paquete)"
        
        dialog = EditOrderItemDialog(item, is_combo=is_combo, combo_method="Manual ($)", parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            updated = dialog.get_data()
            if is_combo:
                presupuesto = self.in_combo_total.value()
                otros_acumulados = sum(
                    it['quantity'] * it['unit_cost']
                    for i, it in enumerate(self.current_order_items) if i != index
                )
                nuevo_importe = updated['quantity'] * updated['unit_cost']
                nuevo_saldo = presupuesto - (otros_acumulados + nuevo_importe)
                if presupuesto > 0 and nuevo_saldo < -0.01:
                    warn = QMessageBox.warning(
                        self, "⚠️ Advertencia: Presupuesto Excedido",
                        f"El cambio deja un excedente de ${abs(nuevo_saldo):,.2f} sobre el Presupuesto Inicial (${presupuesto:,.2f}).\n\n"
                        f"¿Desea aplicar el cambio de todas formas?",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No
                    )
                    if warn != QMessageBox.StandardButton.Yes:
                        return
            item['quantity'] = updated['quantity']
            item['unit_cost'] = updated['unit_cost']
            item['tax_percentage'] = updated['tax_percentage']
            item['selling_price'] = updated['selling_price']
            item['combo_pct'] = updated['combo_pct']
                
            self.recalculate_combo_costs()
            self.refresh_order_table()

    def remove_order_item(self, index):
        if 0 <= index < len(self.current_order_items):
            del self.current_order_items[index]
            self.recalculate_combo_costs()
            self.refresh_order_table()
            self.update_live_budget_preview()

    def refresh_order_table(self):
        self.order_table.setRowCount(0)
        subtotal = 0.0
        total_qty = 0
        presupuesto = self.in_combo_total.value() if self.in_mode.currentText() == "Combo (Paquete)" else 0.0
        saldo_corrido = presupuesto

        quick_lines = []
        for idx, item in enumerate(self.current_order_items):
            row = self.order_table.rowCount()
            self.order_table.insertRow(row)
            
            st = item['quantity'] * item['unit_cost']
            subtotal += st
            total_qty += item['quantity']
            saldo_corrido -= st
            max_ref = item.get('max_ref_cost', 0.0)
            pct_pres = f"{(st / presupuesto * 100.0):.1f}%" if presupuesto > 0 else "N/A"
            
            col_data = [
                str(item['product_id']),
                item['name'],
                str(item['quantity']),
                f"🔒 $ {max_ref:.2f}",
                f"$ {item['unit_cost']:.2f}",
                f"{item['tax_percentage']:.2f} %",
                f"$ {item['selling_price']:.2f}",
                f"$ {st:.2f}",
                pct_pres
            ]
            for col_idx, text_val in enumerate(col_data):
                t_item = QTableWidgetItem(text_val)
                t_item.setFlags(t_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if col_idx == 3:
                    t_item.setForeground(Qt.GlobalColor.darkYellow)
                    t_item.setToolTip("Costo histórico más alto en inventario (protegido, no se altera al armar paquetes).")
                self.order_table.setItem(row, col_idx, t_item)
            
            if self.in_mode.currentText() == "Combo (Paquete)" and presupuesto > 0:
                quick_lines.append(
                    f"• {item['name']} (x{item['quantity']}) — Importe: ${st:,.2f}  ➔  Saldo tras descuento: ${saldo_corrido:,.2f}"
                )
            else:
                quick_lines.append(
                    f"• {item['name']} (x{item['quantity']}) — Costo U.: ${item['unit_cost']:,.2f} | Subtotal: ${st:,.2f}"
                )

            btn_edit = QPushButton("✏️")
            btn_edit.setToolTip("Editar artículo (Cantidad, Costo, Impuesto, Precio)")
            btn_edit.setStyleSheet("""
                QPushButton {
                    background-color: #0EA5E9;
                    color: white;
                    border-radius: 4px;
                    padding: 4px;
                    font-weight: bold;
                    min-width: 28px;
                    max-width: 32px;
                    min-height: 24px;
                    max-height: 28px;
                }
                QPushButton:hover {
                    background-color: #0284C7;
                }
            """)
            btn_edit.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_edit.clicked.connect(lambda checked, i=idx: self.edit_order_item(i))

            btn_delete = QPushButton("❌")
            btn_delete.setToolTip("Eliminar producto de la orden")
            btn_delete.setStyleSheet("""
                QPushButton {
                    background-color: #EF4444;
                    color: white;
                    border-radius: 4px;
                    padding: 4px;
                    font-weight: bold;
                    min-width: 28px;
                    max-width: 32px;
                    min-height: 24px;
                    max-height: 28px;
                }
                QPushButton:hover {
                    background-color: #DC2626;
                }
            """)
            btn_delete.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_delete.clicked.connect(lambda checked, i=idx: self.remove_order_item(i))
            
            widget = QWidget()
            layout = QHBoxLayout(widget)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(6)
            layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(btn_edit)
            layout.addWidget(btn_delete)
            self.order_table.setCellWidget(row, 9, widget)

        num_items = len(self.current_order_items)
        self.work_tabs.setTabText(1, f"2️⃣ Pantalla 2: Resumen de Artículos Seleccionados ({num_items})")
        self.btn_go_summary.setText(f"📋 Ver Resumen de Artículos Seleccionados ({num_items}) ➔")
        if quick_lines:
            self.quick_summary_label.setText("\n".join(quick_lines[-6:]))
        else:
            self.quick_summary_label.setText("Sin productos seleccionados aún.")

        self.lbl_subtotal.setText(f"$ {subtotal:.2f}")
        auto_item_tax = round(sum(
            it['quantity'] * it['unit_cost'] * (float(it.get('tax_percentage', 0.0) or 0.0) / 100.0)
            for it in self.current_order_items
        ), 2)
        if auto_item_tax > 0 and self.in_tax.value() == 0.0:
            self.in_tax.blockSignals(True)
            self.in_tax.setValue(auto_item_tax)
            self.in_tax.blockSignals(False)
        self.update_order_totals()
        if self.in_mode.currentText() == "Combo (Paquete)":
            self.update_combo_balance_display()

    def update_order_totals(self):
        subtotal = sum(i['quantity'] * i['unit_cost'] for i in self.current_order_items)
        tax = self.in_tax.value()
        shipping = self.in_shipping.value()
        total = subtotal + tax + shipping
        self.lbl_total.setText(f"$ {total:.2f}")
        return subtotal, tax, shipping, total

    def save_order(self):
        if not self.current_order_items:
            QMessageBox.warning(self, "Error", "Agregue productos a la compra.")
            return
            
        is_combo = self.in_mode.currentText() == "Combo (Paquete)"
        if is_combo:
            if not self.in_combo_name.text().strip():
                QMessageBox.warning(self, "Nombre Requerido", "Por favor ingrese un nombre para identificar el paquete/combo.")
                self.in_combo_name.setFocus()
                return
            total_assigned = sum(item['quantity'] * item['unit_cost'] for item in self.current_order_items)
            total_investment = self.in_combo_total.value()
            diff = total_investment - total_assigned
            if total_investment <= 0:
                QMessageBox.warning(self, "Presupuesto Requerido", "El Presupuesto Inicial del paquete debe ser mayor a $0.00.")
                self.in_combo_total.setFocus()
                return
            if abs(diff) > 0.01:
                if diff > 0:
                    QMessageBox.warning(
                        self, "Saldo Disponible sin Asignar", 
                        f"El Importe Acumulado (${total_assigned:,.2f}) aún deja un Saldo Disponible de ${diff:,.2f} "
                        f"respecto al Presupuesto Inicial (${total_investment:,.2f}).\n\n"
                        f"Por favor asigne el saldo restante o ajuste el Presupuesto Inicial antes de confirmar."
                    )
                else:
                    QMessageBox.warning(
                        self, "Presupuesto Excedido", 
                        f"El Importe Acumulado (${total_assigned:,.2f}) excede el Presupuesto Inicial (${total_investment:,.2f}) "
                        f"por ${abs(diff):,.2f}.\n\n"
                        f"Por favor ajuste los importes en la Pantalla de Resumen antes de registrar."
                    )
                return
                
        supp_id = self.in_supplier.currentData()
        p_type = self.in_type.currentText()
        track = self.in_tracking.text() if p_type == "En Línea" else ""
        del_date = self.in_delivery_date.date().toString("yyyy-MM-dd") if p_type == "En Línea" else None
        pay_method = self.in_payment_method.currentText()
        
        subtotal, tax, shipping, total = self.update_order_totals()
        
        order_num = f"PO-{datetime.now().strftime('%Y%m%d%H%M%S')}"
        
        # Estado inicial SIEMPRE como "Pendiente de recibir" para que el trigger de inventario actúe si es Física
        initial_status = "Pendiente de recibir"
        
        combo_name = self.in_combo_name.text().strip() if is_combo else None
        combo_ref = str(uuid.uuid4()) if is_combo else None
        
        # Preparar los items con combo_ref y combo_name si aplica
        items_to_save = []
        for it in self.current_order_items:
            it_copy = dict(it)
            if is_combo:
                it_copy['combo_ref'] = combo_ref
                it_copy['combo_name'] = combo_name
            items_to_save.append(it_copy)
        
        # 1. Crear Orden
        payment_method = self.in_payment_method.currentText()
        card_id = None
        if payment_method in ["A crédito", "Tarjeta"]:
            card_id = self.in_card.currentData()
            
        order_id = self.db.create_purchase_order(
            order_number=order_num, supplier_id=supp_id, purchase_type=p_type,
            tracking_number=track, status=initial_status,
            subtotal=subtotal, tax=tax, shipping=shipping, total=total,
            estimated_delivery_date=del_date, payment_method=payment_method, card_id=card_id,
            origin_state=self.in_state.currentText()
        )
        
        if not order_id:
            QMessageBox.critical(self, "Error", "No se pudo crear la compra.")
            return
            
        try:
            # 2. Agregar Detalles
            self.db.add_purchase_order_details(order_id, items_to_save, tax, shipping)
            
            # 2.5. Actualizar Precios de Venta en el Catálogo.
            # REGLA MÓDULO A: NUNCA alterar products.cost_price al armar un paquete (is_combo=True).
            # En compras Individuales, conservar el costo de compra más alto (MAX(cost_price, unit_cost)).
            for item in self.current_order_items:
                try:
                    with self.db.get_connection() as conn:
                        cursor = conn.cursor()
                        if is_combo:
                            cursor.execute(
                                "UPDATE products SET selling_price = ?, tax_percentage = ? WHERE id = ?",
                                (item['selling_price'], item['tax_percentage'], item['product_id'])
                            )
                        else:
                            cursor.execute(
                                """UPDATE products 
                                   SET selling_price = ?, 
                                       tax_percentage = ?,
                                       cost_price = CASE 
                                           WHEN IFNULL(cost_price, 0) < ? THEN ? 
                                           ELSE cost_price 
                                       END
                                   WHERE id = ?""",
                                (item['selling_price'], item['tax_percentage'], item['unit_cost'], item['unit_cost'], item['product_id'])
                            )
                        conn.commit()
                except Exception as e:
                    print(f"Error silencioso al actualizar precio de {item['product_id']}: {e}")
            
            # 3. Si es Física, afectar inventario y finanzas inmediatamente
            if p_type == "Física":
                received_items = []
                details = self.db.get_purchase_order_details(order_id)
                for d in details:
                    received_items.append({
                        'detail_id': d[0],
                        'received_qty': d[4], 
                        'product_id': d[1],
                        'actual_unit_cost': d[7],
                        'condition': 'Buenas Condiciones'
                    })
                success = self.db.update_purchase_order_status(order_id, "Recibida", received_items, payment_method=pay_method, is_paid=(pay_method=="Efectivo"))
                if not success:
                    raise Exception("Fallo interno al actualizar estado físico de la orden (inventario/finanzas).")
                    
                QMessageBox.information(self, "Éxito", f"Compra Física Registrada. Inventario y finanzas actualizados.")
            else:
                QMessageBox.information(self, "Éxito", f"Compra En Línea Registrada como Pendiente. Número de Orden: {order_num}")
                
            self.current_order_items.clear()
            self.refresh_order_table()
            self.load_history()
            self.load_receive_orders()
            self.clear_form()
            if self.main_window:
                self.main_window.load_inventory_data()
                self.main_window.update_dashboard_data()
                if hasattr(self.main_window, 'finances_tab'):
                    self.main_window.finances_tab.load_data()
            
        except Exception as e:
            print(f"Error general en save_order. Haciendo rollback de orden {order_id}: {e}")
            self.db.delete_purchase_order(order_id)
            QMessageBox.critical(self, "Error Crítico", f"Ha ocurrido un error al procesar la compra. La operación ha sido cancelada y los cambios revertidos.\nDetalle: {e}")

    def clear_form(self):
        if self.in_supplier.count() > 0:
            self.in_supplier.setCurrentIndex(0)
        self.in_type.setCurrentIndex(0)
        self.in_mode.setCurrentIndex(0)
        self.prev_purchase_mode = "Individual"
        self.in_state.setCurrentText("TX")
        self.in_tracking.clear()
        self.in_delivery_date.setDate(QDate.currentDate().addDays(3))
        self.in_payment_method.setCurrentIndex(0)
        if hasattr(self, 'in_card') and self.in_card.count() > 0:
            self.in_card.setCurrentIndex(0)
        
        self.combo_locked = False
        self.in_combo_name.clear()
        self.in_combo_total.setValue(0)
        self.in_combo_method.setCurrentIndex(0)
        self.in_combo_name.setEnabled(True)
        self.in_combo_total.setEnabled(True)
        self.in_combo_method.setEnabled(False)
        self.in_mode.setEnabled(True)
        self.in_supplier.setEnabled(True)
        self.in_type.setEnabled(True)
        self.btn_lock_combo.hide()
        self.btn_unlock_combo.hide()
        self.combo_card.hide()
        
        self._clear_product_entry_fields()
        self.products_card.setEnabled(True)
        self.work_tabs.setCurrentIndex(0)
        
        self.in_tax.setValue(0)
        self.in_shipping.setValue(0)
        
        self.current_order_items = []
        self.order_table.setRowCount(0)
        self.lbl_subtotal.setText("$ 0.00")
        self.lbl_total.setText("$ 0.00")

    # --- TAB 2: ÓRDENES (HISTORIAL) ---
    def setup_history_tab(self):
        layout = QVBoxLayout(self.tab_history)
        
        self.hist_table = QTableWidget(0, 9)
        self.hist_table.setHorizontalHeaderLabels(["ID Orden", "Fecha", "Tipo", "Proveedor", "Total", "Tracking", "Estado", "Origen", "Acciones"])
        self.hist_table.setAlternatingRowColors(True)
        self.hist_table.verticalHeader().setDefaultSectionSize(40)
        self.hist_table.verticalHeader().setVisible(False)
        self.hist_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        header = self.hist_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(8, QHeaderView.ResizeMode.Fixed)
        self.hist_table.setColumnWidth(8, 220)
        layout.addWidget(self.hist_table)

    def load_history(self):
        self.hist_table.setRowCount(0)
        orders = self.db.get_purchase_orders(limit=100)
        
        for po_id, num, date, sup, ptype, status, total, track, origin in orders:
            row = self.hist_table.rowCount()
            self.hist_table.insertRow(row)
            
            self.hist_table.setItem(row, 0, QTableWidgetItem(num))
            self.hist_table.setItem(row, 1, QTableWidgetItem(date[:10]))
            self.hist_table.setItem(row, 2, QTableWidgetItem(ptype))
            self.hist_table.setItem(row, 3, QTableWidgetItem(sup))
            self.hist_table.setItem(row, 4, QTableWidgetItem(f"$ {total:.2f}"))
            self.hist_table.setItem(row, 5, QTableWidgetItem(track if track else "N/A"))
            
            item_status = QTableWidgetItem(status)
            if status == "Recibida":
                item_status.setForeground(Qt.GlobalColor.green)
            elif status == "Parcialmente recibido":
                item_status.setForeground(Qt.GlobalColor.cyan)
            elif "Pendiente" in status:
                item_status.setForeground(Qt.GlobalColor.yellow)
            elif "Rechazad" in status or "Cancelad" in status:
                item_status.setForeground(Qt.GlobalColor.red)
                
            self.hist_table.setItem(row, 6, item_status)
            self.hist_table.setItem(row, 7, QTableWidgetItem(origin if origin else "N/A"))
            
            actions_widget = QWidget()
            actions_layout = QHBoxLayout(actions_widget)
            actions_layout.setContentsMargins(4, 2, 4, 2)
            actions_layout.setSpacing(6)
            
            btn_details = ui.TableActionButton("👁️ Detalles")
            btn_details.setStyleSheet("background-color: #0284C7; color: white; padding: 4px 8px; border-radius: 4px; font-weight: bold;")
            btn_details.clicked.connect(lambda checked, pid=po_id, pnum=num: self.view_order_details(pid, pnum))
            actions_layout.addWidget(btn_details)
            
            btn_return = ui.TableActionButton("↩️ Devolver")
            can_return = status in ("Recibida", "Parcialmente recibido")
            btn_return.setEnabled(can_return)
            if can_return:
                btn_return.setStyleSheet("background-color: #EF4444; color: white; padding: 4px 8px; border-radius: 4px; font-weight: bold;")
                btn_return.setToolTip("Devolver productos de esta compra al proveedor (descuenta inventario y ajusta finanzas)")
            else:
                btn_return.setStyleSheet("background-color: #334155; color: #64748B; padding: 4px 8px; border-radius: 4px;")
                btn_return.setToolTip("Solo se pueden devolver compras con productos recibidos")
            btn_return.clicked.connect(lambda checked, pid=po_id, pnum=num: self.open_return_dialog(pid, pnum))
            actions_layout.addWidget(btn_return)
            
            self.hist_table.setCellWidget(row, 8, actions_widget)

    def view_order_details(self, order_id, order_num):
        dialog = PurchaseOrderDetailDialog(self.db, order_id, order_num, self)
        dialog.exec()
        self.load_history()
        self.load_receive_orders()

    def open_return_dialog(self, order_id, order_num=None):
        dialog = ReturnOrderDialog(self.db, order_id, order_num=order_num, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._refresh_all_after_order_change()

    def _refresh_all_after_order_change(self):
        self.load_history()
        self.load_receive_orders()
        if hasattr(self, 'main_window') and self.main_window:
            if hasattr(self.main_window, 'load_inventory_data'):
                self.main_window.load_inventory_data()
            if hasattr(self.main_window, 'update_dashboard_data'):
                self.main_window.update_dashboard_data()
            if hasattr(self.main_window, 'update_caja_view'):
                self.main_window.update_caja_view()
            if hasattr(self.main_window, 'update_global_caja_status'):
                self.main_window.update_global_caja_status()
            if hasattr(self.main_window, 'finances_tab') and self.main_window.finances_tab:
                self.main_window.finances_tab.load_data()

    # --- TAB 3: RECIBIR ORDEN ---
    def setup_receive_tab(self):
        layout = QVBoxLayout(self.tab_receive)
        
        lbl = ui.QLabel("Seleccione una orden pendiente o con recepción parcial para registrar mercancía recibida o rechazada por producto:")
        layout.addWidget(lbl)
        
        self.receive_table = QTableWidget(0, 7)
        self.receive_table.setHorizontalHeaderLabels(["ID Orden", "Fecha", "Proveedor", "Tracking", "Estado Actual", "Total", "Acciones"])
        self.receive_table.setAlternatingRowColors(True)
        self.receive_table.verticalHeader().setDefaultSectionSize(40)
        self.receive_table.verticalHeader().setVisible(False)
        self.receive_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        
        header = self.receive_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        
        self.receive_table.setColumnWidth(0, 110)
        self.receive_table.setColumnWidth(1, 100)
        self.receive_table.setColumnWidth(3, 120)
        self.receive_table.setColumnWidth(4, 150)
        self.receive_table.setColumnWidth(5, 100)
        self.receive_table.setColumnWidth(6, 270)
        
        layout.addWidget(self.receive_table)

    def load_receive_orders(self):
        self.receive_table.setRowCount(0)
        orders = self.db.get_purchase_orders(status="Pendiente de recibir", limit=100)
        
        for po_id, num, date, sup, ptype, status, total, track, origin in orders:
            row = self.receive_table.rowCount()
            self.receive_table.insertRow(row)
            
            item_num = QTableWidgetItem(num)
            item_num.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.receive_table.setItem(row, 0, item_num)
            
            item_date = QTableWidgetItem(date[:10])
            item_date.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.receive_table.setItem(row, 1, item_date)
            
            item_sup = QTableWidgetItem(sup)
            item_sup.setToolTip(sup)
            self.receive_table.setItem(row, 2, item_sup)
            
            item_track = QTableWidgetItem(track if track else "N/A")
            item_track.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.receive_table.setItem(row, 3, item_track)

            item_st = QTableWidgetItem(status)
            item_st.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if status == "Parcialmente recibido":
                item_st.setForeground(Qt.GlobalColor.cyan)
            else:
                item_st.setForeground(Qt.GlobalColor.yellow)
            self.receive_table.setItem(row, 4, item_st)
            
            item_total = QTableWidgetItem(f"$ {total:.2f}")
            item_total.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.receive_table.setItem(row, 5, item_total)
            
            actions_widget = QWidget()
            actions_layout = QHBoxLayout(actions_widget)
            actions_layout.setContentsMargins(4, 2, 4, 2)
            actions_layout.setSpacing(6)
            
            btn_details = ui.TableActionButton("👁️ Detalles")
            btn_details.setStyleSheet("background-color: #0284C7; color: white; padding: 4px 10px; border-radius: 4px; font-weight: bold;")
            btn_details.setToolTip("Ver detalles y productos de la orden")
            btn_details.clicked.connect(lambda checked, pid=po_id, pnum=num: self.view_order_details(pid, pnum))
            
            btn_receive = ui.PrimaryButton("📦 Recibir / Parcial")
            btn_receive.setStyleSheet("background-color: #F59E0B; color: white; padding: 4px 10px; border-radius: 4px; font-weight: bold;")
            btn_receive.setToolTip("Registrar recepción parcial o total por producto e ingresar a inventario")
            btn_receive.clicked.connect(lambda checked, oid=po_id: self.open_receive_dialog(oid))
            
            actions_layout.addWidget(btn_details)
            actions_layout.addWidget(btn_receive)
            
            self.receive_table.setCellWidget(row, 6, actions_widget)

    def on_tab_changed(self, index):
        if index == 1:
            self.load_history()
        elif index == 2:
            self.load_receive_orders()

    def open_receive_dialog(self, order_id):
        dialog = ReceiveOrderDialog(self.db, order_id, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.load_history()
            self.load_receive_orders()
            if hasattr(self.main_window, 'load_inventory_data'):
                self.main_window.load_inventory_data()
            if hasattr(self.main_window, 'update_dashboard_data'):
                self.main_window.update_dashboard_data()

class EditOrderItemDialog(QDialog):
    def __init__(self, item, is_combo=False, combo_method="Manual ($)", parent=None):
        super().__init__(parent)
        self.item = item
        self.is_combo = is_combo
        self.combo_method = "Manual ($)"
        self._syncing = False
        self.setWindowTitle("Editar Artículo de la Orden")
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setMinimumWidth(480)
        self.setup_ui()
        
    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(15)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # Header Info Card
        header_card = ui.Card()
        header_layout = QVBoxLayout(header_card)
        header_layout.setContentsMargins(15, 12, 15, 12)
        
        title_lbl = QLabel(f"✏️ Editar: {self.item.get('name', 'Producto')}")
        title_lbl.setStyleSheet("font-size: 13pt; font-weight: bold; color: #0EA5E9;")
        title_lbl.setWordWrap(True)
        header_layout.addWidget(title_lbl)
        
        max_ref = float(self.item.get('max_ref_cost', 0.0))
        id_lbl = QLabel(
            f"ID Producto: {self.item.get('product_id', 'N/A')}   |   "
            f"🔒 Costo Máx. Compra (Ref. Inventario): $ {max_ref:,.2f}"
        )
        id_lbl.setStyleSheet("color: #F59E0B; font-size: 9.5pt; font-weight: bold;")
        header_layout.addWidget(id_lbl)
        
        layout.addWidget(header_card)
        
        # Form Card
        form_card = ui.Card()
        form_layout = QGridLayout(form_card)
        form_layout.setSpacing(12)
        form_layout.setContentsMargins(15, 15, 15, 15)
        
        # 1. Cantidad
        lbl_qty = QLabel("Cantidad:")
        lbl_qty.setStyleSheet("font-weight: bold;")
        self.in_qty = QDoubleSpinBox()
        self.in_qty.setDecimals(0)
        self.in_qty.setRange(1, 99999)
        self.in_qty.valueChanged.connect(self.on_qty_changed)
        
        form_layout.addWidget(lbl_qty, 0, 0)
        form_layout.addWidget(self.in_qty, 0, 1)
        
        # 2. Costo Unitario (Siempre editable manualmente en Compra Individual y Paquetes Manual ($))
        lbl_cost = QLabel("Costo Adquisición U. ($):")
        lbl_cost.setStyleSheet("font-weight: bold;")
        self.in_cost = QDoubleSpinBox()
        self.in_cost.setDecimals(2)
        self.in_cost.setRange(0, 999999)
        self.in_cost.setPrefix("$ ")
        self.in_cost.setEnabled(True)
        self.in_cost.setToolTip("Modifique manualmente el costo unitario asignado para este artículo.")
        self.in_cost.valueChanged.connect(self.on_margin_or_cost_changed)
        
        form_layout.addWidget(lbl_cost, 1, 0)
        form_layout.addWidget(self.in_cost, 1, 1)
        
        # 3. Impuesto %
        lbl_tax = QLabel("Impuesto (%):")
        lbl_tax.setStyleSheet("font-weight: bold;")
        self.in_tax = QDoubleSpinBox()
        self.in_tax.setDecimals(2)
        self.in_tax.setRange(0, 100)
        self.in_tax.setSuffix(" %")
        self.in_tax.valueChanged.connect(self.on_margin_or_cost_changed)
        
        form_layout.addWidget(lbl_tax, 2, 0)
        form_layout.addWidget(self.in_tax, 2, 1)
        
        # 4. Margen / Ganancia deseada
        lbl_margin = QLabel("Ganancia / Margen:")
        lbl_margin.setStyleSheet("font-weight: bold;")
        self.in_margin = QDoubleSpinBox()
        self.in_margin.setDecimals(2)
        self.in_margin.setRange(0, 1000)
        self.in_margin.setSuffix(" %")
        self.in_margin.valueChanged.connect(self.on_margin_or_cost_changed)
        
        form_layout.addWidget(lbl_margin, 3, 0)
        form_layout.addWidget(self.in_margin, 3, 1)
        
        # 5. Precio Sugerido con botón Aplicar
        lbl_sug_title = QLabel("Precio Sugerido:")
        lbl_sug_title.setStyleSheet("color: #94A3B8;")
        sug_box = QHBoxLayout()
        self.lbl_sug_price = QLabel("$ 0.00")
        self.lbl_sug_price.setStyleSheet("color: #38BDF8; font-weight: bold; font-size: 11pt;")
        btn_apply_sug = QPushButton("Aplicar")
        btn_apply_sug.setToolTip("Copiar precio sugerido a precio de venta")
        btn_apply_sug.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_apply_sug.setStyleSheet("""
            QPushButton {
                background-color: #334155;
                color: #38BDF8;
                border: 1px solid #0EA5E9;
                padding: 4px 10px;
                border-radius: 4px;
                font-size: 9pt;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #0EA5E9;
                color: white;
            }
        """)
        btn_apply_sug.clicked.connect(self.apply_suggested_price)
        sug_box.addWidget(self.lbl_sug_price)
        sug_box.addWidget(btn_apply_sug)
        sug_box.addStretch()
        
        form_layout.addWidget(lbl_sug_title, 4, 0)
        form_layout.addLayout(sug_box, 4, 1)
        
        # 6. Precio de Venta
        lbl_sp = QLabel("Precio de Venta ($):")
        lbl_sp.setStyleSheet("font-weight: bold;")
        self.in_selling_price = QDoubleSpinBox()
        self.in_selling_price.setDecimals(2)
        self.in_selling_price.setRange(0, 999999)
        self.in_selling_price.setPrefix("$ ")
        
        form_layout.addWidget(lbl_sp, 5, 0)
        form_layout.addWidget(self.in_selling_price, 5, 1)
        
        layout.addWidget(form_card)
        
        # Resumen Subtotal Card
        subtotal_card = ui.Card()
        subtotal_layout = QHBoxLayout(subtotal_card)
        subtotal_layout.setContentsMargins(15, 10, 15, 10)
        lbl_st_desc = QLabel("Subtotal Compra (Cant × Costo U.):")
        lbl_st_desc.setStyleSheet("font-weight: bold;")
        self.lbl_subtotal_preview = QLabel("$ 0.00")
        self.lbl_subtotal_preview.setStyleSheet("font-size: 12pt; font-weight: bold; color: #10B981;")
        subtotal_layout.addWidget(lbl_st_desc)
        subtotal_layout.addStretch()
        subtotal_layout.addWidget(self.lbl_subtotal_preview)
        layout.addWidget(subtotal_card)
        
        if self.is_combo:
            info_combo = QLabel("ℹ️ Modo Paquete Manual ($): Puede modificar directamente el costo unitario asignado para este producto. El costo histórico de inventario permanece protegido.")
            info_combo.setStyleSheet("color: #38BDF8; font-size: 9pt;")
            info_combo.setWordWrap(True)
            layout.addWidget(info_combo)
            
        # Botones de Acción
        btn_box = QHBoxLayout()
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.setObjectName("Secondary")
        btn_cancel.setMinimumHeight(38)
        btn_cancel.clicked.connect(self.reject)
        
        btn_save = ui.PrimaryButton("💾 Guardar Cambios")
        btn_save.setMinimumHeight(38)
        btn_save.clicked.connect(self.validate_and_accept)
        
        btn_box.addWidget(btn_cancel)
        btn_box.addWidget(btn_save)
        layout.addLayout(btn_box)
        
        # Cargar valores iniciales
        self._syncing = True
        try:
            self.in_qty.setValue(float(self.item.get('quantity', 1)))
            init_c = float(self.item.get('unit_cost', 0.0))
            init_t = float(self.item.get('tax_percentage', 0.0))
            init_sp = float(self.item.get('selling_price', 0.0))
            
            self.in_cost.setValue(init_c)
            self.in_tax.setValue(init_t)
            self.in_selling_price.setValue(init_sp)
            
            cost_with_tax = init_c * (1.0 + init_t / 100.0)
            if cost_with_tax > 0 and init_sp > 0:
                init_m = ((init_sp / cost_with_tax) - 1.0) * 100.0
                self.in_margin.setValue(max(0.0, round(init_m, 2)))
            else:
                self.in_margin.setValue(30.0)
                
            sug = round(cost_with_tax * (1.0 + self.in_margin.value() / 100.0), 2)
            self.lbl_sug_price.setText(f"$ {sug:,.2f}")
            self.on_qty_changed()
        finally:
            self._syncing = False
        
    def on_qty_changed(self):
        qty = self.in_qty.value()
        cost = self.in_cost.value()
        st = qty * cost
        self.lbl_subtotal_preview.setText(f"$ {st:,.2f}")

    def on_margin_or_cost_changed(self):
        cost = self.in_cost.value()
        tax = self.in_tax.value() / 100.0
        margin = self.in_margin.value() / 100.0
        cost_with_tax = cost * (1.0 + tax)
        suggested = round(cost_with_tax * (1.0 + margin), 2)
        self.lbl_sug_price.setText(f"$ {suggested:,.2f}")
        self.in_selling_price.setValue(suggested)
        
        qty = self.in_qty.value()
        st = qty * cost
        self.lbl_subtotal_preview.setText(f"$ {st:,.2f}")

    def apply_suggested_price(self):
        cost = self.in_cost.value()
        tax = self.in_tax.value() / 100.0
        margin = self.in_margin.value() / 100.0
        cost_with_tax = cost * (1.0 + tax)
        suggested = round(cost_with_tax * (1.0 + margin), 2)
        self.in_selling_price.setValue(suggested)
        self.lbl_sug_price.setText(f"$ {suggested:,.2f}")
        
    def validate_and_accept(self):
        if self.in_qty.value() <= 0:
            QMessageBox.warning(self, "Validación", "La cantidad debe ser mayor a 0.")
            return
        self.accept()
        
    def get_data(self):
        qty = int(self.in_qty.value())
        cost = self.in_cost.value()
        tax = self.in_tax.value()
        selling = self.in_selling_price.value()
        return {
            'quantity': qty,
            'unit_cost': cost,
            'tax_percentage': tax,
            'selling_price': selling,
            'combo_pct': cost * qty
        }

class ReceiveOrderDialog(QDialog):
    def __init__(self, db, order_id, parent=None):
        super().__init__(parent)
        self.db = db
        self.order_id = order_id
        self.setWindowTitle(f"Recepción Individual y Parcial - Orden #{order_id}")
        self.resize(1080, 640)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.received_data = []
        self.setup_ui()
        
    def setup_ui(self):
        layout = QVBoxLayout(self)
        
        top_layout = QHBoxLayout()
        title = ui.QLabel("📦 Recepción Individual por Producto (Parcial / Total / Rechazo / Reembolso)")
        title.setObjectName("Title")
        top_layout.addWidget(title)
        top_layout.addStretch()
        
        btn_details = ui.TableActionButton("👁️ Ver Detalles e Historial de Orden")
        btn_details.setStyleSheet("background-color: #0284C7; color: white; padding: 5px 12px; border-radius: 4px; font-weight: bold;")
        btn_details.clicked.connect(self.show_order_details)
        top_layout.addWidget(btn_details)
        layout.addLayout(top_layout)
        
        # Selector de modo rápido o por producto
        question_layout = QHBoxLayout()
        question_lbl = QLabel("Modo de operación:")
        question_lbl.setStyleSheet("font-size: 11pt; font-weight: bold;")
        
        self.radio_yes = QRadioButton("Recepción por Producto (Parcial o Completa)")
        self.radio_yes.setStyleSheet("color: #10B981; font-weight: bold; font-size: 11pt;")
        self.radio_no = QRadioButton("Rechazar / Devolver Todo lo Pendiente")
        self.radio_no.setStyleSheet("color: #EF4444; font-weight: bold; font-size: 11pt;")
        self.radio_cancel = QRadioButton("Cancelar Saldo Pendiente")
        self.radio_cancel.setStyleSheet("color: #F59E0B; font-weight: bold; font-size: 11pt;")
        
        self.radio_yes.setChecked(True)
        self.radio_yes.toggled.connect(self.on_condition_changed)
        self.radio_no.toggled.connect(self.on_condition_changed)
        self.radio_cancel.toggled.connect(self.on_condition_changed)
        
        question_layout.addWidget(question_lbl)
        question_layout.addSpacing(12)
        question_layout.addWidget(self.radio_yes)
        question_layout.addWidget(self.radio_no)
        question_layout.addWidget(self.radio_cancel)
        question_layout.addStretch()
        layout.addLayout(question_layout)
        
        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels([
            "Producto", "Solicitada", "Recibida Previa", "Rechazada Previa",
            "Pendiente Actual", "Recibir Ahora", "Rechazar Ahora",
            "Costo Real/U", "Reembolso si no llega", "Estado de Recepción"
        ])
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(9, QHeaderView.ResizeMode.ResizeToContents)
        
        details = self.db.get_purchase_order_details(self.order_id)
        for d in details:
            row = self.table.rowCount()
            self.table.insertRow(row)
            
            detail_id = d[0]
            p_id = d[1]
            p_name = d[2]
            p_sku = d[3]
            ord_qty = int(d[4] or 0)
            prev_rec = int(d[5] or 0)
            act_cost = float(d[7] or 0.0)
            prev_rej = int(d[10] if len(d) > 10 and d[10] is not None else 0)
            item_status = d[11] if len(d) > 11 and d[11] else "Pendiente"
            pending_qty = max(0, ord_qty - prev_rec - prev_rej)
            
            prod_text = f"{p_name} ({p_sku})"
            item_prod = QTableWidgetItem(prod_text)
            item_prod.setToolTip(prod_text)
            self.table.setItem(row, 0, item_prod)
            
            for col_i, val_i in [(1, ord_qty), (2, prev_rec), (3, prev_rej), (4, pending_qty)]:
                it_cell = QTableWidgetItem(str(val_i))
                it_cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col_i == 4:
                    it_cell.setForeground(Qt.GlobalColor.yellow if pending_qty > 0 else Qt.GlobalColor.green)
                self.table.setItem(row, col_i, it_cell)
            
            spin_rec = QDoubleSpinBox()
            spin_rec.setDecimals(0)
            spin_rec.setRange(0, pending_qty)
            spin_rec.setValue(pending_qty)
            spin_rec.setEnabled(pending_qty > 0 and item_status != 'Cancelado')
            self.table.setCellWidget(row, 5, spin_rec)

            spin_rej = QDoubleSpinBox()
            spin_rej.setDecimals(0)
            spin_rej.setRange(0, pending_qty)
            spin_rej.setValue(0)
            spin_rej.setEnabled(pending_qty > 0 and item_status != 'Cancelado')
            self.table.setCellWidget(row, 6, spin_rej)
            
            it_cost = QTableWidgetItem(f"$ {act_cost:.2f}")
            it_cost.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 7, it_cost)

            chk_refund = QCheckBox("Reembolsar")
            chk_refund.setChecked(True)
            chk_refund.setToolTip(
                "Si hay unidades rechazadas/no entregadas, registra el importe en finanzas como 'Pendiente de reembolso' "
                "(o lo descuenta de la deuda si fue a crédito)."
            )
            chk_refund.setEnabled(pending_qty > 0 and item_status != 'Cancelado')
            chk_w = QWidget()
            chk_l = QHBoxLayout(chk_w)
            chk_l.setContentsMargins(4, 0, 4, 0)
            chk_l.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chk_l.addWidget(chk_refund)
            self.table.setCellWidget(row, 8, chk_w)

            lbl_status = QTableWidgetItem(item_status)
            lbl_status.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 9, lbl_status)

            row_dict = {
                'row': row,
                'detail_id': detail_id,
                'product_id': p_id,
                'ordered_qty': ord_qty,
                'prev_rec': prev_rec,
                'prev_rej': prev_rej,
                'pending_qty': pending_qty,
                'actual_unit_cost': act_cost,
                'spin_qty': spin_rec,
                'spin_rej': spin_rej,
                'chk_refund': chk_refund,
                'status_item': lbl_status
            }
            spin_rec.valueChanged.connect(lambda val, rd=row_dict: self._on_row_spin_changed(rd, 'rec'))
            spin_rej.valueChanged.connect(lambda val, rd=row_dict: self._on_row_spin_changed(rd, 'rej'))
            self.received_data.append(row_dict)
            self._update_row_preview_status(row_dict)
            
        layout.addWidget(self.table)

        notes_row = QHBoxLayout()
        notes_row.addWidget(QLabel("Observaciones de esta recepción:"))
        self.in_notes = QLineEdit()
        self.in_notes.setPlaceholderText("Ej: Entrega parcial por paquetería, 1 pieza dañada solicitada a reembolso...")
        notes_row.addWidget(self.in_notes, 1)
        layout.addLayout(notes_row)

        self.lbl_summary_preview = QLabel("")
        self.lbl_summary_preview.setStyleSheet("color: #38BDF8; font-weight: bold; font-size: 10pt;")
        layout.addWidget(self.lbl_summary_preview)
        self._update_overall_preview()
        
        self.btn_confirm = ui.PrimaryButton("Confirmar Recepción e Ingresar Recibidos a Inventario")
        self.btn_confirm.setMinimumHeight(40)
        self.btn_confirm.clicked.connect(self.confirm_receipt)
        layout.addWidget(self.btn_confirm)

    def _on_row_spin_changed(self, rd, source):
        pending = rd['pending_qty']
        rec_val = int(rd['spin_qty'].value())
        rej_val = int(rd['spin_rej'].value())
        if rec_val + rej_val > pending:
            if source == 'rec':
                rd['spin_rej'].blockSignals(True)
                rd['spin_rej'].setValue(max(0, pending - rec_val))
                rd['spin_rej'].blockSignals(False)
            else:
                rd['spin_qty'].blockSignals(True)
                rd['spin_qty'].setValue(max(0, pending - rej_val))
                rd['spin_qty'].blockSignals(False)
        self._update_row_preview_status(rd)
        self._update_overall_preview()

    def _update_row_preview_status(self, rd):
        new_rec = rd['prev_rec'] + int(rd['spin_qty'].value())
        new_rej = rd['prev_rej'] + int(rd['spin_rej'].value())
        ord_q = rd['ordered_qty']
        rem = max(0, ord_q - new_rec - new_rej)

        if new_rec >= ord_q:
            st = "Recibido completamente"
            color = Qt.GlobalColor.green
        elif new_rec == 0 and new_rej >= ord_q:
            st = "Rechazado"
            color = Qt.GlobalColor.red
        elif new_rec > 0 or new_rej > 0:
            st = f"Parcialmente recibido (Pend: {rem})"
            color = Qt.GlobalColor.cyan
        else:
            st = f"Pendiente ({rem})"
            color = Qt.GlobalColor.yellow
        rd['status_item'].setText(st)
        rd['status_item'].setForeground(color)

    def _update_overall_preview(self):
        tot_rec_now = sum(int(r['spin_qty'].value()) for r in self.received_data)
        tot_rej_now = sum(int(r['spin_rej'].value()) for r in self.received_data)
        refund_est = sum(
            int(r['spin_rej'].value()) * r['actual_unit_cost']
            for r in self.received_data if r['chk_refund'].isChecked()
        )
        self.lbl_summary_preview.setText(
            f"📊 En este evento: Recibiendo {tot_rec_now} u. (entran a inventario)  |  "
            f"Rechazando {tot_rej_now} u. (NO entran a inventario)  |  "
            f"Importe a registrar como Pendiente de Reembolso / Ajuste: $ {refund_est:,.2f}"
        )
        
    def on_condition_changed(self):
        if self.radio_no.isChecked():
            self.table.setEnabled(False)
            self.btn_confirm.setText("Rechazar Todo lo Pendiente (No afectar inventario y registrar reembolso)")
            self.btn_confirm.setStyleSheet("background-color: #EF4444; color: white; font-weight: bold;")
        elif self.radio_cancel.isChecked():
            self.table.setEnabled(False)
            self.btn_confirm.setText("Cancelar Saldo Pendiente de la Orden")
            self.btn_confirm.setStyleSheet("background-color: #F59E0B; color: #0F172A; font-weight: bold;")
        else:
            self.table.setEnabled(True)
            self.btn_confirm.setText("Confirmar Recepción e Ingresar Recibidos a Inventario")
            self.btn_confirm.setStyleSheet("")
            
    def confirm_receipt(self):
        notes = self.in_notes.text().strip()
        if self.radio_no.isChecked():
            if self.db.update_purchase_order_status(self.order_id, "Rechazada / Devuelta"):
                QMessageBox.information(
                    self, "Orden Rechazada",
                    "Las unidades pendientes fueron marcadas como rechazadas.\n"
                    "El inventario NO se afectó y se registró el reembolso pendiente en finanzas."
                )
                self.accept()
            else:
                QMessageBox.critical(self, "Error", "No se pudo actualizar la orden.")
            return

        if self.radio_cancel.isChecked():
            if self.db.update_purchase_order_status(self.order_id, "Cancelada"):
                QMessageBox.information(self, "Orden Cancelada", "El saldo pendiente de la orden fue cancelado.")
                self.accept()
            else:
                QMessageBox.critical(self, "Error", "No se pudo cancelar la orden.")
            return

        payload = []
        any_action = False
        for item in self.received_data:
            rec_now = int(item['spin_qty'].value())
            rej_now = int(item['spin_rej'].value())
            if rec_now > 0 or rej_now > 0:
                any_action = True
            payload.append({
                'detail_id': item['detail_id'],
                'product_id': item['product_id'],
                'actual_unit_cost': item['actual_unit_cost'],
                'receive_now_qty': rec_now,
                'reject_now_qty': rej_now,
                'request_refund': item['chk_refund'].isChecked(),
                'condition': 'Buenas Condiciones',
                'notes': notes
            })

        if not any_action:
            QMessageBox.warning(
                self, "Sin Cambios",
                "Ingrese al menos una cantidad a recibir o a rechazar en los productos pendientes."
            )
            return
            
        try:
            if self.db.receive_purchase_order_items(self.order_id, payload, notes=notes):
                QMessageBox.information(
                    self, "Recepción Registrada",
                    "Recepción procesada exitosamente.\n"
                    "• Los productos recibidos incrementaron el inventario y generaron su lote FIFO.\n"
                    "• Los productos rechazados/pendientes no afectaron el inventario.\n"
                    "• Si hubo rechazos con reembolso, se registraron en Finanzas como 'Pendiente de reembolso'."
                )
                self.accept()
            else:
                QMessageBox.critical(self, "Error", "No se pudo procesar la recepción.")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Error al procesar la recepción: {e}")
            
    def show_order_details(self):
        order_num = f"#{self.order_id}"
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT order_number FROM purchase_orders WHERE id = ?", (self.order_id,))
                row = cursor.fetchone()
                if row and row[0]:
                    order_num = row[0]
        except Exception:
            pass
        dialog = PurchaseOrderDetailDialog(self.db, self.order_id, order_num, self)
        dialog.exec()
            
class PurchaseOrderDetailDialog(QDialog):
    def __init__(self, db, order_id, order_num, parent=None):
        super().__init__(parent)
        self.db = db
        self.order_id = order_id
        self.order_num = order_num
        self.setWindowTitle(f"Detalles y Trazabilidad de Orden {order_num}")
        self.resize(1040, 620)
        self.setMinimumWidth(820)
        self.setMinimumHeight(460)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.init_ui()
        self.load_data()
        
    def init_ui(self):
        layout = QVBoxLayout(self)
        
        self.lbl_info = ui.QLabel("")
        self.lbl_info.setStyleSheet("font-size: 14px; font-weight: bold; margin-bottom: 8px;")
        layout.addWidget(self.lbl_info)
        
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels([
            "Producto", "Solicitada", "Recibida", "Pendiente", "Rechazada",
            "Estado Producto", "Costo Real Unit.", "Subtotal Pedido", "Paquete / Combo"
        ])
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        
        layout.addWidget(self.table)

        lbl_hist = QLabel("📜 Historial de Recepciones y Movimientos de esta Orden:")
        lbl_hist.setStyleSheet("font-weight: bold; color: #38BDF8; margin-top: 6px;")
        layout.addWidget(lbl_hist)

        self.receptions_table = QTableWidget(0, 7)
        self.receptions_table.setMaximumHeight(170)
        self.receptions_table.setAlternatingRowColors(True)
        self.receptions_table.verticalHeader().setVisible(False)
        self.receptions_table.setHorizontalHeaderLabels([
            "Fecha", "SKU", "Producto", "Recibidas", "Rechazadas", "Estado", "Lote / Notas"
        ])
        self.receptions_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.receptions_table)
        
        bottom_bar = QHBoxLayout()
        self.btn_return_items = QPushButton("↩️ Devolver Productos a Proveedor")
        self.btn_return_items.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_return_items.setStyleSheet(
            "background-color: #EF4444; color: white; font-weight: bold; padding: 8px 14px; border-radius: 6px;"
        )
        self.btn_return_items.clicked.connect(self.open_return_from_detail)
        bottom_bar.addWidget(self.btn_return_items)
        bottom_bar.addStretch()

        btn_close = ui.PrimaryButton("Cerrar")
        btn_close.clicked.connect(self.accept)
        bottom_bar.addWidget(btn_close)
        layout.addLayout(bottom_bar)
        
    def open_return_from_detail(self):
        dialog = ReturnOrderDialog(self.db, self.order_id, order_num=self.order_num, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.load_data()
            p = self.parent()
            if p and hasattr(p, '_refresh_all_after_order_change'):
                p._refresh_all_after_order_change()
            elif p and hasattr(p, 'load_data'):
                p.load_data()
        
    def load_data(self):
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT subtotal, tax, shipping, total, status, origin_state FROM purchase_orders WHERE id = ?", (self.order_id,))
                row = cursor.fetchone()
                if row:
                    sub, tax, ship, total, status, origin = row
                    info_text = f"Subtotal: ${sub:.2f} | Impuesto: ${tax:.2f} | Envío: ${ship:.2f} | Total: ${total:.2f}\nEstado de la Orden: {status} | Estado de origen: {origin if origin else 'N/A'}"
                    self.lbl_info.setText(info_text)
                    
            details = self.db.get_purchase_order_details(self.order_id)
            self.table.setRowCount(0)
            total_rec = 0
            for d in details:
                r = self.table.rowCount()
                self.table.insertRow(r)
                
                sku_name = f"{d[3]} - {d[2]}"
                ord_qty = int(d[4] or 0)
                rec_qty = int(d[5] or 0)
                total_rec += rec_qty
                actual_cost = float(d[7] or 0.0)
                combo_name = d[9] if len(d) > 9 and d[9] else "-"
                rej_qty = int(d[10] if len(d) > 10 and d[10] is not None else 0)
                item_status = d[11] if len(d) > 11 and d[11] else "Pendiente"
                pend_qty = max(0, ord_qty - rec_qty - rej_qty)
                subtotal = ord_qty * actual_cost
                
                item_prod = QTableWidgetItem(sku_name)
                item_prod.setToolTip(sku_name)
                
                item_ord = QTableWidgetItem(str(ord_qty))
                item_ord.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                
                item_rec = QTableWidgetItem(str(rec_qty))
                item_rec.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                item_pend = QTableWidgetItem(str(pend_qty))
                item_pend.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                item_rej = QTableWidgetItem(str(rej_qty))
                item_rej.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                item_st = QTableWidgetItem(str(item_status))
                item_st.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if item_status == "Recibido completamente":
                    item_st.setForeground(Qt.GlobalColor.green)
                elif item_status == "Parcialmente recibido":
                    item_st.setForeground(Qt.GlobalColor.cyan)
                elif item_status in ("Rechazado", "Cancelado", "Devuelto a proveedor"):
                    item_st.setForeground(Qt.GlobalColor.red)
                else:
                    item_st.setForeground(Qt.GlobalColor.yellow)
                
                item_cost = QTableWidgetItem(f"${actual_cost:.2f}")
                item_cost.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                
                item_sub = QTableWidgetItem(f"${subtotal:.2f}")
                item_sub.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                
                item_combo = QTableWidgetItem(combo_name)
                item_combo.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                
                self.table.setItem(r, 0, item_prod)
                self.table.setItem(r, 1, item_ord)
                self.table.setItem(r, 2, item_rec)
                self.table.setItem(r, 3, item_pend)
                self.table.setItem(r, 4, item_rej)
                self.table.setItem(r, 5, item_st)
                self.table.setItem(r, 6, item_cost)
                self.table.setItem(r, 7, item_sub)
                self.table.setItem(r, 8, item_combo)

            if hasattr(self, 'btn_return_items'):
                self.btn_return_items.setEnabled(total_rec > 0)

            receptions = self.db.get_purchase_order_receptions(self.order_id)
            self.receptions_table.setRowCount(0)
            for rec in receptions:
                rr = self.receptions_table.rowCount()
                self.receptions_table.insertRow(rr)
                rec_id, created_at, sku, pname, r_qty, rj_qty, st, b_id, r_notes = rec
                lote_str = f"Lote #{b_id}" if b_id else "-"
                if r_notes:
                    lote_str = f"{lote_str} | {r_notes}"
                for c_idx, val in enumerate([str(created_at)[:19], sku, pname, str(r_qty), str(rj_qty), st, lote_str]):
                    self.receptions_table.setItem(rr, c_idx, QTableWidgetItem(str(val)))
                
        except Exception as e:
            self.lbl_info.setText("Error al cargar detalles.")
            print(f"Error loading details: {e}")


class ReturnOrderDialog(QDialog):
    """
    Diálogo para devolver productos de una compra (física o ya recibida) al proveedor.
    Descuenta del inventario y de los lotes FIFO, y actualiza automáticamente las Finanzas.
    """
    def __init__(self, db, order_id, order_num=None, parent=None):
        super().__init__(parent)
        self.db = db
        self.order_id = order_id
        self.order_num = order_num or f"PO-{order_id}"
        self.po_payment_method = "Efectivo"
        self.row_controls = []
        self.setWindowTitle(f"↩️ Devolver Productos de Compra ({self.order_num})")
        self.resize(1060, 620)
        self.setMinimumWidth(860)
        self.setMinimumHeight(480)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.init_ui()
        self.load_data()

    def init_ui(self):
        from PyQt6.QtWidgets import QSpinBox
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        self.lbl_header = ui.QLabel("")
        self.lbl_header.setStyleSheet("font-size: 13px; font-weight: bold; color: #38BDF8;")
        self.lbl_header.setWordWrap(True)
        layout.addWidget(self.lbl_header)

        top_btns = QHBoxLayout()
        lbl_inst = ui.QLabel("Indique la cantidad de unidades a devolver a proveedor por cada producto:")
        lbl_inst.setObjectName("Secondary")
        lbl_inst.setStyleSheet("font-size: 10pt; font-weight: bold;")

        btn_return_all = QPushButton("↩️ Seleccionar Todo lo Disponible")
        btn_return_all.setStyleSheet("background-color: #D97706; color: white; font-weight: bold; padding: 6px 12px; border-radius: 5px;")
        btn_return_all.clicked.connect(self.select_all_available)

        btn_clear_all = QPushButton("🧹 Limpiar Cantidades")
        btn_clear_all.setStyleSheet("background-color: #475569; color: white; font-weight: bold; padding: 6px 12px; border-radius: 5px;")
        btn_clear_all.clicked.connect(self.clear_all_quantities)

        top_btns.addWidget(lbl_inst)
        top_btns.addStretch()
        top_btns.addWidget(btn_return_all)
        top_btns.addWidget(btn_clear_all)
        layout.addLayout(top_btns)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels([
            "SKU", "Producto", "Cant. Comprada", "Recibida Actual",
            "Stock en Inventario", "Devolver Ahora", "Costo Unit. Real", "Importe Devolución"
        ])
        self.table.setAlternatingRowColors(True)
        self.table.setMinimumHeight(220)
        self.table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 100)
        self.table.setColumnWidth(2, 115)
        self.table.setColumnWidth(3, 115)
        self.table.setColumnWidth(4, 130)
        self.table.setColumnWidth(5, 135)
        self.table.setColumnWidth(6, 120)
        self.table.setColumnWidth(7, 135)
        layout.addWidget(self.table, 3)

        # Panel de configuración financiera de la devolución
        fin_card = ui.Card()
        fin_layout = QGridLayout(fin_card)
        fin_layout.setContentsMargins(14, 12, 14, 12)
        fin_layout.setSpacing(10)

        lbl_mode = QLabel("Tratamiento en Finanzas:")
        lbl_mode.setStyleSheet("font-weight: bold;")
        self.cmb_refund_mode = QComboBox()
        self.cmb_refund_mode.addItem(
            "✅ Reembolso recibido inmediatamente (Dinero ya devuelto por proveedor / descontar de gastos)",
            "immediate"
        )
        self.cmb_refund_mode.addItem(
            "⏳ Pendiente de reembolso (El proveedor o banco devolverá el dinero después)",
            "pending"
        )
        self.cmb_refund_mode.currentIndexChanged.connect(self.on_refund_mode_changed)

        self.chk_add_caja = QCheckBox("💵 Reintegrar el efectivo devuelto a la Caja Abierta actual")
        self.chk_add_caja.setStyleSheet("color: #10B981; font-weight: bold;")

        lbl_notes = QLabel("Motivo / Observaciones:")
        lbl_notes.setStyleSheet("font-weight: bold;")
        self.in_notes = ui.QLineEdit()
        self.in_notes.setPlaceholderText("Ej: Producto defectuoso, devolución en tienda física, cambio por garantía...")

        self.lbl_summary = QLabel("Unidades a devolver: 0  |  Monto Total de Devolución: $0.00")
        self.lbl_summary.setStyleSheet("font-size: 12pt; font-weight: bold; color: #F59E0B;")

        fin_layout.addWidget(lbl_mode, 0, 0)
        fin_layout.addWidget(self.cmb_refund_mode, 0, 1, 1, 2)
        fin_layout.addWidget(self.chk_add_caja, 1, 1, 1, 2)
        fin_layout.addWidget(lbl_notes, 2, 0)
        fin_layout.addWidget(self.in_notes, 2, 1, 1, 2)
        fin_layout.addWidget(self.lbl_summary, 3, 0, 1, 3)
        layout.addWidget(fin_card)

        btn_bar = QHBoxLayout()
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.setMinimumHeight(40)
        btn_cancel.setStyleSheet("background-color: #334155; color: #F8FAFC; font-weight: bold; padding: 8px 18px; border-radius: 6px;")
        btn_cancel.clicked.connect(self.reject)

        self.btn_confirm = QPushButton("↩️ Confirmar Devolución de Productos")
        self.btn_confirm.setMinimumHeight(40)
        self.btn_confirm.setStyleSheet("background-color: #EF4444; color: white; font-weight: bold; padding: 8px 20px; border-radius: 6px;")
        self.btn_confirm.clicked.connect(self.confirm_return)

        btn_bar.addStretch()
        btn_bar.addWidget(btn_cancel)
        btn_bar.addWidget(self.btn_confirm)
        layout.addLayout(btn_bar)

    def load_data(self):
        from PyQt6.QtWidgets import QSpinBox
        self.row_controls = []
        self.table.setRowCount(0)

        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT po.order_number, po.date, s.name, po.purchase_type,
                           po.payment_method, po.status, po.total
                    FROM purchase_orders po
                    JOIN suppliers s ON po.supplier_id = s.id
                    WHERE po.id = ?
                """, (self.order_id,))
                po = cursor.fetchone()
                if po:
                    onum, odate, sname, ptype, pmethod, st, tot = po
                    self.order_num = onum or self.order_num
                    self.po_payment_method = pmethod or "Efectivo"
                    self.lbl_header.setText(
                        f"Orden: {self.order_num}  |  Proveedor: {sname}  |  Tipo: {ptype}  |  "
                        f"Pago Original: {self.po_payment_method}  |  Total Orden: ${float(tot or 0.0):,.2f}  |  Estado: {st}"
                    )
                    self.chk_add_caja.setChecked(self.po_payment_method in ("Efectivo", "Cash"))

                cursor.execute("""
                    SELECT pod.id, pod.product_id, p.sku, p.name, pod.ordered_quantity,
                           IFNULL(pod.received_quantity, 0), p.current_stock, pod.actual_unit_cost
                    FROM purchase_order_details pod
                    JOIN products p ON pod.product_id = p.id
                    WHERE pod.order_id = ?
                """, (self.order_id,))
                rows = cursor.fetchall()

            for detail_id, prod_id, sku, pname, ord_qty, rec_qty, cur_stock, act_cost in rows:
                ord_qty = int(ord_qty or 0)
                rec_qty = int(rec_qty or 0)
                cur_stock = int(cur_stock or 0)
                act_cost = float(act_cost or 0.0)
                max_returnable = max(0, min(rec_qty, cur_stock))

                r = self.table.rowCount()
                self.table.insertRow(r)

                it_sku = QTableWidgetItem(str(sku or f"ID-{prod_id}"))
                it_sku.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(r, 0, it_sku)

                it_name = QTableWidgetItem(str(pname))
                it_name.setToolTip(str(pname))
                self.table.setItem(r, 1, it_name)

                it_ord = QTableWidgetItem(str(ord_qty))
                it_ord.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(r, 2, it_ord)

                it_rec = QTableWidgetItem(str(rec_qty))
                it_rec.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(r, 3, it_rec)

                it_stk = QTableWidgetItem(str(cur_stock))
                it_stk.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if cur_stock <= 0:
                    it_stk.setForeground(Qt.GlobalColor.red)
                self.table.setItem(r, 4, it_stk)

                sp_ret = QSpinBox()
                sp_ret.setRange(0, max_returnable)
                sp_ret.setValue(0)
                sp_ret.setEnabled(max_returnable > 0)
                sp_ret.setAlignment(Qt.AlignmentFlag.AlignCenter)
                sp_ret.valueChanged.connect(self.update_totals_preview)
                self.table.setCellWidget(r, 5, sp_ret)

                it_cost = QTableWidgetItem(f"$ {act_cost:,.2f}")
                it_cost.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(r, 6, it_cost)

                it_ref = QTableWidgetItem("$ 0.00")
                it_ref.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(r, 7, it_ref)

                self.row_controls.append({
                    "row": r,
                    "detail_id": detail_id,
                    "product_id": prod_id,
                    "product_name": pname,
                    "max_returnable": max_returnable,
                    "actual_cost": act_cost,
                    "spin": sp_ret,
                    "refund_item": it_ref
                })

            self.update_totals_preview()
        except Exception as e:
            print(f"Error al cargar datos de devolución: {e}")

    def on_refund_mode_changed(self):
        mode = self.cmb_refund_mode.currentData()
        self.chk_add_caja.setEnabled(mode == "immediate")
        if mode != "immediate":
            self.chk_add_caja.setChecked(False)

    def select_all_available(self):
        for ctrl in self.row_controls:
            ctrl["spin"].setValue(ctrl["max_returnable"])
        self.update_totals_preview()

    def clear_all_quantities(self):
        for ctrl in self.row_controls:
            ctrl["spin"].setValue(0)
        self.update_totals_preview()

    def update_totals_preview(self):
        tot_units = 0
        tot_amount = 0.0
        for ctrl in self.row_controls:
            qty = ctrl["spin"].value()
            amt = round(qty * ctrl["actual_cost"], 2)
            ctrl["refund_item"].setText(f"$ {amt:,.2f}")
            tot_units += qty
            tot_amount += amt

        self.lbl_summary.setText(
            f"Unidades a devolver: {tot_units}  |  Monto Total de Devolución: ${tot_amount:,.2f}"
        )

    def confirm_return(self):
        return_items = []
        for ctrl in self.row_controls:
            q = ctrl["spin"].value()
            if q > 0:
                return_items.append({
                    "detail_id": ctrl["detail_id"],
                    "return_qty": q
                })

        if not return_items:
            QMessageBox.warning(self, "Aviso", "Seleccione al menos 1 unidad para devolver.")
            return

        refund_mode = self.cmb_refund_mode.currentData()
        add_caja = self.chk_add_caja.isChecked() and (refund_mode == "immediate")
        notes = self.in_notes.text().strip() or "Devolución post-compra a proveedor"

        ok, msg, summary = self.db.return_received_purchase_items(
            order_id=self.order_id,
            return_items=return_items,
            refund_mode=refund_mode,
            refund_method=self.po_payment_method,
            notes=notes,
            add_to_open_caja=add_caja
        )
        if ok:
            details_msg = (
                f"{msg}\n\n"
                f"• Unidades devueltas del inventario: {summary.get('units_returned', 0)}\n"
                f"• Monto total de devolución: ${summary.get('total_refund_amount', 0.0):,.2f}\n"
            )
            if summary.get("debt_adjusted", 0.0) > 0:
                details_msg += f"• Descontado de Cuenta por Pagar (Deuda): ${summary['debt_adjusted']:,.2f}\n"
            if summary.get("cash_refunded", 0.0) > 0:
                details_msg += f"• Reembolso confirmado en Finanzas: ${summary['cash_refunded']:,.2f}\n"
            if summary.get("pending_refund", 0.0) > 0:
                details_msg += f"• Pendiente de reembolso en Finanzas: ${summary['pending_refund']:,.2f}\n"
            details_msg += f"• Nuevo estado de la orden: {summary.get('new_order_status', '')}"

            QMessageBox.information(self, "Devolución Exitosa", details_msg)
            self.accept()
        else:
            QMessageBox.critical(self, "Error en Devolución", msg)

