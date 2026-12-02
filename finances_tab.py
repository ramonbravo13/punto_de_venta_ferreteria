from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
                             QPushButton, QTableWidget, QTableWidgetItem, QHeaderView, 
                             QDialog, QFormLayout, QLineEdit, QComboBox, QDoubleSpinBox, 
                             QCheckBox, QMessageBox, QTabWidget, QDateEdit, QSpacerItem, QSizePolicy,
                             QGridLayout, QFrame)
from PyQt6.QtCore import Qt, QDate
from PyQt6.QtGui import QColor
import ui_components as ui
from datetime import datetime

class NewExpenseDialog(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Registrar Gasto o Compra Operativa")
        self.setMinimumSize(480, 480)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)
        
        form_layout = QFormLayout()
        form_layout.setSpacing(10)
        
        self.cat_combo = QComboBox()
        self.cat_combo.addItems([
            "Amazon", "PayPal", "Home Depot", "Compras en efectivo",
            "Compras con tarjeta bancaria", "Luz", "Renta", "Nómina",
            "Insumos", "Mantenimiento", "Otros"
        ])
        self.cat_combo.setEditable(True)
        form_layout.addRow("Proveedor / Tienda:", self.cat_combo)
        
        self.desc_input = QLineEdit()
        self.desc_input.setPlaceholderText("Concepto detallado del gasto o compra")
        form_layout.addRow("Concepto:", self.desc_input)
        
        self.amount_input = QDoubleSpinBox()
        self.amount_input.setRange(0, 9999999)
        self.amount_input.setDecimals(2)
        self.amount_input.setPrefix("$ ")
        form_layout.addRow("Importe ($):", self.amount_input)
        
        self.method_combo = QComboBox()
        self.method_combo.addItems(["Efectivo", "Tarjeta", "PayPal", "Transferencia", "A crédito"])
        form_layout.addRow("Método de Pago:", self.method_combo)

        self.bank_input = QLineEdit()
        self.bank_input.setPlaceholderText("Ej: BBVA, Santander, Chase, PayPal, Caja...")
        form_layout.addRow("Banco o Cuenta:", self.bank_input)

        self.type_combo = QComboBox()
        self.type_combo.addItems(["Gasto Operativo", "Compra de Inventario", "Servicio / Establecimiento"])
        form_layout.addRow("Tipo de Movimiento:", self.type_combo)

        self.status_combo = QComboBox()
        self.status_combo.addItems(["Pagado", "Pendiente"])
        form_layout.addRow("Estado del Pago:", self.status_combo)

        self.ref_input = QLineEdit()
        self.ref_input.setPlaceholderText("Ej: Folio, Ticket, Orden Amazon #...")
        form_layout.addRow("Referencia de Compra:", self.ref_input)

        self.notes_input = QLineEdit()
        self.notes_input.setPlaceholderText("Observaciones opcionales...")
        form_layout.addRow("Observaciones:", self.notes_input)
        
        self.tax_check = QCheckBox("Incluye IVA / Impuesto")
        form_layout.addRow("", self.tax_check)
        
        self.deduct_caja_check = QCheckBox("Descontar de Caja Actual (si es Efectivo)")
        self.deduct_caja_check.setChecked(True)
        form_layout.addRow("", self.deduct_caja_check)
        
        layout.addLayout(form_layout)
        
        btn_layout = QHBoxLayout()
        btn_save = ui.PrimaryButton("Registrar Gasto")
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        btn_save.clicked.connect(self.save_expense)
        btn_layout.addWidget(btn_cancel)
        btn_layout.addWidget(btn_save)
        
        layout.addLayout(btn_layout)

    def save_expense(self):
        amount = self.amount_input.value()
        if amount <= 0:
            QMessageBox.warning(self, "Error", "El monto debe ser mayor a 0")
            return
            
        category = self.cat_combo.currentText().strip()
        desc = self.desc_input.text().strip()
        method = self.method_combo.currentText()
        bank = self.bank_input.text().strip()
        mov_type = self.type_combo.currentText()
        status = self.status_combo.currentText()
        is_paid = (status == "Pagado")
        ref = self.ref_input.text().strip()
        notes = self.notes_input.text().strip()
        tax_inc = self.tax_check.isChecked()
        deduct_caja = self.deduct_caja_check.isChecked()
        
        expense_id = self.db.add_expense(
            category, desc, amount, method, tax_inc, is_paid,
            bank_name=bank, reference=ref, notes=notes,
            movement_type=mov_type, status=status
        )
        if expense_id:
            if deduct_caja and method == "Efectivo" and is_paid:
                open_caja = self.db.get_open_caja()
                if open_caja:
                    caja_id = open_caja[0]
                    self.db.add_caja_movement(caja_id, "retiro", amount, f"Gasto: {category} - {desc}")
            self.accept()
        else:
            QMessageBox.critical(self, "Error", "No se pudo registrar el gasto en la BD.")

class NewDebtDialog(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Registrar Cuenta por Pagar")
        self.setMinimumWidth(440)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)
        
        title = QLabel("➕ Nueva Cuenta por Pagar")
        title.setStyleSheet("font-size: 13pt; font-weight: bold; color: #38BDF8;")
        layout.addWidget(title)
        
        form_layout = QFormLayout()
        form_layout.setSpacing(10)
        
        self.prov_input = QLineEdit()
        self.prov_input.setPlaceholderText("Nombre del proveedor o entidad")
        self.prov_input.setMinimumHeight(35)
        form_layout.addRow("Proveedor/Servicio:", self.prov_input)
        
        self.desc_input = QLineEdit()
        self.desc_input.setPlaceholderText("Concepto o motivo de la deuda")
        self.desc_input.setMinimumHeight(35)
        form_layout.addRow("Descripción:", self.desc_input)
        
        self.amount_input = QDoubleSpinBox()
        self.amount_input.setRange(0, 9999999)
        self.amount_input.setPrefix("$ ")
        self.amount_input.setDecimals(2)
        self.amount_input.setMinimumHeight(35)
        form_layout.addRow("Monto Total:", self.amount_input)
        
        self.date_input = QDateEdit()
        self.date_input.setDate(QDate.currentDate().addDays(30))
        self.date_input.setCalendarPopup(True)
        self.date_input.setMinimumHeight(35)
        form_layout.addRow("Fecha Límite:", self.date_input)
        
        self.payment_method = QComboBox()
        self.payment_method.addItems(["Efectivo", "Tarjeta de Débito/Crédito", "Transferencia"])
        self.payment_method.setMinimumHeight(35)
        form_layout.addRow("Medio de Pago:", self.payment_method)
        
        layout.addLayout(form_layout)
        
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)
        
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.setMinimumHeight(36)
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #334155;
                color: #94A3B8;
                font-weight: bold;
                border-radius: 4px;
                padding: 6px 14px;
            }
            QPushButton:hover {
                background-color: #475569;
                color: white;
            }
        """)
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(btn_cancel)
        
        btn_save = QPushButton("💾 Registrar Deuda")
        btn_save.setMinimumHeight(36)
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.setStyleSheet("""
            QPushButton {
                background-color: #0EA5E9;
                color: white;
                font-weight: bold;
                border-radius: 4px;
                padding: 6px 16px;
            }
            QPushButton:hover {
                background-color: #0284C7;
            }
        """)
        btn_save.clicked.connect(self.save_debt)
        btn_layout.addWidget(btn_save)
        
        layout.addLayout(btn_layout)
        
    def save_debt(self):
        if self.amount_input.value() <= 0 or not self.prov_input.text().strip():
            QMessageBox.warning(self, "Error", "Por favor ingrese el proveedor y un monto mayor a 0.")
            return
        due_date = self.date_input.date().toString("yyyy-MM-dd")
        pm = self.payment_method.currentText()
        if self.db.add_account_payable(self.prov_input.text().strip(), self.desc_input.text().strip(), self.amount_input.value(), due_date, pm):
            self.accept()
        else:
            QMessageBox.critical(self, "Error", "Fallo al guardar la cuenta por pagar.")

class PayDebtDialog(QDialog):
    def __init__(self, db, account_id, remaining, parent=None):
        super().__init__(parent)
        self.db = db
        self.account_id = account_id
        self.remaining = remaining
        self.setWindowTitle("Registrar Pago de Cuenta")
        self.setMinimumWidth(380)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)
        
        title = QLabel(f"💳 Saldo Pendiente: ${self.remaining:,.2f}")
        title.setStyleSheet("font-size: 13pt; font-weight: bold; color: #38BDF8;")
        layout.addWidget(title)
        
        form_layout = QFormLayout()
        form_layout.setSpacing(10)
        
        self.amount_input = QDoubleSpinBox()
        self.amount_input.setRange(0.01, self.remaining)
        self.amount_input.setValue(self.remaining)
        self.amount_input.setDecimals(2)
        self.amount_input.setPrefix("$ ")
        self.amount_input.setMinimumHeight(35)
        form_layout.addRow("Monto a Pagar:", self.amount_input)
        
        self.payment_method = QComboBox()
        self.payment_method.addItems(["Efectivo", "Tarjeta de Débito/Crédito", "Transferencia"])
        self.payment_method.setMinimumHeight(35)
        self.payment_method.currentTextChanged.connect(self._on_pay_method_changed)
        form_layout.addRow("Medio de Pago:", self.payment_method)

        self.deduct_caja_check = QCheckBox("Descontar de Caja Actual (si es Efectivo)")
        self.deduct_caja_check.setChecked(True)
        form_layout.addRow("", self.deduct_caja_check)
        
        layout.addLayout(form_layout)
        
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)
        
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.setMinimumHeight(36)
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #334155;
                color: #94A3B8;
                font-weight: bold;
                border-radius: 4px;
                padding: 6px 14px;
            }
            QPushButton:hover {
                background-color: #475569;
                color: white;
            }
        """)
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(btn_cancel)
        
        btn_save = QPushButton("💳 Confirmar Pago")
        btn_save.setMinimumHeight(36)
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.setStyleSheet("""
            QPushButton {
                background-color: #10B981;
                color: white;
                font-weight: bold;
                border-radius: 4px;
                padding: 6px 16px;
            }
            QPushButton:hover {
                background-color: #059669;
            }
        """)
        btn_save.clicked.connect(self.process_payment)
        btn_layout.addWidget(btn_save)
        
        layout.addLayout(btn_layout)

    def _on_pay_method_changed(self, text):
        is_cash = (text == "Efectivo")
        self.deduct_caja_check.setEnabled(is_cash)
        if not is_cash:
            self.deduct_caja_check.setChecked(False)
        
    def process_payment(self):
        amount = self.amount_input.value()
        if amount <= 0:
            QMessageBox.warning(self, "Error", "El monto a pagar debe ser mayor a 0.")
            return
        pm = self.payment_method.currentText()
        deduct = self.deduct_caja_check.isChecked() and (pm == "Efectivo")
        if self.db.add_payment_to_account(self.account_id, amount, payment_method=pm, deduct_from_open_caja=deduct):
            self.accept()
        else:
            QMessageBox.critical(self, "Error", "No se pudo registrar el abono.")

