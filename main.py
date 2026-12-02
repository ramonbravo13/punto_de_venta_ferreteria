import sys
import os
import shutil
import sqlite3
import json
import random
from datetime import datetime
from PyQt6.QtPrintSupport import QPrinter, QPrintDialog
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QStackedWidget, QListWidget, QListWidgetItem,
                              QFrame, QTableWidget, QTableWidgetItem, QHeaderView,
                             QDialog, QFormLayout, QMessageBox, QFileDialog, QComboBox, 
                             QCheckBox, QSplitter, QTabWidget, QDateEdit, QGridLayout, QLabel, QLabel as QtQLabel,
                             QCompleter, QDoubleSpinBox, QInputDialog, QLineEdit)
from PyQt6.QtCore import Qt, QStringListModel, QLockFile
from PyQt6.QtGui import QPixmap, QIcon, QColor, QBrush, QPainter, QImage
import app_paths
import ui_components as ui
from database import DatabaseManager
from logic import BusinessLogic, MplCanvas
from finances_tab import FinancesTab

def resource_path(relative_path):
    """ Get absolute path to resource, works for dev and for PyInstaller """
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")

    return os.path.join(base_path, relative_path)

US_STATES = [
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", 
    "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", 
    "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", 
    "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", 
    "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY"
]

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Rios Tools")
        self.setWindowIcon(QIcon(resource_path("logo.jpg")))
        self.resize(1280, 720)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setMinimumSize(1024, 768)
        self.showMaximized()
        
        self.db = DatabaseManager()
        self.logic = BusinessLogic()
        self.current_theme = ui.get_current_theme()
        self.pos_cost_visible = False
        self._current_pos_product_cost = None
        
        self.init_ui()
        self.apply_theme(self.current_theme, save_pref=False)

    def init_ui(self):
        # Layout Principal
        main_widget = QWidget()
        layout = QHBoxLayout(main_widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # Sidebar
        self.sidebar = QFrame()
        sidebar = self.sidebar
        sidebar.setFixedWidth(200)
        sidebar.setStyleSheet("background-color: #0F172A; border-right: 1px solid #1E293B;")
        sidebar_layout = QVBoxLayout(sidebar)
        
        # Logo de Rios Tools en la parte superior izquierda
        logo_label = QtQLabel()
        pixmap = QPixmap(resource_path("logo.jpg"))
        logo_label.setPixmap(pixmap.scaled(180, 180, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_label.setStyleSheet("padding: 10px; background-color: transparent;")
        sidebar_layout.addWidget(logo_label)
        
        self.menu_list = QListWidget()
        self.menu_list.setStyleSheet("""
            QListWidget { background-color: transparent; border: none; padding-top: 20px; }
            QListWidget::item { height: 50px; padding-left: 15px; color: #94A3B8; border: none; }
            QListWidget::item:selected { background-color: #334155; color: #0EA5E9; border-left: 4px solid #0EA5E9; font-weight: bold; }
        """)
        self.menu_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.menu_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.menu_list.setFixedHeight(450) # 8 ítems x 50px + padding
        
        menu_items = ["Reportes", "Inventario", "Punto de Venta", "Compras", "Caja", "Configuración", "Clientes", "Finanzas"]
        for item in menu_items:
            self.menu_list.addItem(item)
        self.menu_list.currentRowChanged.connect(self.display_page)
        sidebar_layout.addWidget(self.menu_list)
        
        # Indicador de Caja Global
        self.caja_status_card = ui.Card()
        self.caja_status_card.setStyleSheet("background-color: #1E293B; margin: 5px; border: 1px solid #334155;")
        caja_status_layout = QVBoxLayout(self.caja_status_card)
        self.lbl_caja_indicator = ui.QLabel("🔘 Caja Cerrada")
        self.lbl_caja_indicator.setStyleSheet("color: #94A3B8; font-weight: bold; font-size: 10pt;")
        self.lbl_caja_total_day = ui.QLabel("Hoy: $ 0.00")
        self.lbl_caja_total_day.setStyleSheet("color: #0EA5E9; font-size: 9pt;")
        caja_status_layout.addWidget(self.lbl_caja_indicator)
        caja_status_layout.addWidget(self.lbl_caja_total_day)
        sidebar_layout.addStretch()
        sidebar_layout.addWidget(self.caja_status_card)
        
        btn_exit = ui.AlertButton("❌ Salir del Sistema")
        btn_exit.setMinimumHeight(40)
        btn_exit.clicked.connect(self.close)
        sidebar_layout.addWidget(btn_exit)
        
        layout.addWidget(sidebar, 0)
        
        # Area de Contenido (Stacked Widget)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.create_dashboard())
        self.stack.addWidget(self.create_inventory())
        self.stack.addWidget(self.create_pos())
        self.stack.addWidget(self.create_purchases())
        self.stack.addWidget(self.create_caja())
        self.stack.addWidget(self.create_config())
        self.stack.addWidget(self.create_customers())
        self.stack.addWidget(self.create_finances())
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(main_widget)
        
        # Carga inicial de datos
        self.update_dashboard_data()
        self.load_inventory_data()
        self.refresh_purchase_selectors()
        self.update_global_caja_status()
        self.load_pos_customers()

    def closeEvent(self, event):
        reply = QMessageBox.question(
            self, 'Cerrar Sistema',
            "¿Estás seguro de que deseas salir del programa?\n\nSe asegurará todo tu progreso.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, 
            QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            open_caja = self.db.get_open_caja()
            if open_caja:
                warn = QMessageBox.warning(
                    self, 'Corte de Caja Pendiente',
                    "Tienes una sesión de Caja ABIERTA.\nPor seguridad, debes realizar el corte de caja antes de salir para cuadrar los ingresos.\n\n¿Deseas realizar el corte de caja ahora?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, 
                    QMessageBox.StandardButton.Yes
                )
                if warn == QMessageBox.StandardButton.Yes:
                    self.close_caja_action()
                    if self.db.get_open_caja():
                        event.ignore()
                        return
                else:
                    event.ignore()
                    return
            try:
                self.db.checkpoint_and_prepare_shutdown()
            except Exception:
                pass
            event.accept()
        else:
            event.ignore()

    def update_global_caja_status(self):
        open_caja = self.db.get_open_caja()
        if open_caja:
            self.lbl_caja_indicator.setText("🟢 Caja Abierta")
            self.lbl_caja_indicator.setStyleSheet("color: #10B981; font-weight: bold; font-size: 10pt;")
            totals = self.db.get_caja_totals(open_caja[0])
            if totals:
                total_sales = sum(totals['sales'].values())
                self.lbl_caja_total_day.setText(f"Sesión: $ {total_sales:,.2f}")
        else:
            self.lbl_caja_indicator.setText("🔘 Caja Cerrada")
            self.lbl_caja_indicator.setStyleSheet("color: #94A3B8; font-weight: bold; font-size: 10pt;")
            self.lbl_caja_total_day.setText("Turno inactivo")

    def display_page(self, index):
        self.stack.setCurrentIndex(index)
        if index == 4: # Página de Caja
            self.update_caja_view()
        elif index == 0: # Dashboard
            self.update_dashboard_data()
        elif index == 1: # Inventario
            self.load_inventory_data()
        elif index == 3: # Compras
            self.refresh_purchase_selectors()
        elif index == 6: # Clientes
            self.load_customers_table()
        elif index == 7: # Finanzas
            self.finances_tab.load_data()

    def create_finances(self):
        self.finances_tab = FinancesTab(self.db, self)
        return self.finances_tab

    def create_dashboard(self):
        # Usar un contenedor con ScrollArea para que el Sidebar quede fijo
        from PyQt6.QtWidgets import QScrollArea
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border: none;")

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 30, 30, 30)
        
        title_layout = QHBoxLayout()
        title = ui.QLabel("Reportes y Analítica")
        title.setObjectName("Title")
        
        self.btn_dashboard_returns_report = ui.PrimaryButton("↩️ Reporte de Devoluciones")
        self.btn_dashboard_returns_report.setStyleSheet(
            "background-color: #D97706; color: white; font-weight: bold; padding: 8px 14px; border-radius: 6px;"
        )
        self.btn_dashboard_returns_report.clicked.connect(self.show_returns_report)

        btn_excel = ui.PrimaryButton("Exportar a Excel")
        btn_excel.clicked.connect(self.export_dashboard_excel)
        btn_pdf = ui.PrimaryButton("Generar Reporte PDF")
        btn_pdf.setObjectName("Secondary")
        btn_pdf.clicked.connect(self.export_dashboard_pdf)
        
        title_layout.addWidget(title)
        title_layout.addStretch()
        title_layout.addWidget(self.btn_dashboard_returns_report)
        title_layout.addWidget(btn_excel)
        title_layout.addWidget(btn_pdf)
        layout.addLayout(title_layout)
        
        # Grid de Tarjetas de Resumen
        # Row 1
        cards_layout_1 = QHBoxLayout()
        
        # Inversión
        card_inv = ui.Card()
        card_inv_layout = QVBoxLayout(card_inv)
        lbl_inv = ui.QLabel("Inversión / Inventario")
        lbl_inv.setObjectName("Secondary")
        self.val_inv = ui.QLabel("$ 0.00")
        self.val_inv.setStyleSheet("font-size: 20pt; font-weight: bold; color: #0EA5E9;")
        card_inv_layout.addWidget(lbl_inv)
        card_inv_layout.addWidget(self.val_inv)
        
        # Ventas 30d
        card_sales_30d = ui.Card()
        card_sales_30d_layout = QVBoxLayout(card_sales_30d)
        lbl_sales_30d = ui.QLabel("Ventas (30 días)")
        lbl_sales_30d.setObjectName("Secondary")
        self.val_sales_30d = ui.QLabel("$ 0.00")
        self.val_sales_30d.setStyleSheet("font-size: 20pt; font-weight: bold; color: #8B5CF6;")
        card_sales_30d_layout.addWidget(lbl_sales_30d)
        card_sales_30d_layout.addWidget(self.val_sales_30d)

        # Ganancia Neta 30d
        card_gn = ui.Card()
        card_gn_layout = QVBoxLayout(card_gn)
        lbl_gn = ui.QLabel("Ganancia Neta (30 días)")
        lbl_gn.setObjectName("Secondary")
        self.val_gn = ui.QLabel("$ 0.00")
        self.val_gn.setStyleSheet("font-size: 20pt; font-weight: bold; color: #10B981;")
        card_gn_layout.addWidget(lbl_gn)
        card_gn_layout.addWidget(self.val_gn)

        cards_layout_1.addWidget(card_inv)
        cards_layout_1.addWidget(card_sales_30d)
        cards_layout_1.addWidget(card_gn)
        
        # Row 2
        cards_layout_2 = QHBoxLayout()

        # Ventas 7d
        card_sales = ui.Card()
        card_sales_layout = QVBoxLayout(card_sales)
        lbl_sales = ui.QLabel("Ventas (7 días)")
        lbl_sales.setObjectName("Secondary")
        self.val_sales = ui.QLabel("$ 0.00")
        self.val_sales.setStyleSheet("font-size: 20pt; font-weight: bold; color: #10B981;")
        card_sales_layout.addWidget(lbl_sales)
        card_sales_layout.addWidget(self.val_sales)

        # Deuda Total
        card_debt = ui.Card()
        card_debt_layout = QVBoxLayout(card_debt)
        lbl_debt = ui.QLabel("Deuda Total")
        lbl_debt.setObjectName("Secondary")
        self.val_debt = ui.QLabel("$ 0.00")
        self.val_debt.setStyleSheet("font-size: 20pt; font-weight: bold; color: #EF4444;")
        self.lbl_debt_alert = ui.QLabel("")
        self.lbl_debt_alert.setStyleSheet("color: #EF4444; font-weight: bold; font-size: 9pt;")
        self.lbl_debt_alert.setWordWrap(True)
        card_debt_layout.addWidget(lbl_debt)
        card_debt_layout.addWidget(self.val_debt)
        card_debt_layout.addWidget(self.lbl_debt_alert)

        # Alertas de Stock
        card_stock = ui.Card()
        card_stock_layout = QVBoxLayout(card_stock)
        lbl_stock = ui.QLabel("Alertas de Stock")
        lbl_stock.setObjectName("Secondary")
        self.val_stock = ui.QLabel("0 Productos")
        self.val_stock.setStyleSheet("font-size: 20pt; font-weight: bold; color: #F59E0B;")
        card_stock_layout.addWidget(lbl_stock)
        card_stock_layout.addWidget(self.val_stock)
        
        card_inv.clicked.connect(self.show_investment_details)
        card_sales.clicked.connect(lambda: self.show_sales_details(7))
        card_sales_30d.clicked.connect(lambda: self.show_sales_details(30))
        card_gn.clicked.connect(self.show_profit_details)
        card_stock.clicked.connect(self.show_stock_alerts)
        card_debt.clicked.connect(self.show_debt_details)
        
        cards_layout_2.addWidget(card_sales)
        cards_layout_2.addWidget(card_debt)
        cards_layout_2.addWidget(card_stock)

        layout.addLayout(cards_layout_1)
        layout.addLayout(cards_layout_2)

        # Gráficas
        charts_grid = QHBoxLayout()
        
        self.inv_profit_chart = MplCanvas(self, width=5, height=4)
        charts_grid.addWidget(self.inv_profit_chart)
        
        self.sales_chart = MplCanvas(self, width=5, height=4)
        charts_grid.addWidget(self.sales_chart)
        
        layout.addLayout(charts_grid)
        
        layout.addStretch()
        
        scroll.setWidget(page)
        return scroll

    def update_dashboard_data(self):
        """Actualiza las métricas y las gráficas del dashboard."""
        # 1. Inversión Total
        inv = self.db.get_investment_data()
        self.val_inv.setText(f"$ {inv:,.2f}")
        
        # 2. Ventas (7 días)
        sales_7d = self.db.get_sales_data(7)
        total_sales = sum(d[1] for d in sales_7d)
        self.val_sales.setText(f"$ {total_sales:,.2f}")
        
        # 3. Alertas de Stock
        alerts = self.db.get_stock_alerts()
        self.val_stock.setText(f"{len(alerts)} Productos")
        
        debt = self.db.get_debts_total()
        self.val_debt.setText(f"$ {debt:,.2f}")
        
        if hasattr(self, 'val_sales_30d') and hasattr(self, 'val_gn'):
            sales_30d = self.db.get_sales_data(30)
            total_sales_30d = sum(d[1] for d in sales_30d)
            ganancia_neta = self.db.get_profit_data(30)
            self.val_sales_30d.setText(f"$ {total_sales_30d:,.2f}")
            self.val_gn.setText(f"$ {ganancia_neta:,.2f}")
            
        upcoming = self.db.get_upcoming_debts()
        if upcoming:
            self.lbl_debt_alert.setText(f"⚠️ {len(upcoming)} deuda(s) vencen pronto")
            self.lbl_debt_alert.show()
        else:
            self.lbl_debt_alert.hide()

        # 8. Actualizar Gráficas
        # 8.1 Ventas Diarias (7 días)
        self.sales_chart.plot_sales(sales_7d)
        
        # 8.2 Inversión vs Ganancia Neta
        # Asegurarnos de que las variables existan para la gráfica
        gn_val = 0.0
        if hasattr(self, 'val_gn'):
            gn_val = self.db.get_profit_data(30) # o del tiempo que desees
            
        self.inv_profit_chart.plot_investment_vs_profit(inv, gn_val)

    @staticmethod
    def _sanitize_excel_value(val):
        """AUD-SEC-04: Previene Formula Injection en exportaciones Excel (.xlsx)."""
        if isinstance(val, str) and val.startswith(("=", "+", "@")):
            return "'" + val
        return val

    def export_dashboard_excel(self):
        try:
            import pandas as pd
            file_path, _ = QFileDialog.getSaveFileName(
                self, "Exportar Reporte a Excel", "Reporte_Dashboard.xlsx", "Excel Files (*.xlsx);;All Files (*)"
            )
            if not file_path:
                return
            
            with pd.ExcelWriter(file_path, engine='openpyxl') as writer:
                # 1. Reporte de Inversión e Inventario (Módulo C)
                inv_report = self.db.get_inventory_investment_report()
                if inv_report:
                    inv_rows = []
                    for r in inv_report:
                        inv_rows.append({
                            'ID': r['product_id'],
                            'SKU': self._sanitize_excel_value(r['sku']),
                            'Producto': self._sanitize_excel_value(r['name']),
                            'Existencia Actual': r['current_stock'],
                            'Costo Unitario Real': f"${r['effective_unit_cost']:,.2f}" if r['has_cost'] and r['effective_unit_cost'] is not None else 'SIN COSTO REGISTRADO',
                            'Inversión Total': f"${r['total_investment']:,.2f}" if r['has_cost'] and r['total_investment'] is not None else 'SIN COSTO REGISTRADO',
                            'Fuente Costo': self._sanitize_excel_value(r['cost_source']),
                            'Precio Venta': r['selling_price']
                        })
                    df_inv = pd.DataFrame(inv_rows)
                    df_inv.to_excel(writer, sheet_name='Inversion_Inventario', index=False)

                # 2. Datos completos de Catálogo de Inventario (18 columnas sincronizadas)
                products = self.db.get_all_products()
                if products:
                    prod_cols = [
                        'ID', 'Imagen', 'SKU', 'Nombre', 'Tipo Compra', 'Stock Actual',
                        'Precio Costo Base', 'Precio Venta', 'Stock Minimo', 'Impuesto %',
                        'Costo Max Historico', 'Stock Entrante', 'Proxima Entrega',
                        'Marca', 'Modelo', 'Voltaje', 'Cant Combo', 'Cant Individual'
                    ]
                    sanitized_prods = [tuple(self._sanitize_excel_value(v) for v in row) for row in products]
                    df_prod = pd.DataFrame(sanitized_prods, columns=prod_cols[:len(products[0])])
                    df_prod.to_excel(writer, sheet_name='Inventario', index=False)
                
                # 3. Datos de Deudas (9 columnas sincronizadas)
                debts = self.db.get_detailed_debts()
                if debts:
                    debt_cols = [
                        'ID Único', 'Fecha', 'Concepto / Proveedor', 'Costo Total',
                        'Tarjeta / Método', 'Pagado (1=Sí, 0=No)', 'Vencimiento',
                        'Origen', 'ID Registro'
                    ]
                    sanitized_debts = [tuple(self._sanitize_excel_value(v) for v in row) for row in debts]
                    df_debts = pd.DataFrame(sanitized_debts, columns=debt_cols[:len(debts[0])])
                    df_debts.to_excel(writer, sheet_name='Deudas', index=False)
                    
            QMessageBox.information(self, "Éxito", f"Reporte exportado correctamente a:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Ocurrió un error al exportar a Excel:\n{e}")

    def export_dashboard_pdf(self):
        try:
            from reportlab.lib.pagesizes import letter
            from reportlab.pdfgen import canvas
            
            file_path, _ = QFileDialog.getSaveFileName(
                self, "Generar Reporte PDF", "Reporte_Dashboard.pdf", "PDF Files (*.pdf);;All Files (*)"
            )
            if not file_path:
                return
                
            c = canvas.Canvas(file_path, pagesize=letter)
            c.setFont("Helvetica-Bold", 16)
            c.drawString(50, 750, "Reporte de Dashboard - ProVision")
            
            c.setFont("Helvetica", 12)
            y = 700
            
            c.drawString(50, y, f"Inversión / Inventario: {self.val_inv.text()}")
            y -= 25
            c.drawString(50, y, f"Ventas (30 días): {self.val_sales_30d.text()}")
            y -= 25
            c.drawString(50, y, f"Ganancia Neta (30 días): {self.val_gn.text()}")
            y -= 25
            c.drawString(50, y, f"Ventas (7 días): {self.val_sales.text()}")
            y -= 25
            c.drawString(50, y, f"Deuda Total: {self.val_debt.text()}")
            y -= 25
            c.drawString(50, y, f"Alertas de Stock: {self.val_stock.text()}")
            
            c.save()
            QMessageBox.information(self, "Éxito", f"Reporte PDF generado correctamente a:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Ocurrió un error al generar PDF:\n{e}")

    def show_investment_details(self):
        dialog = InvestmentDetailDialog(self)
        dialog.exec()

    def show_sales_details(self, days=7):
        dialog = SalesDetailDialog(self, initial_days=days)
        dialog.exec()

    def show_stock_alerts(self):
        self.display_page(1) # Ir a Inventario
        self.menu_list.setCurrentRow(1)

    def show_debt_details(self):
        dialog = DebtDetailDialog(self)
        dialog.exec()

    def show_profit_details(self):
        dialog = ProfitDetailDialog(self)
        dialog.exec()

    def load_inventory_data(self):
        """Carga los productos desde la DB a la tabla con estilo moderno."""
        products = self.db.get_all_products()
        self.inventory_table.setRowCount(0)
        self.inventory_table.verticalHeader().setDefaultSectionSize(60)
        
        for row_data in products:
            row_idx = self.inventory_table.rowCount()
            self.inventory_table.insertRow(row_idx)
            
            p_id, img_path, sku, name, purchase_type, stock, cost, price, min_stock, tax_pct, max_cost, incoming_stock, next_delivery, marca, modelo, voltaje, combo_qty, indiv_qty = row_data
            
            # Cálculo de valores identificando productos sin costo registrado sin inventar ceros silenciosos
            effective_base_cost = cost if (cost and cost > 0) else (max_cost if (max_cost and max_cost > 0) else None)
            has_registered_cost = effective_base_cost is not None and effective_base_cost > 0
            cost_with_tax = (max_cost if (max_cost and max_cost > 0) else (effective_base_cost * (1 + tax_pct / 100.0))) if has_registered_cost else 0.0
            profit_per_unit = (price - cost_with_tax) if has_registered_cost else 0.0

            # 1. Imagen (Thumbnail más grande)
            if img_path and os.path.exists(img_path):
                img_label = ui.QLabel()
                pixmap = QPixmap(img_path)
                img_label.setPixmap(pixmap.scaled(50, 50, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.inventory_table.setCellWidget(row_idx, 0, img_label)
            
            # 2. Datos de texto con formato
            stock_text = str(stock)
            pending_text = "-"
            if incoming_stock and incoming_stock > 0:
                short_date = str(next_delivery)[:10] if next_delivery else "Pronto"
                pending_text = f"{incoming_stock} (para {short_date})"

            cost_str = f"$ {effective_base_cost:,.2f}" if has_registered_cost else "⚠️ Sin costo"
            cost_tax_str = f"$ {cost_with_tax:,.2f}" if has_registered_cost else "⚠️ Sin costo"
            profit_str = f"$ {profit_per_unit:,.2f}" if has_registered_cost else "N/D"

            # SKU, Producto, Marca, Modelo, Voltaje, Categoría/Tipo, Stock, Costo, Venta
            display_data = [
                (str(sku), Qt.AlignmentFlag.AlignCenter),
                (str(name), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                (str(marca) if marca else "-", Qt.AlignmentFlag.AlignCenter),
                (str(modelo) if modelo else "-", Qt.AlignmentFlag.AlignCenter),
                (str(voltaje) if voltaje else "-", Qt.AlignmentFlag.AlignCenter),
                (stock_text, Qt.AlignmentFlag.AlignCenter),
                (pending_text, Qt.AlignmentFlag.AlignCenter),
                (f"{indiv_qty} 🔍", Qt.AlignmentFlag.AlignCenter),
                (f"{combo_qty} 🔍", Qt.AlignmentFlag.AlignCenter),
                (cost_str, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                (cost_tax_str, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                (f"$ {price:,.2f}", Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                (profit_str, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            ]
            
            # Lógica de colores para el stock
            stock_color = QColor("#10B981") # Verde (Normal)
            if stock <= 0:
                stock_color = QColor("#EF4444") # Rojo (Agotado)
            elif stock <= min_stock:
                stock_color = QColor("#F59E0B") # Ámbar (Bajo)
            
            for col, (text, align) in enumerate(display_data, start=1):
                item = QTableWidgetItem(text)
                item.setTextAlignment(align)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                
                # Resaltar la celda de stock
                if col == 6:
                    item.setForeground(QBrush(stock_color))
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                    
                # Indicador visual para las celdas de Historial
                if col in (8, 9):
                    font = item.font()
                    font.setUnderline(True)
                    item.setFont(font)
                    item.setForeground(QBrush(QColor("#0EA5E9")))
                    item.setData(Qt.ItemDataRole.UserRole, (p_id, name))
                
                self.inventory_table.setItem(row_idx, col, item)
            
            # 3. Columna de Acciones
            actions_widget = QWidget()
            actions_layout = QHBoxLayout(actions_widget)
            actions_layout.setContentsMargins(4, 4, 4, 4)
            actions_layout.setSpacing(5)
            
            btn_edit = ui.TableActionButton("Editar")
            btn_edit.clicked.connect(lambda checked, pid=p_id: self.open_edit_product_dialog(pid))
            
            btn_lotes = ui.TableActionButton("📦 Ver Lotes")
            btn_lotes.setStyleSheet("background-color: #10B981; color: white; border-radius: 5px; padding: 5px;")
            btn_lotes.clicked.connect(lambda checked, pid=p_id: self.open_batches_dialog(pid))
            
            actions_layout.addWidget(btn_edit)
            actions_layout.addWidget(btn_lotes)
            self.inventory_table.setCellWidget(row_idx, 14, actions_widget)
        
        # Altura ya manejada por verticalHeader().setDefaultSectionSize(40)

    def on_inventory_cell_clicked(self, row, column):
        if column in (8, 9): # Indiv o Combo
            item = self.inventory_table.item(row, column)
            if item:
                data = item.data(Qt.ItemDataRole.UserRole)
                if data:
                    p_id, p_name = data
                    mode = 'individual' if column == 8 else 'combo'
                    dialog = PurchaseHistoryDialog(self, self.db, p_id, p_name, mode)
                    dialog.exec()

    def filter_inventory(self, text):
        query = text.lower()
        for row in range(self.inventory_table.rowCount()):
            match = False
            for col in [1, 2, 3, 4]: # SKU, Producto, Marca, Modelo
                item = self.inventory_table.item(row, col)
                if item and query in item.text().lower():
                    match = True
                    break
            self.inventory_table.setRowHidden(row, not match)
            
    def open_batches_dialog(self, product_id):
        dialog = ProductBatchesDialog(self.db, product_id, self)
        dialog.exec()

    def open_inventory_adjustment_kardex(self, product_id=None):
        dialog = InventoryAdjustmentKardexDialog(self.db, self, preselect_product_id=product_id)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.load_inventory_data()
            self.update_dashboard_data()
            if hasattr(self, 'finances_tab') and self.finances_tab:
                self.finances_tab.load_data()

    def open_caja_history_dialog(self):
        dialog = CajaHistoryAndTicketsDialog(self.db, self)
        dialog.exec()
        self.load_inventory_data()
        self.update_dashboard_data()
        self.update_caja_view()
        self.update_global_caja_status()

    def create_inventory(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 30, 30, 30)
        
        top_layout = QHBoxLayout()
        title = ui.QLabel("Inventario de Productos")
        title.setObjectName("Title")
        
        search = ui.SearchField("Buscar por SKU, Nombre, Marca o Modelo...")
        search.setFixedWidth(300)
        search.textChanged.connect(self.filter_inventory)
        
        btn_add = ui.PrimaryButton("+ Nuevo Producto")
        btn_add.clicked.connect(self.open_new_product_dialog)
        
        btn_pending = ui.PrimaryButton("📦 Pedidos Pendientes")
        btn_pending.setObjectName("Secondary")
        btn_pending.clicked.connect(self.open_pending_orders)

        self.btn_kardex_adj = ui.PrimaryButton("📋 Ajustar Stock / Merma (Kardex)")
        self.btn_kardex_adj.setStyleSheet("background-color: #D97706; color: white; font-weight: bold; padding: 8px 14px; border-radius: 6px;")
        self.btn_kardex_adj.clicked.connect(lambda: self.open_inventory_adjustment_kardex())
        
        top_layout.addWidget(title)
        top_layout.addStretch()
        top_layout.addWidget(search)
        top_layout.addWidget(self.btn_kardex_adj)
        top_layout.addWidget(btn_pending)
        top_layout.addWidget(btn_add)
        layout.addLayout(top_layout)
        
        # Tabla Modernizada
        self.inventory_table = QTableWidget(0, 15)
        self.inventory_table.setHorizontalHeaderLabels([
            "Imagen", "SKU", "Producto", "Marca", "Modelo", "Voltaje", "Stock", "P. Pendiente", "Individual", "Combo", "Costo", "Costo c/Imp.", "Venta", "Ganancia", "Acciones"
        ])
        header = self.inventory_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(14, QHeaderView.ResizeMode.ResizeToContents)
        self.inventory_table.setColumnWidth(0, 70)
        
        self.inventory_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.inventory_table.itemDoubleClicked.connect(self.on_inventory_double_click)
        self.inventory_table.cellClicked.connect(self.on_inventory_cell_clicked)
        layout.addWidget(self.inventory_table)
        
        return page

    def create_pos(self):
        page = QWidget()
        main_layout = QHBoxLayout(page)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        splitter = QSplitter(Qt.Orientation.Horizontal)
        
        # Lado Izquierdo: Lista de Venta
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(20, 20, 20, 20)
        
        pos_header_layout = QHBoxLayout()
        title = ui.QLabel("Nueva Venta")
        title.setObjectName("Title")
        pos_header_layout.addWidget(title)
        pos_header_layout.addStretch()
        
        self.btn_pos_return = ui.PrimaryButton("↩️ Devolución de Cliente")
        self.btn_pos_return.setStyleSheet(
            "background-color: #D97706; color: white; font-weight: bold; padding: 8px 14px; border-radius: 6px;"
        )
        self.btn_pos_return.setToolTip(
            "Permite devolver uno o varios productos de un ticket ya cobrado, reintegrando stock, lotes FIFO, impuestos y caja."
        )
        self.btn_pos_return.clicked.connect(lambda: self.open_customer_return_dialog())
        pos_header_layout.addWidget(self.btn_pos_return)

        self.btn_pos_returns_report = ui.PrimaryButton("📊 Historial Devoluciones")
        self.btn_pos_returns_report.setObjectName("Secondary")
        self.btn_pos_returns_report.setToolTip("Consultar el reporte histórico de devoluciones por día, mes o rango de fechas.")
        self.btn_pos_returns_report.clicked.connect(self.show_returns_report)
        pos_header_layout.addWidget(self.btn_pos_returns_report)

        btn_test_scanner = ui.PrimaryButton("🔍 Probar Lector / Consultar Precio (Modo Prueba)")
        btn_test_scanner.setObjectName("Secondary")
        btn_test_scanner.setToolTip("Permite probar el lector de códigos de barras, consultar precios y previsualizar etiquetas sin afectar las ventas reales.")
        btn_test_scanner.clicked.connect(self.open_barcode_scanner_test_dialog)
        pos_header_layout.addWidget(btn_test_scanner)
        left_layout.addLayout(pos_header_layout)
        
        self.barcode_input = ui.QLineEdit()
        self.barcode_input.setPlaceholderText("Escanee Código de Barras (lector HID) o ingrese SKU / Nombre...")
        self.barcode_input.setStyleSheet("font-size: 14pt; padding: 15px; border: 2px solid #0EA5E9;")
        self.barcode_input.returnPressed.connect(self.add_to_cart)
        
        # --- Autocomplete for POS ---
        self.pos_product_completer_model = QStringListModel()
        self.pos_product_completer = QCompleter(self.pos_product_completer_model, self)
        self.pos_product_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.pos_product_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.pos_product_completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.barcode_input.setCompleter(self.pos_product_completer)
        
        self.barcode_input.textEdited.connect(self.on_pos_product_text_edited)
        self.pos_product_completer.activated.connect(self.on_pos_product_selected)
        
        left_layout.addWidget(self.barcode_input)
        
        self.pos_last_scan_lbl = ui.QLabel("💡 Listo para escanear: Los lectores USB/inalámbricos funcionan automáticamente como entrada de teclado.")
        self.pos_last_scan_lbl.setStyleSheet(
            "background-color: #F0F9FF; color: #0369A1; border: 1px solid #BAE6FD; "
            "border-radius: 6px; padding: 8px 12px; font-weight: bold; font-size: 10pt;"
        )
        left_layout.addWidget(self.pos_last_scan_lbl)
        
        self.sale_table = QTableWidget(0, 6)
        self.sale_table.setHorizontalHeaderLabels(["SKU", "Artículo", "Cant.", "Precio Venta", "Costo Ref.", "Subtotal"])
        self.sale_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.sale_table.verticalHeader().setDefaultSectionSize(35)
        self.sale_table.itemChanged.connect(self.on_sale_table_item_changed)
        self.sale_table.currentCellChanged.connect(self.on_pos_cart_row_selected)
        left_layout.addWidget(self.sale_table)
        
        # Lado Derecho: Checkout
        right_widget = ui.Card()
        right_widget.setFixedWidth(350)
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(20, 20, 20, 20)
        
        total_lbl = ui.QLabel("TOTAL")
        total_lbl.setObjectName("Secondary")
        self.total_val = ui.QLabel("$ 0.000")
        self.total_val.setStyleSheet("font-size: 32pt; font-weight: bold; color: #0EA5E9;")
        
        right_layout.addWidget(total_lbl)
        right_layout.addWidget(self.total_val)

        # --- CAMPO DISCRETO: COSTO DE ADQUISICIÓN CON BOTÓN DE OJO (FASE 3) ---
        from PyQt6.QtWidgets import QPushButton
        self.pos_cost_frame = QFrame()
        cost_row = QHBoxLayout(self.pos_cost_frame)
        cost_row.setContentsMargins(0, 4, 0, 4)
        cost_row.setSpacing(6)

        self.lbl_pos_acq_cost_title = ui.QLabel("Costo de adquisición:")
        self.lbl_pos_acq_cost_title.setObjectName("Secondary")
        self.lbl_pos_acq_cost_title.setStyleSheet("font-size: 9.5pt; font-weight: bold;")

        self.lbl_pos_acq_cost_val = ui.QLabel("••••••••")
        self.lbl_pos_acq_cost_val.setStyleSheet("font-size: 10pt; font-weight: bold; color: #64748B;")

        self.btn_toggle_pos_cost = QPushButton("👁")
        self.btn_toggle_pos_cost.setFixedSize(30, 26)
        self.btn_toggle_pos_cost.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_pos_cost.setToolTip("Mostrar / Ocultar costo de adquisición")
        self.btn_toggle_pos_cost.setStyleSheet(
            "QPushButton { background-color: transparent; border: 1px solid #94A3B8; "
            "border-radius: 4px; padding: 0px; font-size: 10pt; }"
            "QPushButton:hover { border-color: #0EA5E9; background-color: rgba(14, 165, 233, 0.12); }"
        )
        self.btn_toggle_pos_cost.clicked.connect(self.toggle_pos_cost_visibility)

        cost_row.addWidget(self.lbl_pos_acq_cost_title)
        cost_row.addWidget(self.lbl_pos_acq_cost_val)
        cost_row.addWidget(self.btn_toggle_pos_cost)
        cost_row.addStretch()
        right_layout.addWidget(self.pos_cost_frame)

        right_layout.addSpacing(10)
        
        right_layout.addWidget(ui.QLabel("Cliente Asignado:"))
        customer_layout = QHBoxLayout()
        self.pos_customer = ui.QLineEdit()
        self.pos_customer.setPlaceholderText("Consumidor Final (Buscar cliente...)")
        self.pos_customer.setMinimumHeight(35)
        
        self.pos_customer_completer_model = QStringListModel()
        self.pos_customer_completer = QCompleter(self.pos_customer_completer_model, self)
        self.pos_customer_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.pos_customer_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.pos_customer_completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.pos_customer.setCompleter(self.pos_customer_completer)
        
        btn_new_customer = ui.PrimaryButton("+")
        btn_new_customer.setFixedWidth(40)
        btn_new_customer.clicked.connect(self.pos_add_customer)
        
        customer_layout.addWidget(self.pos_customer)
        customer_layout.addWidget(btn_new_customer)
        right_layout.addLayout(customer_layout)
        
        right_layout.addWidget(ui.QLabel("Descuento Aplicado ($):"))
        self.pos_discount = ui.QLineEdit()
        self.pos_discount.setPlaceholderText("0.00")
        self.pos_discount.setMinimumHeight(35)
        self.pos_discount.textChanged.connect(self.update_cart_table)
        right_layout.addWidget(self.pos_discount)

        # --- SECCIÓN SALES TAX (TAX / NO TAX) ---
        from PyQt6.QtWidgets import QRadioButton, QButtonGroup
        self.pos_tax_box = QFrame()
        tax_box = self.pos_tax_box
        tax_box.setObjectName("Card")
        tax_box_layout = QVBoxLayout(tax_box)
        tax_box_layout.setContentsMargins(8, 8, 8, 8)
        tax_box_layout.setSpacing(6)

        lbl_tax_header = ui.QLabel("🏛️ Sales Tax:")
        lbl_tax_header.setStyleSheet("font-weight: bold; color: #0F172A; font-size: 10pt; border: none;")
        tax_box_layout.addWidget(lbl_tax_header)

        rb_row = QHBoxLayout()
        self.pos_rb_tax = QRadioButton("TAX")
        self.pos_rb_notax = QRadioButton("NO TAX")
        self.pos_rb_tax.setStyleSheet("font-weight: bold; color: #0284C7;")
        self.pos_rb_notax.setStyleSheet("font-weight: bold; color: #475569;")
        self.pos_tax_btn_group = QButtonGroup(self)
        self.pos_tax_btn_group.addButton(self.pos_rb_tax)
        self.pos_tax_btn_group.addButton(self.pos_rb_notax)
        rb_row.addWidget(self.pos_rb_tax)
        rb_row.addWidget(self.pos_rb_notax)
        tax_box_layout.addLayout(rb_row)

        self.lbl_pos_subtotal = ui.QLabel("Subtotal: $ 0.000")
        self.lbl_pos_subtotal.setStyleSheet("font-size: 9.5pt; font-weight: bold; color: #334155; border: none;")
        self.lbl_pos_tax_breakdown = ui.QLabel("Impuestos: $ 0.000")
        self.lbl_pos_tax_breakdown.setWordWrap(True)
        self.lbl_pos_tax_breakdown.setStyleSheet("font-size: 8.5pt; color: #0369A1; border: none;")
        tax_box_layout.addWidget(self.lbl_pos_subtotal)
        tax_box_layout.addWidget(self.lbl_pos_tax_breakdown)

        # Panel de Motivo de Exención cuando se selecciona NO TAX
        self.pos_notax_frame = QWidget()
        notax_l = QVBoxLayout(self.pos_notax_frame)
        notax_l.setContentsMargins(0, 2, 0, 0)
        notax_l.setSpacing(4)
        lbl_ex = QLabel("Motivo NO TAX:")
        lbl_ex.setStyleSheet("font-size: 8.5pt; font-weight: bold; color: #64748B; border: none;")
        self.pos_notax_reason = QComboBox()
        self.pos_notax_reason.addItems(["Exempt Sale", "Resale Certificate", "Non-Taxable Product", "Other"])
        self.pos_notax_cert = ui.QLineEdit()
        self.pos_notax_cert.setPlaceholderText("Certificado / Referencia # (Opcional)")
        self.pos_notax_cert.setMinimumHeight(28)
        notax_l.addWidget(lbl_ex)
        notax_l.addWidget(self.pos_notax_reason)
        notax_l.addWidget(self.pos_notax_cert)
        tax_box_layout.addWidget(self.pos_notax_frame)

        right_layout.addWidget(tax_box)
        
        right_layout.addSpacing(10)
        
        btn_pay = ui.PrimaryButton("COBRAR (F5)")
        btn_pay.setFixedHeight(60)
        btn_pay.setStyleSheet("font-size: 16pt;")
        btn_pay.clicked.connect(self.process_sale)
        
        btn_clear = ui.AlertButton("Cancelar Venta")
        btn_clear.clicked.connect(self.clear_sale)

        btn_remove_item = ui.TableActionButton("❌ Quitar Artículo Seleccionado (Supr)")
        btn_remove_item.setMinimumHeight(34)
        btn_remove_item.setToolTip("Elimina del carrito el producto seleccionado actualmente (o escriba cantidad 0 en la tabla)")
        btn_remove_item.clicked.connect(self.remove_selected_cart_item)
        
        right_layout.addWidget(btn_pay)
        right_layout.addWidget(btn_remove_item)
        right_layout.addWidget(btn_clear)
        right_layout.addStretch()
        
        splitter.addWidget(left_widget)
        splitter.addWidget(right_widget)
        main_layout.addWidget(splitter)
        
        self.cart_items = [] # Almacena (id, sku, name, qty, price, max_cost)
        self._last_pos_scan_time = 0.0
        self._last_pos_scan_query = ""
        self._current_pos_tax_calc = None

        self.pos_rb_tax.toggled.connect(self.on_pos_tax_mode_toggled)
        self.refresh_pos_tax_ui()
        
        return page

    def refresh_pos_tax_ui(self):
        """Selecciona automáticamente TAX si existe configuración fiscal activa y predeterminada."""
        if not hasattr(self, 'pos_rb_tax'):
            return
        active_cfg = self.db.get_default_tax_configuration()
        self.pos_rb_tax.blockSignals(True)
        self.pos_rb_notax.blockSignals(True)
        if active_cfg:
            self.pos_rb_tax.setChecked(True)
            self.pos_notax_frame.setVisible(False)
        else:
            self.pos_rb_notax.setChecked(True)
            self.pos_notax_frame.setVisible(True)
        self.pos_rb_tax.blockSignals(False)
        self.pos_rb_notax.blockSignals(False)
        if hasattr(self, 'sale_table'):
            self.update_cart_table()

    def on_pos_tax_mode_toggled(self, checked):
        if checked:
            active_cfg = self.db.get_default_tax_configuration()
            if not active_cfg:
                QMessageBox.information(
                    self,
                    "Sin Configuración Fiscal Activa",
                    "No existe una configuración fiscal activa para esta sucursal.\n"
                    "El sistema continuará en modo NO TAX sin inventar porcentajes.\n"
                    "Puede configurar tasas en Finanzas -> Tax Management."
                )
                self.pos_rb_tax.blockSignals(True)
                self.pos_rb_notax.blockSignals(True)
                self.pos_rb_notax.setChecked(True)
                self.pos_rb_tax.blockSignals(False)
                self.pos_rb_notax.blockSignals(False)
                self.pos_notax_frame.setVisible(True)
            else:
                self.pos_notax_frame.setVisible(False)
        else:
            self.pos_notax_frame.setVisible(True)
        self.update_cart_table()

    def on_pos_product_text_edited(self, text):
        if not text or len(text) < 2:
            self.pos_product_completer_model.setStringList([])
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
            
        self.pos_product_completer_model.setStringList(suggestions)
        self.pos_product_completer.complete()

    def on_pos_product_selected(self, text):
        if " | " not in text:
            return
        parts = text.split(" | ")
        sku = parts[0].strip()
        name = parts[1].strip() if len(parts) > 1 else ""
        
        query = sku if sku else name
        self.barcode_input.setText(query)
        self.add_to_cart()

    def add_to_cart(self):
        import time
        raw_query = self.barcode_input.text().strip()
        if not raw_query: return
        query = raw_query.split(" | ")[0].strip() if " | " in raw_query else raw_query
        if not query and " | " in raw_query:
            parts = raw_query.split(" | ")
            query = parts[1].strip() if len(parts) > 1 else raw_query
        
        # Protección anti-duplicado accidental cuando el lector envía Enter mientras el QCompleter está activo
        now_ts = time.monotonic()
        if query == getattr(self, '_last_pos_scan_query', '') and (now_ts - getattr(self, '_last_pos_scan_time', 0.0)) < 0.18:
            self.barcode_input.clear()
            return
        self._last_pos_scan_time = now_ts
        self._last_pos_scan_query = query
        
        if hasattr(self, 'pos_product_completer') and self.pos_product_completer.popup():
            self.pos_product_completer.popup().hide()
        
        product = self.db.get_product_for_pos(query)
        if product:
            p_id, p_name, _, price, real_sku, current_stock, max_cost = product
            
            if price <= 0:
                QMessageBox.warning(self, "Precio Cero", f"No se puede vender el producto '{p_name}' porque tiene precio de $0.00.\nPor favor registre una compra o configure su precio en el catálogo.")
                self.barcode_input.clear()
                return
                
            # Verificar existencia actual en base al stock real - cantidad ya en carrito
            in_cart = 0
            for item in self.cart_items:
                if item[0] == p_id:
                    in_cart = item[3]
            
            if current_stock - in_cart <= 0:
                QMessageBox.warning(self, "Sin Existencia", "Producto sin existencia. No es posible realizar la venta. Revisa la fecha estimada de entrega de la orden o la llegada de algún pedido pendiente.")
                self.barcode_input.clear()
                return
                
            # Buscar si ya está en el carrito
            found = False
            new_qty_in_cart = 1
            for i, item in enumerate(self.cart_items):
                # item: (id, sku, name, qty, price, max_cost)
                if item[0] == p_id:
                    new_qty_in_cart = item[3] + 1
                    self.cart_items[i] = (p_id, item[1], p_name, new_qty_in_cart, price, max_cost)
                    found = True
                    break
            
            if not found:
                self.cart_items.append((p_id, real_sku, p_name, 1, price, max_cost))

            # Al escanear o cambiar de producto, actualizar costo de adquisición actual y ocultarlo por defecto (FASE 3)
            self._current_pos_product_cost = float(max_cost or 0.0)
            self.pos_cost_visible = False
            self.update_pos_cost_display()
            
            if hasattr(self, 'pos_last_scan_lbl'):
                self.pos_last_scan_lbl.setText(
                    f"✅ Leído: [{real_sku}] {p_name}  |  💲 Precio Venta: ${price:,.2f}  |  📦 En carrito: {new_qty_in_cart} (Disponible: {current_stock - new_qty_in_cart})"
                )
                self.pos_last_scan_lbl.setStyleSheet(
                    "background-color: #ECFDF5; color: #065F46; border: 1px solid #6EE7B7; "
                    "border-radius: 6px; padding: 8px 12px; font-weight: bold; font-size: 10pt;"
                )
            
            self.update_cart_table()
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(0, self.barcode_input.clear)
            self.barcode_input.setFocus()
        else:
            if hasattr(self, 'pos_last_scan_lbl'):
                self.pos_last_scan_lbl.setText(f"⚠️ Código o producto no encontrado: '{query}'")
                self.pos_last_scan_lbl.setStyleSheet(
                    "background-color: #FEF2F2; color: #991B1B; border: 1px solid #FECACA; "
                    "border-radius: 6px; padding: 8px 12px; font-weight: bold; font-size: 10pt;"
                )
            QMessageBox.warning(self, "No Encontrado", f"No se encontró ningún producto con: '{query}'")
            self.barcode_input.selectAll()
            self.barcode_input.setFocus()

    def update_cart_table(self):
        self.sale_table.blockSignals(True)
        self.sale_table.setRowCount(0)
        total = 0
        for p_id, sku, name, qty, price, max_cost in self.cart_items:
            row = self.sale_table.rowCount()
            self.sale_table.insertRow(row)
            subtotal = qty * price
            total += subtotal
            
            cost_cell_text = f"$ {max_cost:,.3f}" if getattr(self, 'pos_cost_visible', False) else "••••••••"
            # Alineación: SKU centro, Articulo izquierda, Cant. centro, Precio Venta derecha, Costo derecha, Subtotal derecha
            items = [
                (sku, Qt.AlignmentFlag.AlignCenter, False),
                (name, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, False),
                (str(qty), Qt.AlignmentFlag.AlignCenter, True),
                (f"$ {price:,.3f}", Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, False),
                (cost_cell_text, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, False),
                (f"$ {subtotal:,.3f}", Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, False)
            ]
            
            for col, (text, align, is_editable) in enumerate(items):
                item = QTableWidgetItem(text)
                item.setTextAlignment(align)
                
                flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                if is_editable:
                    flags |= Qt.ItemFlag.ItemIsEditable
                item.setFlags(flags)
                
                self.sale_table.setItem(row, col, item)
            
        discount = 0.0
        try:
            if self.pos_discount.text().strip():
                discount = float(self.pos_discount.text().strip())
        except ValueError:
            pass

        tax_mode = "TAX" if (hasattr(self, 'pos_rb_tax') and self.pos_rb_tax.isChecked()) else "NO_TAX"
        db_items = [(item[0], item[3], item[4]) for item in self.cart_items]
        tax_calc = self.db.calculate_sale_taxes(items=db_items, discount=discount, tax_mode=tax_mode)
        self._current_pos_tax_calc = tax_calc

        net_sub = tax_calc["subtotal_amount"]
        tot_tax = tax_calc["total_tax"]
        final_total = tax_calc["total_amount"]

        if hasattr(self, 'lbl_pos_subtotal'):
            self.lbl_pos_subtotal.setText(f"Subtotal Neto: $ {net_sub:,.3f}")
        if hasattr(self, 'lbl_pos_tax_breakdown'):
            if tax_calc["tax_mode"] == "TAX" and tax_calc["tax_breakdown"]:
                lines = [f"• {b['tax_name']} ({b['rate']:.3f}%): ${b['tax_amount']:,.3f}" for b in tax_calc["tax_breakdown"]]
                lines.append(f"Total Tax ({tax_calc['combined_rate']:.3f}%): $ {tot_tax:,.3f}")
                self.lbl_pos_tax_breakdown.setText("\n".join(lines))
            else:
                self.lbl_pos_tax_breakdown.setText("Impuestos (NO TAX): $ 0.000")

        self.total_val.setText(f"$ {final_total:,.3f}")
        self.update_pos_cost_display()
        self.sale_table.blockSignals(False)

    def toggle_pos_cost_visibility(self):
        """Alterna entre mostrar y ocultar visualmente el costo de adquisición en el POS (FASE 3)."""
        self.pos_cost_visible = not getattr(self, 'pos_cost_visible', False)
        self.update_cart_table()

    def update_pos_cost_display(self):
        """Actualiza el indicador visual del costo de adquisición y el ícono del botón de ojo."""
        if not hasattr(self, 'lbl_pos_acq_cost_val') or not hasattr(self, 'btn_toggle_pos_cost'):
            return
        if self._current_pos_product_cost is None and self.cart_items:
            self._current_pos_product_cost = float(self.cart_items[-1][5] or 0.0)

        if getattr(self, 'pos_cost_visible', False):
            cost_val = float(self._current_pos_product_cost or 0.0)
            self.lbl_pos_acq_cost_val.setText(f"${cost_val:,.2f}")
            self.btn_toggle_pos_cost.setText("🙈")
            self.btn_toggle_pos_cost.setToolTip("Ocultar costo de adquisición")
        else:
            self.lbl_pos_acq_cost_val.setText("••••••••")
            self.btn_toggle_pos_cost.setText("👁")
            self.btn_toggle_pos_cost.setToolTip("Mostrar costo de adquisición")

    def on_pos_cart_row_selected(self, current_row, current_col, previous_row, previous_col):
        """Al cambiar de producto seleccionado en la tabla del carrito, actualiza la referencia y oculta el costo anterior."""
        if 0 <= current_row < len(self.cart_items):
            new_cost = float(self.cart_items[current_row][5] or 0.0)
            if previous_row != current_row:
                self.pos_cost_visible = False
                self._current_pos_product_cost = new_cost
                self.update_pos_cost_display()
                self.sale_table.blockSignals(True)
                for r in range(self.sale_table.rowCount()):
                    it_cost = self.sale_table.item(r, 4)
                    if it_cost:
                        it_cost.setText("••••••••")
                self.sale_table.blockSignals(False)
                return
            self._current_pos_product_cost = new_cost
            self.update_pos_cost_display()

    def remove_selected_cart_item(self):
        """AUD-UX-01: Elimina del carrito el producto seleccionado actualmente en la tabla del POS."""
        row = self.sale_table.currentRow()
        if row < 0 and self.sale_table.selectedIndexes():
            row = self.sale_table.selectedIndexes()[0].row()
        if 0 <= row < len(self.cart_items):
            del self.cart_items[row]
            self.pos_cost_visible = False
            self._current_pos_product_cost = float(self.cart_items[-1][5] or 0.0) if self.cart_items else None
            self.update_cart_table()

    def on_sale_table_item_changed(self, item):
        if item.column() == 2:
            row = item.row()
            if row < len(self.cart_items):
                p_id, sku, name, old_qty, price, max_cost = self.cart_items[row]
                try:
                    new_qty = int(item.text())
                except ValueError:
                    self.update_cart_table()
                    return

                if new_qty <= 0:
                    del self.cart_items[row]
                    self.pos_cost_visible = False
                    self._current_pos_product_cost = float(self.cart_items[-1][5] or 0.0) if self.cart_items else None
                    self.update_cart_table()
                    return
                
                query_val = sku if sku else name
                product = self.db.get_product_for_pos(query_val)
                if product:
                    current_stock = product[5]
                    if new_qty > current_stock:
                        QMessageBox.warning(self, "Stock Insuficiente", f"No hay suficiente stock. Disponible: {current_stock}")
                        self.update_cart_table()
                        return
                
                self.cart_items[row] = (p_id, sku, name, new_qty, price, max_cost)
                self.update_cart_table()

    def clear_sale(self):
        self.cart_items = []
        self._last_pos_scan_query = ""
        self._last_pos_scan_time = 0.0
        self._current_pos_product_cost = None
        self.pos_cost_visible = False
        self.update_cart_table()
        self.barcode_input.clear()
        self.pos_discount.clear()
        self.pos_customer.clear()
        if hasattr(self, 'pos_last_scan_lbl'):
            self.pos_last_scan_lbl.setText("💡 Listo para escanear: Los lectores USB/inalámbricos funcionan automáticamente como entrada de teclado.")
            self.pos_last_scan_lbl.setStyleSheet(
                "background-color: #F0F9FF; color: #0369A1; border: 1px solid #BAE6FD; "
                "border-radius: 6px; padding: 8px 12px; font-weight: bold; font-size: 10pt;"
            )

    def open_barcode_scanner_test_dialog(self):
        dialog = BarcodeScannerTestDialog(self.db, self)
        dialog.exec()

    def open_customer_return_dialog(self, preselect_ticket=None):
        """Abre el diálogo para procesar devoluciones parciales o totales de productos de un cliente."""
        dialog = CustomerReturnDialog(self.db, parent=self, preselect_ticket=preselect_ticket)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.load_inventory_data()
            self.update_dashboard_data()
            self.update_caja_view()
            self.update_global_caja_status()
            if hasattr(self, "finances_tab") and self.finances_tab:
                try:
                    self.finances_tab.load_data()
                except Exception:
                    pass
        if hasattr(self, "barcode_input"):
            self.barcode_input.setFocus()

    def process_sale(self):
        if not self.cart_items: return
        
        # 1. Verificar si hay caja abierta
        open_caja = self.db.get_open_caja()
        if not open_caja:
            QMessageBox.warning(self, "Caja Cerrada", "Debe abrir caja antes de realizar ventas.")
            self.menu_list.setCurrentRow(4) # Cambiar a la pestaña de Caja
            return
            
        caja_id = open_caja[0]
        discount = 0.0
        try:
            if self.pos_discount.text().strip():
                discount = float(self.pos_discount.text().strip())
        except ValueError:
            pass

        tax_mode = "TAX" if (hasattr(self, 'pos_rb_tax') and self.pos_rb_tax.isChecked()) else "NO_TAX"
        db_items = [(item[0], item[3], item[4]) for item in self.cart_items]
        tax_calc = self.db.calculate_sale_taxes(items=db_items, discount=discount, tax_mode=tax_mode)
        total = tax_calc["total_amount"]
        exemption_reason = self.pos_notax_reason.currentText() if (tax_mode == "NO_TAX" and hasattr(self, 'pos_notax_reason')) else ""
        cert_ref = self.pos_notax_cert.text().strip() if (tax_mode == "NO_TAX" and hasattr(self, 'pos_notax_cert')) else ""
        
        # 2. Diálogo de Pago
        payment_dialog = PaymentDialog(total, self)
        if payment_dialog.exec():
            payment_method, recibido, cambio = payment_dialog.get_data()
            
            customer_text = self.pos_customer.text().strip()
            if not customer_text:
                customer_text = "Consumidor Final"
            customer_id = getattr(self, 'pos_customer_map', {}).get(customer_text, None)
            ticket = self.db.add_sale(
                total,
                payment_method,
                db_items,
                caja_id=caja_id,
                customer_id=customer_id,
                discount=discount,
                tax_mode=tax_calc["tax_mode"],
                tax_config_id=tax_calc.get("configuration_id"),
                exemption_reason=exemption_reason,
                certificate_reference=cert_ref
            )
            if ticket:
                msg_box = QMessageBox(self)
                msg_box.setWindowTitle("Venta Exitosa")
                msg_box.setText(f"Venta registrada exitosamente.\nTicket generado: {ticket}")
                msg_box.setIcon(QMessageBox.Icon.Information)
                
                btn_ok = msg_box.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
                btn_imprimir = msg_box.addButton("Imprimir", QMessageBox.ButtonRole.ActionRole)
                
                msg_box.exec()
                
                if msg_box.clickedButton() == btn_imprimir:
                    self.do_print_ticket_for_sale(ticket, total, recibido, cambio)
                
                self.clear_sale()
                self.load_inventory_data()
                self.update_dashboard_data()
                self.update_global_caja_status()
                self.load_pos_customers()
            else:
                QMessageBox.critical(self, "Error", "Error al procesar la venta.")
            
    def do_print_ticket_for_sale(self, ticket, total, recibido, cambio):
        from ticket_printer import printer
        ticket_data = self.db.get_full_ticket_data(ticket)
        if not ticket_data: return
        ticket_data['recibido'] = recibido
        ticket_data['cambio'] = cambio
        
        while True:
            try:
                printer.imprimir_ticket_sync(ticket_data)
                break
            except Exception as e:
                import logging
                logging.error(f"Fallo al disparar impresión: {e}")
                from PyQt6.QtWidgets import QMessageBox
                msg = QMessageBox(self)
                msg.setIcon(QMessageBox.Icon.Warning)
                msg.setWindowTitle("Error de Impresión")
                msg.setText(f"No se pudo imprimir el ticket.\n\n{str(e)}")
                btn_retry = msg.addButton("Reintentar", QMessageBox.ButtonRole.ActionRole)
                btn_cancel = msg.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
                msg.exec()
                if msg.clickedButton() == btn_cancel:
                    break

    def keyPressEvent(self, event):
        # Atajo F5 para pagar y Delete/Supr para quitar producto seleccionado del carrito - en pestaña de Ventas (index 2)
        if self.stack.currentIndex() == 2:
            if event.key() == Qt.Key.Key_F5:
                self.process_sale()
            elif event.key() == Qt.Key.Key_Delete and self.sale_table.hasFocus():
                self.remove_selected_cart_item()
        super().keyPressEvent(event)

    def create_purchases(self):
        from purchases_tab import PurchasesTab
        self.purchases_tab = PurchasesTab(self.db, self)
        return self.purchases_tab


    def init_combo_ui(self):
        self.combo_mode_widget = QWidget()
        layout = QVBoxLayout(self.combo_mode_widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(20)
        
        # --- FILA 1: Configuración General y Transacción ---
        header_columns = QHBoxLayout()
        header_columns.setSpacing(20)

        # Columna 1: Opciones del Combo
        card_options = ui.Card()
        options_layout = QVBoxLayout(card_options)
        options_layout.setContentsMargins(20, 20, 20, 20)
        
        options_title = ui.QLabel("📦 Configuración del Paquete")
        options_title.setStyleSheet("font-weight: bold; color: #0EA5E9; font-size: 11pt; margin-bottom: 5px;")
        options_layout.addWidget(options_title)

        form_opt = QFormLayout()
        form_opt.setSpacing(12)

        self.combo_name = ui.QLineEdit()
        self.combo_name.setPlaceholderText("Nombre identificador (ej: Lote Herramientas Mayo)")
        self.combo_name.setMinimumHeight(40)
        
        self.combo_total_cost = ui.QLineEdit()
        self.combo_total_cost.setPlaceholderText("0.00")
        self.combo_total_cost.setMinimumHeight(40)
        self.combo_total_cost.textChanged.connect(self.update_combo_table_calculations)
        
        self.combo_method = QComboBox()
        self.combo_method.addItems(["Manual (%)"])
        self.combo_method.setMinimumHeight(40)
        self.combo_method.currentTextChanged.connect(self.on_combo_method_change)
        
        form_opt.addRow("Nombre Combo:", self.combo_name)
        form_opt.addRow("Inversión Total ($):", self.combo_total_cost)
        form_opt.addRow("Criterio Costo:", self.combo_method)
        options_layout.addLayout(form_opt)
        options_layout.addStretch()

        # Columna 2: Detalles de Transacción
        card_trans = ui.Card()
        trans_layout = QVBoxLayout(card_trans)
        trans_layout.setContentsMargins(20, 20, 20, 20)
        
        trans_title = ui.QLabel("💳 Datos de la Operación")
        trans_title.setStyleSheet("font-weight: bold; color: #10B981; font-size: 11pt; margin-bottom: 5px;")
        trans_layout.addWidget(trans_title)

        form_trans = QFormLayout()
        form_trans.setSpacing(12)

        self.combo_supplier = QComboBox()
        self.combo_supplier.setMinimumHeight(40)
        
        self.combo_responsible = QComboBox()
        self.combo_responsible.setEditable(True)
        self.combo_responsible.setMinimumHeight(40)
        
        self.combo_payment_mode = QComboBox()
        self.combo_payment_mode.addItems(["Efectivo", "Tarjeta de Crédito"])
        self.combo_payment_mode.setMinimumHeight(40)
        
        self.combo_type = QComboBox()
        self.combo_type.addItems(["Física", "En Línea"])
        self.combo_type.setMinimumHeight(40)
        
        from PyQt6.QtWidgets import QDateEdit
        from datetime import datetime
        self.combo_delivery_date = QDateEdit()
        self.combo_delivery_date.setCalendarPopup(True)
        self.combo_delivery_date.setDate(datetime.now().date())
        self.combo_delivery_date.setMinimumHeight(40)
        
        self.combo_shipping_cost = ui.QLineEdit()
        self.combo_shipping_cost.setPlaceholderText("Costo Envío ($)")
        self.combo_shipping_cost.setText("0.00")
        self.combo_shipping_cost.setMinimumHeight(40)
        self.combo_shipping_cost.textChanged.connect(self.update_combo_table_calculations)
        
        orig_combo_date_mp = self.combo_delivery_date.mousePressEvent
        orig_combo_ship_mp = self.combo_shipping_cost.mousePressEvent
        
        def handle_combo_date_mp(event):
            if self.combo_type.currentText() == "Física":
                from PyQt6.QtWidgets import QMessageBox
                QMessageBox.information(self, "Información", "El estimado de entrega no aplica para compras físicas.")
            else:
                orig_combo_date_mp(event)
                
        def handle_combo_ship_mp(event):
            if self.combo_type.currentText() == "Física":
                from PyQt6.QtWidgets import QMessageBox
                QMessageBox.information(self, "Información", "El costo de envío no aplica para compras físicas.")
            else:
                orig_combo_ship_mp(event)
                
        self.combo_delivery_date.mousePressEvent = handle_combo_date_mp
        self.combo_shipping_cost.mousePressEvent = handle_combo_ship_mp
        
        def on_combo_type_changed(text):
            is_online = (text == "En Línea")
            if is_online:
                self.combo_delivery_date.setReadOnly(False)
                self.combo_delivery_date.setFocusPolicy(Qt.FocusPolicy.WheelFocus)
                self.combo_delivery_date.setStyleSheet("")
                self.combo_shipping_cost.setReadOnly(False)
                self.combo_shipping_cost.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                self.combo_shipping_cost.setStyleSheet("")
            else:
                self.combo_delivery_date.setDate(datetime.now().date())
                self.combo_shipping_cost.setText("0.00")
                self.combo_delivery_date.setReadOnly(True)
                self.combo_delivery_date.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                self.combo_delivery_date.setStyleSheet("background-color: #f1f5f9; color: #94a3b8;")
                self.combo_shipping_cost.setReadOnly(True)
                self.combo_shipping_cost.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                self.combo_shipping_cost.setStyleSheet("background-color: #f1f5f9; color: #94a3b8;")
                
        self.combo_type.currentTextChanged.connect(on_combo_type_changed)
        on_combo_type_changed(self.combo_type.currentText())

        form_trans.addRow("Proveedor:", self.combo_supplier)
        form_trans.addRow("Responsable:", self.combo_responsible)
        form_trans.addRow("Método Pago:", self.combo_payment_mode)
        form_trans.addRow("Tipo Compra:", self.combo_type)
        form_trans.addRow("Costo Envío ($):", self.combo_shipping_cost)
        form_trans.addRow("Est. Entrega:", self.combo_delivery_date)

        trans_layout.addLayout(form_trans)
        trans_layout.addStretch()

        header_columns.addWidget(card_options)
        header_columns.addWidget(card_trans)
        layout.addLayout(header_columns)

        # --- FILA 2: Detalle de Productos ---
        card_items = ui.Card()
        items_layout = QVBoxLayout(card_items)
        items_layout.setContentsMargins(20, 20, 20, 20)
        
        items_title = ui.QLabel("🛒 Productos en el Paquete")
        items_title.setStyleSheet("font-weight: bold; color: #F59E0B; font-size: 11pt; margin-bottom: 15px;")
        items_layout.addWidget(items_title)

        # Búsqueda integrada arriba de la tabla
        search_box = QHBoxLayout()
        search_label = ui.QLabel("🔍 Buscar:")
        search_label.setStyleSheet("color: #94A3B8; font-weight: bold;")
        self.combo_product_search = ui.QLineEdit()
        self.combo_product_search.setMinimumHeight(45)
        self.combo_product_search.setPlaceholderText("Escanee código de barras o escriba nombre del producto...")
        self.combo_product_search.setStyleSheet("font-size: 11pt; background-color: #0F172A; border: 2px solid #334155;")
        self.combo_product_search.returnPressed.connect(self.add_product_to_combo)
        
        self.combo_product_completer_model = QStringListModel()
        self.combo_product_completer = QCompleter(self.combo_product_completer_model, self)
        self.combo_product_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.combo_product_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.combo_product_completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.combo_product_search.setCompleter(self.combo_product_completer)
        
        self.combo_product_search.textEdited.connect(self.on_combo_product_text_edited)
        self.combo_product_completer.activated.connect(self.on_combo_product_selected)
        
        self.btn_combo_add_product = ui.PrimaryButton("Añadir al Paquete")
        self.btn_combo_add_product.setFixedWidth(150)
        self.btn_combo_add_product.setMinimumHeight(45)
        self.btn_combo_add_product.clicked.connect(self.add_product_to_combo)

        self.btn_combo_new_product = ui.PrimaryButton("+ Crear Producto")
        self.btn_combo_new_product.setFixedWidth(150)
        self.btn_combo_new_product.setMinimumHeight(45)
        self.btn_combo_new_product.clicked.connect(self.combo_create_new_product)
        
        search_box.addWidget(search_label)
        search_box.addWidget(self.combo_product_search)
        search_box.addWidget(self.btn_combo_add_product)
        search_box.addWidget(self.btn_combo_new_product)
        items_layout.addLayout(search_box)
        items_layout.addSpacing(10)
        
        self.combo_table = QTableWidget(0, 6)
        self.combo_table.setHorizontalHeaderLabels(["ID", "SKU", "Descripción", "Cant.", "Peso (%)", "Costo/Unid. Calc."])
        self.combo_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.combo_table.verticalHeader().setDefaultSectionSize(45)
        self.combo_table.setMinimumHeight(300)
        self.combo_table.itemChanged.connect(self.on_combo_table_item_changed)
        items_layout.addWidget(self.combo_table)

        # Resumen de totales de la tabla
        self.lbl_combo_summary = ui.QLabel("Suma Peso: 0% | Items Totales: 0")
        self.lbl_combo_summary.setStyleSheet("color: #94A3B8; font-weight: bold; margin-top: 5px;")
        items_layout.addWidget(self.lbl_combo_summary)
        
        layout.addWidget(card_items)
        
        self.combo_items = [] # (p_id, sku, name)
        
        # --- Botón de Acción Final ---
        btn_action_layout = QHBoxLayout()
        btn_action_layout.addStretch()
        btn_save = ui.PrimaryButton("🚀 REGISTRAR COMPRA POR COMBO")
        btn_save.setFixedWidth(400)
        btn_save.setFixedHeight(55)
        btn_save.setStyleSheet("font-size: 13pt; letter-spacing: 1px;")
        btn_save.clicked.connect(self.register_combo_purchase)
        btn_action_layout.addWidget(btn_save)
        btn_action_layout.addStretch()
        
        layout.addLayout(btn_action_layout)
        layout.addStretch()

    def combo_create_new_product(self):
        is_equitativa = (self.combo_method.currentText() == "Equitativa")
        dialog = NewProductDialog(self, combo_equitativo=is_equitativa)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.load_inventory_data()
            new_sku = dialog.sku.text().strip()
            new_p = self.db.get_product_by_sku_or_name(new_sku)
            if new_p:
                self.combo_items.append((new_p[0], new_p[4], new_p[1]))
                row = self.combo_table.rowCount()
                self.combo_table.blockSignals(True)
                self.combo_table.insertRow(row)
                
                # ID
                self.combo_table.setItem(row, 0, QTableWidgetItem(str(new_p[0])))
                # SKU
                self.combo_table.setItem(row, 1, QTableWidgetItem(new_p[4]))
                # Producto
                self.combo_table.setItem(row, 2, QTableWidgetItem(new_p[1]))
                # Cantidad (Default 1) - Editable
                it_qty = QTableWidgetItem("1")
                self.combo_table.setItem(row, 3, it_qty)
                # Peso % (Default 0) - Editable solo si es Manual
                it_peso = QTableWidgetItem("0")
                self.combo_table.setItem(row, 4, it_peso)
                # Costo Calc (Read-only)
                it_cost = QTableWidgetItem("0.00")
                it_cost.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                self.combo_table.setItem(row, 5, it_cost)
                
                self.combo_table.blockSignals(False)
                self.update_combo_table_calculations()

    def on_combo_method_change(self):
        method = self.combo_method.currentText()
        # Hab/Deshab la col 4 (Peso %)
        self.update_combo_table_calculations()

    def add_product_to_combo(self):
        raw_query = self.combo_product_search.text().strip()
        if not raw_query: return
        query = raw_query.split(" | ")[0].strip() if " | " in raw_query else raw_query
        if not query and " | " in raw_query:
            parts = raw_query.split(" | ")
            query = parts[1].strip() if len(parts) > 1 else raw_query
        p = self.db.get_product_by_sku_or_name(query)
        if p:
            for row in range(self.combo_table.rowCount()):
                if self.combo_table.item(row, 0).text() == str(p[0]):
                    qty_item = self.combo_table.item(row, 3)
                    new_qty = int(qty_item.text()) + 1
                    qty_item.setText(str(new_qty))
                    self.update_combo_table_calculations()
                    from PyQt6.QtCore import QTimer
                    QTimer.singleShot(0, self.combo_product_search.clear)
                    return

            self.combo_items.append((p[0], p[4], p[1]))
            row = self.combo_table.rowCount()
            self.combo_table.blockSignals(True)
            self.combo_table.insertRow(row)
            
            # ID
            self.combo_table.setItem(row, 0, QTableWidgetItem(str(p[0])))
            # SKU
            self.combo_table.setItem(row, 1, QTableWidgetItem(p[4]))
            # Producto
            self.combo_table.setItem(row, 2, QTableWidgetItem(p[1]))
            # Cantidad (Default 1) - Editable
            it_qty = QTableWidgetItem("1")
            self.combo_table.setItem(row, 3, it_qty)
            # Peso % (Default 0) - Editable solo si es Manual
            it_peso = QTableWidgetItem("0")
            self.combo_table.setItem(row, 4, it_peso)
            # Costo Calc (Read-only)
            it_cost = QTableWidgetItem("0.00")
            it_cost.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self.combo_table.setItem(row, 5, it_cost)
            
            self.combo_table.blockSignals(False)
            self.update_combo_table_calculations()
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(0, self.combo_product_search.clear)
        else:
            reply = QMessageBox.question(
                self, 
                "Producto No Encontrado", 
                f"El producto con SKU o nombre '{query}' no existe.\n\n¿Desea crearlo ahora para agregarlo al combo?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                # Determinar si query parece un SKU o nombre
                is_numeric_sku = query.isalnum() and len(query) >= 3 and any(char.isdigit() for char in query)
                pre_sku = query if is_numeric_sku else ""
                
                dialog = NewProductDialog(self, pre_sku=pre_sku)
                if not is_numeric_sku:
                    dialog.name.setText(query)
                    
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    self.load_inventory_data()
                    new_sku = dialog.sku.text().strip()
                    new_p = self.db.get_product_by_sku_or_name(new_sku)
                    if new_p:
                        self.combo_items.append((new_p[0], new_p[4], new_p[1]))
                        row = self.combo_table.rowCount()
                        self.combo_table.blockSignals(True)
                        self.combo_table.insertRow(row)
                        
                        # ID
                        self.combo_table.setItem(row, 0, QTableWidgetItem(str(new_p[0])))
                        # SKU
                        self.combo_table.setItem(row, 1, QTableWidgetItem(new_p[4]))
                        # Producto
                        self.combo_table.setItem(row, 2, QTableWidgetItem(new_p[1]))
                        # Cantidad (Default 1) - Editable
                        it_qty = QTableWidgetItem("1")
                        self.combo_table.setItem(row, 3, it_qty)
                        # Peso % (Default 0) - Editable solo si es Manual
                        it_peso = QTableWidgetItem("0")
                        self.combo_table.setItem(row, 4, it_peso)
                        # Costo Calc (Read-only)
                        it_cost = QTableWidgetItem("0.00")
                        it_cost.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                        self.combo_table.setItem(row, 5, it_cost)
                        
                        self.combo_table.blockSignals(False)
                        self.update_combo_table_calculations()
                        self.combo_product_search.clear()
            else:
                self.combo_product_search.selectAll()

    def on_combo_table_item_changed(self, item):
        if item.column() in (3, 4):
            self.update_combo_table_calculations()

    def update_combo_table_calculations(self):
        # Calculate
        try: total_cost = float(self.combo_total_cost.text())
        except ValueError: total_cost = 0.0
        
        try: shipping_cost = float(self.combo_shipping_cost.text())
        except ValueError: shipping_cost = 0.0
        
        method = self.combo_method.currentText()
        rows = self.combo_table.rowCount()
        
        if rows == 0:
            self.lbl_combo_summary.setText("Suma Peso: 0% | Items Totales: 0")
            return
        
        sum_qty = 0
        sum_pct = 0.0
        
        for r in range(rows):
            try: 
                qty_val = int(self.combo_table.item(r, 3).text())
                sum_qty += qty_val
            except: pass
            
            if method == "Manual (%)":
                try: 
                    pct_val = float(self.combo_table.item(r, 4).text())
                    sum_pct += pct_val
                except: pass
        
        # Actualizar etiqueta de resumen
        summary_text = f"Suma Peso: {sum_pct}% | Items Totales: {sum_qty}"
        if method == "Manual (%)" and abs(sum_pct - 100.0) > 0.01:
            self.lbl_combo_summary.setStyleSheet("color: #EF4444; font-weight: bold; margin-top: 5px;")
            self.lbl_combo_summary.setText(f"⚠️ {summary_text} (Debe ser 100%)")
        else:
            self.lbl_combo_summary.setStyleSheet("color: #94A3B8; font-weight: bold; margin-top: 5px;")
            self.lbl_combo_summary.setText(summary_text)

        self.combo_table.blockSignals(True)
        for r in range(rows):
            try: qty = int(self.combo_table.item(r, 3).text())
            except: qty = 1
            
            # Reset background colors
            self.combo_table.item(r, 4).setBackground(QBrush(QColor("transparent")))
            
            cost = 0.0
            if method == "Equitativa":
                if sum_qty > 0:
                    cost_per_piece = total_cost / sum_qty
                    weight = (1.0 / sum_qty)
                    cost_per_piece += (shipping_cost * weight)
                    cost = cost_per_piece
                self.combo_table.item(r, 4).setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled) # Lock %
                self.combo_table.item(r, 4).setText("0")
            else:
                self.combo_table.item(r, 4).setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsEditable) # Unlock %
                try: pct = float(self.combo_table.item(r, 4).text())
                except: pct = 0.0
                
                if qty > 0:
                    base_total_p = total_cost * (pct / 100.0)
                    weight = (base_total_p / total_cost) if total_cost > 0 else (1.0 / rows if rows > 0 else 0)
                    cost = (base_total_p + (shipping_cost * weight)) / qty
                
                # Highlight if manual sum is wrong
                if abs(sum_pct - 100.0) > 0.01:
                    self.combo_table.item(r, 4).setBackground(QBrush(QColor("#450a0a"))) # Dark red background
                    
            self.combo_table.item(r, 5).setText(f"{cost:.2f}")
        self.combo_table.blockSignals(False)

    def register_combo_purchase(self):
        name = self.combo_name.text().strip()
        try: total_cost = float(self.combo_total_cost.text())
        except: total_cost = 0.0
        try: shipping_cost = float(self.combo_shipping_cost.text())
        except: shipping_cost = 0.0
        method = self.combo_method.currentText()
        
        if not name or total_cost <= 0:
            QMessageBox.warning(self, "Error", "Nombre e importe total son requeridos.")
            return
            
        rows = self.combo_table.rowCount()
        if rows == 0:
            QMessageBox.warning(self, "Error", "Agregue al menos un producto al combo.")
            return
            
        items_db = []
        sum_pct = 0.0
        
        for r in range(rows):
            p_id = int(self.combo_table.item(r, 0).text())
            try: qty = int(self.combo_table.item(r, 3).text())
            except: qty = 0
            if qty <= 0:
                QMessageBox.warning(self, "Error", "Todas las cantidades deben ser > 0.")
                return
                
            try: u_cost = float(self.combo_table.item(r, 5).text())
            except: u_cost = 0.0
            
            if method == "Manual (%)":
                try: pct = float(self.combo_table.item(r, 4).text())
                except: pct = 0.0
                sum_pct += pct
                
            items_db.append({
                'product_id': p_id,
                'quantity': qty,
                'unit_cost': u_cost,
                'new_selling_price': None # Could be expanded
            })
            
        if method == "Manual (%)" and abs(sum_pct - 100.0) > 0.01:
            QMessageBox.warning(self, "Error", f"La suma de porcentajes manuales no es 100% (Actual: {sum_pct}%)")
            return
            
        supplier_id = self.combo_supplier.currentData()
        pay_mode = self.combo_payment_mode.currentText()
        buyer = self.combo_responsible.currentText()
        state = "TX" 
        p_type = self.combo_type.currentText()
        d_status = "Entregado" if p_type == "Física" else "Pendiente"
        d_date = None if p_type == "Física" else self.combo_delivery_date.date().toString("yyyy-MM-dd")
        
        ref = self.db.add_combo_purchase(name, total_cost, method, items_db, supplier_id, pay_mode, buyer, state, p_type, d_date, d_status, shipping_cost)
        if ref:
            QMessageBox.information(self, "Éxito", f"Combo '{name}' registrado con éxito.")
            self.combo_name.clear()
            self.combo_total_cost.clear()
            self.combo_shipping_cost.setText("0.00")
            self.combo_table.setRowCount(0)
            self.combo_items = []
            self.load_inventory_data()
            self.update_dashboard_data()
        else:
            QMessageBox.critical(self, "Error", "Fallo al registrar combo.")


    def update_compra_totals(self):
        """Calcula el costo total incluyendo impuestos y el precio sugerido en tiempo real."""
        try:
            qty = int(self.compra_qty.text()) if self.compra_qty.text() else 0
            cost = float(self.compra_cost.text()) if self.compra_cost.text() else 0.0
            tax_pct = float(self.compra_tax.text()) if self.compra_tax.text() else 0.0
            profit_pct = float(self.compra_profit_pct.text()) if self.compra_profit_pct.text() else 0.0
            try: shipping_cost = float(self.compra_shipping_cost.text()) if self.compra_shipping_cost.text() else 0.0
            except: shipping_cost = 0.0
            
            # 1. Costo Total (Inversión)
            base = qty * cost
            total = base * (1 + tax_pct / 100.0) + shipping_cost
            self.lbl_compra_total.setText(f"Costo Total: $ {total:,.2f}")
            
            # Costo unitario real
            actual_unit_cost = (total / qty) if qty > 0 else cost

            # 2. Precio Sugerido (Venta)
            # Sugerido = Costo Real + (Costo Real * Ganancia%)
            suggested = actual_unit_cost * (1 + profit_pct / 100.0)
            self.lbl_suggested_price.setText(f"Sug: $ {suggested:,.2f}")
            
        except ValueError:
            self.lbl_compra_total.setText("Costo Total: Error")
            self.lbl_suggested_price.setText("Sug: Error")

    def apply_suggested_price(self):
        """Aplica el precio sugerido al campo de precio de venta."""
        try:
            cost = float(self.compra_cost.text()) if self.compra_cost.text() else 0.0
            tax_pct = float(self.compra_tax.text()) if self.compra_tax.text() else 0.0
            profit_pct = float(self.compra_profit_pct.text()) if self.compra_profit_pct.text() else 0.0
            
            suggested = cost * (1 + (tax_pct + profit_pct) / 100.0)
            self.compra_selling_price.setText(f"{suggested:.2f}")
        except ValueError:
            pass

    def register_purchase(self):
        raw_query = self.compra_product.text().strip()
        query = raw_query.split(" | ")[0].strip() if " | " in raw_query else raw_query
        if not query and " | " in raw_query:
            parts = raw_query.split(" | ")
            query = parts[1].strip() if len(parts) > 1 else raw_query
        qty_text = self.compra_qty.text().strip()
        cost_text = self.compra_cost.text().strip()
        
        if not query or not qty_text or not cost_text:
            QMessageBox.warning(self, "Error", "Por favor llene todos los campos.")
            return
            
        try:
            qty = int(qty_text)
            cost = float(cost_text)
            
            # Buscar producto
            product = self.db.get_product_by_sku_or_name(query)
            if not product:
                reply = QMessageBox.question(self, "Producto No Encontrado", 
                                           f"El producto '{query}' no existe en el inventario.\n\n"
                                           "¿Desea registrarlo como nuevo producto ahora?",
                                           QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                if reply == QMessageBox.StandardButton.Yes:
                    # Abrir diálogo de nuevo producto con datos pre-llenados
                    # Usamos los textos actuales de los campos de costo y venta
                    dialog = NewProductDialog(self, pre_sku=query, 
                                            pre_cost=self.compra_cost.text(), 
                                            pre_price=self.compra_selling_price.text())
                    if dialog.exec() == QDialog.DialogCode.Accepted:
                        # Re-buscar el producto recién creado para obtener su ID
                        product = self.db.get_product_by_sku_or_name(query)
                        if not product: return
                    else:
                        return # Usuario canceló el registro del producto
                else:
                    return # Usuario no quiso registrar el producto
                
            p_id, p_name, _, _, _ = product
            
            # Obtener datos adicionales
            supplier_idx = self.compra_supplier.currentData()
            if supplier_idx is None:
                QMessageBox.warning(self, "Error", "Por favor seleccione un proveedor o añada uno en Configuración.")
                return
                
            responsible = self.compra_responsible.currentText()
            method = "Credit" if self.payment_mode.currentText() == "Tarjeta de Crédito" else "Cash"
            card = self.card_selector.currentText() if method == "Credit" else None
            status = 1 if self.is_paid.isChecked() else 0
            is_ret = 1 if self.is_return.isChecked() else 0
            due = self.due_date_edit.date().toString("yyyy-MM-dd") if not self.is_paid.isChecked() else None
            
            # Nuevos campos
            origin_state = self.compra_origin_state.currentText()
            tax_pct = float(self.compra_tax.text()) if self.compra_tax.text() else 0.0
            new_price = float(self.compra_selling_price.text()) if self.compra_selling_price.text() else None
            
            p_type = self.compra_type.currentText()
            d_date = self.compra_delivery_date.date().toString("yyyy-MM-dd") if p_type == "En Línea" else None
            d_status = "Pendiente" if p_type == "En Línea" else "Entregado"
            try: s_cost = float(self.compra_shipping_cost.text())
            except: s_cost = 0.0
            
            if self.db.add_purchase(p_id, qty, cost, supplier_idx, method, responsible, 
                                   is_return=is_ret, card_name=card, is_paid=status, 
                                   due_date=due, origin_state=origin_state, 
                                   tax_percentage=tax_pct, new_selling_price=new_price,
                                   purchase_type=p_type, delivery_date=d_date, delivery_status=d_status,
                                   shipping_cost=s_cost):
                QMessageBox.information(self, "Éxito", f"Compra registrada para {p_name}.")
                self.update_dashboard_data()
                self.load_inventory_data()
                # Limpiar campos
                from PyQt6.QtCore import QTimer
                QTimer.singleShot(0, self.compra_product.clear)
                self.compra_qty.clear()
                self.compra_cost.clear()
                self.compra_tax.setText("0")
                self.compra_profit_pct.setText("0")
                self.compra_selling_price.clear()
                self.compra_type.setCurrentIndex(0)
            else:
                QMessageBox.critical(self, "Error", "No se pudo registrar la compra en la base de datos.")
                
        except ValueError:
            QMessageBox.critical(self, "Error", "Cantidad y Costo deben ser valores numéricos.")

    def on_compra_product_text_edited(self, text):
        if not text or len(text) < 2:
            self.compra_product_completer_model.setStringList([])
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
            
        self.compra_product_completer_model.setStringList(suggestions)
        self.compra_product_completer.complete()

    def on_compra_product_selected(self, text):
        if " | " not in text:
            return
            
        parts = text.split(" | ")
        sku = parts[0].strip()
        name = parts[1].strip() if len(parts) > 1 else ""
        
        query = sku if sku else name
        product = self.db.get_product_by_sku_or_name(query)
        
        if product:
            p_id, p_name, cost, selling_price, actual_sku = product
            
            # Obtener el impuesto (no retornado por get_product_by_sku_or_name)
            tax_pct = 0.0
            try:
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT tax_percentage FROM products WHERE id=?", (p_id,))
                    row = cursor.fetchone()
                    if row and row[0]:
                        tax_pct = row[0]
            except:
                pass

            display_text = str(actual_sku) if actual_sku else str(p_name)
            self.compra_product.blockSignals(True)
            self.compra_product.setText(display_text)
            self.compra_product.blockSignals(False)
            
            self.compra_qty.setText("1")
            self.compra_cost.setText(f"{cost:.2f}")
            self.compra_tax.setText(f"{tax_pct:.2f}")
            self.compra_selling_price.setText(f"{selling_price:.2f}")
            self.compra_profit_pct.setText("0")
            
            self.update_compra_totals()

    def on_combo_product_text_edited(self, text):
        if not text or len(text) < 2:
            self.combo_product_completer_model.setStringList([])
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
            
        self.combo_product_completer_model.setStringList(suggestions)
        self.combo_product_completer.complete()

    def on_combo_product_selected(self, text):
        if " | " not in text:
            return
        parts = text.split(" | ")
        sku = parts[0].strip()
        name = parts[1].strip() if len(parts) > 1 else ""
        
        query = sku if sku else name
        self.combo_product_search.setText(query)
        self.add_product_to_combo()

    def handle_compra_scan(self):
        """Maneja el evento de escaneo en la sección de compras."""
        if self.quick_mode.isChecked():
            raw_query = self.compra_product.text().strip()
            if not raw_query: return
            
            query = raw_query.split(" | ")[0].strip() if " | " in raw_query else raw_query
            if not query and " | " in raw_query:
                parts = raw_query.split(" | ")
                query = parts[1].strip() if len(parts) > 1 else raw_query
            
            product = self.db.get_product_by_sku_or_name(query)
            if product:
                p_id, p_name, cost, _, _ = product
                # Valores por defecto para entrada rápida
                qty = 1 
                # Si el campo de cantidad tiene algo, usarlo
                if self.compra_qty.text():
                    try: qty = int(self.compra_qty.text())
                    except: pass
                
                # Usar el costo que ya tiene el producto en la BD
                supplier_idx = self.compra_supplier.currentData()
                responsible = self.compra_responsible.currentText()
                
                if self.db.add_purchase(p_id, qty, cost, supplier_idx, "Cash", responsible):
                    self.load_inventory_data()
                    self.update_dashboard_data()
                    from PyQt6.QtCore import QTimer
                    QTimer.singleShot(0, self.compra_product.clear)
                    # Feedback visual breve en la barra de estado si existiera, o simple limpieza
                else:
                    QMessageBox.warning(self, "Error", "Error al registrar la entrada rápida.")
            else:
                QMessageBox.warning(self, "Error", "Producto no encontrado.")



    def open_new_product_dialog(self):
        dialog = NewProductDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.load_inventory_data()
            self.update_dashboard_data()

    def on_inventory_double_click(self, item):
        product_id = item.data(Qt.ItemDataRole.UserRole)
        if product_id:
            self.open_edit_product_dialog(product_id)

    def open_edit_product_dialog(self, product_id):
        dialog = EditProductDialog(product_id, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.load_inventory_data()
            self.update_dashboard_data()

    def create_caja(self):
        from PyQt6.QtWidgets import QScrollArea
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border: none;")

        self.caja_page = QWidget()
        self.caja_layout = QVBoxLayout(self.caja_page)
        self.caja_layout.setContentsMargins(30, 30, 30, 30)
        self.caja_layout.setSpacing(20)
        
        scroll.setWidget(self.caja_page)
        return scroll

    def update_caja_view(self):
        # Limpiar layout
        while self.caja_layout.count():
            item = self.caja_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        
        open_caja = self.db.get_open_caja()
        
        if not open_caja:
            # --- VISTA: APERTURA DE CAJA ---
            top_closed_bar = QHBoxLayout()
            title = ui.QLabel("Apertura de Caja")
            title.setObjectName("Title")
            btn_hist_closed = ui.PrimaryButton("📜 Historial de Cortes y Buscador de Tickets")
            btn_hist_closed.setStyleSheet("background-color: #0284C7; color: white; font-weight: bold; padding: 10px 16px; border-radius: 6px;")
            btn_hist_closed.clicked.connect(self.open_caja_history_dialog)
            top_closed_bar.addWidget(title)
            top_closed_bar.addStretch()
            top_closed_bar.addWidget(btn_hist_closed)
            self.caja_layout.addLayout(top_closed_bar)
            
            card = ui.Card()
            card.setFixedWidth(400)
            card_layout = QVBoxLayout(card)
            
            lbl = ui.QLabel("Ingrese el monto inicial de efectivo en caja:")
            lbl.setWordWrap(True)
            self.monto_apertura = ui.QLineEdit()
            self.monto_apertura.setPlaceholderText("Ej: 1000.00")
            self.monto_apertura.setMinimumHeight(45)
            
            btn_open = ui.PrimaryButton("Abrir Caja ahora")
            btn_open.clicked.connect(self.open_caja_action)
            
            card_layout.addWidget(lbl)
            card_layout.addWidget(self.monto_apertura)
            card_layout.addWidget(btn_open)
            
            self.caja_layout.addWidget(card, 0, Qt.AlignmentFlag.AlignCenter)
            self.caja_layout.addStretch()
        else:
            # --- VISTA: CAJA ACTIVA ---
            c_id, m_inicial, f_apertura, _, _, _, _ = open_caja
            
            header = QHBoxLayout()
            title = ui.QLabel(f"Caja Activa (Abierta: {f_apertura})")
            title.setObjectName("Title")
            btn_hist_active = ui.PrimaryButton("📜 Historial de Cortes y Buscador de Tickets")
            btn_hist_active.setStyleSheet("background-color: #0284C7; color: white; font-weight: bold; padding: 10px 16px; border-radius: 6px;")
            btn_hist_active.clicked.connect(self.open_caja_history_dialog)
            header.addWidget(title)
            header.addStretch()
            header.addWidget(btn_hist_active)
            
            self.caja_layout.addLayout(header)
            
            # Formatear Resumen Actual
            totals = self.db.get_caja_totals(c_id)
            sales = totals['sales']
            movs = totals['movements']
            
            total_efectivo = float(sales.get('Cash', 0.0)) + float(sales.get('Efectivo', 0.0))
            total_tarjeta = float(sales.get('Card', 0.0)) + float(sales.get('Tarjeta', 0.0)) + float(sales.get('Transfer', 0.0)) + float(sales.get('Transferencia', 0.0))
            ingresos = float(movs.get('ingreso', 0.0))
            retiros = float(movs.get('retiro', 0.0))
            
            esperado = m_inicial + total_efectivo + ingresos - retiros
            
            cards_layout = QHBoxLayout()
            
            def create_metric_card(title, value, color):
                c = ui.Card()
                l = QVBoxLayout(c)
                t = ui.QLabel(title)
                t.setObjectName("Secondary")
                v = ui.QLabel(f"$ {value:,.2f}")
                v.setStyleSheet(f"font-size: 18pt; font-weight: bold; color: {color};")
                l.addWidget(t)
                l.addWidget(v)
                return c

            cards_layout.addWidget(create_metric_card("Efectivo Ventas", total_efectivo, "#10B981"))
            cards_layout.addWidget(create_metric_card("Tarjeta / Otros", total_tarjeta, "#0EA5E9"))
            cards_layout.addWidget(create_metric_card("Ingresos / Retiros", ingresos - retiros, "#F59E0B"))
            cards_layout.addWidget(create_metric_card("Efectivo Esperado", esperado, "#8B5CF6"))
            
            self.caja_layout.addLayout(cards_layout)
            
            # Botones de Acción
            btns_layout = QHBoxLayout()
            btn_in = ui.PrimaryButton("+ Ingreso")
            btn_in.clicked.connect(lambda: self.add_movement_action('ingreso'))
            
            btn_out = ui.AlertButton("- Retiro")
            btn_out.clicked.connect(lambda: self.add_movement_action('retiro'))
            
            btn_corte = ui.PrimaryButton("Realizar Corte (Cerrar Caja)")
            btn_corte.setStyleSheet("background-color: #F97316; height: 50px; font-weight: bold;")
            btn_corte.clicked.connect(self.close_caja_action)
            
            btns_layout.addWidget(btn_in)
            btns_layout.addWidget(btn_out)
            btns_layout.addStretch()
            btns_layout.addWidget(btn_corte)
            
            self.caja_layout.addLayout(btns_layout)
            
            # Tabla de Movimientos del Día (Ventas)
            header_movs = QHBoxLayout()
            lbl_movs = ui.QLabel("Descripción Detallada de las Ventas del Día")
            lbl_movs.setObjectName("Secondary")
            
            search_ticket = ui.SearchField()
            search_ticket.setPlaceholderText("Buscar por número de ticket...")
            search_ticket.setFixedWidth(250)
            search_ticket.textChanged.connect(self.filter_caja_sales)
            
            header_movs.addWidget(lbl_movs)
            header_movs.addStretch()
            header_movs.addWidget(search_ticket)
            
            self.caja_layout.addLayout(header_movs)
            
            self.caja_sales_table = QTableWidget(0, 7)
            self.caja_sales_table.setHorizontalHeaderLabels(["Hora/Fecha", "Ticket", "Cliente", "Descuento", "Método", "Total", "Acción"])
            self.caja_sales_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            self.caja_sales_table.verticalHeader().setVisible(False)
            self.caja_sales_table.setMinimumHeight(200)
            
            caja_sales = self.db.get_caja_sales(c_id)
            self.caja_sales_table.setRowCount(len(caja_sales))
            for i, sale in enumerate(caja_sales):
                s_date, s_ticket, s_client, s_discount, s_method, s_total = sale[:6]
                s_status = sale[7] if len(sale) > 7 else 'completada'
                is_cancelled = (s_status == 'cancelada')
                
                date_item = QTableWidgetItem(s_date)
                if is_cancelled:
                    date_item.setForeground(QBrush(QColor("#94A3B8")))
                self.caja_sales_table.setItem(i, 0, date_item)
                
                ticket_display = f"{s_ticket} [ANULADA]" if is_cancelled else s_ticket
                ticket_item = QTableWidgetItem(ticket_display)
                if is_cancelled:
                    ticket_item.setForeground(QBrush(QColor("#EF4444")))
                self.caja_sales_table.setItem(i, 1, ticket_item)
                
                client_item = QTableWidgetItem(s_client)
                if is_cancelled:
                    client_item.setForeground(QBrush(QColor("#94A3B8")))
                self.caja_sales_table.setItem(i, 2, client_item)
                
                disc_item = QTableWidgetItem(f"${s_discount:,.2f}")
                if is_cancelled:
                    disc_item.setForeground(QBrush(QColor("#94A3B8")))
                self.caja_sales_table.setItem(i, 3, disc_item)
                
                method_item = QTableWidgetItem(s_method)
                if is_cancelled:
                    method_item.setForeground(QBrush(QColor("#94A3B8")))
                self.caja_sales_table.setItem(i, 4, method_item)
                
                total_text = f"(${s_total:,.2f})" if is_cancelled else f"${s_total:,.2f}"
                total_item = QTableWidgetItem(total_text)
                total_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if is_cancelled:
                    total_item.setForeground(QBrush(QColor("#94A3B8")))
                self.caja_sales_table.setItem(i, 5, total_item)
                
                btn_detail = ui.TableActionButton("Ver Detalles")
                btn_detail.clicked.connect(lambda checked, t=s_ticket: self.show_ticket_detail(t))
                self.caja_sales_table.setCellWidget(i, 6, btn_detail)
                
            self.caja_layout.addWidget(self.caja_sales_table)
            self.caja_layout.addStretch()
            
            # --- BOTÓN PARA HISTORIAL DE CORTES ---
            btn_history = ui.PrimaryButton("Ver Detalles de Cortes Recientes")
            btn_history.clicked.connect(self.show_caja_history)
            
            btn_daily_sales = ui.PrimaryButton("Ver Historial de Ventas por Día")
            btn_daily_sales.setObjectName("Secondary")
            btn_daily_sales.clicked.connect(self.show_daily_sales_history)

            btn_returns_hist = ui.PrimaryButton("↩️ Ver Reporte Histórico de Devoluciones")
            btn_returns_hist.setStyleSheet("background-color: #D97706; color: white; font-weight: bold; padding: 8px 14px; border-radius: 6px;")
            btn_returns_hist.clicked.connect(self.show_returns_report)
            
            self.caja_layout.addWidget(btn_history)
            self.caja_layout.addWidget(btn_daily_sales)
            self.caja_layout.addWidget(btn_returns_hist)

    def show_daily_sales_history(self):
        dialog = DailySalesHistoryDialog(self)
        dialog.exec()

    def show_returns_report(self):
        dialog = ReturnsReportDialog(self.db, parent=self)
        dialog.exec()

    def filter_caja_sales(self, text):
        if not hasattr(self, 'caja_sales_table'): return
        
        for row in range(self.caja_sales_table.rowCount()):
            ticket_item = self.caja_sales_table.item(row, 1)
            if ticket_item and text.lower() in ticket_item.text().lower():
                self.caja_sales_table.setRowHidden(row, False)
            else:
                self.caja_sales_table.setRowHidden(row, True)

    def show_ticket_detail(self, ticket_number):
        dialog = TicketDetailDialog(ticket_number, self)
        dialog.exec()

    def show_caja_history(self):
        dialog = CajaHistoryDialog(self)
        dialog.exec()

    def open_caja_action(self):
        try:
            monto = float(self.monto_apertura.text())
            if monto < 0:
                QMessageBox.warning(self, "Monto Inválido", "El monto inicial de apertura no puede ser negativo.")
                return
            if self.db.open_caja(monto):
                QMessageBox.information(self, "Éxito", "Caja abierta correctamente.")
                self.update_caja_view()
                self.update_global_caja_status()
            else:
                QMessageBox.critical(self, "Error", "No se pudo abrir la caja.")
        except ValueError:
            QMessageBox.warning(self, "Error", "Ingrese un monto inicial válido.")

    def add_movement_action(self, tipo):
        caja = self.db.get_open_caja()
        if not caja: return
        
        dialog = CajaMovementDialog(tipo, self)
        if dialog.exec():
            monto, motivo = dialog.get_data()
            if monto <= 0:
                QMessageBox.warning(self, "Monto Inválido", "El monto del movimiento debe ser mayor a $0.00.")
                return
            if self.db.add_caja_movement(caja[0], tipo, monto, motivo):
                self.update_caja_view()
                self.update_global_caja_status()

    def close_caja_action(self):
        caja = self.db.get_open_caja()
        if not caja: return
        
        totals = self.db.get_caja_totals(caja[0])
        dialog = CorteCajaDialog(caja, totals, self)
        if dialog.exec():
            # El diálogo ya maneja el guardado si se acepta
            self.update_caja_view()
            self.update_global_caja_status()

    def create_config(self):
        from PyQt6.QtWidgets import QScrollArea
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border: none;")

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 30, 30, 30)

        title = ui.QLabel("Configuración del Sistema")
        title.setObjectName("Title")
        layout.addWidget(title)

        tabs = QTabWidget()
        tabs.addTab(self.create_supplier_config(), "Proveedores")
        tabs.addTab(self.create_card_config(), "Tarjetas de Crédito")
        tabs.addTab(self.create_category_config(), "Categorías")
        tabs.addTab(self.create_brand_config(), "SKU / Marcas")
        tabs.addTab(self.create_personnel_config(), "Personal")
        
        tabs.addTab(self.create_printer_config(), "Impresora de Etiquetas")
        tabs.addTab(self.create_ticket_printer_config(), "Impresora de Tickets")
        tabs.addTab(self.create_database_config(), "Base de Datos")
        tabs.addTab(self.create_appearance_config(), "Apariencia del sistema")
        layout.addWidget(tabs)

        scroll.setWidget(page)
        return scroll

    def create_appearance_config(self):
        """Sección 'Apariencia del sistema' en Configuración (FASE 2: Modo claro y Modo oscuro)."""
        from PyQt6.QtWidgets import QRadioButton, QButtonGroup
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        card = ui.Card()
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 20, 20, 20)
        card_layout.setSpacing(14)

        lbl_header = ui.QLabel("🎨 Apariencia del sistema")
        lbl_header.setStyleSheet("font-size: 14pt; font-weight: bold; color: #0EA5E9;")
        card_layout.addWidget(lbl_header)

        lbl_desc = ui.QLabel(
            "Seleccione el tema visual de la aplicación. El cambio se aplica inmediatamente en todos los módulos "
            "y se guarda automáticamente para conservar su preferencia al cerrar y volver a abrir el sistema."
        )
        lbl_desc.setWordWrap(True)
        lbl_desc.setObjectName("Secondary")
        card_layout.addWidget(lbl_desc)

        self.theme_btn_group = QButtonGroup(self)
        self.rb_theme_light = QRadioButton("☀️ Modo claro (Predeterminado - Fondos claros, textos oscuros)")
        self.rb_theme_dark = QRadioButton("🌙 Modo oscuro (Fondos oscuros, textos claros)")
        self.rb_theme_light.setStyleSheet("font-size: 11pt; font-weight: bold; padding: 6px;")
        self.rb_theme_dark.setStyleSheet("font-size: 11pt; font-weight: bold; padding: 6px;")

        self.theme_btn_group.addButton(self.rb_theme_light)
        self.theme_btn_group.addButton(self.rb_theme_dark)

        cur_mode = ui.get_current_theme()
        if cur_mode == "dark":
            self.rb_theme_dark.setChecked(True)
        else:
            self.rb_theme_light.setChecked(True)

        self.rb_theme_light.toggled.connect(self._on_theme_radio_toggled)

        card_layout.addWidget(self.rb_theme_light)
        card_layout.addWidget(self.rb_theme_dark)

        self.lbl_theme_status = ui.QLabel(
            f"Tema actual activo: {'Modo oscuro' if cur_mode == 'dark' else 'Modo claro'}"
        )
        self.lbl_theme_status.setStyleSheet("color: #10B981; font-weight: bold; font-size: 10pt;")
        card_layout.addWidget(self.lbl_theme_status)

        layout.addWidget(card)
        layout.addStretch()
        return widget

    def _on_theme_radio_toggled(self, light_checked):
        new_mode = "light" if light_checked else "dark"
        self.apply_theme(new_mode, save_pref=True)

    def apply_theme(self, theme_mode="light", save_pref=True):
        """Aplica el Modo Claro o Modo Oscuro de forma global a toda la aplicación sin requerir reinicio."""
        mode = "dark" if str(theme_mode).lower().strip() == "dark" else "light"
        self.current_theme = mode
        if save_pref:
            sheet = ui.set_theme_preference(mode)
        else:
            ui.CURRENT_THEME = mode
            ui.STYLE_SHEET = ui.get_style_sheet(mode)
            sheet = ui.STYLE_SHEET

        self.setStyleSheet(sheet)

        if hasattr(self, 'sidebar') and self.sidebar:
            if mode == "light":
                self.sidebar.setStyleSheet("background-color: #E2E8F0; border-right: 1px solid #CBD5E1;")
                self.menu_list.setStyleSheet("""
                    QListWidget { background-color: transparent; border: none; padding-top: 20px; }
                    QListWidget::item { height: 50px; padding-left: 15px; color: #334155; border: none; }
                    QListWidget::item:selected { background-color: #FFFFFF; color: #0284C7; border-left: 4px solid #0EA5E9; font-weight: bold; }
                """)
                if hasattr(self, 'caja_status_card'):
                    self.caja_status_card.setStyleSheet("background-color: #FFFFFF; margin: 5px; border: 1px solid #CBD5E1; border-radius: 6px;")
            else:
                self.sidebar.setStyleSheet("background-color: #0F172A; border-right: 1px solid #1E293B;")
                self.menu_list.setStyleSheet("""
                    QListWidget { background-color: transparent; border: none; padding-top: 20px; }
                    QListWidget::item { height: 50px; padding-left: 15px; color: #94A3B8; border: none; }
                    QListWidget::item:selected { background-color: #334155; color: #0EA5E9; border-left: 4px solid #0EA5E9; font-weight: bold; }
                """)
                if hasattr(self, 'caja_status_card'):
                    self.caja_status_card.setStyleSheet("background-color: #1E293B; margin: 5px; border: 1px solid #334155; border-radius: 6px;")

        if hasattr(self, 'rb_theme_light') and hasattr(self, 'rb_theme_dark'):
            self.rb_theme_light.blockSignals(True)
            self.rb_theme_dark.blockSignals(True)
            self.rb_theme_light.setChecked(mode == "light")
            self.rb_theme_dark.setChecked(mode == "dark")
            self.rb_theme_light.blockSignals(False)
            self.rb_theme_dark.blockSignals(False)
        if hasattr(self, 'lbl_theme_status'):
            self.lbl_theme_status.setText(
                f"Tema actual activo: {'Modo oscuro' if mode == 'dark' else 'Modo claro'}"
            )

        # Redibujar gráficas del Dashboard con la paleta del tema activo
        if hasattr(self, 'sales_chart') and hasattr(self, 'inv_profit_chart'):
            try:
                self.update_dashboard_data()
            except Exception:
                pass

    def create_ticket_printer_config(self):
        from ticket_printer import printer
        widget = QWidget()
        layout = QFormLayout(widget)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)
        
        self.combo_ticket_printers = QComboBox()
        try:
            for p in printer.obtener_impresoras():
                self.combo_ticket_printers.addItem(p)
        except Exception: pass
        
        cfg = printer.get_config()
        idx = self.combo_ticket_printers.findText(cfg.get("printer_name", ""))
        if idx >= 0:
            self.combo_ticket_printers.setCurrentIndex(idx)
            
        self.combo_paper = QComboBox()
        self.combo_paper.addItems(["58", "80"])
        idx = self.combo_paper.findText(str(cfg.get("paper_width", 58)))
        if idx >= 0: self.combo_paper.setCurrentIndex(idx)
        
        self.combo_copies = QComboBox()
        self.combo_copies.addItems(["1", "2", "3"])
        idx = self.combo_copies.findText(str(cfg.get("copies", 1)))
        if idx >= 0: self.combo_copies.setCurrentIndex(idx)
        
        from PyQt6.QtWidgets import QCheckBox
        self.chk_cut = QCheckBox("Corte Automático")
        self.chk_cut.setChecked(cfg.get("auto_cut", True))
        
        self.chk_drawer = QCheckBox("Apertura Cajón de Dinero")
        self.chk_drawer.setChecked(cfg.get("cash_drawer", True))
        
        btn_save = ui.PrimaryButton("Guardar Configuración")
        btn_save.clicked.connect(self.save_ticket_printer_config)
        
        btn_test = ui.PrimaryButton("Impresión de Prueba")
        btn_test.setObjectName("Secondary")
        btn_test.clicked.connect(self.print_test_ticket)
        
        btn_diag = ui.PrimaryButton("Diagnóstico")
        btn_diag.setStyleSheet("background-color: #F59E0B; color: white;")
        btn_diag.clicked.connect(self.diagnose_ticket_printer)
        
        row_widget = QWidget()
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(0,0,0,0)
        row_layout.addWidget(btn_test)
        row_layout.addWidget(btn_diag)
        
        layout.addRow("Impresora:", self.combo_ticket_printers)
        layout.addRow("Ancho de papel (mm):", self.combo_paper)
        layout.addRow("Copias:", self.combo_copies)
        layout.addRow("", self.chk_cut)
        layout.addRow("", self.chk_drawer)
        layout.addRow("", btn_save)
        layout.addRow("", row_widget)
        
        return widget

    def save_ticket_printer_config(self):
        try:
            from ticket_printer import printer
            printer.set_config("printer_name", self.combo_ticket_printers.currentText())
            printer.set_config("paper_width", int(self.combo_paper.currentText()))
            printer.set_config("copies", int(self.combo_copies.currentText()))
            printer.set_config("auto_cut", self.chk_cut.isChecked())
            printer.set_config("cash_drawer", self.chk_drawer.isChecked())
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.information(self, "Éxito", "Configuración de ticket guardada.")
        except Exception as e:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.critical(self, "Error", f"No se pudo guardar la configuración: {e}")

    def print_test_ticket(self):
        try:
            from ticket_printer import printer
            printer.imprimir_ticket_prueba_sync()
            QMessageBox.information(self, "Éxito", "Comando de prueba enviado correctamente a la impresora de tickets.\n\nSi no sale nada, asegúrate de que esté encendida y seleccionada correctamente.")
        except Exception as e:
            import traceback
            error_details = traceback.format_exc()
            QMessageBox.critical(self, "Error de Impresión", f"No se pudo imprimir el ticket de prueba.\n\nFallo detectado:\n{e}\n\nDetalles técnicos:\n{error_details}")

    def diagnose_ticket_printer(self):
        from ticket_printer import printer
        report = printer.diagnose()
        from PyQt6.QtWidgets import QMessageBox
        msg = QMessageBox(self)
        msg.setWindowTitle("Diagnóstico de Impresora de Tickets")
        msg.setText(report)
        msg.exec()

    def create_printer_config(self):
        from printing.printer_config import PrinterConfig
        self.printer_config = PrinterConfig()
        
        widget = QWidget()
        layout = QFormLayout(widget)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)
        
        self.combo_printers = QComboBox()
        try:
            from PyQt6.QtPrintSupport import QPrinterInfo
            for printer_info in QPrinterInfo.availablePrinters():
                self.combo_printers.addItem(printer_info.printerName())
        except Exception:
            pass
            
        index = self.combo_printers.findText(self.printer_config.printer_name)
        if index >= 0:
            self.combo_printers.setCurrentIndex(index)
            
        # Campos de conexión ocultos/precargados
        # self.combo_connection = QComboBox()
        # self.input_com_port = ui.SearchField("COM1")
        # self.input_baud_rate = ui.SearchField("9600")
            
        self.input_width = ui.SearchField("58")
        self.input_width.setText(str(self.printer_config.label_width_mm))
        
        self.input_height = ui.SearchField("30")
        self.input_height.setText(str(self.printer_config.label_height_mm))
        
        self.input_dpi = ui.SearchField("203")
        self.input_dpi.setText(str(self.printer_config.dpi))
        
        self.input_ml = ui.SearchField("2")
        self.input_ml.setText(str(self.printer_config.margin_left_mm))
        self.input_mr = ui.SearchField("2")
        self.input_mr.setText(str(self.printer_config.margin_right_mm))
        self.input_mt = ui.SearchField("2")
        self.input_mt.setText(str(self.printer_config.margin_top_mm))
        self.input_mb = ui.SearchField("2")
        self.input_mb.setText(str(self.printer_config.margin_bottom_mm))
        
        btn_save = ui.PrimaryButton("Guardar Configuración")
        btn_save.clicked.connect(self.save_printer_config)
        
        btn_test = ui.PrimaryButton("Imprimir etiqueta de prueba")
        btn_test.setObjectName("Secondary")
        btn_test.clicked.connect(self.print_test_label)
        
        btn_diag = ui.PrimaryButton("Diagnóstico")
        btn_diag.setStyleSheet("background-color: #F59E0B; color: white;")
        btn_diag.clicked.connect(self.diagnose_label_printer)
        
        btn_scanner_test = ui.PrimaryButton("🔍 Probar Lector y Vista Previa")
        btn_scanner_test.setStyleSheet("background-color: #0284C7; color: white;")
        btn_scanner_test.clicked.connect(self.open_barcode_scanner_test_dialog)
        
        row_widget = QWidget()
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(0,0,0,0)
        row_layout.addWidget(btn_test)
        row_layout.addWidget(btn_diag)
        row_layout.addWidget(btn_scanner_test)
        
        layout.addRow("Impresora:", self.combo_printers)
        layout.addRow("Ancho (mm):", self.input_width)
        layout.addRow("Alto (mm):", self.input_height)
        layout.addRow("DPI:", self.input_dpi)
        layout.addRow("Margen Izq (mm):", self.input_ml)
        layout.addRow("Margen Der (mm):", self.input_mr)
        layout.addRow("Margen Sup (mm):", self.input_mt)
        layout.addRow("Margen Inf (mm):", self.input_mb)
        layout.addRow("", btn_save)
        layout.addRow("", row_widget)
        
        return widget
        
    def save_printer_config(self):
        try:
            self.printer_config.printer_name = self.combo_printers.currentText()
            self.printer_config.connection_type = "windows"
            self.printer_config.com_port = "COM1"
            self.printer_config.baud_rate = 9600
            
            self.printer_config.label_width_mm = float(self.input_width.text())
            self.printer_config.label_height_mm = float(self.input_height.text())
            self.printer_config.dpi = int(self.input_dpi.text())
            self.printer_config.margin_left_mm = float(self.input_ml.text())
            self.printer_config.margin_right_mm = float(self.input_mr.text())
            self.printer_config.margin_top_mm = float(self.input_mt.text())
            self.printer_config.margin_bottom_mm = float(self.input_mb.text())
            
            self.printer_config.save()
            QMessageBox.information(self, "Éxito", "Configuración de impresora guardada correctamente.")
        except ValueError:
            QMessageBox.warning(self, "Error", "Valores numéricos inválidos.")

    def print_test_label(self):
        try:
            from printing.thermal_printer import ThermalLabelPrinter
            printer = ThermalLabelPrinter()
            printer.print_test_label()
            QMessageBox.information(self, "Éxito", "Comando de prueba enviado correctamente a la impresora de etiquetas.\n\nSi no sale nada, asegúrate de que esté encendida y seleccionada correctamente.")
        except Exception as e:
            import traceback
            error_details = traceback.format_exc()
            QMessageBox.critical(self, "Error de Impresión", f"No se pudo imprimir la etiqueta de prueba.\n\nFallo detectado:\n{e}\n\nDetalles técnicos:\n{error_details}")

    def diagnose_label_printer(self):
        from printing.thermal_printer import ThermalLabelPrinter
        printer = ThermalLabelPrinter()
        report = printer.diagnose()
        from PyQt6.QtWidgets import QMessageBox
        msg = QMessageBox(self)
        msg.setWindowTitle("Diagnóstico de Impresora de Etiquetas")
        msg.setText(report)
        msg.exec()

    def require_admin_authorization(self, action_label="esta operación crítica"):
        """
        AUD-SEC-01: Solicita y valida el PIN/contraseña de Administrador si está configurado en system_security.
        """
        if not self.db.has_admin_pin():
            return True
        pin, ok = QInputDialog.getText(
            self,
            "🔒 Autorización de Administrador Requerida",
            f"Ingrese el PIN o contraseña de Administrador para autorizar {action_label}:",
            QLineEdit.EchoMode.Password
        )
        if not ok:
            return False
        if not self.db.verify_admin_pin(pin):
            QMessageBox.critical(
                self,
                "Acceso Denegado",
                "El PIN o contraseña de Administrador ingresado es incorrecto. Operación cancelada."
            )
            return False
        return True

    def configure_admin_pin_action(self):
        if self.db.has_admin_pin():
            if not self.require_admin_authorization("cambiar el PIN de Administrador"):
                return
        new_pin, ok = QInputDialog.getText(
            self,
            "🔑 Configurar PIN de Administrador",
            "Ingrese el nuevo PIN o contraseña de Administrador (mínimo 4 caracteres):",
            QLineEdit.EchoMode.Password
        )
        if not ok or not new_pin:
            return
        success, msg = self.db.set_admin_pin(new_pin)
        if success:
            if hasattr(self, "lbl_admin_pin_status"):
                self.lbl_admin_pin_status.setText("Estado PIN Administrador: 🟢 Activo (Protegiendo operaciones críticas)")
                self.lbl_admin_pin_status.setStyleSheet("color: #10B981; font-weight: bold;")
            QMessageBox.information(self, "Seguridad Actualizada", msg)
        else:
            QMessageBox.warning(self, "Validación", msg)

    def create_database_config(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        lbl_info = ui.QLabel(
            "La base de datos se almacena en una ubicación persistente del equipo para que puedas mover o actualizar "
            "el ejecutable sin perder información. Todas las exportaciones y restauraciones usan la SQLite Online Backup API "
            "con verificación de integridad y respaldo automático previo."
        )
        lbl_info.setWordWrap(True)
        lbl_info.setStyleSheet("color: #64748B; font-size: 10.5pt;")
        layout.addWidget(lbl_info)

        # Panel de Estado, Almacenamiento Persistente e Integridad
        health_card = ui.Card()
        health_l = QVBoxLayout(health_card)
        health_l.setContentsMargins(14, 12, 14, 12)
        health_l.setSpacing(6)

        self.lbl_db_storage_path = ui.QLabel(f"📁 Base de datos activa: {os.path.abspath(self.db.db_path)}")
        self.lbl_db_storage_path.setWordWrap(True)
        self.lbl_db_storage_path.setStyleSheet("font-weight: bold; font-size: 9.5pt;")

        self.lbl_db_health_status = ui.QLabel("Estado de integridad: Verificando...")
        self.lbl_db_health_status.setStyleSheet("color: #10B981; font-weight: bold; font-size: 9.5pt;")

        health_btns = QHBoxLayout()
        btn_open_dir = ui.TableActionButton("📂 Abrir Carpeta de Datos / Respaldos")
        btn_open_dir.setMinimumHeight(34)
        btn_open_dir.clicked.connect(self.open_data_folder_action)

        btn_check_health = ui.TableActionButton("🛡️ Verificar Integridad Ahora")
        btn_check_health.setMinimumHeight(34)
        btn_check_health.clicked.connect(self.verify_database_health_action)

        health_btns.addWidget(btn_open_dir)
        health_btns.addWidget(btn_check_health)
        health_btns.addStretch()

        health_l.addWidget(self.lbl_db_storage_path)
        health_l.addWidget(self.lbl_db_health_status)
        health_l.addLayout(health_btns)
        layout.addWidget(health_card)

        # Panel de Seguridad Administrativa (AUD-SEC-01)
        sec_card = ui.Card()
        sec_layout = QHBoxLayout(sec_card)
        has_pin = self.db.has_admin_pin()
        self.lbl_admin_pin_status = ui.QLabel(
            "Estado PIN Administrador: 🟢 Activo (Protegiendo operaciones críticas)"
            if has_pin else "Estado PIN Administrador: ⚪ Sin configurar (Opcional)"
        )
        self.lbl_admin_pin_status.setStyleSheet(
            f"color: {'#10B981' if has_pin else '#F59E0B'}; font-weight: bold;"
        )
        btn_set_pin = ui.PrimaryButton("🔑 Configurar / Cambiar PIN de Administrador")
        btn_set_pin.clicked.connect(self.configure_admin_pin_action)
        sec_layout.addWidget(self.lbl_admin_pin_status)
        sec_layout.addStretch()
        sec_layout.addWidget(btn_set_pin)
        layout.addWidget(sec_card)

        btn_export = ui.PrimaryButton("⬇️ Exportar Base de Datos (Respaldo Consistente SQLite)")
        btn_export.setFixedHeight(44)
        btn_export.clicked.connect(self.export_database_action)
        
        btn_import = ui.PrimaryButton("⬆️ Restaurar Base de Datos desde Respaldo (Protocolo Seguro)")
        btn_import.setFixedHeight(44)
        btn_import.clicked.connect(self.import_database_action)

        layout.addWidget(btn_export)
        layout.addWidget(btn_import)

        # Bitácora auditable de respaldos y restauraciones
        lbl_log = ui.QLabel("📜 Bitácora Reciente de Respaldos y Restauraciones:")
        lbl_log.setStyleSheet("font-weight: bold; font-size: 10pt; margin-top: 6px;")
        layout.addWidget(lbl_log)

        self.db_log_table = QTableWidget(0, 5)
        self.db_log_table.setHorizontalHeaderLabels(["Fecha / Hora", "Operación", "Estado", "Esquema", "Detalle"])
        self.db_log_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.db_log_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.db_log_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.db_log_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.db_log_table.verticalHeader().setVisible(False)
        self.db_log_table.setMinimumHeight(140)
        self.db_log_table.setMaximumHeight(200)
        layout.addWidget(self.db_log_table)
        
        lbl_danger = ui.QLabel("ZONA DE PELIGRO:")
        lbl_danger.setStyleSheet("color: #EF4444; font-weight: bold; font-size: 11pt; margin-top: 10px;")

        btn_reset = ui.AlertButton("🗑️ Borrar y Reiniciar Base de Datos (Fábrica)")
        btn_reset.setFixedHeight(44)
        btn_reset.clicked.connect(self.reset_database_action)

        layout.addWidget(lbl_danger)
        layout.addWidget(btn_reset)
        layout.addStretch()

        self.refresh_db_health_and_log()
        return widget

    def refresh_db_health_and_log(self):
        """Actualiza el indicador de salud SQLite (WAL/integridad/esquema) y la bitácora de respaldos."""
        if hasattr(self, "lbl_db_storage_path"):
            self.lbl_db_storage_path.setText(f"📁 Base de datos activa: {os.path.abspath(self.db.db_path)}")
        if hasattr(self, "lbl_db_health_status"):
            health = self.db.verify_database_health()
            size_kb = health["file_size_bytes"] / 1024.0
            if health["ok"]:
                self.lbl_db_health_status.setText(
                    f"🟢 Integridad: OK  |  Modo Journal: {health['journal_mode'].upper()}  |  "
                    f"Esquema: v{health['schema_version']}  |  Tamaño: {size_kb:,.1f} KB"
                )
                self.lbl_db_health_status.setStyleSheet("color: #10B981; font-weight: bold; font-size: 9.5pt;")
            else:
                self.lbl_db_health_status.setText(f"🔴 Alerta de Integridad: {health['integrity_check']}")
                self.lbl_db_health_status.setStyleSheet("color: #EF4444; font-weight: bold; font-size: 9.5pt;")
        if hasattr(self, "db_log_table"):
            entries = self.db.get_maintenance_log(limit=25)
            self.db_log_table.setRowCount(0)
            for ent in entries:
                r = self.db_log_table.rowCount()
                self.db_log_table.insertRow(r)
                ts = str(ent.get("timestamp", ""))
                act = str(ent.get("action", ""))
                st = str(ent.get("status", ""))
                sv = ent.get("active_schema_version") or ent.get("schema_version") or "-"
                sha_short = str(ent.get("sha256", ""))[:12]
                msg = str(ent.get("message", ""))
                if sha_short:
                    msg = f"{msg} [SHA256: {sha_short}...]"
                vals = [ts, act, st, f"v{sv}" if str(sv).isdigit() else str(sv), msg]
                for c_i, v in enumerate(vals):
                    it = QTableWidgetItem(v)
                    if c_i in (0, 2, 3):
                        it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if c_i == 2:
                        it.setForeground(QBrush(QColor("#10B981" if st == "OK" else "#EF4444")))
                    self.db_log_table.setItem(r, c_i, it)

    def open_data_folder_action(self):
        folder = os.path.dirname(os.path.abspath(self.db.db_path))
        try:
            if hasattr(os, "startfile"):
                os.startfile(folder)
            else:
                QMessageBox.information(self, "Ubicación de Datos", f"Carpeta de datos persistentes:\n{folder}")
        except Exception as e:
            QMessageBox.warning(self, "Aviso", f"No se pudo abrir la carpeta:\n{folder}\n\nDetalle: {e}")

    def verify_database_health_action(self):
        health = self.db.verify_database_health()
        self.refresh_db_health_and_log()
        if health["ok"]:
            QMessageBox.information(
                self,
                "Verificación de Integridad SQLite",
                f"✅ La base de datos se encuentra íntegra y saludable.\n\n"
                f"• PRAGMA integrity_check: {health['integrity_check']}\n"
                f"• Modo Journal: {health['journal_mode'].upper()}\n"
                f"• Claves Foráneas (FK): {'ACTIVAS' if health['foreign_keys'] else 'INACTIVAS'}\n"
                f"• Versión de Esquema: v{health['schema_version']}\n"
                f"• Ubicación: {health['db_path']}\n"
                f"• Respaldos automáticos: {health['backups_dir']}"
            )
        else:
            QMessageBox.critical(
                self,
                "Alerta de Integridad",
                f"❌ Se detectó un problema al verificar la base de datos:\n\n{health['integrity_check']}"
            )

    def reload_all_modules_after_restore(self):
        """Recarga de forma segura todas las vistas del ERP/POS tras una restauración verificada."""
        try:
            self.clear_sale()
        except Exception:
            pass
        for method_name in (
            "load_inventory_data",
            "update_dashboard_data",
            "update_caja_view",
            "update_global_caja_status",
            "load_pos_customers",
            "refresh_purchase_selectors",
            "load_suppliers_table",
            "load_cards_table",
            "load_categories_table",
            "load_brands_table",
            "load_personnel_table",
            "refresh_pos_tax_ui",
            "refresh_db_health_and_log",
        ):
            if hasattr(self, method_name):
                try:
                    getattr(self, method_name)()
                except Exception:
                    pass
        if hasattr(self, "purchases_tab") and self.purchases_tab:
            try:
                self.purchases_tab.load_orders()
            except Exception:
                pass
        if hasattr(self, "finances_tab") and self.finances_tab:
            try:
                self.finances_tab.load_data()
            except Exception:
                pass
        if hasattr(self, "customers_tab") and self.customers_tab:
            try:
                self.customers_tab.load_customers()
            except Exception:
                pass

    def export_database_action(self):
        if not self.require_admin_authorization("exportar la base de datos"):
            return
        default_name = f"Respaldo_ProVision_{datetime.now().strftime('%Y%m%d_%H%M')}.db"
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Exportar Base de Datos (Respaldo Consistente)", default_name, "Database Files (*.db);;All Files (*)"
        )
        if file_path:
            ok, res_or_err, meta = self.db.create_consistent_backup(
                file_path,
                action="EXPORT_MANUAL",
                reason="Exportación manual desde Configuración -> Base de Datos"
            )
            self.refresh_db_health_and_log()
            if ok:
                QMessageBox.information(
                    self,
                    "Exportación Consistente Exitosa",
                    f"✅ Respaldo completo y consistente generado vía SQLite Online Backup API:\n\n"
                    f"• Archivo: {res_or_err}\n"
                    f"• Integridad: OK (PRAGMA integrity_check)\n"
                    f"• Versión de esquema: v{meta.get('schema_version', self.db.SCHEMA_VERSION)}\n"
                    f"• Productos: {meta.get('products_count', 0)}  |  Ventas: {meta.get('sales_count', 0)}\n"
                    f"• Huella SHA-256: {str(meta.get('sha256', ''))[:24]}..."
                )
            else:
                QMessageBox.critical(self, "Error al Exportar", f"No se pudo exportar la base de datos:\n{res_or_err}")

    def import_database_action(self):
        if not self.require_admin_authorization("restaurar y reemplazar la base de datos"):
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar Archivo de Respaldo SQLite", "", "Database Files (*.db);;All Files (*)"
        )
        if file_path:
            # Pasos 2 y 3: Validar formato, integridad, tablas y compatibilidad de versión antes de confirmar
            is_valid, val_msg, info = self.db.inspect_sqlite_backup_file(file_path)
            if not is_valid:
                QMessageBox.critical(
                    self,
                    "Archivo de Respaldo Inválido",
                    f"No se puede restaurar el archivo seleccionado por seguridad:\n\n{val_msg}\n\n"
                    "Tu base de datos actual NO ha sido modificada."
                )
                self.refresh_db_health_and_log()
                return

            reply = QMessageBox.warning(
                self,
                "Confirmar Restauración Segura de Base de Datos",
                f"Se validó el respaldo seleccionado:\n"
                f"• Archivo: {os.path.basename(file_path)}\n"
                f"• Integridad: OK (PRAGMA integrity_check)\n"
                f"• Esquema: v{info.get('schema_version', 0)}  |  Productos: {info.get('products_count', 0)}  |  Ventas: {info.get('sales_count', 0)}\n\n"
                "⚠️ Al continuar:\n"
                "1. Se creará automáticamente un respaldo consistente de tu base de datos actual.\n"
                "2. El archivo se restaurará primero en un entorno temporal y se verificará su integridad.\n"
                "3. Se limpiarán archivos auxiliares (-wal/-shm) y se sustituirá de forma atómica (con rollback automático si ocurre un error).\n\n"
                "¿Deseas proceder con la restauración segura?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                ok, msg, details = self.db.restore_database_safely(
                    file_path,
                    reason="Restauración manual desde Configuración -> Base de Datos"
                )
                if ok:
                    self.reload_all_modules_after_restore()
                    QMessageBox.information(
                        self,
                        "Restauración Completada y Verificada",
                        f"✅ {msg}\n\n"
                        f"• Respaldo de seguridad de tu BD anterior guardado en:\n  {details.get('pre_restore_backup', '')}\n"
                        f"• Esquema activo: v{details.get('active_schema_version', self.db.SCHEMA_VERSION)} (Modo {str(details.get('journal_mode', 'wal')).upper()})\n"
                        f"• Productos cargados: {details.get('products_count', 0)}  |  Ventas cargadas: {details.get('sales_count', 0)}\n\n"
                        "Todas las pantallas se han actualizado con la base de datos restaurada."
                    )
                else:
                    self.refresh_db_health_and_log()
                    QMessageBox.critical(self, "Restauración Cancelada (Rollback Seguro)", msg)

    def reset_database_action(self):
        if not self.require_admin_authorization("borrar y reiniciar la base de datos de fábrica"):
            return
        reply1 = QMessageBox.warning(
            self, "⚠️ ADVERTENCIA CRÍTICA ⚠️", 
            "Estás a punto de ELIMINAR PERMANENTEMENTE TODA LA INFORMACIÓN registrada en el programa "
            "(ventas, compras, inventario, gastos, cuentas por pagar, clientes, cortes de caja).\n\n"
            "Solo se conservarán las configuraciones base como categorías, proveedores, marcas y tarjetas.\n\n"
            "¿Estás seguro de que deseas continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply1 == QMessageBox.StandardButton.Yes:
            reply2 = QMessageBox.critical(
                self, "⚠️ SEGUNDA VALIDACIÓN REQUERIDA ⚠️", 
                "Esta es la ÚLTIMA ADVERTENCIA. Esta acción es IRREVERSIBLE y se perderán todos los datos operativos para siempre.\n\n"
                "¿Confirmas que deseas BORRAR todo y empezar desde cero?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if reply2 == QMessageBox.StandardButton.Yes:
                success, error = self.db.factory_reset()
                if success:
                    QMessageBox.information(
                        self, "Éxito", 
                        "La base de datos se ha limpiado correctamente y el sistema ha vuelto a sus valores de fábrica.\n\n"
                        "El sistema se cerrará ahora para aplicar los cambios de forma segura. Por favor, ábrelo de nuevo."
                    )
                    import sys
                    sys.exit(0)
                else:
                    QMessageBox.critical(self, "Error", f"Ocurrió un error al limpiar la base de datos:\n{error}")

    def create_supplier_config(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)

        top = QHBoxLayout()
        self.supplier_input = ui.QLineEdit()
        self.supplier_input.setPlaceholderText("Nombre del nuevo proveedor...")
        btn_add = ui.PrimaryButton("Añadir")
        btn_add.clicked.connect(self.add_supplier)
        top.addWidget(self.supplier_input)
        top.addWidget(btn_add)
        layout.addLayout(top)

        self.supplier_table = QTableWidget(0, 2)
        self.supplier_table.setHorizontalHeaderLabels(["ID", "Nombre"])
        self.supplier_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.supplier_table.verticalHeader().setDefaultSectionSize(35)
        self.supplier_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.supplier_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        layout.addWidget(self.supplier_table)

        btn_del = ui.AlertButton("Eliminar Seleccionado")
        btn_del.clicked.connect(self.delete_supplier)
        layout.addWidget(btn_del)

        self.load_suppliers_table()
        return widget

    def create_card_config(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)

        form_layout = QGridLayout()
        self.card_name_input = ui.QLineEdit()
        self.card_name_input.setPlaceholderText("Nombre de tarjeta (ej. Oro)")
        
        self.card_bank_input = ui.QLineEdit()
        self.card_bank_input.setPlaceholderText("Banco (ej. BBVA)")
        
        self.card_digits_input = ui.QLineEdit()
        self.card_digits_input.setPlaceholderText("Últimos 4 dígitos")
        
        self.card_limit_input = ui.QLineEdit()
        self.card_limit_input.setPlaceholderText("Límite de crédito")
        
        self.card_cut_input = ui.QLineEdit()
        self.card_cut_input.setPlaceholderText("Día de corte (ej. 15)")
        
        self.card_pay_input = ui.QLineEdit()
        self.card_pay_input.setPlaceholderText("Día límite de pago (ej. 5)")
        
        self.card_active_check = QCheckBox("Activa")
        self.card_active_check.setChecked(True)
        
        btn_add = ui.PrimaryButton("Añadir / Actualizar")
        btn_add.clicked.connect(self.add_card)
        
        form_layout.addWidget(ui.QLabel("Nombre:"), 0, 0)
        form_layout.addWidget(self.card_name_input, 0, 1)
        form_layout.addWidget(ui.QLabel("Banco:"), 0, 2)
        form_layout.addWidget(self.card_bank_input, 0, 3)
        
        form_layout.addWidget(ui.QLabel("Dígitos:"), 1, 0)
        form_layout.addWidget(self.card_digits_input, 1, 1)
        form_layout.addWidget(ui.QLabel("Límite:"), 1, 2)
        form_layout.addWidget(self.card_limit_input, 1, 3)
        
        form_layout.addWidget(ui.QLabel("Día Corte:"), 2, 0)
        form_layout.addWidget(self.card_cut_input, 2, 1)
        form_layout.addWidget(ui.QLabel("Día Pago:"), 2, 2)
        form_layout.addWidget(self.card_pay_input, 2, 3)
        
        form_layout.addWidget(self.card_active_check, 3, 0)
        form_layout.addWidget(btn_add, 3, 3)
        
        layout.addLayout(form_layout)

        self.card_table = QTableWidget(0, 8)
        self.card_table.setHorizontalHeaderLabels(["ID", "Nombre", "Banco", "Dígitos", "Límite", "Día Corte", "Día Pago", "Estado"])
        self.card_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.card_table.verticalHeader().setDefaultSectionSize(35)
        self.card_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.card_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        layout.addWidget(self.card_table)

        btn_del = ui.AlertButton("Eliminar Seleccionada")
        btn_del.clicked.connect(self.delete_card)
        layout.addWidget(btn_del)

        self.load_cards_table()
        return widget

    def load_suppliers_table(self):
        suppliers = self.db.get_all_suppliers()
        self.supplier_table.setRowCount(0)
        for s_id, name in suppliers:
            row = self.supplier_table.rowCount()
            self.supplier_table.insertRow(row)
            
            item_id = QTableWidgetItem(str(s_id))
            item_id.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.supplier_table.setItem(row, 0, item_id)
            
            item_name = QTableWidgetItem(name)
            item_name.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.supplier_table.setItem(row, 1, item_name)

    def load_cards_table(self):
        cards = self.db.get_all_credit_cards()
        self.card_table.setRowCount(0)
        for card in cards:
            c_id, name, cut_day, payment_day, bank, last_digits, limit, is_active = card
            row = self.card_table.rowCount()
            self.card_table.insertRow(row)
            
            items = [
                str(c_id),
                str(name),
                str(bank or ""),
                str(last_digits or ""),
                f"$ {limit:.2f}" if limit else "$ 0.00",
                str(cut_day or ""),
                str(payment_day or ""),
                "Activa" if is_active else "Inactiva"
            ]
            for col, text in enumerate(items):
                it = QTableWidgetItem(text)
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter if col not in [1,2] else Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter)
                self.card_table.setItem(row, col, it)

    def add_supplier(self):
        name = self.supplier_input.text()
        if name and self.db.add_supplier(name):
            self.supplier_input.clear()
            self.load_suppliers_table()
            self.refresh_purchase_selectors()
        else:
            QMessageBox.warning(self, "Error", "No se pudo añadir el proveedor.")

    def delete_supplier(self):
        row = self.supplier_table.currentRow()
        if row >= 0:
            s_id = int(self.supplier_table.item(row, 0).text())
            s_name = self.supplier_table.item(row, 1).text()
            if self.db.delete_supplier(s_id):
                self.load_suppliers_table()
                self.refresh_purchase_selectors()
            else:
                QMessageBox.warning(
                    self, "No se puede eliminar",
                    f"El proveedor '{s_name}' tiene compras u órdenes registradas y no puede eliminarse para proteger el historial."
                )

    def add_card(self):
        name = self.card_name_input.text()
        bank = self.card_bank_input.text()
        digits = self.card_digits_input.text()
        
        try: limit = float(self.card_limit_input.text()) if self.card_limit_input.text() else 0.0
        except ValueError: limit = 0.0
        
        try: cut = int(self.card_cut_input.text()) if self.card_cut_input.text() else None
        except ValueError: cut = None
        
        try: pay = int(self.card_pay_input.text()) if self.card_pay_input.text() else None
        except ValueError: pay = None
        
        is_active = 1 if self.card_active_check.isChecked() else 0
        
        if name and self.db.add_credit_card(name, cut, pay, bank, digits, limit, is_active):
            self.card_name_input.clear()
            self.card_bank_input.clear()
            self.card_digits_input.clear()
            self.card_limit_input.clear()
            self.card_cut_input.clear()
            self.card_pay_input.clear()
            self.load_cards_table()
            self.refresh_purchase_selectors()
        else:
            QMessageBox.warning(self, "Error", "No se pudo añadir la tarjeta.")

    def delete_card(self):
        row = self.card_table.currentRow()
        if row >= 0:
            c_id = int(self.card_table.item(row, 0).text())
            c_name = self.card_table.item(row, 1).text()
            if self.db.delete_credit_card(c_id):
                self.load_cards_table()
                self.refresh_purchase_selectors()
            else:
                QMessageBox.warning(
                    self, "No se puede eliminar",
                    f"La tarjeta '{c_name}' tiene cuentas por pagar o gastos asociados y no puede eliminarse."
                )

    def refresh_purchase_selectors(self):
        """Actualiza los combo boxes en la sección de compras y configuración."""
        suppliers = self.db.get_all_suppliers()
        if hasattr(self, 'compra_supplier'):
            self.compra_supplier.clear()
            for s_id, name in suppliers:
                self.compra_supplier.addItem(name, s_id)
        if hasattr(self, 'combo_supplier'):
            self.combo_supplier.clear()
            for s_id, name in suppliers:
                self.combo_supplier.addItem(name, s_id)
        if hasattr(self, 'purchases_tab'):
            self.purchases_tab.load_suppliers()
            self.purchases_tab.load_cards()

        if hasattr(self, 'card_selector'):
            self.card_selector.clear()
            cards = self.db.get_all_credit_cards()
            for card in cards:
                c_id, name = card[0], card[1]
                self.card_selector.addItem(name, c_id)

        personnel = self.db.get_all_personnel()
        if hasattr(self, 'compra_responsible'):
            self.compra_responsible.clear()
            for p_id, name in personnel:
                self.compra_responsible.addItem(name, p_id)
        if hasattr(self, 'combo_responsible'):
            self.combo_responsible.clear()
            for p_id, name in personnel:
                self.combo_responsible.addItem(name, p_id)

    def create_category_config(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)

        top = QHBoxLayout()
        self.category_input = ui.QLineEdit()
        self.category_input.setPlaceholderText("Nombre de la nueva categoría...")
        btn_add = ui.PrimaryButton("Añadir")
        btn_add.clicked.connect(self.add_category)
        top.addWidget(self.category_input)
        top.addWidget(btn_add)
        layout.addLayout(top)

        self.category_table = QTableWidget(0, 2)
        self.category_table.setHorizontalHeaderLabels(["ID", "Nombre"])
        self.category_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.category_table.verticalHeader().setDefaultSectionSize(35)
        self.category_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.category_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        layout.addWidget(self.category_table)

        btn_del = ui.AlertButton("Eliminar Seleccionada")
        btn_del.clicked.connect(self.delete_category)
        layout.addWidget(btn_del)

        self.load_categories_table()
        return widget

    def load_categories_table(self):
        categories = self.db.get_all_categories()
        self.category_table.setRowCount(0)
        for c_id, name in categories:
            row = self.category_table.rowCount()
            self.category_table.insertRow(row)
            
            item_id = QTableWidgetItem(str(c_id))
            item_id.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.category_table.setItem(row, 0, item_id)
            
            item_name = QTableWidgetItem(name)
            item_name.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.category_table.setItem(row, 1, item_name)

    def add_category(self):
        name = self.category_input.text()
        if name and self.db.add_category(name):
            self.category_input.clear()
            self.load_categories_table()
        else:
            QMessageBox.warning(self, "Error", "No se pudo añadir la categoría.")

    def delete_category(self):
        row = self.category_table.currentRow()
        if row >= 0:
            c_id = int(self.category_table.item(row, 0).text())
            if self.db.delete_category(c_id):
                self.load_categories_table()

    def create_brand_config(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)

        top = QHBoxLayout()
        self.brand_name_input = ui.QLineEdit()
        self.brand_name_input.setPlaceholderText("Nombre de la Marca (ej. Dewalt)")
        self.brand_prefix_input = ui.QLineEdit()
        self.brand_prefix_input.setPlaceholderText("Prefijo (ej. DW)")
        btn_add = ui.PrimaryButton("Añadir")
        btn_add.clicked.connect(self.add_brand_prefix)
        top.addWidget(self.brand_name_input)
        top.addWidget(self.brand_prefix_input)
        top.addWidget(btn_add)
        layout.addLayout(top)

        self.brand_table = QTableWidget(0, 3)
        self.brand_table.setHorizontalHeaderLabels(["ID", "Marca", "Prefijo"])
        self.brand_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.brand_table.verticalHeader().setDefaultSectionSize(35)
        self.brand_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.brand_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        layout.addWidget(self.brand_table)

        btn_del = ui.AlertButton("Eliminar Seleccionado")
        btn_del.clicked.connect(self.delete_brand_prefix)
        layout.addWidget(btn_del)

        self.load_brand_table()
        return widget

    def load_brand_table(self):
        prefixes = self.db.get_all_brand_prefixes()
        self.brand_table.setRowCount(0)
        for p_id, brand, prefix in prefixes:
            row = self.brand_table.rowCount()
            self.brand_table.insertRow(row)
            
            item_id = QTableWidgetItem(str(p_id))
            item_id.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.brand_table.setItem(row, 0, item_id)
            
            item_brand = QTableWidgetItem(brand)
            item_brand.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.brand_table.setItem(row, 1, item_brand)

            item_prefix = QTableWidgetItem(prefix)
            item_prefix.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.brand_table.setItem(row, 2, item_prefix)

    def add_brand_prefix(self):
        brand = self.brand_name_input.text()
        prefix = self.brand_prefix_input.text()
        if brand and prefix and self.db.add_brand_prefix(brand, prefix):
            self.brand_name_input.clear()
            self.brand_prefix_input.clear()
            self.load_brand_table()
        else:
            QMessageBox.warning(self, "Error", "No se pudo añadir. Verifique que no esté duplicado y que ambos campos tengan texto.")

    def delete_brand_prefix(self):
        row = self.brand_table.currentRow()
        if row >= 0:
            p_id = int(self.brand_table.item(row, 0).text())
            if self.db.delete_brand_prefix(p_id):
                self.load_brand_table()

    def create_personnel_config(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)

        top = QHBoxLayout()
        self.personnel_input = ui.QLineEdit()
        self.personnel_input.setPlaceholderText("Nombre del nuevo personal...")
        btn_add = ui.PrimaryButton("Añadir")
        btn_add.clicked.connect(self.add_personnel)
        top.addWidget(self.personnel_input)
        top.addWidget(btn_add)
        layout.addLayout(top)

        self.personnel_table = QTableWidget(0, 2)
        self.personnel_table.setHorizontalHeaderLabels(["ID", "Nombre"])
        header = self.personnel_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.personnel_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.personnel_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.personnel_table)

        btn_del = ui.AlertButton("Eliminar Seleccionado")
        btn_del.clicked.connect(self.delete_personnel)
        layout.addWidget(btn_del)

        self.load_personnel_table()
        return widget

    def load_personnel_table(self):
        personnel = self.db.get_all_personnel()
        self.personnel_table.setRowCount(0)
        for p_id, name in personnel:
            row = self.personnel_table.rowCount()
            self.personnel_table.insertRow(row)
            
            item_id = QTableWidgetItem(str(p_id))
            item_id.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.personnel_table.setItem(row, 0, item_id)
            
            item_name = QTableWidgetItem(name)
            item_name.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.personnel_table.setItem(row, 1, item_name)

    def add_personnel(self):
        name = self.personnel_input.text()
        if name and self.db.add_personnel(name):
            self.personnel_input.clear()
            self.load_personnel_table()
            self.refresh_purchase_selectors()
        else:
            QMessageBox.warning(self, "Error", "No se pudo añadir al personal.")

    def delete_personnel(self):
        row = self.personnel_table.currentRow()
        if row >= 0:
            p_id = int(self.personnel_table.item(row, 0).text())
            if self.db.delete_personnel(p_id):
                self.load_personnel_table()
                self.refresh_purchase_selectors()

    def open_pending_orders(self):
        dialog = PendingOrdersDialog(self.db, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.load_inventory_data()
            self.update_dashboard_data()


    def load_pos_customers(self):
        customers = self.db.get_all_customers()
        suggestions = ["Consumidor Final"]
        self.pos_customer_map = {"Consumidor Final": None}
        for c in customers:
            text = f"{c[1]} - {c[0]}"
            suggestions.append(text)
            self.pos_customer_map[text] = c[0]
        self.pos_customer_completer_model.setStringList(suggestions)

    def pos_add_customer(self):
        dialog = NewCustomerDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.load_pos_customers()
            customers = self.db.get_all_customers()
            if customers:
                last_c = customers[-1]
                self.pos_customer.setText(f"{last_c[1]} - {last_c[0]}")
            self.load_customers_table()

    def create_customers(self):
        from PyQt6.QtWidgets import QScrollArea
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border: none;")

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 30, 30, 30)

        title = ui.QLabel("Gestión de Clientes")
        title.setObjectName("Title")

        top_layout = QHBoxLayout()
        top_layout.addWidget(title)
        top_layout.addStretch()

        btn_add = ui.PrimaryButton("+ Nuevo Cliente")
        btn_add.clicked.connect(self.pos_add_customer)
        top_layout.addWidget(btn_add)
        
        layout.addLayout(top_layout)

        # Tablero Dividido
        splitter = QSplitter(Qt.Orientation.Horizontal)
        
        # Izquierda: Tabla
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        
        self.customers_table = QTableWidget(0, 6)
        self.customers_table.setHorizontalHeaderLabels(["ID", "Nombre", "Teléfono", "Visitas", "$ Gastado", "$ Promociones"])
        self.customers_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.customers_table.verticalHeader().setDefaultSectionSize(40)
        self.customers_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.customers_table.itemDoubleClicked.connect(self.show_customer_profile)
        left_layout.addWidget(self.customers_table)
        
        # Derecha: Analytics
        right_widget = ui.Card()
        right_layout = QVBoxLayout(right_widget)
        
        lbl_top_s = ui.QLabel("🏆 Top Clientes (Ingresos)")
        lbl_top_s.setStyleSheet("color: #10B981; font-weight: bold; font-size: 11pt;")
        self.top_spent_list = QListWidget()
        self.top_spent_list.setStyleSheet("background: transparent; font-size: 10pt; border: none;")
        
        lbl_top_f = ui.QLabel("🔥 Top Clientes Frecuentes")
        lbl_top_f.setStyleSheet("color: #F59E0B; font-weight: bold; font-size: 11pt;")
        self.top_freq_list = QListWidget()
        self.top_freq_list.setStyleSheet("background: transparent; font-size: 10pt; border: none;")

        lbl_top_p = ui.QLabel("🎁 Top Recompensados")
        lbl_top_p.setStyleSheet("color: #0EA5E9; font-weight: bold; font-size: 11pt;")
        self.top_promo_list = QListWidget()
        self.top_promo_list.setStyleSheet("background: transparent; font-size: 10pt; border: none;")

        right_layout.addWidget(lbl_top_s)
        right_layout.addWidget(self.top_spent_list)
        right_layout.addWidget(lbl_top_f)
        right_layout.addWidget(self.top_freq_list)
        right_layout.addWidget(lbl_top_p)
        right_layout.addWidget(self.top_promo_list)
        
        splitter.addWidget(left_widget)
        splitter.addWidget(right_widget)
        splitter.setSizes([700, 300])

        layout.addWidget(splitter)
        scroll.setWidget(page)
        return scroll

    def load_customers_table(self):
        customers = self.db.get_all_customers()
        self.customers_table.setRowCount(0)
        for c_id, name, phone, email, visits, spent, discounts in customers:
            row = self.customers_table.rowCount()
            self.customers_table.insertRow(row)
            
            items = [
                str(c_id),
                name,
                phone if phone else "N/A",
                str(visits),
                f"$ {spent:,.2f}",
                f"$ {discounts:,.2f}"
            ]
            
            for col, text in enumerate(items):
                it = QTableWidgetItem(text)
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                # Almacenar ID maestro en el Nombre
                if col == 1:
                    it.setData(Qt.ItemDataRole.UserRole, c_id)
                self.customers_table.setItem(row, col, it)
                
        # Load Analytics
        self.top_spent_list.clear()
        for idx, (name, total) in enumerate(self.db.get_top_customers_by_spent(5), 1):
            self.top_spent_list.addItem(f"{idx}. {name} - $ {total:,.2f}")
            
        self.top_freq_list.clear()
        for idx, (name, freq) in enumerate(self.db.get_top_customers_by_frequency(5), 1):
            self.top_freq_list.addItem(f"{idx}. {name} - {freq} visitas")
            
        self.top_promo_list.clear()
        for idx, (name, desc) in enumerate(self.db.get_top_customers_by_promotions(5), 1):
            self.top_promo_list.addItem(f"{idx}. {name} - $ {desc:,.2f}")

    def show_customer_profile(self, item):
        row = item.row()
        name_item = self.customers_table.item(row, 1)
        c_id = name_item.data(Qt.ItemDataRole.UserRole)
        name = name_item.text()
        
        # Simple popup visualizando historial
        history = self.db.get_customer_history(c_id)
        msg_text = f"Historial de: {name}\n\n"
        if not history:
            msg_text += "No hay compras registradas.\n"
        else:
            for d, t_num, t_amount, d_app, status in history:
                status_str = " [ANULADA]" if status == 'cancelada' else ""
                msg_text += f"{d} | {t_num}{status_str} | Total: ${t_amount:,.2f} | Descuento: ${d_app:,.2f}\n"
                
        from PyQt6.QtWidgets import QMessageBox
        box = QMessageBox(self)
        box.setWindowTitle("Perfil del Cliente")
        box.setText(msg_text)
        box.exec()

class NewCustomerDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_window = parent
        self.db = parent.db
        self.setWindowTitle("Nuevo Cliente")
        self.setFixedWidth(400)
        self.setStyleSheet(ui.STYLE_SHEET)
        
        layout = QVBoxLayout(self)
        form = QFormLayout()
        
        self.inp_name = ui.QLineEdit()
        self.inp_phone = ui.QLineEdit()
        self.inp_email = ui.QLineEdit()
        
        form.addRow("Nombre:", self.inp_name)
        form.addRow("Teléfono:", self.inp_phone)
        form.addRow("Email:", self.inp_email)
        
        layout.addLayout(form)
        
        btn_save = ui.PrimaryButton("Registrar Cliente")
        btn_save.clicked.connect(self.save_customer)
        layout.addWidget(btn_save)
        
    def save_customer(self):
        name = self.inp_name.text().strip()
        if not name:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "Error", "El nombre es requerido.")
            return
            
        phone = self.inp_phone.text()
        email = self.inp_email.text()
        
        if self.db.add_customer(name, phone, email):
            self.accept()
        else:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.critical(self, "Error", "Error al registrar cliente.")

class CajaMovementDialog(QDialog):
    def __init__(self, tipo, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Registrar {tipo.capitalize()}")
        self.setFixedWidth(300)
        self.setStyleSheet(ui.STYLE_SHEET)
        
        layout = QVBoxLayout(self)
        form = QFormLayout()
        
        self.monto = ui.QLineEdit()
        self.monto.setPlaceholderText("0.00")
        self.motivo = ui.QLineEdit()
        self.motivo.setPlaceholderText("Ej: Pago de flete")
        
        form.addRow("Monto:", self.monto)
        form.addRow("Motivo:", self.motivo)
        
        layout.addLayout(form)
        
        btn_save = ui.PrimaryButton("Guardar")
        btn_save.clicked.connect(self.validate_and_accept)
        layout.addWidget(btn_save)

    def validate_and_accept(self):
        try:
            val = float(self.monto.text().strip())
            if val <= 0:
                QMessageBox.warning(self, "Monto Inválido", "El monto debe ser un número mayor a $0.00.")
                self.monto.setFocus()
                return
        except ValueError:
            QMessageBox.warning(self, "Error", "Ingrese un monto numérico válido mayor a $0.00.")
            self.monto.setFocus()
            return
        self.accept()

    def get_data(self):
        try:
            return float(self.monto.text()), self.motivo.text()
        except ValueError:
            return 0.0, ""

class CorteCajaDialog(QDialog):
    def __init__(self, caja, totals, parent=None):
        super().__init__(parent)
        self.caja = caja
        self.totals = totals
        self.db = parent.db
        self.setWindowTitle("Corte de Caja")
        self.setFixedWidth(400)
        self.setStyleSheet(ui.STYLE_SHEET)
        
        layout = QVBoxLayout(self)
        
        # Resumen Automático
        c_id, m_inicial, _, _, _, _, _ = caja
        sales = totals['sales'] if totals and 'sales' in totals else {}
        movs = totals['movements'] if totals and 'movements' in totals else {}
        
        self.efectivo = float(sales.get('Cash', 0.0)) + float(sales.get('Efectivo', 0.0))
        self.tarjeta = float(sales.get('Card', 0.0)) + float(sales.get('Tarjeta', 0.0))
        self.transfer = float(sales.get('Transfer', 0.0)) + float(sales.get('Transferencia', 0.0))
        self.ingresos = float(movs.get('ingreso', 0.0))
        self.retiros = float(movs.get('retiro', 0.0))
        self.esperado = m_inicial + self.efectivo + self.ingresos - self.retiros
        
        res_card = ui.Card()
        res_layout = QVBoxLayout(res_card)
        res_layout.addWidget(ui.QLabel(f"Efectivo Inicial: $ {m_inicial:,.2f}"))
        res_layout.addWidget(ui.QLabel(f"Ventas Efectivo: + $ {self.efectivo:,.2f}"))
        if self.tarjeta > 0:
            res_layout.addWidget(ui.QLabel(f"Ventas Tarjeta: $ {self.tarjeta:,.2f} (Bancos)"))
        if self.transfer > 0:
            res_layout.addWidget(ui.QLabel(f"Ventas Transferencia: $ {self.transfer:,.2f} (Bancos)"))
        res_layout.addWidget(ui.QLabel(f"Ingresos Extra: + $ {self.ingresos:,.2f}"))
        res_layout.addWidget(ui.QLabel(f"Retiros: - $ {self.retiros:,.2f}"))
        
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        res_layout.addWidget(line)
        
        lbl_esp = ui.QLabel(f"TOTAL ESPERADO: $ {self.esperado:,.2f}")
        lbl_esp.setStyleSheet("font-weight: bold; font-size: 14pt; color: #0EA5E9;")
        res_layout.addWidget(lbl_esp)
        
        layout.addWidget(res_card)
        
        # Conteo Real
        cnt_lbl = ui.QLabel("Efectivo Contado (Real):")
        cnt_lbl.setObjectName("Secondary")
        self.contado = ui.QLineEdit()
        self.contado.setStyleSheet("font-size: 18pt; padding: 10px;")
        self.contado.setPlaceholderText("Ingrese monto...")
        
        self.lbl_dif = ui.QLabel("Diferencia: $ 0.00")
        self.lbl_dif.setStyleSheet("font-size: 12pt; font-weight: bold;")
        
        self.contado.textChanged.connect(self.update_diff)
        
        layout.addWidget(cnt_lbl)
        layout.addWidget(self.contado)
        layout.addWidget(self.lbl_dif)
        
        btn_close = ui.PrimaryButton("CERRAR CAJA Y GUARDAR")
        btn_close.setStyleSheet("background-color: #10B981; min-height: 50px;")
        btn_close.clicked.connect(self.save_close)
        layout.addWidget(btn_close)

    def update_diff(self):
        try:
            real = float(self.contado.text()) if self.contado.text() else 0.0
            dif = round(real - self.esperado, 2)
            self.lbl_dif.setText(f"Diferencia: $ {dif:,.2f}")
            if abs(dif) < 0.01:
                self.lbl_dif.setStyleSheet("font-size: 12pt; color: #10B981; font-weight: bold;")
            elif dif > 0:
                self.lbl_dif.setStyleSheet("font-size: 12pt; color: #F59E0B; font-weight: bold;")
            else:
                self.lbl_dif.setStyleSheet("font-size: 12pt; color: #EF4444; font-weight: bold;")
        except ValueError:
            self.lbl_dif.setText("Diferencia: Error")

    def save_close(self):
        try:
            real = float(self.contado.text())
            dif = round(real - self.esperado, 2)
            
            resumen = {
                'monto_inicial': self.caja[1],
                'ventas_efectivo': self.efectivo,
                'ventas_tarjeta': self.tarjeta,
                'ventas_transferencia': self.transfer,
                'ingresos': self.ingresos,
                'retiros': self.retiros,
                'total_esperado': self.esperado,
                'total_real': real
            }
            
            if self.db.close_caja(self.caja[0], dif, json.dumps(resumen)):
                QMessageBox.information(self, "Cierre Exitoso", f"Caja cerrada. Diferencia: $ {dif:,.2f}")
                self.accept()
        except ValueError:
            QMessageBox.warning(self, "Error", "Ingrese un monto contado válido.")

class PaymentDialog(QDialog):
    def __init__(self, total, parent=None):
        super().__init__(parent)
        self.total = total
        self.setWindowTitle("Procesar Pago")
        self.setFixedWidth(400)
        self.setStyleSheet(ui.STYLE_SHEET)
        
        layout = QVBoxLayout(self)
        
        lbl_total = ui.QLabel(f"TOTAL A COBRAR: $ {total:,.3f}")
        lbl_total.setStyleSheet("font-size: 20pt; font-weight: bold; color: #0EA5E9; margin-bottom: 20px;")
        lbl_total.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(lbl_total)
        
        self.method = QComboBox()
        self.method.addItems(["Efectivo", "Tarjeta", "Transferencia"])
        self.method.setMinimumHeight(45)
        self.method.currentTextChanged.connect(self.on_method_changed)
        layout.addWidget(ui.QLabel("Método de Pago:"))
        layout.addWidget(self.method)
        
        self.received = ui.QLineEdit()
        self.received.setPlaceholderText("Monto recibido (en efectivo)...")
        self.received.setMinimumHeight(45)
        self.received.setStyleSheet("font-size: 14pt;")
        layout.addWidget(ui.QLabel("Recibido:"))
        layout.addWidget(self.received)
        
        self.lbl_change = ui.QLabel("Cambio: $ 0.000")
        self.lbl_change.setStyleSheet("font-size: 16pt; font-weight: bold; color: #10B981;")
        layout.addWidget(self.lbl_change)
        
        self.received.textChanged.connect(self.update_change)
        
        btn_confirm = ui.PrimaryButton("CONFIRMAR VENTA")
        btn_confirm.setMinimumHeight(60)
        btn_confirm.clicked.connect(self.confirm_payment)
        layout.addWidget(btn_confirm)

    def on_method_changed(self, text):
        if text in ["Tarjeta", "Transferencia"]:
            self.received.setText(f"{self.total:.3f}")
            self.received.setEnabled(False)
            self.lbl_change.setText("Cambio: $ 0.000")
        else:
            self.received.setEnabled(True)
            self.received.clear()
            self.update_change()

    def update_change(self):
        try:
            rec = float(self.received.text()) if self.received.text() else 0.0
            change = rec - self.total
            self.lbl_change.setText(f"Cambio: $ {max(0, change):,.3f}")
        except ValueError:
            self.lbl_change.setText("Cambio: Error")

    def confirm_payment(self):
        method = self.method.currentText()
        if method == "Efectivo":
            rec_text = self.received.text().strip()
            if not rec_text:
                QMessageBox.warning(self, "Monto Requerido", "Por favor ingrese el monto recibido en efectivo.")
                self.received.setFocus()
                return
            try:
                rec = float(rec_text)
                if rec < (self.total - 0.0009):
                    diff = self.total - rec
                    QMessageBox.warning(self, "Monto Insuficiente", f"El monto recibido (${rec:,.3f}) es menor al total a cobrar (${self.total:,.3f}).\nFaltan: ${diff:,.3f}")
                    self.received.selectAll()
                    self.received.setFocus()
                    return
            except ValueError:
                QMessageBox.warning(self, "Error de Formato", "Ingrese un monto numérico válido en el campo Recibido.")
                self.received.selectAll()
                self.received.setFocus()
                return
        self.accept()

    def get_data(self):
        method = self.method.currentText()
        if method == "Efectivo": val = "Cash"
        elif method == "Tarjeta": val = "Card"
        else: val = "Transfer"
        
        try: rec = float(self.received.text()) if self.received.text() else self.total
        except ValueError: rec = self.total
        
        change = max(0.0, rec - self.total)
        return val, rec, change

class CustomPrintPreviewDialog(QDialog):
    def __init__(self, name, sku, price, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Vista Previa de Impresión")
        self.setFixedSize(450, 500)
        self.setStyleSheet(ui.STYLE_SHEET)
        
        self.name = name
        self.sku = sku
        self.price = price
        
        layout = QVBoxLayout(self)
        
        lbl_title = ui.QLabel("Vista Previa de Etiqueta")
        lbl_title.setObjectName("Title")
        layout.addWidget(lbl_title)
        
        from printing.thermal_printer import ThermalLabelPrinter
        try:
            self.printer = ThermalLabelPrinter()
            img = self.printer.renderer.render_product_label(self.name, self.sku, self.price)
            
            import io
            from PyQt6.QtGui import QPixmap, QImage
            from PyQt6.QtCore import Qt
            
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            buf.seek(0)
            qimg = QImage.fromData(buf.getvalue())
            pixmap = QPixmap.fromImage(qimg)
            
            lbl_preview = ui.QLabel()
            lbl_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_preview.setPixmap(pixmap)
            # Fondo blanco para simular la etiqueta
            lbl_preview.setStyleSheet("background-color: white; border: 1px solid #334155; padding: 20px;")
            
            layout.addWidget(lbl_preview)
            
        except Exception as e:
            layout.addWidget(ui.QLabel(f"Error al generar vista previa: {e}"))
            
        layout.addStretch()
        
        btn_layout = QHBoxLayout()
        btn_print = ui.PrimaryButton("Imprimir")
        btn_print.clicked.connect(self.do_print)
        btn_cancel = ui.AlertButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        
        btn_layout.addStretch()
        btn_layout.addWidget(btn_cancel)
        btn_layout.addWidget(btn_print)
        
        layout.addLayout(btn_layout)
        
    def do_print(self):
        try:
            self.printer.print_product_label(self.name, self.sku, self.price)
            QMessageBox.information(self, "Éxito", "Etiqueta impresa correctamente.")
            self.accept()
        except Exception as e:
            import traceback
            error_details = traceback.format_exc()
            QMessageBox.critical(self, "Error de Impresión", f"Fallo detectado al intentar imprimir.\n\nError: {e}\n\nDetalles:\n{error_details}")


class NewProductDialog(QDialog):
    def __init__(self, parent=None, pre_sku="", pre_cost="", pre_price="", combo_equitativo=False):
        super().__init__(parent)
        self.combo_equitativo = combo_equitativo
        self.setWindowTitle("Añadir Nuevo Producto")
        self.setFixedWidth(400)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.db = parent.db
        self.pre_sku = pre_sku
        self.pre_cost = str(pre_cost) if pre_cost else ""
        self.pre_price = str(pre_price) if pre_price else ""
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        form = QFormLayout()
        
        # 1. Creación de Widgets
        self.sku = ui.QLineEdit()
        self.name = ui.QLineEdit()
        self.marca = ui.QLineEdit()
        self.modelo = ui.QLineEdit()
        self.voltaje = ui.QLineEdit()
        self.category = QComboBox()
        self.min_stock = ui.QLineEdit()
        self.img_path_label = ui.QLabel("Sin imagen")
        self.img_path_label.setObjectName("Secondary")
        self.btn_img = ui.PrimaryButton("Subir Imagen")

        # 2. Configuración y Conexiones
        self.load_categories()
        
        # Setup autocomplete for Marca
        brand_list = [b[1] for b in self.db.get_all_brand_prefixes()]
        self.marca_completer = QCompleter(brand_list, self)
        self.marca_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.marca.setCompleter(self.marca_completer)
        
        self.sku.returnPressed.connect(lambda: self.name.setFocus())
        self.btn_img.clicked.connect(self.select_image)

        # 3. Valores Iniciales
        self.min_stock.setText("5")
        
        if self.pre_sku: self.sku.setText(self.pre_sku)
        
        self.selected_image_path = None
        
        # Foco inteligente
        if self.pre_sku:
            self.name.setFocus()
        else:
            self.sku.setFocus()
        
        self.btn_gen_sku = ui.TableActionButton("Generar")
        self.btn_gen_sku.clicked.connect(self.generate_sku)
        self.btn_print_sku = ui.TableActionButton("Imprimir")
        self.btn_print_sku.clicked.connect(self.print_barcode)
        
        sku_layout = QHBoxLayout()
        sku_layout.addWidget(self.sku)
        sku_layout.addWidget(self.btn_gen_sku)
        sku_layout.addWidget(self.btn_print_sku)
        
        self.chk_is_taxable = QCheckBox("Gravable con Sales Tax (Taxable: Yes)")
        self.chk_is_taxable.setChecked(True)

        form.addRow("Marca:", self.marca)
        form.addRow("Nombre:", self.name)
        form.addRow("SKU:", sku_layout)
        form.addRow("Modelo:", self.modelo)
        form.addRow("Voltaje:", self.voltaje)
        form.addRow("Categoría:", self.category)
        form.addRow("Stock Mínimo:", self.min_stock)
        form.addRow("Sales Tax:", self.chk_is_taxable)
        form.addRow("Imagen:", self.btn_img)
        form.addRow("", self.img_path_label)
        
        layout.addLayout(form)        
        btn_save = ui.PrimaryButton("Guardar Producto")
        btn_save.clicked.connect(self.save)
        layout.addWidget(btn_save)

    def generate_sku(self):
        marca = self.marca.text().strip()
        if not marca:
            QMessageBox.warning(self, "Error", "Debe capturar la marca del producto antes de generar el SKU.")
            return False
            
        prefix = self.db.get_prefix_for_brand(marca)
        if not prefix:
            QMessageBox.warning(self, "Error", f"La marca '{marca}' no tiene un prefijo configurado. Por favor, registre la marca en el menú de Configuración -> SKU / Marcas.")
            return False
            
        new_sku = self.db.get_next_sku_sequence(prefix)
        self.sku.setText(new_sku)
        return True

    def print_barcode(self):
        sku_text = self.sku.text().strip()
        name_text = self.name.text().strip()
        if not name_text:
            name_text = "Producto Nuevo"
            
        if not sku_text:
            QMessageBox.warning(self, "Error", "Debe ingresar o generar un SKU primero.")
            return
            
        price_val = 0.0
            
        dialog = CustomPrintPreviewDialog(name_text, sku_text, price_val, self)
        dialog.exec()



    def select_image(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "Seleccionar Imagen", "", "Imágenes (*.png *.jpg *.jpeg *.bmp)")
        if file_path:
            self.selected_image_path = file_path
            self.img_path_label.setText(os.path.basename(file_path))

    def save(self):
        if not self.sku.text().strip():
            if not self.generate_sku():
                return
                
        try:
            sku = self.sku.text().strip()
            name = self.name.text()
            marca = self.marca.text()
            modelo = self.modelo.text()
            voltaje = self.voltaje.text()
            category = self.category.currentText()
            cost = 0.0
            price = 0.0
            tax_pct = 0.0
            min_st = int(self.min_stock.text())
            stock = 0
            
            # Procesar imagen si existe
            final_img_path = None
            if self.selected_image_path:
                try:
                    logic = BusinessLogic()
                    final_img_path = logic.resize_product_image(self.selected_image_path, sku_prefix=sku)
                except Exception as img_err:
                    QMessageBox.warning(self, "Error de Imagen", f"No se pudo procesar la imagen: {img_err}")

            if self.db.add_product(sku, name, category, cost, price, min_st, stock, 
                                 image_path=final_img_path, tax_percentage=tax_pct,
                                 marca=marca, modelo=modelo, voltaje=voltaje,
                                 is_taxable=1 if self.chk_is_taxable.isChecked() else 0):
                QMessageBox.information(self, "Éxito", "Producto guardado correctamente.")
                self.accept()
            else:
                QMessageBox.warning(self, "Error", "No se pudo guardar el producto (SKU duplicado?).")
        except ValueError:
            QMessageBox.critical(self, "Error", "Por favor ingrese valores numéricos válidos en stock.")

    def load_categories(self):
        categories = self.db.get_all_categories()
        self.category.clear()
        for _, name in categories:
            self.category.addItem(name)

class EditProductDialog(QDialog):
    def __init__(self, product_id, parent=None):
        super().__init__(parent)
        self.product_id = product_id
        self.parent = parent
        self.db = parent.db
        self.image_path = None
        self.purchase_cost = 0.0
        self.setWindowTitle("Editar Producto")
        self.setFixedWidth(460)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.init_ui()
        self.load_product_data()

    def init_ui(self):
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.sku = ui.QLineEdit()
        self.name = ui.QLineEdit()
        self.marca = ui.QLineEdit()
        self.modelo = ui.QLineEdit()
        self.voltaje = ui.QLineEdit()
        self.category = QComboBox()
        self.min_stock = ui.QLineEdit()
        self.btn_img = ui.PrimaryButton("Cambiar Imagen")

        # Costo de Compra (Solo lectura - capturado al momento de la compra)
        self.cost_display = ui.QLineEdit()
        self.cost_display.setReadOnly(True)
        self.cost_display.setStyleSheet("padding: 6px; border-radius: 4px; font-weight: bold;")
        self.cost_display.setToolTip("Costo unitario capturado al momento de la compra (No editable desde inventario)")

        # Precio de Venta (Editable)
        self.selling_price = QDoubleSpinBox()
        self.selling_price.setDecimals(2)
        self.selling_price.setRange(0, 999999)
        self.selling_price.setPrefix("$ ")
        self.selling_price.setStyleSheet("border: 1px solid #0EA5E9; padding: 6px; border-radius: 4px; font-weight: bold;")
        self.selling_price.valueChanged.connect(self.update_profit_display)

        # Ganancia calculada automáticamente
        self.lbl_profit = QtQLabel("$ 0.00")
        self.lbl_profit.setStyleSheet("font-weight: bold; font-size: 11pt; color: #10B981;")

        # 2. Configuración y Conexiones
        self.load_categories()
        
        # Setup autocomplete for Marca
        brand_list = [b[1] for b in self.db.get_all_brand_prefixes()]
        self.marca_completer = QCompleter(brand_list, self)
        self.marca_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.marca.setCompleter(self.marca_completer)
        
        self.sku.returnPressed.connect(lambda: self.name.setFocus())
        self.btn_img.clicked.connect(self.select_image)
        self.btn_img.setObjectName("Secondary")
        
        self.btn_gen_sku = ui.TableActionButton("Generar")
        self.btn_gen_sku.clicked.connect(self.generate_sku)
        self.btn_print_sku = ui.TableActionButton("Imprimir")
        self.btn_print_sku.clicked.connect(self.print_barcode)
        
        sku_layout = QHBoxLayout()
        sku_layout.addWidget(self.sku)
        sku_layout.addWidget(self.btn_gen_sku)
        sku_layout.addWidget(self.btn_print_sku)
        
        self.chk_is_taxable = QCheckBox("Gravable con Sales Tax (Taxable: Yes)")
        self.chk_is_taxable.setChecked(True)

        form.addRow("Marca:", self.marca)
        form.addRow("Nombre:", self.name)
        form.addRow("SKU:", sku_layout)
        form.addRow("Modelo:", self.modelo)
        form.addRow("Voltaje:", self.voltaje)
        form.addRow("Categoría:", self.category)
        form.addRow("Stock Mín.:", self.min_stock)
        form.addRow("Costo Compra:", self.cost_display)
        form.addRow("Precio Venta ($):", self.selling_price)
        form.addRow("Ganancia:", self.lbl_profit)
        form.addRow("Sales Tax:", self.chk_is_taxable)
        form.addRow("Imagen:", self.btn_img)

        layout.addLayout(form)

        buttons_layout = QHBoxLayout()
        btn_delete = ui.PrimaryButton("Borrar Producto")
        btn_delete.setStyleSheet("background-color: #EF4444; color: white;")
        btn_delete.clicked.connect(self.delete_product)
        
        btn_save = ui.PrimaryButton("Guardar Cambios")
        btn_save.clicked.connect(self.save)
        
        buttons_layout.addWidget(btn_delete)
        buttons_layout.addWidget(btn_save)
        layout.addLayout(buttons_layout)

    def update_profit_display(self):
        sp = self.selling_price.value()
        cost = getattr(self, 'purchase_cost', 0.0)
        profit = sp - cost
        margin_pct = (profit / cost * 100.0) if cost > 0 else (100.0 if sp > 0 else 0.0)
        
        sign = "+" if profit > 0 else ""
        text = f"{sign}$ {profit:,.2f} ({sign}{margin_pct:.1f}%)"
        self.lbl_profit.setText(text)
        
        if profit > 0:
            self.lbl_profit.setStyleSheet("color: #10B981; font-weight: bold; font-size: 11pt;")
        elif profit == 0:
            self.lbl_profit.setStyleSheet("color: #94A3B8; font-weight: bold; font-size: 11pt;")
        else:
            self.lbl_profit.setStyleSheet("color: #EF4444; font-weight: bold; font-size: 11pt;")

    def delete_product(self):
        if self.parent and hasattr(self.parent, "require_admin_authorization"):
            if not self.parent.require_admin_authorization("eliminar este producto del catálogo"):
                return
        reply = QMessageBox.question(
            self, 'Confirmar Eliminación',
            '¿Estás seguro de que deseas eliminar este producto y toda su información relacionada (compras, historial)? Esta acción no se puede deshacer.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            if self.db.delete_product_completely(self.product_id):
                QMessageBox.information(self, "Éxito", "Producto eliminado correctamente.")
                self.accept()
                if hasattr(self.parent, 'load_inventory_data'):
                    self.parent.load_inventory_data()
            else:
                QMessageBox.warning(
                    self,
                    "Protección de Historial de Ventas",
                    "No se puede eliminar físicamente este producto porque ya tiene ventas registradas en tickets históricos.\n\n"
                    "Conservar el producto garantiza que los tickets pasados y los reportes de ganancias mantengan su integridad contable."
                )

    def generate_sku(self):
        marca = self.marca.text().strip()
        if not marca:
            QMessageBox.warning(self, "Error", "Debe capturar la marca del producto antes de generar el SKU.")
            return False
            
        prefix = self.db.get_prefix_for_brand(marca)
        if not prefix:
            QMessageBox.warning(self, "Error", f"La marca '{marca}' no tiene un prefijo configurado. Por favor, registre la marca en el menú de Configuración -> SKU / Marcas.")
            return False
            
        new_sku = self.db.get_next_sku_sequence(prefix)
        self.sku.setText(new_sku)
        return True

    def print_barcode(self):
        sku_text = self.sku.text().strip()
        name_text = self.name.text().strip()
        if not name_text:
            name_text = "Producto Editado"
            
        if not sku_text:
            QMessageBox.warning(self, "Error", "Debe ingresar o generar un SKU primero.")
            return
            
        price_val = self.selling_price.value() if hasattr(self, 'selling_price') else 0.0
        dialog = CustomPrintPreviewDialog(name_text, sku_text, price_val, self)
        dialog.exec()

    def load_categories(self):
        categories = self.db.get_all_categories()
        self.category.clear()
        for _, name in categories:
            self.category.addItem(name)

    def select_image(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "Seleccionar Imagen", "", "Imágenes (*.png *.jpg *.jpeg)")
        if file_path:
            self.image_path = file_path

    def load_product_data(self):
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = """
                    SELECT p.sku, p.name, p.category, p.cost_price, p.selling_price, 
                           p.min_stock, p.current_stock, p.image_path, p.tax_percentage, 
                           p.marca, p.modelo, p.voltaje,
                           IFNULL((
                               SELECT MAX(c) FROM (
                                   SELECT (total_cost * 1.0 / quantity) as c FROM purchases WHERE product_id = p.id AND quantity > 0
                                   UNION 
                                   SELECT actual_unit_cost as c FROM purchase_order_details WHERE product_id = p.id
                                   UNION
                                   SELECT actual_unit_cost as c FROM inventory_batches WHERE product_id = p.id
                                   UNION
                                   SELECT p.cost_price * (1 + IFNULL(p.tax_percentage, 0) / 100.0) as c WHERE p.cost_price > 0
                               )
                           ), p.cost_price * (1 + IFNULL(p.tax_percentage, 0) / 100.0)) as purchase_cost
                    FROM products p WHERE p.id = ?
                """
                cursor.execute(query, (self.product_id,))
                data = cursor.fetchone()
                if data:
                    self.sku.setText(data[0])
                    self.name.setText(data[1])
                    self.category.setCurrentText(data[2])
                    self.min_stock.setText(str(data[5]))
                    self.image_path = data[7]
                    self.marca.setText(str(data[9]) if data[9] else "")
                    self.modelo.setText(str(data[10]) if data[10] else "")
                    self.voltaje.setText(str(data[11]) if data[11] else "")

                    # Costo capturado al momento de la compra (no modificable)
                    self.purchase_cost = float(data[12]) if data[12] is not None else 0.0
                    self.cost_display.setText(f"$ {self.purchase_cost:,.2f}  (🔒 Compra)")

                    # Precio de venta (editable)
                    current_price = float(data[4]) if data[4] is not None else 0.0
                    self.selling_price.setValue(current_price)

                    self.chk_is_taxable.setChecked(self.db.get_product_taxable_status(self.product_id))

                    # Calcular ganancia inicial
                    self.update_profit_display()
        except sqlite3.Error as e:
            print(f"Error al cargar producto: {e}")

    def save(self):
        if not self.sku.text().strip():
            if not self.generate_sku():
                return
                
        try:
            sku = self.sku.text().strip()
            name = self.name.text()
            marca = self.marca.text()
            modelo = self.modelo.text()
            voltaje = self.voltaje.text()
            category = self.category.currentText()
            min_st = int(self.min_stock.text())
            new_price = self.selling_price.value()

            # Para mantener los costos intactos en BD, obtenemos los valores actuales
            current_cost = 0.0
            current_tax = 0.0
            current_stock = 0
            try:
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT cost_price, tax_percentage, current_stock FROM products WHERE id = ?", (self.product_id,))
                    row = cursor.fetchone()
                    if row:
                        current_cost, current_tax, current_stock = row
            except Exception:
                pass

            if self.db.update_product(
                self.product_id, sku, name, category, current_cost, new_price,
                min_st, current_stock, self.image_path, tax_percentage=current_tax,
                marca=marca, modelo=modelo, voltaje=voltaje,
                is_taxable=1 if self.chk_is_taxable.isChecked() else 0
            ):
                QMessageBox.information(self, "Éxito", "Producto actualizado correctamente.")
                self.accept()
            else:
                QMessageBox.warning(self, "Error", "No se pudo actualizar el producto.")
        except ValueError:
            QMessageBox.critical(self, "Error", "Por favor ingrese valores numéricos válidos en stock.")





class InvestmentDetailDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.db = parent.db
        self.setWindowTitle("Desglose de Inversión en Inventario")
        self.resize(860, 520)
        self.setStyleSheet(ui.STYLE_SHEET)
        
        layout = QVBoxLayout(self)
        title = ui.QLabel("Inversión Detallada por Producto (Sincronizada con Lotes FIFO y Compras)")
        title.setObjectName("Secondary")
        layout.addWidget(title)
        
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels([
            "SKU", "Producto", "Existencia Actual", "Costo Unit. Real", "Origen / Estado Costo", "Total Inversión"
        ])
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(35)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 110)
        self.table.setColumnWidth(2, 115)
        self.table.setColumnWidth(3, 125)
        self.table.setColumnWidth(4, 175)
        self.table.setColumnWidth(5, 130)
        layout.addWidget(self.table)
        
        self.lbl_missing_warning = QLabel("")
        self.lbl_missing_warning.setStyleSheet("color: #F59E0B; font-weight: bold; font-size: 9.5pt;")
        self.lbl_missing_warning.hide()
        layout.addWidget(self.lbl_missing_warning)

        self.lbl_sum = ui.QLabel("Inversión Total en Inventario: $ 0.00")
        self.lbl_sum.setStyleSheet("font-weight: bold; font-size: 13pt; color: #0EA5E9; margin-top: 8px;")
        layout.addWidget(self.lbl_sum)
        
        self.load_data()

    def load_data(self):
        report = self.db.get_inventory_investment_report()
        self.table.setRowCount(0)
        total_inv = 0.0
        missing_cost_count = 0

        for item in report:
            sku = item['sku']
            name = item['name']
            stock = item['current_stock']
            has_cost = item['has_cost']
            unit_cost = item['effective_unit_cost']
            row_total = item['total_investment']
            source = item['cost_source']

            if has_cost and row_total is not None and stock > 0:
                total_inv += row_total
            elif not has_cost:
                missing_cost_count += 1
            
            row_idx = self.table.rowCount()
            self.table.insertRow(row_idx)
            
            item_sku = QTableWidgetItem(str(sku))
            item_sku.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row_idx, 0, item_sku)
            
            item_name = QTableWidgetItem(str(name))
            item_name.setToolTip(str(name))
            item_name.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row_idx, 1, item_name)
            
            item_stock = QTableWidgetItem(str(stock))
            item_stock.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row_idx, 2, item_stock)
            
            if has_cost and unit_cost is not None:
                item_cost = QTableWidgetItem(f"$ {unit_cost:,.2f}")
                item_cost.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            else:
                item_cost = QTableWidgetItem("⚠️ Sin costo registrado")
                item_cost.setForeground(QBrush(QColor("#F59E0B")))
                item_cost.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row_idx, 3, item_cost)

            item_source = QTableWidgetItem(str(source))
            item_source.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if not has_cost:
                item_source.setForeground(QBrush(QColor("#F59E0B")))
            self.table.setItem(row_idx, 4, item_source)
            
            if has_cost and row_total is not None:
                item_total = QTableWidgetItem(f"$ {row_total:,.2f}")
                item_total.setForeground(QBrush(QColor("#10B981")))
                item_total.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            else:
                item_total = QTableWidgetItem("Sin costo")
                item_total.setForeground(QBrush(QColor("#F59E0B")))
                item_total.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row_idx, 5, item_total)
            
        if missing_cost_count > 0:
            self.lbl_missing_warning.setText(
                f"⚠️ Atención: {missing_cost_count} producto(s) no tienen costo de compra registrado y se identifican explícitamente sin inventar valores."
            )
            self.lbl_missing_warning.show()
        else:
            self.lbl_missing_warning.hide()

        self.lbl_sum.setText(f"Inversión Total en Inventario: $ {total_inv:,.2f}")

class SalesDetailDialog(QDialog):
    def __init__(self, parent=None, initial_days=7):
        super().__init__(parent)
        self.db = parent.db
        self.initial_days = initial_days
        self.setWindowTitle("Detalle de Ventas")
        self.resize(800, 520)
        self.setStyleSheet(ui.STYLE_SHEET)
        
        layout = QVBoxLayout(self)
        title = ui.QLabel("Historial de Ventas")
        title.setObjectName("Secondary")
        layout.addWidget(title)
        
        filters = QHBoxLayout()
        self.period = QComboBox()
        self.period.addItems(["Últimos 7 días", "Últimos 30 días", "Este Año", "Todo el tiempo"])
        if initial_days == 30:
            self.period.setCurrentIndex(1)
        elif initial_days == 365:
            self.period.setCurrentIndex(2)
        elif initial_days > 365:
            self.period.setCurrentIndex(3)
        else:
            self.period.setCurrentIndex(0)
            
        self.period.currentIndexChanged.connect(self.load_data)
        filters.addWidget(ui.QLabel("Período:"))
        filters.addWidget(self.period)
        filters.addStretch()
        layout.addLayout(filters)
        
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Ticket", "Fecha", "Subtotal Neto", "Sales Tax", "Total Cobrado", "Método"])
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(35)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 120)
        self.table.setColumnWidth(2, 110)
        self.table.setColumnWidth(3, 95)
        self.table.setColumnWidth(4, 110)
        self.table.setColumnWidth(5, 110)
        layout.addWidget(self.table)
        
        self.lbl_total_sales = ui.QLabel("Total Ventas Netas: $ 0.00")
        self.lbl_total_sales.setStyleSheet("font-weight: bold; font-size: 13pt; color: #10B981; margin-top: 8px;")
        layout.addWidget(self.lbl_total_sales)
        
        self.load_data()

    def load_data(self):
        idx = self.period.currentIndex()
        if idx == 0: days = 7
        elif idx == 1: days = 30
        elif idx == 2: days = 365
        else: days = None
        
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                if days is not None:
                    cursor.execute("""
                        SELECT ticket_number, date, total_amount, payment_method, status, IFNULL(tax_amount, 0.0)
                        FROM sales 
                        WHERE date >= date('now', ?)
                          AND (status IS NULL OR status != 'cancelada')
                        ORDER BY date DESC
                    """, (f'-{days} days',))
                else:
                    cursor.execute("""
                        SELECT ticket_number, date, total_amount, payment_method, status, IFNULL(tax_amount, 0.0)
                        FROM sales 
                        WHERE (status IS NULL OR status != 'cancelada')
                        ORDER BY date DESC
                    """)
                sales = cursor.fetchall()
                
                self.table.setRowCount(0)
                total_net_sum = 0.0
                total_tax_sum = 0.0
                total_gross_sum = 0.0
                for s in sales:
                    row = self.table.rowCount()
                    self.table.insertRow(row)
                    
                    t_num, date_val, amount, method, status, tax_val = s
                    amt_num = float(amount or 0.0)
                    tax_num = float(tax_val or 0.0)
                    net_num = max(0.0, amt_num - tax_num)
                    total_net_sum += net_num
                    total_tax_sum += tax_num
                    total_gross_sum += amt_num
                    
                    item_num = QTableWidgetItem(str(t_num))
                    item_num.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.table.setItem(row, 0, item_num)
                    
                    item_date = QTableWidgetItem(str(date_val))
                    item_date.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.table.setItem(row, 1, item_date)
                    
                    item_net = QTableWidgetItem(f"$ {net_num:,.2f}")
                    item_net.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    self.table.setItem(row, 2, item_net)

                    item_tax = QTableWidgetItem(f"$ {tax_num:,.2f}")
                    item_tax.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    self.table.setItem(row, 3, item_tax)

                    item_amt = QTableWidgetItem(f"$ {amt_num:,.2f}")
                    item_amt.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    self.table.setItem(row, 4, item_amt)
                    
                    item_meth = QTableWidgetItem(str(method))
                    item_meth.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.table.setItem(row, 5, item_meth)
                    
                self.lbl_total_sales.setText(
                    f"Ventas Netas Periodo (Dashboard): $ {total_net_sum:,.2f}   |   "
                    f"Sales Tax: $ {total_tax_sum:,.2f}   |   Total Cobrado: $ {total_gross_sum:,.2f}"
                )
        except Exception as e:
            print(f"Error al cargar detalle de ventas: {e}")

class DebtDetailDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.db = parent.db
        self.setWindowTitle("Desglose de Deudas y Cuentas por Pagar")
        self.resize(880, 540)
        self.setStyleSheet(ui.STYLE_SHEET)
        
        layout = QVBoxLayout(self)
        top_row = QHBoxLayout()
        title = ui.QLabel("Cuentas por Pagar / Compras a Crédito")
        title.setObjectName("Secondary")
        top_row.addWidget(title)
        top_row.addStretch()
        top_row.addWidget(QLabel("Mostrar:"))
        self.filter_combo = QComboBox()
        self.filter_combo.addItems(["Pendientes (Por Pagar)", "Pagadas (Historial)", "Todas"])
        self.filter_combo.currentTextChanged.connect(self.load_data)
        top_row.addWidget(self.filter_combo)
        layout.addLayout(top_row)
        
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["Fecha", "Concepto / Detalle", "Monto", "Tarjeta / Método", "Límite Pago", "Estado", "Acción"])
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 100)
        self.table.setColumnWidth(2, 95)
        self.table.setColumnWidth(3, 130)
        self.table.setColumnWidth(4, 95)
        self.table.setColumnWidth(5, 105)
        self.table.setColumnWidth(6, 95)
        layout.addWidget(self.table)
        
        self.lbl_total_debt = ui.QLabel("Deuda Pendiente Total: $ 0.00")
        self.lbl_total_debt.setStyleSheet("font-weight: bold; font-size: 13pt; color: #EF4444; margin-top: 8px;")
        layout.addWidget(self.lbl_total_debt)
        
        self.load_data()

    def load_data(self):
        debts = self.db.get_detailed_debts()
        filter_mode = self.filter_combo.currentText() if hasattr(self, 'filter_combo') else "Pendientes (Por Pagar)"
        self.table.setRowCount(0)
        pending_total = 0.0
        
        for u_id, date, concept, amount, card_name, is_paid, due_date, source_type, raw_id in debts:
            amt_val = amount if amount else 0.0
            if not is_paid:
                pending_total += amt_val

            if filter_mode == "Pendientes (Por Pagar)" and is_paid:
                continue
            if filter_mode == "Pagadas (Historial)" and not is_paid:
                continue

            row = self.table.rowCount()
            self.table.insertRow(row)
            
            clean_date = str(date).split(" ")[0] if date else ""
            clean_due = str(due_date).split(" ")[0] if due_date else "N/A"
            
            item_date = QTableWidgetItem(clean_date)
            item_date.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 0, item_date)
            
            item_concept = QTableWidgetItem(str(concept))
            item_concept.setToolTip(str(concept))
            item_concept.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 1, item_concept)
            
            item_amt = QTableWidgetItem(f"$ {amt_val:,.2f}")
            item_amt.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 2, item_amt)
            
            item_card = QTableWidgetItem(str(card_name if card_name else "N/A"))
            item_card.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 3, item_card)
            
            item_due = QTableWidgetItem(clean_due)
            item_due.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 4, item_due)
            
            status_text = "Pagado" if is_paid else "Pendiente"
            status_item = QTableWidgetItem(status_text)
            status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            
            if not is_paid:
                status_item.setForeground(QBrush(QColor("#EF4444"))) 
                btn_action = ui.TableActionButton("Pagar")
                btn_action.setStyleSheet("background-color: #10B981; color: white; padding: 4px 8px; border-radius: 3px;")
                btn_action.clicked.connect(lambda checked, st=source_type, rid=raw_id, amt=amt_val: self.pay_debt(st, rid, amt))
            else:
                status_item.setForeground(QBrush(QColor("#10B981"))) 
                btn_action = ui.TableActionButton("Revertir")
                btn_action.setStyleSheet("background-color: #EF4444; color: white; padding: 4px 8px; border-radius: 3px;")
                btn_action.clicked.connect(lambda checked, st=source_type, rid=raw_id: self.revert_debt(st, rid))
                
            self.table.setCellWidget(row, 6, btn_action)
            self.table.setItem(row, 5, status_item)
            
        self.lbl_total_debt.setText(f"Deuda Pendiente Total: $ {pending_total:,.2f}")

    def pay_debt(self, source_type, raw_id, amount):
        reply = QMessageBox.question(self, "Confirmar Pago", 
                                   "¿Está seguro de marcar esta deuda como PAGADA?",
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        
        if reply == QMessageBox.StandardButton.Yes:
            success = False
            if source_type == 'ap':
                success = self.db.add_payment_to_account(raw_id, amount)
            else:
                success = self.db.set_purchase_paid_status(raw_id, 1)
                
            if success:
                self.load_data()
                if self.parent():
                    self.parent().update_dashboard_data()
            else:
                QMessageBox.critical(self, "Error", "No se pudo actualizar la deuda.")

    def revert_debt(self, source_type, raw_id):
        reply = QMessageBox.question(self, "Confirmar Reversión", 
                                   "¿Desea marcar esta deuda como PENDIENTE nuevamente?",
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        
        if reply == QMessageBox.StandardButton.Yes:
            success = False
            if source_type == 'ap':
                try:
                    with self.db.get_connection() as conn:
                        cursor = conn.cursor()
                        cursor.execute("UPDATE accounts_payable SET amount_paid = 0, status = 'Pendiente', payment_date = NULL WHERE id = ?", (raw_id,))
                        conn.commit()
                        success = True
                except Exception:
                    success = False
            else:
                success = self.db.set_purchase_paid_status(raw_id, 0)
                
            if success:
                self.load_data()
                if self.parent():
                    self.parent().update_dashboard_data()
            else:
                QMessageBox.critical(self, "Error", "No se pudo revertir el estado de la deuda.")


class PurchaseHistoryDialog(QDialog):
    def __init__(self, parent, db, product_id, product_name, mode):
        super().__init__(parent)
        self.db = db
        self.product_id = product_id
        self.product_name = product_name
        self.mode = mode
        
        mode_str = "Individual" if mode == 'individual' else "Combo"
        self.setWindowTitle(f"Historial de Compras ({mode_str}) - {product_name}")
        self.resize(1100, 500)
        self.setup_ui()
        self.load_data()
        
    def setup_ui(self):
        layout = QVBoxLayout(self)
        
        mode_str = "Individual" if self.mode == 'individual' else "Combo"
        lbl_title = ui.QLabel(f"Historial de Compras ({mode_str}): {self.product_name}")
        lbl_title.setObjectName("Title")
        layout.addWidget(lbl_title)
        
        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels([
            "Fecha", "Cantidad", "Costo Unit.", "Costo Total", "Proveedor", "Responsable", "Tipo", "Estado", "Ref. Combo", "Acciones"
        ])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(9, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setDefaultSectionSize(45)
        
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table)
        
        btn_close = ui.PrimaryButton("Cerrar")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

    def load_data(self):
        history = self.db.get_purchase_history(self.product_id, self.mode)
        self.table.setRowCount(0)
        for row_data in history:
            row = self.table.rowCount()
            self.table.insertRow(row)
            date, qty, unit_cost, total_cost, supplier, buyer, p_type, status, combo_ref, combo_name, order_id = row_data
            
            ref_str = f"{combo_name} ({combo_ref})" if combo_name else (combo_ref if combo_ref else "-")
            
            self.table.setItem(row, 0, QTableWidgetItem(str(date)[:16]))
            
            qty_item = QTableWidgetItem(str(qty))
            qty_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 1, qty_item)
            
            self.table.setItem(row, 2, QTableWidgetItem(f"$ {unit_cost:,.2f}"))
            self.table.setItem(row, 3, QTableWidgetItem(f"$ {total_cost:,.2f}"))
            self.table.setItem(row, 4, QTableWidgetItem(str(supplier or "N/A")))
            self.table.setItem(row, 5, QTableWidgetItem(str(buyer or "-")))
            self.table.setItem(row, 6, QTableWidgetItem(str(p_type or "-")))
            self.table.setItem(row, 7, QTableWidgetItem(str(status or "-")))
            self.table.setItem(row, 8, QTableWidgetItem(ref_str))
            
            action_widget = QWidget()
            action_layout = QHBoxLayout(action_widget)
            action_layout.setContentsMargins(4, 4, 4, 4)
            action_layout.setSpacing(4)
            
            if order_id is not None:
                btn_detail = ui.PrimaryButton("Detalle")
                btn_detail.clicked.connect(lambda checked, oid=order_id: self.show_purchase_detail(oid))
                action_layout.addWidget(btn_detail)
            
            self.table.setCellWidget(row, 9, action_widget)

    def show_purchase_detail(self, order_id):
        from finances_tab import PurchaseDetailDialog
        dlg = PurchaseDetailDialog(self.db, order_id, self)
        dlg.exec()

class ProfitDetailDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.db = parent.db
        self.setWindowTitle("Detalle de Rentabilidad")
        self.resize(800, 600)
        self.setStyleSheet(ui.STYLE_SHEET)
        
        layout = QVBoxLayout(self)
        title = ui.QLabel("Análisis de Ganancias")
        title.setObjectName("Secondary")
        layout.addWidget(title)
        
        # Gráfica Histórica
        self.chart = MplCanvas(self, width=8, height=4)
        layout.addWidget(self.chart)
        
        # Tabla de Detalles
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Periodo (Mes)", "Ganancia Estimada"])
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(35)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)
        
        self.lbl_total_profit = ui.QLabel("Ganancia Total Estimada: $ 0.00")
        self.lbl_total_profit.setStyleSheet("font-weight: bold; font-size: 13pt; color: #10B981; margin-top: 8px;")
        layout.addWidget(self.lbl_total_profit)
        
        self.load_data()

    def load_data(self):
        monthly_data = self.db.get_monthly_profits(6)
        self.chart.plot_profit_history(monthly_data)
        
        self.table.setRowCount(0)
        total_profit = 0.0
        for month, profit in reversed(monthly_data):
            row = self.table.rowCount()
            self.table.insertRow(row)
            p_val = profit if profit else 0.0
            total_profit += p_val
            
            # Periodo centro, Ganancia derecha
            item_month = QTableWidgetItem(str(month))
            item_month.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 0, item_month)
            
            item_profit = QTableWidgetItem(f"$ {p_val:,.2f}")
            item_profit.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item_profit.setForeground(QBrush(QColor("#10B981")))
            self.table.setItem(row, 1, item_profit)
            
        self.lbl_total_profit.setText(f"Ganancia Total (Últimos 6 Meses): $ {total_profit:,.2f}")

