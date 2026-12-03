"""
ec_siembra.py — Modo siembra e histórico de siembra: dosis de semilla y abono, gasoil por ha.

Parte de efficiency_core (ver allí); se importa a través de él.
"""
from ec_base import _num, area_rate, is_working
from ec_historial import _load_work_stats


# ── Modo siembra ─────────────────────────────────────────────────────────────

class SowingTracker:
    """
    Dosis real de semilla (y de abono en las sembradoras-abonadoras) a partir de lo que baja la tolva (seedLiters,
    fertLiters) frente a la superficie sembrada (velocidad × ancho). Las subidas son llenados y no cuentan.

    Con la dosis: hectáreas y minutos que quedan de semilla y de abono, y si llega para acabar el campo (fieldAreaHa del
    mod menos lo sembrado en ese campo durante la sesión). La dosis nominal del juego (seedRateLHa) es solo una
    referencia: con Precision Farming la dosis cambia por zonas, por eso manda la medida.
    """
    WINDOW_HA = 0.05         # la dosis en vivo se mide sobre las últimas 0,05 ha sembradas (unos 500 m²)
    MIN_AREA_HA = 0.02       # menos superficie no da una dosis fiable
    MAX_DT_S = 2.0           # un hueco mayor (pausa, reconexión) no se integra

    def __init__(self):
        self.reset()

    def reset(self):
        self._win = []       # (superficie acumulada, semilla gastada acumulada, abono gastado acumulado)
        self._last_ts = None
        self._last_seed = None
        self._last_fert = None
        self._vehicle = None
        self.area_ha = 0.0
        self.seed_l = 0.0
        self.fert_l = 0.0
        self.fuel_l = 0.0
        self.work_s = 0.0
        self.total_s = 0.0
        self.field_ha = {}   # campo → ha sembradas en la sesión

    @staticmethod
    def applies(d):
        """¿Hay una sembradora con tolva de semilla? (el mod envía seed* con capacidad solo si la hay)"""
        return (d.get('workType') or '').upper() == 'SOWER' and _num(d.get('seedCapacityL')) > 0

    @staticmethod
    def _drop(last, now_l):
        return last - now_l if last is not None and now_l < last else 0.0

    def _window_rate(self, idx):
        if len(self._win) < 2:
            return None
        da = self._win[-1][0] - self._win[0][0]
        if da < self.MIN_AREA_HA:
            return None
        return (self._win[-1][idx] - self._win[0][idx]) / da

    def update(self, d, now, campo=None, diesel_price=0.0):
        """Devuelve el estado de la siembra o None si no hay sembradora."""
        if not self.applies(d):
            return None
        veh = (d.get('vehicleName'), d.get('implementName'))
        if veh != self._vehicle:
            self.reset()
            self._vehicle = veh

        dt = 0.0 if self._last_ts is None else max(0.0, now - self._last_ts)
        self._last_ts = now
        if dt > self.MAX_DT_S:
            dt = 0.0
        self.total_s += dt

        seed, fert = _num(d.get('seedLiters')), _num(d.get('fertLiters'))
        self.seed_l += self._drop(self._last_seed, seed)
        self.fert_l += self._drop(self._last_fert, fert)
        self._last_seed, self._last_fert = seed, fert

        speed = abs(_num(d.get('speed')))
        width = _num(d.get('workWidth'))
        lph = _num(d.get('fuelUsage'))
        working = is_working(d)
        area_h = area_rate(speed, width) if working else 0.0
        if working:
            da = area_h * dt / 3600.0
            self.area_ha += da
            self.fuel_l += lph * dt / 3600.0
            self.work_s += dt
            if campo:
                self.field_ha[campo] = self.field_ha.get(campo, 0.0) + da

        point = (self.area_ha, self.seed_l, self.fert_l)
        if len(self._win) >= 2 and self._win[-1][0] == self.area_ha:
            self._win[-1] = point            # parado: no crece la superficie, no hace falta otro punto
        else:
            self._win.append(point)
        # Ventana por superficie: se quitan los puntos viejos mientras lo que queda siga cubriendo WINDOW_HA
        while len(self._win) > 2 and self._win[-1][0] - self._win[1][0] >= self.WINDOW_HA:
            self._win.pop(0)

        seed_live = self._window_rate(1)
        seed_sess = self.seed_l / self.area_ha if self.area_ha >= self.MIN_AREA_HA else None
        nominal = _num(d.get('seedRateLHa')) or None
        seed_rate = next((r for r in (seed_live, seed_sess, nominal) if r), None)   # para la autonomía
        seed_ha_left = seed / seed_rate if seed_rate else None

        fert_info = None
        if _num(d.get('fertCapacityL')) > 0:
            f_live = self._window_rate(2)
            f_sess = self.fert_l / self.area_ha if self.area_ha >= self.MIN_AREA_HA else None
            f_rate = f_live or f_sess
            f_ha_left = fert / f_rate if f_rate else None
            fert_info = {'pct': round(_num(d.get('fertPct')), 1), 'liters': round(fert),
                         'rate_l_ha': None if f_rate is None else round(f_rate, 1),
                         'ha_left': None if f_ha_left is None else round(f_ha_left, 2),
                         'min_left': round(f_ha_left / area_h * 60.0) if f_ha_left is not None and area_h > 0 else None}

        # ¿Llega para acabar el campo? Superficie del campo menos lo sembrado ahí en esta sesión
        field = None
        f_area = _num(d.get('fieldAreaHa'))
        if campo and f_area > 0 and d.get('fieldId') == campo:
            sown = self.field_ha.get(campo, 0.0)
            left = max(0.0, f_area - sown)
            field = {'area_ha': round(f_area, 2), 'sown_ha': round(sown, 2), 'left_ha': round(left, 2),
                     'seed_enough': None if seed_ha_left is None else seed_ha_left >= left,
                     'fert_enough': None if not fert_info or fert_info['ha_left'] is None else fert_info['ha_left'] >= left}

        l_per_ha = lph / area_h if area_h >= 0.2 else None
        cost = None
        if seed_rate:
            cost = seed_rate * _num(d.get('seedPricePerLiter'))
            if l_per_ha:
                cost += l_per_ha * diesel_price
            if fert_info and fert_info['rate_l_ha']:
                cost += fert_info['rate_l_ha'] * _num(d.get('fertPricePerLiter'))
        return {
            'state': 'sowing' if working else 'idle',
            'crop': d.get('seedFruitType') or '',
            'seed_pct': round(_num(d.get('seedPct')), 1), 'seed_l': round(seed),
            'seed_rate_l_ha': None if seed_live is None else round(seed_live, 1),
            'seed_rate_nominal': None if nominal is None else round(nominal, 1),
            'seed_ha_left': None if seed_ha_left is None else round(seed_ha_left, 2),
            'seed_min_left': round(seed_ha_left / area_h * 60.0) if seed_ha_left is not None and area_h > 0 else None,
            'fert': fert_info, 'field': field,
            'area_ha_h': round(area_h, 2), 'l_per_ha': None if l_per_ha is None else round(l_per_ha, 1),
            'cost_per_ha': None if not cost else round(cost, 1),
            'session': {'area_ha': round(self.area_ha, 2), 'seed_l': round(self.seed_l, 1), 'fert_l': round(self.fert_l, 1),
                        'fuel_l': round(self.fuel_l, 1), 'work_min': round(self.work_s / 60.0, 1),
                        'work_pct': round(100.0 * self.work_s / self.total_s) if self.total_s >= 30.0 else None,
                        'seed_l_ha': None if seed_sess is None else round(seed_sess, 1),
                        'fuel_l_ha': round(self.fuel_l / self.area_ha, 1) if self.area_ha >= self.MIN_AREA_HA else None},
        }