class PurchaseDetailDialog(QDialog):
    def __init__(self, db, order_id, parent=None):
        super().__init__(parent)
        self.db = db
        self.order_id = order_id
        self.setWindowTitle(f"Detalle de Orden #{order_id}")
        self.resize(800, 500)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        
        order = self.db.get_purchase_order_by_id(self.order_id)
        if not order:
            layout.addWidget(QLabel("No se encontró información detallada de esta orden."))
            btn_close = ui.PrimaryButton("Cerrar")
            btn_close.clicked.connect(self.accept)
            layout.addWidget(btn_close)
            return
            
        header_layout = QFormLayout()
        header_layout.addRow("ID Interno:", QLabel(str(order[0])))
        header_layout.addRow("Número de Orden:", QLabel(str(order[1])))
        header_layout.addRow("Fecha:", QLabel(str(order[2])))
        header_layout.addRow("Proveedor:", QLabel(str(order[3])))
        header_layout.addRow("Tipo de Compra:", QLabel(str(order[4])))
        header_layout.addRow("Total Compra:", QLabel(f"${order[6]:,.2f}"))
        
        layout.addLayout(header_layout)
        
        layout.addWidget(QLabel("Productos Incluidos:"))
        
        self.table = QTableWidget()
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels(["SKU", "Producto", "Combo/Paquete", "Cantidad", "Costo U.", "Importe", "Costo Real (c/Impuestos)"])
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        
        header_p = self.table.horizontalHeader()
        header_p.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header_p.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 100)
        self.table.setColumnWidth(2, 105)
        self.table.setColumnWidth(3, 75)
        self.table.setColumnWidth(4, 85)
        self.table.setColumnWidth(5, 85)
        self.table.setColumnWidth(6, 150)
        
        details = self.db.get_purchase_order_details(self.order_id)
        self.table.setRowCount(0)
        
        for d in details:
            row = self.table.rowCount()
            self.table.insertRow(row)
            
            sku = str(d[3]) if d[3] else ""
            name = str(d[2])
            combo_name = str(d[9]) if d[9] else "N/A"
            qty = d[4]
            u_cost = d[6]
            actual_u_cost = d[7]
            importe = qty * u_cost
            
            item_sku = QTableWidgetItem(sku)
            item_sku.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 0, item_sku)
            
            item_name = QTableWidgetItem(name)
            item_name.setToolTip(name)
            self.table.setItem(row, 1, item_name)
            
            item_combo = QTableWidgetItem(combo_name)
            item_combo.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 2, item_combo)
            
            item_qty = QTableWidgetItem(str(qty))
            item_qty.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 3, item_qty)
            
            item_uc = QTableWidgetItem(f"${u_cost:,.2f}")
            item_uc.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 4, item_uc)
            
            item_imp = QTableWidgetItem(f"${importe:,.2f}")
            item_imp.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 5, item_imp)
            
            item_act = QTableWidgetItem(f"${actual_u_cost:,.2f}")
            item_act.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 6, item_act)
            
        layout.addWidget(self.table)
        
        btn_close = ui.PrimaryButton("Cerrar")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close)

class CreditCardPaymentDialog(QDialog):
    """
    Diálogo para registrar abonos globales parciales o totales a una tarjeta de crédito
    sin modificar ni eliminar las compras originales y sin duplicar gastos financieros.
    """
    def __init__(self, db, preselect_card_id=None, parent=None):
        super().__init__(parent)
        self.db = db
        self.preselect_card_id = preselect_card_id
        self.current_balance = None
        self.last_payment_result = None

        self.setWindowTitle("💳 Registrar Abono a Tarjeta de Crédito")
        self.setMinimumSize(520, 480)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setup_ui()
        self.load_cards()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        title = ui.QLabel("💳 Abono Global a Tarjeta de Crédito")
        title.setObjectName("Title")
        layout.addWidget(title)

        lbl_sub = ui.QLabel(
            "Registra un pago parcial o total al saldo acumulado de la tarjeta. "
            "Las compras originales se conservan intactas y el abono NO se duplica como gasto nuevo."
        )
        lbl_sub.setWordWrap(True)
        lbl_sub.setObjectName("Secondary")
        layout.addWidget(lbl_sub)

        # Selector de tarjeta + tarjeta de saldos actuales
        form = QFormLayout()
        form.setSpacing(10)

        self.cmb_card = QComboBox()
        self.cmb_card.setMinimumHeight(34)
        self.cmb_card.currentIndexChanged.connect(self.on_card_changed)
        form.addRow("Tarjeta de Crédito:", self.cmb_card)
        layout.addLayout(form)

        bal_card = ui.Card()
        bal_grid = QGridLayout(bal_card)
        bal_grid.setContentsMargins(14, 10, 14, 10)
        bal_grid.setSpacing(6)

        self.lbl_total_charges = ui.QLabel("Total Acumulado (Compras): $0.00")
        self.lbl_total_paid = ui.QLabel("Total Ya Pagado / Abonado: $0.00")
        self.lbl_total_paid.setStyleSheet("color: #10B981; font-weight: bold;")
        self.lbl_pending_bal = ui.QLabel("SALDO PENDIENTE ACTUAL: $0.00")
        self.lbl_pending_bal.setStyleSheet("color: #EF4444; font-size: 12.5pt; font-weight: bold;")

        bal_grid.addWidget(self.lbl_total_charges, 0, 0)
        bal_grid.addWidget(self.lbl_total_paid, 1, 0)
        bal_grid.addWidget(self.lbl_pending_bal, 2, 0)
        layout.addWidget(bal_card)

        pay_form = QFormLayout()
        pay_form.setSpacing(10)

        amt_row = QHBoxLayout()
        self.amount_input = QDoubleSpinBox()
        self.amount_input.setRange(0.0, 9999999.99)
        self.amount_input.setDecimals(2)
        self.amount_input.setPrefix("$ ")
        self.amount_input.setMinimumHeight(36)
        self.amount_input.valueChanged.connect(self.update_new_balance_preview)

        self.btn_pay_full = ui.TableActionButton("Liquidar Todo")
        self.btn_pay_full.setMinimumHeight(36)
        self.btn_pay_full.clicked.connect(self.fill_full_balance)

        amt_row.addWidget(self.amount_input, 1)
        amt_row.addWidget(self.btn_pay_full)
        pay_form.addRow("Importe a Abonar ($):", amt_row)

        self.lbl_new_balance = ui.QLabel("Saldo pendiente tras abono: $0.00")
        self.lbl_new_balance.setStyleSheet("font-weight: bold; color: #0284C7;")
        pay_form.addRow("", self.lbl_new_balance)

        self.method_combo = QComboBox()
        self.method_combo.setMinimumHeight(34)
        self.method_combo.addItems(["Transferencia", "Débito / Banco", "Efectivo", "Cheque", "Otro"])
        self.method_combo.currentTextChanged.connect(self.on_method_changed)
        pay_form.addRow("Medio de Pago:", self.method_combo)

        self.chk_deduct_caja = QCheckBox("💵 Descontar este pago en efectivo de la Caja Abierta actual")
        self.chk_deduct_caja.setVisible(False)
        pay_form.addRow("", self.chk_deduct_caja)

        self.ref_input = QLineEdit()
        self.ref_input.setPlaceholderText("Ej: Folio transferencia, # comprobante bancario (Opcional)")
        self.ref_input.setMinimumHeight(32)
        pay_form.addRow("Referencia:", self.ref_input)

        self.notes_input = QLineEdit()
        self.notes_input.setPlaceholderText("Ej: Abono mensual estado de cuenta Chase (Opcional)")
        self.notes_input.setMinimumHeight(32)
        pay_form.addRow("Observaciones:", self.notes_input)

        layout.addLayout(pay_form)

        btns = QHBoxLayout()
        btn_cancel = ui.PrimaryButton("Cancelar")
        btn_cancel.setObjectName("Secondary")
        btn_cancel.setMinimumHeight(40)
        btn_cancel.clicked.connect(self.reject)

        self.btn_save = ui.PrimaryButton("💾 Confirmar Abono a Tarjeta")
        self.btn_save.setMinimumHeight(40)
        self.btn_save.setStyleSheet(
            "background-color: #10B981; color: white; font-weight: bold; padding: 8px 16px; border-radius: 6px;"
        )
        self.btn_save.clicked.connect(self.save_payment)

        btns.addStretch()
        btns.addWidget(btn_cancel)
        btns.addWidget(self.btn_save)
        layout.addLayout(btns)

    def load_cards(self):
        self.cmb_card.blockSignals(True)
        self.cmb_card.clear()
        summaries = self.db.get_credit_card_summaries()
        selected_idx = 0
        for idx, s in enumerate(summaries):
            c_id, name, bank, digits, _, _, _, _, pend, _, _ = s
            extra = f" ({bank} *{digits})" if (bank or digits) else ""
            self.cmb_card.addItem(f"{name}{extra} — Pendiente: ${float(pend or 0.0):,.2f}", c_id)
            if self.preselect_card_id is not None and int(c_id) == int(self.preselect_card_id):
                selected_idx = idx
        self.cmb_card.blockSignals(False)
        if self.cmb_card.count() > 0:
            self.cmb_card.setCurrentIndex(selected_idx)
            self.on_card_changed()
        else:
            self.btn_save.setEnabled(False)

    def on_card_changed(self):
        c_id = self.cmb_card.currentData()
        if c_id is None:
            self.current_balance = None
            self.btn_save.setEnabled(False)
            return
        self.current_balance = self.db.get_credit_card_balance(c_id)
        if not self.current_balance:
            self.btn_save.setEnabled(False)
            return
        b = self.current_balance
        self.lbl_total_charges.setText(f"Total Acumulado ({b['num_purchases']} compras): ${b['total_charges']:,.2f}")
        self.lbl_total_paid.setText(
            f"Total Ya Pagado / Abonado: ${b['total_paid']:,.2f} "
            f"(Indiv.: ${b['individual_paid']:,.2f} | Abonos Globales: ${b['global_payments']:,.2f})"
        )
        self.lbl_pending_bal.setText(f"SALDO PENDIENTE ACTUAL: ${b['pending_balance']:,.2f}")
        self.amount_input.blockSignals(True)
        self.amount_input.setValue(0.0)
        self.amount_input.blockSignals(False)
        self.update_new_balance_preview()

    def fill_full_balance(self):
        if self.current_balance:
            self.amount_input.setValue(self.current_balance["pending_balance"])

    def on_method_changed(self, text):
        is_cash = text in ("Efectivo", "Cash")
        self.chk_deduct_caja.setVisible(is_cash)
        if not is_cash:
            self.chk_deduct_caja.setChecked(False)

    def update_new_balance_preview(self):
        if not self.current_balance:
            self.btn_save.setEnabled(False)
            return
        pend = self.current_balance["pending_balance"]
        amt = round(self.amount_input.value(), 2)
        if pend <= 0.005:
            self.lbl_new_balance.setText("Esta tarjeta no tiene saldo pendiente por liquidar.")
            self.lbl_new_balance.setStyleSheet("font-weight: bold; color: #10B981;")
            self.btn_save.setEnabled(False)
        elif amt <= 0.0:
            self.lbl_new_balance.setText(f"Capture el importe a abonar (Máximo: ${pend:,.2f})")
            self.lbl_new_balance.setStyleSheet("font-weight: bold; color: #64748B;")
            self.btn_save.setEnabled(False)
        elif amt > pend + 0.005:
            self.lbl_new_balance.setText(f"⚠️ El importe excede el saldo pendiente (${pend:,.2f}).")
            self.lbl_new_balance.setStyleSheet("font-weight: bold; color: #EF4444;")
            self.btn_save.setEnabled(False)
        else:
            new_rem = max(0.0, round(pend - amt, 2))
            self.lbl_new_balance.setText(f"✅ Saldo pendiente después del abono: ${new_rem:,.2f}")
            self.lbl_new_balance.setStyleSheet("font-weight: bold; color: #0284C7;")
            self.btn_save.setEnabled(True)

    def save_payment(self):
        if not self.current_balance:
            return
        c_id = self.current_balance["card_id"]
        amt = round(self.amount_input.value(), 2)
        method = self.method_combo.currentText()
        deduct = self.chk_deduct_caja.isChecked() and method in ("Efectivo", "Cash")
        ref = self.ref_input.text().strip()
        notes = self.notes_input.text().strip()

        ok, msg, res = self.db.add_credit_card_payment(
            c_id,
            amt,
            payment_method=method,
            reference=ref,
            notes=notes,
            deduct_from_open_caja=deduct,
        )
        if ok:
            self.last_payment_result = res
            QMessageBox.information(
                self,
                "Abono Registrado",
                f"✅ {msg}\n\n"
                f"• Saldo anterior: ${res['previous_balance']:,.2f}\n"
                f"• Abono aplicado: ${res['amount']:,.2f}\n"
                f"• Nuevo saldo pendiente: ${res['new_balance']:,.2f}"
            )
            self.accept()
        else:
            QMessageBox.warning(self, "Validación de Abono", msg)


