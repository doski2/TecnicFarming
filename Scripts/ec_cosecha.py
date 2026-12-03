"""
ec_cosecha.py — Modo cosechadora e histórico de cosecha: rendimiento (t/ha) y L/t por campo y cultivo.

Parte de efficiency_core (ver allí); se importa a través de él.
"""
from ec_base import MIN_WORK_SPEED, _num, is_working
from ec_historial import _load_work_stats


# ── Modo cosechadora ─────────────────────────────────────────────────────────

class HarvestTracker:
    """
    Rendimiento de la cosecha a partir de lo que sube el depósito de grano (tankMassT / tankLiters).

    Caudal de grano (t/h) = lo que sube el depósito en una ventana deslizante; las bajadas son descargas y
    reinician la ventana (ni cuentan como cosecha ni dan caudal negativo). Con el caudal y el ancho de corte:
    superficie (ha/h), rendimiento del campo (t/ha), consumo útil (L/ha, L/t) y tiempo hasta llenar el depósito.
    Acumula también la sesión: ha, t de grano, gasoil y tiempo trillando / con el cabezal bajado sin trillar.
    """
    WINDOW_S = 15.0          # ventana del caudal: el depósito se llena a saltos, hay que suavizar
    MIN_SPAN_S = 5.0         # menos que esto no hay caudal fiable
    UNLOAD_DROP_T = 0.05     # una bajada mayor es una descarga
    MAX_DT_S = 2.0           # un hueco mayor (pausa, reconexión) no se integra en los acumulados

    def __init__(self):
        self.reset()

    def reset(self):
        self._win = []       # (t, masa_t, litros)
        self._last_ts = None
        self._last_mass = None
        self._vehicle = None
        self.area_ha = 0.0
        self.grain_t = 0.0
        self.fuel_l = 0.0
        self.work_s = 0.0
        self.idle_s = 0.0    # cabezal bajado, en marcha, sin trillar
        self.total_s = 0.0   # todo el tiempo sentado en la cosechadora (para el % de tiempo trillando)

    @staticmethod
    def applies(d):
        """¿Es una cosechadora con depósito propio? (el mod envía tank* con capacidad solo si hay cosechadora)"""
        return (d.get('workType') or '').upper() == 'HARVESTER' and _num(d.get('tankCapacityL')) > 0

    def update(self, d, now):
        """Devuelve el estado de la cosecha o None si el vehículo no es una cosechadora."""
        if not self.applies(d):
            return None
        veh = d.get('vehicleName')
        if veh != self._vehicle:
            self.reset()
            self._vehicle = veh

        mass, liters = _num(d.get('tankMassT')), _num(d.get('tankLiters'))
        dt = 0.0 if self._last_ts is None else max(0.0, now - self._last_ts)
        self._last_ts = now
        if dt > self.MAX_DT_S:
            dt = 0.0
        self.total_s += dt

        if self._last_mass is not None and mass < self._last_mass - self.UNLOAD_DROP_T:
            self._win = []                       # descarga: la ventana empieza de cero
        elif self._last_mass is not None and mass > self._last_mass:
            self.grain_t += mass - self._last_mass
        self._last_mass = mass
        self._win.append((now, mass, liters))
        self._win = [w for w in self._win if now - w[0] <= self.WINDOW_S]

        speed = abs(_num(d.get('speed')))
        width = _num(d.get('workWidth'))
        lph = _num(d.get('fuelUsage'))
        header_idle = bool(d.get('implementLowered')) and speed >= MIN_WORK_SPEED and d.get('isThreshing') is False
        working = is_working(d)
        area_h = speed * width / 10.0 if working else 0.0      # km/h × m / 10 = ha/h
        if working:
            self.area_ha += area_h * dt / 3600.0
            self.fuel_l += lph * dt / 3600.0
            self.work_s += dt
        elif header_idle:
            self.idle_s += dt

        flow_t = flow_l = None
        span = self._win[-1][0] - self._win[0][0]
        if span >= self.MIN_SPAN_S:
            flow_t = max(0.0, (self._win[-1][1] - self._win[0][1]) / span * 3600.0)
            flow_l = max(0.0, (self._win[-1][2] - self._win[0][2]) / span * 3600.0)

        free_l = max(0.0, _num(d.get('tankCapacityL')) - liters)
        return {
            'state': 'harvesting' if working else ('header_idle' if header_idle else 'idle'),
            'tank_pct': round(_num(d.get('tankPct')), 1),
            'tank_t': round(mass, 2),
            'flow_t_h': None if flow_t is None else round(flow_t, 2),
            'area_ha_h': round(area_h, 2),
            'yield_t_ha': round(flow_t / area_h, 2) if flow_t is not None and area_h >= 0.2 else None,
            'l_per_ha': round(lph / area_h, 1) if area_h >= 0.2 else None,
            'l_per_t': round(lph / flow_t, 1) if working and flow_t is not None and flow_t >= 0.1 else None,
            'full_in_min': round(free_l / flow_l * 60.0, 1) if working and flow_l else None,
            'session': {'area_ha': round(self.area_ha, 2), 'grain_t': round(self.grain_t, 2),
                        'fuel_l': round(self.fuel_l, 1), 'work_min': round(self.work_s / 60.0, 1),
                        'idle_min': round(self.idle_s / 60.0, 1),
                        'work_pct': round(100.0 * self.work_s / self.total_s, 0) if self.total_s >= 30.0 else None},
        }