class PendingOrdersDialog(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Pedidos en Línea Pendientes")
        self.resize(1000, 500)
        self.setStyleSheet(ui.STYLE_SHEET)
        
        layout = QVBoxLayout(self)
        
        lbl = ui.QLabel("Detalle de Mercancía en Tránsito")
        lbl.setObjectName("Title")
        layout.addWidget(lbl)
        
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels([
            "Producto", "Cant.", "Proveedor", "Fecha Compra", 
            "Costo U.", "Orden #", "Tracking", "Est. Llegada"
        ])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        layout.addWidget(self.table)
        
        btn_close = ui.PrimaryButton("Cerrar")
        btn_close.clicked.connect(self.reject)
        layout.addWidget(btn_close)
        
        self.load_data()
        
    def load_data(self):
        orders = self.db.get_pending_orders()
        self.table.setRowCount(0)
        self.table.verticalHeader().setDefaultSectionSize(40)
        
        for p_name, qty, supplier, o_date, cost, o_num, track, est_date in orders:
            row = self.table.rowCount()
            self.table.insertRow(row)
            
            items = [
                (str(p_name), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                (str(qty), Qt.AlignmentFlag.AlignCenter),
                (str(supplier), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                (str(o_date)[:10] if o_date else "-", Qt.AlignmentFlag.AlignCenter),
                (f"$ {cost:.2f}", Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                (str(o_num), Qt.AlignmentFlag.AlignCenter),
                (str(track) if track else "N/A", Qt.AlignmentFlag.AlignCenter),
                (str(est_date)[:10] if est_date else "Pronto", Qt.AlignmentFlag.AlignCenter)
            ]
            
            for col, (text, align) in enumerate(items):
                it = QTableWidgetItem(text)
                it.setTextAlignment(align)
                self.table.setItem(row, col, it)

class CajaHistoryDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.db = parent.db
        self.setWindowTitle("Historial de Cortes de Caja")
        self.setMinimumSize(800, 400)
        self.setStyleSheet(ui.STYLE_SHEET)
        
        layout = QVBoxLayout(self)
        
        title = ui.QLabel("Historial Detallado de Cortes Recientes")
        title.setObjectName("Title")
        layout.addWidget(title)
        
        self.hist_table = QTableWidget(0, 5)
        self.hist_table.setHorizontalHeaderLabels(["Apertura", "Cierre", "Ventas", "Diferencia", "Estado"])
        self.hist_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.hist_table)
        
        self.load_caja_history()
        
        btn_close = ui.PrimaryButton("Cerrar")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close)

    def load_caja_history(self):
        import json
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QTableWidgetItem
        from PyQt6.QtGui import QBrush, QColor
        
        history = self.db.get_caja_history()
        self.hist_table.setRowCount(0)
        for h in history[:50]: # Últimos 50
            row = self.hist_table.rowCount()
            self.hist_table.insertRow(row)
            
            ventas_total = 0
            if h[6]:
                try:
                    res = json.loads(h[6])
                    ventas_total = res.get('ventas_efectivo', 0) + res.get('ventas_tarjeta', 0) + res.get('ventas_transferencia', 0)
                except: pass

            data = [
                (str(h[2]), Qt.AlignmentFlag.AlignLeft),
                (str(h[3]) if h[3] else "-", Qt.AlignmentFlag.AlignLeft),
                (f"$ {ventas_total:,.2f}", Qt.AlignmentFlag.AlignRight),
                (f"$ {h[5]:,.2f}", Qt.AlignmentFlag.AlignRight),
                (h[4].upper(), Qt.AlignmentFlag.AlignCenter)
            ]
            
            for col, (text, align) in enumerate(data):
                item = QTableWidgetItem(text)
                item.setTextAlignment(align)
                if col == 4:
                    if h[4] == 'abierta': item.setForeground(QBrush(QColor("#10B981")))
                    else: item.setForeground(QBrush(QColor("#94A3B8")))
                self.hist_table.setItem(row, col, item)

class DailySalesHistoryDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.db = parent.db
        self.setWindowTitle("Historial de Ventas por Día")
        self.setMinimumSize(700, 400)
        self.setStyleSheet(ui.STYLE_SHEET)
        
        layout = QVBoxLayout(self)
        
        title_layout = QHBoxLayout()
        title = ui.QLabel("Ventas por Día")
        title.setObjectName("Title")
        
        self.filter_combo = QComboBox()
        self.filter_combo.addItems(["Todos los tiempos", "Hoy", "Última Semana", "Último Mes"])
        self.filter_combo.currentIndexChanged.connect(self.load_data)
        
        title_layout.addWidget(title)
        title_layout.addStretch()
        title_layout.addWidget(ui.QLabel("Filtrar:"))
        title_layout.addWidget(self.filter_combo)
        
        layout.addLayout(title_layout)
        
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Fecha", "Tickets", "Efectivo", "Tarjeta", "Total del Día"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)
        
        self.load_data()
        
        btn_close = ui.PrimaryButton("Cerrar")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close)

    def load_data(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QTableWidgetItem
        
        idx = self.filter_combo.currentIndex()
        if idx == 1: f_type = 'today'
        elif idx == 2: f_type = 'week'
        elif idx == 3: f_type = 'month'
        else: f_type = 'all'
        
        data = self.db.get_daily_sales_summary(f_type)
        self.table.setRowCount(0)
        
        for row_data in data:
            day, tickets, efectivo, tarjeta, total = row_data
            row = self.table.rowCount()
            self.table.insertRow(row)
            
            items = [
                QTableWidgetItem(str(day)),
                QTableWidgetItem(str(tickets)),
                QTableWidgetItem(f"$ {efectivo:,.2f}" if efectivo else "$ 0.00"),
                QTableWidgetItem(f"$ {tarjeta:,.2f}" if tarjeta else "$ 0.00"),
                QTableWidgetItem(f"$ {total:,.2f}" if total else "$ 0.00")
            ]
            
            items[0].setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            items[1].setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            items[2].setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            items[3].setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            items[4].setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            
            for col, item in enumerate(items):
                self.table.setItem(row, col, item)

class TicketDetailDialog(QDialog):
    def __init__(self, ticket_number, parent=None):
        super().__init__(parent)
        self.ticket_number = ticket_number
        self.parent_ref = parent
        self.db = parent.db if parent else DatabaseManager()
        self.setWindowTitle(f"Detalle del Ticket: {ticket_number}")
        self.setMinimumSize(680, 500)
        self.setStyleSheet(ui.STYLE_SHEET)
        
        layout = QVBoxLayout(self)
        
        # Header (Título + Badge de Estado)
        top_layout = QHBoxLayout()
        title = ui.QLabel(f"Detalle de Compra - {ticket_number}")
        title.setObjectName("Secondary")
        title.setStyleSheet("font-size: 14pt; font-weight: bold;")
        top_layout.addWidget(title)
        top_layout.addStretch()
        
        self.status_badge = ui.QLabel("ESTADO: CARGANDO...")
        self.status_badge.setStyleSheet("font-weight: bold; padding: 4px 10px; border-radius: 4px;")
        top_layout.addWidget(self.status_badge)
        layout.addLayout(top_layout)
        
        # Tarjeta de metadatos (Fecha, Cliente, Método, Total)
        self.info_card = ui.Card()
        self.info_layout = QGridLayout(self.info_card)
        self.info_layout.setContentsMargins(12, 10, 12, 10)
        
        self.lbl_fecha = ui.QLabel("Fecha: -")
        self.lbl_cliente = ui.QLabel("Cliente: -")
        self.lbl_metodo = ui.QLabel("Método: -")
        self.lbl_total = ui.QLabel("Total: $0.00")
        self.lbl_total.setStyleSheet("font-size: 11pt; font-weight: bold; color: #10B981;")
        
        self.lbl_notes = ui.QLabel("")
        self.lbl_notes.setStyleSheet("color: #F87171; font-style: italic; font-size: 9pt;")
        self.lbl_notes.setWordWrap(True)
        self.lbl_notes.hide()
        
        self.info_layout.addWidget(self.lbl_fecha, 0, 0)
        self.info_layout.addWidget(self.lbl_cliente, 0, 1)
        self.info_layout.addWidget(self.lbl_metodo, 1, 0)
        self.info_layout.addWidget(self.lbl_total, 1, 1)
        self.info_layout.addWidget(self.lbl_notes, 2, 0, 1, 2)
        layout.addWidget(self.info_card)
        
        # Tabla de productos
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["SKU", "Producto", "Cantidad", "Precio Unitario", "Importe"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        layout.addWidget(self.table)
        
        # Botones de Acción
        btns_layout = QHBoxLayout()
        self.btn_partial_return = ui.PrimaryButton("↩️ Devolver Productos")
        self.btn_partial_return.setStyleSheet("background-color: #D97706; color: white; font-weight: bold; min-height: 38px;")
        self.btn_partial_return.setToolTip("Devolver uno o varios productos específicos de este ticket")
        self.btn_partial_return.clicked.connect(self.open_return_products_action)

        self.btn_cancel = ui.AlertButton("❌ Anular / Cancelar Venta")
        self.btn_cancel.setStyleSheet("background-color: #DC2626; color: white; font-weight: bold; min-height: 38px;")
        self.btn_cancel.clicked.connect(self.cancel_sale_action)
        
        self.btn_reprint = ui.PrimaryButton("Reimprimir Ticket")
        self.btn_reprint.setStyleSheet("background-color: #0EA5E9; color: white; min-height: 38px;")
        self.btn_reprint.clicked.connect(self.reprint_ticket)
        
        self.btn_close = ui.PrimaryButton("Cerrar")
        self.btn_close.setStyleSheet("min-height: 38px;")
        self.btn_close.clicked.connect(self.accept)
        
        btns_layout.addWidget(self.btn_partial_return)
        btns_layout.addWidget(self.btn_cancel)
        btns_layout.addStretch()
        btns_layout.addWidget(self.btn_reprint)
        btns_layout.addWidget(self.btn_close)
        layout.addLayout(btns_layout)
        
        self.load_data()

    def load_data(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QTableWidgetItem
        
        ticket_data = self.db.get_full_ticket_data(self.ticket_number)
        if not ticket_data:
            return
            
        self.lbl_fecha.setText(f"Fecha: {ticket_data.get('fecha', '')}")
        self.lbl_cliente.setText(f"Cliente: {ticket_data.get('cliente', 'Mostrador')}")
        self.lbl_metodo.setText(f"Método de Pago: {ticket_data.get('metodo_pago', '')}")
        
        total_val = float(ticket_data.get('total', 0.0))
        desc_val = float(ticket_data.get('descuento', 0.0))
        tax_val = float(ticket_data.get('tax_amount', 0.0))
        extra_parts = []
        if desc_val > 0:
            extra_parts.append(f"Desc: ${desc_val:,.3f}")
        if tax_val > 0:
            extra_parts.append(f"Tax: ${tax_val:,.3f}")
        extra_str = f" ({' | '.join(extra_parts)})" if extra_parts else ""
        self.lbl_total.setText(f"Total: ${total_val:,.3f}{extra_str}")
        
        status = ticket_data.get('status', 'completada')
        notes = ticket_data.get('notes', '')
        
        if status == 'cancelada':
            self.status_badge.setText("ESTADO: ❌ ANULADA / CANCELADA")
            self.status_badge.setStyleSheet("font-weight: bold; padding: 4px 10px; border-radius: 4px; background-color: #7F1D1D; color: #FCA5A5;")
            self.btn_partial_return.setEnabled(False)
            self.btn_partial_return.setStyleSheet("background-color: #4B5563; color: #9CA3AF; font-weight: normal; min-height: 38px;")
            self.btn_cancel.setEnabled(False)
            self.btn_cancel.setText("Venta Anulada")
            self.btn_cancel.setStyleSheet("background-color: #4B5563; color: #9CA3AF; font-weight: normal; min-height: 38px;")
            self.lbl_total.setStyleSheet("font-size: 11pt; font-weight: bold; color: #EF4444; text-decoration: line-through;")
            if notes:
                self.lbl_notes.setStyleSheet("color: #F87171; font-style: italic; font-size: 9pt;")
                self.lbl_notes.setText(f"Motivo / Auditoría: {notes}")
                self.lbl_notes.show()
            else:
                self.lbl_notes.hide()
        else:
            self.status_badge.setText("ESTADO: ✅ COMPLETADA")
            self.status_badge.setStyleSheet("font-weight: bold; padding: 4px 10px; border-radius: 4px; background-color: #064E3B; color: #34D399;")
            self.btn_partial_return.setEnabled(True)
            self.btn_partial_return.setStyleSheet("background-color: #D97706; color: white; font-weight: bold; min-height: 38px;")
            self.btn_cancel.setEnabled(True)
            self.btn_cancel.setText("❌ Anular / Cancelar Venta")
            self.btn_cancel.setStyleSheet("background-color: #DC2626; color: white; font-weight: bold; min-height: 38px;")
            self.lbl_total.setStyleSheet("font-size: 11pt; font-weight: bold; color: #10B981;")
            if notes:
                self.lbl_notes.setStyleSheet("color: #D97706; font-style: italic; font-size: 9pt;")
                self.lbl_notes.setText(f"Historial / Notas: {notes}")
                self.lbl_notes.show()
            else:
                self.lbl_notes.hide()
            
        details = self.db.get_sale_details_by_ticket(self.ticket_number)
        self.table.setRowCount(0)
        for sku, name, qty, price in details:
            row = self.table.rowCount()
            self.table.insertRow(row)
            
            self.table.setItem(row, 0, QTableWidgetItem(str(sku)))
            self.table.setItem(row, 1, QTableWidgetItem(name))
            
            qty_item = QTableWidgetItem(str(qty))
            qty_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 2, qty_item)
            
            price_item = QTableWidgetItem(f"$ {price:,.3f}")
            price_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 3, price_item)
            
            sub_item = QTableWidgetItem(f"$ {(qty * price):,.3f}")
            sub_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 4, sub_item)

    def open_return_products_action(self):
        dlg = CustomerReturnDialog(self.db, parent=self.parent_ref or self, preselect_ticket=self.ticket_number)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.load_data()
            parent = self.parent_ref
            if parent:
                for m_name in ("update_caja_view", "load_inventory_data", "update_dashboard_data", "update_global_caja_status"):
                    if hasattr(parent, m_name):
                        getattr(parent, m_name)()
                if hasattr(parent, "finances_tab") and parent.finances_tab:
                    try:
                        parent.finances_tab.load_data()
                    except Exception:
                        pass

    def cancel_sale_action(self):
        if self.parent_ref and hasattr(self.parent_ref, "require_admin_authorization"):
            if not self.parent_ref.require_admin_authorization(f"anular el ticket {self.ticket_number}"):
                return
        reply = QMessageBox.question(
            self,
            "Confirmar Anulación de Venta",
            f"¿Está seguro de anular el ticket {self.ticket_number}?\n\n"
            "Esta operación realizará de forma automática:\n"
            "• Reintegro de los artículos vendidos al stock de inventario.\n"
            "• Reingreso a lotes FIFO con su costo original de compra.\n"
            "• Deducción del efectivo o balance de caja correspondiente.\n"
            "• Invalidación del comprobante en reportes de ingresos y ventas.\n\n"
            "¿Desea continuar con la anulación?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
            
        reason, ok = QInputDialog.getText(
            self,
            "Motivo de Anulación",
            "Ingrese el motivo de la cancelación / devolución:",
            QLineEdit.EchoMode.Normal,
            "Devolución de cliente"
        )
        if not ok:
            return
            
        reason_text = reason.strip() if reason.strip() else "Cancelación solicitada por mostrador"
        success, msg = self.db.cancel_sale(self.ticket_number, reason_text)
        if success:
            QMessageBox.information(self, "Venta Anulada", msg)
            self.load_data()
            parent = self.parent_ref
            if parent:
                if hasattr(parent, 'update_caja_view'):
                    parent.update_caja_view()
                if hasattr(parent, 'load_inventory_data'):
                    parent.load_inventory_data()
                if hasattr(parent, 'update_dashboard_data'):
                    parent.update_dashboard_data()
                if hasattr(parent, 'update_global_caja_status'):
                    parent.update_global_caja_status()
        else:
            QMessageBox.warning(self, "Error al Anular", msg)

    def reprint_ticket(self):
        try:
            from ticket_printer import printer
            ticket_data = self.db.get_full_ticket_data(self.ticket_number)
            if ticket_data:
                printer.imprimir_ticket_sync(ticket_data, is_reprint=True)
                QMessageBox.information(self, "Impresión", "Enviado a imprimir correctamente.")
            else:
                QMessageBox.warning(self, "Error", "No se encontraron los datos de la venta.")
        except Exception as e:
            QMessageBox.critical(self, "Error de Impresora", f"No se pudo reimprimir el ticket:\n{e}")


class ProductBatchesDialog(QDialog):
    def __init__(self, db, product_id, parent=None):
        super().__init__(parent)
        self.db = db
        self.product_id = product_id
        self.setWindowTitle("📦 Lotes de Inventario")
        self.resize(600, 400)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setup_ui()
        
    def setup_ui(self):
        layout = QVBoxLayout(self)
        
        title = ui.QLabel("Historial de Lotes Activos (FIFO)")
        title.setObjectName("Title")
        layout.addWidget(title)
        
        info = ui.QLabel("El sistema consumirá automáticamente el lote más antiguo al realizar ventas.")
        info.setStyleSheet("color: #94A3B8; font-style: italic; margin-bottom: 10px;")
        layout.addWidget(info)
        
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["ID Lote", "Cant. Disponible", "Costo Real/U", "Fecha Recepción"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)
        
        batches = self.db.get_product_batches(self.product_id)
        for b_id, qty, cost, date in batches:
            row = self.table.rowCount()
            self.table.insertRow(row)
            
            self.table.setItem(row, 0, QTableWidgetItem(str(b_id)))
            
            qty_item = QTableWidgetItem(str(qty))
            qty_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 1, qty_item)
            
            cost_item = QTableWidgetItem(f"$ {cost:,.2f}")
            cost_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 2, cost_item)
            
            self.table.setItem(row, 3, QTableWidgetItem(str(date)[:10]))
            
        btn_close = ui.PrimaryButton("Cerrar")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close)


