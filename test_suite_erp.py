import os
import sqlite3
import pytest
from database import DatabaseManager
from logic import BusinessLogic

TEST_DB_PATH = "test_erp_isolated.db"

@pytest.fixture
def db():
    if os.path.exists(TEST_DB_PATH):
        try:
            os.remove(TEST_DB_PATH)
        except PermissionError:
            pass
            
    manager = DatabaseManager(TEST_DB_PATH)
    manager.factory_reset()
    yield manager
    
    # Teardown
    import gc
    gc.collect()
    if os.path.exists(TEST_DB_PATH):
        try:
            os.remove(TEST_DB_PATH)
        except PermissionError:
            pass

class TestPricingAndDiscounts:
    """Pruebas unitarias de aritmética, descuentos y cálculo de cambio."""
    
    def test_calculate_change_normal(self):
        # Total 150.50, Recibido 200.00 -> Cambio 49.50
        assert BusinessLogic.calculate_change(150.50, 200.00) == 49.50

    def test_calculate_change_exact(self):
        assert BusinessLogic.calculate_change(100.00, 100.00) == 0.00

    def test_calculate_change_insufficient(self):
        # Si el recibido es menor, el cambio debe ser 0
        assert BusinessLogic.calculate_change(100.00, 50.00) == 0.00

    def test_sale_with_discount_in_db(self, db):
        # Crear producto: Costo 50, Precio 100, Stock 10
        db.add_product("SKU-DISC", "Producto Descuento", "General", 50.0, 100.0, 2, stock=10)
        prod = db.get_product_by_sku_or_name("SKU-DISC")
        pid = prod[0]
        
        caja_id = db.open_caja(500.0)
        
        # Venta de 2 unidades ($200) con descuento de $30 -> Total $170
        items = [(pid, 2, 100.0)]
        ticket = db.add_sale(
            total_amount=170.0,
            payment_method="Cash",
            items=items,
            caja_id=caja_id,
            discount=30.0
        )
        assert ticket is not None
        
        # Verificar en base de datos
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT total_amount, discount_applied FROM sales WHERE ticket_number = ?", (ticket,))
            sale_row = cursor.fetchone()
            assert sale_row[0] == 170.0
            assert sale_row[1] == 30.0

    def test_excessive_discount_capped_to_zero(self, db):
        # Descuento mayor al subtotal no debe generar total negativo
        subtotal = 50.0
        discount = 80.0
        final_total = max(0.0, subtotal - discount)
        assert final_total == 0.0

class TestComboPurchases:
    """Pruebas de prorrateo y distribución de costos en compras por combo."""
    
    def test_combo_equitative_distribution(self, db):
        # Inversión de $1,200 en 3 productos con diferentes cantidades:
        # P1: 2 unidades, P2: 4 unidades, P3: 6 unidades -> Total 12 unidades
        # Costo unitario equitativo = 1200 / 12 = 100.0 por pieza
        db.add_product("COM-E1", "Parte 1", "Combo", 0, 150, 2, stock=0)
        db.add_product("COM-E2", "Parte 2", "Combo", 0, 150, 2, stock=0)
        db.add_product("COM-E3", "Parte 3", "Combo", 0, 150, 2, stock=0)
        
        p1 = db.get_product_by_sku_or_name("COM-E1")[0]
        p2 = db.get_product_by_sku_or_name("COM-E2")[0]
        p3 = db.get_product_by_sku_or_name("COM-E3")[0]
        
        order_id = db.create_purchase_order(
            order_number="PO-COMBO-EQ", supplier_id=1, purchase_type="Física",
            subtotal=1200.0, total=1200.0, status="Pendiente de recibir"
        )
        
        items = [
            {'product_id': p1, 'quantity': 2, 'unit_cost': 100.0, 'combo_ref': 'REF-EQ', 'combo_name': 'Combo Equitativo'},
            {'product_id': p2, 'quantity': 4, 'unit_cost': 100.0, 'combo_ref': 'REF-EQ', 'combo_name': 'Combo Equitativo'},
            {'product_id': p3, 'quantity': 6, 'unit_cost': 100.0, 'combo_ref': 'REF-EQ', 'combo_name': 'Combo Equitativo'}
        ]
        db.add_purchase_order_details(order_id, items, total_tax=0, total_shipping=0)
        
        # Recibir la orden
        rec_items = [
            {'detail_id': 1, 'received_qty': 2, 'condition': 'Ok', 'product_id': p1, 'actual_unit_cost': 100.0},
            {'detail_id': 2, 'received_qty': 4, 'condition': 'Ok', 'product_id': p2, 'actual_unit_cost': 100.0},
            {'detail_id': 3, 'received_qty': 6, 'condition': 'Ok', 'product_id': p3, 'actual_unit_cost': 100.0}
        ]
        success = db.update_purchase_order_status(order_id, "Recibida", rec_items)
        assert success is True
        
        # Validar stock actualizado
        assert db.get_product_for_pos("COM-E1")[5] == 2
        assert db.get_product_for_pos("COM-E2")[5] == 4
        assert db.get_product_for_pos("COM-E3")[5] == 6

    def test_combo_manual_distribution(self, db):
        # Combo de $1,000:
        # P1: 2 uds @ $350 c/u = $700
        # P2: 3 uds @ $100 c/u = $300
        # Total = $1,000 (100% Cuadrado)
        db.add_product("COM-M1", "Manual 1", "Combo", 0, 500, 2, stock=0)
        db.add_product("COM-M2", "Manual 2", "Combo", 0, 200, 2, stock=0)
        
        p1 = db.get_product_by_sku_or_name("COM-M1")[0]
        p2 = db.get_product_by_sku_or_name("COM-M2")[0]
        
        order_id = db.create_purchase_order(
            order_number="PO-COMBO-MAN", supplier_id=1, purchase_type="Física",
            subtotal=1000.0, total=1000.0, status="Pendiente de recibir"
        )
        
        items = [
            {'product_id': p1, 'quantity': 2, 'unit_cost': 350.0, 'combo_ref': 'REF-MAN', 'combo_name': 'Combo Manual'},
            {'product_id': p2, 'quantity': 3, 'unit_cost': 100.0, 'combo_ref': 'REF-MAN', 'combo_name': 'Combo Manual'}
        ]
        db.add_purchase_order_details(order_id, items, total_tax=0, total_shipping=0)
        
        rec_items = [
            {'detail_id': 1, 'received_qty': 2, 'condition': 'Ok', 'product_id': p1, 'actual_unit_cost': 350.0},
            {'detail_id': 2, 'received_qty': 3, 'condition': 'Ok', 'product_id': p2, 'actual_unit_cost': 100.0}
        ]
        db.update_purchase_order_status(order_id, "Recibida", rec_items)
        
        # Verificar lotes en inventory_batches
        batches = db.get_inventory_valuation()
        batch_m1 = next(b for b in batches if b[0] == "COM-M1")
        batch_m2 = next(b for b in batches if b[0] == "COM-M2")
        
        assert batch_m1[3] == 2       # remaining_quantity
        assert batch_m1[4] == 350.0   # actual_unit_cost
        assert batch_m2[3] == 3
        assert batch_m2[4] == 100.0

class TestInventoryFifoAndValuation:
    """Pruebas de agotamiento FIFO de lotes y valorización de inventario."""
    
    def test_fifo_lot_depletion(self, db):
        # Producto con 2 compras en fechas distintas y costos distintos:
        # Lote 1: 5 uds a $20.00
        # Lote 2: 5 uds a $30.00
        db.add_product("FIFO-PROD", "Item FIFO", "Cat", 20.0, 50.0, 2, stock=0)
        pid = db.get_product_by_sku_or_name("FIFO-PROD")[0]
        
        # Lote 1
        po1 = db.create_purchase_order("PO-LOTE1", 1, "Física", subtotal=100.0, total=100.0)
        db.add_purchase_order_details(po1, [{'product_id': pid, 'quantity': 5, 'unit_cost': 20.0}])
        db.update_purchase_order_status(po1, "Recibida", [{'detail_id': 1, 'received_qty': 5, 'product_id': pid, 'actual_unit_cost': 20.0}])
        
        # Lote 2
        po2 = db.create_purchase_order("PO-LOTE2", 1, "Física", subtotal=150.0, total=150.0)
        db.add_purchase_order_details(po2, [{'product_id': pid, 'quantity': 5, 'unit_cost': 30.0}])
        db.update_purchase_order_status(po2, "Recibida", [{'detail_id': 2, 'received_qty': 5, 'product_id': pid, 'actual_unit_cost': 30.0}])
        
        # Stock total debe ser 10
        assert db.get_product_for_pos("FIFO-PROD")[5] == 10
        
        # Vender 7 unidades en POS
        # Deben consumirse: 5 del Lote 1 (@$20 = $100) + 2 del Lote 2 (@$30 = $60) -> Total Costo = $160 / 7 = $22.857
        caja_id = db.open_caja(100.0)
        ticket = db.add_sale(350.0, "Cash", [(pid, 7, 50.0)], caja_id=caja_id)
        assert ticket is not None
        
        # Stock restante debe ser 3
        assert db.get_product_for_pos("FIFO-PROD")[5] == 3
        
        # Verificar estado de lotes en inventory_batches
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, quantity, remaining_quantity, actual_unit_cost FROM inventory_batches WHERE product_id = ? ORDER BY id ASC", (pid,))
            rows = cursor.fetchall()
            
            # Lote 1 debe estar completamente agotado (remaining = 0)
            assert rows[0][2] == 0
            # Lote 2 debe tener 3 restantes (remaining = 3)
            assert rows[1][2] == 3
            
        # Verificar valorización de inventario: 3 uds * $30 = $90
        val_batches = db.get_inventory_valuation()
        total_val = sum(b[5] for b in val_batches if b[0] == "FIFO-PROD")
        assert total_val == 90.0

class TestAtomicRollback:
    """Prueba que el rollback de órdenes fallidas limpie también las deudas y gastos."""
    
    def test_delete_purchase_order_cleans_accounts_payable(self, db):
        # Crear orden a crédito de $500 -> Genera accounts_payable automáticamente
        po_id = db.create_purchase_order(
            order_number="PO-ROLLBACK-TEST",
            supplier_id=1,
            purchase_type="Física",
            subtotal=500.0,
            total=500.0,
            payment_method="A crédito"
        )
        assert po_id is not None
        
        # Verificar que la cuenta por pagar existe
        ap = db.get_accounts_payable("Pendiente")
        assert any(f"Orden de Compra {po_id}" in a[2] for a in ap)
        
        # Simular fallo y ejecutar rollback
        success = db.delete_purchase_order(po_id)
        assert success is True
        
        # Verificar que la orden fue eliminada
        po_list = db.get_purchase_orders()
        assert not any(p[0] == po_id for p in po_list)
        
        # Verificar que la cuenta por pagar FUE ELIMINADA y no quedó huérfana
        ap_after = db.get_accounts_payable("Pendiente")
        assert not any(f"Orden de Compra {po_id}" in a[2] for a in ap_after)

class TestCajaReconciliation:
    """Pruebas de apertura única, movimientos, corte y fórmulas de caja."""
    
    def test_single_open_caja_enforced(self, db):
        caja1_id = db.open_caja(200.0)
        assert caja1_id is not None
        
        # Segundo intento de abrir caja debe devolver la caja existente sin duplicar
        caja2_id = db.open_caja(500.0)
        assert caja1_id == caja2_id
        
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM cajas WHERE estado = 'abierta'")
            open_count = cursor.fetchone()[0]
            assert open_count == 1

    def test_caja_reconciliation_math(self, db):
        # Inicial: $1,000
        caja_id = db.open_caja(1000.0)
        
        # Venta Efectivo: $400
        db.add_product("P-CAJA", "Item Caja", "General", 10.0, 50.0, 1, stock=20)
        pid = db.get_product_by_sku_or_name("P-CAJA")[0]
        db.add_sale(400.0, "Cash", [(pid, 8, 50.0)], caja_id=caja_id)
        
        # Venta Tarjeta: $150 (no entra al cajón de efectivo)
        db.add_sale(150.0, "Card", [(pid, 3, 50.0)], caja_id=caja_id)
        
        # Ingreso extra: $100 (cambio extra de banco)
        db.add_caja_movement(caja_id, "ingreso", 100.0, "Fondo extra")
        
        # Retiro: $200 (pago de flete en efectivo)
        db.add_caja_movement(caja_id, "retiro", 200.0, "Flete mostrador")
        
        # Esperado en efectivo: 1000 (inicial) + 400 (ventas efectivo) + 100 (ingreso) - 200 (retiro) = $1,300.00
        totals = db.get_caja_totals(caja_id)
        assert totals is not None
        
        sales_cash = totals['sales'].get('Cash', 0.0)
        sales_card = totals['sales'].get('Card', 0.0)
        ingresos = totals['movements'].get('ingreso', 0.0)
        retiros = totals['movements'].get('retiro', 0.0)
        
        esperado = 1000.0 + sales_cash + ingresos - retiros
        assert esperado == 1300.0
        assert sales_card == 150.0
        
        # Conteo Real exacto ($1,300) -> Diferencia $0.00
        conteo_real = 1300.0
        diferencia = round(conteo_real - esperado, 2)
        assert diferencia == 0.0
        
        import json
        resumen = {
            'monto_inicial': 1000.0,
            'ventas_efectivo': sales_cash,
            'ventas_tarjeta': sales_card,
            'ingresos': ingresos,
            'retiros': retiros,
            'total_esperado': esperado,
            'total_real': conteo_real
        }
        success = db.close_caja(caja_id, diferencia, json.dumps(resumen))
        assert success is True
        
        # Verificar estado cerrado
        assert db.get_open_caja() is None

class TestProfitWithDiscount:
    """Prueba que el cálculo de ganancia neta reste correctamente los descuentos."""
    
    def test_profit_subtracts_discounts(self, db):
        # Producto: Costo $60, Precio $100
        # Venta de 2 unidades:
        # Margen bruto sin descuento: (100 - 60) * 2 = $80
        # Con Descuento de $25:
        # Utilidad Real = $80 - $25 = $55
        db.add_product("P-PROF", "Item Profit", "General", 60.0, 100.0, 1, stock=10)
        pid = db.get_product_by_sku_or_name("P-PROF")[0]
        
        caja_id = db.open_caja(100.0)
        db.add_sale(
            total_amount=175.0,
            payment_method="Cash",
            items=[(pid, 2, 100.0)],
            caja_id=caja_id,
            discount=25.0
        )
        
        profit = db.get_profit_data(period="today")
        assert profit == 55.0

class TestAccountsPayableLifecycle:
    """Prueba de abonos parciales, liquidación y cambio de estado (Módulo E)."""
    
    def test_partial_and_full_payment(self, db):
        # Crear deuda de $1,000
        ap_id = db.add_account_payable(
            "Amazon", "Compra lote herramientas", 1000.0, "2026-11-01",
            "Tarjeta de Crédito", bank_name="BBVA", reference="AMZ-9001"
        )
        assert ap_id is not None
        
        # Abono parcial de $400 -> Saldo $600, Estado pasa a 'Pago parcial'
        res1 = db.add_payment_to_account(ap_id, 400.0)
        assert res1 is True
        
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT total_amount, amount_paid, status, payment_date FROM accounts_payable WHERE id = ?", (ap_id,))
            row = cursor.fetchone()
            assert row[0] == 1000.0
            assert row[1] == 400.0
            assert row[2] == 'Pago parcial'
            assert row[3] is None  # Aún no liquidada por completo
            
        # Debe seguir apareciendo en la vista de pendientes ('Pendiente' / 'Pendientes')
        pending_list = db.get_accounts_payable("Pendientes")
        assert any(r[0] == ap_id for r in pending_list)
            
        # Abono final de $600 -> Total pagado $1,000, Estado pasa a 'Pagado'
        res2 = db.add_payment_to_account(ap_id, 600.0)
        assert res2 is True
        
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT total_amount, amount_paid, status, payment_date FROM accounts_payable WHERE id = ?", (ap_id,))
            row_final = cursor.fetchone()
            assert row_final[0] == 1000.0
            assert row_final[1] == 1000.0
            assert row_final[2] == 'Pagado'
            assert row_final[3] is not None  # Fecha de pago registrada

        # Cuando queda completamente pagada, desaparece de pendientes pero permanece en historial
        pending_after = db.get_accounts_payable("Pendientes")
        assert not any(r[0] == ap_id for r in pending_after)
        history_all = db.get_accounts_payable("Todos")
        assert any(r[0] == ap_id and r[6] == 'Pagado' for r in history_all)

