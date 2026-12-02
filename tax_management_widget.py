from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QHeaderView, QDialog, QFormLayout, QLineEdit, QComboBox,
    QDoubleSpinBox, QSpinBox, QCheckBox, QMessageBox, QTabWidget, QDateEdit,
    QGridLayout, QFrame, QFileDialog
)
from PyQt6.QtCore import Qt, QDate
from PyQt6.QtGui import QColor
from decimal import Decimal, ROUND_HALF_UP
import ui_components as ui


TAX_TYPES = [
    "State Sales Tax",
    "County Sales Tax",
    "City Sales Tax",
    "Special District Tax",
    "Other Tax"
]


class TaxConfigurationDialog(QDialog):
    """
    Formulario para Crear, Editar o Consultar una Configuración Fiscal Multijurisdiccional
    y su desglose de componentes (State, County, City, Special District, Other).
    """
    def __init__(self, db, config_data=None, read_only=False, parent=None):
        super().__init__(parent)
        self.db = db
        self.config_data = config_data
        self.read_only = read_only
        self.rate_rows = []
        mode_title = "Consultar" if read_only else ("Editar" if config_data else "Nueva")
        self.setWindowTitle(f"🏛️ {mode_title} Configuración Fiscal (Sales Tax Management)")
        self.resize(980, 650)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setup_ui()
        if config_data:
            self.populate_from_data(config_data)
        else:
            self.update_combined_rate_preview()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        title = QLabel("⚙️ Configuración General y Jurisdicción Fiscal")
        title.setStyleSheet("font-size: 13pt; font-weight: bold; color: #38BDF8;")
        layout.addWidget(title)

        form_card = ui.Card()
        grid = QGridLayout(form_card)
        grid.setContentsMargins(14, 12, 14, 12)
        grid.setSpacing(10)

        self.in_name = QLineEdit()
        self.in_name.setPlaceholderText("Ej: Texas - Houston Standard Tax")

        self.in_branch = QComboBox()
        self.in_branch.setEditable(True)
        self.in_branch.addItems(["Sucursal Principal", "Sucursal Norte", "Sucursal Sur", "Tienda Online"])

        self.in_country = QLineEdit("USA")
        self.in_state = QLineEdit()
        self.in_state.setPlaceholderText("Ej: TX, CA, FL, NY...")
        self.in_county = QLineEdit()
        self.in_county.setPlaceholderText("Ej: Harris County")
        self.in_city = QLineEdit()
        self.in_city.setPlaceholderText("Ej: Houston")
        self.in_zip = QLineEdit()
        self.in_zip.setPlaceholderText("Ej: 77001")

        self.cmb_currency = QComboBox()
        self.cmb_currency.addItems(["USD", "MXN", "CAD", "EUR"])

        self.cmb_status = QComboBox()
        self.cmb_status.addItems(["Activa", "Inactiva"])

        self.chk_default = QCheckBox("Establecer como predeterminada para esta sucursal")
        self.chk_default.setChecked(True)

        self.dt_from = QDateEdit(QDate.currentDate())
        self.dt_from.setCalendarPopup(True)
        self.dt_from.setDisplayFormat("yyyy-MM-dd")

        self.chk_has_until = QCheckBox("Con fecha fin de vigencia:")
        self.dt_until = QDateEdit(QDate.currentDate().addYears(1))
        self.dt_until.setCalendarPopup(True)
        self.dt_until.setDisplayFormat("yyyy-MM-dd")
        self.dt_until.setEnabled(False)
        self.chk_has_until.toggled.connect(self.dt_until.setEnabled)

        grid.addWidget(QLabel("Nombre Configuración*:"), 0, 0)
        grid.addWidget(self.in_name, 0, 1)
        grid.addWidget(QLabel("Sucursal / Ubicación:"), 0, 2)
        grid.addWidget(self.in_branch, 0, 3)

        grid.addWidget(QLabel("País*:"), 1, 0)
        grid.addWidget(self.in_country, 1, 1)
        grid.addWidget(QLabel("Estado (State)*:"), 1, 2)
        grid.addWidget(self.in_state, 1, 3)

        grid.addWidget(QLabel("Condado (County):"), 2, 0)
        grid.addWidget(self.in_county, 2, 1)
        grid.addWidget(QLabel("Ciudad (City):"), 2, 2)
        grid.addWidget(self.in_city, 2, 3)

        grid.addWidget(QLabel("ZIP Code:"), 3, 0)
        grid.addWidget(self.in_zip, 3, 1)
        grid.addWidget(QLabel("Moneda:"), 3, 2)
        grid.addWidget(self.cmb_currency, 3, 3)

        grid.addWidget(QLabel("Inicio Vigencia:"), 4, 0)
        grid.addWidget(self.dt_from, 4, 1)
        grid.addWidget(self.chk_has_until, 4, 2)
        grid.addWidget(self.dt_until, 4, 3)

        grid.addWidget(QLabel("Estado Configuración:"), 5, 0)
        grid.addWidget(self.cmb_status, 5, 1)
        grid.addWidget(self.chk_default, 5, 2, 1, 2)

        layout.addWidget(form_card)

        # Sección Desglose de Impuestos
        rates_header = QHBoxLayout()
        lbl_rates = QLabel("📋 Desglose de Componentes Fiscales (State, County, City, Special District, Other)")
        lbl_rates.setStyleSheet("font-size: 11.5pt; font-weight: bold; color: #38BDF8;")

        self.btn_add_rate = QPushButton("➕ Agregar Componente Fiscal")
        self.btn_add_rate.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_rate.setStyleSheet("background-color: #0EA5E9; color: white; font-weight: bold; padding: 6px 12px; border-radius: 5px;")
        self.btn_add_rate.clicked.connect(lambda: self.add_rate_row())

        self.btn_del_rate = QPushButton("🗑️ Quitar Seleccionado")
        self.btn_del_rate.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_del_rate.setStyleSheet("background-color: #EF4444; color: white; font-weight: bold; padding: 6px 12px; border-radius: 5px;")
        self.btn_del_rate.clicked.connect(self.remove_selected_rate_row)

        rates_header.addWidget(lbl_rates)
        rates_header.addStretch()
        if not self.read_only:
            rates_header.addWidget(self.btn_add_rate)
            rates_header.addWidget(self.btn_del_rate)
        layout.addLayout(rates_header)

        self.rates_table = QTableWidget(0, 7)
        self.rates_table.setHorizontalHeaderLabels([
            "Nombre Componente", "Tipo de Impuesto", "Porcentaje (%)",
            "Regla Base", "Orden", "Activo", "Fecha Vigencia"
        ])
        self.rates_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.rates_table.verticalHeader().setDefaultSectionSize(38)
        self.rates_table.verticalHeader().setVisible(False)
        layout.addWidget(self.rates_table)

        # Barra de Tasa Combinada
        preview_bar = QHBoxLayout()
        self.lbl_combined_rate = QLabel("Tasa Combinada Vigente: 0.00%")
        self.lbl_combined_rate.setStyleSheet("font-size: 13pt; font-weight: bold; color: #10B981;")
        preview_bar.addWidget(self.lbl_combined_rate)
        preview_bar.addStretch()

        btn_cancel = QPushButton("Cerrar" if self.read_only else "Cancelar")
        btn_cancel.setMinimumHeight(38)
        btn_cancel.setStyleSheet("background-color: #334155; color: white; font-weight: bold; padding: 6px 16px; border-radius: 5px;")
        btn_cancel.clicked.connect(self.reject)
        preview_bar.addWidget(btn_cancel)

        if not self.read_only:
            self.btn_save = QPushButton("💾 Guardar Configuración Fiscal")
            self.btn_save.setMinimumHeight(38)
            self.btn_save.setStyleSheet("background-color: #10B981; color: white; font-weight: bold; padding: 6px 18px; border-radius: 5px;")
            self.btn_save.clicked.connect(self.save_configuration)
            preview_bar.addWidget(self.btn_save)

        layout.addLayout(preview_bar)

        if self.read_only:
            for w in [
                self.in_name, self.in_branch, self.in_country, self.in_state,
                self.in_county, self.in_city, self.in_zip, self.cmb_currency,
                self.cmb_status, self.chk_default, self.dt_from, self.chk_has_until, self.dt_until
            ]:
                w.setEnabled(False)

    def add_rate_row(self, rate_dict=None):
        r = self.rates_table.rowCount()
        self.rates_table.insertRow(r)

        in_rname = QLineEdit(rate_dict.get("tax_name", "") if rate_dict else "")
        in_rname.setPlaceholderText("Ej: State Tax")

        cmb_rtype = QComboBox()
        cmb_rtype.addItems(TAX_TYPES)
        if rate_dict and rate_dict.get("tax_type") in TAX_TYPES:
            cmb_rtype.setCurrentText(rate_dict["tax_type"])

        spn_rate = QDoubleSpinBox()
        spn_rate.setRange(0.0, 100.0)
        spn_rate.setDecimals(4)
        spn_rate.setSuffix(" %")
        spn_rate.setValue(float(rate_dict.get("rate", 0.0)) if rate_dict else 0.0)
        spn_rate.valueChanged.connect(self.update_combined_rate_preview)

        cmb_calc = QComboBox()
        cmb_calc.addItem("Acumulable (Additive)", "Additive")
        cmb_calc.addItem("Compuesto (Compounded)", "Compounded")
        if rate_dict and rate_dict.get("calculation_type") == "Compounded":
            cmb_calc.setCurrentIndex(1)
        cmb_calc.currentIndexChanged.connect(self.update_combined_rate_preview)

        spn_order = QSpinBox()
        spn_order.setRange(1, 50)
        spn_order.setValue(int(rate_dict.get("application_order", r + 1)) if rate_dict else (r + 1))
        spn_order.valueChanged.connect(self.update_combined_rate_preview)

        chk_act = QCheckBox("Activo")
        chk_act.setChecked(bool(rate_dict.get("is_active", True)) if rate_dict else True)
        chk_act.toggled.connect(self.update_combined_rate_preview)

        in_eff = QLineEdit(rate_dict.get("effective_from", self.dt_from.date().toString("yyyy-MM-dd")) if rate_dict else self.dt_from.date().toString("yyyy-MM-dd"))

        if self.read_only:
            for w in [in_rname, cmb_rtype, spn_rate, cmb_calc, spn_order, chk_act, in_eff]:
                w.setEnabled(False)

        self.rates_table.setCellWidget(r, 0, in_rname)
        self.rates_table.setCellWidget(r, 1, cmb_rtype)
        self.rates_table.setCellWidget(r, 2, spn_rate)
        self.rates_table.setCellWidget(r, 3, cmb_calc)
        self.rates_table.setCellWidget(r, 4, spn_order)
        self.rates_table.setCellWidget(r, 5, chk_act)
        self.rates_table.setCellWidget(r, 6, in_eff)

        self.update_combined_rate_preview()

    def remove_selected_rate_row(self):
        row = self.rates_table.currentRow()
        if row >= 0:
            self.rates_table.removeRow(row)
            self.update_combined_rate_preview()

    def collect_rates_payload(self):
        rates = []
        for r in range(self.rates_table.rowCount()):
            w_name = self.rates_table.cellWidget(r, 0)
            w_type = self.rates_table.cellWidget(r, 1)
            w_rate = self.rates_table.cellWidget(r, 2)
            w_calc = self.rates_table.cellWidget(r, 3)
            w_ord = self.rates_table.cellWidget(r, 4)
            w_act = self.rates_table.cellWidget(r, 5)
            w_eff = self.rates_table.cellWidget(r, 6)

            r_name = w_name.text().strip() if w_name else ""
            r_type = w_type.currentText() if w_type else "State Sales Tax"
            if not r_name:
                r_name = r_type
            rates.append({
                "tax_name": r_name,
                "tax_type": r_type,
                "rate": w_rate.value() if w_rate else 0.0,
                "calculation_type": w_calc.currentData() if w_calc else "Additive",
                "application_order": w_ord.value() if w_ord else (r + 1),
                "is_active": w_act.isChecked() if w_act else True,
                "effective_from": w_eff.text().strip() if w_eff else ""
            })
        rates.sort(key=lambda x: x["application_order"])
        return rates

    def update_combined_rate_preview(self):
        rates = self.collect_rates_payload()
        base = Decimal("100.0000")
        acc = Decimal("0.0000")
        for r in rates:
            if not r["is_active"]:
                continue
            r_dec = Decimal(str(r["rate"]))
            if r["calculation_type"] == "Compounded":
                comp = (base + acc) * (r_dec / Decimal("100"))
            else:
                comp = base * (r_dec / Decimal("100"))
            acc += comp
        combined = acc.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        self.lbl_combined_rate.setText(f"Tasa Combinada Vigente: {combined:.3f}%")

    def populate_from_data(self, cfg):
        self.in_name.setText(cfg.get("name", ""))
        self.in_branch.setCurrentText(cfg.get("branch_name", "Sucursal Principal"))
        self.in_country.setText(cfg.get("country", "USA"))
        self.in_state.setText(cfg.get("state", ""))
        self.in_county.setText(cfg.get("county", ""))
        self.in_city.setText(cfg.get("city", ""))
        self.in_zip.setText(cfg.get("zip_code", ""))
        self.cmb_currency.setCurrentText(cfg.get("currency", "USD"))
        self.cmb_status.setCurrentText("Activa" if cfg.get("is_active", True) else "Inactiva")
        self.chk_default.setChecked(bool(cfg.get("is_default", False)))

        ef_from = cfg.get("effective_from", "")
        if ef_from:
            qd = QDate.fromString(ef_from[:10], "yyyy-MM-dd")
            if qd.isValid():
                self.dt_from.setDate(qd)

        ef_until = cfg.get("effective_until", "")
        if ef_until:
            self.chk_has_until.setChecked(True)
            qdu = QDate.fromString(ef_until[:10], "yyyy-MM-dd")
            if qdu.isValid():
                self.dt_until.setDate(qdu)

        self.rates_table.setRowCount(0)
        for r in cfg.get("rates", []):
            self.add_rate_row(r)
        self.update_combined_rate_preview()

    def save_configuration(self):
        name = self.in_name.text().strip()
        branch = self.in_branch.currentText().strip() or "Sucursal Principal"
        country = self.in_country.text().strip() or "USA"
        state = self.in_state.text().strip()
        county = self.in_county.text().strip()
        city = self.in_city.text().strip()
        zip_code = self.in_zip.text().strip()
        currency = self.cmb_currency.currentText()
        is_active = (self.cmb_status.currentText() == "Activa")
        is_default = self.chk_default.isChecked()
        eff_from = self.dt_from.date().toString("yyyy-MM-dd")
        eff_until = self.dt_until.date().toString("yyyy-MM-dd") if self.chk_has_until.isChecked() else ""
        rates = self.collect_rates_payload()

        if not name or not state:
            QMessageBox.warning(self, "Validación", "El Nombre de la configuración y el Estado (State) son obligatorios.")
            return
        if not rates:
            QMessageBox.warning(self, "Validación", "Agregue al menos un componente fiscal en el desglose de impuestos.")
            return

        if self.config_data and self.config_data.get("id"):
            ok, msg = self.db.update_tax_configuration(
                config_id=self.config_data["id"],
                name=name, state=state, country=country, county=county,
                city=city, zip_code=zip_code, currency=currency,
                is_active=is_active, is_default=is_default,
                effective_from=eff_from, effective_until=eff_until,
                branch_name=branch, rates_list=rates
            )
            if ok:
                self.accept()
            else:
                QMessageBox.warning(self, "Error de Validación", msg)
        else:
            ok, new_id, msg = self.db.create_tax_configuration(
                name=name, state=state, country=country, county=county,
                city=city, zip_code=zip_code, currency=currency,
                is_active=is_active, is_default=is_default,
                effective_from=eff_from, effective_until=eff_until,
                branch_name=branch, rates_list=rates
            )
            if ok:
                self.accept()
            else:
                QMessageBox.warning(self, "Error de Validación", msg)