class FinancesTab(QWidget):
    def __init__(self, db, main_window):
        super().__init__()
        self.db = db
        self.main_window = main_window # Reference to update dashboard if needed
        self.setup_ui()

    def setup_ui(self):
        main_layout = QVBoxLayout(self)
        
        # Header
        header_layout = QHBoxLayout()
        title = ui.QLabel("Finanzas y Gastos Operativos")
        title.setObjectName("Title")
        header_layout.addWidget(title)
        
        btn_new_expense = ui.PrimaryButton("+ Nuevo Gasto")
        btn_new_expense.clicked.connect(self.open_new_expense)
        header_layout.addWidget(btn_new_expense)
        
        main_layout.addLayout(header_layout)
        
        # Tabs
        self.tabs = QTabWidget()
        
        # Pestaña 1: Historial de Gastos
        self.tab_expenses = QWidget()
        self.setup_expenses_tab()
        self.tabs.addTab(self.tab_expenses, "Historial de Gastos")
        
        # Pestaña 2: Cuentas por Pagar
        self.tab_debts = QWidget()
        self.setup_debts_tab()
        self.tabs.addTab(self.tab_debts, "Cuentas por Pagar")
        
        # Pestaña 3: Resumen Tarjetas
        self.tab_cards = QWidget()
        self.setup_cards_tab()
        self.tabs.addTab(self.tab_cards, "Resumen Tarjetas")
        
        # Pestaña 4: Valorización de Inventario
        self.tab_inventory_val = QWidget()
        self.setup_inventory_val_tab()
        self.tabs.addTab(self.tab_inventory_val, "Valorización de Inventario")

        # Pestaña 5: Trazabilidad de Devoluciones y Reembolsos (Físicas y En Línea)
        self.tab_refunds = QWidget()
        self.setup_refunds_tab()
        self.tabs.addTab(self.tab_refunds, "↩️ Devoluciones y Reembolsos")

        # Pestaña 6: Configuración de Impuestos / Tax Management & Sales Tax Reports
        from tax_management_widget import TaxManagementWidget
        self.tax_management_widget = TaxManagementWidget(self.db, self.main_window, self)
        self.tabs.addTab(self.tax_management_widget, "🏛️ Tax Management & Sales Tax")
        
        main_layout.addWidget(self.tabs)

    def setup_expenses_tab(self):
        layout = QVBoxLayout(self.tab_expenses)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        
        # Panel Completo de Filtros Avanzados (Módulo E)
        filter_card = ui.Card()
        filter_grid = QGridLayout(filter_card)
        filter_grid.setContentsMargins(12, 10, 12, 10)
        filter_grid.setSpacing(10)

        self.date_start = QDateEdit(QDate.currentDate().addDays(-60))
        self.date_start.setCalendarPopup(True)
        self.date_end = QDateEdit(QDate.currentDate().addDays(1))
        self.date_end.setCalendarPopup(True)

        self.exp_filter_provider = QComboBox()
        self.exp_filter_provider.setEditable(True)
        self.exp_filter_provider.addItems([
            "Todos", "Amazon", "PayPal", "Home Depot",
            "Compras en efectivo", "Compras con tarjeta bancaria"
        ])
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT name FROM suppliers ORDER BY name")
                for (sname,) in cursor.fetchall():
                    if sname and self.exp_filter_provider.findText(sname) == -1:
                        self.exp_filter_provider.addItem(sname)
        except Exception:
            pass

        self.exp_filter_bank = QComboBox()
        self.exp_filter_bank.setEditable(True)
        self.exp_filter_bank.addItems([
            "Todos", "Caja / Efectivo", "PayPal", "BBVA", "Santander", "Banamex", "Chase", "Bank of America"
        ])

        self.exp_filter_card = QComboBox()
        self.exp_filter_card.addItem("Todas")
        try:
            for card in self.db.get_all_credit_cards():
                c_id, cname, _, _, cbank, cdigits, _, _ = card
                self.exp_filter_card.addItem(cname)
                if cbank and self.exp_filter_bank.findText(cbank) == -1:
                    self.exp_filter_bank.addItem(cbank)
        except Exception:
            pass

        self.exp_filter_method = QComboBox()
        self.exp_filter_method.addItems([
            "Todos", "Efectivo", "Tarjeta", "A crédito", "PayPal", "Transferencia", "Reembolso"
        ])

        self.exp_filter_status = QComboBox()
        self.exp_filter_status.addItems([
            "Todos", "Pagado", "Pendiente", "Pago parcial", "Cancelado",
            "Pendiente de reembolso", "Reembolsado", "Aplicado a deuda"
        ])

        self.exp_filter_type = QComboBox()
        self.exp_filter_type.addItems([
            "Todos", "Compra de Inventario", "Gasto Operativo", "Compra a Crédito",
            "Reembolso de Compra", "Servicio / Establecimiento"
        ])

        btn_filter = ui.PrimaryButton("🔍 Filtrar Historial")
        btn_filter.clicked.connect(self.load_expenses)

        btn_clear_filters = QPushButton("✖ Limpiar")
        btn_clear_filters.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_clear_filters.clicked.connect(self.reset_expense_filters)

        # Fila 0 de filtros
        filter_grid.addWidget(QLabel("Desde:"), 0, 0)
        filter_grid.addWidget(self.date_start, 0, 1)
        filter_grid.addWidget(QLabel("Hasta:"), 0, 2)
        filter_grid.addWidget(self.date_end, 0, 3)
        filter_grid.addWidget(QLabel("Tienda / Proveedor:"), 0, 4)
        filter_grid.addWidget(self.exp_filter_provider, 0, 5)
        filter_grid.addWidget(QLabel("Banco:"), 0, 6)
        filter_grid.addWidget(self.exp_filter_bank, 0, 7)

        # Fila 1 de filtros
        filter_grid.addWidget(QLabel("Cuenta / Tarjeta:"), 1, 0)
        filter_grid.addWidget(self.exp_filter_card, 1, 1)
        filter_grid.addWidget(QLabel("Método de Pago:"), 1, 2)
        filter_grid.addWidget(self.exp_filter_method, 1, 3)
        filter_grid.addWidget(QLabel("Estado Pago:"), 1, 4)
        filter_grid.addWidget(self.exp_filter_status, 1, 5)
        filter_grid.addWidget(QLabel("Tipo Movimiento:"), 1, 6)
        filter_grid.addWidget(self.exp_filter_type, 1, 7)

        # Fila 2 botones
        btn_row = QHBoxLayout()
        self.btn_export_expenses_excel = QPushButton("📊 Exportar a Excel")
        self.btn_export_expenses_excel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_expenses_excel.setStyleSheet(
            "background-color: #10B981; color: white; font-weight: bold; padding: 6px 14px; border-radius: 5px;"
        )
        self.btn_export_expenses_excel.clicked.connect(lambda: self.export_expenses_excel())
        btn_row.addStretch()
        btn_row.addWidget(btn_clear_filters)
        btn_row.addWidget(btn_filter)
        btn_row.addWidget(self.btn_export_expenses_excel)
        filter_grid.addLayout(btn_row, 2, 0, 1, 8)

        layout.addWidget(filter_card)

        # Barra de Resumen Financiero y Control de Reembolsos (Módulo D y E)
        summary_frame = ui.Card()
        summary_layout = QHBoxLayout(summary_frame)
        self.lbl_eff_paid = QLabel("💵 Efectivamente Pagado: $0.00")
        self.lbl_eff_paid.setStyleSheet("font-weight: bold; color: #38BDF8; font-size: 10pt;")
        self.lbl_pending_refund = QLabel("⏳ Pendiente de Reembolso (No recibido): $0.00")
        self.lbl_pending_refund.setStyleSheet("font-weight: bold; color: #F59E0B; font-size: 10pt;")
        self.lbl_refunded_money = QLabel("✅ Dinero Reembolsado (Confirmado): $0.00")
        self.lbl_refunded_money.setStyleSheet("font-weight: bold; color: #10B981; font-size: 10pt;")
        self.lbl_total_exp = QLabel("📊 Total en Vista: $0.00")
        self.lbl_total_exp.setStyleSheet("font-weight: bold; color: #EF4444; font-size: 10.5pt;")

        summary_layout.addWidget(self.lbl_eff_paid)
        summary_layout.addWidget(self.lbl_pending_refund)
        summary_layout.addWidget(self.lbl_refunded_money)
        summary_layout.addStretch()
        summary_layout.addWidget(self.lbl_total_exp)
        layout.addWidget(summary_frame)
        
        # Tabla Detallada de Historial de Gastos y Finanzas (11 columnas con todos los campos solicitados)
        self.exp_table = QTableWidget()
        self.exp_table.setColumnCount(11)
        self.exp_table.setHorizontalHeaderLabels([
            "Fecha Operación", "Proveedor / Tienda", "Concepto", "Importe",
            "Método de Pago", "Banco o Cuenta", "Estado", "Referencia Compra",
            "Observaciones", "Tipo Movimiento", "Acciones"
        ])
        self.exp_table.setAlternatingRowColors(True)
        self.exp_table.verticalHeader().setDefaultSectionSize(38)
        self.exp_table.verticalHeader().setVisible(False)
        self.exp_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        
        header = self.exp_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        
        self.exp_table.setColumnWidth(0, 95)   # Fecha Operación
        self.exp_table.setColumnWidth(1, 130)  # Proveedor / Tienda
        self.exp_table.setColumnWidth(3, 95)   # Importe
        self.exp_table.setColumnWidth(4, 110)  # Método de Pago
        self.exp_table.setColumnWidth(5, 120)  # Banco o Cuenta
        self.exp_table.setColumnWidth(6, 135)  # Estado
        self.exp_table.setColumnWidth(7, 115)  # Referencia Compra
        self.exp_table.setColumnWidth(8, 125)  # Observaciones
        self.exp_table.setColumnWidth(9, 130)  # Tipo Movimiento
        self.exp_table.setColumnWidth(10, 145) # Acciones
        
        layout.addWidget(self.exp_table)

    def reset_expense_filters(self):
        self.date_start.setDate(QDate.currentDate().addDays(-60))
        self.date_end.setDate(QDate.currentDate().addDays(1))
        self.exp_filter_provider.setCurrentText("Todos")
        self.exp_filter_bank.setCurrentText("Todos")
        self.exp_filter_card.setCurrentIndex(0)
        self.exp_filter_method.setCurrentIndex(0)
        self.exp_filter_status.setCurrentIndex(0)
        self.exp_filter_type.setCurrentIndex(0)
        self.load_expenses()
        
    def setup_debts_tab(self):
        layout = QVBoxLayout(self.tab_debts)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(12)
        
        # Header con controles y filtros
        header_card = ui.Card()
        header_layout = QHBoxLayout(header_card)
        header_layout.setContentsMargins(14, 10, 14, 10)
        header_layout.setSpacing(12)
        
        btn_new_debt = QPushButton("➕ Nueva Cuenta por Pagar")
        btn_new_debt.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_new_debt.setMinimumHeight(36)
        btn_new_debt.setStyleSheet("""
            QPushButton {
                background-color: #0EA5E9;
                color: white;
                font-weight: bold;
                border-radius: 4px;
                padding: 6px 14px;
                font-size: 9.5pt;
            }
            QPushButton:hover {
                background-color: #0284C7;
            }
        """)
        btn_new_debt.clicked.connect(self.open_new_debt)
        header_layout.addWidget(btn_new_debt)
        
        lbl_filter = QLabel("Filtrar Estado:")
        lbl_filter.setStyleSheet("font-weight: bold; color: #94A3B8; margin-left: 10px;")
        header_layout.addWidget(lbl_filter)
        
        self.debt_filter_combo = QComboBox()
        self.debt_filter_combo.addItems(["Pendientes", "Pendiente", "Pago parcial", "Pagadas", "Cancelado", "Todas"])
        self.debt_filter_combo.setMinimumHeight(36)
        self.debt_filter_combo.setMinimumWidth(145)
        self.debt_filter_combo.currentTextChanged.connect(self.load_debts)
        header_layout.addWidget(self.debt_filter_combo)
        
        btn_refresh = QPushButton("🔄 Actualizar")
        btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_refresh.setMinimumHeight(36)
        btn_refresh.setStyleSheet("""
            QPushButton {
                background-color: #334155;
                color: #F8FAFC;
                font-weight: bold;
                border-radius: 4px;
                padding: 6px 14px;
                font-size: 9pt;
            }
            QPushButton:hover {
                background-color: #475569;
            }
        """)
        btn_refresh.clicked.connect(self.load_debts)
        header_layout.addWidget(btn_refresh)

        self.btn_export_debts_excel = QPushButton("📊 Exportar a Excel")
        self.btn_export_debts_excel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_debts_excel.setMinimumHeight(36)
        self.btn_export_debts_excel.setStyleSheet(
            "background-color: #10B981; color: white; font-weight: bold; padding: 6px 14px; border-radius: 4px;"
        )
        self.btn_export_debts_excel.clicked.connect(lambda: self.export_debts_excel())
        header_layout.addWidget(self.btn_export_debts_excel)
        
        header_layout.addStretch()
        
        self.lbl_total_debts = QLabel("Deuda Pendiente Total: $0.00")
        self.lbl_total_debts.setStyleSheet("font-size: 13pt; font-weight: bold; color: #EF4444; padding-right: 5px;")
        header_layout.addWidget(self.lbl_total_debts)
        
        layout.addWidget(header_card)
        
        self.debt_table = QTableWidget()
        self.debt_table.setColumnCount(13)
        self.debt_table.setHorizontalHeaderLabels([
            "Proveedor", "Concepto", "Medio Pago", "Tarjeta / Banco", "Estado",
            "Subtotal", "Costo Envío", "Total", "Pagado", "Restante", 
            "Vencimiento", "Tipo", "Acción"
        ])
        self.debt_table.setAlternatingRowColors(True)
        self.debt_table.verticalHeader().setDefaultSectionSize(48)
        self.debt_table.verticalHeader().setVisible(False)
        self.debt_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        
        header_d = self.debt_table.horizontalHeader()
        header_d.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header_d.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header_d.setMinimumSectionSize(65)
        header_d.setHighlightSections(False)
        
        self.debt_table.setColumnWidth(0, 125)  # Proveedor
        self.debt_table.setColumnWidth(2, 95)   # Medio Pago
        self.debt_table.setColumnWidth(3, 105)  # Tarjeta / Banco
        self.debt_table.setColumnWidth(4, 95)   # Estado
        self.debt_table.setColumnWidth(5, 85)   # Subtotal
        self.debt_table.setColumnWidth(6, 85)   # Costo Envío
        self.debt_table.setColumnWidth(7, 90)   # Total
        self.debt_table.setColumnWidth(8, 85)   # Pagado
        self.debt_table.setColumnWidth(9, 90)   # Restante
        self.debt_table.setColumnWidth(10, 95)  # Vencimiento
        self.debt_table.setColumnWidth(11, 70)  # Tipo
        
        header_d.setSectionResizeMode(12, QHeaderView.ResizeMode.Fixed)
        self.debt_table.setColumnWidth(12, 240) # Acción
        
        layout.addWidget(self.debt_table)

    def load_data(self):
        self.load_expenses()
        self.load_debts()
        self.load_cards_summary()
        self.load_inventory_valuation()
        if hasattr(self, 'refunds_table'):
            self.load_refunds_traceability()
        if hasattr(self, 'tax_management_widget') and self.tax_management_widget:
            self.tax_management_widget.load_all()

    def load_expenses(self):
        s_date = self.date_start.date().toString("yyyy-MM-dd")
        e_date = self.date_end.date().toString("yyyy-MM-dd")
        prov_f = self.exp_filter_provider.currentText() if hasattr(self, 'exp_filter_provider') else None
        bank_f = self.exp_filter_bank.currentText() if hasattr(self, 'exp_filter_bank') else None
        card_f = self.exp_filter_card.currentText() if hasattr(self, 'exp_filter_card') else None
        meth_f = self.exp_filter_method.currentText() if hasattr(self, 'exp_filter_method') else None
        stat_f = self.exp_filter_status.currentText() if hasattr(self, 'exp_filter_status') else None
        type_f = self.exp_filter_type.currentText() if hasattr(self, 'exp_filter_type') else None

        expenses = self.db.get_unified_expenses_by_period(
            s_date, e_date,
            provider_filter=prov_f,
            bank_filter=bank_f,
            card_filter=card_f,
            payment_method_filter=meth_f,
            status_filter=stat_f,
            movement_type_filter=type_f
        )
        
        self.exp_table.setRowCount(0)
        total = 0.0
        import re
        
        for exp in expenses:
            row = self.exp_table.rowCount()
            self.exp_table.insertRow(row)
            
            exp_id = exp[0]
            fecha = exp[1]
            prov_cat = exp[2]
            concepto = exp[3]
            importe = float(exp[4] or 0.0)
            tarjeta = exp[6]
            digitos = exp[7]
            estado = exp[8]
            fecha_pago = exp[9]
            banco = exp[10] if len(exp) > 10 else ""
            referencia = exp[11] if len(exp) > 11 else str(exp_id)
            observaciones = exp[12] if len(exp) > 12 else ""
            tipo_mov = exp[13] if len(exp) > 13 else "Gasto"
            metodo_raw = exp[14] if len(exp) > 14 else tarjeta

            banco_cuenta_str = f"{banco} ({tarjeta})" if (banco and tarjeta and banco != tarjeta) else (banco or tarjeta or "-")
            if digitos:
                banco_cuenta_str += f" *{digitos}"
            ref_str = referencia if referencia else str(exp_id)
            obs_str = observaciones if observaciones else (f"Pagado: {str(fecha_pago)[:10]}" if fecha_pago else "-")

            # 0: Fecha Operación
            item_fecha = QTableWidgetItem(str(fecha)[:10] if fecha else "")
            item_fecha.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.exp_table.setItem(row, 0, item_fecha)
            
            # 1: Proveedor / Tienda
            item_prov = QTableWidgetItem(str(prov_cat))
            item_prov.setToolTip(str(prov_cat))
            self.exp_table.setItem(row, 1, item_prov)
            
            # 2: Concepto
            item_concepto = QTableWidgetItem(str(concepto))
            item_concepto.setToolTip(str(concepto))
            self.exp_table.setItem(row, 2, item_concepto)
            
            # 3: Importe
            is_refund_row = str(exp_id).startswith("REF-")
            if is_refund_row and estado == "Reembolsado":
                item_importe = QTableWidgetItem(f"-${importe:,.2f}")
                item_importe.setForeground(QColor("#10B981"))
            else:
                item_importe = QTableWidgetItem(f"${importe:,.2f}")
            item_importe.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.exp_table.setItem(row, 3, item_importe)
            
            # 4: Método de Pago
            item_metodo = QTableWidgetItem(str(metodo_raw))
            item_metodo.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.exp_table.setItem(row, 4, item_metodo)
            
            # 5: Banco o Cuenta
            item_banco = QTableWidgetItem(str(banco_cuenta_str))
            item_banco.setToolTip(str(banco_cuenta_str))
            item_banco.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.exp_table.setItem(row, 5, item_banco)
            
            # 6: Estado
            item_estado = QTableWidgetItem(str(estado))
            item_estado.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if estado in ('Pagado', 'Reembolsado', 'Aplicado a deuda'):
                item_estado.setForeground(QColor("#10B981"))
            elif estado in ('Pago parcial', 'Pendiente de reembolso'):
                item_estado.setForeground(QColor("#38BDF8"))
            elif estado == 'Cancelado':
                item_estado.setForeground(QColor("#EF4444"))
            else:
                item_estado.setForeground(QColor("#F59E0B"))
            self.exp_table.setItem(row, 6, item_estado)
            
            # 7: Referencia Compra
            item_ref = QTableWidgetItem(str(ref_str))
            item_ref.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.exp_table.setItem(row, 7, item_ref)

            # 8: Observaciones
            item_obs = QTableWidgetItem(str(obs_str))
            item_obs.setToolTip(str(obs_str))
            self.exp_table.setItem(row, 8, item_obs)

            # 9: Tipo Movimiento
            item_tipo = QTableWidgetItem(str(tipo_mov))
            item_tipo.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.exp_table.setItem(row, 9, item_tipo)
            
            # 10: Acciones
            action_widget = QWidget()
            action_layout = QHBoxLayout(action_widget)
            action_layout.setContentsMargins(4, 2, 4, 2)
            action_layout.setSpacing(4)
            
            if "Orden de Compra " in str(concepto) or str(ref_str).startswith("PO-"):
                match = re.search(r'Orden de Compra (\d+)', str(concepto))
                if match:
                    order_id = int(match.group(1))
                    btn_detail = ui.PrimaryButton("Detalle")
                    btn_detail.setStyleSheet("background-color: #0284C7; color: white; padding: 3px 8px; font-size: 8pt;")
                    btn_detail.clicked.connect(lambda checked, oid=order_id: self.show_purchase_detail(oid))
                    action_layout.addWidget(btn_detail)

            if str(exp_id).startswith("REF-") and estado == "Pendiente de reembolso":
                ref_id_num = int(str(exp_id).replace("REF-", ""))
                btn_conf_ref = QPushButton("✓ Confirmar Reembolso")
                btn_conf_ref.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_conf_ref.setToolTip("Confirmar que el proveedor ya devolvió efectivamente el dinero")
                btn_conf_ref.setStyleSheet("background-color: #10B981; color: white; padding: 3px 8px; font-size: 8pt; font-weight: bold; border-radius: 4px;")
                btn_conf_ref.clicked.connect(lambda checked, rid=ref_id_num: self.confirm_refund_action(rid))
                action_layout.addWidget(btn_conf_ref)
            
            self.exp_table.setCellWidget(row, 10, action_widget)
            
            if is_refund_row:
                if estado == "Reembolsado":
                    total -= importe
            elif estado != "Cancelado":
                total += importe
                
        total = max(0.0, round(total, 2))
            
        fin_sum = self.db.get_financial_refund_summary(s_date, e_date)
        self.lbl_eff_paid.setText(f"💵 Efectivamente Pagado: ${fin_sum['effectively_paid']:,.2f}")
        self.lbl_pending_refund.setText(f"⏳ Pendiente de Reembolso (No recibido): ${fin_sum['pending_refund']:,.2f}")
        self.lbl_refunded_money.setText(f"✅ Dinero Reembolsado: ${fin_sum['refunded_money']:,.2f}")
        self.lbl_total_exp.setText(f"📊 Total en Vista: ${total:,.2f}")

    def confirm_refund_action(self, refund_id):
        reply = QMessageBox.question(
            self, "Confirmar Devolución de Reembolso",
            "¿Confirma que el dinero de este reembolso ya fue efectivamente devuelto por el proveedor?\n\n"
            "El estado cambiará de 'Pendiente de reembolso' a 'Reembolsado'.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            ok, msg = self.db.confirm_purchase_refund(refund_id)
            if ok:
                QMessageBox.information(self, "Reembolso Confirmado", msg)
                self.load_expenses()
                if hasattr(self, 'refunds_table'):
                    self.load_refunds_traceability()
                if hasattr(self, 'main_window') and self.main_window:
                    self.main_window.update_dashboard_data()
            else:
                QMessageBox.warning(self, "Aviso", msg)

    def load_debts(self):
        filter_status = "Pendientes"
        if hasattr(self, 'debt_filter_combo') and self.debt_filter_combo:
            choice = self.debt_filter_combo.currentText()
            if choice == "Pendientes":
                filter_status = "Pendientes"
            elif choice == "Pendiente":
                filter_status = "Pendiente"
            elif choice == "Pago parcial":
                filter_status = "Pago parcial"
            elif choice == "Pagadas":
                filter_status = "Pagado"
            elif choice == "Cancelado":
                filter_status = "Cancelado"
            elif choice == "Todas":
                filter_status = None
        
        debts = self.db.get_accounts_payable(filter_status)
        self.debt_table.setRowCount(0)
        
        # Calcular total pendiente general neto (descontando abonos globales a tarjetas)
        total_pending = self.db.get_investment_owed_data()
        global_cc_paid = self.db.get_total_credit_card_global_payments()
        if hasattr(self, 'lbl_total_debts') and self.lbl_total_debts:
            if global_cc_paid > 0.005:
                self.lbl_total_debts.setText(
                    f"Deuda Pendiente Total: ${total_pending:,.2f}  (Abonos globales a tarjetas: -${global_cc_paid:,.2f})"
                )
            else:
                self.lbl_total_debts.setText(f"Deuda Pendiente Total: ${total_pending:,.2f}")
            
        import re

        for debt in debts:
            row = self.debt_table.rowCount()
            self.debt_table.insertRow(row)
            
            d_id = debt[0]
            prov_name = str(debt[1]) if len(debt) > 1 and debt[1] else "N/A"
            concepto = str(debt[2]) if len(debt) > 2 and debt[2] else ""
            tot_amt = float(debt[3]) if len(debt) > 3 and debt[3] is not None else 0.0
            amt_paid = float(debt[4]) if len(debt) > 4 and debt[4] is not None else 0.0
            due_date_str = str(debt[5]) if len(debt) > 5 and debt[5] else ""
            status_str = str(debt[6]) if len(debt) > 6 and debt[6] else "Pendiente"
            pm = str(debt[7]) if len(debt) > 7 and debt[7] else "N/A"
            card = str(debt[8]) if len(debt) > 8 and debt[8] else "N/A"
            shipping = float(debt[9]) if len(debt) > 9 and debt[9] is not None else 0.0
            ptype = str(debt[10]) if len(debt) > 10 and debt[10] else "N/A"
            
            subtotal = max(0.0, tot_amt - shipping)
            remaining = 0.0 if status_str in ("Pagado", "Cancelado") else max(0.0, tot_amt - amt_paid)
            
            # 0: Proveedor
            item_prov = QTableWidgetItem(prov_name)
            item_prov.setToolTip(prov_name)
            self.debt_table.setItem(row, 0, item_prov)
            
            # 1: Concepto
            item_concepto = QTableWidgetItem(concepto)
            item_concepto.setToolTip(concepto)
            self.debt_table.setItem(row, 1, item_concepto)
            
            # 2: Medio Pago
            item_pm = QTableWidgetItem(pm)
            item_pm.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.debt_table.setItem(row, 2, item_pm)
            
            # 3: Tarjeta / Banco
            item_card = QTableWidgetItem(card)
            item_card.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.debt_table.setItem(row, 3, item_card)
            
            # 4: Estado (Pendiente | Pago parcial | Pagado | Cancelado)
            item_st = QTableWidgetItem(status_str)
            item_st.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if status_str == "Pagado":
                item_st.setForeground(QColor("#10B981"))
            elif status_str == "Pago parcial":
                item_st.setForeground(QColor("#38BDF8"))
            elif status_str == "Cancelado":
                item_st.setForeground(QColor("#EF4444"))
            else:
                item_st.setForeground(QColor("#F59E0B"))
            self.debt_table.setItem(row, 4, item_st)
            
            # 5: Subtotal
            item_sub = QTableWidgetItem(f"${subtotal:,.2f}")
            item_sub.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.debt_table.setItem(row, 5, item_sub)
            
            # 6: Costo Envío
            item_ship = QTableWidgetItem(f"${shipping:,.2f}")
            item_ship.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.debt_table.setItem(row, 6, item_ship)
            
            # 7: Total
            item_tot = QTableWidgetItem(f"${tot_amt:,.2f}")
            item_tot.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.debt_table.setItem(row, 7, item_tot)
            
            # 8: Pagado
            item_pag = QTableWidgetItem(f"${amt_paid:,.2f}")
            item_pag.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.debt_table.setItem(row, 8, item_pag)
            
            # 9: Restante
            item_rem = QTableWidgetItem(f"${remaining:,.2f}")
            item_rem.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if remaining > 0.005:
                item_rem.setForeground(QColor("#F87171"))
            else:
                item_rem.setForeground(QColor("#34D399"))
            self.debt_table.setItem(row, 9, item_rem)
            
            # 10: Vencimiento
            due_item = QTableWidgetItem(due_date_str if due_date_str else "N/A")
            due_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if due_date_str:
                due_qdate = QDate.fromString(due_date_str, "yyyy-MM-dd")
                if due_qdate.isValid():
                    if remaining > 0.005:
                        days_to_due = QDate.currentDate().daysTo(due_qdate)
                        if days_to_due < 0:
                            due_item.setForeground(QColor("#EF4444"))
                            due_item.setToolTip(f"¡Vencida hace {abs(days_to_due)} días!")
                        elif days_to_due <= 5:
                            due_item.setForeground(QColor("#F59E0B"))
                            due_item.setToolTip(f"Por vencer en {days_to_due} días")
                        else:
                            due_item.setForeground(QColor("#94A3B8"))
                            due_item.setToolTip(f"Vence el {due_date_str}")
                    else:
                        due_item.setForeground(QColor("#64748B"))
                        due_item.setToolTip("Cuenta liquidada o cancelada")
            self.debt_table.setItem(row, 10, due_item)

            # 11: Tipo
            item_ptype = QTableWidgetItem(ptype)
            item_ptype.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.debt_table.setItem(row, 11, item_ptype)
            
            # 12: Acciones
            action_widget = QWidget()
            action_widget.setStyleSheet("background: transparent;")
            action_layout = QHBoxLayout(action_widget)
            action_layout.setContentsMargins(4, 2, 4, 2)
            action_layout.setSpacing(4)
            action_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            
            order_id = None
            if "Orden de Compra " in concepto:
                match = re.search(r'Orden de Compra (\d+)', concepto)
                if match:
                    order_id = int(match.group(1))
            
            if remaining > 0.005 and status_str != "Cancelado":
                btn_pay = QPushButton("💳 Pagar")
                btn_pay.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_pay.setFixedHeight(28)
                btn_pay.setToolTip(f"Registrar abono parcial o pago total (Pendiente: ${remaining:,.2f})")
                btn_pay.setStyleSheet("background-color: #10B981; color: white; font-weight: bold; font-size: 8pt; border-radius: 4px; padding: 3px 8px;")
                btn_pay.clicked.connect(lambda checked, d_id=d_id, rem=remaining: self.pay_debt(d_id, rem))
                action_layout.addWidget(btn_pay)

                btn_cancel = QPushButton("✖")
                btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_cancel.setFixedHeight(28)
                btn_cancel.setFixedWidth(28)
                btn_cancel.setToolTip("Cancelar cuenta por pagar (se conserva en historial como Cancelado)")
                btn_cancel.setStyleSheet("background-color: #EF4444; color: white; font-weight: bold; font-size: 8pt; border-radius: 4px;")
                btn_cancel.clicked.connect(lambda checked, d_id=d_id: self.cancel_debt_action(d_id))
                action_layout.addWidget(btn_cancel)
            elif status_str == "Cancelado":
                lbl_canc = QLabel("✖ Cancelado")
                lbl_canc.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl_canc.setFixedHeight(26)
                lbl_canc.setStyleSheet("color: #EF4444; font-weight: bold; font-size: 8pt; border: 1px solid #EF4444; border-radius: 4px; padding: 2px 6px;")
                action_layout.addWidget(lbl_canc)
            else:
                lbl_paid = QLabel("✓ Pagado")
                lbl_paid.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl_paid.setFixedHeight(26)
                lbl_paid.setStyleSheet("color: #34D399; font-weight: bold; font-size: 8pt; border: 1px solid #10B981; border-radius: 4px; padding: 2px 6px;")
                action_layout.addWidget(lbl_paid)
                
            if order_id:
                btn_detail = QPushButton("🔍 Detalle")
                btn_detail.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_detail.setFixedHeight(28)
                btn_detail.setStyleSheet("background-color: #0284C7; color: white; font-weight: bold; font-size: 8pt; border-radius: 4px; padding: 3px 8px;")
                btn_detail.clicked.connect(lambda checked, oid=order_id: self.show_purchase_detail(oid))
                action_layout.addWidget(btn_detail)
            
            self.debt_table.setCellWidget(row, 12, action_widget)

    def cancel_debt_action(self, account_id):
        reply = QMessageBox.question(
            self, "Cancelar Cuenta por Pagar",
            "¿Está seguro de marcar esta cuenta por pagar como 'Cancelado'?\n\n"
            "Dejará de aparecer en cuentas pendientes pero se conservará en el historial financiero.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            if self.db.cancel_account_payable(account_id, "Cancelado por usuario"):
                self.load_debts()
                self.load_expenses()
                if hasattr(self, 'main_window') and self.main_window:
                    self.main_window.update_dashboard_data()

    def open_new_expense(self):
        dlg = NewExpenseDialog(self.db, self)
        if dlg.exec():
            self.load_expenses()
            if hasattr(self, 'main_window') and self.main_window:
                self.main_window.update_dashboard_data()

    def open_new_debt(self):
        dlg = NewDebtDialog(self.db, self)
        if dlg.exec():
            self.load_debts()
            self.load_expenses()
            if hasattr(self, 'main_window') and self.main_window:
                self.main_window.update_dashboard_data()

    def pay_debt(self, account_id, remaining):
        dlg = PayDebtDialog(self.db, account_id, remaining, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.load_debts()
            self.load_expenses()
            if hasattr(self, 'main_window') and self.main_window:
                self.main_window.update_dashboard_data()
                if hasattr(self.main_window, 'update_caja_view'):
                    self.main_window.update_caja_view()
                if hasattr(self.main_window, 'update_global_caja_status'):
                    self.main_window.update_global_caja_status()

    def setup_cards_tab(self):
        layout = QVBoxLayout(self.tab_cards)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        # Barra superior de acciones y resumen global de tarjetas
        top_card = ui.Card()
        top_l = QHBoxLayout(top_card)
        top_l.setContentsMargins(14, 10, 14, 10)
        top_l.setSpacing(12)

        self.lbl_cards_total_debt = QLabel("Deuda Total en Tarjetas: $0.00")
        self.lbl_cards_total_debt.setStyleSheet("font-weight: bold; font-size: 11pt; color: #EF4444;")
        self.lbl_cards_total_paid = QLabel("Total Pagado / Abonado: $0.00")
        self.lbl_cards_total_paid.setStyleSheet("font-weight: bold; font-size: 10.5pt; color: #10B981;")

        self.btn_global_card_pay = ui.PrimaryButton("💳 Registrar Abono a Tarjeta")
        self.btn_global_card_pay.setStyleSheet(
            "background-color: #10B981; color: white; font-weight: bold; padding: 8px 14px; border-radius: 6px;"
        )
        self.btn_global_card_pay.clicked.connect(lambda: self.open_credit_card_payment_dialog())

        self.btn_all_card_payments = ui.PrimaryButton("📜 Historial Global de Abonos")
        self.btn_all_card_payments.setObjectName("Secondary")
        self.btn_all_card_payments.clicked.connect(self.open_all_card_payments_history)

        top_l.addWidget(self.lbl_cards_total_debt)
        top_l.addWidget(self.lbl_cards_total_paid)
        top_l.addStretch()
        top_l.addWidget(self.btn_global_card_pay)
        top_l.addWidget(self.btn_all_card_payments)
        layout.addWidget(top_card)

        self.card_table = QTableWidget()
        self.card_table.setColumnCount(11)
        self.card_table.setHorizontalHeaderLabels([
            "Tarjeta", "Banco", "Term.", "Límite", "Corte", "Día Pago",
            "Total Gastado", "Deuda Pend.", "Ya Pagado", "Compras", "Acciones"
        ])
        self.card_table.setAlternatingRowColors(True)
        self.card_table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        self.card_table.verticalHeader().setDefaultSectionSize(46)
        self.card_table.verticalHeader().setVisible(False)
        hdr_c = self.card_table.horizontalHeader()
        hdr_c.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hdr_c.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.card_table.setColumnWidth(1, 120)
        self.card_table.setColumnWidth(2, 65)
        self.card_table.setColumnWidth(3, 100)
        self.card_table.setColumnWidth(4, 60)
        self.card_table.setColumnWidth(5, 70)
        self.card_table.setColumnWidth(6, 110)
        self.card_table.setColumnWidth(7, 110)
        self.card_table.setColumnWidth(8, 110)
        self.card_table.setColumnWidth(9, 70)
        self.card_table.setColumnWidth(10, 225)
        layout.addWidget(self.card_table, 1)

    def load_cards_summary(self):
        summaries = self.db.get_credit_card_summaries()
        self.card_table.setRowCount(0)

        sum_debt = 0.0
        sum_paid = 0.0
        for c_id, name, bank, last_digits, limit, cut_day, pay_day, total_gastado, total_pendiente, total_pagado, num_purchases in summaries:
            row = self.card_table.rowCount()
            self.card_table.insertRow(row)
            sum_debt += float(total_pendiente or 0.0)
            sum_paid += float(total_pagado or 0.0)
            
            self.card_table.setItem(row, 0, QTableWidgetItem(name))
            self.card_table.setItem(row, 1, QTableWidgetItem(str(bank) if bank else ""))
            self.card_table.setItem(row, 2, QTableWidgetItem(str(last_digits) if last_digits else ""))
            self.card_table.setItem(row, 3, QTableWidgetItem(f"${limit:,.2f}" if limit else "$0.00"))
            self.card_table.setItem(row, 4, QTableWidgetItem(str(cut_day) if cut_day else "N/A"))
            self.card_table.setItem(row, 5, QTableWidgetItem(str(pay_day) if pay_day else "N/A"))
            
            it_gast = QTableWidgetItem(f"${total_gastado:,.2f}")
            it_gast.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.card_table.setItem(row, 6, it_gast)
            
            item_debt = QTableWidgetItem(f"${total_pendiente:,.2f}")
            item_debt.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if total_pendiente > 0.005:
                item_debt.setForeground(QColor("#EF4444"))
            else:
                item_debt.setForeground(QColor("#10B981"))
            self.card_table.setItem(row, 7, item_debt)
            
            item_pagado = QTableWidgetItem(f"${total_pagado:,.2f}")
            item_pagado.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item_pagado.setForeground(QColor("#10B981"))
            self.card_table.setItem(row, 8, item_pagado)
            
            it_num = QTableWidgetItem(str(num_purchases))
            it_num.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.card_table.setItem(row, 9, it_num)
            
            action_widget = QWidget()
            action_widget.setStyleSheet("background: transparent;")
            action_layout = QHBoxLayout(action_widget)
            action_layout.setContentsMargins(4, 3, 4, 3)
            action_layout.setSpacing(6)

            btn_pay_card = QPushButton("💳 Abonar")
            btn_pay_card.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_pay_card.setFixedHeight(30)
            if total_pendiente > 0.005:
                btn_pay_card.setStyleSheet(
                    "background-color: #10B981; color: white; font-weight: bold; font-size: 8.5pt; border-radius: 4px; padding: 3px 10px;"
                )
                btn_pay_card.clicked.connect(lambda checked, cid=c_id: self.open_credit_card_payment_dialog(preselect_card_id=cid))
            else:
                btn_pay_card.setEnabled(False)
                btn_pay_card.setStyleSheet(
                    "background-color: #64748B; color: #CBD5E1; font-size: 8.5pt; border-radius: 4px; padding: 3px 10px;"
                )

            btn_history = QPushButton("📋 Historial")
            btn_history.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_history.setFixedHeight(30)
            btn_history.setStyleSheet(
                "background-color: #0284C7; color: white; font-weight: bold; font-size: 8.5pt; border-radius: 4px; padding: 3px 10px;"
            )
            btn_history.clicked.connect(lambda checked, cid=c_id, cname=name: self.open_card_history(cid, cname))

            action_layout.addWidget(btn_pay_card)
            action_layout.addWidget(btn_history)
            self.card_table.setCellWidget(row, 10, action_widget)

        if hasattr(self, "lbl_cards_total_debt"):
            self.lbl_cards_total_debt.setText(f"Deuda Total en Tarjetas: ${sum_debt:,.2f}")
        if hasattr(self, "lbl_cards_total_paid"):
            self.lbl_cards_total_paid.setText(f"Total Pagado / Abonado: ${sum_paid:,.2f}")

    def open_credit_card_payment_dialog(self, preselect_card_id=None):
        dlg = CreditCardPaymentDialog(self.db, preselect_card_id=preselect_card_id, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.load_data()
            if hasattr(self, 'main_window') and self.main_window:
                self.main_window.update_dashboard_data()
                if hasattr(self.main_window, 'update_caja_view'):
                    self.main_window.update_caja_view()
                if hasattr(self.main_window, 'update_global_caja_status'):
                    self.main_window.update_global_caja_status()

    def open_all_card_payments_history(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("📜 Historial Global de Abonos a Tarjetas de Crédito")
        dlg.resize(980, 520)
        dlg.setStyleSheet(ui.STYLE_SHEET)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        lbl_t = ui.QLabel("📜 Historial de Abonos y Pagos a Tarjetas de Crédito")
        lbl_t.setObjectName("Title")
        layout.addWidget(lbl_t)

        table = QTableWidget(0, 7)
        table.setHorizontalHeaderLabels(["Folio", "Fecha / Hora", "Tarjeta", "Banco / Term.", "Importe Abonado", "Medio Pago", "Referencia / Notas"])
        table.setAlternatingRowColors(True)
        table.verticalHeader().setDefaultSectionSize(38)
        table.verticalHeader().setVisible(False)
        hdr = table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        table.setColumnWidth(0, 75)
        table.setColumnWidth(1, 145)
        table.setColumnWidth(2, 150)
        table.setColumnWidth(3, 130)
        table.setColumnWidth(4, 125)
        table.setColumnWidth(5, 115)
        layout.addWidget(table, 1)

        payments = self.db.get_credit_card_payments()
        total_sum = 0.0
        for p in payments:
            pid, pdate, _, cname, cbank, cdig, amt, pm, ref, notes, _ = p
            r = table.rowCount()
            table.insertRow(r)
            total_sum += float(amt or 0.0)
            bank_str = f"{cbank} *{cdig}".strip() if (cbank or cdig) else "-"
            ref_notes = f"{ref} | {notes}".strip(" |") if (ref or notes) else "-"
            vals = [f"PAG-{pid}", str(pdate)[:19], str(cname), bank_str, f"${float(amt or 0.0):,.2f}", str(pm), ref_notes]
            for c_i, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c_i in (0, 1, 5):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                elif c_i == 4:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    it.setForeground(QColor("#10B981"))
                table.setItem(r, c_i, it)

        bottom = QHBoxLayout()
        lbl_sum = ui.QLabel(f"Total Abonado en Historial ({len(payments)} pagos): ${total_sum:,.2f}")
        lbl_sum.setStyleSheet("font-weight: bold; font-size: 11.5pt; color: #10B981;")
        btn_close = ui.PrimaryButton("Cerrar")
        btn_close.clicked.connect(dlg.accept)
        bottom.addWidget(lbl_sum)
        bottom.addStretch()
        bottom.addWidget(btn_close)
        layout.addLayout(bottom)
        dlg.exec()

    def open_card_history(self, card_id, card_name):
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Estado de Cuenta e Historial - {card_name}")
        dlg.resize(1100, 600)
        dlg.setStyleSheet(ui.STYLE_SHEET)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # Tarjeta de resumen de saldo de la tarjeta
        bal = self.db.get_credit_card_balance(card_id) or {}
        bal_card = ui.Card()
        bal_l = QHBoxLayout(bal_card)
        bal_l.setContentsMargins(14, 10, 14, 10)
        lbl_c_tot = QLabel(f"Total Compras: ${bal.get('total_charges', 0.0):,.2f}")
        lbl_c_tot.setStyleSheet("font-weight: bold; font-size: 10.5pt;")
        lbl_c_paid = QLabel(f"Total Pagado / Abonado: ${bal.get('total_paid', 0.0):,.2f}")
        lbl_c_paid.setStyleSheet("font-weight: bold; font-size: 10.5pt; color: #10B981;")
        lbl_c_pend = QLabel(f"SALDO PENDIENTE: ${bal.get('pending_balance', 0.0):,.2f}")
        lbl_c_pend.setStyleSheet("font-weight: bold; font-size: 12pt; color: #EF4444;")

        btn_quick_pay = ui.PrimaryButton("💳 Registrar Abono")
        btn_quick_pay.setStyleSheet("background-color: #10B981; color: white; font-weight: bold; padding: 6px 14px; border-radius: 5px;")
        btn_quick_pay.setEnabled(bal.get("pending_balance", 0.0) > 0.005)
        bal_l.addWidget(lbl_c_tot)
        bal_l.addWidget(lbl_c_paid)
        bal_l.addWidget(lbl_c_pend)
        bal_l.addStretch()
        bal_l.addWidget(btn_quick_pay)
        layout.addWidget(bal_card)

        tabs = QTabWidget()
        tab_purchases = QWidget()
        tab_payments = QWidget()
        tabs.addTab(tab_purchases, "🛒 Compras Cargadas a la Tarjeta")
        tabs.addTab(tab_payments, "💳 Historial de Abonos Realizados")
        layout.addWidget(tabs, 1)

        # Pestaña 1: Compras originales
        p_layout = QVBoxLayout(tab_purchases)
        table = QTableWidget()
        table.setColumnCount(7)
        table.setHorizontalHeaderLabels(["Fecha", "Proveedor", "Concepto", "Importe", "Estado Compra", "Fecha Pago Ind.", "Acciones"])
        table.setAlternatingRowColors(True)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        table.verticalHeader().setDefaultSectionSize(42)
        table.verticalHeader().setVisible(False)
        p_layout.addWidget(table)

        # Pestaña 2: Abonos globales realizados a esta tarjeta
        pay_layout = QVBoxLayout(tab_payments)
        pay_table = QTableWidget(0, 6)
        pay_table.setHorizontalHeaderLabels(["Folio", "Fecha / Hora", "Importe Abonado", "Método Pago", "Referencia", "Observaciones"])
        pay_table.setAlternatingRowColors(True)
        pay_table.verticalHeader().setDefaultSectionSize(40)
        pay_table.verticalHeader().setVisible(False)
        hdr_p = pay_table.horizontalHeader()
        hdr_p.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hdr_p.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        pay_table.setColumnWidth(0, 80)
        pay_table.setColumnWidth(1, 155)
        pay_table.setColumnWidth(2, 130)
        pay_table.setColumnWidth(3, 130)
        pay_table.setColumnWidth(4, 140)
        pay_layout.addWidget(pay_table)

        def populate_history():
            b_now = self.db.get_credit_card_balance(card_id) or {}
            lbl_c_tot.setText(f"Total Compras: ${b_now.get('total_charges', 0.0):,.2f}")
            lbl_c_paid.setText(f"Total Pagado / Abonado: ${b_now.get('total_paid', 0.0):,.2f}")
            lbl_c_pend.setText(f"SALDO PENDIENTE: ${b_now.get('pending_balance', 0.0):,.2f}")
            btn_quick_pay.setEnabled(b_now.get("pending_balance", 0.0) > 0.005)

            purchases = self.db.get_card_purchases(card_id)
            table.setRowCount(0)
            for p in purchases:
                row = table.rowCount()
                table.insertRow(row)
                table.setItem(row, 0, QTableWidgetItem(str(p[0])[:10] if p[0] else ""))
                table.setItem(row, 1, QTableWidgetItem(str(p[1])))
                concepto = str(p[2])
                table.setItem(row, 2, QTableWidgetItem(concepto))
                table.setItem(row, 3, QTableWidgetItem(f"${p[3]:,.2f}"))
                table.setItem(row, 4, QTableWidgetItem(str(p[4])))
                table.setItem(row, 5, QTableWidgetItem(str(p[5])[:10] if p[5] else "N/A"))

                action_widget = QWidget()
                action_layout = QHBoxLayout(action_widget)
                action_layout.setContentsMargins(4, 4, 4, 4)
                action_layout.setSpacing(4)
                if "Orden de Compra " in concepto:
                    import re
                    match = re.search(r'Orden de Compra (\d+)', concepto)
                    if match:
                        order_id = int(match.group(1))
                        btn_detail = ui.PrimaryButton("Detalle")
                        btn_detail.clicked.connect(lambda checked, oid=order_id: self.show_purchase_detail(oid))
                        action_layout.addWidget(btn_detail)
                table.setCellWidget(row, 6, action_widget)

            pays = self.db.get_credit_card_payments(card_id=card_id)
            pay_table.setRowCount(0)
            for pay in pays:
                pid, pdate, _, _, _, _, amt, pm, ref, notes, _ = pay
                r = pay_table.rowCount()
                pay_table.insertRow(r)
                vals = [f"PAG-{pid}", str(pdate)[:19], f"${float(amt or 0.0):,.2f}", str(pm), str(ref or "-"), str(notes or "-")]
                for c_i, v in enumerate(vals):
                    it = QTableWidgetItem(v)
                    if c_i in (0, 1, 3):
                        it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    elif c_i == 2:
                        it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                        it.setForeground(QColor("#10B981"))
                    pay_table.setItem(r, c_i, it)

        def do_quick_pay():
            self.open_credit_card_payment_dialog(preselect_card_id=card_id)
            populate_history()

        btn_quick_pay.clicked.connect(do_quick_pay)
        populate_history()

        btn_close = ui.PrimaryButton("Cerrar")
        btn_close.clicked.connect(dlg.accept)
        layout.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

        dlg.exec()
        self.load_data()
        if hasattr(self, 'main_window') and self.main_window:
            self.main_window.update_dashboard_data()

    def show_purchase_detail(self, order_id):
        try:
            from purchases_tab import PurchaseOrderDetailDialog
            order = self.db.get_purchase_order_by_id(order_id)
            order_num = order[1] if order and order[1] else f"PO-{order_id}"
            dlg = PurchaseOrderDetailDialog(self.db, order_id, order_num, self)
            dlg.exec()
            self.load_data()
            if hasattr(self, 'main_window') and self.main_window:
                self.main_window.load_inventory_data()
                self.main_window.update_dashboard_data()
        except Exception:
            dlg = PurchaseDetailDialog(self.db, order_id, self)
            dlg.exec()

    def setup_refunds_tab(self):
        layout = QVBoxLayout(self.tab_refunds)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        # Barra superior de filtros de trazabilidad en 2 filas limpias (evita encimado en pantallas medianas)
        filter_card = ui.Card()
        filter_vbox = QVBoxLayout(filter_card)
        filter_vbox.setContentsMargins(14, 10, 14, 10)
        filter_vbox.setSpacing(8)

        row1 = QHBoxLayout()
        row1.setSpacing(10)
        lbl_title = QLabel("🔎 Trazabilidad de Devoluciones y Reembolsos (Compras Físicas y En Línea)")
        lbl_title.setStyleSheet("font-weight: bold; color: #0284C7; font-size: 10.5pt;")

        btn_refresh_ref = ui.PrimaryButton("🔄 Actualizar")
        btn_refresh_ref.setMinimumHeight(34)
        btn_refresh_ref.clicked.connect(self.load_refunds_traceability)

        self.btn_export_refunds_excel = QPushButton("📊 Exportar a Excel")
        self.btn_export_refunds_excel.setMinimumHeight(34)
        self.btn_export_refunds_excel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_refunds_excel.setStyleSheet(
            "background-color: #10B981; color: white; font-weight: bold; padding: 6px 14px; border-radius: 5px;"
        )
        self.btn_export_refunds_excel.clicked.connect(lambda: self.export_refunds_excel())

        row1.addWidget(lbl_title, 1)
        row1.addWidget(btn_refresh_ref)
        row1.addWidget(self.btn_export_refunds_excel)
        filter_vbox.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(10)
        lbl_type = QLabel("Modalidad:")
        self.ref_filter_type = QComboBox()
        self.ref_filter_type.setMinimumHeight(32)
        self.ref_filter_type.setMinimumWidth(110)
        self.ref_filter_type.addItems(["Todas", "Física", "En Línea"])
        self.ref_filter_type.currentIndexChanged.connect(self.load_refunds_traceability)

        lbl_status = QLabel("Estado:")
        self.ref_filter_status = QComboBox()
        self.ref_filter_status.setMinimumHeight(32)
        self.ref_filter_status.setMinimumWidth(175)
        self.ref_filter_status.addItems(["Todos", "Pendiente de reembolso", "Reembolsado", "Aplicado a deuda"])
        self.ref_filter_status.currentIndexChanged.connect(self.load_refunds_traceability)

        self.ref_search_input = QLineEdit()
        self.ref_search_input.setMinimumHeight(32)
        self.ref_search_input.setPlaceholderText("Buscar por Folio, Orden #, SKU, Producto o Proveedor...")
        self.ref_search_input.setMinimumWidth(220)
        self.ref_search_input.textChanged.connect(self.load_refunds_traceability)

        row2.addWidget(lbl_type)
        row2.addWidget(self.ref_filter_type)
        row2.addWidget(lbl_status)
        row2.addWidget(self.ref_filter_status)
        row2.addWidget(self.ref_search_input, 1)
        filter_vbox.addLayout(row2)
        layout.addWidget(filter_card)

        # Barra de indicadores de resumen de devoluciones en cuadrícula 2x2 (sin colisión de textos)
        kpi_frame = ui.Card()
        kpi_grid = QGridLayout(kpi_frame)
        kpi_grid.setContentsMargins(14, 10, 14, 10)
        kpi_grid.setHorizontalSpacing(20)
        kpi_grid.setVerticalSpacing(6)
        self.lbl_ref_total_fisica = QLabel("🏪 Devuelto Compras Físicas: $0.00")
        self.lbl_ref_total_fisica.setStyleSheet("font-weight: bold; color: #0284C7; font-size: 10pt;")
        self.lbl_ref_total_online = QLabel("🌐 Devuelto Compras En Línea: $0.00")
        self.lbl_ref_total_online.setStyleSheet("font-weight: bold; color: #9333EA; font-size: 10pt;")
        self.lbl_ref_kpi_pending = QLabel("⏳ Por Cobrar (Pendiente): $0.00")
        self.lbl_ref_kpi_pending.setStyleSheet("font-weight: bold; color: #D97706; font-size: 10pt;")
        self.lbl_ref_kpi_recovered = QLabel("✅ Recuperado / Descontado: $0.00")
        self.lbl_ref_kpi_recovered.setStyleSheet("font-weight: bold; color: #059669; font-size: 10pt;")

        kpi_grid.addWidget(self.lbl_ref_total_fisica, 0, 0)
        kpi_grid.addWidget(self.lbl_ref_total_online, 0, 1)
        kpi_grid.addWidget(self.lbl_ref_kpi_pending, 1, 0)
        kpi_grid.addWidget(self.lbl_ref_kpi_recovered, 1, 1)
        layout.addWidget(kpi_frame)

        # Tabla de Trazabilidad de Devoluciones y Reembolsos (11 columnas con anchos legibles y scroll horizontal fluido)
        self.refunds_table = QTableWidget(0, 11)
        self.refunds_table.setHorizontalHeaderLabels([
            "Folio", "Fecha Registro", "Orden Compra", "Modalidad", "Proveedor",
            "SKU / Producto Devuelto", "Cant. Est.", "Monto ($)", "Estado Financiero",
            "Motivo / Confirmación", "Acciones"
        ])
        self.refunds_table.setAlternatingRowColors(True)
        self.refunds_table.setWordWrap(False)
        self.refunds_table.verticalHeader().setDefaultSectionSize(44)
        self.refunds_table.verticalHeader().setVisible(False)
        self.refunds_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.refunds_table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        self.refunds_table.setMinimumHeight(260)

        header_r = self.refunds_table.horizontalHeader()
        header_r.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header_r.setStretchLastSection(False)
        self.refunds_table.setColumnWidth(0, 75)   # Folio
        self.refunds_table.setColumnWidth(1, 120)  # Fecha Registro
        self.refunds_table.setColumnWidth(2, 115)  # Orden Compra
        self.refunds_table.setColumnWidth(3, 100)  # Modalidad
        self.refunds_table.setColumnWidth(4, 145)  # Proveedor
        self.refunds_table.setColumnWidth(5, 250)  # SKU / Producto Devuelto (siempre visible y legible)
        self.refunds_table.setColumnWidth(6, 75)   # Cant. Est.
        self.refunds_table.setColumnWidth(7, 105)  # Monto ($)
        self.refunds_table.setColumnWidth(8, 175)  # Estado Financiero
        self.refunds_table.setColumnWidth(9, 210)  # Motivo / Confirmación
        self.refunds_table.setColumnWidth(10, 235) # Acciones
        layout.addWidget(self.refunds_table, 1)

        self.load_refunds_traceability()

    def load_refunds_traceability(self):
        if not hasattr(self, 'refunds_table'):
            return
        st_filter = self.ref_filter_status.currentText() if hasattr(self, 'ref_filter_status') else "Todos"
        tp_filter = self.ref_filter_type.currentText() if hasattr(self, 'ref_filter_type') else "Todas"
        q_text = self.ref_search_input.text().strip().lower() if hasattr(self, 'ref_search_input') else ""

        rows = self.db.get_purchase_refunds(status=st_filter, purchase_type=tp_filter)
        self.refunds_table.setRowCount(0)

        tot_fisica = 0.0
        tot_online = 0.0
        tot_pending = 0.0
        tot_recovered = 0.0

        for r in rows:
            ref_id = r[0]
            order_id = r[1]
            order_num = r[2] or f"PO-{order_id}"
            supplier = r[3] or "Proveedor"
            sku = r[4] or ""
            prod_name = r[5] or "Artículo"
            amount = float(r[6] or 0.0)
            status = r[7] or "Pendiente de reembolso"
            method = r[8] or ""
            notes = r[11] or ""
            created_at = str(r[12] or "")[:16]
            confirmed_at = str(r[13] or "")[:16] if r[13] else ""
            ptype = r[14] if len(r) > 14 and r[14] else "Física"
            unit_cost = float(r[15] or 0.0) if len(r) > 15 else 0.0

            prod_display = f"{sku} - {prod_name}" if sku else prod_name
            if q_text:
                haystack = f"ref-{ref_id} {order_num} {supplier} {prod_display} {notes} {ptype}".lower()
                if q_text not in haystack:
                    continue

            if ptype == "En Línea":
                tot_online += amount
            else:
                tot_fisica += amount

            if status == "Pendiente de reembolso":
                tot_pending += amount
            elif status in ("Reembolsado", "Aplicado a deuda"):
                tot_recovered += amount

            est_qty = int(round(amount / unit_cost)) if unit_cost > 0 else "-"

            row_idx = self.refunds_table.rowCount()
            self.refunds_table.insertRow(row_idx)

            it_id = QTableWidgetItem(f"REF-{ref_id}")
            it_id.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.refunds_table.setItem(row_idx, 0, it_id)

            it_date = QTableWidgetItem(created_at)
            it_date.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.refunds_table.setItem(row_idx, 1, it_date)

            it_ord = QTableWidgetItem(str(order_num))
            it_ord.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.refunds_table.setItem(row_idx, 2, it_ord)

            badge_type = f"🌐 {ptype}" if ptype == "En Línea" else f"🏪 {ptype}"
            it_type = QTableWidgetItem(badge_type)
            it_type.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it_type.setForeground(QColor("#A855F7") if ptype == "En Línea" else QColor("#38BDF8"))
            self.refunds_table.setItem(row_idx, 3, it_type)

            it_sup = QTableWidgetItem(str(supplier))
            it_sup.setToolTip(str(supplier))
            self.refunds_table.setItem(row_idx, 4, it_sup)

            it_prod = QTableWidgetItem(prod_display)
            it_prod.setToolTip(prod_display)
            self.refunds_table.setItem(row_idx, 5, it_prod)

            it_qty = QTableWidgetItem(str(est_qty))
            it_qty.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.refunds_table.setItem(row_idx, 6, it_qty)

            it_amt = QTableWidgetItem(f"${amount:,.2f}")
            it_amt.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            it_amt.setForeground(QColor("#10B981") if status != "Pendiente de reembolso" else QColor("#F59E0B"))
            self.refunds_table.setItem(row_idx, 7, it_amt)

            it_st = QTableWidgetItem(f"{status} ({method})" if method else status)
            it_st.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if status in ("Reembolsado", "Aplicado a deuda"):
                it_st.setForeground(QColor("#10B981"))
            else:
                it_st.setForeground(QColor("#F59E0B"))
            self.refunds_table.setItem(row_idx, 8, it_st)

            obs_text = notes
            if confirmed_at:
                obs_text = f"{obs_text} | Confirmado: {confirmed_at}".strip(" |")
            it_obs = QTableWidgetItem(obs_text or "-")
            it_obs.setToolTip(obs_text or "-")
            self.refunds_table.setItem(row_idx, 9, it_obs)

            act_w = QWidget()
            act_l = QHBoxLayout(act_w)
            act_l.setContentsMargins(4, 2, 4, 2)
            act_l.setSpacing(4)

            if order_id:
                btn_ord = QPushButton("👁️ Ver Orden")
                btn_ord.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_ord.setStyleSheet("background-color: #0284C7; color: white; padding: 4px 8px; font-size: 8.5pt; font-weight: bold; border-radius: 4px;")
                btn_ord.clicked.connect(lambda checked, oid=order_id: self.show_purchase_detail(oid))
                act_l.addWidget(btn_ord)

            if status == "Pendiente de reembolso":
                btn_conf = QPushButton("✓ Confirmar")
                btn_conf.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_conf.setToolTip("Confirmar que el proveedor ya devolvió el dinero")
                btn_conf.setStyleSheet("background-color: #10B981; color: white; padding: 4px 8px; font-size: 8.5pt; font-weight: bold; border-radius: 4px;")
                btn_conf.clicked.connect(lambda checked, rid=ref_id: self.confirm_refund_action(rid))
                act_l.addWidget(btn_conf)

            self.refunds_table.setCellWidget(row_idx, 10, act_w)

        self.lbl_ref_total_fisica.setText(f"🏪 Devuelto Compras Físicas: ${tot_fisica:,.2f}")
        self.lbl_ref_total_online.setText(f"🌐 Devuelto Compras En Línea: ${tot_online:,.2f}")
        self.lbl_ref_kpi_pending.setText(f"⏳ Por Cobrar (Pendiente): ${tot_pending:,.2f}")
        self.lbl_ref_kpi_recovered.setText(f"✅ Recuperado / Descontado: ${tot_recovered:,.2f}")

    def setup_inventory_val_tab(self):
        layout = QVBoxLayout(self.tab_inventory_val)
        
        info_label = ui.QLabel(
            "Reporte de Inversión de Inventario: Muestra todos los productos existentes, "
            "su valoración real por lotes FIFO / costos de compra y alerta aquellos sin costo registrado."
        )
        info_label.setStyleSheet("color: #94A3B8; font-style: italic; margin-bottom: 10px;")
        layout.addWidget(info_label)
        
        self.val_table = QTableWidget(0, 7)
        self.val_table.setHorizontalHeaderLabels([
            "SKU", "Producto", "Lotes / Origen", "Existencia Actual", "Costo Unit. Real", "Valor Total Inversión", "Estado Costo"
        ])
        self.val_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.val_table)
        
        totals_layout = QHBoxLayout()
        self.lbl_missing_cost_info = ui.QLabel("")
        self.lbl_missing_cost_info.setStyleSheet("font-size: 13px; font-weight: bold; color: #F59E0B;")
        totals_layout.addWidget(self.lbl_missing_cost_info)
        totals_layout.addStretch()
        self.lbl_total_inv = ui.QLabel("Valor Total de Inventario: $0.00")
        self.lbl_total_inv.setStyleSheet("font-size: 16px; font-weight: bold; color: #10B981;")
        totals_layout.addWidget(self.lbl_total_inv)
        
        layout.addLayout(totals_layout)
        
        val_btn_row = QHBoxLayout()
        val_btn_row.addStretch()
        self.btn_export_val_excel = QPushButton("📊 Exportar a Excel")
        self.btn_export_val_excel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_val_excel.setStyleSheet(
            "background-color: #10B981; color: white; font-weight: bold; padding: 8px 16px; border-radius: 5px;"
        )
        self.btn_export_val_excel.clicked.connect(lambda: self.export_valuation_excel())
        btn_refresh = ui.PrimaryButton("Actualizar Valores")
        btn_refresh.clicked.connect(self.load_inventory_valuation)
        val_btn_row.addWidget(self.btn_export_val_excel)
        val_btn_row.addWidget(btn_refresh)
        layout.addLayout(val_btn_row)
        
        # Cargar datos iniciales
        self.load_inventory_valuation()

    def load_inventory_valuation(self):
        self.val_table.setRowCount(0)
        report = self.db.get_inventory_investment_report()
        
        total_valuation = 0.0
        missing_count = 0
        
        for item in report:
            row = self.val_table.rowCount()
            self.val_table.insertRow(row)
            
            sku = item['sku']
            name = item['name']
            stock = item['current_stock']
            batch_qty = item['batch_qty']
            has_cost = item['has_cost']
            unit_cost = item['effective_unit_cost']
            val = item['total_investment']
            source = item['cost_source']

            self.val_table.setItem(row, 0, QTableWidgetItem(str(sku)))
            self.val_table.setItem(row, 1, QTableWidgetItem(str(name)))
            self.val_table.setItem(row, 2, QTableWidgetItem(f"{source} (Lotes: {batch_qty})"))
            self.val_table.setItem(row, 3, QTableWidgetItem(str(stock)))
            
            if has_cost and unit_cost is not None:
                self.val_table.setItem(row, 4, QTableWidgetItem(f"${unit_cost:,.2f}"))
                item_val = QTableWidgetItem(f"${val:,.2f}")
                item_val.setForeground(QColor("#10B981"))
                self.val_table.setItem(row, 5, item_val)
                item_status = QTableWidgetItem("✅ Costo Verificado")
                item_status.setForeground(QColor("#10B981"))
                self.val_table.setItem(row, 6, item_status)
                if stock > 0:
                    total_valuation += val
            else:
                missing_count += 1
                item_c = QTableWidgetItem("⚠️ Sin costo registrado")
                item_c.setForeground(QColor("#F59E0B"))
                self.val_table.setItem(row, 4, item_c)
                item_v = QTableWidgetItem("Sin costo")
                item_v.setForeground(QColor("#F59E0B"))
                self.val_table.setItem(row, 5, item_v)
                item_st = QTableWidgetItem("⚠️ Sin costo registrado")
                item_st.setForeground(QColor("#F59E0B"))
                self.val_table.setItem(row, 6, item_st)
                
        if missing_count > 0:
            self.lbl_missing_cost_info.setText(f"⚠️ {missing_count} producto(s) sin costo registrado")
        else:
            self.lbl_missing_cost_info.setText("")
        self.lbl_total_inv.setText(f"Valor Total de Inventario: ${total_valuation:,.2f}")

    def export_table_to_excel(self, table_widget, default_filename, sheet_name, file_path=None):
        """Exporta los datos visibles de cualquier tabla de Finanzas a un archivo Excel (.xlsx)."""
        try:
            import pandas as pd
            from PyQt6.QtWidgets import QFileDialog
            if not file_path:
                file_path, _ = QFileDialog.getSaveFileName(
                    self, "Exportar a Excel", default_filename, "Excel Files (*.xlsx);;All Files (*)"
                )
            if not file_path:
                return False

            col_count = table_widget.columnCount()
            headers = []
            valid_cols = []
            for c in range(col_count):
                h_item = table_widget.horizontalHeaderItem(c)
                h_text = h_item.text() if h_item else f"Col_{c}"
                if h_text.lower() in ("acciones", "acción"):
                    continue
                headers.append(h_text)
                valid_cols.append(c)

            rows_data = []
            for r in range(table_widget.rowCount()):
                if table_widget.isRowHidden(r):
                    continue
                row_dict = {}
                for h_name, c_idx in zip(headers, valid_cols):
                    it = table_widget.item(r, c_idx)
                    cell_txt = it.text() if it else ""
                    if isinstance(cell_txt, str) and cell_txt.startswith(("=", "+", "@")):
                        cell_txt = "'" + cell_txt
                    row_dict[h_name] = cell_txt
                rows_data.append(row_dict)

            df = pd.DataFrame(rows_data, columns=headers)
            with pd.ExcelWriter(file_path, engine="openpyxl") as writer:
                df.to_excel(writer, sheet_name=sheet_name[:31], index=False)

            QMessageBox.information(self, "Exportación Exitosa", f"Archivo exportado correctamente en:\n{file_path}")
            return True
        except Exception as e:
            QMessageBox.critical(self, "Error al Exportar", f"No se pudo exportar a Excel:\n{e}")
            return False

    def export_expenses_excel(self, file_path=None):
        return self.export_table_to_excel(self.exp_table, "Historial_Gastos_Finanzas.xlsx", "Historial_Gastos", file_path=file_path)

    def export_debts_excel(self, file_path=None):
        return self.export_table_to_excel(self.debt_table, "Cuentas_Por_Pagar.xlsx", "Cuentas_Por_Pagar", file_path=file_path)

    def export_refunds_excel(self, file_path=None):
        return self.export_table_to_excel(self.refunds_table, "Devoluciones_y_Reembolsos.xlsx", "Devoluciones", file_path=file_path)

    def export_valuation_excel(self, file_path=None):
        return self.export_table_to_excel(self.val_table, "Valorizacion_Inventario.xlsx", "Valorizacion_FIFO", file_path=file_path)