# ── Histórico de siembra: dosis de semilla y abono, gasoil por ha, por campo y cultivo ──

_sowing_cache = {}   # ruta → (mtime, size, {clave: acumulado})


def aggregate_sowing(samples, campo=None, date=''):
    """
    Semilla, abono, superficie y gasoil de UN archivo de siembra → {(campo, cultivo, sembradora): acumulado}.
    El gasto son las bajadas de la tolva entre muestras consecutivas (≤ 3 s); las subidas son llenados.
    Las muestras sin seedLiters / workWidth (grabadas antes del modo siembra) no suman nada.
    """
    out = {}
    prev = None
    for s in samples:
        seed = s.get('seedLiters')
        width = _num(s.get('workWidth'))
        ts = s.get('ts')
        if s.get('workType') != 'SOWER' or not isinstance(seed, (int, float)) or width <= 0 \
                or not isinstance(ts, (int, float)):
            prev = None
            continue
        fert = _num(s.get('fertLiters'))
        key = (campo, s.get('cropType') or '', s.get('implementName') or '')
        a = out.setdefault(key, {'seed_l': 0.0, 'fert_l': 0.0, 'area_ha': 0.0, 'fuel_l': 0.0, 'seconds': 0.0,
                                 'lastDate': date})
        if prev is not None and 0 < ts - prev[0] <= 3:
            dt = float(ts - prev[0])
            a['seed_l'] += max(0.0, prev[1] - seed)
            a['fert_l'] += max(0.0, prev[2] - fert)
            a['area_ha'] += area_rate(abs(_num(s.get('speed'))), width) * dt / 3600.0
            a['fuel_l'] += _num(s.get('fuelUsage')) * dt / 3600.0
            a['seconds'] += dt
        prev = (ts, float(seed), fert)
    return out