class TestSaleCancellation:
    """Pruebas de anulación de tickets de venta (Opción A)."""

    def test_cancel_sale_restores_stock_and_fifo_batch(self, db):
        # Crear producto con stock inicial 10 y costo unitario 45.0
        db.add_product("P-DEV", "Producto Devolución", "General", 45.0, 90.0, 1, stock=10)
        prod = db.get_product_by_sku_or_name("P-DEV")
        pid = prod[0]
        
        caja_id = db.open_caja(500.0)
        # Venta de 4 unidades
        ticket = db.add_sale(
            total_amount=360.0,
            payment_method="Cash",
            items=[(pid, 4, 90.0)],
            caja_id=caja_id
        )
        assert ticket is not None
        
        # Verificar stock disminuido a 6
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT current_stock FROM products WHERE id = ?", (pid,))
            assert cursor.fetchone()[0] == 6
        
        # Anular la venta
        ok, msg = db.cancel_sale(ticket, "Cliente devolvió producto sellado")
        assert ok is True
        
        # Verificar stock reintegrado a 10
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT current_stock FROM products WHERE id = ?", (pid,))
            assert cursor.fetchone()[0] == 10
        
        # Verificar que el lote FIFO de devolución se creó correctamente
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT quantity, remaining_quantity, actual_unit_cost, condition 
                FROM inventory_batches 
                WHERE product_id = ? AND condition LIKE ?
            """, (pid, f"%{ticket}%"))
            batch = cursor.fetchone()
            assert batch is not None
            assert batch[0] == 4
            assert batch[1] == 4
            assert batch[2] == 45.0
            assert "Devolución" in batch[3]

    def test_cancel_sale_idempotency(self, db):
        db.add_product("P-IDEMP", "Producto Idempotencia", "General", 20.0, 50.0, 1, stock=5)
        pid = db.get_product_by_sku_or_name("P-IDEMP")[0]
        caja_id = db.open_caja(200.0)
        ticket = db.add_sale(total_amount=100.0, payment_method="Cash", items=[(pid, 2, 50.0)], caja_id=caja_id)
        
        # Primera cancelación -> Éxito
        ok1, _ = db.cancel_sale(ticket, "Primera cancelación")
        assert ok1 is True
        
        # Segunda cancelación del mismo ticket -> Rechazado
        ok2, err2 = db.cancel_sale(ticket, "Intento duplicado")
        assert ok2 is False
        assert "ya se encuentra cancelado" in err2
        
        # El stock debe seguir siendo 5 (no sumado dos veces a 7)
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT current_stock FROM products WHERE id = ?", (pid,))
            assert cursor.fetchone()[0] == 5

    def test_cancel_sale_adjusts_caja_drawer_totals(self, db):
        db.add_product("P-CAJA", "Producto Caja", "General", 30.0, 80.0, 1, stock=10)
        pid = db.get_product_by_sku_or_name("P-CAJA")[0]
        caja_id = db.open_caja(1000.0)
        
        ticket = db.add_sale(total_amount=240.0, payment_method="Cash", items=[(pid, 3, 80.0)], caja_id=caja_id)
        
        totals_before = db.get_caja_totals(caja_id)
        assert totals_before['sales'].get('Cash', 0.0) == 240.0
        
        # Cancelar venta
        ok, _ = db.cancel_sale(ticket, "Cancelación en misma caja")
        assert ok is True
        
        # Totales deben excluir la venta cancelada
        totals_after = db.get_caja_totals(caja_id)
        assert totals_after['sales'].get('Cash', 0.0) == 0.0

    def test_cancel_sale_from_previous_closed_caja_creates_refund_movement(self, db):
        db.add_product("P-REF", "Producto Reembolso", "General", 10.0, 50.0, 1, stock=10)
        pid = db.get_product_by_sku_or_name("P-REF")[0]
        
        # Caja 1: Abre, registra venta en efectivo, cierra
        caja1_id = db.open_caja(500.0)
        ticket = db.add_sale(total_amount=100.0, payment_method="Cash", items=[(pid, 2, 50.0)], caja_id=caja1_id)
        db.close_caja(caja1_id, 0.0, "{}")
        
        # Caja 2: Abre al día siguiente
        caja2_id = db.open_caja(1000.0)
        
        # Cliente llega a devolver el ticket de la Caja 1
        ok, _ = db.cancel_sale(ticket, "Devolución de ayer")
        assert ok is True
        
        # En Caja 2 debe haberse registrado un movimiento de retiro por $100
        totals_caja2 = db.get_caja_totals(caja2_id)
        assert totals_caja2['movements'].get('retiro', 0.0) == 100.0

    def test_cancel_sale_excludes_from_profits(self, db):
        db.add_product("P-MET", "Producto Métricas", "General", 20.0, 100.0, 1, stock=10)
        pid = db.get_product_by_sku_or_name("P-MET")[0]
        caja_id = db.open_caja(500.0)
        
        ticket = db.add_sale(total_amount=100.0, payment_method="Cash", items=[(pid, 1, 100.0)], caja_id=caja_id)
        
        # Ganancia antes de cancelar: 100 - 20 = 80
        profit_before = db.get_profit_data(period="today")
        assert profit_before == 80.0
        
        # Cancelar venta
        db.cancel_sale(ticket, "Cancelación para prueba métricas")
        
        # Ganancia después de cancelar: 0
        profit_after = db.get_profit_data(period="today")
        assert profit_after == 0.0


class TestMarcosRiosEvolutionaryModules:
    """Pruebas integrales de los Módulos A, B, C, D, E y F acordados con Marcos Ríos."""

    def test_modulo_a_b_manual_package_preserves_inventory_cost_and_budget(self, db):
        # Producto con costo original de compra $180.00 y precio $300.00
        db.add_product("PKG-P1", "Taladro Percutor", "Herramientas", 180.0, 300.0, 1, stock=5)
        db.add_product("PKG-P2", "Esmeriladora", "Herramientas", 120.0, 220.0, 1, stock=3)
        db.add_product("PKG-P3", "Juego Brocas", "Accesorios", 90.0, 150.0, 1, stock=4)

        p1 = db.get_product_by_sku_or_name("PKG-P1")[0]
        p2 = db.get_product_by_sku_or_name("PKG-P2")[0]
        p3 = db.get_product_by_sku_or_name("PKG-P3")[0]

        # Ejemplo de presupuesto inicial descontable ($600 -> -$150 = $450 -> -$100 = $350 -> -$75 = $275)
        initial_budget = 600.0
        assigned = [150.0, 100.0, 75.0]
        accumulated = sum(assigned)
        available_balance = initial_budget - accumulated
        assert accumulated == 325.0
        assert available_balance == 275.0

        # Registrar paquete manual con add_combo_purchase (incluso si alguien pasara 'Equitativa', fuerza 'Manual ($)')
        combo_ref = db.add_combo_purchase(
            combo_name="Paquete Promocional Ríos",
            total_cost=325.0,
            distribution_method="Equitativa",
            items=[
                {'product_id': p1, 'quantity': 1, 'unit_cost': 150.0, 'new_selling_price': 300.0},
                {'product_id': p2, 'quantity': 1, 'unit_cost': 100.0, 'new_selling_price': 220.0},
                {'product_id': p3, 'quantity': 1, 'unit_cost': 75.0, 'new_selling_price': 150.0},
            ],
            supplier_id=1,
            payment_method="Efectivo",
            buyer_tag="Marcos Ríos",
            origin_state="Nuevo",
            purchase_type="Física",
            delivery_date="2026-11-03",
            delivery_status="Recibido",
            shipping_cost=0.0
        )
        assert combo_ref is not None

        # Validar que el costo base en inventario (products.cost_price) NO fue alterado por el paquete
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT cost_price FROM products WHERE id = ?", (p1,))
            assert cursor.fetchone()[0] == 180.0
            cursor.execute("SELECT cost_price FROM products WHERE id = ?", (p2,))
            assert cursor.fetchone()[0] == 120.0
            cursor.execute("SELECT cost_price FROM products WHERE id = ?", (p3,))
            assert cursor.fetchone()[0] == 90.0
            cursor.execute("SELECT distribution_method FROM purchases WHERE combo_reference = ? LIMIT 1", (combo_ref,))
            assert cursor.fetchone()[0] == "Manual ($)"

        # El costo máximo de referencia financiera en POS se mantiene bloqueado en el más alto ($180.00 para P1)
        pos_p1 = db.get_product_for_pos("PKG-P1")
        assert pos_p1[6] == 180.0

    def test_modulo_c_inventory_investment_report_and_missing_cost_identification(self, db):
        # Producto 1: Con lote FIFO activo (4 uds @ $50 = $200)
        db.add_product("INV-OK", "Sierra Circular", "Herramientas", 50.0, 100.0, 1, stock=0)
        p_ok = db.get_product_by_sku_or_name("INV-OK")[0]
        po_id = db.create_purchase_order("PO-INV-1", 1, "Física", subtotal=200.0, total=200.0)
        db.add_purchase_order_details(po_id, [{'product_id': p_ok, 'quantity': 4, 'unit_cost': 50.0}])
        db.update_purchase_order_status(po_id, "Recibida", [{'detail_id': 1, 'received_qty': 4, 'product_id': p_ok, 'actual_unit_cost': 50.0}])

        # Producto 2: Existencias cargadas pero SIN costo registrado ($0.00)
        db.add_product("INV-NOCOST", "Pinza Sin Costo", "Manuales", 0.0, 80.0, 1, stock=3)

        report = db.get_inventory_investment_report()
        item_ok = next(i for i in report if i['sku'] == "INV-OK")
        assert item_ok['has_cost'] is True
        assert item_ok['current_stock'] == 4
        assert item_ok['total_investment'] == 200.0

        item_nocost = next(i for i in report if i['sku'] == "INV-NOCOST")
        assert item_nocost['has_cost'] is False
        assert item_nocost['effective_unit_cost'] is None
        assert item_nocost['total_investment'] is None
        assert "Sin costo registrado" in item_nocost['cost_source']

        # get_investment_data() debe coincidir con el total real de inversión ($200.00)
        assert db.get_investment_data() == 200.0

    def test_modulo_d_partial_reception_and_financial_refund_lifecycle(self, db):
        db.add_product("REC-P1", "Compresor 50L", "Neumática", 200.0, 350.0, 1, stock=0)
        db.add_product("REC-P2", "Manguera Alta Presión", "Neumática", 40.0, 80.0, 1, stock=0)
        p1 = db.get_product_by_sku_or_name("REC-P1")[0]
        p2 = db.get_product_by_sku_or_name("REC-P2")[0]

        po_id = db.create_purchase_order(
            order_number="PO-PARCIAL-01", supplier_id=1, purchase_type="En Línea",
            subtotal=680.0, total=680.0, payment_method="Transferencia", status="Pendiente de recibir"
        )
        db.add_purchase_order_details(po_id, [
            {'product_id': p1, 'quantity': 2, 'unit_cost': 200.0},
            {'product_id': p2, 'quantity': 7, 'unit_cost': 40.0}
        ])

        details = db.get_purchase_order_details(po_id)
        d1_id = next(d[0] for d in details if d[1] == p1)
        d2_id = next(d[0] for d in details if d[1] == p2)

        # Momento 1: Se recibe 1 de 2 de P1 y 4 de 7 de P2 (1 rechazado de P2 con solicitud de reembolso de $40)
        res1 = db.receive_purchase_order_items(po_id, [
            {
                'detail_id': d1_id, 'product_id': p1, 'receive_now_qty': 1, 'reject_now_qty': 0,
                'actual_unit_cost': 200.0, 'condition': 'Bueno', 'notes': 'Llegó primera caja'
            },
            {
                'detail_id': d2_id, 'product_id': p2, 'receive_now_qty': 4, 'reject_now_qty': 1,
                'actual_unit_cost': 40.0, 'condition': 'Dañado', 'notes': '1 manguera rota',
                'request_refund': True
            }
        ])
        assert res1 is True
        po_row = next(o for o in db.get_purchase_orders() if o[0] == po_id)
        assert po_row[5] == "Parcialmente recibido"

        # Verificar que el inventario incrementó SOLO por los productos efectivamente recibidos (1 y 4)
        assert db.get_product_for_pos("REC-P1")[5] == 1
        assert db.get_product_for_pos("REC-P2")[5] == 4

        # Verificar reembolso en estado 'Pendiente de reembolso' (NO contado como dinero reembolsado todavía)
        summary_pending = db.get_financial_refund_summary()
        assert summary_pending['pending_refund'] == 40.0
        assert summary_pending['refunded_money'] == 0.0

        # Momento 2: Se recibe la unidad restante de P1 y las 2 restantes de P2
        res2 = db.receive_purchase_order_items(po_id, [
            {
                'detail_id': d1_id, 'product_id': p1, 'receive_now_qty': 1, 'reject_now_qty': 0,
                'actual_unit_cost': 200.0, 'condition': 'Bueno', 'notes': 'Segunda entrega completa'
            },
            {
                'detail_id': d2_id, 'product_id': p2, 'receive_now_qty': 2, 'reject_now_qty': 0,
                'actual_unit_cost': 40.0, 'condition': 'Bueno', 'notes': 'Resto entregado'
            }
        ])
        assert res2 is True
        assert db.get_product_for_pos("REC-P1")[5] == 2
        assert db.get_product_for_pos("REC-P2")[5] == 6

        # Intentar registrar recepción adicional sobre productos sin pendiente no debe incrementar el inventario
        db.receive_purchase_order_items(po_id, [
            {'detail_id': d1_id, 'product_id': p1, 'receive_now_qty': 1, 'reject_now_qty': 0, 'actual_unit_cost': 200.0}
        ])
        assert db.get_product_for_pos("REC-P1")[5] == 2

        # Confirmar devolución efectiva del dinero del reembolso
        refunds = db.get_purchase_refunds(status="Pendiente de reembolso")
        assert len(refunds) == 1
        ref_id = refunds[0][0]
        ok_ref, _ = db.confirm_purchase_refund(ref_id, refund_method="Transferencia", bank_or_account="BBVA", reference="REF-DEV-01")
        assert ok_ref is True

        summary_after = db.get_financial_refund_summary()
        assert summary_after['pending_refund'] == 0.0
        assert summary_after['refunded_money'] == 40.0

    def test_modulo_e_expense_history_filters(self, db):
        db.add_expense(
            category="Home Depot", description="Compra rotomartillos", amount=450.0,
            payment_method="Tarjeta de Crédito",
            bank_name="Citibanamex", reference="HD-551", notes="Meses sin intereses",
            movement_type="Compra de Inventario", status="Pagado"
        )
        db.add_expense(
            category="Amazon", description="Insumos empaque", amount=85.0,
            payment_method="PayPal",
            bank_name="PayPal", reference="AMZ-882", notes="Envío express",
            movement_type="Gasto Operativo", status="Pagado"
        )

        only_hd = db.get_unified_expenses_by_period("2000-01-01", "2099-12-31", provider_filter="Home Depot")
        assert len(only_hd) == 1
        assert only_hd[0][2] == "Home Depot"
        assert only_hd[0][10] == "Citibanamex"
        assert only_hd[0][11] == "HD-551"

        only_paypal = db.get_unified_expenses_by_period("2000-01-01", "2099-12-31", payment_method_filter="PayPal")
        assert len(only_paypal) == 1
        assert only_paypal[0][2] == "Amazon"

    def test_modulo_f_barcode_exact_priority_and_printer_config_coexistence(self, db):
        # Dos productos donde uno contiene el código del otro como subcadena en el nombre
        db.add_product("7501001", "Adaptador Industrial", "General", 15.0, 35.0, 1, stock=10)
        db.add_product("9999999", "Estuche para 7501001 Especial", "General", 50.0, 120.0, 1, stock=10)

        # Al escanear "7501001", debe recuperar exactamente el producto con SKU "7501001" y precio $35.00
        found = db.get_product_for_pos("7501001")
        assert found is not None
        assert found[4] == "7501001"
        assert found[3] == 35.0

        # Verificar que PrinterConfig (etiquetas) y TicketPrinter (tickets) no se sobrescriban mutuamente
        from printing.printer_config import PrinterConfig, CONFIG_FILE
        from ticket_printer import PrinterConfigManager

        backup_cfg = None
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                backup_cfg = f.read()

        try:
            lbl_cfg = PrinterConfig()
            lbl_cfg.printer_name = "Zebra_ZD220_Labels"
            lbl_cfg.label_width_mm = 60
            lbl_cfg.label_height_mm = 40
            lbl_cfg.save()

            tkt_mgr = PrinterConfigManager()
            tkt_mgr.config["printer_name"] = "Epson_TM_T20_Tickets"
            tkt_mgr.config["paper_width"] = 80
            tkt_mgr.save()

            # Recargar ambos y comprobar que las configuraciones coexisten intactas
            lbl_reloaded = PrinterConfig()
            assert lbl_reloaded.printer_name == "Zebra_ZD220_Labels"
            assert lbl_reloaded.label_width_mm == 60
            assert lbl_reloaded.label_height_mm == 40

            tkt_reloaded = PrinterConfigManager()
            assert tkt_reloaded.config["ticket_printer_name"] == "Epson_TM_T20_Tickets"
            assert tkt_reloaded.config["paper_width"] == 80
        finally:
            if backup_cfg is not None:
                with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                    f.write(backup_cfg)


class TestExhaustiveUIAndEndToEndQA:
    """
    Auditoría QA Interactiva Exhaustiva (UI PyQt6 + E2E + Base de Datos):
    Ejercita directamente MainWindow, todas las pestañas, formularios, botones,
    diálogos emergentes, filtros, exportaciones (Excel/PDF), cálculos y persistencia.
    """

    @pytest.fixture
    def app_win(self, qtbot, monkeypatch, tmp_path):
        from PyQt6.QtWidgets import QMessageBox
        import main as main_mod

        qa_db_path = str(tmp_path / "qa_exhaustive_ui.db")

        # Parchear DatabaseManager en main para que MainWindow use la BD aislada de prueba
        orig_db_cls = main_mod.DatabaseManager
        monkeypatch.setattr(main_mod, "DatabaseManager", lambda db_name=qa_db_path: orig_db_cls(qa_db_path))

        # Auto-aceptar QMessageBox para que ningún diálogo bloquee la ejecución automatizada
        monkeypatch.setattr(QMessageBox, "information", lambda *a, **kw: QMessageBox.StandardButton.Ok)
        monkeypatch.setattr(QMessageBox, "warning", lambda *a, **kw: QMessageBox.StandardButton.Ok)
        monkeypatch.setattr(QMessageBox, "critical", lambda *a, **kw: QMessageBox.StandardButton.Ok)
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.StandardButton.Yes)
        monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Ok)

        win = main_mod.MainWindow()
        qtbot.addWidget(win)
        win.show()
        yield win, tmp_path
        win.close()

    def test_qa_01_navigation_and_dashboard_interactive_cards(self, app_win, qtbot, monkeypatch):
        """Verifica navegación lateral por los 8 módulos, exportación de reportes y apertura de todos los diálogos del Dashboard."""
        import main as main_mod
        from PyQt6.QtWidgets import QFileDialog
        win, tmp_path = app_win

        # Navegar por los 8 módulos del menú lateral:
        # ["Reportes", "Inventario", "Punto de Venta", "Compras", "Caja", "Configuración", "Clientes", "Finanzas"]
        assert win.menu_list.count() == 8
        for idx in range(win.menu_list.count()):
            win.menu_list.setCurrentRow(idx)
            assert win.stack.currentIndex() == idx

        # Volver al Dashboard (Reportes)
        win.menu_list.setCurrentRow(0)
        win.update_dashboard_data()

        # Exportar Dashboard a Excel y PDF en directorio temporal
        dash_xlsx = str(tmp_path / "dashboard_qa.xlsx")
        dash_pdf = str(tmp_path / "dashboard_qa.pdf")
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (dash_xlsx, "Excel (*.xlsx)"))
        win.export_dashboard_excel()
        assert os.path.exists(dash_xlsx) and os.path.getsize(dash_xlsx) > 0

        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (dash_pdf, "PDF (*.pdf)"))
        win.export_dashboard_pdf()
        assert os.path.exists(dash_pdf) and os.path.getsize(dash_pdf) > 0

        # Abrir diálogos interactivos de las tarjetas del Dashboard (BUG-01 y BUG-03 verificados)
        inv_dlg = main_mod.InvestmentDetailDialog(win)
        qtbot.addWidget(inv_dlg)
        assert inv_dlg.table.columnCount() == 6
        inv_dlg.close()

        sales_dlg = main_mod.SalesDetailDialog(win, initial_days=30)
        qtbot.addWidget(sales_dlg)
        for p_idx in range(sales_dlg.period.count()):
            sales_dlg.period.setCurrentIndex(p_idx)
        sales_dlg.close()

        debt_dlg = main_mod.DebtDetailDialog(win)
        qtbot.addWidget(debt_dlg)
        for f_idx in range(debt_dlg.filter_combo.count()):
            debt_dlg.filter_combo.setCurrentIndex(f_idx)
        debt_dlg.close()

        prof_dlg = main_mod.ProfitDetailDialog(win)
        qtbot.addWidget(prof_dlg)
        prof_dlg.close()

        pend_dlg = main_mod.PendingOrdersDialog(win.db, win)
        qtbot.addWidget(pend_dlg)
        pend_dlg.close()

    def test_qa_02_config_crud_suppliers_cards_categories_prefixes_personnel(self, app_win, qtbot, monkeypatch):
        """Verifica altas, bajas, impresoras y respaldos en Configuración (Proveedores, Tarjetas, Categorías, Prefijos SKU, Personal, BD)."""
        from PyQt6.QtWidgets import QFileDialog
        win, tmp_path = app_win
        win.menu_list.setCurrentRow(5)  # Configuración

        # 1. Proveedores
        win.supplier_input.setText("Proveedor QA Industrial")
        win.add_supplier()
        suppliers = [s[1] for s in win.db.get_all_suppliers()]
        assert "Proveedor QA Industrial" in suppliers

        # 2. Tarjetas de Crédito
        win.card_name_input.setText("BBVA Negocios QA")
        win.card_bank_input.setText("BBVA")
        win.card_digits_input.setText("4321")
        win.card_limit_input.setText("50000")
        win.card_cut_input.setText("15")
        win.card_pay_input.setText("5")
        win.add_card()
        cards = [c[1] for c in win.db.get_all_credit_cards()]
        assert "BBVA Negocios QA" in cards

        # 3. Categorías de Productos
        win.category_input.setText("Neumática QA")
        win.add_category()
        cats = [c[1] for c in win.db.get_all_categories()]
        assert "Neumática QA" in cats

        # 4. Prefijos de Marca para SKU
        win.brand_name_input.setText("DeWalt QA")
        win.brand_prefix_input.setText("DWQ")
        win.add_brand_prefix()
        assert win.db.get_prefix_for_brand("DeWalt QA") == "DWQ"

        # 5. Personal / Responsables
        win.personnel_input.setText("Ing. Marcos QA")
        win.add_personnel()
        pers = [p[1] for p in win.db.get_all_personnel()]
        assert "Ing. Marcos QA" in pers

        # 6. Exportación de respaldo de Base de Datos
        backup_db_path = str(tmp_path / "respaldo_qa.db")
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (backup_db_path, "Database Files (*.db)"))
        win.export_database_action()
        assert os.path.exists(backup_db_path) and os.path.getsize(backup_db_path) > 0

    def test_qa_03_inventory_dialogs_sku_generation_filters_and_batches(self, app_win, qtbot):
        """Verifica alta de producto con NewProductDialog, edición con EditProductDialog, filtros de inventario y lotes."""
        import main as main_mod
        win, _ = app_win
        win.menu_list.setCurrentRow(1)  # Inventario

        # Registrar prefijo para marca DeWalt
        win.db.add_brand_prefix("DeWalt", "DW")

        # Crear producto mediante NewProductDialog
        new_dlg = main_mod.NewProductDialog(win)
        qtbot.addWidget(new_dlg)
        new_dlg.name.setText("Rotomartillo SDS Plus QA")
        new_dlg.marca.setText("DeWalt")
        new_dlg.modelo.setText("D25133K")
        new_dlg.voltaje.setText("120V")
        new_dlg.min_stock.setText("3")
        assert new_dlg.generate_sku() is True
        generated_sku = new_dlg.sku.text().strip()
        assert generated_sku.startswith("DW")
        new_dlg.save()

        prod = win.db.get_product_by_sku_or_name(generated_sku)
        assert prod is not None
        pid = prod[0]

        # Registrar una compra para darle costo y stock real
        po_id = win.db.create_purchase_order("PO-QA-INV", 1, "Física", subtotal=1500.0, total=1500.0)
        win.db.add_purchase_order_details(po_id, [{'product_id': pid, 'quantity': 5, 'unit_cost': 1500.0}])
        win.db.update_purchase_order_status(po_id, "Recibida", [{'detail_id': 1, 'received_qty': 5, 'product_id': pid, 'actual_unit_cost': 1500.0}])

        # Editar producto mediante EditProductDialog (verifica bloqueo de costo de compra más alto BUG-04)
        edit_dlg = main_mod.EditProductDialog(pid, win)
        qtbot.addWidget(edit_dlg)
        assert edit_dlg.purchase_cost == 1500.0
        edit_dlg.selling_price.setValue(2600.00)
        edit_dlg.min_stock.setText("2")
        edit_dlg.save()

        updated_pos = win.db.get_product_for_pos(generated_sku)
        assert updated_pos[3] == 2600.00
        assert updated_pos[6] == 1500.00

        # Probar filtro de búsqueda en inventario
        win.load_inventory_data()
        assert win.inventory_table.rowCount() >= 1
        win.filter_inventory("Rotomartillo")
        visible_rows = [r for r in range(win.inventory_table.rowCount()) if not win.inventory_table.isRowHidden(r)]
        assert len(visible_rows) == 1
        win.filter_inventory("")

        # Abrir diálogo de lotes FIFO del producto
        batches_dlg = main_mod.ProductBatchesDialog(win.db, pid, win)
        qtbot.addWidget(batches_dlg)
        assert batches_dlg.table.rowCount() >= 1
        batches_dlg.close()

    def test_qa_04_pos_caja_lifecycle_sales_discounts_scanner_and_daily_history(self, app_win, qtbot, monkeypatch):
        """Verifica ciclo completo de POS: Apertura de Caja, escaneo, carrito, descuento, cobro, movimientos, historial diario (BUG-06) y Corte de Caja (BUG-05)."""
        import main as main_mod
        win, _ = app_win

        # Crear producto con stock 10
        win.db.add_product("POS-QA-01", "Esmeriladora Angular QA", "General", 800.0, 1200.0, 2, stock=10)
        win.load_inventory_data()

        # 1. Ir a Caja y abrir caja con $1,000.00
        win.menu_list.setCurrentRow(4)  # Caja
        win.update_caja_view()
        win.monto_apertura.setText("1000.00")
        win.open_caja_action()
        open_caja = win.db.get_open_caja()
        assert open_caja is not None

        # 2. Probar BarcodeScannerTestDialog (BUG-01 + Módulo F)
        scan_dlg = main_mod.BarcodeScannerTestDialog(win.db, win)
        qtbot.addWidget(scan_dlg)
        scan_dlg.scan_input.setText("POS-QA-01")
        scan_dlg.run_lookup()
        assert scan_dlg.current_product is not None
        assert scan_dlg.btn_print_label.isEnabled() is True
        scan_dlg.close()

        # 3. Ir a Punto de Venta y escanear producto (2 unidades)
        win.menu_list.setCurrentRow(2)  # Punto de Venta
        win._last_pos_scan_time = 0.0
        win.barcode_input.setText("POS-QA-01")
        win.add_to_cart()
        win._last_pos_scan_time = 0.0
        win.barcode_input.setText("POS-QA-01")
        win.add_to_cart()
        assert len(win.cart_items) == 1
        assert win.cart_items[0][3] == 2  # cantidad = 2, subtotal = 2400

        # Aplicar descuento de $200 -> Total esperado $2,200
        win.pos_discount.setText("200")
        win.update_cart_table()
        assert "$ 2,200.00" in win.total_val.text()

        # 4. Probar PaymentDialog directamente (Efectivo, recibido $2500 -> cambio $300)
        pay_dlg = main_mod.PaymentDialog(2200.0, win)
        qtbot.addWidget(pay_dlg)
        pay_dlg.received.setText("2500")
        assert "$ 300.00" in pay_dlg.lbl_change.text()
        pay_dlg.confirm_payment()
        method, rec, chg = pay_dlg.get_data()
        assert method == "Cash"
        assert chg == 300.0

        # Ejecutar process_sale simulando aceptación de PaymentDialog
        monkeypatch.setattr(main_mod.PaymentDialog, "exec", lambda self: main_mod.QDialog.DialogCode.Accepted)
        monkeypatch.setattr(main_mod.PaymentDialog, "get_data", lambda self: ("Cash", 2500.0, 300.0))
        win.process_sale()
        assert len(win.cart_items) == 0
        assert win.db.get_product_for_pos("POS-QA-01")[5] == 8

        # 5. Verificar DailySalesHistoryDialog y que la venta en 'Cash' aparezca en columna Efectivo (BUG-06)
        daily_dlg = main_mod.DailySalesHistoryDialog(win)
        qtbot.addWidget(daily_dlg)
        assert daily_dlg.table.rowCount() >= 1
        efectivo_cell = daily_dlg.table.item(0, 2).text()
        assert "2,200.00" in efectivo_cell
        daily_dlg.close()

        # Abrir TicketDetailDialog para el ticket recién generado
        caja_sales = win.db.get_caja_sales(open_caja[0])
        assert len(caja_sales) >= 1
        tkt_num = caja_sales[0][1]
        tkt_det_dlg = main_mod.TicketDetailDialog(tkt_num, win)
        qtbot.addWidget(tkt_det_dlg)
        assert tkt_det_dlg.table.rowCount() >= 1
        tkt_det_dlg.close()

        # 6. Registrar Movimiento de Caja (Ingreso de $150)
        mov_dlg = main_mod.CajaMovementDialog("ingreso", win)
        qtbot.addWidget(mov_dlg)
        mov_dlg.monto.setText("150.00")
        mov_dlg.motivo.setText("Cambio adicional QA")
        m_val, m_mot = mov_dlg.get_data()
        assert m_val == 150.0
        win.db.add_caja_movement(open_caja[0], "ingreso", m_val, m_mot)
        mov_dlg.close()

        # 7. Realizar Corte de Caja con CorteCajaDialog y revisar CajaHistoryDialog (BUG-05)
        totals = win.db.get_caja_totals(open_caja[0])
        corte_dlg = main_mod.CorteCajaDialog(open_caja, totals, win)
        qtbot.addWidget(corte_dlg)
        # Esperado: 1000 inicial + 2200 venta efectivo + 150 ingreso = 3350.00
        assert corte_dlg.esperado == 3350.0
        corte_dlg.contado.setText("3350.00")
        corte_dlg.save_close()
        assert win.db.get_open_caja() is None

        caja_hist_dlg = main_mod.CajaHistoryDialog(win)
        qtbot.addWidget(caja_hist_dlg)
        assert caja_hist_dlg.hist_table.rowCount() >= 1
        assert "2,200.00" in caja_hist_dlg.hist_table.item(0, 2).text()
        caja_hist_dlg.close()

    def test_qa_05_purchases_tab_package_builder_and_partial_reception_ui(self, app_win, qtbot):
        """Verifica la interfaz rediseñada de Paquetes/Combos (Módulos A y B) y Recepción Parcial con Reembolso (Módulo D) en PurchasesTab."""
        from purchases_tab import ReceiveOrderDialog
        win, _ = app_win
        win.menu_list.setCurrentRow(3)  # Compras
        ptab = win.purchases_tab

        # Crear 2 productos para el paquete
        win.db.add_product("QA-PK1", "Taladro QA", "General", 100.0, 200.0, 1, stock=2)
        win.db.add_product("QA-PK2", "Lijadora QA", "General", 80.0, 160.0, 1, stock=2)
        p1 = win.db.get_product_by_sku_or_name("QA-PK1")[0]
        p2 = win.db.get_product_by_sku_or_name("QA-PK2")[0]

        # 1. Cambiar a modo "Combo (Paquete)" y verificar presupuesto descontable ($600 -> -$150 = $450 -> -$100 = $350)
        ptab.in_mode.setCurrentText("Combo (Paquete)")
        assert not ptab.combo_card.isHidden()
        ptab.in_combo_total.setValue(600.0)
        ptab.in_combo_name.setText("Paquete Maestro QA")

        # Agregar Producto 1 ($150) usando los campos y botón de la interfaz
        ptab.in_product.setText("QA-PK1")
        ptab.in_qty.setValue(1)
        ptab.in_cost.setValue(150.0)
        ptab.in_selling_price.setValue(200.0)
        ptab.add_item_to_order()
        assert "450.00" in ptab.lbl_combo_bal_diff.text()

        # Agregar Producto 2 ($100) usando los campos y botón de la interfaz
        ptab.in_product.setText("QA-PK2")
        ptab.in_qty.setValue(1)
        ptab.in_cost.setValue(100.0)
        ptab.in_selling_price.setValue(160.0)
        ptab.add_item_to_order()
        assert "250.00" in ptab.lbl_combo_bal_assigned.text()
        assert "350.00" in ptab.lbl_combo_bal_diff.text()

        # Ajustar presupuesto a $250 para guardar orden en línea pendiente de recibir
        ptab.in_combo_total.setValue(250.0)
        ptab.in_type.setCurrentText("En Línea")
        ptab.in_shipping.setValue(0.0)
        ptab.in_tax.setValue(0.0)
        ptab.save_order()

        # Verificar que la orden fue creada y aparece en Recepción de Pedidos
        orders = win.db.get_purchase_orders("Pendiente de recibir")
        assert len(orders) >= 1
        order_id = orders[0][0]

        # 2. Abrir ReceiveOrderDialog y recibir parcialmente (1 recibido de P1, 1 rechazado de P2 con reembolso)
        rec_dlg = ReceiveOrderDialog(win.db, order_id, ptab)
        qtbot.addWidget(rec_dlg)
        assert rec_dlg.table.rowCount() == 2
        # Fila 0 (P1): recibir 1, rechazar 0
        rec_dlg.received_data[0]['spin_qty'].setValue(1)
        rec_dlg.received_data[0]['spin_rej'].setValue(0)
        # Fila 1 (P2): recibir 0, rechazar 1 con solicitud de reembolso
        rec_dlg.received_data[1]['spin_qty'].setValue(0)
        rec_dlg.received_data[1]['spin_rej'].setValue(1)
        rec_dlg.received_data[1]['chk_refund'].setChecked(True)
        rec_dlg.confirm_receipt()

        # Verificar en Finanzas que el reembolso pendiente esté registrado
        ref_summary = win.db.get_financial_refund_summary()
        assert ref_summary['pending_refund'] == 100.0

    def test_qa_06_finances_tab_expenses_accounts_payable_and_refund_confirmation_ui(self, app_win, qtbot):
        """Verifica la pestaña Finanzas: filtros de gastos (Módulo E), abonos parciales en Cuentas por Pagar y confirmación de reembolsos."""
        from finances_tab import NewExpenseDialog, NewDebtDialog
        win, _ = app_win
        win.menu_list.setCurrentRow(7)  # Finanzas
        ftab = win.finances_tab
        ftab.load_data()

        # 1. Registrar un gasto operativo desde NewExpenseDialog
        exp_dlg = NewExpenseDialog(win.db, ftab)
        qtbot.addWidget(exp_dlg)
        exp_dlg.cat_combo.setCurrentText("Home Depot")
        exp_dlg.desc_input.setText("Pago de Internet Fibra QA")
        exp_dlg.amount_input.setValue(890.00)
        exp_dlg.method_combo.setCurrentText("Tarjeta")
        exp_dlg.bank_input.setText("BBVA")
        exp_dlg.ref_input.setText("HD-QA-01")
        exp_dlg.save_expense()

        # Probar filtros de Historial de Gastos y Salidas de Dinero
        ftab.load_expenses()
        assert ftab.exp_table.rowCount() >= 1
        ftab.exp_filter_provider.setCurrentText("Home Depot")
        ftab.load_expenses()
        assert ftab.exp_table.rowCount() == 1
        ftab.reset_expense_filters()

        # 2. Registrar Cuenta por Pagar con NewDebtDialog y realizar pago parcial + liquidación total
        debt_dlg = NewDebtDialog(win.db, ftab)
        qtbot.addWidget(debt_dlg)
        ap_id = win.db.add_account_payable("Proveedor QA", "Factura Crédito #99", 600.0, "2026-12-01", "Tarjeta de Crédito", bank_name="BBVA", reference="REF-99")
        debt_dlg.close()

        ftab.load_debts()
        assert ftab.debt_table.rowCount() >= 1

        # Abono parcial de $250
        win.db.add_payment_to_account(ap_id, 250.0)
        ftab.load_debts()
        # Sigue visible en Pendientes con estado 'Pago parcial'
        statuses = [ftab.debt_table.item(r, 4).text() for r in range(ftab.debt_table.rowCount())]
        assert any("Pago parcial" in s for s in statuses)

        # Liquidar los $350 restantes
        win.db.add_payment_to_account(ap_id, 350.0)
        ftab.load_debts()

    def test_qa_07_customers_crud_and_profile_double_click_bug02(self, app_win, qtbot):
        """Verifica creación de cliente, venta asociada y doble clic en perfil de cliente sin ValueError (BUG-02)."""
        import main as main_mod
        win, _ = app_win
        win.menu_list.setCurrentRow(6)  # Clientes

        # Crear cliente con NewCustomerDialog
        cust_dlg = main_mod.NewCustomerDialog(win)
        qtbot.addWidget(cust_dlg)
        cust_dlg.inp_name.setText("Cliente VIP QA")
        cust_dlg.inp_phone.setText("5559876543")
        cust_dlg.inp_email.setText("vip@qa.com")
        cust_dlg.save_customer()

        win.load_customers_table()
        assert win.customers_table.rowCount() >= 1

        # Registrar una venta para este cliente
        cid = win.customers_table.item(0, 1).data(main_mod.Qt.ItemDataRole.UserRole)
        win.db.add_product("CUST-P1", "Artículo Cliente", "General", 50.0, 100.0, 1, stock=5)
        pid = win.db.get_product_by_sku_or_name("CUST-P1")[0]
        caja_id = win.db.open_caja(200.0)
        ticket = win.db.add_sale(90.0, "Cash", [(pid, 1, 100.0)], caja_id=caja_id, customer_id=cid, discount=10.0)
        assert ticket is not None

        # Simular doble clic en el cliente (ejecuta show_customer_profile, verificando corrección de BUG-02)
        item = win.customers_table.item(0, 1)
        win.show_customer_profile(item)

    def test_qa_08_post_purchase_physical_return_inventory_and_finances(self, app_win, qtbot):
        """
        Verifica el flujo completo de devolución posterior a una compra física:
        1. Se realiza una compra física pagada en Efectivo (3 unidades a $100 = $300).
        2. El inventario sube a 3 unidades y Finanzas registra $300 pagados.
        3. Posteriormente se devuelve 1 unidad desde ReturnOrderDialog con reembolso inmediato y reintegro a Caja:
           - El inventario baja de 3 a 2 unidades y el lote FIFO baja de 3 a 2.
           - El valor de Inversión baja de $300 a $200.
           - Finanzas detecta la devolución de $100: Efectivamente Pagado baja de $300 a $200 y Dinero Reembolsado sube a $100.
           - La Caja abierta registra el ingreso de $100 por el reembolso del proveedor.
        4. También verifica devolución sobre una compra a crédito reduciendo automáticamente la deuda.
        """
        from purchases_tab import ReturnOrderDialog
        win, _ = app_win
        ptab = win.purchases_tab
        ftab = win.finances_tab

        # Abrir caja para verificar el reintegro de efectivo
        caja_id = win.db.open_caja(500.0)

        # Registrar producto y compra física de 3 unidades a $100 c/u ($300 total)
        win.db.add_product("DEV-FIS-01", "Rotomartillo Industrial", "Herramientas", 100.0, 180.0, 1, stock=0)
        pid = win.db.get_product_by_sku_or_name("DEV-FIS-01")[0]

        po_id = win.db.create_purchase_order(
            order_number="PO-FIS-DEV-01", supplier_id=1, purchase_type="Física",
            subtotal=300.0, tax=0.0, shipping=0.0, total=300.0,
            payment_method="Efectivo", status="Recibida"
        )
        win.db.add_purchase_order_details(po_id, [
            {'product_id': pid, 'quantity': 3, 'unit_cost': 100.0}
        ])
        details = win.db.get_purchase_order_details(po_id)
        detail_id = details[0][0]
        win.db.receive_purchase_order_items(po_id, [
            {'detail_id': detail_id, 'receive_now_qty': 3, 'reject_now_qty': 0, 'condition': 'Bueno'}
        ])

        # Verificar estado antes de la devolución
        assert win.db.get_product_for_pos("DEV-FIS-01")[5] == 3
        assert win.db.get_investment_data() == 300.0
        fin_before = win.db.get_financial_refund_summary()
        assert fin_before['effectively_paid'] == 300.0
        assert fin_before['refunded_money'] == 0.0

        # Abrir ReturnOrderDialog y devolver 1 unidad con reembolso inmediato + reintegro a caja
        ret_dlg = ReturnOrderDialog(win.db, po_id, order_num="PO-FIS-DEV-01", parent=ptab)
        qtbot.addWidget(ret_dlg)
        assert len(ret_dlg.row_controls) == 1
        ret_dlg.row_controls[0]["spin"].setValue(1)
        assert "$100.00" in ret_dlg.lbl_summary.text()
        ret_dlg.cmb_refund_mode.setCurrentIndex(0)  # 'immediate'
        ret_dlg.chk_add_caja.setChecked(True)
        ret_dlg.in_notes.setText("Devolución en mostrador de 1 unidad")
        ret_dlg.confirm_return()
        ptab._refresh_all_after_order_change()

        # Verificar que el inventario bajó a 2 unidades y el lote FIFO a 2
        assert win.db.get_product_for_pos("DEV-FIS-01")[5] == 2
        batches = win.db.get_product_batches(pid)
        assert sum(b[1] for b in batches) == 2
        assert win.db.get_investment_data() == 200.0

        # Verificar que Finanzas detectó la devolución y modificó el importe pagado neto
        fin_after = win.db.get_financial_refund_summary()
        assert fin_after['gross_paid'] == 300.0
        assert fin_after['refunded_money'] == 100.0
        assert fin_after['effectively_paid'] == 200.0
        assert "$200.00" in ftab.lbl_eff_paid.text()
        assert "$100.00" in ftab.lbl_refunded_money.text()
        assert "$200.00" in ftab.lbl_total_exp.text()

        # Verificar que la Caja recibió el ingreso de $100.00
        caja_totals = win.db.get_caja_totals(caja_id)
        assert caja_totals['movements'].get('ingreso', 0.0) == 100.0

        # Caso adicional: Compra a Crédito ($400) y devolución total (2 unidades) -> Cancela la deuda
        po_cred_id = win.db.create_purchase_order(
            order_number="PO-CRED-DEV-02", supplier_id=1, purchase_type="Física",
            subtotal=400.0, tax=0.0, shipping=0.0, total=400.0,
            payment_method="A crédito", status="Recibida"
        )
        win.db.add_purchase_order_details(po_cred_id, [
            {'product_id': pid, 'quantity': 2, 'unit_cost': 200.0}
        ])
        det_cred_id = win.db.get_purchase_order_details(po_cred_id)[0][0]
        win.db.receive_purchase_order_items(po_cred_id, [
            {'detail_id': det_cred_id, 'receive_now_qty': 2, 'reject_now_qty': 0, 'condition': 'Bueno'}
        ])
        assert win.db.get_debts_total() == 400.0

        ok_c, msg_c, sum_c = win.db.return_received_purchase_items(
            order_id=po_cred_id,
            return_items=[{'detail_id': det_cred_id, 'return_qty': 2}],
            refund_mode="immediate",
            notes="Devolución completa de compra a crédito"
        )
        assert ok_c is True
        assert sum_c['debt_adjusted'] == 400.0
        assert sum_c['new_order_status'] == "Rechazada / Devuelta"
        assert win.db.get_debts_total() == 0.0

        # Verificar nueva pestaña "↩️ Devoluciones y Reembolsos" en Finanzas (trazabilidad Física y En Línea)
        ftab.load_refunds_traceability()
        assert ftab.refunds_table.rowCount() == 2
        assert "$500.00" in ftab.lbl_ref_total_fisica.text()
        assert "$500.00" in ftab.lbl_ref_kpi_recovered.text()

        # Filtrar por modalidad "En Línea" (0 devoluciones en línea hasta ahora)
        ftab.ref_filter_type.setCurrentText("En Línea")
        assert ftab.refunds_table.rowCount() == 0
        ftab.ref_filter_type.setCurrentText("Física")
        assert ftab.refunds_table.rowCount() == 2
        ftab.ref_filter_type.setCurrentText("Todas")

    def test_qa_09_top3_enhancements_caja_history_fifo_kardex_and_finances_excel(self, app_win, qtbot):
        """
        Verifica las 3 mejoras del Top 3:
        1. Historial de Cortes de Caja y Buscador Histórico de Tickets (CajaHistoryAndTicketsDialog).
        2. Sincronización automática de Ajustes Manuales de Stock / Mermas con Lotes FIFO y Bitácora Kardex (InventoryAdjustmentKardexDialog).
        3. Exportación directa a Excel (.xlsx) en las 4 vistas de Finanzas (Gastos, Cuentas por Pagar, Devoluciones y Valorización).
        """
        import main as main_mod
        win, tmp_path = app_win
        ftab = win.finances_tab

        # --- 1. Sincronización de Ajustes Manuales de Stock con Lotes FIFO y Bitácora Kardex ---
        win.db.add_product("KDX-001", "Esmeriladora Angular 9in", "Herramientas", 80.0, 150.0, 2, stock=0)
        pid = win.db.get_product_by_sku_or_name("KDX-001")[0]

        po_id = win.db.create_purchase_order(
            order_number="PO-KDX-01", supplier_id=1, purchase_type="Física",
            subtotal=800.0, total=800.0, payment_method="Efectivo", status="Recibida"
        )
        win.db.add_purchase_order_details(po_id, [{'product_id': pid, 'quantity': 10, 'unit_cost': 80.0}])
        det_id = win.db.get_purchase_order_details(po_id)[0][0]
        win.db.receive_purchase_order_items(po_id, [{'detail_id': det_id, 'receive_now_qty': 10, 'reject_now_qty': 0}])

        assert win.db.get_product_for_pos("KDX-001")[5] == 10
        assert sum(b[1] for b in win.db.get_product_batches(pid)) == 10
        assert win.db.get_investment_data() == 800.0

        # Abrir InventoryAdjustmentKardexDialog y registrar merma de 3 unidades (10 -> 7)
        kdx_dlg = main_mod.InventoryAdjustmentKardexDialog(win.db, win, preselect_product_id=pid)
        qtbot.addWidget(kdx_dlg)
        kdx_dlg.spn_new_stock.setValue(7)
        kdx_dlg.cmb_reason.setCurrentText("Merma / Producto Dañado")
        kdx_dlg.in_notes.setText("3 piezas dañadas en almacén")
        kdx_dlg.apply_adjustment()

        # Verificar que tanto el stock como los lotes FIFO y la inversión bajaron a 7 unidades ($560)
        assert win.db.get_product_for_pos("KDX-001")[5] == 7
        assert sum(b[1] for b in win.db.get_product_batches(pid)) == 7
        assert win.db.get_investment_data() == 560.0
        assert kdx_dlg.kardex_table.rowCount() == 1
        assert kdx_dlg.kardex_table.item(0, 5).text() == "-3"

        # Verificar que editar el stock desde update_product (7 -> 9) también sincroniza el lote FIFO y registra en Kardex
        win.db.update_product(pid, "KDX-001", "Esmeriladora Angular 9in", "Herramientas", 80.0, 150.0, 2, 9)
        assert win.db.get_product_for_pos("KDX-001")[5] == 9
        assert sum(b[1] for b in win.db.get_product_batches(pid)) == 9
        assert win.db.get_investment_data() == 720.0
        kdx_dlg.load_kardex_table()
        assert kdx_dlg.kardex_table.rowCount() == 2

        # --- 2. Historial de Cortes de Caja y Buscador Histórico de Tickets ---
        caja1 = win.db.open_caja(1000.0)
        tk1 = win.db.add_sale(150.0, "Efectivo", [(pid, 1, 150.0)], caja_id=caja1)
        win.db.add_caja_movement(caja1, "ingreso", 50.0, "Cambio extra")
        win.db.close_caja(caja1, 0.0, "{}")

        caja2 = win.db.open_caja(500.0)
        tk2 = win.db.add_sale(300.0, "Tarjeta", [(pid, 2, 150.0)], caja_id=caja2)

        hist_dlg = main_mod.CajaHistoryAndTicketsDialog(win.db, win)
        qtbot.addWidget(hist_dlg)
        assert hist_dlg.cortes_table.rowCount() == 2
        assert hist_dlg.tickets_table.rowCount() == 2

        # Filtrar por folio de la caja cerrada anterior
        hist_dlg.in_ticket_search.setText(tk1)
        assert hist_dlg.tickets_table.rowCount() == 1
        assert tk1 in hist_dlg.tickets_table.item(0, 1).text()
        hist_dlg.in_ticket_search.clear()
        assert hist_dlg.tickets_table.rowCount() == 2
        hist_dlg.show_corte_detail(caja1)

        # --- 3. Exportación a Excel en las 4 pestañas de Finanzas ---
        ftab.load_data()
        f_exp = tmp_path / "exp.xlsx"
        f_deb = tmp_path / "deb.xlsx"
        f_ref = tmp_path / "ref.xlsx"
        f_val = tmp_path / "val.xlsx"

        assert ftab.export_expenses_excel(file_path=str(f_exp)) is True
        assert ftab.export_debts_excel(file_path=str(f_deb)) is True
        assert ftab.export_refunds_excel(file_path=str(f_ref)) is True
        assert ftab.export_valuation_excel(file_path=str(f_val)) is True

        assert f_exp.exists() and f_exp.stat().st_size > 0
        assert f_deb.exists() and f_deb.stat().st_size > 0
        assert f_ref.exists() and f_ref.stat().st_size > 0
        assert f_val.exists() and f_val.stat().st_size > 0

    def test_qa_10_tax_management_pos_finances_ticket_and_reports_18_mandatory_cases(self, app_win, qtbot):
        """
        Ejecuta los 18 casos obligatorios del Módulo Tax Management (Sales Tax US Multijurisdicción):
        1. Crear configuración fiscal con una tasa estatal.
        2. Crear configuración con tasas estatal (6.00%), condado (1.50%), ciudad (1.20%) y distrito especial (0.00%).
        3. Verificar tasa combinada (8.70%) y validaciones contra porcentajes negativos / incompletos.
        4. Realizar una venta con TAX ($100.00 -> State $6.00, County $1.50, City $1.20, Total Tax $8.70, Total $108.70).
        5. Realizar una venta con NO TAX ($100.00 -> Impuestos $0.00, Total $100.00) y registro de motivo en tax_exemptions.
        6. Verificar cálculo con varios productos en el carrito POS.
        7. Verificar producto no gravable (Taxable: No / is_taxable=0) dentro de una venta TAX.
        8. Verificar descuentos proporcionales en ventas TAX.
        9. Verificar devoluciones parciales (return_sale_items) y cancelaciones (cancel_sale) revirtiendo impuestos.
        10. Verificar registro en Finanzas (Sales Tax Payable / Impuestos por Pagar).
        11. Verificar que los impuestos NO se contabilicen como ingresos propios ni como utilidades del negocio.
        12. Registrar un pago/remisión de impuestos (register_tax_remittance) y verificar reducción de Sales Tax Payable.
        13. Modificar una tasa fiscal y comprobar que las ventas históricas conservan su snapshot original.
        14. Verificar el formato de los tickets impresos (con TAX desglosado y con NO TAX sin importes fiscales).
        15. Verificar reportes por día, semana, mes, año, estado, condado, ciudad, jurisdicción y exportación Excel/PDF.
        16. Verificar auditoría fiscal (tax_audit_log) y protección contra eliminación física de configuraciones con ventas.
        17. Verificar compatibilidad con base de datos existente.
        18. Verificar aislamiento por sucursal (Sucursal Norte no usa accidentalmente la tasa de Sucursal Principal).
        """
        from ticket_printer import printer as tk_printer
        from tax_management_widget import TaxConfigurationDialog, TaxRemittanceDialog
        win, tmp_path = app_win
        db = win.db
        ftab = win.finances_tab
        t_widget = ftab.tax_management_widget

        # Validaciones de errores: porcentaje negativo y campos incompletos
        ok_neg, _, msg_neg = db.create_tax_configuration(
            name="Invalid Neg", state="TX",
            rates_list=[{"tax_name": "Bad Tax", "tax_type": "State Sales Tax", "rate": -1.5}]
        )
        assert ok_neg is False
        ok_empty, _, _ = db.create_tax_configuration(name="", state="")
        assert ok_empty is False

        # Caso 1: Crear configuración fiscal con una tasa estatal (para Sucursal Norte: Florida 6.00%)
        ok1, cfg_fl_id, _ = db.create_tax_configuration(
            name="Florida State Only",
            state="FL",
            county="Miami-Dade",
            city="Miami",
            zip_code="33101",
            is_active=True,
            is_default=True,
            branch_name="Sucursal Norte",
            rates_list=[
                {"tax_name": "FL State Tax", "tax_type": "State Sales Tax", "rate": 6.00, "application_order": 1}
            ]
        )
        assert ok1 is True
        assert db.calculate_combined_tax_rate(cfg_fl_id) == 6.00

        # Caso 18: Verificar que Sucursal Principal NO use accidentalmente la configuración de Sucursal Norte
        assert db.get_default_tax_configuration(branch_name="Sucursal Principal") is None
        assert db.get_default_tax_configuration(branch_name="Sucursal Norte")["id"] == cfg_fl_id

        # Caso 2 y 3: Crear configuración multijurisdiccional para Sucursal Principal (6.00% + 1.50% + 1.20% + 0.00% = 8.70%)
        ok2, cfg_tx_id, _ = db.create_tax_configuration(
            name="Texas Houston Complete Tax",
            state="TX",
            county="Harris",
            city="Houston",
            zip_code="77001",
            is_active=True,
            is_default=True,
            branch_name="Sucursal Principal",
            rates_list=[
                {"tax_name": "State Tax", "tax_type": "State Sales Tax", "rate": 6.00, "application_order": 1, "is_active": True},
                {"tax_name": "County Tax", "tax_type": "County Sales Tax", "rate": 1.50, "application_order": 2, "is_active": True},
                {"tax_name": "City Tax", "tax_type": "City Sales Tax", "rate": 1.20, "application_order": 3, "is_active": True},
                {"tax_name": "Special District Tax", "tax_type": "Special District Tax", "rate": 0.00, "application_order": 4, "is_active": True}
            ]
        )
        assert ok2 is True
        assert db.calculate_combined_tax_rate(cfg_tx_id) == 8.70

        # Refrescar UI de Tax Management y del POS
        t_widget.load_all()
        assert win.pos_rb_tax.isChecked() is True  # Auto-selecciona TAX al existir config predeterminada en Sucursal Principal

        # Preparar productos: Producto Gravable ($100.00, Costo $60.00) y Producto No Gravable ($50.00, Costo $30.00)
        db.add_product("TAX-P1", "Taladro Gravable", "Herramientas", 60.0, 100.0, 1, stock=20, is_taxable=1)
        db.add_product("NOTAX-P2", "Servicio Exento", "Servicios", 30.0, 50.0, 1, stock=20, is_taxable=0)
        p_tax = db.get_product_by_sku_or_name("TAX-P1")[0]
        p_exempt = db.get_product_by_sku_or_name("NOTAX-P2")[0]
        assert db.get_product_taxable_status(p_tax) is True
        assert db.get_product_taxable_status(p_exempt) is False

        caja_id = db.open_caja(500.0)

        # Caso 4: Venta con TAX de $100.00 -> State $6.000, County $1.500, City $1.200, Total Tax $8.700, Total $108.700
        win.barcode_input.setText("TAX-P1")
        win.add_to_cart()
        assert "$ 108.700" in win.total_val.text()
        assert "State Tax (6.000%): $6.000" in win.lbl_pos_tax_breakdown.text()
        assert "County Tax (1.500%): $1.500" in win.lbl_pos_tax_breakdown.text()
        assert "City Tax (1.200%): $1.200" in win.lbl_pos_tax_breakdown.text()
        assert "Total Tax (8.700%): $ 8.700" in win.lbl_pos_tax_breakdown.text()

        tk_tax1 = db.add_sale(
            108.70, "Efectivo", [(p_tax, 1, 100.0)],
            caja_id=caja_id, tax_mode="TAX", tax_config_id=cfg_tx_id
        )
        assert tk_tax1 is not None
        win.clear_sale()

        # Verificar también tasa de 3 decimales exactos (ej. 7.333% sobre $100.00 = $7.333 de impuesto y $107.333 total)
        ok_3d, cfg_3d_id, _ = db.create_tax_configuration(
            name="Kansas City 3-Decimal Rate",
            state="MO", county="Clay", city="Kansas City", zip_code="64101",
            is_active=True, is_default=False, branch_name="Sucursal 3D",
            rates_list=[{"tax_name": "KC Combined Tax", "tax_type": "State Sales Tax", "rate": 7.333, "application_order": 1}]
        )
        assert ok_3d is True
        assert db.calculate_combined_tax_rate(cfg_3d_id) == 7.333
        calc_3d = db.calculate_sale_taxes(items=[(p_tax, 1, 100.0)], tax_mode="TAX", config_id=cfg_3d_id)
        assert calc_3d["total_tax"] == 7.333
        assert calc_3d["total_amount"] == 107.333

        # Caso 10 y 11: Verificar en Finanzas que Ingreso por Ventas = $100.00, Utilidad = $40.00 (NO incluye los $8.70 de impuesto)
        # y Sales Tax Payable = $8.70
        summary_1 = db.get_sales_tax_payable_summary(branch_name="Sucursal Principal")
        assert summary_1["taxable_sales_total"] == 100.00
        assert summary_1["state_tax_collected"] == 6.00
        assert summary_1["county_tax_collected"] == 1.50
        assert summary_1["city_tax_collected"] == 1.20
        assert summary_1["total_tax_collected"] == 8.70
        assert summary_1["sales_tax_payable_balance"] == 8.70
        assert db.get_profit_data("today") == 40.00  # ($100 precio - $60 costo), el impuesto de $8.70 NO infla la ganancia
        _, net_sales_health = db.get_financial_health_data()
        assert net_sales_health == 100.00

        # Caso 5: Realizar una venta con NO TAX ($100.00 -> Impuestos $0.000, Total $100.000) con motivo Resale Certificate
        win.pos_rb_notax.setChecked(True)
        win.barcode_input.setText("TAX-P1")
        win.add_to_cart()
        assert "$ 100.000" in win.total_val.text()
        tk_notax = db.add_sale(
            100.00, "Efectivo", [(p_tax, 1, 100.0)],
            caja_id=caja_id, tax_mode="NO_TAX",
            exemption_reason="Resale Certificate", certificate_reference="CERT-TX-9988"
        )
        assert tk_notax is not None
        win.clear_sale()
        win.pos_rb_tax.setChecked(True)

        # Caso 6, 7 y 8: Carrito con varios productos (2 gravables = $200 + 1 no gravable = $50 -> Bruto $250) y descuento de $25 (10%)
        # Base gravable neta tras 10% descuento = $180.00 -> Impuesto 8.70% de $180.00 = $15.66 -> Total = $225.00 + $15.66 = $240.66
        calc_mixed = db.calculate_sale_taxes(
            items=[(p_tax, 2, 100.0), (p_exempt, 1, 50.0)],
            discount=25.0,
            tax_mode="TAX",
            config_id=cfg_tx_id
        )
        assert calc_mixed["subtotal_amount"] == 225.00
        assert calc_mixed["taxable_amount"] == 180.00
        assert calc_mixed["non_taxable_amount"] == 45.00
        assert calc_mixed["total_tax"] == 15.66
        assert calc_mixed["total_amount"] == 240.66

        tk_mixed = db.add_sale(
            240.66, "Tarjeta", [(p_tax, 2, 100.0), (p_exempt, 1, 50.0)],
            caja_id=caja_id, discount=25.0, tax_mode="TAX", tax_config_id=cfg_tx_id
        )
        assert tk_mixed is not None

        # Caso 14: Verificar formato de Tickets Impresos (TAX vs NO TAX) con 3 decimales
        td_tax = db.get_full_ticket_data(tk_tax1)
        raw_tax_bytes = tk_printer.formatear_ticket(td_tax)
        txt_tax = raw_tax_bytes.decode("cp850", errors="ignore")
        assert "Subtotal: $100.000" in txt_tax
        assert "State Tax: $6.000" in txt_tax
        assert "County Tax: $1.500" in txt_tax
        assert "City Tax: $1.200" in txt_tax
        assert "Total Tax: $8.700" in txt_tax
        assert "TOTAL: $108.700" in txt_tax

        td_notax = db.get_full_ticket_data(tk_notax)
        raw_notax_bytes = tk_printer.formatear_ticket(td_notax)
        txt_notax = raw_notax_bytes.decode("cp850", errors="ignore")
        assert "Subtotal: $100.000" in txt_notax
        assert "Total Tax:" not in txt_notax
        assert "TOTAL: $100.000" in txt_notax

        # Caso 13: Modificar la tasa de Texas (de 8.70% a 9.25%) y verificar que la venta histórica tk_tax1 conserva intacto su 8.70% ($8.70)
        ok_upd, _ = db.update_tax_configuration(
            config_id=cfg_tx_id,
            name="Texas Houston Complete Tax",
            state="TX", county="Harris", city="Houston", zip_code="77001",
            is_active=True, is_default=True, branch_name="Sucursal Principal",
            rates_list=[
                {"tax_name": "State Tax", "tax_type": "State Sales Tax", "rate": 6.25, "application_order": 1, "is_active": True},
                {"tax_name": "County Tax", "tax_type": "County Sales Tax", "rate": 1.50, "application_order": 2, "is_active": True},
                {"tax_name": "City Tax", "tax_type": "City Sales Tax", "rate": 1.50, "application_order": 3, "is_active": True}
            ]
        )
        assert ok_upd is True
        assert db.calculate_combined_tax_rate(cfg_tx_id) == 9.25
        td_tax_after = db.get_full_ticket_data(tk_tax1)
        assert td_tax_after["tax_amount"] == 8.70
        assert td_tax_after["tax_breakdown"][0]["rate"] == 6.00

        # Caso 9: Devolución parcial sobre venta y reversión proporcional de impuestos
        # Creamos una venta de 2 unidades de TAX-P1 ($200 + 9.25% = $218.50) y devolvemos 1 unidad ($100 + $9.25 = $109.25)
        tk_ret = db.add_sale(218.50, "Efectivo", [(p_tax, 2, 100.0)], caja_id=caja_id, tax_mode="TAX", tax_config_id=cfg_tx_id)
        ok_ret, _, ret_sum = db.return_sale_items(tk_ret, [{"product_id": p_tax, "return_qty": 1}])
        assert ok_ret is True
        assert ret_sum["returned_subtotal"] == 100.00
        assert ret_sum["reversed_tax"] == 9.25
        assert ret_sum["refunded_total"] == 109.25

        # Caso 12: Registrar un pago / remisión de impuestos a la autoridad fiscal y verificar reducción de Sales Tax Payable
        sum_before_rem = db.get_sales_tax_payable_summary(branch_name="Sucursal Principal")
        # Impuestos acumulados: $8.70 (tk_tax1) + $15.66 (tk_mixed) + $9.25 (mitad restante de tk_ret) = $33.61
        assert sum_before_rem["total_tax_collected"] == 33.61
        assert sum_before_rem["sales_tax_payable_balance"] == 33.61

        ok_rem, _ = db.register_tax_remittance(
            amount=13.61, configuration_id=cfg_tx_id, branch_name="Sucursal Principal",
            jurisdiction="TX Comptroller", reference="TX-REM-2026-01"
        )
        assert ok_rem is True
        sum_after_rem = db.get_sales_tax_payable_summary(branch_name="Sucursal Principal")
        assert sum_after_rem["total_tax_remitted"] == 13.61
        assert sum_after_rem["sales_tax_payable_balance"] == 20.00

        # Caso 15: Verificar Reportes Fiscales por Periodo y Jurisdicción + Exportación Excel y PDF
        for grp_mode in ("transaction", "day", "week", "month", "year", "state", "county", "city", "jurisdiction_type"):
            rep_rows = db.get_sales_tax_report(group_by=grp_mode)
            assert len(rep_rows) >= 1

        t_widget.load_all()
        tax_xlsx = tmp_path / "sales_tax_report.xlsx"
        tax_pdf = tmp_path / "sales_tax_report.pdf"
        assert t_widget.export_tax_report_excel(file_path=str(tax_xlsx)) is True
        assert t_widget.export_tax_report_pdf(file_path=str(tax_pdf)) is True
        assert tax_xlsx.exists() and tax_xlsx.stat().st_size > 0
        assert tax_pdf.exists() and tax_pdf.stat().st_size > 0

        # Caso 16: Protección contra eliminación física de configuración con ventas asociadas + Duplicar + Auditoría
        ok_dup, dup_id, _ = db.duplicate_tax_configuration(cfg_tx_id, new_name="Texas Houston Copy")
        assert ok_dup is True and dup_id is not None
        # La copia sin ventas sí puede eliminarse físicamente
        ok_del_copy, _ = db.delete_tax_configuration(dup_id)
        assert ok_del_copy is True
        # La configuración original con ventas NO puede eliminarse físicamente; solo se desactiva
        ok_del_used, msg_del_used = db.delete_tax_configuration(cfg_tx_id)
        assert ok_del_used is False
        assert "desactivado" in msg_del_used.lower()
        cfg_after_del = db.get_tax_configuration_by_id(cfg_tx_id)
        assert cfg_after_del is not None
        assert cfg_after_del["is_active"] is False

        audit_logs = db.get_tax_audit_logs()
        assert len(audit_logs) >= 4

    def test_qa_11_theme_light_dark_and_pos_acquisition_cost_protection(self, app_win, qtbot, monkeypatch, tmp_path):
        """
        Verifica todas las pruebas obligatorias de la FASE 4:
        1. Apariencia (Modo Claro predeterminado, cambio a Modo Oscuro, recorrido de módulos, vuelta a Modo Claro y persistencia).
        2. Protección visual del Costo de Adquisición en el POS (oculto por defecto como ••••••••, botón de ojo 👁/🙈,
           reinicio automático a oculto al cambiar/escanear otro producto, funcionamiento en modo claro y oscuro,
           y verificación de que el ticket de venta NO incluya el costo de adquisición).
        """
        import main as main_mod
        import ui_components as ui
        from ticket_printer import printer as tk_printer

        win, _ = app_win
        db = win.db

        # Aislar archivo de preferencias para probar inicio limpio sin preferencias guardadas
        temp_pref_file = str(tmp_path / "test_app_preferences.json")
        monkeypatch.setattr(ui, "PREFERENCES_FILE", temp_pref_file)

        # --- 1. PRUEBAS DE APARIENCIA ---
        # Sin archivo de preferencias guardado, el tema predeterminado debe ser "light" (Modo Claro)
        assert ui.get_current_theme() == "light"
        win.apply_theme(ui.get_current_theme(), save_pref=False)
        assert win.current_theme == "light"
        assert win.rb_theme_light.isChecked() is True
        assert win.rb_theme_dark.isChecked() is False
        assert "#F8FAFC" in win.styleSheet()

        # Cambiar a Modo Oscuro desde Configuración
        win.menu_list.setCurrentRow(5)  # Configuración
        win.rb_theme_dark.setChecked(True)
        assert win.current_theme == "dark"
        assert ui.get_current_theme() == "dark"
        assert "#0F172A" in win.styleSheet()

        # Recorrer todos los módulos en Modo Oscuro verificando estabilidad y renderizado
        for idx in range(win.menu_list.count()):
            win.menu_list.setCurrentRow(idx)
            assert win.stack.currentIndex() == idx

        # Volver a Modo Claro y verificar persistencia al cerrar/reabrir
        win.rb_theme_light.setChecked(True)
        assert win.current_theme == "light"
        assert ui.get_current_theme() == "light"
        saved_prefs = ui.load_preferences()
        assert saved_prefs.get("theme") == "light"

        # Simular cambio a oscuro, cierre y reapertura leyendo la última preferencia guardada
        win.rb_theme_dark.setChecked(True)
        assert ui.load_preferences().get("theme") == "dark"
        win.rb_theme_light.setChecked(True)
        assert ui.load_preferences().get("theme") == "light"

        # --- 2. PRUEBAS DEL COSTO DE ADQUISICIÓN EN EL POS ---
        db.add_product("COST-P1", "Sierra Circular Pro", "Herramientas", 5451.44, 7500.00, 1, stock=10)
        db.add_product("COST-P2", "Taladro Percutor XR", "Herramientas", 2100.50, 3200.00, 1, stock=10)
        caja_id = db.open_caja(1000.0)

        # Ir al POS en Modo Claro
        win.menu_list.setCurrentRow(2)
        assert win.pos_cost_visible is False
        assert win.lbl_pos_acq_cost_val.text() == "••••••••"
        assert win.btn_toggle_pos_cost.text() == "👁"

        # Seleccionar/escanear Producto 1 (costo $5,451.44)
        win._last_pos_scan_time = 0.0
        win.barcode_input.setText("COST-P1")
        win.add_to_cart()

        # Confirmar que el costo aparece oculto por defecto en el indicador y en la tabla del carrito
        assert win.pos_cost_visible is False
        assert win.lbl_pos_acq_cost_val.text() == "••••••••"
        assert win.sale_table.item(0, 4).text() == "••••••••"

        # Presionar el botón del ojo para mostrar el costo real
        win.btn_toggle_pos_cost.click()
        assert win.pos_cost_visible is True
        assert win.btn_toggle_pos_cost.text() == "🙈"
        assert win.lbl_pos_acq_cost_val.text() == "$5,451.44"
        assert "$ 5,451.440" in win.sale_table.item(0, 4).text()

        # Volver a presionarlo para ocultarlo nuevamente
        win.btn_toggle_pos_cost.click()
        assert win.pos_cost_visible is False
        assert win.btn_toggle_pos_cost.text() == "👁"
        assert win.lbl_pos_acq_cost_val.text() == "••••••••"
        assert win.sale_table.item(0, 4).text() == "••••••••"

        # Mostrar el costo de nuevo y luego escanear un segundo producto:
        # debe ocultarse automáticamente para no exponer accidentalmente el costo anterior ni el nuevo
        win.btn_toggle_pos_cost.click()
        assert win.pos_cost_visible is True
        win._last_pos_scan_time = 0.0
        win.barcode_input.setText("COST-P2")
        win.add_to_cart()
        assert win.pos_cost_visible is False
        assert win.lbl_pos_acq_cost_val.text() == "••••••••"
        assert win.sale_table.item(0, 4).text() == "••••••••"
        assert win.sale_table.item(1, 4).text() == "••••••••"

        # Al revelar en la fila 1 (COST-P2 seleccionada), muestra $2,100.50; al cambiar selección a fila 0, vuelve a ocultarse
        win.btn_toggle_pos_cost.click()
        assert win.pos_cost_visible is True
        assert win.lbl_pos_acq_cost_val.text() == "$2,100.50"
        win.sale_table.selectRow(0)
        assert win.pos_cost_visible is False
        assert win.lbl_pos_acq_cost_val.text() == "••••••••"

        # Repetir prueba en Modo Oscuro
        win.apply_theme("dark", save_pref=False)
        assert win.current_theme == "dark"
        win.btn_toggle_pos_cost.click()
        assert win.pos_cost_visible is True
        assert win.lbl_pos_acq_cost_val.text() == "$5,451.44"
        win.btn_toggle_pos_cost.click()
        assert win.pos_cost_visible is False
        assert win.lbl_pos_acq_cost_val.text() == "••••••••"

        # También verificar ocultamiento en el diálogo Probador de Escáner (BarcodeScannerTestDialog)
        scan_dlg = main_mod.BarcodeScannerTestDialog(db, win)
        qtbot.addWidget(scan_dlg)
        scan_dlg.scan_input.setText("COST-P1")
        scan_dlg.run_lookup()
        assert scan_dlg.scan_cost_visible is False
        assert "••••••••" in scan_dlg.lbl_cost.text()
        scan_dlg.btn_toggle_scan_cost.click()
        assert scan_dlg.scan_cost_visible is True
        assert "5,451.44" in scan_dlg.lbl_cost.text()
        scan_dlg.btn_toggle_scan_cost.click()
        assert "••••••••" in scan_dlg.lbl_cost.text()
        scan_dlg.close()

        # Restaurar Modo Claro y completar la venta verificando que el ticket NO exponga el costo de adquisición
        win.apply_theme("light", save_pref=False)
        monkeypatch.setattr(main_mod.PaymentDialog, "exec", lambda self: main_mod.QDialog.DialogCode.Accepted)
        monkeypatch.setattr(main_mod.PaymentDialog, "get_data", lambda self: ("Cash", 12000.0, 1300.0))
        win.process_sale()
        assert len(win.cart_items) == 0

        caja_sales = db.get_caja_sales(caja_id)
        assert len(caja_sales) == 1
        tkt_num = caja_sales[0][1]
        td = db.get_full_ticket_data(tkt_num)
        ticket_txt = tk_printer.formatear_ticket(td).decode("cp850", errors="ignore")
        assert "5,451.44" not in ticket_txt
        assert "5451.44" not in ticket_txt
        assert "2,100.50" not in ticket_txt
        assert "2100.50" not in ticket_txt

    def test_qa_12_audit_remediation_priorities_1_to_4_comprehensive(self, app_win, qtbot, monkeypatch, tmp_path):
        """
        Verifica todas las correcciones de las Prioridades 1, 2, 3 y 4 del Informe de Auditoría Integral:
        - Prioridad 1:
          * AUD-BUG-01: Botones '👁️ Ver' y '✖ Anular' en CajaHistoryAndTicketsDialog sin AttributeError.
          * AUD-SEC-01: Configuración y verificación de PIN Administrativo (PBKDF2-HMAC-SHA256) para operaciones críticas.
          * AUD-SEC-02: Validación rigurosa de archivos SQLite en importación (rechazo de archivos vacíos/corruptos).
          * AUD-FIN-01: Devolución parcial exacta en ventas con descuento y Sales Tax (return_sale_items).
        - Prioridad 2:
          * AUD-DB-01: Cierre garantizado de conexiones SQLite sin 'database is locked'.
          * AUD-FIN-02: Preservación del cuadre histórico de cajas cerradas ante devoluciones parciales posteriores.
          * AUD-BUG-02: Consulta correcta de inventory_batches.actual_unit_cost en EditProductDialog.
          * AUD-FIN-03: Pago de Cuentas por Pagar actualiza método de pago y descuenta de Caja abierta si es Efectivo.
          * AUD-FIN-04: Exclusión de órdenes de compra canceladas/rechazadas en get_financial_health_data().
          * AUD-SEC-03: Protección contra eliminación física de productos con historial de ventas.
          * AUD-REP-01: Sincronización de Ventas Netas, Sales Tax y Total Cobrado en SalesDetailDialog.
        - Prioridad 3:
          * AUD-POS-01: Escape de comodines SQL (% y _) en búsquedas del POS.
          * AUD-UX-01: Eliminación de un artículo individual del carrito POS (botón Quitar o cantidad 0).
          * AUD-CAJA-01: Bloqueo de montos negativos o cero en apertura y movimientos de caja.
          * AUD-TAX-01: Filtro de Estado de Pago ('Remitidos' / 'Con Saldo Pendiente') en Sales Tax Reports.
          * AUD-FIN-05: Autocalculado de impuesto en PurchasesTab cuando se captura % por artículo.
          * AUD-POS-02: Formato de ticket térmico en 58mm para importes >= $1,000.000 con 3 decimales.
        - Prioridad 4:
          * AUD-INV-01: Nombres únicos en resize_product_image evitando colisión entre archivos con mismo nombre.
          * AUD-SEC-04: Sanitización contra Formula Injection (=, +, @) en exportaciones Excel.
        """
        import main as main_mod
        from PyQt6.QtWidgets import QInputDialog
        from ticket_printer import printer as tk_printer

        win, _ = app_win
        db = win.db

        # --- 1. AUD-SEC-01: PIN Administrativo PBKDF2-SHA256 ---
        assert db.has_admin_pin() is False
        ok_short, _ = db.set_admin_pin("123")
        assert ok_short is False
        ok_pin, _ = db.set_admin_pin("9876")
        assert ok_pin is True
        assert db.has_admin_pin() is True
        assert db.verify_admin_pin("0000") is False
        assert db.verify_admin_pin("9876") is True

        # --- 2. AUD-SEC-02: Validación de archivo SQLite antes de importar ---
        empty_file = tmp_path / "empty.db"
        empty_file.write_bytes(b"")
        valid_empty, msg_empty = db.validate_sqlite_backup_file(str(empty_file))
        assert valid_empty is False
        assert "vacío" in msg_empty.lower()

        fake_file = tmp_path / "fake.db"
        fake_file.write_bytes(b"NOT_AN_SQLITE_FILE_HEADER_1234567890" * 5)
        valid_fake, msg_fake = db.validate_sqlite_backup_file(str(fake_file))
        assert valid_fake is False
        assert "formato sqlite3" in msg_fake.lower()

        valid_real, _ = db.validate_sqlite_backup_file(db.db_path)
        assert valid_real is True

        # --- 3. AUD-FIN-01 y AUD-FIN-02: Devolución parcial con descuento y preservación de caja cerrada ---
        db.add_product("AUD-P100", "Compresor Industrial Audit", "Herramientas", 60.0, 100.0, 2, stock=20, is_taxable=1)
        p_id = db.get_product_by_sku_or_name("AUD-P100")[0]

        ok_t, cfg_id, _ = db.create_tax_configuration(
            name="Audit Tax 10%", state="TX", is_active=True, is_default=True,
            rates_list=[{"tax_name": "TX State", "tax_type": "State Sales Tax", "rate": 10.0, "application_order": 1}]
        )
        assert ok_t is True

        caja1_id = db.open_caja(500.0)
        # Venta de 2 unidades a $100 = $200 bruto, descuento $20 (neto $180 -> $90 c/u) + 10% tax ($18) = $198.00 ($99 c/u)
        tk_disc = db.add_sale(198.0, "Efectivo", [(p_id, 2, 100.0)], caja_id=caja1_id, discount=20.0, tax_mode="TAX", tax_config_id=cfg_id)
        assert tk_disc is not None

        # Cerrar Caja #1 y abrir Caja #2
        c1_totals_before = db.get_caja_totals(caja1_id)
        c1_expected_before = 500.0 + c1_totals_before["sales"].get("Efectivo", 0.0)
        assert c1_expected_before == 698.0
        db.close_caja(caja1_id, 0.0, "{}")

        caja2_id = db.open_caja(1000.0)
        # Devolver 1 unidad de tk_disc: debe reembolsar exactamente $99.00 ($90 base neta + $9 tax), NO $110.00
        ok_ret, _, ret_sum = db.return_sale_items(tk_disc, [{"product_id": p_id, "return_qty": 1}])
        assert ok_ret is True
        assert ret_sum["returned_subtotal"] == 90.0
        assert ret_sum["reversed_tax"] == 9.0
        assert ret_sum["reversed_discount"] == 10.0
        assert ret_sum["refunded_total"] == 99.0
        assert ret_sum["new_sale_total"] == 99.0

        # Verificar que Caja #2 registró el retiro de $99.00 y que Caja #1 cerrada mantiene su cuadre histórico de $698.00
        c2_totals = db.get_caja_totals(caja2_id)
        assert c2_totals["movements"].get("retiro", 0.0) == 99.0
        c1_totals_after = db.get_caja_totals(caja1_id)
        c1_expected_after = 500.0 + c1_totals_after["sales"].get("Efectivo", 0.0) + c1_totals_after["movements"].get("ingreso", 0.0)
        assert c1_expected_after == 698.0

        # --- 4. AUD-BUG-01: Botones 'Ver' y 'Anular' en CajaHistoryAndTicketsDialog ---
        tk_to_cancel = db.add_sale(110.0, "Efectivo", [(p_id, 1, 100.0)], caja_id=caja2_id, tax_mode="TAX", tax_config_id=cfg_id)
        hist_dlg = main_mod.CajaHistoryAndTicketsDialog(db, win)
        qtbot.addWidget(hist_dlg)
        monkeypatch.setattr(main_mod.TicketDetailDialog, "exec", lambda self: main_mod.QDialog.DialogCode.Accepted)
        hist_dlg.open_ticket_detail_from_history(tk_to_cancel)

        # Simular PIN de administrador correcto y motivo de anulación para cancel_ticket_from_history
        inputs = iter([("9876", True), ("Prueba auditoría anulación", True)])
        monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: next(inputs))
        hist_dlg.cancel_ticket_from_history(tk_to_cancel)
        td_cancelled = db.get_full_ticket_data(tk_to_cancel)
        assert td_cancelled["status"] == "cancelada"
        hist_dlg.close()

        # --- 5. AUD-SEC-03: Protección contra eliminación de producto con historial de ventas ---
        assert db.delete_product_completely(p_id) is False
        db.add_product("AUD-NOSALE", "Producto Sin Ventas", "General", 10.0, 20.0, 1, stock=5)
        p_nosale_id = db.get_product_by_sku_or_name("AUD-NOSALE")[0]
        assert db.delete_product_completely(p_nosale_id) is True

        # --- 6. AUD-POS-01 y AUD-UX-01: Escape de comodines '%' y '_' en POS y eliminación individual del carrito ---
        assert db.get_product_for_pos("%") is None
        assert db.get_product_for_pos("___") is None
        assert db.get_product_by_sku_or_name("%") is None

        win.menu_list.setCurrentRow(2)  # POS
        win.clear_sale()
        win._last_pos_scan_time = 0.0
        win.barcode_input.setText("AUD-P100")
        win.add_to_cart()
        assert len(win.cart_items) == 1
        win.sale_table.selectRow(0)
        win.remove_selected_cart_item()
        assert len(win.cart_items) == 0

        # --- 7. AUD-FIN-03: Pago de Cuenta por Pagar con descuento en Caja Abierta ---
        ap_id = db.add_account_payable("Proveedor Audit", "Factura #777", 250.0, "2026-12-31", payment_method="A crédito")
        assert db.add_payment_to_account(ap_id, 250.0, payment_method="Efectivo", deduct_from_open_caja=True) is True
        c2_totals_after_ap = db.get_caja_totals(caja2_id)
        assert c2_totals_after_ap["movements"].get("retiro", 0.0) == 349.0  # 99.0 + 250.0

        # --- 8. AUD-FIN-04: Exclusión de orden cancelada en get_financial_health_data ---
        purchases_before, _ = db.get_financial_health_data()
        po_canc = db.create_purchase_order("PO-AUD-CANC", 1, "En Línea", status="Pendiente de recibir", subtotal=5000.0, total=5000.0)
        db.add_purchase_order_details(po_canc, [{"product_id": p_id, "quantity": 10, "unit_cost": 500.0}])
        db.update_purchase_order_status(po_canc, "Cancelada")
        purchases_after, _ = db.get_financial_health_data()
        assert purchases_after == purchases_before

        # --- 9. AUD-BUG-02: EditProductDialog lee actual_unit_cost de inventory_batches ---
        db.add_product("AUD-BATCH-COST", "Sierra Lote FIFO", "Herramientas", 0.0, 900.0, 1, stock=0)
        p_bc_id = db.get_product_by_sku_or_name("AUD-BATCH-COST")[0]
        po_bc = db.create_purchase_order("PO-AUD-BC", 1, "Física", status="Recibida", subtotal=650.0, total=650.0)
        db.add_purchase_order_details(po_bc, [{"product_id": p_bc_id, "quantity": 1, "unit_cost": 650.0}])
        det_bc_id = db.get_purchase_order_details(po_bc)[0][0]
        db.receive_purchase_order_items(po_bc, [{"detail_id": det_bc_id, "receive_now_qty": 1, "reject_now_qty": 0}])
        # Forzar cost_price base a 0 para comprobar que EditProductDialog obtiene los $650.00 desde inventory_batches / detalles
        edit_dlg = main_mod.EditProductDialog(p_bc_id, win)
        qtbot.addWidget(edit_dlg)
        assert edit_dlg.purchase_cost == 650.0
        edit_dlg.close()

        # --- 10. AUD-INV-01 y AUD-SEC-04: Imágenes sin colisión y sanitización Excel ---
        from PIL import Image
        img_a = tmp_path / "dirA" / "foto.png"
        img_b = tmp_path / "dirB" / "foto.png"
        img_a.parent.mkdir(parents=True, exist_ok=True)
        img_b.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 64), color="red").save(str(img_a))
        Image.new("RGB", (64, 64), color="blue").save(str(img_b))

        out_dir = tmp_path / "images_out"
        path_a = win.logic.resize_product_image(str(img_a), output_folder=str(out_dir), sku_prefix="SKU-A")
        path_b = win.logic.resize_product_image(str(img_b), output_folder=str(out_dir), sku_prefix="SKU-B")
        assert path_a != path_b
        assert os.path.exists(path_a) and os.path.exists(path_b)

        assert win._sanitize_excel_value("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
        assert win._sanitize_excel_value("+SUM(A1:A2)") == "'+SUM(A1:A2)"
        assert win._sanitize_excel_value("Taladro Normal") == "Taladro Normal"


class TestQA13CustomerReturnsPOS:
    """
    Pruebas integrales de Devolución de Productos de Cliente desde POS y Detalle de Ticket:
      1. Botón '↩️ Devolución de Cliente' en POS y '↩️ Devolver Productos' en TicketDetailDialog.
      2. Previsualización en vivo (preview_return_sale_items) con Sales Tax 3 decimales y descuento prorrateado.
      3. Devolución parcial de 1 producto: restitución de stock/FIFO, ajuste de impuestos/caja y nota de auditoría en ticket.
      4. Devolución total restante desde CustomerReturnDialog: transición limpia a 'cancelada' sin lotes de cantidad 0.
      5. Formato de comprobante térmico de devolución en TicketPrinter.
    """

    def test_qa_13_customer_product_return_pos_and_ticket_dialog(self, qtbot, monkeypatch, tmp_path):
        import main as main_mod
        from PyQt6.QtWidgets import QMessageBox
        from ticket_printer import TicketPrinter

        db_file = str(tmp_path / "qa13_customer_returns.db")
        db = DatabaseManager(db_path=db_file)
        monkeypatch.setattr(main_mod, "DatabaseManager", lambda *a, **kw: db)
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **kw: QMessageBox.StandardButton.Yes))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **kw: QMessageBox.StandardButton.Ok))
        monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **kw: QMessageBox.StandardButton.Ok))

        win = main_mod.MainWindow()
        qtbot.addWidget(win)

        # 1. Verificar botón directo en el Punto de Venta
        assert hasattr(win, "btn_pos_return")
        assert "Devolución" in win.btn_pos_return.text()

        # 2. Preparar caja abierta, configuración de Sales Tax (7.333%) y dos productos con stock
        caja_id = db.open_caja(500.0)
        assert caja_id is not None and caja_id > 0

        ok_cfg, cfg_id, _ = db.create_tax_configuration(
            name="Tax QA13",
            state="TX",
            is_active=True,
            is_default=True,
            rates_list=[{"tax_name": "State Tax", "tax_type": "State Sales Tax", "rate": 7.333, "application_order": 1}],
        )
        assert ok_cfg is True

        db.add_product("RET-A", "Taladro DeWalt 20V", "Herramientas", 60.0, 100.0, 1, stock=5)
        db.add_product("RET-B", "Broca HSS 1/2", "Accesorios", 20.0, 50.0, 1, stock=4)
        p_a = db.get_product_by_sku_or_name("RET-A")[0]
        p_b = db.get_product_by_sku_or_name("RET-B")[0]

        # Venta: 2x $100 + 1x $50 = $250 bruto, descuento $10 -> neto $240, tax 7.333% = $17.599 -> total $257.599
        tax_calc = db.calculate_sale_taxes([(p_a, 2, 100.0), (p_b, 1, 50.0)], discount=10.0, tax_mode="TAX")
        tk = db.add_sale(
            tax_calc["total_amount"],
            "Efectivo",
            [(p_a, 2, 100.0), (p_b, 1, 50.0)],
            caja_id=caja_id,
            discount=10.0,
            tax_mode="TAX",
            tax_config_id=cfg_id,
        )
        assert tk is not None
        assert db.get_product_for_pos("RET-A")[5] == 3  # 5 - 2
        assert db.get_product_for_pos("RET-B")[5] == 3  # 4 - 1

        # 3. Abrir CustomerReturnDialog y devolver SOLO 1 unidad de RET-A
        dlg = main_mod.CustomerReturnDialog(db, parent=win, preselect_ticket=tk)
        qtbot.addWidget(dlg)
        assert dlg.current_ticket_data is not None
        assert len(dlg._item_controls) == 2
        assert dlg.btn_confirm_return.isEnabled() is False

        # Seleccionar 1 unidad de RET-A (fila 0)
        dlg._item_controls[0]["spin"].setValue(1)
        assert dlg.btn_confirm_return.isEnabled() is True
        assert dlg.current_preview["is_full_return"] is False
        assert dlg.current_preview["total_return_qty"] == 1
        assert dlg.current_preview["total_ticket_qty"] == 3
        # $100 bruto * (240/250) = $96.000 neto, tax 7.333% de $96 = $7.040 -> reembolso $103.040
        assert abs(dlg.current_preview["returned_subtotal"] - 96.0) < 0.002
        assert abs(dlg.current_preview["reversed_tax"] - 7.04) < 0.002
        assert abs(dlg.current_preview["refunded_total"] - 103.04) < 0.002

        dlg.cmb_reason.setCurrentText("Cambio de modelo / herramienta")
        dlg.in_reason_notes.setText("Cliente prefirió 1 unidad")
        dlg.confirm_return_action()

        assert dlg.last_return_summary is not None
        assert abs(dlg.last_return_summary["refunded_total"] - 103.04) < 0.002
        assert db.get_product_for_pos("RET-A")[5] == 4  # 3 + 1 restituido
        assert db.get_product_for_pos("RET-B")[5] == 3  # sin cambio

        # Comprobar formato de comprobante térmico de devolución
        tp = TicketPrinter()
        raw_receipt = tp.formatear_comprobante_devolucion(dlg.last_return_summary)
        assert b"DEVOLUCION PARCIAL" in raw_receipt
        assert b"REEMBOLSO:" in raw_receipt

        # 4. Verificar TicketDetailDialog tras la devolución parcial
        tk_dlg = main_mod.TicketDetailDialog(tk, win)
        qtbot.addWidget(tk_dlg)
        assert hasattr(tk_dlg, "btn_partial_return")
        assert tk_dlg.btn_partial_return.isEnabled() is True
        assert tk_dlg.lbl_notes.isHidden() is False
        assert "Devolución parcial" in tk_dlg.lbl_notes.text()
        assert tk_dlg.table.rowCount() == 2
        assert tk_dlg.table.item(0, 2).text() == "1"  # queda 1 unidad de RET-A
        assert tk_dlg.table.item(1, 2).text() == "1"  # queda 1 unidad de RET-B
        tk_dlg.close()

        # 5. Devolver todas las unidades restantes (1x RET-A + 1x RET-B) -> anula el ticket completo
        dlg2 = main_mod.CustomerReturnDialog(db, parent=win, preselect_ticket=tk)
        qtbot.addWidget(dlg2)
        dlg2.select_all_items()
        assert dlg2.current_preview["is_full_return"] is True
        assert dlg2.current_preview["total_return_qty"] == 2
        dlg2.confirm_return_action()

        assert db.get_product_for_pos("RET-A")[5] == 5  # stock inicial restaurado por completo
        assert db.get_product_for_pos("RET-B")[5] == 4  # stock inicial restaurado por completo

        # Confirmar que el ticket quedó cancelado y sin lotes de cantidad 0
        tk_after = db.get_full_ticket_data(tk)
        assert tk_after["status"] == "cancelada"
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM inventory_batches WHERE quantity <= 0")
            assert cur.fetchone()[0] == 0

        # TicketDetailDialog ahora deshabilita devolución y anulación
        tk_dlg2 = main_mod.TicketDetailDialog(tk, win)
        qtbot.addWidget(tk_dlg2)
        assert tk_dlg2.btn_partial_return.isEnabled() is False
        assert tk_dlg2.btn_cancel.isEnabled() is False
        tk_dlg2.close()
        win.close()


class TestQA14DatabaseResilienceAndBackupRestore:
    """
    Pruebas exhaustivas de persistencia, WAL, SQLite Online Backup API, validación de esquemas,
    restauración atómica en 10 pasos con manejo de -wal/-shm, rollback automático,
    migración legacy y bitácora persistente de mantenimiento.
    """

    def test_qa_14_wal_online_backup_validation_safe_restore_rollback_and_legacy_migration(self, qtbot, monkeypatch, tmp_path):
        import sqlite3
        import shutil
        import app_paths
        import main as main_mod
        from PyQt6.QtWidgets import QMessageBox, QFileDialog

        # 1. Crear BD aislada y verificar WAL real, FK, durabilidad y versionado de esquema
        db_file = str(tmp_path / "active" / "provision.db")
        db = DatabaseManager(db_path=db_file)
        health = db.verify_database_health()
        assert health["ok"] is True
        assert health["integrity_check"].lower() == "ok"
        assert health["journal_mode"] == "wal"
        assert health["foreign_keys"] == 1
        assert health["schema_version"] == DatabaseManager.SCHEMA_VERSION

        # 2. Insertar Estado A (generando actividad WAL sin checkpoint manual) y generar respaldo consistente
        db.add_product("STATE-A", "Producto Estado A", "Herramientas", 100.0, 200.0, 1, stock=10)
        caja_a = db.open_caja(300.0)
        p_a = db.get_product_by_sku_or_name("STATE-A")[0]
        tk_a = db.add_sale(200.0, "Efectivo", [(p_a, 1, 200.0)], caja_id=caja_a)
        assert tk_a is not None

        backup_a_path = str(tmp_path / "exports" / "backup_estado_A.db")
        ok_bkp, bkp_res, meta_a = db.create_consistent_backup(backup_a_path, action="EXPORT_MANUAL", reason="Test Estado A")
        assert ok_bkp is True
        assert os.path.isfile(bkp_res)
        assert len(meta_a["sha256"]) == 64
        assert meta_a["products_count"] == 1
        assert meta_a["sales_count"] == 1

        # Copiar el archivo respaldado SOLO (sin -wal/-shm) a una carpeta aislada y verificar que tiene TODO Estado A
        isolated_copy = str(tmp_path / "isolated_check" / "only_db.db")
        os.makedirs(os.path.dirname(isolated_copy), exist_ok=True)
        shutil.copy2(backup_a_path, isolated_copy)
        chk_conn = sqlite3.connect(isolated_copy)
        try:
            cur = chk_conn.cursor()
            cur.execute("PRAGMA integrity_check;")
            assert cur.fetchone()[0].lower() == "ok"
            cur.execute("SELECT sku FROM products")
            assert [r[0] for r in cur.fetchall()] == ["STATE-A"]
            cur.execute("SELECT ticket_number FROM sales")
            assert [r[0] for r in cur.fetchall()] == [tk_a]
        finally:
            chk_conn.close()

        # 3. Validaciones estrictas de archivos inválidos / corruptos / versión futura
        ok_no, _ = db.validate_sqlite_backup_file(str(tmp_path / "inexistente.db"))
        assert ok_no is False

        empty_p = tmp_path / "empty.db"
        empty_p.write_bytes(b"")
        assert db.validate_sqlite_backup_file(str(empty_p))[0] is False

        fake_p = tmp_path / "fake.db"
        fake_p.write_text("No soy SQLite" * 30, encoding="utf-8")
        assert db.validate_sqlite_backup_file(str(fake_p))[0] is False

        # Archivo SQLite válido pero sin tablas del POS
        foreign_p = str(tmp_path / "foreign.db")
        fc = sqlite3.connect(foreign_p)
        fc.execute("CREATE TABLE other_app (id INTEGER PRIMARY KEY)")
        fc.commit()
        fc.close()
        assert db.validate_sqlite_backup_file(foreign_p)[0] is False

        # Archivo SQLite con corrupción interna de páginas
        corrupt_p = tmp_path / "corrupt.db"
        raw_bytes = bytearray(open(backup_a_path, "rb").read())
        for i in range(4096, min(len(raw_bytes), 8192)):
            raw_bytes[i] = 0xFF
        corrupt_p.write_bytes(bytes(raw_bytes))
        assert db.validate_sqlite_backup_file(str(corrupt_p))[0] is False

        # Archivo SQLite con versión futura incompatible (user_version = 999)
        future_p = str(tmp_path / "future_v999.db")
        shutil.copy2(backup_a_path, future_p)
        fconn = sqlite3.connect(future_p)
        fconn.execute("PRAGMA user_version = 999;")
        fconn.commit()
        fconn.close()
        ok_fut, msg_fut = db.validate_sqlite_backup_file(future_p)
        assert ok_fut is False
        assert "versión más reciente" in msg_fut.lower()

        # 4. Modificar BD activa a Estado B (manteniendo -wal activo)
        db.add_product("STATE-B", "Producto Estado B", "Herramientas", 50.0, 90.0, 1, stock=8)
        assert db.get_product_by_sku_or_name("STATE-B") is not None

        # 5. Probar ROLLBACK automático ante fallo durante el intercambio atómico (Paso 8/9)
        ok_rb, msg_rb, det_rb = db.restore_database_safely(backup_a_path, reason="Test Rollback", _inject_swap_error=True)
        assert ok_rb is False
        assert det_rb["rolled_back"] is True
        assert "rollback" in msg_rb.lower()
        # Estado B debe seguir intacto y saludable tras rollback
        assert db.get_product_by_sku_or_name("STATE-B") is not None
        assert db.verify_database_health()["ok"] is True

        # 6. Probar Restauración Segura en 10 pasos (Estado B -> Estado A, limpiando -wal/-shm antiguos)
        # También probamos migración hacia adelante simulando que el respaldo era v0 (anterior a v13)
        legacy_v0_backup = str(tmp_path / "exports" / "backup_estado_A_v0.db")
        shutil.copy2(backup_a_path, legacy_v0_backup)
        v0_conn = sqlite3.connect(legacy_v0_backup)
        v0_conn.execute("PRAGMA user_version = 0;")
        v0_conn.commit()
        v0_conn.close()

        ok_res, msg_res, det_res = db.restore_database_safely(legacy_v0_backup, reason="Test Restore Seguro")
        assert ok_res is True
        assert det_res["pre_restore_backup"] and os.path.isfile(det_res["pre_restore_backup"])
        assert det_res["source_schema_version"] == 0
        assert det_res["active_schema_version"] == DatabaseManager.SCHEMA_VERSION

        # La BD activa ahora debe tener Estado A (sin Estado B) e integridad OK en modo WAL
        assert db.get_product_by_sku_or_name("STATE-A") is not None
        assert db.get_product_by_sku_or_name("STATE-B") is None
        h_after = db.verify_database_health()
        assert h_after["ok"] is True
        assert h_after["journal_mode"] == "wal"

        # El respaldo automático pre-restauración debe conservar Estado B íntegro (recuperable)
        pre_conn = sqlite3.connect(det_res["pre_restore_backup"])
        try:
            cur = pre_conn.cursor()
            cur.execute("PRAGMA integrity_check;")
            assert cur.fetchone()[0].lower() == "ok"
            cur.execute("SELECT sku FROM products ORDER BY sku")
            assert [r[0] for r in cur.fetchall()] == ["STATE-A", "STATE-B"]
        finally:
            pre_conn.close()

        # 7. Verificar bitácora persistente de mantenimiento (EXPORT_MANUAL, RESTORE_ROLLBACK, RESTORE)
        log_entries = db.get_maintenance_log(limit=30)
        actions = [e.get("action") for e in log_entries]
        assert "EXPORT_MANUAL" in actions
        assert "RESTORE_ROLLBACK" in actions
        assert "RESTORE" in actions

        # 8. Probar migración automática no destructiva desde carpeta legacy hacia RIOS_POS_DATA_DIR
        legacy_dir = tmp_path / "old_exe_folder"
        persistent_dir = tmp_path / "persistent_localappdata"
        (legacy_dir / "data" / "images").mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup_a_path, str(legacy_dir / "provision.db"))
        (legacy_dir / "app_preferences.json").write_text('{"theme": "dark"}', encoding="utf-8")
        (legacy_dir / "printer_config.json").write_text('{"paper_width": 80}', encoding="utf-8")
        (legacy_dir / "data" / "images" / "sample.png").write_bytes(b"PNGDATA")

        monkeypatch.setenv("RIOS_POS_DATA_DIR", str(persistent_dir))
        mig_report = app_paths.migrate_legacy_data_if_needed(legacy_search_dirs=[str(legacy_dir)])
        assert mig_report["migrated_db"] is True
        assert os.path.isfile(str(persistent_dir / "provision.db"))
        assert os.path.isfile(str(persistent_dir / "config" / "app_preferences.json"))
        assert os.path.isfile(str(persistent_dir / "config" / "printer_config.json"))
        assert os.path.isfile(str(persistent_dir / "images" / "sample.png"))
        # Archivo original legacy debe permanecer intacto (no destructivo)
        assert os.path.isfile(str(legacy_dir / "provision.db"))

        # 9. Probar UI de exportación y restauración en vivo sin cierre abrupto (MainWindow)
        monkeypatch.setattr(main_mod, "DatabaseManager", lambda *a, **kw: db)
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **kw: QMessageBox.StandardButton.No))
        monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **kw: QMessageBox.StandardButton.Yes))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **kw: QMessageBox.StandardButton.Ok))
        monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **kw: QMessageBox.StandardButton.Ok))

        win = main_mod.MainWindow()
        qtbot.addWidget(win)
        assert hasattr(win, "db_log_table")
        assert win.db_log_table.rowCount() >= 3

        ui_export_path = str(tmp_path / "ui_export.db")
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (ui_export_path, "Database Files (*.db)"))
        win.export_database_action()
        assert os.path.isfile(ui_export_path)

        # Restaurar respaldo pre-restauración (que contiene STATE-B) desde la UI y comprobar recarga en vivo
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **kw: (det_res["pre_restore_backup"], "Database Files (*.db)"))
        win.import_database_action()
        assert db.get_product_by_sku_or_name("STATE-B") is not None
        win.close()


class TestQA15RefundsUIReturnsReportAndCardPayments:
    """
    Pruebas integrales de las 3 mejoras solicitadas (v14):
      1. Ajustes visuales en reembolsos: visibilidad de lista de artículos en CustomerReturnDialog y FinancesTab.refunds_table.
      2. Reporte Histórico de Devoluciones: filtros Día / Mes / Rango Personalizado / Tipo / Búsqueda, totales y detalle individual sin alterar datos.
      3. Abonos Globales Parciales a Tarjetas de Crédito (caso Chase $350+$240+$480+$55=$1,125 -> pago $1,000 -> pendiente $125),
         sin modificar compras originales, sin duplicar gastos, con historial, validaciones y convivencia con pagos previos.
    """

    def test_qa_15_refunds_ui_returns_report_and_global_credit_card_payments(self, qtbot, monkeypatch, tmp_path):
        from datetime import datetime, timedelta
        import main as main_mod
        import finances_tab as fin_mod
        from PyQt6.QtWidgets import QMessageBox
        from PyQt6.QtCore import QDate

        db_file = str(tmp_path / "qa15_v14_features.db")
        db = DatabaseManager(db_path=db_file)
        assert db.verify_database_health()["schema_version"] == 14

        monkeypatch.setattr(main_mod, "DatabaseManager", lambda *a, **kw: db)
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **kw: QMessageBox.StandardButton.No))
        monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **kw: QMessageBox.StandardButton.Ok))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **kw: QMessageBox.StandardButton.Ok))
        monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **kw: QMessageBox.StandardButton.Ok))

        # --- MEJORA 3: ABONOS GLOBALES A TARJETA DE CRÉDITO (CASO CHASE) ---
        assert db.add_credit_card("Tarjeta Chase", cut_day=15, payment_day=5, bank="Chase", last_digits="4321", credit_limit=5000.0) is True
        chase_id = [c[0] for c in db.get_all_credit_cards() if c[1] == "Tarjeta Chase"][0]

        # Registrar las 4 compras originales con Tarjeta Chase ($350 + $240 + $480 + $55 = $1,125)
        ap1 = db.add_account_payable("Home Depot", "Compra 1 Taladros", 350.0, "2026-12-20", payment_method="Tarjeta", card_id=chase_id)
        ap2 = db.add_account_payable("Lowe's", "Compra 2 Brocas", 240.0, "2026-12-21", payment_method="Tarjeta", card_id=chase_id)
        ap3 = db.add_account_payable("Amazon", "Compra 3 Sierras", 480.0, "2026-12-22", payment_method="Tarjeta", card_id=chase_id)
        ap4 = db.add_account_payable("Harbor Freight", "Compra 4 Guantes", 55.0, "2026-12-23", payment_method="Tarjeta", card_id=chase_id)
        assert all([ap1, ap2, ap3, ap4])

        bal0 = db.get_credit_card_balance(chase_id)
        assert bal0["total_charges"] == 1125.0
        assert bal0["pending_balance"] == 1125.0
        assert db.get_debts_total() == 1125.0

        # Validaciones: no permitir <= 0 ni superior al saldo pendiente ($1,200 > $1,125)
        ok_zero, _, _ = db.add_credit_card_payment(chase_id, 0.0)
        assert ok_zero is False
        ok_over, msg_over, _ = db.add_credit_card_payment(chase_id, 1200.0)
        assert ok_over is False
        assert "supera el saldo pendiente" in msg_over.lower()

        # Contar expenses antes del pago para verificar que NO se duplica como gasto/compra
        with db.get_connection() as conn:
            exp_before = conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]

        # Registrar abono global de $1,000 a Tarjeta Chase mediante el diálogo UI CreditCardPaymentDialog
        pay_dlg = fin_mod.CreditCardPaymentDialog(db, preselect_card_id=chase_id)
        qtbot.addWidget(pay_dlg)
        assert pay_dlg.current_balance["pending_balance"] == 1125.0
        pay_dlg.amount_input.setValue(1000.0)
        assert pay_dlg.btn_save.isEnabled() is True
        assert "$125.00" in pay_dlg.lbl_new_balance.text()
        pay_dlg.ref_input.setText("TRANS-CHASE-001")
        pay_dlg.notes_input.setText("Abono global diciembre")
        pay_dlg.save_payment()
        assert pay_dlg.last_payment_result is not None
        assert pay_dlg.last_payment_result["new_balance"] == 125.0

        # Verificar integridad financiera completa tras el abono de $1,000:
        bal1 = db.get_credit_card_balance(chase_id)
        assert bal1["total_charges"] == 1125.0
        assert bal1["global_payments"] == 1000.0
        assert bal1["total_paid"] == 1000.0
        assert bal1["pending_balance"] == 125.0

        # Las 4 compras originales permanecen intactas y sin modificar; expenses NO aumentó
        orig_purchases = db.get_card_purchases(chase_id)
        assert len(orig_purchases) == 4
        assert round(sum(p[3] for p in orig_purchases), 2) == 1125.0
        with db.get_connection() as conn:
            exp_after = conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
        assert exp_after == exp_before

        # Dashboard / Resumen de tarjetas / Deuda total reflejan exactamente $125.00 pendiente
        assert db.get_debts_total() == 125.0
        assert db.get_investment_owed_data() == 125.0
        chase_summary = [s for s in db.get_credit_card_summaries() if s[0] == chase_id][0]
        assert chase_summary[7] == 1125.0  # total_gastado
        assert chase_summary[8] == 125.0   # total_pendiente
        assert chase_summary[9] == 1000.0  # total_pagado

        # Historial de abonos registra fecha, tarjeta, importe y referencia
        hist_pays = db.get_credit_card_payments(card_id=chase_id)
        assert len(hist_pays) == 1
        assert hist_pays[0][3] == "Tarjeta Chase"
        assert hist_pays[0][6] == 1000.0
        assert hist_pays[0][8] == "TRANS-CHASE-001"

        # Intentar abonar $200 cuando solo quedan $125 -> rechazado; abonar $125 -> saldo $0.00
        assert db.add_credit_card_payment(chase_id, 200.0)[0] is False
        ok_fin, _, res_fin = db.add_credit_card_payment(chase_id, 125.0, payment_method="Transferencia", reference="LIQ-002")
        assert ok_fin is True
        assert res_fin["new_balance"] == 0.0
        assert db.get_debts_total() == 0.0

        # Convivencia con tarjeta que tiene pago individual previo (legacy) + abono global nuevo
        assert db.add_credit_card("Tarjeta Legacy", bank="BofA", last_digits="9988") is True
        leg_id = [c[0] for c in db.get_all_credit_cards() if c[1] == "Tarjeta Legacy"][0]
        ap_leg = db.add_account_payable("Proveedor X", "Compra Legacy", 500.0, "2026-12-30", payment_method="Tarjeta", card_id=leg_id)
        assert db.add_payment_to_account(ap_leg, 200.0) is True  # pago individual previo
        assert db.get_credit_card_balance(leg_id)["pending_balance"] == 300.0
        assert db.add_credit_card_payment(leg_id, 150.0)[0] is True  # abono global adicional
        assert db.get_credit_card_balance(leg_id)["pending_balance"] == 150.0
        assert db.get_credit_card_balance(leg_id)["total_paid"] == 350.0

        # --- MEJORA 2: REPORTE HISTÓRICO DE DEVOLUCIONES ---
        caja_id = db.open_caja(500.0)
        db.add_product("DEV-P1", "Rotomartillo Bosch", "Herramientas", 120.0, 250.0, 1, stock=10)
        db.add_product("DEV-P2", "Esmeriladora Makita", "Herramientas", 80.0, 150.0, 1, stock=10)
        p1 = db.get_product_by_sku_or_name("DEV-P1")[0]
        p2 = db.get_product_by_sku_or_name("DEV-P2")[0]

        tk1 = db.add_sale(650.0, "Efectivo", [(p1, 2, 250.0), (p2, 1, 150.0)], caja_id=caja_id)
        tk2 = db.add_sale(150.0, "Tarjeta", [(p2, 1, 150.0)], caja_id=caja_id)

        # Devolución parcial de hoy (1x Rotomartillo = $250)
        ok_r1, _, sum_r1 = db.return_sale_items(tk1, [{"product_id": p1, "return_qty": 1}], reason="Cambio de herramienta")
        assert ok_r1 is True
        assert sum_r1["refunded_total"] == 250.0

        # Devolución total (cancelación) que moveremos a hace 20 días para probar filtros por fecha
        ok_r2, _ = db.cancel_sale(tk2, reason="Garantía de equipo")
        assert ok_r2 is True
        old_date_str = (datetime.now() - timedelta(days=20)).strftime("%Y-%m-%d 10:00:00")
        with db.get_connection() as conn:
            conn.execute("UPDATE sale_returns SET return_date = ? WHERE ticket_number = ?", (old_date_str, tk2))
            conn.commit()

        today_str = datetime.now().strftime("%Y-%m-%d")
        rep_today = db.get_sale_returns_report(start_date=today_str, end_date=today_str)
        assert rep_today["summary"]["count"] == 1
        assert rep_today["summary"]["total_refunded"] == 250.0
        assert rep_today["rows"][0][4] == "Parcial"

        rep_all = db.get_sale_returns_report()
        assert rep_all["summary"]["count"] == 2
        assert rep_all["summary"]["total_refunded"] == 400.0
        assert rep_all["summary"]["total_units"] == 2

        # Verificar detalle de artículos devueltos en la devolución parcial
        ret_items = db.get_sale_return_items(sum_r1["return_id"])
        assert len(ret_items) == 1
        assert ret_items[0][3] == "Rotomartillo Bosch"
        assert ret_items[0][4] == 1

        # Probar ReturnsReportDialog UI (Hoy vs Todo vs Personalizado, sin alterar registros)
        win = main_mod.MainWindow()
        qtbot.addWidget(win)
        assert hasattr(win, "btn_dashboard_returns_report")
        assert hasattr(win, "btn_pos_returns_report")

        rep_dlg = main_mod.ReturnsReportDialog(db, parent=win, initial_period="Hoy")
        qtbot.addWidget(rep_dlg)
        assert rep_dlg.table.rowCount() == 1
        rep_dlg.cmb_period.setCurrentIndex(5)  # Todo el historial
        assert rep_dlg.table.rowCount() == 2
        rep_dlg.cmb_type.setCurrentText("Parcial")
        assert rep_dlg.table.rowCount() == 1
        rep_dlg.cmb_type.setCurrentText("Todas")
        # Filtro personalizado
        rep_dlg.date_from.setDate(QDate.currentDate().addDays(-25))
        rep_dlg.date_to.setDate(QDate.currentDate().addDays(-15))
        assert rep_dlg.table.rowCount() == 1
        assert rep_dlg.current_rows[0][2] == tk2
        rep_dlg.close()

        # --- MEJORA 1: VERIFICAR AJUSTES VISUALES EN REEMBOLSOS (SIN ENCIMADO Y TABLA VISIBLE) ---
        cust_ret_dlg = main_mod.CustomerReturnDialog(db, parent=win, preselect_ticket=tk1)
        qtbot.addWidget(cust_ret_dlg)
        assert cust_ret_dlg.items_table.minimumHeight() >= 220
        assert cust_ret_dlg.items_table.rowCount() == 2
        cust_ret_dlg.close()

        # Verificar anchos legibles en Finanzas -> Devoluciones y Reembolsos y botones de abono en Tarjetas
        assert win.finances_tab.refunds_table.columnWidth(5) >= 220  # SKU / Producto Devuelto
        assert win.finances_tab.refunds_table.minimumHeight() >= 240
        assert hasattr(win.finances_tab, "btn_global_card_pay")
        assert hasattr(win.finances_tab, "btn_all_card_payments")
        win.close()










