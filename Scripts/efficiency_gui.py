"""
efficiency_gui.py — Dashboard v2: eficiencia de trabajo en una sola pantalla (tkinter).

Responde, para cada vehículo + herramienta + campo: ¿a qué velocidad trabajar para gastar lo
mínimo de combustible sin sobrecargar el motor ni pasarse de lo que aguanta el apero?

Uso:   python Scripts/efficiency_gui.py [--monitor N] [--pipe NOMBRE]
Datos: la GUI recibe la telemetría del mod por la Named Pipe, graba las sesiones en Data/sessions/*/*.jsonl y lee de
ahí el historial (ver telemetry_source.py). Solo biblioteca estándar. El backend Node se retiró el 2026-11-20.
La ventana se abre maximizada en el monitor N (por defecto el 2; si no existe, en el principal).
La lógica de cálculo está en efficiency_core.py.
"""
import argparse
import ctypes
import json
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import efficiency_core as ec
import telemetry_source as ts

ROOT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SESSIONS_DIR = os.path.join(ROOT_DIR, 'Data', 'sessions')
CONFIG_PATH = os.path.join(ROOT_DIR, 'Data', 'efficiency_config.json')
# Log de validación (eventos y resúmenes del mod); se ignora en git (`logs/`, `*.log`). TF_VALIDATION_LOG=0 lo desactiva.
VALIDATION_LOG_DIR = None if os.environ.get('TF_VALIDATION_LOG') == '0' else os.path.join(ROOT_DIR, 'Data', 'logs')

POLL_S = 0.25
HISTORY_EVERY_S = 20.0
UI_MS = 250
STALE_S = 3.0

WORK_LABELS = {
    'HARVESTER': 'Cosecha', 'HARVESTING': 'Cosecha', 'SOWER': 'Siembra', 'SPRAYER': 'Pulverización',
    'FERTILIZER': 'Abonado', 'PLOW': 'Arado', 'CULTIVATOR': 'Cultivo', 'MOWER': 'Siega',
    'BALER': 'Empacado', 'TRANSPORT': 'Transporte', 'FIELDWORK': 'Trabajo de campo', 'UNKNOWN': '—',
}

# Paleta oscura propia de la GUI
BG, CARD, CARD2, BORDER = '#0d0f11', '#12161c', '#181e26', '#262e38'
TXT, SEC, MUTED = '#e8edf5', '#7a8899', '#3d4d5c'
LIME, AMBER, TEAL, RED = '#a8ff3e', '#ffaa00', '#00e5cc', '#ff4466'
STATUS_COLOR = {'ok': LIME, 'warn': AMBER, 'crit': RED, 'na': MUTED, 'info': TEAL}

F_SMALL = ('Segoe UI', 9)
F_BASE = ('Segoe UI', 10)
F_BOLD = ('Segoe UI Semibold', 10)
F_TITLE = ('Segoe UI Semibold', 10)
F_BIG = ('Segoe UI Semibold', 30)
F_MED = ('Segoe UI Semibold', 16)
F_MONO = ('Consolas', 10)


# Cultivos (fruitType del juego) en español; si no está, se muestra el nombre del juego
CROP_LABELS = {
    'WHEAT': 'trigo', 'BARLEY': 'cebada', 'OAT': 'avena', 'CANOLA': 'colza', 'SUNFLOWER': 'girasol',
    'SOYBEAN': 'soja', 'MAIZE': 'maíz', 'POTATO': 'patata', 'SUGARBEET': 'remolacha', 'COTTON': 'algodón',
    'SORGHUM': 'sorgo', 'RICE': 'arroz', 'LONGGRAINRICE': 'arroz largo', 'GRASS': 'hierba', 'OILSEEDRADISH': 'rábano',
    'PEA': 'guisante', 'GREENBEAN': 'judía verde', 'SPINACH': 'espinaca', 'SUGARCANE': 'caña de azúcar',
    'POPLAR': 'chopo', 'CARROT': 'zanahoria', 'PARSNIP': 'chirivía', 'REDBEET': 'remolacha roja',
}


def crop_label(name):
    return CROP_LABELS.get((name or '').upper(), (name or '').capitalize())


def score_color(s):
    if s is None:
        return MUTED
    return LIME if s >= 70 else AMBER if s >= 50 else RED


def fmt(v, nd=1, suffix=''):
    return '—' if v is None else ('%.*f' % (nd, v)) + suffix


def short_impl(vehicle, implement):
    """Quita del nombre del implemento el del vehículo si lo repite ('MF 8570 Cabezal' → 'Cabezal')."""
    if vehicle and implement.startswith(vehicle):
        return implement[len(vehicle):].strip() or implement
    return implement or '—'


def nice_scale(vmax, ticks=4):
    """(paso, máximo) 'redondos' para un eje que debe cubrir 0..vmax con ~`ticks` divisiones."""
    raw = max(vmax, 1e-9) / ticks
    mag = 10 ** (len(str(int(raw))) - 1) if raw >= 1 else 10 ** -(len(str(int(1 / raw))))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            step = m * mag
            break
    n = int(-(-vmax // step))
    return step, step * max(n, 1)


# ── Lectura de datos en segundo plano ────────────────────────────────────────

class LocalFeed(threading.Thread):
    """
    La GUI es el servidor de la pipe y graba las sesiones (telemetry_source.LocalSource). Este hilo recarga además el
    historial de sesiones cada HISTORY_EVERY_S sin bloquear la interfaz.
    """

    def __init__(self, source):
        super().__init__(daemon=True)
        self.source = source
        self.recorder = source.recorder
        self.history = []
        self.history_stamp = 0.0
        self.save_info = None
        self.harvest_stats = []
        self.sowing_stats = []
        self._last_history = 0.0
        self._halt = threading.Event()   # no usar `_stop`: lo emplea threading.Thread internamente

    payload = property(lambda self: self.source.payload)
    stamp = property(lambda self: self.source.stamp)
    error = property(lambda self: self.source.error)

    def start(self):
        self.source.start()
        super().start()

    def stop(self):
        self._halt.set()
        self.source.stop()

    def run(self):
        while not self._halt.is_set():
            self._reload_history()
            self._halt.wait(POLL_S)

    def _reload_history(self):
        now = time.monotonic()
        if now - self._last_history < HISTORY_EVERY_S:
            return
        self._last_history = now
        try:
            self.history = ec.load_history(SESSIONS_DIR)
            self.harvest_stats = ec.load_harvest_stats(SESSIONS_DIR)
            self.sowing_stats = ec.load_sowing_stats(SESSIONS_DIR)
            self.history_stamp = time.time()
            self.save_info = ec.read_savegame_info()
        except Exception as e:   # un .jsonl raro no debe matar el hilo
            print('historial:', e, file=sys.stderr)


def build_feed(pipe):
    """Abre la pipe como servidor. Si no se puede (otra GUI abierta, o SimHub con la pipe), se sale con el motivo."""
    local = ts.LocalSource(ts.resolve_pipe_name(pipe), SESSIONS_DIR, VALIDATION_LOG_DIR)
    if not local.open():
        raise SystemExit(local.error)
    return LocalFeed(local)


# ── Monitor donde se abre la ventana (punto 12) ──────────────────────────────

def list_monitors():
    """
    Monitores de Windows como [(x, y, ancho, alto, principal)] del área de trabajo (sin la barra de tareas), en el
    orden de Windows. Lista vacía si no se pueden consultar (otro sistema, error de ctypes).
    """
    if sys.platform != 'win32':
        return []
    try:
        from ctypes import wintypes

        class MONITORINFO(ctypes.Structure):
            _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', wintypes.RECT), ('rcWork', wintypes.RECT),
                        ('dwFlags', wintypes.DWORD)]

        user32 = ctypes.windll.user32
        out = []
        proc_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                                    wintypes.LPARAM)

        def cb(hmon, _hdc, _rect, _data):
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                r = mi.rcWork
                out.append((r.left, r.top, r.right - r.left, r.bottom - r.top, bool(mi.dwFlags & 1)))
            return True

        user32.EnumDisplayMonitors(None, None, proc_t(cb), 0)
        return out
    except (AttributeError, OSError, ValueError):
        return []


def pick_monitor(monitors, number):
    """
    Monitor `number` (1 = el principal, 2 = el siguiente por la izquierda…). Si no existe, el principal.
    Devuelve (x, y, ancho, alto) o None si no hay lista.
    """
    if not monitors:
        return None
    primary = [m for m in monitors if m[4]] or monitors[:1]
    others = sorted((m for m in monitors if m is not primary[0]), key=lambda m: (m[0], m[1]))
    ordered = primary + others
    m = ordered[number - 1] if 1 <= number <= len(ordered) else ordered[0]
    return m[:4]