class BarcodeScannerTestDialog(QDialog):
    """Diálogo de prueba segura de lectura de códigos de barras, consulta de precios y vista previa de etiquetas."""
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.current_product = None
        self.setWindowTitle("🔍 Modo Prueba: Lector de Códigos de Barras e Impresión de Etiquetas")
        self.resize(720, 560)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        title = ui.QLabel("Prueba de Lector de Códigos de Barras y Consulta Rápida")
        title.setObjectName("Title")
        layout.addWidget(title)

        info_lbl = ui.QLabel(
            "🛡️ MODO SEGURO DE PRUEBA: Las lecturas realizadas en esta ventana NO generan ventas ni alteran las existencias reales.\n"
            "• Los lectores USB o inalámbricos funcionan como dispositivos de entrada tipo teclado (HID Keyboard Wedge): "
            "escriben el código y envían Enter automáticamente."
        )
        info_lbl.setWordWrap(True)
        info_lbl.setStyleSheet(
            "background-color: #EFF6FF; color: #1E40AF; border: 1px solid #BFDBFE; "
            "border-radius: 6px; padding: 10px; font-weight: bold;"
        )
        layout.addWidget(info_lbl)

        scan_row = QHBoxLayout()
        self.scan_input = ui.QLineEdit()
        self.scan_input.setPlaceholderText("Escanee un código de barras aquí o escriba un SKU/nombre y presione Enter...")
        self.scan_input.setStyleSheet("font-size: 13pt; padding: 12px; border: 2px solid #0284C7;")
        self.scan_input.returnPressed.connect(self.run_lookup)

        btn_lookup = ui.PrimaryButton("Buscar Código")
        btn_lookup.setMinimumHeight(46)
        btn_lookup.clicked.connect(self.run_lookup)

        scan_row.addWidget(self.scan_input, stretch=1)
        scan_row.addWidget(btn_lookup)
        layout.addLayout(scan_row)

        # Panel de resultado del producto leído
        result_card = ui.Card()
        result_layout = QFormLayout(result_card)
        result_layout.setContentsMargins(16, 16, 16, 16)
        result_layout.setSpacing(8)

        self.lbl_status = ui.QLabel("Esperando lectura de código de barras...")
        self.lbl_status.setStyleSheet("font-weight: bold; color: #64748B; font-size: 11pt;")
        self.lbl_sku = ui.QLabel("-")
        self.lbl_sku.setStyleSheet("font-weight: bold; font-size: 11pt; color: #0F172A;")
        self.lbl_name = ui.QLabel("-")
        self.lbl_name.setStyleSheet("font-weight: bold; font-size: 12pt; color: #0284C7;")
        self.lbl_price = ui.QLabel("$ 0.00")
        self.lbl_price.setStyleSheet("font-weight: bold; font-size: 16pt; color: #10B981;")
        self.scan_cost_visible = False
        self.lbl_cost = ui.QLabel("••••••••")
        self.lbl_cost.setStyleSheet("font-weight: bold; color: #64748B;")
        from PyQt6.QtWidgets import QPushButton
        self.btn_toggle_scan_cost = QPushButton("👁")
        self.btn_toggle_scan_cost.setFixedSize(28, 24)
        self.btn_toggle_scan_cost.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_scan_cost.setToolTip("Mostrar / Ocultar costo de adquisición")
        self.btn_toggle_scan_cost.setStyleSheet(
            "QPushButton { background-color: transparent; border: 1px solid #94A3B8; border-radius: 4px; padding: 0px; }"
        )
        self.btn_toggle_scan_cost.clicked.connect(self.toggle_scan_cost_visibility)
        cost_scan_row = QWidget()
        cost_scan_l = QHBoxLayout(cost_scan_row)
        cost_scan_l.setContentsMargins(0, 0, 0, 0)
        cost_scan_l.setSpacing(6)
        cost_scan_l.addWidget(self.lbl_cost)
        cost_scan_l.addWidget(self.btn_toggle_scan_cost)
        cost_scan_l.addStretch()

        self.lbl_stock = ui.QLabel("0 unidades")
        self.lbl_stock.setStyleSheet("font-weight: bold;")

        result_layout.addRow("Estado de Lectura:", self.lbl_status)
        result_layout.addRow("Código / SKU:", self.lbl_sku)
        result_layout.addRow("Producto:", self.lbl_name)
        result_layout.addRow("Precio de Venta:", self.lbl_price)
        result_layout.addRow("Costo Referencia:", cost_scan_row)
        result_layout.addRow("Existencia Actual:", self.lbl_stock)
        layout.addWidget(result_card)

        # Vista previa de etiqueta
        preview_title = ui.QLabel("Vista Previa de Etiqueta (Formato Configurado):")
        preview_title.setStyleSheet("font-weight: bold; color: #475569;")
        layout.addWidget(preview_title)

        self.lbl_preview = QLabel("Escanee un producto para previsualizar su etiqueta de código de barras.")
        self.lbl_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_preview.setMinimumHeight(130)
        self.lbl_preview.setStyleSheet("background-color: #FFFFFF; border: 1px dashed #CBD5E1; border-radius: 6px; padding: 8px; color: #64748B;")
        layout.addWidget(self.lbl_preview)

        btns_row = QHBoxLayout()
        self.btn_print_label = ui.PrimaryButton("🖨️ Imprimir Etiqueta de Este Producto")
        self.btn_print_label.setEnabled(False)
        self.btn_print_label.clicked.connect(self.print_current_product_label)

        btn_close = ui.PrimaryButton("Cerrar")
        btn_close.setObjectName("Secondary")
        btn_close.clicked.connect(self.accept)

        btns_row.addWidget(self.btn_print_label)
        btns_row.addStretch()
        btns_row.addWidget(btn_close)
        layout.addLayout(btns_row)

        self.scan_input.setFocus()

    def run_lookup(self):
        code = self.scan_input.text().strip()
        if not code:
            return
        product = self.db.get_product_for_pos(code)
        if product:
            p_id, p_name, _, price, real_sku, current_stock, max_cost = product
            self.current_product = (p_id, p_name, price, real_sku, current_stock, max_cost)
            self.lbl_status.setText(f"✅ Código identificado correctamente (Lectura: '{code}')")
            self.lbl_status.setStyleSheet("font-weight: bold; color: #059669; font-size: 11pt;")
            self.lbl_sku.setText(str(real_sku or "-"))
            self.lbl_name.setText(str(p_name))
            self.lbl_price.setText(f"$ {float(price or 0.0):,.2f}")
            self.scan_cost_visible = False
            self.update_scan_cost_display()
            self.lbl_stock.setText(f"{int(current_stock or 0)} unidades")
            self.btn_print_label.setEnabled(True)
            self.render_label_preview(p_name, str(real_sku or code), float(price or 0.0))
        else:
            self.current_product = None
            self.scan_cost_visible = False
            self.lbl_status.setText(f"❌ No se encontró ningún producto para el código: '{code}'")
            self.lbl_status.setStyleSheet("font-weight: bold; color: #DC2626; font-size: 11pt;")
            self.lbl_sku.setText("-")
            self.lbl_name.setText("-")
            self.lbl_price.setText("$ 0.00")
            self.update_scan_cost_display()
            self.lbl_stock.setText("0 unidades")
            self.lbl_preview.setPixmap(QPixmap())
            self.lbl_preview.setText("Sin vista previa disponible.")
            self.btn_print_label.setEnabled(False)

        self.scan_input.selectAll()
        self.scan_input.setFocus()

    def toggle_scan_cost_visibility(self):
        self.scan_cost_visible = not getattr(self, 'scan_cost_visible', False)
        self.update_scan_cost_display()

    def update_scan_cost_display(self):
        if getattr(self, 'scan_cost_visible', False) and self.current_product:
            max_cost = float(self.current_product[5] or 0.0)
            self.lbl_cost.setText(f"$ {max_cost:,.2f}")
            self.btn_toggle_scan_cost.setText("🙈")
        else:
            self.lbl_cost.setText("••••••••")
            self.btn_toggle_scan_cost.setText("👁")

    def render_label_preview(self, name: str, sku: str, price: float):
        try:
            from printing.printer_config import PrinterConfig
            from printing.label_renderer import LabelRenderer
            import io
            cfg = PrinterConfig()
            renderer = LabelRenderer(cfg)
            pil_img = renderer.render_product_label(name, sku, price)
            buf = io.BytesIO()
            pil_img.convert("RGB").save(buf, format="PNG")
            qpix = QPixmap()
            qpix.loadFromData(buf.getvalue(), "PNG")
            scaled = qpix.scaled(420, 120, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.lbl_preview.setPixmap(scaled)
        except Exception as e:
            self.lbl_preview.setText(f"No se pudo generar vista previa: {e}")

    def print_current_product_label(self):
        if not self.current_product:
            return
        _, p_name, price, real_sku, _, _ = self.current_product
        try:
            from printing.thermal_printer import ThermalLabelPrinter
            printer = ThermalLabelPrinter()
            printer.print_product_label(p_name, str(real_sku), float(price or 0.0))
            QMessageBox.information(self, "Impresión Enviada", f"Etiqueta para '{p_name}' ({real_sku}) enviada a la impresora configurada.")
        except Exception as e:
            QMessageBox.warning(self, "Aviso de Impresora", f"No fue posible enviar a la impresora física:\n{e}")


class InventoryAdjustmentKardexDialog(QDialog):
    """
    Diálogo para registrar ajustes de stock o mermas sincronizando automáticamente
    los lotes FIFO (inventory_batches) y consultando la Bitácora / Kardex de movimientos.
    """
    def __init__(self, db, parent=None, preselect_product_id=None):
        super().__init__(parent)
        self.db = db
        self.parent_window = parent
        self.preselect_product_id = preselect_product_id
        self.adjusted_any = False
        self.setWindowTitle("📋 Ajuste de Inventario / Mermas y Kardex de Existencias (Sincronizado con Lotes FIFO)")
        self.resize(980, 640)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setup_ui()
        self.load_products_combo()
        self.load_kardex_table()

    def setup_ui(self):
        from PyQt6.QtWidgets import QSpinBox
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        title = ui.QLabel("📋 Ajuste de Existencias / Merma y Bitácora Kardex (FIFO)")
        title.setStyleSheet("font-size: 14pt; font-weight: bold; color: #0EA5E9;")
        layout.addWidget(title)

        info = QLabel(
            "Cualquier ajuste registrado aquí actualiza automáticamente el stock del producto, "
            "sincroniza sus Lotes FIFO para mantener cuadradas las finanzas/inversión y deja registro en la bitácora."
        )
        info.setWordWrap(True)
        info.setStyleSheet("color: #64748B; font-size: 9.5pt;")
        layout.addWidget(info)

        form_card = ui.Card()
        form_grid = QGridLayout(form_card)
        form_grid.setContentsMargins(16, 14, 16, 14)
        form_grid.setSpacing(10)

        self.cmb_product = QComboBox()
        self.cmb_product.setMinimumHeight(36)
        self.cmb_product.currentIndexChanged.connect(self.on_product_selected)

        self.lbl_current_info = QLabel("Stock Actual: 0  |  Unidades en Lotes FIFO: 0")
        self.lbl_current_info.setStyleSheet("font-weight: bold; color: #0284C7; font-size: 10.5pt;")

        self.spn_new_stock = QSpinBox()
        self.spn_new_stock.setRange(0, 999999)
        self.spn_new_stock.setMinimumHeight(36)

        self.cmb_reason = QComboBox()
        self.cmb_reason.setMinimumHeight(36)
        self.cmb_reason.addItems([
            "Merma / Producto Dañado",
            "Conteo Físico de Inventario",
            "Uso Interno en Tienda",
            "Extravío / Faltante",
            "Entrada por Ajuste Manual"
        ])

        self.in_notes = ui.QLineEdit()
        self.in_notes.setPlaceholderText("Observaciones detalladas del ajuste o merma...")

        btn_apply = ui.PrimaryButton("💾 Aplicar Ajuste y Sincronizar Lote FIFO")
        btn_apply.setStyleSheet("background-color: #D97706; color: white; font-weight: bold; padding: 8px 16px; border-radius: 6px;")
        btn_apply.clicked.connect(self.apply_adjustment)

        form_grid.addWidget(QLabel("Producto:"), 0, 0)
        form_grid.addWidget(self.cmb_product, 0, 1, 1, 3)
        form_grid.addWidget(self.lbl_current_info, 1, 1, 1, 3)
        form_grid.addWidget(QLabel("Nueva Existencia Real:"), 2, 0)
        form_grid.addWidget(self.spn_new_stock, 2, 1)
        form_grid.addWidget(QLabel("Motivo del Ajuste:"), 2, 2)
        form_grid.addWidget(self.cmb_reason, 2, 3)
        form_grid.addWidget(QLabel("Notas / Responsable:"), 3, 0)
        form_grid.addWidget(self.in_notes, 3, 1, 1, 2)
        form_grid.addWidget(btn_apply, 3, 3)
        layout.addWidget(form_card)

        # Bitácora Kardex
        kardex_header = QHBoxLayout()
        lbl_k = QLabel("📜 Bitácora Histórica de Ajustes y Mermas (Kardex):")
        lbl_k.setStyleSheet("font-weight: bold; font-size: 11pt; color: #334155;")
        self.in_search_kardex = ui.SearchField("Filtrar bitácora por SKU, producto o motivo...")
        self.in_search_kardex.setFixedWidth(300)
        self.in_search_kardex.textChanged.connect(self.load_kardex_table)
        kardex_header.addWidget(lbl_k)
        kardex_header.addStretch()
        kardex_header.addWidget(self.in_search_kardex)
        layout.addLayout(kardex_header)

        self.kardex_table = QTableWidget(0, 8)
        self.kardex_table.setHorizontalHeaderLabels([
            "Fecha", "SKU", "Producto", "Stock Anterior", "Nuevo Stock",
            "Diferencia", "Motivo", "Notas / Costo Ref."
        ])
        self.kardex_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.kardex_table.verticalHeader().setVisible(False)
        self.kardex_table.setAlternatingRowColors(True)
        layout.addWidget(self.kardex_table)

        btn_close = ui.PrimaryButton("Cerrar")
        btn_close.clicked.connect(self.close_dialog)
        layout.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

    def load_products_combo(self):
        self.cmb_product.blockSignals(True)
        self.cmb_product.clear()
        products = self.db.get_all_products()
        selected_idx = 0
        for idx, p in enumerate(products):
            p_id, _, sku, name, _, stock = p[:6]
            self.cmb_product.addItem(f"[{sku}] {name} (Stock actual: {stock})", p_id)
            if self.preselect_product_id and p_id == self.preselect_product_id:
                selected_idx = idx
        self.cmb_product.blockSignals(False)
        if self.cmb_product.count() > 0:
            self.cmb_product.setCurrentIndex(selected_idx)
            self.on_product_selected()

    def on_product_selected(self):
        p_id = self.cmb_product.currentData()
        if not p_id:
            return
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT current_stock FROM products WHERE id = ?", (p_id,))
            r = cursor.fetchone()
            cur_stock = int(r[0] or 0) if r else 0
        batches = self.db.get_product_batches(p_id)
        batch_sum = sum(int(b[1] or 0) for b in batches)
        self.lbl_current_info.setText(f"Stock Actual en Catálogo: {cur_stock} u.  |  Unidades Activas en Lotes FIFO: {batch_sum} u.")
        self.spn_new_stock.setValue(cur_stock)

    def apply_adjustment(self):
        p_id = self.cmb_product.currentData()
        if not p_id:
            return
        new_stock = self.spn_new_stock.value()
        reason = self.cmb_reason.currentText()
        notes = self.in_notes.text().strip()

        ok, msg = self.db.adjust_product_stock(p_id, new_stock, reason=reason, notes=notes)
        if ok:
            self.adjusted_any = True
            self.in_notes.clear()
            self.load_products_combo()
            self.load_kardex_table()
            QMessageBox.information(self, "Ajuste Registrado", msg)
        else:
            QMessageBox.warning(self, "Aviso", msg)

    def load_kardex_table(self):
        rows = self.db.get_inventory_adjustments(limit=250)
        q = self.in_search_kardex.text().strip().lower() if hasattr(self, 'in_search_kardex') else ""
        self.kardex_table.setRowCount(0)
        for r in rows:
            adj_id, created_at, sku, pname, prev_s, new_s, delta, reason, notes, cost_ref = r
            if q and q not in f"{sku} {pname} {reason} {notes}".lower():
                continue
            row_idx = self.kardex_table.rowCount()
            self.kardex_table.insertRow(row_idx)
            delta_str = f"+{delta}" if delta > 0 else str(delta)
            note_display = f"{notes} (Costo Ref: ${float(cost_ref or 0.0):,.2f})".strip()

            vals = [str(created_at)[:19], str(sku), str(pname), str(prev_s), str(new_s), delta_str, str(reason), note_display]
            for c_i, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c_i in (0, 1, 3, 4, 5):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if c_i == 5:
                    it.setForeground(QBrush(QColor("#10B981" if delta > 0 else "#EF4444")))
                self.kardex_table.setItem(row_idx, c_i, it)

    def close_dialog(self):
        if self.adjusted_any:
            self.accept()
        else:
            self.reject()


class CajaHistoryAndTicketsDialog(QDialog):
    """
    Diálogo integral para:
    1. Buscar cualquier Ticket de Venta histórico (de cualquier día o corte), ver sus artículos, reimprimirlo o anularlo.
    2. Consultar el Historial de Cortes de Caja (sesiones abiertas y cerradas) con sus ventas, ingresos, retiros y diferencias.
    """
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.parent_window = parent
        self.setWindowTitle("📜 Historial de Cortes de Caja y Buscador Histórico de Tickets")
        self.resize(1060, 650)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setup_ui()
        self.load_tickets_history()
        self.load_cajas_history()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        self.tabs = QTabWidget()
        self.tab_tickets = QWidget()
        self.tab_cortes = QWidget()
        self.tabs.addTab(self.tab_tickets, "🔎 Buscador Histórico de Tickets de Venta")
        self.tabs.addTab(self.tab_cortes, "🗂️ Historial de Cortes de Caja")
        layout.addWidget(self.tabs)

        # --- TAB 1: BUSCADOR DE TICKETS ---
        t_layout = QVBoxLayout(self.tab_tickets)
        filter_bar = QHBoxLayout()

        self.in_ticket_search = ui.SearchField("Buscar por Folio (TK-...), Cliente o Método de Pago...")
        self.in_ticket_search.textChanged.connect(self.load_tickets_history)

        self.cmb_ticket_status = QComboBox()
        self.cmb_ticket_status.addItems(["Todos", "Completadas", "Anuladas"])
        self.cmb_ticket_status.currentIndexChanged.connect(self.load_tickets_history)

        btn_refresh_tk = ui.PrimaryButton("🔄 Buscar")
        btn_refresh_tk.clicked.connect(self.load_tickets_history)

        filter_bar.addWidget(QLabel("Filtro:"))
        filter_bar.addWidget(self.in_ticket_search, 1)
        filter_bar.addWidget(QLabel("Estado:"))
        filter_bar.addWidget(self.cmb_ticket_status)
        filter_bar.addWidget(btn_refresh_tk)
        t_layout.addLayout(filter_bar)

        self.tickets_table = QTableWidget(0, 8)
        self.tickets_table.setHorizontalHeaderLabels([
            "Fecha / Hora", "Folio Ticket", "Cliente", "Corte Caja #",
            "Descuento", "Método Pago", "Total Venta", "Acciones"
        ])
        self.tickets_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tickets_table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.Fixed)
        self.tickets_table.setColumnWidth(7, 250)
        self.tickets_table.verticalHeader().setDefaultSectionSize(38)
        self.tickets_table.verticalHeader().setVisible(False)
        t_layout.addWidget(self.tickets_table)

        # --- TAB 2: HISTORIAL DE CORTES DE CAJA ---
        c_layout = QVBoxLayout(self.tab_cortes)
        c_top = QHBoxLayout()
        lbl_c = QLabel("Sesiones y Cortes de Caja Registrados:")
        lbl_c.setStyleSheet("font-weight: bold; font-size: 11pt;")
        btn_ref_c = ui.PrimaryButton("🔄 Actualizar Cortes")
        btn_ref_c.clicked.connect(self.load_cajas_history)
        c_top.addWidget(lbl_c)
        c_top.addStretch()
        c_top.addWidget(btn_ref_c)
        c_layout.addLayout(c_top)

        self.cortes_table = QTableWidget(0, 10)
        self.cortes_table.setHorizontalHeaderLabels([
            "Caja #", "Apertura", "Cierre", "Estado", "Fondo Inicial",
            "Ventas Efectivo", "Tarjeta / Otros", "Ingresos / Retiros", "Diferencia Corte", "Acciones"
        ])
        self.cortes_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.cortes_table.verticalHeader().setDefaultSectionSize(38)
        self.cortes_table.verticalHeader().setVisible(False)
        c_layout.addWidget(self.cortes_table)

        btn_close = ui.PrimaryButton("Cerrar")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

    def load_tickets_history(self):
        q = self.in_ticket_search.text().strip() if hasattr(self, 'in_ticket_search') else ""
        st = self.cmb_ticket_status.currentText() if hasattr(self, 'cmb_ticket_status') else "Todos"
        sales = self.db.search_all_sales_history(query=q, status_filter=st, limit=250)
        self.tickets_table.setRowCount(0)

        for s in sales:
            s_id, s_date, s_ticket, s_client, s_disc, s_method, s_total, s_status, s_caja_id, s_notes = s
            r = self.tickets_table.rowCount()
            self.tickets_table.insertRow(r)

            ticket_label = f"{s_ticket} [ANULADA]" if s_status == 'cancelada' else str(s_ticket)
            vals = [
                str(s_date)[:19],
                ticket_label,
                str(s_client),
                f"Caja #{s_caja_id}" if s_caja_id else "N/A",
                f"$ {float(s_disc or 0.0):,.2f}",
                str(s_method),
                f"$ {float(s_total or 0.0):,.2f}"
            ]
            for c_i, val in enumerate(vals):
                it = QTableWidgetItem(val)
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if s_status == 'cancelada':
                    it.setForeground(QBrush(QColor("#EF4444")))
                self.tickets_table.setItem(r, c_i, it)

            act_w = QWidget()
            act_l = QHBoxLayout(act_w)
            act_l.setContentsMargins(4, 2, 4, 2)
            act_l.setSpacing(4)

            btn_view = ui.TableActionButton("👁️ Ver")
            btn_view.clicked.connect(
                lambda checked, tk=s_ticket: self.open_ticket_detail_from_history(tk)
            )
            act_l.addWidget(btn_view)

            btn_print = ui.TableActionButton("🖨️ Reimprimir")
            btn_print.clicked.connect(
                lambda checked, tk=s_ticket, tot=s_total:
                self.parent_window.do_print_ticket_for_sale(tk, tot, tot, 0.0) if self.parent_window else None
            )
            act_l.addWidget(btn_print)

            if s_status != 'cancelada':
                btn_cancel = ui.TableActionButton("✖ Anular")
                btn_cancel.setStyleSheet("background-color: #EF4444; color: white; border-radius: 4px; padding: 4px 8px; font-weight: bold;")
                btn_cancel.clicked.connect(lambda checked, tk=s_ticket: self.cancel_ticket_from_history(tk))
                act_l.addWidget(btn_cancel)

            self.tickets_table.setCellWidget(r, 7, act_w)

    def open_ticket_detail_from_history(self, ticket_number):
        """AUD-BUG-01: Abre TicketDetailDialog directamente y refresca las tablas al cerrar."""
        dlg = TicketDetailDialog(ticket_number, self.parent_window or self)
        dlg.exec()
        self.load_tickets_history()
        self.load_cajas_history()

    def cancel_ticket_from_history(self, ticket_number):
        """AUD-BUG-01: Anula un ticket directamente desde el buscador histórico con validación y refresco completo."""
        if self.parent_window and hasattr(self.parent_window, "require_admin_authorization"):
            if not self.parent_window.require_admin_authorization(f"anular el ticket {ticket_number}"):
                return
        reply = QMessageBox.question(
            self,
            "Confirmar Anulación de Venta",
            f"¿Está seguro de anular el ticket {ticket_number}?\n\n"
            "Se reintegrará el stock a inventario y lotes FIFO, se revertirán los impuestos "
            "y se ajustará el balance de caja correspondiente.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        reason, ok = QInputDialog.getText(
            self,
            "Motivo de Anulación",
            "Ingrese el motivo de la cancelación / devolución:",
            QLineEdit.EchoMode.Normal,
            "Devolución de cliente"
        )
        if not ok:
            return
        reason_text = reason.strip() if reason.strip() else "Cancelación desde historial de tickets"
        success, msg = self.db.cancel_sale(ticket_number, reason_text)
        if success:
            QMessageBox.information(self, "Venta Anulada", msg)
            self.load_tickets_history()
            self.load_cajas_history()
            if self.parent_window:
                for m_name in ("update_caja_view", "load_inventory_data", "update_dashboard_data", "update_global_caja_status"):
                    if hasattr(self.parent_window, m_name):
                        getattr(self.parent_window, m_name)()
        else:
            QMessageBox.warning(self, "Error al Anular", msg)

    def load_cajas_history(self):
        cortes = self.db.get_all_cajas_history(limit=100)
        self.cortes_table.setRowCount(0)
        for c in cortes:
            c_id, m_ini, f_ap, f_ci, estado, dif, res_json, v_efec, v_otros, ing, ret, n_tk = c
            r = self.cortes_table.rowCount()
            self.cortes_table.insertRow(r)

            net_movs = float(ing or 0.0) - float(ret or 0.0)
            vals = [
                f"#{c_id}",
                str(f_ap or "")[:19],
                str(f_ci or "En curso")[:19],
                str(estado).upper(),
                f"$ {float(m_ini or 0.0):,.2f}",
                f"$ {float(v_efec or 0.0):,.2f}",
                f"$ {float(v_otros or 0.0):,.2f}",
                f"$ {net_movs:,.2f}",
                f"$ {float(dif or 0.0):,.2f}"
            ]
            for c_i, val in enumerate(vals):
                it = QTableWidgetItem(val)
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if c_i == 3:
                    it.setForeground(QBrush(QColor("#10B981" if estado == 'abierta' else "#0284C7")))
                self.cortes_table.setItem(r, c_i, it)

            btn_det = ui.TableActionButton(f"👁️ Ver ({n_tk} ventas)")
            btn_det.clicked.connect(lambda checked, cid=c_id: self.show_corte_detail(cid))
            self.cortes_table.setCellWidget(r, 9, btn_det)

    def show_corte_detail(self, caja_id):
        sales = self.db.get_caja_sales(caja_id)
        movs = self.db.get_caja_movements(caja_id)
        msg = f"=== DETALLE DE SESIÓN DE CAJA #{caja_id} ===\n\n"
        msg += f"Ventas registradas ({len(sales)}):\n"
        if not sales:
            msg += "  • Sin ventas registradas en este corte.\n"
        else:
            for s in sales[:25]:
                st_tag = " [ANULADA]" if len(s) > 7 and s[7] == 'cancelada' else ""
                msg += f"  • {s[0][:19]} | {s[1]}{st_tag} | {s[4]} | Total: ${float(s[5] or 0.0):,.2f}\n"

        msg += f"\nMovimientos manuales de efectivo ({len(movs)}):\n"
        if not movs:
            msg += "  • Sin ingresos ni retiros manuales.\n"
        else:
            for m in movs:
                msg += f"  • {str(m[1])[:19]} | {m[2].upper()} | ${float(m[3] or 0.0):,.2f} ({m[4]})\n"

        QMessageBox.information(self, f"Detalle de Corte de Caja #{caja_id}", msg)