class TaxRemittanceDialog(QDialog):
    """
    Diálogo para registrar pagos o remisiones de impuestos a las autoridades fiscales,
    disminuyendo el saldo de la cuenta pasiva 'Sales Tax Payable / Impuestos por Pagar'.
    """
    def __init__(self, db, payable_balance=0.0, parent=None):
        super().__init__(parent)
        self.db = db
        self.payable_balance = max(0.0, float(payable_balance or 0.0))
        self.setWindowTitle("💳 Registrar Pago / Remisión de Sales Tax Payable")
        self.setMinimumWidth(460)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        title = QLabel(f"🏛️ Sales Tax Payable Pendiente: ${self.payable_balance:,.2f}")
        title.setStyleSheet("font-size: 13pt; font-weight: bold; color: #F59E0B;")
        layout.addWidget(title)

        info = QLabel(
            "Este pago disminuye la obligación fiscal 'Sales Tax Payable / Impuestos por Pagar'. "
            "No se contabiliza como gasto operativo ordinario."
        )
        info.setWordWrap(True)
        info.setStyleSheet("color: #94A3B8; font-size: 9.5pt;")
        layout.addWidget(info)

        form = QFormLayout()
        form.setSpacing(10)

        self.cmb_config = QComboBox()
        self.cmb_config.addItem("Todas las configuraciones / General", None)
        for c in self.db.get_tax_configurations():
            self.cmb_config.addItem(f"{c['name']} ({c['state']} - {c['city']})", c["id"])

        self.cmb_tax_type = QComboBox()
        self.cmb_tax_type.addItems(["Todos"] + TAX_TYPES)

        self.spn_amount = QDoubleSpinBox()
        self.spn_amount.setRange(0.001, max(0.001, self.payable_balance if self.payable_balance > 0 else 9999999.0))
        self.spn_amount.setDecimals(3)
        self.spn_amount.setPrefix("$ ")
        self.spn_amount.setValue(self.payable_balance)

        self.cmb_method = QComboBox()
        self.cmb_method.addItems(["Transferencia / ACH", "Tarjeta", "Cheque", "Efectivo"])

        self.in_ref = QLineEdit()
        self.in_ref.setPlaceholderText("Folio de declaración o confirmación estatal/municipal...")

        self.in_notes = QLineEdit()
        self.in_notes.setPlaceholderText("Observaciones del pago fiscal...")

        form.addRow("Configuración Fiscal:", self.cmb_config)
        form.addRow("Tipo Jurisdicción:", self.cmb_tax_type)
        form.addRow("Monto a Remitir ($):", self.spn_amount)
        form.addRow("Medio de Pago:", self.cmb_method)
        form.addRow("Referencia / Folio:", self.in_ref)
        form.addRow("Observaciones:", self.in_notes)
        layout.addLayout(form)

        btns = QHBoxLayout()
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.setStyleSheet("background-color: #334155; color: white; font-weight: bold; padding: 8px 16px; border-radius: 5px;")
        btn_cancel.clicked.connect(self.reject)

        btn_save = QPushButton("💳 Confirmar Remisión de Impuestos")
        btn_save.setStyleSheet("background-color: #10B981; color: white; font-weight: bold; padding: 8px 18px; border-radius: 5px;")
        btn_save.clicked.connect(self.save_remittance)

        btns.addStretch()
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_save)
        layout.addLayout(btns)

    def save_remittance(self):
        ok, msg = self.db.register_tax_remittance(
            amount=self.spn_amount.value(),
            configuration_id=self.cmb_config.currentData(),
            jurisdiction=self.cmb_config.currentText(),
            tax_type=self.cmb_tax_type.currentText(),
            payment_method=self.cmb_method.currentText(),
            reference=self.in_ref.text().strip(),
            notes=self.in_notes.text().strip()
        )
        if ok:
            QMessageBox.information(self, "Remisión Registrada", msg)
            self.accept()
        else:
            QMessageBox.warning(self, "Aviso", msg)