# ── Histórico de cosecha: rendimiento (t/ha) y L/t por campo y cultivo ───────

_harvest_cache = {}   # ruta → (mtime, size, {clave: acumulado})


def aggregate_harvest(samples, campo=None, date=''):
    """
    Grano, superficie y gasoil de UN archivo de cosecha → {(campo, cultivo, vehículo): acumulado}.
    El grano son las subidas del depósito entre muestras consecutivas (≤ 3 s): las bajadas son descargas y los
    huecos (cambio de vehículo, pausas) no cuentan. Las muestras antiguas, sin tankMassT / workWidth, no suman nada.
    """
    out = {}
    prev = None
    for s in samples:
        if s.get('workType') == 'TRANSPORT':
            prev = None
            continue
        speed = abs(_num(s.get('speed')))
        width = _num(s.get('workWidth'))
        mass = s.get('tankMassT')
        ts = s.get('ts')
        if not isinstance(mass, (int, float)) or width <= 0 or not isinstance(ts, (int, float)):
            prev = None
            continue
        key = (campo, s.get('cropType') or '', s.get('tractorId') or '')
        a = out.setdefault(key, {'grain_t': 0.0, 'area_ha': 0.0, 'fuel_l': 0.0, 'seconds': 0.0, 'lastDate': date})
        dt = 0.0
        if prev is not None and 0 < ts - prev[0] <= 3:
            dt = float(ts - prev[0])
            if mass > prev[1]:
                a['grain_t'] += mass - prev[1]
        a['area_ha'] += speed * width / 10.0 * dt / 3600.0
        a['fuel_l'] += _num(s.get('fuelUsage')) * dt / 3600.0
        a['seconds'] += dt
        prev = (ts, float(mass))
    return out


def load_harvest_stats(sessions_dir):
    """Lista de {campo, crop, vehicle, grain_t, area_ha, fuel_l, hours, yield_t_ha, l_per_t, l_per_ha, lastDate}."""
    merged = _load_work_stats(sessions_dir, '_HARVESTER.jsonl', aggregate_harvest, _harvest_cache)
    out = []
    for (campo, crop, vehicle), a in merged.items():
        if a['area_ha'] <= 0:
            continue
        out.append({'campo': campo, 'crop': crop, 'vehicle': vehicle, 'sessions': a['sessions'],
                    'grain_t': round(a['grain_t'], 2), 'area_ha': round(a['area_ha'], 2), 'fuel_l': round(a['fuel_l'], 1),
                    'hours': round(a['seconds'] / 3600.0, 2), 'lastDate': a['lastDate'],
                    'yield_t_ha': round(a['grain_t'] / a['area_ha'], 2) if a['grain_t'] > 0 else None,
                    'l_per_t': round(a['fuel_l'] / a['grain_t'], 1) if a['grain_t'] > 0 else None,
                    'l_per_ha': round(a['fuel_l'] / a['area_ha'], 1)})
    out.sort(key=lambda r: r['lastDate'], reverse=True)
    return out


def select_harvest_stats(stats, campo, crop, min_ha=0.3):
    """
    Referencia para el campo y cultivo actuales: primero ese campo y cultivo, y si no hay datos suficientes
    ese cultivo en cualquier campo. Devuelve {yield_t_ha, l_per_t, area_ha, sessions, scope} o None.
    """
    def fuse(rows, scope):
        area = sum(r['area_ha'] for r in rows)
        grain = sum(r['grain_t'] for r in rows)
        if area < min_ha or grain <= 0:
            return None
        fuel = sum(r['fuel_l'] for r in rows)
        return {'yield_t_ha': round(grain / area, 2), 'l_per_t': round(fuel / grain, 1), 'area_ha': round(area, 1),
                'sessions': sum(r['sessions'] for r in rows), 'scope': scope}
    if not crop:
        return None
    same = [r for r in stats or [] if r['crop'] == crop]
    return (fuse([r for r in same if campo and r['campo'] == campo], 'campo') or fuse(same, 'cultivo'))
