"""
ec_config.py — Configuración del usuario y contexto automático: ancho, precio, partida y campo.

Parte de efficiency_core (ver allí); se importa a través de él.
"""
import json
import os
import re
import tempfile
import xml.etree.ElementTree as ET

from ec_base import _num


# ── Configuración del usuario (ancho de trabajo, límite del apero, precio) ───

# Gasoil: <economy pricePerLiter="1.50"/> en data/maps/maps_fillTypes.xml del juego (MoreRealistic no lo cambia).
# Es el precio base: el surtidor lo cobra con economyManager:getPricePerLiter (el motor, no está en el SDK).
DEFAULT_DIESEL_PRICE = 1.5
DEFAULT_CONFIG = {'price_manual': 0.0, 'implements': {}}


def load_config(path):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, dict):
            # price_manual: 0 = automático (juego / partida guardada). El antiguo 'price' era solo un valor por defecto.
            cfg = {'price_manual': max(_num(data.get('price_manual')), 0.0), 'implements': {}}
            for name, v in (data.get('implements') or {}).items():
                if isinstance(v, dict):
                    cfg['implements'][name] = {'width': _num(v.get('width')), 'max_speed': _num(v.get('max_speed'))}
                    if _num(v.get('auto_width')) > 0:        # último ancho detectado por el juego en esa herramienta
                        cfg['implements'][name]['auto_width'] = _num(v.get('auto_width'))
            return cfg
    except (OSError, ValueError):
        pass
    return {'price_manual': 0.0, 'implements': {}}


def save_config(path, cfg):
    """Escritura atómica (archivo temporal + os.replace), como los perfiles de campo."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(suffix='.tmp', dir=directory)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ── Contexto automático: ancho, precio, partida y campo ──────────────────────

def effective_width(d, impl_cfg):
    """(ancho en m, origen). Lo escrito a mano manda; si no, el que detecta el mod en la herramienta."""
    manual = _num((impl_cfg or {}).get('width'))
    if manual > 0:
        return manual, 'manual'
    auto = _num(d.get('workWidth'))
    if auto > 0:
        return round(auto, 1), 'juego'
    return 0.0, None


def effective_price(d, cfg, save_info=None):
    """(precio €/L, origen): manual > precio que cobra el juego (mod) > partida guardada > base del juego (1,50)."""
    manual = _num((cfg or {}).get('price_manual'))
    if manual > 0:
        return manual, 'manual'
    live = _num(d.get('fuelPricePerLiter'))
    if live > 0:
        return live, 'juego'
    saved = _num((save_info or {}).get('diesel_price'))
    if saved > 0:
        return saved, 'partida'
    return DEFAULT_DIESEL_PRICE, 'base del juego'


FUEL_USAGE_LABELS = {1: 'bajo (×0,5)', 2: 'real (×1)', 3: 'alto (×2,5)'}   # MR_Motorized.lua: usageFactor


def default_profile_dir():
    return os.path.join(os.path.expanduser('~'), 'Documents', 'My Games', 'FarmingSimulator2025')


def read_savegame_info(profile_dir=None):
    """
    Lee (solo lectura) la última partida guardada de FS25: mapa, dificultad económica, ajuste de consumo y
    precio base del gasoil (media de la historia de economy.xml; en valores por 1000 L). None si no hay.
    """
    profile_dir = profile_dir or default_profile_dir()
    try:
        candidates = [os.path.join(profile_dir, n) for n in os.listdir(profile_dir) if re.match(r'savegame\d+$', n)]
    except OSError:
        return None
    candidates = [c for c in candidates if os.path.isfile(os.path.join(c, 'careerSavegame.xml'))]
    if not candidates:
        return None
    latest = max(candidates, key=lambda c: os.path.getmtime(os.path.join(c, 'careerSavegame.xml')))

    info = {'dir': latest, 'name': '', 'map': '', 'difficulty': '', 'fuel_usage': None, 'diesel_price': None}
    try:
        root = ET.parse(os.path.join(latest, 'careerSavegame.xml')).getroot()
        text = lambda tag: (root.findtext('.//' + tag) or '').strip()
        info['name'], info['map'], info['difficulty'] = text('savegameName'), text('mapTitle'), text('economicDifficulty')
        fu = text('fuelUsage')
        info['fuel_usage'] = int(fu) if fu.isdigit() else None
    except (ET.ParseError, OSError):
        return info
    try:
        eco = ET.parse(os.path.join(latest, 'economy.xml')).getroot()
        for ft in eco.iter('fillType'):
            if ft.get('fillType') == 'DIESEL':
                vals = [float(p.text) for p in ft.iter('period') if p.text and p.text.strip()]
                if vals:
                    info['diesel_price'] = round(sum(vals) / len(vals) / 1000.0, 3)
    except (ET.ParseError, OSError, ValueError):
        pass
    return info


class FieldTracker:
    """
    Campo que se está trabajando según la posición (fieldId del mod). Mantiene el último campo unos segundos
    al salir de él (cabeceras, un tramo fuera del polígono) para no partir la grabación en trozos.
    """

    def __init__(self, hold_s=15.0):
        self.hold_s = hold_s
        self.field = None
        self._seen = 0.0

    def update(self, field_id, now):
        if isinstance(field_id, (int, float)) and field_id > 0:
            self.field, self._seen = int(field_id), now
        elif self.field is not None and now - self._seen > self.hold_s:
            self.field = None
        return self.field