class CustomerReturnDialog(QDialog):
    """
    Diálogo de Devolución de Productos de Cliente (Parcial o Total) accesible desde
    el Punto de Venta y desde el Detalle de Ticket.
    Permite seleccionar 1 o más artículos y cantidades exactas a devolver, previsualizando
    en tiempo real el prorrateo de descuentos, Sales Tax y reembolso al cliente.
    """
    def __init__(self, db, parent=None, preselect_ticket=None):
        super().__init__(parent)
        self.db = db
        self.parent_window = parent
        self.preselect_ticket = str(preselect_ticket).strip() if preselect_ticket else None
        self.current_ticket_data = None
        self.current_preview = None
        self.last_return_summary = None
        self._item_controls = []  # Lista de dicts: {'product_id', 'spin', 'price', 'row'}

        self.setWindowTitle("↩️ Devolución de Productos de Cliente (Parcial o Total)")
        self.resize(1020, 720)
        self.setMinimumSize(860, 620)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setup_ui()
        self.load_recent_tickets()

        if self.preselect_ticket:
            self.in_ticket_search.setText(self.preselect_ticket)
            self.load_ticket(self.preselect_ticket)

    def setup_ui(self):
        from PyQt6.QtWidgets import QCheckBox, QScrollArea, QSizePolicy
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(16, 14, 16, 14)
        outer_layout.setSpacing(10)

        # Encabezado fijo superior
        title = ui.QLabel("↩️ Devolución de Productos (Cliente)")
        title.setObjectName("Title")
        outer_layout.addWidget(title)

        # Contenedor desplazable para que en resoluciones pequeñas ningún control ni tabla se encime
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(2, 2, 6, 4)
        layout.setSpacing(10)

        # Barra de búsqueda y selector rápido de tickets recientes
        search_card = ui.Card()
        search_grid = QGridLayout(search_card)
        search_grid.setContentsMargins(12, 10, 12, 10)
        search_grid.setSpacing(8)
        search_grid.setColumnStretch(1, 1)

        self.in_ticket_search = ui.SearchField("Escanee o escriba Folio de Ticket (ej. TK-...) o nombre del cliente...")
        self.in_ticket_search.setMinimumHeight(34)
        self.in_ticket_search.returnPressed.connect(self.search_ticket_action)

        btn_search = ui.PrimaryButton("🔎 Buscar Ticket")
        btn_search.setMinimumHeight(34)
        btn_search.setMinimumWidth(135)
        btn_search.clicked.connect(self.search_ticket_action)

        self.cmb_recent_tickets = QComboBox()
        self.cmb_recent_tickets.setMinimumHeight(34)
        self.cmb_recent_tickets.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_recent_tickets.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.cmb_recent_tickets.currentIndexChanged.connect(self.on_recent_ticket_selected)

        search_grid.addWidget(ui.QLabel("Buscar Ticket:"), 0, 0)
        search_grid.addWidget(self.in_ticket_search, 0, 1)
        search_grid.addWidget(btn_search, 0, 2)
        search_grid.addWidget(ui.QLabel("Tickets Recientes:"), 1, 0)
        search_grid.addWidget(self.cmb_recent_tickets, 1, 1, 1, 2)
        layout.addWidget(search_card)

        # Tarjeta de información del ticket seleccionado
        info_card = ui.Card()
        info_grid = QGridLayout(info_card)
        info_grid.setContentsMargins(12, 10, 12, 10)
        info_grid.setHorizontalSpacing(14)
        info_grid.setVerticalSpacing(6)

        self.lbl_tk_folio = ui.QLabel("Ticket: -")
        self.lbl_tk_folio.setStyleSheet("font-weight: bold; font-size: 10.5pt; color: #0EA5E9;")
        self.lbl_tk_fecha = ui.QLabel("Fecha: -")
        self.lbl_tk_cliente = ui.QLabel("Cliente: -")
        self.lbl_tk_pago = ui.QLabel("Método de Pago: -")
        self.lbl_tk_totales = ui.QLabel("Total Actual del Ticket: $ 0.000")
        self.lbl_tk_totales.setWordWrap(True)
        self.lbl_tk_totales.setStyleSheet("font-weight: bold; color: #10B981;")
        self.lbl_tk_notes = ui.QLabel("")
        self.lbl_tk_notes.setWordWrap(True)
        self.lbl_tk_notes.setStyleSheet("color: #D97706; font-style: italic; font-size: 9pt;")
        self.lbl_tk_notes.hide()

        info_grid.addWidget(self.lbl_tk_folio, 0, 0)
        info_grid.addWidget(self.lbl_tk_fecha, 0, 1)
        info_grid.addWidget(self.lbl_tk_cliente, 0, 2)
        info_grid.addWidget(self.lbl_tk_pago, 1, 0)
        info_grid.addWidget(self.lbl_tk_totales, 1, 1, 1, 2)
        info_grid.addWidget(self.lbl_tk_notes, 2, 0, 1, 3)
        layout.addWidget(info_card)

        # Acciones rápidas sobre los artículos del ticket
        table_hdr = QHBoxLayout()
        table_hdr.setSpacing(8)
        lbl_items = ui.QLabel("📦 Artículos del Ticket — indique la cantidad a devolver:")
        lbl_items.setStyleSheet("font-weight: bold; font-size: 10pt;")
        self.btn_select_all = ui.TableActionButton("↩️ Devolver Todo el Ticket")
        self.btn_select_all.setMinimumHeight(32)
        self.btn_select_all.clicked.connect(self.select_all_items)
        self.btn_clear_sel = ui.TableActionButton("🧹 Limpiar Selección")
        self.btn_clear_sel.setMinimumHeight(32)
        self.btn_clear_sel.clicked.connect(self.clear_selection)
        table_hdr.addWidget(lbl_items)
        table_hdr.addStretch()
        table_hdr.addWidget(self.btn_select_all)
        table_hdr.addWidget(self.btn_clear_sel)
        layout.addLayout(table_hdr)

        # Tabla de artículos del ticket (altura mínima garantizada para total visibilidad)
        self.items_table = QTableWidget(0, 6)
        self.items_table.setHorizontalHeaderLabels([
            "SKU", "Producto", "Cant. Comprada", "Precio Unit.", "Cant. a Devolver", "Importe Bruto Dev."
        ])
        self.items_table.setAlternatingRowColors(True)
        self.items_table.setMinimumHeight(230)
        self.items_table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        hdr_it = self.items_table.horizontalHeader()
        hdr_it.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hdr_it.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.items_table.setColumnWidth(0, 110)
        self.items_table.setColumnWidth(2, 115)
        self.items_table.setColumnWidth(3, 120)
        self.items_table.setColumnWidth(4, 150)
        self.items_table.setColumnWidth(5, 145)
        self.items_table.verticalHeader().setDefaultSectionSize(44)
        self.items_table.verticalHeader().setVisible(False)
        layout.addWidget(self.items_table, 3)

        # Motivo y Resumen Financiero en Vivo
        bottom_split = QHBoxLayout()
        bottom_split.setSpacing(12)

        # Panel izquierdo: Motivo y opciones
        reason_card = ui.Card()
        reason_l = QVBoxLayout(reason_card)
        reason_l.setContentsMargins(14, 12, 14, 12)
        reason_l.setSpacing(8)

        reason_l.addWidget(ui.QLabel("Motivo de la Devolución:"))
        self.cmb_reason = QComboBox()
        self.cmb_reason.addItems([
            "Devolución de cliente",
            "Producto defectuoso / garantía",
            "Cambio de modelo / herramienta",
            "Error en cobro",
            "Otro"
        ])
        self.cmb_reason.setMinimumHeight(34)
        reason_l.addWidget(self.cmb_reason)

        reason_l.addWidget(ui.QLabel("Observaciones adicionales (opcional):"))
        self.in_reason_notes = ui.QLineEdit()
        self.in_reason_notes.setPlaceholderText("Ej: Empaque abierto, cambio por otro modelo...")
        self.in_reason_notes.setMinimumHeight(34)
        reason_l.addWidget(self.in_reason_notes)

        self.chk_print_receipt = QCheckBox("🖨️ Imprimir comprobante térmico de devolución")
        self.chk_print_receipt.setChecked(False)
        reason_l.addWidget(self.chk_print_receipt)
        reason_l.addStretch()

        # Panel derecho: Resumen financiero en vivo (3 decimales)
        summary_card = ui.Card()
        summary_l = QVBoxLayout(summary_card)
        summary_l.setContentsMargins(14, 12, 14, 12)
        summary_l.setSpacing(5)

        self.lbl_sum_qty = ui.QLabel("Unidades a devolver: 0 de 0")
        self.lbl_sum_qty.setStyleSheet("font-weight: bold;")
        self.lbl_sum_sub = ui.QLabel("Subtotal devuelto: $ 0.000")
        self.lbl_sum_disc = ui.QLabel("Descuento proporcional ajustado: $ 0.000")
        self.lbl_sum_tax = ui.QLabel("Sales Tax a revertir: $ 0.000")
        self.lbl_sum_refund = ui.QLabel("TOTAL A REEMBOLSAR: $ 0.000")
        self.lbl_sum_refund.setStyleSheet("font-size: 13.5pt; font-weight: bold; color: #D97706; margin-top: 4px;")
        self.lbl_sum_remaining = ui.QLabel("Nuevo saldo del ticket: $ 0.000")
        self.lbl_sum_remaining.setObjectName("Secondary")
        self.lbl_impact_hint = ui.QLabel("")
        self.lbl_impact_hint.setWordWrap(True)
        self.lbl_impact_hint.setStyleSheet("font-size: 8.5pt; font-weight: bold; color: #0284C7; margin-top: 4px;")

        summary_l.addWidget(self.lbl_sum_qty)
        summary_l.addWidget(self.lbl_sum_sub)
        summary_l.addWidget(self.lbl_sum_disc)
        summary_l.addWidget(self.lbl_sum_tax)
        summary_l.addWidget(self.lbl_sum_refund)
        summary_l.addWidget(self.lbl_sum_remaining)
        summary_l.addWidget(self.lbl_impact_hint)

        bottom_split.addWidget(reason_card, 1)
        bottom_split.addWidget(summary_card, 1)
        layout.addLayout(bottom_split)

        scroll.setWidget(body)
        outer_layout.addWidget(scroll, 1)

        # Botones inferiores siempre visibles y accesibles
        btns = QHBoxLayout()
        btns.setSpacing(10)
        btn_cancel = ui.PrimaryButton("Cancelar")
        btn_cancel.setObjectName("Secondary")
        btn_cancel.setMinimumHeight(40)
        btn_cancel.clicked.connect(self.reject)

        self.btn_confirm_return = ui.PrimaryButton("↩️ Confirmar Devolución y Reembolso")
        self.btn_confirm_return.setMinimumHeight(40)
        self.btn_confirm_return.setStyleSheet(
            "background-color: #D97706; color: white; font-weight: bold; font-size: 11pt; padding: 8px 18px; border-radius: 6px;"
        )
        self.btn_confirm_return.setEnabled(False)
        self.btn_confirm_return.clicked.connect(self.confirm_return_action)

        btns.addStretch()
        btns.addWidget(btn_cancel)
        btns.addWidget(self.btn_confirm_return)
        outer_layout.addLayout(btns)

    def load_recent_tickets(self, query=""):
        self.cmb_recent_tickets.blockSignals(True)
        self.cmb_recent_tickets.clear()
        self.cmb_recent_tickets.addItem("-- Seleccione un ticket reciente --", "")
        sales = self.db.search_all_sales_history(query=query, status_filter="Completadas", limit=40)
        for s in sales:
            _, s_date, s_ticket, s_client, _, s_method, s_total, s_status, _, _ = s
            if s_status == "cancelada":
                continue
            label = f"{s_ticket} | {str(s_date)[:16]} | {s_client} | {s_method} | $ {float(s_total or 0.0):,.3f}"
            self.cmb_recent_tickets.addItem(label, s_ticket)
        self.cmb_recent_tickets.blockSignals(False)

    def on_recent_ticket_selected(self, idx):
        tk = self.cmb_recent_tickets.itemData(idx)
        if tk:
            self.in_ticket_search.setText(tk)
            self.load_ticket(tk)

    def search_ticket_action(self):
        q = self.in_ticket_search.text().strip()
        if not q:
            self.load_recent_tickets("")
            return
        # Intentar coincidencia directa por folio de ticket primero
        tk_data = self.db.get_sale_items_for_return(q)
        if tk_data:
            self.load_ticket(tk_data["ticket_number"])
            return
        # Si no es folio exacto, buscar por cliente / folio parcial
        self.load_recent_tickets(q)
        if self.cmb_recent_tickets.count() > 1:
            self.cmb_recent_tickets.setCurrentIndex(1)
            first_tk = self.cmb_recent_tickets.itemData(1)
            if first_tk:
                self.load_ticket(first_tk)
        else:
            QMessageBox.information(
                self,
                "Ticket No Encontrado",
                f"No se encontró ningún ticket activo que coincida con '{q}'."
            )

    def load_ticket(self, ticket_number):
        from PyQt6.QtWidgets import QSpinBox
        data = self.db.get_sale_items_for_return(ticket_number)
        if not data:
            QMessageBox.warning(self, "No Encontrado", f"El ticket '{ticket_number}' no existe en el sistema.")
            return
        if data["status"] == "cancelada":
            QMessageBox.warning(self, "Ticket Anulado", f"El ticket '{data['ticket_number']}' ya se encuentra completamente anulado.")
            return
        if not data["items"]:
            QMessageBox.warning(self, "Sin Artículos Activos", f"El ticket '{data['ticket_number']}' ya no tiene artículos pendientes por devolver.")
            return

        self.current_ticket_data = data
        self.lbl_tk_folio.setText(f"Ticket: {data['ticket_number']}")
        self.lbl_tk_fecha.setText(f"Fecha: {str(data['date'])[:19]}")
        self.lbl_tk_cliente.setText(f"Cliente: {data['cliente']}")
        self.lbl_tk_pago.setText(f"Método de Pago: {data['payment_method']}")
        self.lbl_tk_totales.setText(
            f"Subtotal: $ {data['subtotal_amount']:,.3f}  |  Tax: $ {data['tax_amount']:,.3f}  |  "
            f"Desc: $ {data['discount_applied']:,.3f}  |  Total Actual: $ {data['total_amount']:,.3f}"
        )
        if data["notes"]:
            self.lbl_tk_notes.setText(f"Historial del Ticket: {data['notes']}")
            self.lbl_tk_notes.show()
        else:
            self.lbl_tk_notes.hide()

        # Sincronizar combo si el ticket está listado
        idx = self.cmb_recent_tickets.findData(data["ticket_number"])
        if idx >= 0:
            self.cmb_recent_tickets.blockSignals(True)
            self.cmb_recent_tickets.setCurrentIndex(idx)
            self.cmb_recent_tickets.blockSignals(False)

        # Poblar tabla de artículos con QSpinBox por fila
        self.items_table.setRowCount(0)
        self._item_controls = []
        for row_idx, item in enumerate(data["items"]):
            self.items_table.insertRow(row_idx)
            it_sku = QTableWidgetItem(str(item["sku"]))
            it_sku.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it_sku.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)

            it_name = QTableWidgetItem(str(item["name"]))
            it_name.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)

            it_qty = QTableWidgetItem(str(item["quantity"]))
            it_qty.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it_qty.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)

            it_price = QTableWidgetItem(f"$ {item['price_at_sale']:,.3f}")
            it_price.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            it_price.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)

            spin = QSpinBox()
            spin.setRange(0, int(item["quantity"]))
            spin.setValue(0)
            spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
            spin.setMinimumHeight(30)
            spin.valueChanged.connect(self.recalculate_preview)

            it_ret_amt = QTableWidgetItem("$ 0.000")
            it_ret_amt.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            it_ret_amt.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)

            self.items_table.setItem(row_idx, 0, it_sku)
            self.items_table.setItem(row_idx, 1, it_name)
            self.items_table.setItem(row_idx, 2, it_qty)
            self.items_table.setItem(row_idx, 3, it_price)
            self.items_table.setCellWidget(row_idx, 4, spin)
            self.items_table.setItem(row_idx, 5, it_ret_amt)

            self._item_controls.append({
                "product_id": item["product_id"],
                "spin": spin,
                "price": float(item["price_at_sale"]),
                "row": row_idx,
            })

        self.recalculate_preview()

    def select_all_items(self):
        for ctrl in self._item_controls:
            ctrl["spin"].blockSignals(True)
            ctrl["spin"].setValue(ctrl["spin"].maximum())
            ctrl["spin"].blockSignals(False)
        self.recalculate_preview()

    def clear_selection(self):
        for ctrl in self._item_controls:
            ctrl["spin"].blockSignals(True)
            ctrl["spin"].setValue(0)
            ctrl["spin"].blockSignals(False)
        self.recalculate_preview()

    def get_selected_return_items(self):
        selected = []
        for ctrl in self._item_controls:
            rq = int(ctrl["spin"].value())
            if rq > 0:
                selected.append({"product_id": ctrl["product_id"], "return_qty": rq})
        return selected

    def recalculate_preview(self):
        if not self.current_ticket_data:
            self.btn_confirm_return.setEnabled(False)
            return

        for ctrl in self._item_controls:
            rq = int(ctrl["spin"].value())
            line_gross = rq * ctrl["price"]
            amt_item = self.items_table.item(ctrl["row"], 5)
            if amt_item:
                amt_item.setText(f"$ {line_gross:,.3f}")
                if rq > 0:
                    amt_item.setForeground(QBrush(QColor("#D97706")))
                else:
                    amt_item.setForeground(QBrush(QColor("#94A3B8")))

        selected = self.get_selected_return_items()
        ok, msg, prev = self.db.preview_return_sale_items(self.current_ticket_data["ticket_number"], selected)
        if not ok:
            self.current_preview = None
            self.btn_confirm_return.setEnabled(False)
            self.lbl_impact_hint.setText(f"⚠️ {msg}")
            return

        self.current_preview = prev
        ret_qty = int(prev.get("total_return_qty", 0))
        tot_qty = int(prev.get("total_ticket_qty", 0))
        self.lbl_sum_qty.setText(f"Unidades a devolver: {ret_qty} de {tot_qty}")
        self.lbl_sum_sub.setText(f"Subtotal neto devuelto: $ {prev.get('returned_subtotal', 0.0):,.3f}")
        self.lbl_sum_disc.setText(f"Descuento proporcional ajustado: -$ {prev.get('reversed_discount', 0.0):,.3f}")
        self.lbl_sum_tax.setText(f"Sales Tax a revertir: $ {prev.get('reversed_tax', 0.0):,.3f}")
        self.lbl_sum_refund.setText(f"TOTAL A REEMBOLSAR: $ {prev.get('refunded_total', 0.0):,.3f}")
        self.lbl_sum_remaining.setText(f"Nuevo saldo del ticket: $ {prev.get('new_sale_total', 0.0):,.3f}")

        if ret_qty <= 0:
            self.btn_confirm_return.setEnabled(False)
            self.lbl_impact_hint.setText("Indique al menos 1 unidad en la columna 'Cant. a Devolver' para calcular el reembolso.")
        else:
            self.btn_confirm_return.setEnabled(True)
            pm = prev.get("payment_method", "Efectivo")
            open_caja = self.db.get_open_caja()
            hints = []
            if prev.get("is_full_return"):
                hints.append("⚠️ Devolución total: el ticket completo pasará a estado ANULADA.")
            else:
                hints.append("📦 Devolución parcial: solo las unidades seleccionadas regresarán al inventario y lotes FIFO.")
            if pm in ("Efectivo", "Cash"):
                if open_caja:
                    hints.append("💵 Efectivo: el reembolso se descontará automáticamente del balance de la caja abierta.")
                else:
                    hints.append("⚠️ Venta en Efectivo sin caja abierta: el stock e impuestos se ajustarán; registre la salida de efectivo cuando abra caja.")
            else:
                hints.append(f"💳 Venta original en {pm}: procese la devolución por {pm} al cliente.")
            self.lbl_impact_hint.setText("\n".join(hints))

    def confirm_return_action(self):
        if not self.current_ticket_data or not self.current_preview:
            return
        selected = self.get_selected_return_items()
        if not selected:
            QMessageBox.warning(self, "Sin Selección", "Seleccione al menos 1 unidad para devolver.")
            return

        tk_num = self.current_ticket_data["ticket_number"]
        if self.parent_window and hasattr(self.parent_window, "require_admin_authorization"):
            if not self.parent_window.require_admin_authorization(f"procesar devolución del ticket {tk_num}"):
                return

        reason_base = self.cmb_reason.currentText().strip()
        extra_note = self.in_reason_notes.text().strip()
        full_reason = f"{reason_base} - {extra_note}" if extra_note else reason_base

        prev = self.current_preview
        tipo_label = "DEVOLUCIÓN TOTAL (ANULACIÓN)" if prev.get("is_full_return") else "DEVOLUCIÓN PARCIAL"
        reply = QMessageBox.question(
            self,
            "Confirmar Devolución de Productos",
            f"Tipo: {tipo_label}\n"
            f"Ticket: {tk_num}\n"
            f"Unidades a devolver: {prev['total_return_qty']} de {prev['total_ticket_qty']}\n"
            f"Subtotal devuelto: ${prev['returned_subtotal']:,.3f}\n"
            f"Sales Tax revertido: ${prev['reversed_tax']:,.3f}\n"
            f"TOTAL A REEMBOLSAR AL CLIENTE: ${prev['refunded_total']:,.3f}\n"
            f"Motivo: {full_reason}\n\n"
            "• Los productos seleccionados se reintegrarán automáticamente al stock y lotes FIFO.\n"
            "• Los impuestos y reportes financieros se ajustarán automáticamente.\n\n"
            "¿Desea confirmar la devolución?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        ok, msg, summary = self.db.return_sale_items(tk_num, selected, reason=full_reason)
        if not ok:
            QMessageBox.warning(self, "No se pudo procesar la devolución", msg)
            return

        summary["cliente"] = self.current_ticket_data.get("cliente", "Mostrador")
        summary["reason"] = full_reason
        self.last_return_summary = summary

        print_warning = ""
        if self.chk_print_receipt.isChecked():
            try:
                from ticket_printer import printer
                printer.imprimir_comprobante_devolucion_sync(summary)
            except Exception as pe:
                print_warning = f"\n\n⚠️ La devolución se guardó correctamente, pero no se pudo imprimir el comprobante:\n{pe}"

        QMessageBox.information(
            self,
            "Devolución Procesada",
            f"{msg}\n\n"
            f"Ticket: {tk_num}\n"
            f"Total reembolsado al cliente: ${summary.get('refunded_total', 0.0):,.3f}\n"
            f"Sales Tax revertido: ${summary.get('reversed_tax', 0.0):,.3f}\n"
            f"Nuevo saldo del ticket: ${summary.get('new_sale_total', 0.0):,.3f}"
            f"{print_warning}"
        )
        self.accept()


class ReturnDetailDialog(QDialog):
    """Muestra el detalle completo de un movimiento histórico de devolución y los artículos devueltos."""
    def __init__(self, db, return_row, parent=None):
        super().__init__(parent)
        self.db = db
        self.return_row = return_row
        self.parent_window = parent
        (
            self.ret_id, self.sale_id, self.ticket_number, self.return_date,
            self.return_type, self.customer_name, self.payment_method,
            self.returned_subtotal, self.reversed_discount, self.reversed_tax,
            self.refunded_total, self.reason, self.total_qty, _
        ) = return_row

        self.setWindowTitle(f"Detalle de Devolución DEV-{self.ret_id} (Ticket {self.ticket_number})")
        self.resize(760, 500)
        self.setMinimumSize(640, 420)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        hdr = QHBoxLayout()
        title = ui.QLabel(f"↩️ Devolución DEV-{self.ret_id} — Ticket {self.ticket_number}")
        title.setObjectName("Title")
        badge = ui.QLabel(f"TIPO: {str(self.return_type).upper()}")
        badge_bg = "#7C2D12" if self.return_type == "Total" else "#075985"
        badge.setStyleSheet(f"background-color: {badge_bg}; color: white; font-weight: bold; padding: 4px 10px; border-radius: 4px;")
        hdr.addWidget(title)
        hdr.addStretch()
        hdr.addWidget(badge)
        layout.addLayout(hdr)

        info_card = ui.Card()
        grid = QGridLayout(info_card)
        grid.setContentsMargins(14, 10, 14, 10)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)

        grid.addWidget(ui.QLabel(f"<b>Fecha Devolución:</b> {str(self.return_date)[:19]}"), 0, 0)
        grid.addWidget(ui.QLabel(f"<b>Cliente:</b> {self.customer_name}"), 0, 1)
        grid.addWidget(ui.QLabel(f"<b>Método Original:</b> {self.payment_method}"), 1, 0)
        grid.addWidget(ui.QLabel(f"<b>Unidades Devueltas:</b> {int(self.total_qty or 0)}"), 1, 1)
        lbl_reason = ui.QLabel(f"<b>Motivo:</b> {self.reason or '-'}")
        lbl_reason.setWordWrap(True)
        grid.addWidget(lbl_reason, 2, 0, 1, 2)
        layout.addWidget(info_card)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["SKU", "Producto Devuelto", "Cant.", "Precio Unit.", "Importe"])
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.verticalHeader().setVisible(False)
        self.table.setMinimumHeight(180)
        hdr_t = self.table.horizontalHeader()
        hdr_t.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hdr_t.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 110)
        self.table.setColumnWidth(2, 75)
        self.table.setColumnWidth(3, 120)
        self.table.setColumnWidth(4, 125)
        layout.addWidget(self.table, 1)

        items = self.db.get_sale_return_items(self.ret_id)
        for _, _, sku, name, qty, unit_p, line_t in items:
            r = self.table.rowCount()
            self.table.insertRow(r)
            vals = [
                (str(sku), Qt.AlignmentFlag.AlignCenter),
                (str(name), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                (str(qty), Qt.AlignmentFlag.AlignCenter),
                (f"$ {float(unit_p or 0.0):,.3f}", Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                (f"$ {float(line_t or 0.0):,.3f}", Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            ]
            for c_i, (txt, align) in enumerate(vals):
                it = QTableWidgetItem(txt)
                it.setTextAlignment(align)
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                self.table.setItem(r, c_i, it)

        tot_card = ui.Card()
        tot_l = QHBoxLayout(tot_card)
        tot_l.setContentsMargins(14, 10, 14, 10)
        tot_l.addWidget(ui.QLabel(f"Subtotal Devuelto: <b>$ {float(self.returned_subtotal or 0.0):,.3f}</b>"))
        tot_l.addWidget(ui.QLabel(f"Desc. Ajustado: <b>-$ {float(self.reversed_discount or 0.0):,.3f}</b>"))
        tot_l.addWidget(ui.QLabel(f"Sales Tax Rev.: <b>$ {float(self.reversed_tax or 0.0):,.3f}</b>"))
        tot_l.addStretch()
        lbl_ref = ui.QLabel(f"TOTAL REEMBOLSADO: $ {float(self.refunded_total or 0.0):,.3f}")
        lbl_ref.setStyleSheet("font-size: 12pt; font-weight: bold; color: #D97706;")
        tot_l.addWidget(lbl_ref)
        layout.addWidget(tot_card)

        btns = QHBoxLayout()
        btn_tk = ui.PrimaryButton("🧾 Ver Ticket Original")
        btn_tk.setObjectName("Secondary")
        btn_tk.clicked.connect(self.open_original_ticket)
        btn_close = ui.PrimaryButton("Cerrar")
        btn_close.clicked.connect(self.accept)
        btns.addWidget(btn_tk)
        btns.addStretch()
        btns.addWidget(btn_close)
        layout.addLayout(btns)

    def open_original_ticket(self):
        dlg = TicketDetailDialog(self.ticket_number, self.parent_window or self)
        dlg.exec()


class ReturnsReportDialog(QDialog):
    """
    Reporte Histórico de Devoluciones de Clientes (solo lectura).
    Permite consultar devoluciones del día, del mes, por rango de fechas personalizado,
    tipo (Parcial / Total) y texto, mostrando totales y el detalle individual de cada devolución.
    """
    def __init__(self, db, parent=None, initial_period="Hoy"):
        super().__init__(parent)
        self.db = db
        self.parent_window = parent
        self.current_rows = []
        self.current_summary = {}
        self.setWindowTitle("↩️ Reporte Histórico de Devoluciones")
        self.resize(1120, 680)
        self.setMinimumSize(900, 560)
        self.setStyleSheet(ui.STYLE_SHEET)
        self.setup_ui(initial_period)
        self.load_data()

    def setup_ui(self, initial_period="Hoy"):
        from PyQt6.QtCore import QDate
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        top_hdr = QHBoxLayout()
        title = ui.QLabel("↩️ Reporte Histórico de Devoluciones")
        title.setObjectName("Title")
        btn_export = ui.PrimaryButton("📊 Exportar a Excel")
        btn_export.setStyleSheet("background-color: #10B981; color: white; font-weight: bold; padding: 6px 14px; border-radius: 5px;")
        btn_export.clicked.connect(self.export_excel)
        top_hdr.addWidget(title)
        top_hdr.addStretch()
        top_hdr.addWidget(btn_export)
        layout.addLayout(top_hdr)

        # Panel de filtros en 2 filas claras (solo lectura)
        filter_card = ui.Card()
        f_vbox = QVBoxLayout(filter_card)
        f_vbox.setContentsMargins(14, 10, 14, 10)
        f_vbox.setSpacing(8)

        r1 = QHBoxLayout()
        r1.setSpacing(10)
        self.cmb_period = QComboBox()
        self.cmb_period.setMinimumHeight(32)
        self.cmb_period.addItems([
            "Devoluciones del Día (Hoy)",
            "Devoluciones del Mes",
            "Últimos 7 días",
            "Últimos 30 días",
            "Período Personalizado",
            "Todo el historial"
        ])
        period_map = {"Hoy": 0, "Mes": 1, "7d": 2, "30d": 3, "Personalizado": 4, "Todo": 5}
        self.cmb_period.setCurrentIndex(period_map.get(initial_period, 0))
        self.cmb_period.currentIndexChanged.connect(self.on_period_changed)

        today = QDate.currentDate()
        self.date_from = QDateEdit(today)
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.setMinimumHeight(32)
        self.date_from.dateChanged.connect(self.on_custom_date_changed)

        self.date_to = QDateEdit(today)
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.setMinimumHeight(32)
        self.date_to.dateChanged.connect(self.on_custom_date_changed)

        btn_apply = ui.PrimaryButton("🔎 Consultar")
        btn_apply.setMinimumHeight(32)
        btn_apply.clicked.connect(self.load_data)

        r1.addWidget(ui.QLabel("Período:"))
        r1.addWidget(self.cmb_period)
        r1.addWidget(ui.QLabel("Desde:"))
        r1.addWidget(self.date_from)
        r1.addWidget(ui.QLabel("Hasta:"))
        r1.addWidget(self.date_to)
        r1.addWidget(btn_apply)
        r1.addStretch()
        f_vbox.addLayout(r1)

        r2 = QHBoxLayout()
        r2.setSpacing(10)
        self.cmb_type = QComboBox()
        self.cmb_type.setMinimumHeight(32)
        self.cmb_type.addItems(["Todas", "Parcial", "Total"])
        self.cmb_type.currentIndexChanged.connect(self.load_data)

        self.in_search = ui.SearchField("Buscar por Ticket, Cliente, SKU, Producto o Motivo...")
        self.in_search.setMinimumHeight(32)
        self.in_search.textChanged.connect(self.load_data)

        r2.addWidget(ui.QLabel("Tipo:"))
        r2.addWidget(self.cmb_type)
        r2.addWidget(self.in_search, 1)
        f_vbox.addLayout(r2)
        layout.addWidget(filter_card)

        # Tarjeta de totales del período en cuadrícula limpia
        kpi_card = ui.Card()
        kpi_grid = QGridLayout(kpi_card)
        kpi_grid.setContentsMargins(14, 10, 14, 10)
        kpi_grid.setHorizontalSpacing(18)
        kpi_grid.setVerticalSpacing(6)

        self.lbl_kpi_count = ui.QLabel("Movimientos: 0")
        self.lbl_kpi_count.setStyleSheet("font-weight: bold; font-size: 10.5pt; color: #0284C7;")
        self.lbl_kpi_units = ui.QLabel("Piezas Devueltas: 0")
        self.lbl_kpi_units.setStyleSheet("font-weight: bold; font-size: 10.5pt; color: #7C3AED;")
        self.lbl_kpi_sub = ui.QLabel("Subtotal Devuelto: $ 0.000")
        self.lbl_kpi_sub.setStyleSheet("font-weight: bold; font-size: 10pt;")
        self.lbl_kpi_tax = ui.QLabel("Sales Tax Revertido: $ 0.000")
        self.lbl_kpi_tax.setStyleSheet("font-weight: bold; font-size: 10pt;")
        self.lbl_kpi_total = ui.QLabel("TOTAL REEMBOLSADO: $ 0.000")
        self.lbl_kpi_total.setStyleSheet("font-weight: bold; font-size: 12.5pt; color: #D97706;")

        kpi_grid.addWidget(self.lbl_kpi_count, 0, 0)
        kpi_grid.addWidget(self.lbl_kpi_units, 0, 1)
        kpi_grid.addWidget(self.lbl_kpi_total, 0, 2)
        kpi_grid.addWidget(self.lbl_kpi_sub, 1, 0)
        kpi_grid.addWidget(self.lbl_kpi_tax, 1, 1, 1, 2)
        layout.addWidget(kpi_card)

        # Tabla de movimientos individuales
        self.table = QTableWidget(0, 11)
        self.table.setHorizontalHeaderLabels([
            "Folio", "Fecha / Hora", "Ticket Orig.", "Tipo", "Cliente",
            "Método", "Piezas", "Artículos Devueltos", "Tax Rev.", "Total Reembolsado", "Acción"
        ])
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setMinimumHeight(250)
        self.table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.cellDoubleClicked.connect(self.on_row_double_clicked)

        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(0, 75)   # Folio
        self.table.setColumnWidth(1, 140)  # Fecha
        self.table.setColumnWidth(2, 125)  # Ticket
        self.table.setColumnWidth(3, 80)   # Tipo
        self.table.setColumnWidth(4, 130)  # Cliente
        self.table.setColumnWidth(5, 95)   # Método
        self.table.setColumnWidth(6, 65)   # Piezas
        self.table.setColumnWidth(7, 230)  # Artículos Devueltos
        self.table.setColumnWidth(8, 95)   # Tax Rev.
        self.table.setColumnWidth(9, 130)  # Total Reembolsado
        self.table.setColumnWidth(10, 115) # Acción
        layout.addWidget(self.table, 1)

        btn_row = QHBoxLayout()
        lbl_hint = ui.QLabel("💡 Haz doble clic en cualquier devolución o pulsa '👁️ Detalle' para ver el desglose por artículo.")
        lbl_hint.setObjectName("Secondary")
        btn_close = ui.PrimaryButton("Cerrar")
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(lbl_hint)
        btn_row.addStretch()
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)

        self._sync_dates_from_preset()

    def _sync_dates_from_preset(self):
        from PyQt6.QtCore import QDate
        idx = self.cmb_period.currentIndex()
        today = QDate.currentDate()
        is_custom = (idx == 4)
        self.date_from.blockSignals(True)
        self.date_to.blockSignals(True)
        if idx == 0:  # Hoy
            self.date_from.setDate(today)
            self.date_to.setDate(today)
        elif idx == 1:  # Este Mes
            self.date_from.setDate(QDate(today.year(), today.month(), 1))
            self.date_to.setDate(today)
        elif idx == 2:  # 7 días
            self.date_from.setDate(today.addDays(-6))
            self.date_to.setDate(today)
        elif idx == 3:  # 30 días
            self.date_from.setDate(today.addDays(-29))
            self.date_to.setDate(today)
        self.date_from.setEnabled(idx != 5)
        self.date_to.setEnabled(idx != 5)
        self.date_from.blockSignals(False)
        self.date_to.blockSignals(False)

    def on_period_changed(self):
        self._sync_dates_from_preset()
        self.load_data()

    def on_custom_date_changed(self):
        if self.cmb_period.currentIndex() != 4:
            self.cmb_period.blockSignals(True)
            self.cmb_period.setCurrentIndex(4)
            self.cmb_period.blockSignals(False)
        self.load_data()

    def load_data(self):
        idx = self.cmb_period.currentIndex()
        if idx == 5:  # Todo el historial
            s_date, e_date = None, None
        else:
            s_date = self.date_from.date().toString("yyyy-MM-dd")
            e_date = self.date_to.date().toString("yyyy-MM-dd")

        ret_type = self.cmb_type.currentText()
        q_txt = self.in_search.text().strip()
        report = self.db.get_sale_returns_report(
            start_date=s_date,
            end_date=e_date,
            return_type=ret_type,
            search_query=q_txt
        )
        self.current_rows = report["rows"]
        self.current_summary = report["summary"]

        self.lbl_kpi_count.setText(f"Movimientos: {self.current_summary['count']}")
        self.lbl_kpi_units.setText(f"Piezas Devueltas: {self.current_summary['total_units']}")
        self.lbl_kpi_sub.setText(f"Subtotal Devuelto: $ {self.current_summary['total_subtotal']:,.3f}")
        self.lbl_kpi_tax.setText(f"Sales Tax Revertido: $ {self.current_summary['total_tax']:,.3f}")
        self.lbl_kpi_total.setText(f"TOTAL REEMBOLSADO: $ {self.current_summary['total_refunded']:,.3f}")

        self.table.setRowCount(0)
        for row_data in self.current_rows:
            (
                ret_id, _, tk_num, ret_date, r_type, cust_name, pm,
                _, _, rev_tax, ref_tot, reason, tot_qty, items_sum
            ) = row_data
            r = self.table.rowCount()
            self.table.insertRow(r)

            vals = [
                (f"DEV-{ret_id}", Qt.AlignmentFlag.AlignCenter),
                (str(ret_date)[:19], Qt.AlignmentFlag.AlignCenter),
                (str(tk_num), Qt.AlignmentFlag.AlignCenter),
                (str(r_type), Qt.AlignmentFlag.AlignCenter),
                (str(cust_name), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                (str(pm), Qt.AlignmentFlag.AlignCenter),
                (str(int(tot_qty or 0)), Qt.AlignmentFlag.AlignCenter),
                (str(items_sum or reason or "-"), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                (f"$ {float(rev_tax or 0.0):,.3f}", Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                (f"$ {float(ref_tot or 0.0):,.3f}", Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            ]
            for c_i, (txt, align) in enumerate(vals):
                it = QTableWidgetItem(txt)
                it.setTextAlignment(align)
                it.setToolTip(txt)
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                if c_i == 3:
                    it.setForeground(QBrush(QColor("#EF4444" if r_type == "Total" else "#0284C7")))
                elif c_i == 9:
                    it.setForeground(QBrush(QColor("#D97706")))
                self.table.setItem(r, c_i, it)

            btn_det = ui.TableActionButton("👁️ Detalle")
            btn_det.clicked.connect(lambda checked, rd=row_data: self.open_return_detail(rd))
            self.table.setCellWidget(r, 10, btn_det)

    def on_row_double_clicked(self, row, col):
        if 0 <= row < len(self.current_rows):
            self.open_return_detail(self.current_rows[row])

    def open_return_detail(self, return_row):
        dlg = ReturnDetailDialog(self.db, return_row, parent=self.parent_window or self)
        dlg.exec()

    def export_excel(self, file_path=None):
        if not self.current_rows:
            QMessageBox.information(self, "Sin Datos", "No hay devoluciones en el período seleccionado para exportar.")
            return
        if not file_path:
            file_path, _ = QFileDialog.getSaveFileName(
                self, "Exportar Reporte de Devoluciones", f"Reporte_Devoluciones_{datetime.now().strftime('%Y%m%d')}.xlsx",
                "Excel Files (*.xlsx)"
            )
        if not file_path:
            return
        try:
            import pandas as pd
            san = MainWindow._sanitize_excel_value
            data = []
            for rd in self.current_rows:
                data.append({
                    "Folio": f"DEV-{rd[0]}",
                    "Fecha": str(rd[3])[:19],
                    "Ticket Original": san(rd[2]),
                    "Tipo": san(rd[4]),
                    "Cliente": san(rd[5]),
                    "Método Pago": san(rd[6]),
                    "Piezas": int(rd[12] or 0),
                    "Artículos": san(rd[13] or ""),
                    "Subtotal Devuelto": round(float(rd[7] or 0.0), 3),
                    "Descuento Ajustado": round(float(rd[8] or 0.0), 3),
                    "Sales Tax Revertido": round(float(rd[9] or 0.0), 3),
                    "Total Reembolsado": round(float(rd[10] or 0.0), 3),
                    "Motivo": san(rd[11] or ""),
                })
            pd.DataFrame(data).to_excel(file_path, index=False)
            QMessageBox.information(self, "Exportación Exitosa", f"Reporte de devoluciones exportado correctamente a:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo exportar el reporte:\n{e}")


if __name__ == "__main__":
    app = QApplication(sys.argv)

    # Protección de instancia única: evita dos procesos escribiendo simultáneamente de forma insegura
    app_lock = QLockFile(app_paths.get_lock_file_path())
    app_lock.setStaleLockTime(0)
    if not app_lock.tryLock(100):
        QMessageBox.warning(
            None,
            "Aplicación ya abierta",
            "Pro-Vision ERP/POS (Rios Tools) ya se encuentra en ejecución en este equipo.\n\n"
            "Para proteger la integridad de la base de datos y los cortes de caja, "
            "solo se permite una instancia abierta a la vez."
        )
        sys.exit(0)

    try:
        window = MainWindow()
        window.show()
        exit_code = app.exec()
    except RuntimeError as startup_err:
        QMessageBox.critical(
            None,
            "Error de Compatibilidad de Base de Datos",
            str(startup_err)
        )
        exit_code = 1
    finally:
        try:
            app_lock.unlock()
        except Exception:
            pass
    sys.exit(exit_code)
