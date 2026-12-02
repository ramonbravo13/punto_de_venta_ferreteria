import os
import uuid
import app_paths
from PIL import Image
import matplotlib.pyplot as plt
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
import matplotlib
matplotlib.use('QtAgg')

class BusinessLogic:
    """
    Contiene la lógica de negocio, cálculos y procesamiento de imágenes.
    """
    
    @staticmethod
    def resize_product_image(image_path, output_folder=None, sku_prefix=""):
        """
        Redimensiona una imagen a 128x128px para optimizar memoria y asigna un nombre único
        para evitar colisiones o sobrescrituras entre productos distintos (AUD-INV-01).
        """
        if not image_path or not os.path.exists(image_path):
            return None

        if output_folder is None:
            output_folder = app_paths.get_images_dir()
        
        if not os.path.exists(output_folder):
            os.makedirs(output_folder)
            
        try:
            base_name = os.path.basename(image_path)
            safe_prefix = "".join(c for c in str(sku_prefix) if c.isalnum() or c in ("-", "_"))
            unique_tag = uuid.uuid4().hex[:8]
            filename = f"{safe_prefix}_{unique_tag}_{base_name}" if safe_prefix else f"{unique_tag}_{base_name}"
            output_path = os.path.join(output_folder, filename)
            
            with Image.open(image_path) as img:
                img = img.resize((128, 128), Image.Resampling.LANCZOS)
                img.save(output_path)
                return output_path
        except Exception as e:
            print(f"Error al procesar imagen: {e}")
            return None

    @staticmethod
    def calculate_investment(products):
        """
        Calcula el total de inversión basado en el stock actual y costo.
        products: Lista de tuplas o diccionarios con (current_stock, cost_price)
        """
        total = sum((item['current_stock'] * item['cost_price']) for item in products)
        return total

    @staticmethod
    def get_stock_status(current_stock, min_stock):
        """
        Determina el color del 'semáforo' de stock.
        """
        if current_stock <= 0:
            return "Red" # Agotado
        elif current_stock <= min_stock:
            return "Amber" # Stock Bajo
        return "Green" # Saludable

    @staticmethod
    def calculate_change(total_amount, amount_paid):
        """Calcula el cambio para el POS."""
        if amount_paid < total_amount:
            return 0
        return round(amount_paid - total_amount, 2)

    @staticmethod
    def calculate_niche_metrics(sales, purchases):
        """
        Calcula Ganancia Bruta y Neta.
        Ganancia Bruta = Sum(Ventas) - Sum(Costo de lo vendido)
        Ganancia Neta = Ganancia Bruta - Gastos/Devoluciones
        """
        # Implementación simplificada para el dashboard
        total_sales = sum(s['total_amount'] for s in sales)
        # Esto se expandirá al integrar con la DB
        return total_sales

