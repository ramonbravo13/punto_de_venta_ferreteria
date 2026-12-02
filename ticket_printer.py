import win32print
import os
import json
import textwrap
import threading
from datetime import datetime
import app_paths

CONFIG_FILE = app_paths.get_printer_config_path()

class PrinterConfigManager:
    def __init__(self):
        self.config = {
            "printer_name": "",
            "ticket_printer_name": "",
            "paper_width": 58,  # 58 o 80
            "copies": 1,
            "auto_cut": True,
            "cash_drawer": True
        }
        self.load()

    def load(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.config.update(data)
                    ticket_p = data.get("ticket_printer_name") or data.get("printer_name", "")
                    self.config["ticket_printer_name"] = ticket_p
                    if ticket_p:
                        self.config["printer_name"] = ticket_p
            except Exception as e:
                print(f"Error loading printer config: {e}")

    def save(self):
        try:
            existing = {}
            if os.path.exists(CONFIG_FILE):
                try:
                    with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                        existing = json.load(f)
                except Exception:
                    existing = {}
            existing.update(self.config)
            if self.config.get("printer_name"):
                existing["ticket_printer_name"] = self.config["printer_name"]
            self.config = existing
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(existing, f, indent=4)
        except Exception as e:
            print(f"Error saving printer config: {e}")

import logging
print_logger = logging.getLogger("PrintSystem")
if not print_logger.handlers:
    print_logger.setLevel(logging.INFO)
    fh = logging.FileHandler(app_paths.get_print_log_path(), encoding='utf-8')
    fh.setFormatter(logging.Formatter('%(asctime)s\n%(message)s\n' + '-'*40))
    print_logger.addHandler(fh)

class TicketPrinter:
    def __init__(self):
        self.config_manager = PrinterConfigManager()
        self._print_lock = threading.Lock()
        
    def get_config(self):
        self.config_manager.load()
        return self.config_manager.config
        
    def set_config(self, key, value):
        with self._print_lock:
            self.config_manager.config[key] = value
            if key == "printer_name":
                self.config_manager.config["ticket_printer_name"] = value
            self.config_manager.save()

    def obtener_impresoras(self):
        try:
            printers = win32print.EnumPrinters(win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS)
            return [printer[2] for printer in printers]
        except Exception as e:
            print(f"Error enumerando impresoras: {e}")
            return []

    def _validate_printer_status(self, printer_name: str):
        try:
            printers = [printer[2] for printer in win32print.EnumPrinters(win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS)]
            if printer_name not in printers:
                raise Exception(f"La impresora '{printer_name}' no existe o fue desinstalada de Windows.")

            hprinter = win32print.OpenPrinter(printer_name)
            try:
                printer_info = win32print.GetPrinter(hprinter, 2)
                status_code = printer_info['Status']
                cjobs = printer_info['cJobs']

                status_errors = []
                if status_code & win32print.PRINTER_STATUS_ERROR: status_errors.append("En estado de Error")
                if status_code & win32print.PRINTER_STATUS_PAPER_OUT: status_errors.append("Sin Papel")
                if status_code & win32print.PRINTER_STATUS_PAPER_JAM: status_errors.append("Papel atascado")
                if status_code & win32print.PRINTER_STATUS_DOOR_OPEN: status_errors.append("Tapa abierta")
                if status_code & win32print.PRINTER_STATUS_OFFLINE: status_errors.append("Apagada / Fuera de línea")
                if status_code & win32print.PRINTER_STATUS_NOT_AVAILABLE: status_errors.append("No disponible")
                
                attributes = printer_info.get('Attributes', 0)
                if attributes & 0x00000400: # PRINTER_ATTRIBUTE_WORK_OFFLINE
                    status_errors.append("Desconectada (Modo 'Trabajar sin conexión' en Windows)")
                
                if status_errors:
                    errors_str = ", ".join(status_errors)
                    raise Exception(f"La impresora reporta un problema físico o de conexión:\n• {errors_str}")

                if cjobs > 5:
                    raise Exception(f"La cola de impresión tiene {cjobs} trabajos atascados. Por favor, limpia la cola.")
            finally:
                win32print.ClosePrinter(hprinter)
        except Exception as e:
            if "acceso" in str(e).lower() or "denegado" in str(e).lower() or "denegó" in str(e).lower():
                raise Exception(f"Windows denegó el acceso a la impresora '{printer_name}'. Detalles: {str(e)}")
            else:
                raise Exception(str(e))

    def print_raw_data(self, data: bytes):
        printer_name = self.config_manager.config.get("printer_name")
        if not printer_name:
            raise Exception("No hay impresora configurada.")
            
        self._validate_printer_status(printer_name)
            
        try:
            hPrinter = win32print.OpenPrinter(printer_name)
            try:
                hJob = win32print.StartDocPrinter(hPrinter, 1, ("Ticket RIOS TOOLS", None, "RAW"))
                try:
                    win32print.StartPagePrinter(hPrinter)
                    win32print.WritePrinter(hPrinter, data)
                    win32print.EndPagePrinter(hPrinter)
                finally:
                    win32print.EndDocPrinter(hPrinter)
            finally:
                win32print.ClosePrinter(hPrinter)
        except Exception as e:
            raise Exception(f"No fue posible imprimir en {printer_name}: {e}")

    def formatear_ticket(self, venta_data, is_test=False, is_reprint=False):
        # ESC/POS Commands
        ESC = b'\x1b'
        GS = b'\x1d'
        INIT = ESC + b'@'
        BOLD_ON = ESC + b'E\x01'
        BOLD_OFF = ESC + b'E\x00'
        CENTER = ESC + b'a\x01'
        LEFT = ESC + b'a\x00'
        RIGHT = ESC + b'a\x02'
        SIZE_DOUBLE = GS + b'!\x11'
        SIZE_NORMAL = GS + b'!\x00'
        CUT = GS + b'V\x42\x00'
        DRAWER = ESC + b'p\x00\x19\xfa'
        
        def enc(text):
            try:
                return text.encode('cp850', errors='replace')
            except:
                return text.encode('ascii', errors='replace')
                
        width = 32 if self.config_manager.config.get("paper_width") == 58 else 48
        
        output = INIT
        
        output += CENTER + BOLD_ON + SIZE_DOUBLE
        output += enc("RIOS TOOLS\n")
        output += SIZE_NORMAL + BOLD_OFF
        
        if is_test:
            output += enc("\nIMPRESION DE PRUEBA\n")
        if is_reprint:
            output += enc("\n*** REIMPRESION ***\n")
        if venta_data.get('status') == 'cancelada':
            output += BOLD_ON + enc("\n*** TICKET ANULADO / CANCELADO ***\n") + BOLD_OFF
            
        output += enc("\n")
        
        if is_test:
            output += enc(f"Fecha: {datetime.now().strftime('%d/%m/%Y %H:%M')}\n")
            output += enc("Caracteres: a e i o u n N $\n")
            output += BOLD_ON + enc("Texto en negrita\n") + BOLD_OFF
            output += SIZE_DOUBLE + enc("Texto Grande\n") + SIZE_NORMAL
            output += enc("-" * width + "\n")
            output += enc("Fin de prueba.\n\n\n\n\n")
        else:
            output += LEFT
            output += enc(f"Ticket: {venta_data.get('ticket', '')}\n")
            output += enc(f"Fecha: {venta_data.get('fecha', '')}\n")
            output += enc(f"Cliente: {venta_data.get('cliente', '')}\n")
            output += enc("-" * width + "\n")
            
            col_qty = 4
            col_precio = 9 if width == 32 else 11
            col_imp = 9 if width == 32 else 11
            col_name = max(7, width - col_qty - col_precio - col_imp - 3)
            
            cabecera = "Prod".ljust(col_name) + " " + "Cant".rjust(col_qty) + " " + "Precio".rjust(col_precio) + " " + "Importe".rjust(col_imp)
            output += enc(cabecera + "\n")
            
            subtotal = 0.0
            
            for item in venta_data.get('items', []):
                name, qty, price, amount = item
                subtotal += amount
                
                name = name.strip()
                p_str = f"${price:,.3f}"
                a_str = f"${amount:,.3f}"
                if width == 32 and (len(p_str) > col_precio or len(a_str) > col_imp):
                    output += enc(name[:width] + "\n")
                    detail_line = f"{qty} x {p_str} = {a_str}".rjust(width)
                    output += enc(detail_line + "\n")
                else:
                    name_lines = textwrap.wrap(name, col_name) or [name[:col_name]]
                    for i, line in enumerate(name_lines):
                        if i == 0:
                            row = line.ljust(col_name) + " " + str(qty).rjust(col_qty) + " " + p_str.rjust(col_precio) + " " + a_str.rjust(col_imp)
                        else:
                            row = line
                        output += enc(row + "\n")
            
            output += enc("-" * width + "\n")
            
            descuento = float(venta_data.get('descuento', 0.0) or 0.0)
            total = float(venta_data.get('total', 0.0) or 0.0)
            tax_mode = venta_data.get('tax_mode', 'NO_TAX')
            tax_amount = float(venta_data.get('tax_amount', 0.0) or 0.0)
            tax_breakdown = venta_data.get('tax_breakdown', []) or []
            
            output += RIGHT
            output += enc(f"Subtotal: ${subtotal:,.3f}\n")
            if descuento > 0:
                output += enc(f"Descuento: -${descuento:,.3f}\n")
            if tax_mode == 'TAX' and (tax_breakdown or tax_amount > 0):
                for tb in tax_breakdown:
                    t_name = tb.get('tax_name', 'Tax')
                    t_amt = float(tb.get('tax_amount', 0.0) or 0.0)
                    output += enc(f"{t_name}: ${t_amt:,.3f}\n")
                output += enc(f"Total Tax: ${tax_amount:,.3f}\n")
                
            output += BOLD_ON + SIZE_DOUBLE
            output += enc(f"TOTAL: ${total:,.3f}\n")
            output += SIZE_NORMAL + BOLD_OFF
            
            output += enc("-" * width + "\n")
            
            output += LEFT
            output += enc(f"Pago: {venta_data.get('metodo_pago', '').upper()}\n")
            
            recibido = venta_data.get('recibido')
            cambio = venta_data.get('cambio')
            
            if recibido is not None and recibido > 0:
                output += enc(f"Recibido: ${recibido:,.3f}\n")
                output += enc(f"Cambio: ${cambio:,.3f}\n")
            
            output += CENTER
            output += enc("\n!GRACIAS POR SU COMPRA!\n\n\n\n\n")

        if self.config_manager.config.get("cash_drawer"):
            output += DRAWER
            
        if self.config_manager.config.get("auto_cut"):
            output += CUT
            
        return output

    def imprimir_ticket_sync(self, venta_data, is_reprint=False):
        with self._print_lock:
            printer_name = self.config_manager.config.get("printer_name", "Desconocida")
            doc_name = f"Ticket #{venta_data.get('ticket', 'DESC')}"
            try:
                for _ in range(self.config_manager.config.get("copies", 1)):
                    data = self.formatear_ticket(venta_data, is_test=False, is_reprint=is_reprint)
                    self.print_raw_data(data)
                print_logger.info(f"Tipo: TICKET\nImpresora: {printer_name}\nDocumento: {doc_name}\nResultado: SUCCESS")
            except Exception as e:
                print_logger.info(f"Tipo: TICKET\nImpresora: {printer_name}\nDocumento: {doc_name}\nResultado: ERROR\nDetalle: {str(e)}")
                raise
            
    def imprimir_ticket_prueba_sync(self):
        with self._print_lock:
            printer_name = self.config_manager.config.get("printer_name", "Desconocida")
            try:
                data = self.formatear_ticket({}, is_test=True)
                self.print_raw_data(data)
                print_logger.info(f"Tipo: TICKET\nImpresora: {printer_name}\nDocumento: Prueba\nResultado: SUCCESS")
            except Exception as e:
                print_logger.info(f"Tipo: TICKET\nImpresora: {printer_name}\nDocumento: Prueba\nResultado: ERROR\nDetalle: {str(e)}")
                raise

    def formatear_comprobante_devolucion(self, return_data):
        ESC = b'\x1b'
        GS = b'\x1d'
        INIT = ESC + b'@'
        BOLD_ON = ESC + b'E\x01'
        BOLD_OFF = ESC + b'E\x00'
        CENTER = ESC + b'a\x01'
        LEFT = ESC + b'a\x00'
        RIGHT = ESC + b'a\x02'
        SIZE_DOUBLE = GS + b'!\x11'
        SIZE_NORMAL = GS + b'!\x00'
        CUT = GS + b'V\x42\x00'
        DRAWER = ESC + b'p\x00\x19\xfa'

        def enc(text):
            try:
                return text.encode('cp850', errors='replace')
            except Exception:
                return text.encode('ascii', errors='replace')

        width = 32 if self.config_manager.config.get("paper_width") == 58 else 48
        output = INIT
        output += CENTER + BOLD_ON + SIZE_DOUBLE
        output += enc("RIOS TOOLS\n")
        output += SIZE_NORMAL
        tipo_txt = "DEVOLUCION TOTAL" if return_data.get("is_full_return") else "DEVOLUCION PARCIAL"
        output += enc(f"\n*** {tipo_txt} ***\n") + BOLD_OFF + enc("\n")

        output += LEFT
        output += enc(f"Ticket Orig: {return_data.get('ticket_number', '')}\n")
        output += enc(f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
        output += enc(f"Cliente: {return_data.get('cliente', 'Mostrador')}\n")
        output += enc(f"Motivo: {return_data.get('reason', 'Devolucion')[:width - 8]}\n")
        output += enc("-" * width + "\n")

        for it in return_data.get("returned_items_detail", []):
            name = str(it.get("name", "")).strip()
            qty = int(it.get("return_qty", 0))
            price = float(it.get("unit_price", 0.0))
            line_tot = float(it.get("line_total", 0.0))
            output += enc(name[:width] + "\n")
            output += enc(f"{qty} x ${price:,.3f} = ${line_tot:,.3f}".rjust(width) + "\n")

        output += enc("-" * width + "\n")
        output += RIGHT
        output += enc(f"Subtotal Dev: ${float(return_data.get('returned_subtotal', 0.0)):,.3f}\n")
        rev_disc = float(return_data.get("reversed_discount", 0.0) or 0.0)
        if rev_disc > 0:
            output += enc(f"Desc. Ajust.: -${rev_disc:,.3f}\n")
        rev_tax = float(return_data.get("reversed_tax", 0.0) or 0.0)
        if rev_tax > 0:
            output += enc(f"Tax Revert.: ${rev_tax:,.3f}\n")
        output += BOLD_ON + SIZE_DOUBLE
        output += enc(f"REEMBOLSO: ${float(return_data.get('refunded_total', 0.0)):,.3f}\n")
        output += SIZE_NORMAL + BOLD_OFF
        output += enc("-" * width + "\n")
        output += LEFT
        output += enc(f"Metodo Orig: {str(return_data.get('payment_method', '')).upper()}\n")
        new_tot = float(return_data.get("new_sale_total", 0.0) or 0.0)
        output += enc(f"Saldo Ticket: ${new_tot:,.3f}\n")
        output += CENTER + enc("\nCOMPROBANTE DE DEVOLUCION\n\n\n\n\n")

        if self.config_manager.config.get("cash_drawer") and str(return_data.get("payment_method", "")) in ("Efectivo", "Cash"):
            output += DRAWER
        if self.config_manager.config.get("auto_cut"):
            output += CUT
        return output

    def imprimir_comprobante_devolucion_sync(self, return_data):
        with self._print_lock:
            printer_name = self.config_manager.config.get("printer_name", "Desconocida")
            doc_name = f"Devolucion #{return_data.get('ticket_number', 'DESC')}"
            try:
                data = self.formatear_comprobante_devolucion(return_data)
                self.print_raw_data(data)
                print_logger.info(f"Tipo: DEVOLUCION\nImpresora: {printer_name}\nDocumento: {doc_name}\nResultado: SUCCESS")
            except Exception as e:
                print_logger.info(f"Tipo: DEVOLUCION\nImpresora: {printer_name}\nDocumento: {doc_name}\nResultado: ERROR\nDetalle: {str(e)}")
                raise

    def diagnose(self):
        printer_name = self.config_manager.config.get("printer_name")
        if not printer_name:
            return "IMPRESORA DE TICKETS\n\n✓ Configuración encontrada\n✗ Impresora no configurada\n\nRESULTADO: ERROR"
            
        report = "IMPRESORA DE TICKETS\n\n✓ Configuración encontrada\n"
        try:
            self._validate_printer_status(printer_name)
            report += "✓ Impresora detectada\n✓ Driver disponible\n✓ Spooler de Windows funcionando\n✓ Impresora disponible y lista\n✓ Comunicación correcta\n\nRESULTADO: OK"
            return report
        except Exception as e:
            report += f"✗ Error detectado en la comunicación o spooler:\n{str(e)}\n\nRESULTADO: ERROR"
            return report

# Instancia global
printer = TicketPrinter()