class TaxManagementWidget(QWidget):
    """
    Módulo completo dentro de Finanzas que integra:
    1. Configuración de Impuestos / Tax Management (Panel KPI + Tabla + CRUD + Duplicar + Protección de Eliminación)
    2. Sales Tax Reports & Sales Tax Payable (Obligación fiscal, remisiones, reportes por Día/Semana/Mes/Año/Estado/Condado/Ciudad/Jurisdicción y Exportación Excel/PDF)
    """
    def __init__(self, db, main_window=None, parent=None):
        super().__init__(parent)
        self.db = db
        self.main_window = main_window
        self.setup_ui()
        self.load_all()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        self.sub_tabs = QTabWidget()
        self.tab_config = QWidget()
        self.tab_reports = QWidget()

        self.setup_config_subtab()
        self.setup_reports_subtab()

        self.sub_tabs.addTab(self.tab_config, "⚙️ Configuración de Impuestos / Tax Management")
        self.sub_tabs.addTab(self.tab_reports, "📊 Sales Tax Reports & Sales Tax Payable")
        layout.addWidget(self.sub_tabs)

    # -------------------------------------------------------------------------
    # SUB-TAB 1: CONFIGURACIÓN DE IMPUESTOS / TAX MANAGEMENT
    # -------------------------------------------------------------------------
    def setup_config_subtab(self):
        layout = QVBoxLayout(self.tab_config)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        # Panel Principal (5 KPIs requeridos en Sección 4)
        kpi_frame = ui.Card()
        kpi_grid = QGridLayout(kpi_frame)
        self.lbl_kpi_count = QLabel("Configuraciones Fiscales: 0")
        self.lbl_kpi_count.setStyleSheet("font-weight: bold; color: #38BDF8; font-size: 10pt;")
        self.lbl_kpi_active = QLabel("Configuración Activa: Ninguna")
        self.lbl_kpi_active.setStyleSheet("font-weight: bold; color: #10B981; font-size: 10pt;")
        self.lbl_kpi_rate = QLabel("Tasa Combinada Vigente: 0.00%")
        self.lbl_kpi_rate.setStyleSheet("font-weight: bold; color: #F59E0B; font-size: 10.5pt;")
        self.lbl_kpi_location = QLabel("Ubicación Fiscal: N/A")
        self.lbl_kpi_location.setStyleSheet("font-weight: bold; color: #A855F7; font-size: 10pt;")
        self.lbl_kpi_updated = QLabel("Última Modificación: N/A")
        self.lbl_kpi_updated.setStyleSheet("color: #94A3B8; font-size: 9.5pt;")

        kpi_grid.addWidget(self.lbl_kpi_count, 0, 0)
        kpi_grid.addWidget(self.lbl_kpi_active, 0, 1)
        kpi_grid.addWidget(self.lbl_kpi_rate, 0, 2)
        kpi_grid.addWidget(self.lbl_kpi_location, 1, 0, 1, 2)
        kpi_grid.addWidget(self.lbl_kpi_updated, 1, 2)
        layout.addWidget(kpi_frame)

        # Barra de acciones
        top_bar = QHBoxLayout()
        lbl_list = QLabel("📋 Configuraciones Fiscales por Ubicación / Sucursal:")
        lbl_list.setStyleSheet("font-weight: bold; font-size: 11pt; color: #0284C7;")

        self.btn_create_config = QPushButton("➕ Crear Configuración Fiscal")
        self.btn_create_config.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_create_config.setStyleSheet("background-color: #0EA5E9; color: white; font-weight: bold; padding: 8px 16px; border-radius: 5px;")
        self.btn_create_config.clicked.connect(self.open_create_config)

        btn_refresh = QPushButton("🔄 Actualizar")
        btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_refresh.setStyleSheet("background-color: #334155; color: white; font-weight: bold; padding: 8px 14px; border-radius: 5px;")
        btn_refresh.clicked.connect(self.load_all)

        top_bar.addWidget(lbl_list)
        top_bar.addStretch()
        top_bar.addWidget(btn_refresh)
        top_bar.addWidget(self.btn_create_config)
        layout.addLayout(top_bar)

        # Tabla de configuraciones (8 columnas requeridas en Sección 4)
        self.configs_table = QTableWidget(0, 8)
        self.configs_table.setHorizontalHeaderLabels([
            "Nombre", "Estado (State)", "Ciudad / Condado", "ZIP Code",
            "Tasa Combinada", "Vigencia", "Estado", "Acciones"
        ])
        self.configs_table.setAlternatingRowColors(True)
        self.configs_table.verticalHeader().setDefaultSectionSize(40)
        self.configs_table.verticalHeader().setVisible(False)
        self.configs_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)

        h_cfg = self.configs_table.horizontalHeader()
        h_cfg.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        h_cfg.setSectionResizeMode(7, QHeaderView.ResizeMode.Fixed)
        self.configs_table.setColumnWidth(7, 350)
        layout.addWidget(self.configs_table)

    # -------------------------------------------------------------------------
    # SUB-TAB 2: SALES TAX REPORTS & SALES TAX PAYABLE
    # -------------------------------------------------------------------------
    def setup_reports_subtab(self):
        layout = QVBoxLayout(self.tab_reports)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Cuenta Contable Sales Tax Payable / Impuestos por Pagar
        payable_frame = ui.Card()
        p_layout = QHBoxLayout(payable_frame)
        self.lbl_rep_taxable_sales = QLabel("💵 Ventas Gravadas: $0.00")
        self.lbl_rep_taxable_sales.setStyleSheet("font-weight: bold; color: #38BDF8; font-size: 9.5pt;")
        self.lbl_rep_exempt_sales = QLabel("🛡️ Ventas Sin Impuesto (NO TAX): $0.00")
        self.lbl_rep_exempt_sales.setStyleSheet("font-weight: bold; color: #94A3B8; font-size: 9.5pt;")
        self.lbl_rep_collected = QLabel("🏛️ Impuestos Recaudados: $0.00")
        self.lbl_rep_collected.setStyleSheet("font-weight: bold; color: #A855F7; font-size: 9.5pt;")
        self.lbl_rep_remitted = QLabel("✅ Impuestos Remitidos: $0.00")
        self.lbl_rep_remitted.setStyleSheet("font-weight: bold; color: #10B981; font-size: 9.5pt;")
        self.lbl_rep_payable = QLabel("⚠️ Sales Tax Payable (Pendiente): $0.00")
        self.lbl_rep_payable.setStyleSheet("font-weight: bold; color: #F59E0B; font-size: 10.5pt;")

        self.btn_pay_tax = QPushButton("💳 Registrar Pago de Impuestos")
        self.btn_pay_tax.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pay_tax.setStyleSheet("background-color: #10B981; color: white; font-weight: bold; padding: 6px 12px; border-radius: 5px;")
        self.btn_pay_tax.clicked.connect(self.open_remittance_dialog)

        p_layout.addWidget(self.lbl_rep_taxable_sales)
        p_layout.addWidget(self.lbl_rep_exempt_sales)
        p_layout.addWidget(self.lbl_rep_collected)
        p_layout.addWidget(self.lbl_rep_remitted)
        p_layout.addWidget(self.lbl_rep_payable)
        p_layout.addStretch()
        p_layout.addWidget(self.btn_pay_tax)
        layout.addWidget(payable_frame)

        # Panel de Filtros de Sales Tax Reports (Sección 7)
        filter_card = ui.Card()
        f_grid = QGridLayout(filter_card)
        f_grid.setContentsMargins(12, 10, 12, 10)
        f_grid.setSpacing(8)

        self.rep_date_start = QDateEdit(QDate.currentDate().addDays(-90))
        self.rep_date_start.setCalendarPopup(True)
        self.rep_date_start.setDisplayFormat("yyyy-MM-dd")
        self.rep_date_end = QDateEdit(QDate.currentDate().addDays(1))
        self.rep_date_end.setCalendarPopup(True)
        self.rep_date_end.setDisplayFormat("yyyy-MM-dd")

        self.rep_group_combo = QComboBox()
        self.rep_group_combo.addItem("Detalle de Ventas (Gravadas y NO TAX)", "transaction")
        self.rep_group_combo.addItem("Impuestos Recaudados por Día", "day")
        self.rep_group_combo.addItem("Impuestos Recaudados por Semana", "week")
        self.rep_group_combo.addItem("Impuestos Recaudados por Mes", "month")
        self.rep_group_combo.addItem("Impuestos Recaudados por Año", "year")
        self.rep_group_combo.addItem("Impuestos por Estado (State)", "state")
        self.rep_group_combo.addItem("Impuestos por Condado (County)", "county")
        self.rep_group_combo.addItem("Impuestos por Ciudad (City)", "city")
        self.rep_group_combo.addItem("Impuestos por Tipo de Jurisdicción", "jurisdiction_type")
        self.rep_group_combo.addItem("Historial de Pagos / Remisiones (Tax Remittances)", "remittances")
        self.rep_group_combo.currentIndexChanged.connect(self.load_tax_reports)

        self.rep_branch_combo = QComboBox()
        self.rep_branch_combo.addItems(["Todas", "Sucursal Principal", "Sucursal Norte", "Sucursal Sur", "Tienda Online"])
        self.rep_branch_combo.currentIndexChanged.connect(self.load_tax_reports)

        self.rep_config_combo = QComboBox()
        self.rep_config_combo.addItem("Todas", None)
        self.rep_config_combo.currentIndexChanged.connect(self.load_tax_reports)

        self.rep_type_combo = QComboBox()
        self.rep_type_combo.addItems(["Todos"] + TAX_TYPES)
        self.rep_type_combo.currentIndexChanged.connect(self.load_tax_reports)

        self.rep_pay_status_combo = QComboBox()
        self.rep_pay_status_combo.addItems(["Todos", "Con Saldo Pendiente", "Remitidos"])
        self.rep_pay_status_combo.currentIndexChanged.connect(self.load_tax_reports)

        btn_filter = ui.PrimaryButton("🔍 Consultar Reporte")
        btn_filter.clicked.connect(self.load_tax_reports)

        self.btn_export_tax_excel = QPushButton("📊 Exportar Excel")
        self.btn_export_tax_excel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_tax_excel.setStyleSheet("background-color: #10B981; color: white; font-weight: bold; padding: 6px 12px; border-radius: 5px;")
        self.btn_export_tax_excel.clicked.connect(lambda: self.export_tax_report_excel())

        self.btn_export_tax_pdf = QPushButton("📄 Exportar PDF")
        self.btn_export_tax_pdf.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_tax_pdf.setStyleSheet("background-color: #EF4444; color: white; font-weight: bold; padding: 6px 12px; border-radius: 5px;")
        self.btn_export_tax_pdf.clicked.connect(lambda: self.export_tax_report_pdf())

        f_grid.addWidget(QLabel("Agrupar / Vista:"), 0, 0)
        f_grid.addWidget(self.rep_group_combo, 0, 1, 1, 3)
        f_grid.addWidget(QLabel("Desde:"), 0, 4)
        f_grid.addWidget(self.rep_date_start, 0, 5)
        f_grid.addWidget(QLabel("Hasta:"), 0, 6)
        f_grid.addWidget(self.rep_date_end, 0, 7)

        f_grid.addWidget(QLabel("Sucursal:"), 1, 0)
        f_grid.addWidget(self.rep_branch_combo, 1, 1)
        f_grid.addWidget(QLabel("Configuración:"), 1, 2)
        f_grid.addWidget(self.rep_config_combo, 1, 3)
        f_grid.addWidget(QLabel("Tipo Impuesto:"), 1, 4)
        f_grid.addWidget(self.rep_type_combo, 1, 5)
        f_grid.addWidget(QLabel("Estado Pago:"), 1, 6)
        f_grid.addWidget(self.rep_pay_status_combo, 1, 7)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_row.addWidget(btn_filter)
        btn_row.addWidget(self.btn_export_tax_excel)
        btn_row.addWidget(self.btn_export_tax_pdf)
        f_grid.addLayout(btn_row, 2, 0, 1, 8)
        layout.addWidget(filter_card)

        self.reports_table = QTableWidget(0, 9)
        self.reports_table.setAlternatingRowColors(True)
        self.reports_table.verticalHeader().setDefaultSectionSize(36)
        self.reports_table.verticalHeader().setVisible(False)
        self.reports_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.reports_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.reports_table)

    # -------------------------------------------------------------------------
    # CARGA DE DATOS Y ACCIONES
    # -------------------------------------------------------------------------
    def load_all(self):
        self.load_configurations()
        self.load_tax_reports()
        if self.main_window and hasattr(self.main_window, "refresh_pos_tax_ui"):
            self.main_window.refresh_pos_tax_ui()

    def load_configurations(self):
        configs = self.db.get_tax_configurations()
        self.configs_table.setRowCount(0)

        # Actualizar combo de filtro de reportes
        self.rep_config_combo.blockSignals(True)
        cur_cid = self.rep_config_combo.currentData()
        self.rep_config_combo.clear()
        self.rep_config_combo.addItem("Todas", None)
        for c in configs:
            self.rep_config_combo.addItem(c["name"], c["id"])
        idx = self.rep_config_combo.findData(cur_cid)
        if idx >= 0:
            self.rep_config_combo.setCurrentIndex(idx)
        self.rep_config_combo.blockSignals(False)

        active_cfg = self.db.get_default_tax_configuration()
        self.lbl_kpi_count.setText(f"Configuraciones Fiscales: {len(configs)}")
        if active_cfg:
            self.lbl_kpi_active.setText(f"Configuración Activa: {active_cfg['name']} ({active_cfg['branch_name']})")
            self.lbl_kpi_rate.setText(f"Tasa Combinada Vigente: {active_cfg['combined_rate']:.3f}%")
            loc = " / ".join([p for p in [active_cfg["state"], active_cfg["county"], active_cfg["city"], active_cfg["zip_code"]] if p])
            self.lbl_kpi_location.setText(f"Ubicación Fiscal: {loc or active_cfg['country']}")
            self.lbl_kpi_updated.setText(f"Última Modificación: {str(active_cfg['updated_at'])[:19]}")
        else:
            self.lbl_kpi_active.setText("Configuración Activa: Ninguna")
            self.lbl_kpi_rate.setText("Tasa Combinada Vigente: 0.000%")
            self.lbl_kpi_location.setText("Ubicación Fiscal: Sin configurar")
            self.lbl_kpi_updated.setText("Última Modificación: -")

        for c in configs:
            r = self.configs_table.rowCount()
            self.configs_table.insertRow(r)

            cid = c["id"]
            name_lbl = f"⭐ {c['name']} [{c['branch_name']}]" if c["is_default"] else f"{c['name']} [{c['branch_name']}]"
            city_county = " / ".join([p for p in [c["city"], c["county"]] if p]) or "-"
            vigencia = f"{c['effective_from'] or 'Siempre'} → {c['effective_until'] or 'Indefinida'}"
            st_str = "Activa" if c["is_active"] else "Inactiva"

            vals = [
                name_lbl,
                c["state"],
                city_county,
                c["zip_code"] or "-",
                f"{c['combined_rate']:.3f}%",
                vigencia,
                st_str
            ]
            for col_i, val in enumerate(vals):
                it = QTableWidgetItem(str(val))
                if col_i in (1, 3, 4, 5, 6):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col_i == 6:
                    it.setForeground(QColor("#10B981" if c["is_active"] else "#EF4444"))
                self.configs_table.setItem(r, col_i, it)

            act_w = QWidget()
            act_l = QHBoxLayout(act_w)
            act_l.setContentsMargins(4, 2, 4, 2)
            act_l.setSpacing(4)

            btn_view = QPushButton("👁️ Ver")
            btn_view.setStyleSheet("background-color: #0284C7; color: white; padding: 4px 7px; font-size: 8.5pt; font-weight: bold; border-radius: 4px;")
            btn_view.clicked.connect(lambda checked, cfg=c: self.open_view_config(cfg))

            btn_edit = QPushButton("✏️ Editar")
            btn_edit.setStyleSheet("background-color: #D97706; color: white; padding: 4px 7px; font-size: 8.5pt; font-weight: bold; border-radius: 4px;")
            btn_edit.clicked.connect(lambda checked, cfg=c: self.open_edit_config(cfg))

            toggle_txt = "Desactivar" if c["is_active"] else "Activar"
            btn_toggle = QPushButton(toggle_txt)
            btn_toggle.setStyleSheet("background-color: #475569; color: white; padding: 4px 7px; font-size: 8.5pt; font-weight: bold; border-radius: 4px;")
            btn_toggle.clicked.connect(lambda checked, i=cid, act=c["is_active"]: self.toggle_config(i, not act))

            btn_dup = QPushButton("📋 Duplicar")
            btn_dup.setStyleSheet("background-color: #8B5CF6; color: white; padding: 4px 7px; font-size: 8.5pt; font-weight: bold; border-radius: 4px;")
            btn_dup.clicked.connect(lambda checked, i=cid: self.duplicate_config(i))

            btn_del = QPushButton("🗑️")
            btn_del.setToolTip("Eliminar (o desactivar si tiene ventas registradas)")
            btn_del.setStyleSheet("background-color: #EF4444; color: white; padding: 4px 7px; font-size: 8.5pt; font-weight: bold; border-radius: 4px;")
            btn_del.clicked.connect(lambda checked, i=cid: self.delete_config(i))

            for b in [btn_view, btn_edit, btn_toggle, btn_dup, btn_del]:
                act_l.addWidget(b)
            self.configs_table.setCellWidget(r, 7, act_w)

    def open_create_config(self):
        dlg = TaxConfigurationDialog(self.db, config_data=None, read_only=False, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.load_all()

    def open_edit_config(self, cfg):
        fresh = self.db.get_tax_configuration_by_id(cfg["id"]) or cfg
        dlg = TaxConfigurationDialog(self.db, config_data=fresh, read_only=False, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.load_all()

    def open_view_config(self, cfg):
        fresh = self.db.get_tax_configuration_by_id(cfg["id"]) or cfg
        dlg = TaxConfigurationDialog(self.db, config_data=fresh, read_only=True, parent=self)
        dlg.exec()

    def toggle_config(self, config_id, new_active):
        ok, msg = self.db.set_tax_configuration_active(config_id, new_active)
        if ok:
            self.load_all()
        else:
            QMessageBox.warning(self, "Aviso", msg)

    def duplicate_config(self, config_id):
        ok, new_id, msg = self.db.duplicate_tax_configuration(config_id)
        if ok:
            self.load_all()
            QMessageBox.information(self, "Configuración Duplicada", msg)
        else:
            QMessageBox.warning(self, "Aviso", msg)

    def delete_config(self, config_id):
        ok, msg = self.db.delete_tax_configuration(config_id)
        self.load_all()
        if ok:
            QMessageBox.information(self, "Eliminada", msg)
        else:
            QMessageBox.warning(self, "Protección de Historial Fiscal", msg)

    def open_remittance_dialog(self):
        summary = self.db.get_sales_tax_payable_summary()
        dlg = TaxRemittanceDialog(self.db, payable_balance=summary["sales_tax_payable_balance"], parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.load_tax_reports()

    def load_tax_reports(self):
        s_date = self.rep_date_start.date().toString("yyyy-MM-dd")
        e_date = self.rep_date_end.date().toString("yyyy-MM-dd")
        grp = self.rep_group_combo.currentData()
        branch = self.rep_branch_combo.currentText()
        cfg_id = self.rep_config_combo.currentData()
        t_type = self.rep_type_combo.currentText()
        pay_status = self.rep_pay_status_combo.currentText() if hasattr(self, "rep_pay_status_combo") else "Todos"

        summary = self.db.get_sales_tax_payable_summary(
            start_date=s_date, end_date=e_date,
            configuration_id=cfg_id, branch_name=branch, tax_type=t_type
        )
        self.lbl_rep_taxable_sales.setText(f"💵 Ventas Gravadas: ${summary['taxable_sales_total']:,.3f}")
        self.lbl_rep_exempt_sales.setText(f"🛡️ Ventas Sin Impuesto (NO TAX): ${summary['exempt_sales_total']:,.3f}")
        self.lbl_rep_collected.setText(f"🏛️ Impuestos Recaudados: ${summary['total_tax_collected']:,.3f}")
        self.lbl_rep_remitted.setText(f"✅ Impuestos Remitidos: ${summary['total_tax_remitted']:,.3f}")
        self.lbl_rep_payable.setText(f"⚠️ Sales Tax Payable (Pendiente): ${summary['sales_tax_payable_balance']:,.3f}")

        self.reports_table.setRowCount(0)

        if grp == "remittances" or pay_status == "Remitidos":
            headers = ["ID", "Fecha Pago", "Configuración", "Sucursal", "Jurisdicción", "Tipo Impuesto", "Monto Pagado", "Método", "Referencia"]
            self.reports_table.setColumnCount(len(headers))
            self.reports_table.setHorizontalHeaderLabels(headers)
            rows = self.db.get_tax_remittances(start_date=s_date, end_date=e_date, configuration_id=cfg_id, branch_name=branch)
            for row in rows:
                r = self.reports_table.rowCount()
                self.reports_table.insertRow(r)
                vals = [str(row[0]), str(row[1])[:19], str(row[2]), str(row[3]), str(row[4]), str(row[5]), f"${float(row[6] or 0.0):,.2f}", str(row[7]), str(row[8])]
                for c_i, v in enumerate(vals):
                    self.reports_table.setItem(r, c_i, QTableWidgetItem(v))
            return

        if pay_status == "Con Saldo Pendiente" and summary["sales_tax_payable_balance"] <= 0.0005:
            return

        rows = self.db.get_sales_tax_report(
            start_date=s_date, end_date=e_date, group_by=grp,
            branch_name=branch, configuration_id=cfg_id, tax_type=t_type
        )

        if grp in ("day", "week", "month", "year"):
            headers = ["Periodo", "Ventas Gravadas (#)", "Total Impuestos", "State Tax", "County Tax", "City Tax", "Special / Other Tax"]
            self.reports_table.setColumnCount(len(headers))
            self.reports_table.setHorizontalHeaderLabels(headers)
            for row in rows:
                r = self.reports_table.rowCount()
                self.reports_table.insertRow(r)
                vals = [
                    str(row[0]), str(row[1]),
                    f"${float(row[2] or 0.0):,.2f}",
                    f"${float(row[3] or 0.0):,.2f}",
                    f"${float(row[4] or 0.0):,.2f}",
                    f"${float(row[5] or 0.0):,.2f}",
                    f"${float(row[6] or 0.0):,.2f}"
                ]
                for c_i, v in enumerate(vals):
                    self.reports_table.setItem(r, c_i, QTableWidgetItem(v))

        elif grp in ("state", "county", "city", "jurisdiction_type"):
            headers = ["Jurisdicción / Ubicación", "Tipo de Impuesto", "Transacciones (#)", "Tasa Promedio (%)", "Base Gravable Acum.", "Impuesto Recaudado"]
            self.reports_table.setColumnCount(len(headers))
            self.reports_table.setHorizontalHeaderLabels(headers)
            for row in rows:
                r = self.reports_table.rowCount()
                self.reports_table.insertRow(r)
                vals = [
                    str(row[0]), str(row[1]), str(row[2]),
                    f"{float(row[3] or 0.0):.2f}%",
                    f"${float(row[4] or 0.0):,.2f}",
                    f"${float(row[5] or 0.0):,.2f}"
                ]
                for c_i, v in enumerate(vals):
                    self.reports_table.setItem(r, c_i, QTableWidgetItem(v))

        else:
            headers = ["Fecha", "Ticket", "Sucursal", "Modalidad", "Configuración Fiscal", "Subtotal Venta", "Sales Tax", "Total Cobrado", "Desglose / Motivo Exención"]
            self.reports_table.setColumnCount(len(headers))
            self.reports_table.setHorizontalHeaderLabels(headers)
            for row in rows:
                r = self.reports_table.rowCount()
                self.reports_table.insertRow(r)
                vals = [
                    str(row[0])[:19], str(row[1]), str(row[2]), str(row[3]), str(row[4]),
                    f"${float(row[5] or 0.0):,.2f}",
                    f"${float(row[6] or 0.0):,.2f}",
                    f"${float(row[7] or 0.0):,.2f}",
                    str(row[8])
                ]
                for c_i, v in enumerate(vals):
                    self.reports_table.setItem(r, c_i, QTableWidgetItem(v))

    def export_tax_report_excel(self, file_path=None):
        try:
            import pandas as pd
            if not file_path:
                file_path, _ = QFileDialog.getSaveFileName(
                    self, "Exportar Sales Tax Report a Excel", "Sales_Tax_Report.xlsx", "Excel Files (*.xlsx);;All Files (*)"
                )
            if not file_path:
                return False

            headers = [self.reports_table.horizontalHeaderItem(c).text() for c in range(self.reports_table.columnCount())]
            data = []
            for r in range(self.reports_table.rowCount()):
                row_dict = {}
                for c, h in enumerate(headers):
                    it = self.reports_table.item(r, c)
                    cell_txt = it.text() if it else ""
                    if isinstance(cell_txt, str) and cell_txt.startswith(("=", "+", "@")):
                        cell_txt = "'" + cell_txt
                    row_dict[h] = cell_txt
                data.append(row_dict)

            df = pd.DataFrame(data, columns=headers)
            summary = self.db.get_sales_tax_payable_summary()
            df_sum = pd.DataFrame([summary])

            with pd.ExcelWriter(file_path, engine="openpyxl") as writer:
                df.to_excel(writer, sheet_name="Sales_Tax_Report", index=False)
                df_sum.to_excel(writer, sheet_name="Sales_Tax_Payable", index=False)

            QMessageBox.information(self, "Exportación Exitosa", f"Reporte fiscal exportado a Excel:\n{file_path}")
            return True
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo exportar a Excel:\n{e}")
            return False

    def export_tax_report_pdf(self, file_path=None):
        try:
            from reportlab.lib.pagesizes import letter
            from reportlab.pdfgen import canvas
            if not file_path:
                file_path, _ = QFileDialog.getSaveFileName(
                    self, "Exportar Sales Tax Report a PDF", "Sales_Tax_Report.pdf", "PDF Files (*.pdf);;All Files (*)"
                )
            if not file_path:
                return False

            summary = self.db.get_sales_tax_payable_summary()
            c = canvas.Canvas(file_path, pagesize=letter)
            c.setFont("Helvetica-Bold", 15)
            c.drawString(45, 750, "PRO-VISION ERP - SALES TAX REPORT & TAX PAYABLE")

            c.setFont("Helvetica", 10)
            y = 720
            c.drawString(45, y, f"Ventas Gravadas (Subtotal): ${summary['taxable_sales_total']:,.2f}   |   Ventas Exentas (NO TAX): ${summary['exempt_sales_total']:,.2f}")
            y -= 18
            c.drawString(45, y, f"State Tax: ${summary['state_tax_collected']:,.2f} | County Tax: ${summary['county_tax_collected']:,.2f} | City Tax: ${summary['city_tax_collected']:,.2f} | Special/Other: ${summary['special_district_tax_collected'] + summary['other_tax_collected']:,.2f}")
            y -= 18
            c.setFont("Helvetica-Bold", 11)
            c.drawString(45, y, f"Total Recaudado: ${summary['total_tax_collected']:,.2f} | Remitido: ${summary['total_tax_remitted']:,.2f} | SALES TAX PAYABLE: ${summary['sales_tax_payable_balance']:,.2f}")
            y -= 28

            c.setFont("Helvetica", 8.5)
            headers = [self.reports_table.horizontalHeaderItem(col).text() for col in range(self.reports_table.columnCount())]
            c.drawString(45, y, " | ".join(headers)[:110])
            y -= 14

            for r in range(min(35, self.reports_table.rowCount())):
                row_vals = []
                for col in range(self.reports_table.columnCount()):
                    it = self.reports_table.item(r, col)
                    row_vals.append(it.text() if it else "")
                c.drawString(45, y, " | ".join(row_vals)[:115])
                y -= 13
                if y < 50:
                    c.showPage()
                    c.setFont("Helvetica", 8.5)
                    y = 750

            c.save()
            QMessageBox.information(self, "Exportación Exitosa", f"Reporte fiscal exportado a PDF:\n{file_path}")
            return True
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo exportar a PDF:\n{e}")
            return False