class MplCanvas(FigureCanvas):
    """Lienzo para renderizar gráficas de Matplotlib en PyQt6 con soporte para Modo Claro y Modo Oscuro."""
    def __init__(self, parent=None, width=5, height=4, dpi=100):
        fig = Figure(figsize=(width, height), dpi=dpi)
        fig.patch.set_alpha(0) # Fondo transparente
        self.axes = fig.add_subplot(111)
        super().__init__(fig)
        self.setParent(parent)
        self._apply_theme_colors()

    def _get_theme_palette(self):
        import ui_components as ui
        is_light = (ui.get_current_theme() == "light")
        if is_light:
            return {
                "face": "#FFFFFF",
                "title": "#0F172A",
                "tick": "#475569",
                "spine": "#CBD5E1"
            }
        return {
            "face": "#1E293B",
            "title": "#F8FAFC",
            "tick": "#94A3B8",
            "spine": "#334155"
        }

    def _apply_theme_colors(self):
        pal = self._get_theme_palette()
        self.axes.set_facecolor(pal["face"])
        return pal

    def plot_sales(self, data):
        """Grafica las ventas: data es lista de (fecha, total)."""
        self.axes.clear()
        pal = self._apply_theme_colors()
        if not data:
            self.axes.text(0.5, 0.5, 'Sin datos', ha='center', va='center', color=pal["tick"])
            self.draw()
            return
            
        dates = [d[0] for d in data]
        totals = [d[1] for d in data]
        
        self.axes.plot(dates, totals, color='#0EA5E9', marker='o', linewidth=2)
        self.axes.fill_between(dates, totals, color='#0EA5E9', alpha=0.2)
        self.axes.set_title("Ventas Diarias (Últimos 7 días)", color=pal["title"], pad=15)
        self.axes.tick_params(axis='x', rotation=45, colors=pal["tick"], labelsize=8)
        self.axes.tick_params(axis='y', colors=pal["tick"])
        
        for spine in self.axes.spines.values():
            spine.set_color(pal["spine"])
            
        self.figure.tight_layout()
        self.draw()

    def plot_investment_vs_profit(self, investment, profit):
        """Grafica comparativa de Inversión vs Ganancia Neta."""
        self.axes.clear()
        pal = self._apply_theme_colors()
        
        labels = ['Inversión', 'Ganancia Neta']
        values = [investment, profit]
        colors = ['#0EA5E9', '#10B981'] # Azul y Verde
        
        bars = self.axes.bar(labels, values, color=colors, width=0.5)
        self.axes.set_title("Inversión vs Ganancia", color=pal["title"], pad=15)
        self.axes.tick_params(axis='y', colors=pal["tick"])
        self.axes.tick_params(axis='x', colors=pal["title"], labelsize=10)
        
        for spine in self.axes.spines.values():
            spine.set_color(pal["spine"])
            
        max_val = max(values) if max(values) > 0 else 1
        for bar in bars:
            height = bar.get_height()
            self.axes.text(bar.get_x() + bar.get_width()/2., height + (max_val*0.02),
                    f'${height:,.0f}', ha='center', va='bottom', color=pal["title"], fontweight='bold')
            
        self.figure.tight_layout()
        self.draw()

    def plot_bar_chart(self, data, title="Top Productos"):
        """Grafica barras horizontales: data es lista de (nombre, cantidad)."""
        self.axes.clear()
        pal = self._apply_theme_colors()
        if not data:
            self.axes.text(0.5, 0.5, 'Sin datos', ha='center', va='center', color=pal["tick"])
            self.draw()
            return
            
        names = [d[0] for d in data][::-1]
        values = [d[1] for d in data][::-1]
        
        self.axes.barh(names, values, color='#10B981')
        self.axes.set_title(title, color=pal["title"], pad=15)
        self.axes.tick_params(axis='x', colors=pal["tick"])
        self.axes.tick_params(axis='y', colors=pal["tick"])
        
        for spine in self.axes.spines.values():
            spine.set_color(pal["spine"])
            
        self.figure.tight_layout()
        self.draw()

    def plot_income_vs_expenses(self, income, expenses):
        """Gráfica de barras comparativa de Ingresos vs Egresos."""
        self.axes.clear()
        pal = self._apply_theme_colors()
        labels = ['Ingresos (Ventas)', 'Egresos (Compras + Gastos)']
        values = [income, expenses]
        colors = ['#10B981', '#EF4444']
        
        bars = self.axes.bar(labels, values, color=colors)
        self.axes.set_title("Balance General (Ingresos vs Egresos)", color=pal["title"], pad=15)
        self.axes.tick_params(axis='y', colors=pal["tick"])
        self.axes.tick_params(axis='x', colors=pal["title"])
        
        for bar in bars:
            height = bar.get_height()
            self.axes.annotate(f'${height:,.0f}',
                xy=(bar.get_x() + bar.get_width() / 2, height),
                xytext=(0, 3),
                textcoords="offset points",
                ha='center', va='bottom', color=pal["title"], fontsize=9, fontweight='bold')
        
        for spine in self.axes.spines.values():
            spine.set_color(pal["spine"])
            
        self.figure.tight_layout()
        self.draw()

    def plot_profit_history(self, data):
        """Grafica el historial de ganancias mensuales."""
        self.axes.clear()
        pal = self._apply_theme_colors()
        if not data:
            self.axes.text(0.5, 0.5, 'Sin datos', ha='center', va='center', color=pal["tick"])
            self.draw()
            return
            
        months = [d[0] for d in data]
        profits = [d[1] for d in data]
        
        self.axes.plot(months, profits, color='#8B5CF6', marker='s', linewidth=2)
        self.axes.fill_between(months, profits, color='#8B5CF6', alpha=0.1)
        self.axes.set_title("Ganancias por Mes", color=pal["title"], pad=15)
        self.axes.tick_params(axis='x', rotation=30, colors=pal["tick"], labelsize=8)
        self.axes.tick_params(axis='y', colors=pal["tick"])
        
        for spine in self.axes.spines.values():
            spine.set_color(pal["spine"])
            
        self.figure.tight_layout()
        self.draw()