def load_sowing_stats(sessions_dir):
    """Lista de {campo, crop, implement, area_ha, seed_l, fert_l, fuel_l, hours, seed_l_ha, fert_l_ha, fuel_l_ha,
    ha_h, sessions, lastDate}, lo más reciente primero."""
    out = []
    for (campo, crop, implement), a in _load_work_stats(sessions_dir, '_SOWER.jsonl', aggregate_sowing,
                                                        _sowing_cache).items():
        if a['area_ha'] <= 0:
            continue
        out.append({'campo': campo, 'crop': crop, 'implement': implement, 'sessions': a['sessions'],
                    'area_ha': round(a['area_ha'], 2), 'seed_l': round(a['seed_l'], 1), 'fert_l': round(a['fert_l'], 1),
                    'fuel_l': round(a['fuel_l'], 1), 'hours': round(a['seconds'] / 3600.0, 2), 'lastDate': a['lastDate'],
                    'seed_l_ha': round(a['seed_l'] / a['area_ha'], 1),
                    'fert_l_ha': round(a['fert_l'] / a['area_ha'], 1) if a['fert_l'] > 0 else None,
                    'fuel_l_ha': round(a['fuel_l'] / a['area_ha'], 1),
                    'ha_h': round(a['area_ha'] / (a['seconds'] / 3600.0), 2) if a['seconds'] > 0 else None})
    out.sort(key=lambda r: r['lastDate'], reverse=True)
    return out


def select_sowing_stats(stats, campo, crop, implement, min_ha=0.3):
    """
    Referencia para la siembra actual (mismo cultivo y sembradora): primero ese campo y, si no hay datos suficientes,
    cualquier campo. Devuelve {seed_l_ha, fert_l_ha, fuel_l_ha, ha_h, area_ha, sessions, scope} o None.
    """
    def fuse(rows, scope):
        area = sum(r['area_ha'] for r in rows)
        if area < min_ha:
            return None
        hours = sum(r['hours'] for r in rows)
        fert = sum(r['fert_l'] for r in rows)
        return {'seed_l_ha': round(sum(r['seed_l'] for r in rows) / area, 1),
                'fert_l_ha': round(fert / area, 1) if fert > 0 else None,
                'fuel_l_ha': round(sum(r['fuel_l'] for r in rows) / area, 1),
                'ha_h': round(area / hours, 2) if hours > 0 else None,
                'area_ha': round(area, 1), 'sessions': sum(r['sessions'] for r in rows), 'scope': scope}
    if not crop:
        return None
    same = [r for r in stats or [] if r['crop'] == crop and r['implement'] == implement]
    return fuse([r for r in same if campo and r['campo'] == campo], 'campo') or fuse(same, 'cultivo')