def place_window(win, number):
    """Coloca la ventana en el monitor pedido y la maximiza allí."""
    area = pick_monitor(list_monitors(), number)
    if area is None:
        return
    x, y, w, h = area
    win.geometry('%dx%d+%d+%d' % (min(1600, w), min(900, h), x + 20, y + 20))
    win.update_idletasks()
    try:
        win.wm_state('zoomed')         # Windows maximiza en el monitor donde está la ventana (App tapa .state)
    except tk.TclError:
        win.geometry('%dx%d+%d+%d' % (w, h, x, y))


# ── Widgets de ayuda ─────────────────────────────────────────────────────────

class Panel(tk.Frame):
    def __init__(self, parent, title, accent=LIME):
        super().__init__(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        head = tk.Frame(self, bg=CARD)
        head.pack(fill='x', padx=10, pady=(7, 2))
        tk.Frame(head, bg=accent, width=4, height=12).pack(side='left', padx=(0, 7))
        tk.Label(head, text=title.upper(), bg=CARD, fg=SEC, font=F_TITLE).pack(side='left')
        self.sub = tk.Label(head, text='', bg=CARD, fg=MUTED, font=F_SMALL)
        self.sub.pack(side='right')
        self.body = tk.Frame(self, bg=CARD)
        self.body.pack(fill='both', expand=True, padx=8, pady=(0, 8))


class Tile(tk.Frame):
    def __init__(self, parent, label):
        super().__init__(parent, bg=CARD2, highlightthickness=1, highlightbackground=BORDER)
        self.title = tk.Label(self, text=label, bg=CARD2, fg=SEC, font=F_SMALL, anchor='w')
        self.title.pack(fill='x', padx=8, pady=(4, 0))
        self.value = tk.Label(self, text='—', bg=CARD2, fg=TXT, font=F_MED, anchor='w')
        self.value.pack(fill='x', padx=8, pady=(0, 4))

    def set(self, text, color=TXT):
        self.value.config(text=text, fg=color)


# Qué significa cada casilla del panel de combustible en trabajo y en transporte
FUEL_TITLES = {
    'work': {'haph': 'Superficie (ha/h)', 'lpha': 'Combustible (L/ha)', 'cost': 'Coste (€/ha)', 'auto': 'Autonomía depósito',
             's_time': 'Tiempo trabajando', 's_ha': 'Hectáreas sesión', 's_lpha': 'L/ha sesión', 's_cost': 'Coste sesión',
             'session': 'SESIÓN (se acumula solo con la herramienta trabajando)'},
    'transport': {'haph': 'Carga transportada', 'lpha': 'Combustible (L/100 km)', 'cost': 'Coste (€/100 km)',
                  'auto': 'Autonomía (km)', 's_time': 'Tiempo en ruta', 's_ha': 'Distancia sesión (km)',
                  's_lpha': 'L/100 km sesión', 's_cost': 'Coste sesión',
                  'session': 'SESIÓN DE TRANSPORTE (solo cuando circulas sin trabajar)'},
}
CARGO_LABELS = {'empty': 'vacío', 'loaded': 'cargado'}


def make_canvas(parent):
    return tk.Canvas(parent, bg=CARD, highlightthickness=0)


# ── Aplicación ───────────────────────────────────────────────────────────────

class App(tk.Tk):
    def __init__(self, feed):
        super().__init__()
        self.feed = feed
        self.title('TecnicFarming · Eficiencia v2')
        self.configure(bg=BG)
        self.geometry('1600x900')
        self.minsize(1280, 720)

        self.cfg = ec.load_config(CONFIG_PATH)
        self.acc = ec.SessionAccumulator()         # trabajo en campo
        self.acc_t = ec.SessionAccumulator()       # transporte (se cuenta aparte: L/100 km, no L/ha)
        self.harvest = ec.HarvestTracker()         # modo cosechadora (caudal de grano, t/ha, L/t...)
        self.sowing = ec.SowingTracker()           # modo siembra (dosis real de semilla y abono, autonomía)
        self._fuel_mode = None
        self.last_ts = None
        self.state = None            # último resultado de analyze_live
        self.payload = {}
        self.hist_scope = None
        self.hist = None
        self.focus = None            # grupo del historial elegido en la tabla
        self.impl_key = None
        self.table_sig = None
        self.tracker = ec.FieldTracker()
        self._rec_campo = None

        self._style()
        self._build()
        self.after(UI_MS, self._tick)
        self.protocol('WM_DELETE_WINDOW', self._close)

    # ── estilo ────────────────────────────────────────────────────────────
    def _style(self):
        s = ttk.Style(self)
        s.theme_use('clam')
        s.configure('Treeview', background=CARD2, fieldbackground=CARD2, foreground=TXT, rowheight=22,
                    bordercolor=BORDER, borderwidth=0, font=F_SMALL)
        s.configure('Treeview.Heading', background=CARD, foreground=SEC, relief='flat', font=F_SMALL)
        s.map('Treeview', background=[('selected', '#2c3b22')], foreground=[('selected', LIME)])
        s.map('Treeview.Heading', background=[('active', CARD2)])
        s.configure('TCombobox', fieldbackground=CARD2, background=CARD2, foreground=TXT, arrowcolor=SEC,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
        s.map('TCombobox', fieldbackground=[('readonly', CARD2)], foreground=[('readonly', TXT)])
        self.option_add('*TCombobox*Listbox.background', CARD2)
        self.option_add('*TCombobox*Listbox.foreground', TXT)

    # ── construcción de la pantalla ───────────────────────────────────────
    def _build(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=11)
        self.grid_rowconfigure(2, weight=10)

        self._build_topbar()

        row1 = tk.Frame(self, bg=BG)
        row1.grid(row=1, column=0, sticky='nsew', padx=8, pady=(6, 3))
        row2 = tk.Frame(self, bg=BG)
        row2.grid(row=2, column=0, sticky='nsew', padx=8, pady=(3, 4))
        for row, weights in ((row1, (28, 44, 28)), (row2, (36, 24, 40))):
            row.grid_rowconfigure(0, weight=1)
            for i, w in enumerate(weights):
                row.grid_columnconfigure(i, weight=w, uniform=str(id(row)))

        # Fila 1: puntuación · asesor de velocidad · combustible y sesión
        self.p_score = Panel(row1, 'Puntuación de eficiencia', LIME)
        self.p_score.grid(row=0, column=0, sticky='nsew', padx=(0, 3))
        self.cv_score = make_canvas(self.p_score.body)
        self.cv_score.pack(fill='both', expand=True)

        self.p_speed = Panel(row1, 'Velocidad ideal · carga · patinaje', TEAL)
        self.p_speed.grid(row=0, column=1, sticky='nsew', padx=3)
        self.p_speed.body.grid_rowconfigure(0, weight=5)
        self.p_speed.body.grid_rowconfigure(1, weight=3)
        self.p_speed.body.grid_columnconfigure(0, weight=1)
        self.cv_speed = make_canvas(self.p_speed.body)
        self.cv_speed.grid(row=0, column=0, sticky='nsew')
        self.txt_advice = tk.Text(self.p_speed.body, bg=CARD, fg=TXT, font=F_BASE, relief='flat', height=5,
                                  wrap='word', cursor='arrow', highlightthickness=0, padx=4, pady=2)
        self.txt_advice.grid(row=1, column=0, sticky='nsew')
        for sev, color in STATUS_COLOR.items():
            self.txt_advice.tag_configure(sev, foreground=color)
        self.txt_advice.tag_configure('dot', font=('Segoe UI', 11, 'bold'))
        self.txt_advice.config(state='disabled')

        self.p_fuel = Panel(row1, 'Combustible y coste', AMBER)
        self.p_fuel.grid(row=0, column=2, sticky='nsew', padx=(3, 0))
        self._build_fuel(self.p_fuel.body)

        # Modo cosechadora: ocupa la celda del combustible mientras el vehículo tenga depósito de grano (tankCapacityL > 0)
        self.p_harvest = Panel(row1, 'Cosecha', LIME)
        self.p_harvest.grid(row=0, column=2, sticky='nsew', padx=(3, 0))
        self._build_harvest(self.p_harvest.body)
        self.p_harvest.grid_remove()
        # Modo siembra: ídem mientras haya una sembradora con tolva de semilla (seedCapacityL > 0)
        self.p_sow = Panel(row1, 'Siembra', LIME)
        self.p_sow.grid(row=0, column=2, sticky='nsew', padx=(3, 0))
        self._build_sowing(self.p_sow.body)
        self.p_sow.grid_remove()
        self._side = 'fuel'          # qué panel ocupa la tercera celda: fuel | harvest | sow

        # Fila 2: histórico · protección · tabla vehículo × campo
        self.p_chart = Panel(row2, 'Histórico: consumo por velocidad', TEAL)
        self.p_chart.grid(row=0, column=0, sticky='nsew', padx=(0, 3))
        self.cv_chart = make_canvas(self.p_chart.body)
        self.cv_chart.pack(fill='both', expand=True)

        self.p_prot = Panel(row2, 'Protección de maquinaria', RED)
        self.p_prot.grid(row=0, column=1, sticky='nsew', padx=3)
        self.cv_prot = make_canvas(self.p_prot.body)
        self.cv_prot.pack(fill='both', expand=True)

        self.p_table = Panel(row2, 'Vehículo × herramienta × campo', LIME)
        self.p_table.grid(row=0, column=2, sticky='nsew', padx=(3, 0))
        self._build_table(self.p_table.body)

        # Barra de estado
        self.status = tk.Label(self, text='', bg=BG, fg=SEC, font=F_SMALL, anchor='w')
        self.status.grid(row=3, column=0, sticky='ew', padx=12, pady=(0, 4))

    def _build_topbar(self):
        bar = tk.Frame(self, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        bar.grid(row=0, column=0, sticky='ew', padx=8, pady=(8, 0))

        tk.Label(bar, text='FS', bg=LIME, fg=BG, font=('Segoe UI Black', 11), width=3).pack(side='left', padx=(8, 8), pady=6)
        tk.Label(bar, text='Eficiencia v2', bg=CARD, fg=LIME, font=('Segoe UI Semibold', 13)).pack(side='left')

        self.lbl_conn = tk.Label(bar, text='● Conectando…', bg=CARD, fg=AMBER, font=F_BOLD)
        self.lbl_conn.pack(side='left', padx=(16, 12))

        self.lbl_vehicle = self._info(bar, 'Vehículo')
        self.lbl_impl = self._info(bar, 'Herramienta')
        self.lbl_work = self._info(bar, 'Trabajo')

        # Controles a la derecha
        self.btn_reset = tk.Button(bar, text='Reiniciar sesión', bg=CARD2, fg=TXT, relief='flat', font=F_SMALL,
                                   activebackground=BORDER, activeforeground=TXT, command=self._reset_session)
        self.btn_reset.pack(side='right', padx=8, pady=6)

        # Casillas vacías = automático (lo detecta el mod en el juego); escribir un valor lo fuerza a mano
        self.var_price = tk.StringVar(value=self._fmt_num(self.cfg['price_manual']))
        self.var_width = tk.StringVar()
        self.var_max = tk.StringVar()
        self.var_campo = tk.StringVar(value='Auto')
        _, self.lbl_price = self._entry(bar, 'Gasoil €/L', self.var_price, self._save_price)
        _, self.lbl_max = self._entry(bar, 'Vel. máx. km/h', self.var_max, self._save_impl)
        _, self.lbl_width = self._entry(bar, 'Ancho m', self.var_width, self._save_impl)

        box = tk.Frame(bar, bg=CARD)
        box.pack(side='right', padx=6)
        self.lbl_campo = tk.Label(box, text='Campo', bg=CARD, fg=SEC, font=F_SMALL)
        self.lbl_campo.pack(anchor='w')
        self.cmb_campo = ttk.Combobox(box, textvariable=self.var_campo, state='readonly', width=11,
                                      values=['Auto', 'Sin campo'] + ['Campo %d' % i for i in range(1, 39)])
        self.cmb_campo.pack()
        self.cmb_campo.bind('<<ComboboxSelected>>', lambda e: self._on_campo())

    def _info(self, parent, label):
        box = tk.Frame(parent, bg=CARD)
        box.pack(side='left', padx=8)
        tk.Label(box, text=label, bg=CARD, fg=SEC, font=F_SMALL).pack(anchor='w')
        lbl = tk.Label(box, text='—', bg=CARD, fg=TXT, font=F_BOLD, anchor='w')
        lbl.pack(anchor='w')
        return lbl

    def _entry(self, parent, label, var, on_commit):
        box = tk.Frame(parent, bg=CARD)
        box.pack(side='right', padx=6)
        lbl = tk.Label(box, text=label, bg=CARD, fg=SEC, font=F_SMALL)
        lbl.pack(anchor='w')
        e = tk.Entry(box, textvariable=var, width=9, bg=CARD2, fg=TXT, insertbackground=TXT, relief='flat',
                     font=F_BASE, highlightthickness=1, highlightbackground=BORDER, highlightcolor=LIME)
        e.pack()
        e.bind('<Return>', lambda ev: (on_commit(), self.focus_set()))
        e.bind('<FocusOut>', lambda ev: on_commit())
        return e, lbl

    def _build_fuel(self, body):
        body.grid_columnconfigure((0, 1), weight=1, uniform='f')
        self.tiles = {}
        live = [('lph', 'Consumo (L/h)'), ('haph', 'Superficie (ha/h)'), ('lpha', 'Combustible (L/ha)'),
                ('cost', 'Coste (€/ha)'), ('auto', 'Autonomía depósito'), ('tank', 'Depósito')]
        sess = [('s_time', 'Tiempo trabajando'), ('s_l', 'Litros sesión'), ('s_ha', 'Hectáreas sesión'),
                ('s_lpha', 'L/ha sesión'), ('s_cost', 'Coste sesión'), ('s_score', 'Puntuación media'),
                ('s_over', '% en sobrecarga'), ('s_slip', '% con patinaje alto')]
        r = 0
        tk.Label(body, text='AHORA', bg=CARD, fg=MUTED, font=F_SMALL).grid(row=r, column=0, sticky='w', padx=2)
        r += 1
        for i, (key, label) in enumerate(live):
            t = Tile(body, label)
            t.grid(row=r + i // 2, column=i % 2, sticky='nsew', padx=2, pady=2)
            self.tiles[key] = t
        r += (len(live) + 1) // 2
        self.lbl_session = tk.Label(body, text=FUEL_TITLES['work']['session'], bg=CARD, fg=MUTED, font=F_SMALL)
        self.lbl_session.grid(row=r, column=0, columnspan=2, sticky='w', padx=2, pady=(4, 0))
        r += 1
        for i, (key, label) in enumerate(sess):
            t = Tile(body, label)
            t.grid(row=r + i // 2, column=i % 2, sticky='nsew', padx=2, pady=2)
            self.tiles[key] = t
        for rr in range(body.grid_size()[1]):
            if rr not in (0, 1 + (len(live) + 1) // 2):
                body.grid_rowconfigure(rr, weight=1)

    @staticmethod
    def _build_tiles(body, live, sess, sess_title):
        """Rejilla de casillas en dos columnas: 'AHORA' y la sesión. Devuelve {clave: Tile}."""
        body.grid_columnconfigure((0, 1), weight=1, uniform=str(id(body)))
        tiles = {}
        r = 0
        tk.Label(body, text='AHORA', bg=CARD, fg=MUTED, font=F_SMALL).grid(row=r, column=0, sticky='w', padx=2)
        r += 1
        for i, (key, label) in enumerate(live):
            t = Tile(body, label)
            t.grid(row=r + i // 2, column=i % 2, sticky='nsew', padx=2, pady=2)
            tiles[key] = t
        r += (len(live) + 1) // 2
        tk.Label(body, text=sess_title, bg=CARD, fg=MUTED, font=F_SMALL).grid(
            row=r, column=0, columnspan=2, sticky='w', padx=2, pady=(4, 0))
        r += 1
        for i, (key, label) in enumerate(sess):
            t = Tile(body, label)
            t.grid(row=r + i // 2, column=i % 2, sticky='nsew', padx=2, pady=2)
            tiles[key] = t
        for rr in range(body.grid_size()[1]):
            if rr not in (0, 1 + (len(live) + 1) // 2):
                body.grid_rowconfigure(rr, weight=1)
        return tiles

    def _build_harvest(self, body):
        live = [('state', 'Estado'), ('tank', 'Tolva'), ('flow', 'Caudal de grano (t/h)'), ('area', 'Superficie (ha/h)'),
                ('yield', 'Rendimiento (t/ha)'), ('full', 'Tolva llena en'), ('lpha', 'Combustible (L/ha)'),
                ('lpt', 'Combustible (L/t)')]
        sess = [('s_ha', 'Hectáreas sesión'), ('s_t', 'Grano sesión (t)'), ('s_l', 'Litros sesión'),
                ('s_tth', 'Tiempo trillando (% del total)'), ('s_idle', 'Cabezal bajado sin trillar')]
        self.htiles = self._build_tiles(body, live, sess, 'SESIÓN (solo cuenta mientras trillas)')

    def _build_sowing(self, body):
        live = [('state', 'Estado'), ('seed', 'Semilla'), ('rate', 'Dosis semilla (L/ha)'), ('seed_left', 'Semilla para'),
                ('fert', 'Abono'), ('field', 'Campo'), ('area', 'Superficie (ha/h)'), ('cost', 'Coste (€/ha)')]
        sess = [('s_ha', 'Hectáreas sembradas'), ('s_seed', 'Semilla gastada (L · L/ha)'), ('s_fuel', 'Gasoil (L · L/ha)'),
                ('s_time', 'Tiempo sembrando (% del total)')]
        self.stiles = self._build_tiles(body, live, sess, 'SESIÓN (solo cuenta mientras siembras)')

    def _set_side(self, side):
        """Qué panel ocupa la tercera celda de la primera fila: combustible, cosecha o siembra."""
        if side == self._side:
            return
        panels = {'fuel': self.p_fuel, 'harvest': self.p_harvest, 'sow': self.p_sow}
        panels[self._side].grid_remove()
        panels[side].grid()
        self._side = side

    def _fill_sowing(self, sv, d):
        """Casillas del modo siembra. `sv` = resultado de SowingTracker.update. El valor va corto (letra grande) y el
        detalle en el título de la casilla."""
        T, s = self.stiles, sv['session']
        T['state'].set('Sembrando' if sv['state'] == 'sowing' else 'Parada', LIME if sv['state'] == 'sowing' else SEC)
        T['state'].title.config(text='Estado' + (' · ' + crop_label(sv['crop']) if sv['crop'] else ''))
        pct = sv['seed_pct']
        T['seed'].set('%.0f %% · %d L' % (pct, sv['seed_l']), RED if pct <= 5 else AMBER if pct <= 15 else TXT)

        # Dosis medida (lo que baja la tolva) frente al histórico de esta sembradora y cultivo, y la nominal del juego
        ref = ec.select_sowing_stats(self.feed.sowing_stats, self._campo(), sv['crop'], d.get('implementName') or '')
        extra = (['hist. %.0f' % ref['seed_l_ha']] if ref else []) + \
                (['nominal %.0f' % sv['seed_rate_nominal']] if sv['seed_rate_nominal'] else [])
        T['rate'].title.config(text='Dosis L/ha' + ('' if not extra else ' · ' + ' · '.join(extra)))
        if sv['seed_rate_l_ha'] is not None:
            T['rate'].set(fmt(sv['seed_rate_l_ha'], 0))
        else:
            T['rate'].set('midiendo…', MUTED)

        field = sv['field']
        warn_seed = field is not None and field['seed_enough'] is False
        if sv['seed_ha_left'] is None:
            T['seed_left'].set('—')
        else:
            txt = '%.1f ha' % sv['seed_ha_left'] + ('' if sv['seed_min_left'] is None else ' · %d min' % sv['seed_min_left'])
            T['seed_left'].set(txt, RED if warn_seed else TXT)
        T['seed_left'].title.config(text='Semilla para' + (' · NO acaba el campo' if warn_seed else ''))

        fert = sv['fert']
        if fert is None:
            T['fert'].set('sin abonadora', MUTED)
            T['fert'].title.config(text='Abono')
        else:
            short = field is not None and field['fert_enough'] is False
            T['fert'].set('%.0f %% · %s L/ha' % (fert['pct'], fmt(fert['rate_l_ha'], 0)),
                          RED if short or fert['pct'] <= 5 else AMBER if fert['pct'] <= 15 else TXT)
            T['fert'].title.config(text='Abono' + ('' if fert['ha_left'] is None else ' · para %.1f ha' % fert['ha_left']) +
                                   (' · NO acaba el campo' if short else ''))
        if field is None:
            T['field'].set('—', MUTED)
            T['field'].title.config(text='Campo')
        else:
            T['field'].set('faltan %.1f ha' % field['left_ha'])
            T['field'].title.config(text='Campo %s · %.1f ha' % (d.get('fieldId'), field['area_ha']))
        T['area'].set(fmt(sv['area_ha_h'], 2) if sv['state'] == 'sowing' else '—')
        T['cost'].set(fmt(sv['cost_per_ha'], 0))
        T['cost'].title.config(text='€/ha · semilla%s + gasoil' % (' + abono' if fert else ''))

        T['s_ha'].set(fmt(s['area_ha'], 2))
        T['s_seed'].set(fmt(s['seed_l'], 0) + ('' if s['seed_l_ha'] is None else ' · %.0f L/ha' % s['seed_l_ha']))
        T['s_fuel'].set(fmt(s['fuel_l'], 1) + ('' if s['fuel_l_ha'] is None else ' · %.1f' % s['fuel_l_ha']))
        T['s_time'].set('%.1f min' % s['work_min'] + ('' if s['work_pct'] is None else ' · %.0f %%' % s['work_pct']))

    def _fill_harvest(self, hv, d=None):
        """Casillas del modo cosechadora. `hv` = resultado de HarvestTracker.update."""
        T, s = self.htiles, hv['session']
        state = {'harvesting': ('Trillando', LIME), 'header_idle': ('Cabezal bajado sin trillar', AMBER),
                 'idle': ('Parada / desplazamiento', SEC)}[hv['state']]
        T['state'].set(*state)
        pct = hv['tank_pct']
        T['tank'].set('%.0f %% · %.1f t' % (pct, hv['tank_t']), RED if pct >= 95 else AMBER if pct >= 80 else TXT)
        T['flow'].set(fmt(hv['flow_t_h'], 1))
        T['area'].set(fmt(hv['area_ha_h'], 2) if hv['state'] == 'harvesting' else '—')
        # Rendimiento: el actual y, al lado, el histórico del campo (o del cultivo si el campo no tiene datos)
        ref = ec.select_harvest_stats(self.feed.harvest_stats, self._campo(), (d or {}).get('cropType'))
        ytxt, ycol = fmt(hv['yield_t_ha'], 2), TXT
        if ref:
            ytxt += ' · hist. %.2f' % ref['yield_t_ha']
            if hv['yield_t_ha'] is not None and hv['yield_t_ha'] < 0.85 * ref['yield_t_ha']:
                ycol = AMBER                      # claramente por debajo de lo habitual en este campo/cultivo
        T['yield'].set(ytxt, ycol)
        T['yield'].title.config(text='Rendimiento (t/ha)' + ('' if not ref else ' · histórico del ' + ref['scope']))
        full = hv['full_in_min']
        if hv['tank_pct'] >= 95:
            T['full'].set('¡Descarga ya!', RED)
        else:
            T['full'].set('—' if full is None else '%.0f min' % full,
                          RED if full is not None and full < 2 else AMBER if full is not None and full < 5 else TXT)
        T['lpha'].set(fmt(hv['l_per_ha'], 1))
        T['lpt'].set(fmt(hv['l_per_t'], 1))
        T['s_ha'].set(fmt(s['area_ha'], 2))
        T['s_t'].set(fmt(s['grain_t'], 2))
        T['s_l'].set(fmt(s['fuel_l'], 1))
        T['s_tth'].set('%.1f min' % s['work_min'] + ('' if s['work_pct'] is None else ' · %.0f %%' % s['work_pct']))
        T['s_idle'].set('%.1f min' % s['idle_min'], AMBER if s['idle_min'] > 0.2 * max(s['work_min'], 1.0) else TXT)

    def _build_table(self, body):
        cols = ('veh', 'impl', 'campo', 'ses', 'vel', 'load', 'lh', 'lha', 'best')
        heads = ('Vehículo', 'Herramienta', 'Campo', 'Ses.', 'km/h', 'Carga', 'L/h', 'L/ha', 'Mejor')
        widths = (120, 140, 46, 30, 40, 44, 36, 58, 42)
        self.tree = ttk.Treeview(body, columns=cols, show='headings', selectmode='browse')
        for c, h, w in zip(cols, heads, widths):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, minwidth=30, stretch=c in ('veh', 'impl'), anchor='w' if c in ('veh', 'impl') else 'e')
        sb = ttk.Scrollbar(body, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')
        self.tree.tag_configure('live', foreground=LIME)
        self.tree.bind('<<TreeviewSelect>>', self._on_pick)

    # ── configuración por herramienta ─────────────────────────────────────
    @staticmethod
    def _fmt_num(v):
        return '' if not v else ('%g' % v)

    @staticmethod
    def _parse(var, default=0.0):
        try:
            v = float(var.get().replace(',', '.'))
            return v if v >= 0 else default
        except ValueError:
            return default

    def _impl_cfg(self, key=None):
        return self.cfg['implements'].get(key if key is not None else self.impl_key or '', {})

    def _save_price(self):
        self.cfg['price_manual'] = self._parse(self.var_price, 0.0)    # vacío = automático
        self._persist()

    def _save_impl(self):
        if self.impl_key is None:
            return
        entry = {'width': self._parse(self.var_width), 'max_speed': self._parse(self.var_max)}
        auto = self._impl_cfg().get('auto_width')
        if auto:
            entry['auto_width'] = auto
        self.cfg['implements'][self.impl_key] = entry
        self._persist()

    def _persist(self):
        try:
            ec.save_config(CONFIG_PATH, self.cfg)
        except OSError as e:
            self.status.config(text='No se pudo guardar la configuración: %s' % e)

    def _sync_impl_entries(self, key):
        """Al cambiar de herramienta cargamos sus valores guardados."""
        if key == self.impl_key:
            return
        self.impl_key = key
        c = self._impl_cfg(key)
        self.var_width.set(self._fmt_num(c.get('width')))
        self.var_max.set(self._fmt_num(c.get('max_speed')))
        self.acc.reset()
        self.acc_t.reset()

    def _campo(self):
        """Campo efectivo: el elegido a mano o, en 'Auto', el que detecta el mod por la posición."""
        v = self.var_campo.get()
        if v == 'Auto':
            return self.tracker.field
        return int(v.split()[1]) if v.startswith('Campo ') else None

    def _sync_recorder_campo(self):
        """En modo local el campo efectivo es también donde se graba (se actualiza solo en 'Auto')."""
        campo = self._campo()
        if self.feed.recorder is not None and campo != self._rec_campo:
            self.feed.recorder.set_campo(campo)
        self._rec_campo = campo

    def _on_campo(self):
        self._sync_recorder_campo()
        self.focus = None
        self.tree.selection_remove(self.tree.selection())

    def _reset_session(self):
        self.acc.reset()
        self.acc_t.reset()

    def _on_pick(self, _event):
        sel = self.tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        groups = self.feed.history
        if idx < len(groups):
            self.focus = groups[idx]

    def _close(self):
        self.feed.stop()
        self.destroy()

    # ── ciclo de actualización ────────────────────────────────────────────
    def _tick(self):
        try:
            self.refresh()
        except Exception as e:   # la GUI debe seguir viva aunque falle un frame
            import traceback
            traceback.print_exc()
            self.status.config(text='Error: %s' % e)
        self.after(UI_MS, self._tick)

    def refresh(self):
        fresh = self.feed.payload is not None and (time.monotonic() - self.feed.stamp) < STALE_S
        d = self.feed.payload if fresh else None
        self._draw_connection(d)
        if d is None:
            self.apply({})
            self.last_ts = None
        else:
            now = time.monotonic()
            dt = 0.0 if self.last_ts is None else now - self.last_ts
            self.last_ts = now
            self.apply(d, dt)

    def apply(self, d, dt=0.0):
        """Calcula y dibuja una muestra. `dt` = segundos desde la anterior (para la sesión)."""
        self.payload = d
        veh = d.get('vehicleName') or ''
        impl = d.get('implementName') or ''
        work = (d.get('workType') or '').upper()
        if d:   # sin datos (juego desconectado) se conserva la herramienta y la sesión en curso
            self._sync_impl_entries(impl or '(sin implemento)')
        if d:
            self.tracker.update(d.get('fieldId'), time.monotonic())
            self._sync_recorder_campo()
        c = self._impl_cfg()
        width, width_src = ec.effective_width(d, c)
        price, price_src = ec.effective_price(d, self.cfg, self.feed.save_info)
        max_speed = c.get('max_speed', 0.0) or None
        self._remember_auto_width(d)
        self._update_auto_labels(d, c, width_src, price_src, price)

        hist_alt = None
        if d and ec.work_mode(d) == 'transport':
            # Transporte: historial del mismo estado de carga (vacío/cargado) y, para comparar, el del otro estado
            cargo = ec.cargo_state(d.get('cargoPct'), d.get('cargoMassT'))
            other = 'loaded' if cargo == 'empty' else 'empty'
            self.hist, self.hist_scope = ec.select_history(self.feed.history, veh, impl, 'TRANSPORT', None,
                                                           cargo=cargo, any_implement=True)
            hist_alt, _ = ec.select_history(self.feed.history, veh, impl, 'TRANSPORT', None, cargo=other, any_implement=True)
        else:
            self.hist, self.hist_scope = ec.select_history(self.feed.history, veh, impl, work, self._campo())
        st = ec.analyze_live(d, width, max_speed, price, self.hist, hist_alt)
        self.state = st
        self.acc.update(d, dt, width, st['score'])
        self.acc_t.update(d, dt, 0.0, st['score'], transport=True)

        self.lbl_vehicle.config(text=veh or '—')
        self.lbl_impl.config(text=(impl or 'Sin implemento') if d else '—')
        if st['transport']:
            self.lbl_work.config(text='Transporte · ' + CARGO_LABELS[st['cargo']] +
                                 (' %.0f %%' % st['cargo_pct'] if st['cargo'] == 'loaded' else ''))
        else:
            self.lbl_work.config(text=WORK_LABELS.get(work, work or '—'))

        self._draw_score(st)
        self._draw_speed(st)
        self._fill_advice(st)
        self._fill_fuel(st, width, price)
        if d:   # sin datos se conserva lo último, como el resto de paneles
            now = time.monotonic()
            hv = self.harvest.update(d, now)
            sv = self.sowing.update(d, now, self._campo(), price) if hv is None else None
            self._set_side('harvest' if hv else 'sow' if sv else 'fuel')
            if hv:
                self._fill_harvest(hv, d)
            elif sv:
                self._fill_sowing(sv, d)
        self._draw_chart(st, width)
        self._draw_protection(st)
        self._fill_table(st, width)
        self._draw_footer()

    def _remember_auto_width(self, d):
        """Guarda el último ancho detectado por herramienta: la tabla lo usa para calcular L/ha de otras combinaciones."""
        if d and d.get('telemetrySource') == 'mock':
            return                     # el simulador no debe ensuciar la configuración real
        auto = round(ec._num(d.get('workWidth')), 1) if d else 0.0
        if auto > 0 and self.impl_key and abs(self._impl_cfg().get('auto_width', 0.0) - auto) >= 0.05:
            entry = dict(self._impl_cfg()) or {'width': 0.0, 'max_speed': 0.0}
            entry['auto_width'] = auto
            self.cfg['implements'][self.impl_key] = entry
            self._persist()

    def _update_auto_labels(self, d, impl_cfg, width_src, price_src, price):
        """Las etiquetas de las casillas dicen qué valor se está usando y de dónde sale."""
        auto_w = ec._num(d.get('workWidth')) if d else 0.0
        if width_src == 'manual':
            self.lbl_width.config(text='Ancho m · manual' + (' (juego %.1f)' % auto_w if auto_w > 0 else ''))
        elif width_src == 'juego':
            self.lbl_width.config(text='Ancho m · auto %.1f' % auto_w)
        else:
            self.lbl_width.config(text='Ancho m · sin detectar')
        self.lbl_price.config(text='Gasoil €/L · %s %.2f' % ('manual' if price_src == 'manual' else 'auto', price))
        lim = ec.game_speed_limit(d) if d else None
        manual_max = impl_cfg.get('max_speed', 0.0)
        self.lbl_max.config(text='Vel. máx. · ' + ('manual' if manual_max else ('juego %g' % round(lim, 1) if lim else 'estimada')))
        if self.var_campo.get() == 'Auto':
            self.lbl_campo.config(text='Campo · auto ' + ('%d' % self.tracker.field if self.tracker.field else 'no detectado'))
        else:
            self.lbl_campo.config(text='Campo · manual')

    def _draw_connection(self, d):
        if d is None:
            self.lbl_conn.config(text='● Sin datos', fg=RED)
        elif not d.get('isRealData'):
            self.lbl_conn.config(text='● Esperando a FS25', fg=AMBER)
        elif d.get('telemetrySource') == 'mock':
            self.lbl_conn.config(text='● Simulado (no se graba)', fg=AMBER)
        else:
            self.lbl_conn.config(text='● FS25 en vivo', fg=LIME)

    def _draw_footer(self):
        h = len(self.feed.history)
        when = time.strftime('%H:%M:%S', time.localtime(self.feed.history_stamp)) if self.feed.history_stamp else '—'
        st = self.state or {}
        if st.get('transport'):
            scope = 'transporte %s%s' % (CARGO_LABELS.get(st.get('cargo'), ''), ' (otro remolque)' if self.hist_scope == 'vehiculo' else '')
        else:
            scope = {'campo': 'este campo', 'todos': 'todos los campos'}.get(self.hist_scope)
        ref = ('Velocidad de referencia: historial de %s (%d muestras)' % (scope, self.hist['samples'])) if self.hist \
            else 'Velocidad de referencia: valores de referencia (aún sin historial suficiente)'
        rec = self.feed.recorder
        if rec.error:
            grab = 'Grabación: ' + rec.error
        elif self.payload.get('isRecording'):
            if st.get('transport'):
                grab = '● Grabando transporte %s (%d muestras)' % (CARGO_LABELS.get(st.get('cargo'), ''), rec.samples)
            else:
                grab = '● Grabando en %s (%d muestras)' % ('sin campo' if rec.campo < 1 else 'campo %d' % rec.campo, rec.samples)
        else:
            grab = 'Grabación en espera (trabajando con el apero bajado, o circulando a más de %g km/h)' % ec.TRANSPORT_MIN_SPEED
        parts = [grab]
        if self.payload == {} and self.feed.error:       # sin datos: el detalle va aquí y no en la barra superior
            parts.insert(0, self.feed.error)
        save = self.feed.save_info
        if save and save.get('map'):
            parts.append('Partida: %s · dificultad %s · consumo %s' % (
                save['map'], (save.get('difficulty') or '—').lower(), ec.FUEL_USAGE_LABELS.get(save.get('fuel_usage'), '—')))
        parts.append(ref)
        parts.append('%d combinaciones en historial (%s)' % (h, when))
        self.status.config(text='   ·   '.join(parts))

    # ── panel: puntuación ─────────────────────────────────────────────────
    def _draw_score(self, st):
        cv = self.cv_score
        cv.delete('all')
        w, h = cv.winfo_width(), cv.winfo_height()
        if w < 50 or h < 50:
            return
        ring_h = int(h * 0.50)
        r = max(20, min(w * 0.4, ring_h * 0.45))
        cx, cy = w / 2, ring_h / 2 + 4
        box = (cx - r, cy - r, cx + r, cy + r)
        score = st['score']
        cv.create_arc(*box, start=0, extent=359.9, style='arc', width=14, outline=CARD2)
        if score is not None:
            cv.create_arc(*box, start=90, extent=-3.599 * max(score, 0.5), style='arc', width=14, outline=score_color(score))
        cv.create_text(cx, cy - 6, text='—' if score is None else str(score), fill=score_color(score), font=('Segoe UI Semibold', int(max(18, r * 0.55))))
        cv.create_text(cx, cy + r * 0.45, text=st['grade'].upper(), fill=SEC, font=F_SMALL)

        names = [('load', 'Carga motor'), ('speed', 'Velocidad'), ('slip', 'Patinaje'), ('rpm', 'Régimen RPM'),
                 ('fuel', 'Comb./100 km' if st['transport'] else 'Combustible/ha')]
        y0 = ring_h + 14
        row_h = max(22, (h - y0 - 6) / len(names))
        lab_w, val_w = 96, 36
        x0, x1 = 10 + lab_w, w - 10 - val_w
        for i, (k, label) in enumerate(names):
            y = y0 + i * row_h + row_h / 2
            v = st['parts'].get(k)
            cv.create_text(10, y, text=label, anchor='w', fill=SEC, font=F_SMALL)
            cv.create_rectangle(x0, y - 5, x1, y + 5, fill=CARD2, outline='')
            if v is not None:
                cv.create_rectangle(x0, y - 5, x0 + (x1 - x0) * v / 100.0, y + 5, fill=score_color(v), outline='')
            cv.create_text(w - 10, y, text='—' if v is None else '%d' % round(v), anchor='e', fill=TXT if v is not None else MUTED, font=F_BOLD)

    # ── panel: asesor de velocidad, carga y patinaje ──────────────────────
    def _draw_speed(self, st):
        cv = self.cv_speed
        cv.delete('all')
        w, h = cv.winfo_width(), cv.winfo_height()
        if w < 100 or h < 100:
            return
        prof, rec = st['profile'], st['rec']
        working = st['moving']        # trabajo o transporte
        pad = 16
        col_w = (w - 2 * pad) / 3.0
        c1, c2, c3 = pad, pad + col_w, pad + 2 * col_w

        # Columna 1: velocidad actual
        cv.create_text(c1, 8, text='VELOCIDAD ACTUAL', anchor='nw', fill=SEC, font=F_SMALL)
        item = cv.create_text(c1, 24, text='%.1f' % st['speed'], anchor='nw', fill=TXT, font=F_BIG)
        cv.create_text(cv.bbox(item)[2] + 6, 48, text='km/h', anchor='nw', fill=SEC, font=F_BASE)

        # Columna 2: velocidad recomendada
        cv.create_text(c2, 8, text='VELOCIDAD RECOMENDADA', anchor='nw', fill=SEC, font=F_SMALL)
        item = cv.create_text(c2, 24, text='%.1f' % rec['speed'], anchor='nw', fill=TEAL, font=F_BIG)
        cv.create_text(cv.bbox(item)[2] + 6, 48, text='km/h', anchor='nw', fill=SEC, font=F_BASE)
        delta = rec['delta']
        if working and delta is not None:
            if abs(delta) < 0.5:
                msg, col = '✓ mantén esta velocidad', LIME
            else:
                msg, col = ('▲ sube %.1f km/h' if delta > 0 else '▼ baja %.1f km/h') % abs(delta), AMBER if delta < 0 else TEAL
        else:
            msg, col = 'referencia para empezar', SEC
        cv.create_text(c2, 78, text=msg, anchor='nw', fill=col, font=F_BOLD)
        why = 'base: ' + {'historial': 'historial', 'carga': 'carga ~75 %', 'referencia': 'referencia'}[rec['origin']]
        if rec['limited_by']:
            why += ' · limitada por %s' % rec['limited_by']
        cv.create_text(c2, 98, text=why, anchor='nw', fill=MUTED, font=F_SMALL)

        # Columna 3: pedal del acelerador (actual y el que corresponde a la velocidad recomendada)
        pedal, rp = st['pedal'], st['rec_pedal']
        cv.create_text(c3, 8, text='PEDAL ACELERADOR', anchor='nw', fill=SEC, font=F_SMALL)
        item = cv.create_text(c3, 24, text='%.0f' % pedal, anchor='nw', fill=AMBER if pedal >= 95 else TXT, font=F_BIG)
        cv.create_text(cv.bbox(item)[2] + 4, 48, text='%', anchor='nw', fill=SEC, font=F_BASE)
        if rp is not None:
            diff = rp - pedal
            if abs(diff) < 3:
                pmsg, pcol = '✓ pedal correcto', LIME
            else:
                pmsg, pcol = ('▲ pisa +%.0f' if diff > 0 else '▼ suelta %.0f') % abs(diff), TEAL if diff > 0 else AMBER
            cv.create_text(c3, 78, text=pmsg + '  →  %.0f %%' % rp, anchor='nw', fill=pcol, font=F_BOLD)
            cv.create_text(c3, 98, text='para ir a %.1f km/h (historial)' % rec['speed'], anchor='nw', fill=MUTED, font=F_SMALL)
        else:
            cv.create_text(c3, 78, text='sin pedal de referencia', anchor='nw', fill=SEC, font=F_BOLD)
            cv.create_text(c3, 98, text='se calcula con el historial' if working else 'trabaja un rato para calibrarlo',
                           anchor='nw', fill=MUTED, font=F_SMALL)

        # Barra de velocidad con zonas
        top = max(144, int(h * 0.38))
        gap = max(54, int((h - top - 30) / 3))
        scale = prof['max'] * 1.25
        x0, x1 = pad, w - pad
        X = lambda v: x0 + (x1 - x0) * min(max(v, 0), scale) / scale
        cv.create_text(x0, top - 26, text='Velocidad (km/h) — referencia: %s' % prof['source'], anchor='w', fill=SEC, font=F_SMALL)
        zones = [(0, prof['min'], '#3a2229'), (prof['min'], prof['idealLo'], '#4a3b12'), (prof['idealLo'], prof['idealHi'], '#2f5a14'),
                 (prof['idealHi'], prof['max'], '#4a3b12'), (prof['max'], scale, '#5a1f2c')]
        for a, b, col in zones:
            cv.create_rectangle(X(a), top, X(b), top + 16, fill=col, outline='')
        for v in (prof['min'], prof['idealLo'], prof['idealHi'], prof['max']):
            cv.create_line(X(v), top + 16, X(v), top + 21, fill=SEC)
            cv.create_text(X(v), top + 30, text='%g' % v, fill=SEC, font=F_SMALL)
        if st['best_bin']:
            bx = X(st['best_bin']['avgSpeed'])
            cv.create_line(bx, top - 2, bx, top + 18, fill=LIME, width=2)
        if working:
            cx = X(st['speed'])
            cv.create_polygon(cx - 6, top - 9, cx + 6, top - 9, cx, top, fill=TXT, outline='')
        rx = X(rec['speed'])
        cv.create_polygon(rx, top + 18, rx - 6, top + 27, rx + 6, top + 27, fill=TEAL, outline='')

        # Barra del pedal: la zona verde es el pedal recomendado (±4 puntos)
        if rp is not None:
            lo, hi = max(0.0, rp - 4), min(100.0, rp + 4)
            pzones = [(0, lo, '#2b3139'), (lo, hi, '#2f5a14'), (hi, 100, '#2b3139')]
            pticks = (0, round(rp), 100)
        else:
            pzones, pticks = [(0, 100, '#2b3139')], (0, 50, 100)
        self._meter(cv, x0, x1, top + gap, 'Pedal acelerador (%)' + ('  ·  zona verde = recomendado' if rp is not None else ''),
                    pedal, 100, pzones, pticks, True)

        # Carga (con la parte que se lleva la pendiente) y patinaje, a media anchura cada uno
        mid = (x0 + x1) / 2
        load_label = 'Carga del motor (%)'
        if st['slope_share'] is not None and abs(st['slope_share']) >= 0.05 and st['load_flat'] is not None:
            load_label += '  ·  sin pendiente ≈ %.0f' % st['load_flat']
        self._meter(cv, x0, mid - 10, top + 2 * gap, load_label, st['load'], 125,
                    [(0, 20, '#2b3139'), (20, 65, '#4a3b12'), (65, 85, '#2f5a14'), (85, 100, '#4a3b12'), (100, 125, '#5a1f2c')],
                    (65, 85), working)
        self._meter(cv, mid + 10, x1, top + 2 * gap, 'Patinaje (%)', st['slip'], 30,
                    [(0, 12, '#2f5a14'), (12, 25, '#4a3b12'), (25, 30, '#5a1f2c')], None, working)

    def _meter(self, cv, x0, x1, y, label, value, vmax, zones, opt, show):
        X = lambda v: x0 + (x1 - x0) * min(max(v, 0), vmax) / vmax
        cv.create_text(x0, y - 14, text=label, anchor='w', fill=SEC, font=F_SMALL)
        if value is not None and (show or value > 0):
            cv.create_text(x1, y - 14, text='%.0f' % value, anchor='e', fill=TXT, font=F_BOLD)
        for a, b, col in zones:
            cv.create_rectangle(X(a), y, X(b), y + 14, fill=col, outline='')
        for v in (opt if opt else [z[0] for z in zones[1:]]):
            cv.create_text(X(v), y + 24, text='%g' % v, fill=SEC, font=F_SMALL)
        if value is not None and (show or value > 0):
            cx = X(value)
            cv.create_polygon(cx - 5, y - 6, cx + 5, y - 6, cx, y + 1, fill=TXT, outline='')
            cv.create_line(cx, y, cx, y + 14, fill=TXT, width=2)

    # ── panel: consejos ───────────────────────────────────────────────────
    def _fill_advice(self, st):
        key = json.dumps(st['advice'], ensure_ascii=False)
        if key == getattr(self, '_advice_key', None):
            return
        self._advice_key = key
        t = self.txt_advice
        t.config(state='normal')
        t.delete('1.0', 'end')
        for a in st['advice']:
            t.insert('end', '● ', ('dot', a['severity']))
            t.insert('end', a['text'] + '\n', a['severity'] if a['severity'] in ('crit', 'warn') else '')
        t.config(state='disabled')

    # ── panel: combustible y sesión ───────────────────────────────────────
    def _set_fuel_mode(self, mode):
        """Cambia el significado de las casillas (trabajo → L/ha, transporte → L/100 km)."""
        if mode == self._fuel_mode:
            return
        self._fuel_mode = mode
        titles = FUEL_TITLES[mode]
        for key, text in titles.items():
            if key == 'session':
                self.lbl_session.config(text=text)
            else:
                self.tiles[key].title.config(text=text)

    def _fill_fuel(self, st, width, price):
        T = self.tiles
        if st['mode'] != 'idle' or self._fuel_mode is None:
            self._set_fuel_mode('transport' if st['transport'] else 'work')
        transport = self._fuel_mode == 'transport'
        T['lph'].set(fmt(st['lph']), AMBER if st['lph'] > 0 else TXT)
        fp = st['fuel_pct']
        T['tank'].set('—' if fp is None else '%.0f %%  (%.0f L)' % (fp, st['fuel_liters']),
                      RED if isinstance(fp, (int, float)) and fp < ec.FUEL_CRIT else AMBER if isinstance(fp, (int, float)) and fp < ec.FUEL_WARN else TXT)

        if transport:
            self._fill_fuel_transport(st, price)
            return
        working = st['working']
        if width > 0:
            T['haph'].set(fmt(st['ha_per_h'], 2) if working else '—')
            lpha, best = st['l_per_ha'], st['best_l_per_ha']
            col = TXT
            if lpha is not None and best:
                col = LIME if lpha <= best * 1.1 else AMBER if lpha <= best * 1.3 else RED
            # Gastar poco por hectárea a costa de sobrecargar o pasarse de velocidad no es eficiencia
            if any(c['status'] == 'crit' for c in st['checks'] if c['id'] in ('load', 'speed')):
                col = RED
            T['lpha'].set(fmt(lpha), col)
            T['cost'].set(fmt(st['cost_per_ha'], 2) if price else '—')
        else:
            for k in ('haph', 'lpha', 'cost'):
                T[k].set('pon el ancho', MUTED)
        T['auto'].set('—' if st['autonomy_h'] is None else '%d h %02d min' % (int(st['autonomy_h']), int(st['autonomy_h'] % 1 * 60)))

        a = self.acc
        T['s_time'].set('%d:%02d' % (int(a.work_s // 60), int(a.work_s % 60)) if a.work_s else '—')
        T['s_l'].set(fmt(a.liters, 1) if a.work_s else '—')
        if width > 0:
            T['s_ha'].set(fmt(a.hectares, 2) if a.work_s else '—')
            T['s_lpha'].set(fmt(a.liters_per_ha))
            T['s_cost'].set(fmt(a.liters * price, 2) if a.work_s and price else '—')
        else:
            for k in ('s_ha', 's_lpha'):
                T[k].set('—', MUTED)
            T['s_cost'].set(fmt(a.liters * price, 2) if a.work_s and price else '—')
        T['s_score'].set(fmt(a.avg_score, 0), score_color(a.avg_score))
        T['s_over'].set(fmt(a.overload_pct, 0, ' %') if a.work_s else '—', RED if a.overload_pct > 5 else TXT)
        T['s_slip'].set(fmt(a.high_slip_pct, 0, ' %') if a.work_s else '—', AMBER if a.high_slip_pct > 10 else TXT)

    def _fill_fuel_transport(self, st, price):
        T = self.tiles
        if st['cargo'] == 'loaded':
            T['haph'].set('%.1f t · %.0f %%' % (st['cargo_mass_t'], st['cargo_pct']), TEAL)
        else:
            T['haph'].set('Vacío' if st['cargo'] else '—')
        l100, best = st['l_per_100km'], st['best_l_per_100km']
        col = TXT
        if l100 is not None and best:
            col = LIME if l100 <= best * 1.1 else AMBER if l100 <= best * 1.3 else RED
        if any(c['status'] == 'crit' for c in st['checks'] if c['id'] in ('load', 'speed')):
            col = RED
        T['lpha'].set(fmt(l100), col)
        T['cost'].set(fmt(st['cost_per_100km'], 2) if price else '—')
        T['auto'].set('—' if st['autonomy_km'] is None else '%.0f km' % st['autonomy_km'])

        a = self.acc_t
        T['s_time'].set('%d:%02d' % (int(a.work_s // 60), int(a.work_s % 60)) if a.work_s else '—')
        T['s_l'].set(fmt(a.liters, 1) if a.work_s else '—')
        T['s_ha'].set(fmt(a.km, 2) if a.work_s else '—')
        T['s_lpha'].set(fmt(a.liters_per_100km))
        T['s_cost'].set(fmt(a.liters * price, 2) if a.work_s and price else '—')
        T['s_score'].set(fmt(a.avg_score, 0), score_color(a.avg_score))
        T['s_over'].set(fmt(a.overload_pct, 0, ' %') if a.work_s else '—', RED if a.overload_pct > 5 else TXT)
        T['s_slip'].set(fmt(a.high_slip_pct, 0, ' %') if a.work_s else '—', AMBER if a.high_slip_pct > 10 else TXT)

    # ── panel: histórico por velocidad ────────────────────────────────────
    def _draw_chart(self, st, width):
        cv = self.cv_chart
        cv.delete('all')
        w, h = cv.winfo_width(), cv.winfo_height()
        if w < 120 or h < 100:
            return
        group = self.focus or self.hist
        g_transport = bool(group) and group['workType'] == 'TRANSPORT'
        prof = st['profile'] if (not group or g_transport == st['transport']) else ec.resolve_speed_profile(group['workType'], group['implement'])
        if self.focus:
            f = self.focus
            kind = ('transporte ' + CARGO_LABELS.get(f.get('cargo'), '')) if f['workType'] == 'TRANSPORT' else \
                '%s · %s' % (WORK_LABELS.get(f['workType'], f['workType']), 'sin campo' if f['campo'] is None else 'campo %d' % f['campo'])
            self.p_chart.sub.config(text='viendo: %s · %s' % (f['vehicle'][-18:], kind), fg=LIME)
        elif st['transport']:
            self.p_chart.sub.config(text='transporte %s%s' % (CARGO_LABELS.get(st['cargo'], ''),
                                                              ' · otro remolque' if self.hist_scope == 'vehiculo' else ''), fg=MUTED)
        else:
            self.p_chart.sub.config(text={'campo': 'este campo', 'todos': 'todos los campos'}.get(self.hist_scope, ''), fg=MUTED)
        if not group:
            msg = ('Aún no hay transporte %s grabado para este vehículo.' % CARGO_LABELS.get(st['cargo'], '') + chr(10) +
                   'Cada trayecto se graba y esta gráfica se irá llenando.') if st['transport'] else \
                ('Sin historial para este vehículo + herramienta.' + chr(10) + 'Cada vez que trabajes se graba y esta gráfica se irá llenando.')
            cv.create_text(w / 2, h / 2, fill=SEC, font=F_BASE, justify='center', text=msg)
            return

        xmax = prof['max'] * 1.3
        bins = [b for b in group['bins'] if b['n'] >= 5 and b['avgSpeed'] >= 1.0 and b['v'] <= xmax]
        if not bins:
            cv.create_text(w / 2, h / 2, fill=SEC, font=F_BASE, text='Aún hay pocas muestras para dibujar la curva.')
            return

        def cost(b):
            if g_transport:
                return b['avgFuelLh'] / b['avgSpeed'] * 100.0
            if width > 0:
                return ec.fuel_per_ha(b['avgFuelLh'], ec.area_rate(b['avgSpeed'], width))
            return b['avgFuelLh'] / b['avgSpeed']
        unit = 'L/100 km' if g_transport else ('L/ha' if width > 0 else 'L/km')
        best = ec.best_bin(group['bins'], max_speed=prof['max'])
        step, cmax = nice_scale(max(cost(b) for b in bins))

        L, R, T, B = 46, 40, 16, 44
        pw, ph = w - L - R, h - T - B
        X = lambda v: L + pw * min(v, xmax) / xmax
        Yc = lambda c: T + ph * (1 - c / cmax)
        Yl = lambda p: T + ph * (1 - min(p, 120) / 120.0)

        # zona ideal y límite del apero
        cv.create_rectangle(X(prof['idealLo']), T, X(prof['idealHi']), T + ph, fill='#1d3410', outline='')
        cv.create_line(X(prof['max']), T, X(prof['max']), T + ph, fill=RED, dash=(4, 3))
        cv.create_text(X(prof['max']) - 3, T + 2, text='límite', anchor='ne', fill=RED, font=F_SMALL)
        # ejes
        c = 0.0
        while c <= cmax + 1e-9:
            y = Yc(c)
            cv.create_line(L, y, L + pw, y, fill=BORDER)
            cv.create_text(L - 4, y, text='%g' % c, anchor='e', fill=SEC, font=F_SMALL)
            c += step
        for p in (0, 60, 100):
            cv.create_text(L + pw + 4, Yl(p), text='%d%%' % p, anchor='w', fill=AMBER, font=F_SMALL)
        xstep = 1 if xmax <= 12 else 2 if xmax <= 30 else 5
        v = 0
        while v <= xmax:
            cv.create_text(X(v), T + ph + 9, text='%d' % v, fill=SEC, font=F_SMALL)
            v += xstep
        cv.create_text(L + pw, T + ph + 9, text='km/h', anchor='w', fill=MUTED, font=F_SMALL)
        cv.create_text(4, 2, text=unit, anchor='nw', fill=TEAL, font=F_SMALL)

        # barras: consumo por unidad de trabajo (menos es mejor)
        for b in bins:
            bad = b['avgLoad'] > 92 or b['avgSlip'] > ec.SLIP_WARN
            col = LIME if best is b else RED if bad else TEAL
            cv.create_rectangle(X(b['v']) + 1, Yc(cost(b)), X(b['v'] + 1) - 1, T + ph, fill=col, outline='')
        # línea de carga media
        pts = []
        for b in bins:
            pts += [X(b['v'] + 0.5), Yl(b['avgLoad'])]
        if len(pts) >= 4:
            cv.create_line(*pts, fill=AMBER, width=2)
        for i in range(0, len(pts), 2):
            cv.create_oval(pts[i] - 3, pts[i + 1] - 3, pts[i] + 3, pts[i + 1] + 3, fill=AMBER, outline='')
        # velocidad actual y mejor intervalo
        if st['moving']:
            cv.create_line(X(st['speed']), T, X(st['speed']), T + ph, fill=TXT, width=2)
        if best:
            cv.create_text(X(best['v'] + 0.5), max(Yc(cost(best)) - 9, T + 8), text='★ %.1f km/h' % best['avgSpeed'], fill=LIME, font=F_BOLD)
        # leyenda (una línea, bajo el eje)
        x = L
        for col, txt in ((LIME, '■ óptima'), (TEAL, '■ válida'), (RED, '■ sobrecarga o patinaje'), (AMBER, '● carga media'), (TXT, '│ velocidad actual')):
            item = cv.create_text(x, h - 9, anchor='w', text=txt, fill=col, font=F_SMALL)
            x = cv.bbox(item)[2] + 14

    # ── panel: protección ─────────────────────────────────────────────────
    def _draw_protection(self, st):
        cv = self.cv_prot
        cv.delete('all')
        w, h = cv.winfo_width(), cv.winfo_height()
        if w < 100 or h < 60:
            return
        checks = st['checks']
        row_h = min(34, max(22, (h - 6) / len(checks)))
        worst = 'ok'
        for i, c in enumerate(checks):
            y = 4 + i * row_h + row_h / 2
            col = STATUS_COLOR[c['status']]
            if ec.STATUS_ORDER[c['status']] > ec.STATUS_ORDER[worst]:
                worst = c['status']
            cv.create_oval(8, y - 5, 18, y + 5, fill=col, outline='')
            cv.create_text(28, y, text=c['label'], anchor='w', fill=TXT if c['status'] != 'na' else MUTED, font=F_BASE)
            cv.create_text(w - 8, y - 6, text=c['value'], anchor='e', fill=col if c['status'] != 'na' else MUTED, font=F_BOLD)
            if c['limit']:
                cv.create_text(w - 8, y + 7, text=c['limit'], anchor='e', fill=MUTED, font=('Segoe UI', 8))
            cv.create_line(8, y + row_h / 2, w - 8, y + row_h / 2, fill=BORDER)
        label = {'ok': 'todo en orden', 'warn': 'atención', 'crit': 'riesgo para la máquina', 'na': ''}[worst]
        self.p_prot.sub.config(text=label, fg=STATUS_COLOR[worst])

    # ── panel: tabla ──────────────────────────────────────────────────────
    def _fill_table(self, st, width_live):
        groups = self.feed.history
        p = self.payload
        if st['transport']:
            live = (p.get('vehicleName') or '', p.get('implementName') or '', 'TRANSPORT', None, st['cargo'])
        else:
            live = (p.get('vehicleName') or '', p.get('implementName') or '', (p.get('workType') or '').upper(), self._campo(), '')
        sig = (id(groups), len(groups), live)
        if sig == self.table_sig:
            return
        self.table_sig = sig
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for i, g in enumerate(groups):
            icfg = self._impl_cfg(g['implement'] or '(sin implemento)')
            width = icfg.get('width') or icfg.get('auto_width', 0.0)      # manual, o el último que detectó el juego
            ms = icfg.get('max_speed', 0.0) or None
            prof = ec.resolve_speed_profile(g['workType'], g['implement'], ms)
            best = ec.best_bin(g['bins'], max_speed=prof['max'])
            is_transport = g['workType'] == 'TRANSPORT'
            if is_transport:                                              # el transporte se mide por distancia
                cost_txt = '%.1f/100' % (g['avgFuelLh'] / g['avgSpeed'] * 100.0) if g['avgSpeed'] > 0 else '—'
                impl_txt = '%s · %s' % (short_impl(g['vehicle'], g['implement']), CARGO_LABELS.get(g.get('cargo'), '?'))
            else:
                lha = ec.fuel_per_ha(g['avgFuelLh'], ec.area_rate(g['avgSpeed'], width)) if width > 0 else None
                cost_txt = '—' if lha is None else '%.1f' % lha
                impl_txt = short_impl(g['vehicle'], g['implement'])
            is_live = (g['vehicle'], g['implement'], g['workType'], g['campo'], g.get('cargo', '')) == live
            self.tree.insert('', 'end', iid=str(i), tags=('live',) if is_live else (), values=(
                g['vehicle'], impl_txt,
                '—' if g['campo'] is None else g['campo'], g['sessions'], '%.1f' % g['avgSpeed'],
                '%.0f%%' % g['avgLoad'], '%.1f' % g['avgFuelLh'], cost_txt,
                '—' if best is None else '%.1f' % best['avgSpeed']))
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])
        self.p_table.sub.config(text='%d combinaciones · clic para ver su curva' % len(groups))


def main():
    ap = argparse.ArgumentParser(description='GUI de eficiencia de trabajo (TecnicFarming)')
    ap.add_argument('--pipe', default=os.environ.get('NAMED_PIPE_NAME', ''),
                    help='nombre de la Named Pipe (por defecto SHTelemetry, como el mod)')
    ap.add_argument('--monitor', type=int, default=int(os.environ.get('TF_MONITOR', '2') or 2),
                    help='monitor donde se abre: 1 = principal, 2 = segundo (por defecto; si no hay, el principal)')
    args = ap.parse_args()

    try:   # nitidez en pantallas con escala > 100 % (antes de crear la ventana y de medir los monitores)
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass

    feed = build_feed(args.pipe)
    feed.start()
    app = App(feed)
    place_window(app, args.monitor)
    app.mainloop()


if __name__ == '__main__':
    main()
