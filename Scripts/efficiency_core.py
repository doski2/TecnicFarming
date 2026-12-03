"""
efficiency_core.py — Lógica de eficiencia de trabajo (sin interfaz, solo stdlib).

Responde a: ¿a qué velocidad conviene trabajar con este vehículo + herramienta + campo para
gastar lo mínimo de combustible sin sobrecargar el motor ni pasarse de lo que aguanta el apero?

Lo usa la GUI (efficiency_gui.py); los tests están en test_efficiency_core.py.

Unidades: velocidad km/h, carga motor %, patinaje %, ancho m, consumo L/h.
"""
import json
import math
import os
import re
import tempfile
import xml.etree.ElementTree as ET

# ── Referencias de velocidad por tipo de trabajo (km/h) ──────────────────────
# min = por debajo se pierde rendimiento · idealLo..idealHi = zona recomendada ·
# max = límite del apero (por encima: desgaste, calidad de trabajo, riesgo).
# Son valores de referencia: cuando hay historial grabado manda el historial,
# y la velocidad máxima de cada herramienta se puede corregir en la GUI.
SPEED_PROFILES = {
    # Cosechadora: MR fija maxFieldThreshingSpeed en el XML de cada máquina (MF 8570 = 12, por defecto 15) y
    # además la recorta con el caudal de grano (mrCombineSpeedLimit): el límite real llega del mod (speedLimit).
    'HARVESTER':  {'min': 3.0, 'idealLo': 4.0,  'idealHi': 8.0,  'max': 12.0},
    'HARVESTING': {'min': 3.0, 'idealLo': 4.0,  'idealHi': 8.0,  'max': 12.0},
    'SOWER':      {'min': 6.0, 'idealLo': 9.0,  'idealHi': 14.0, 'max': 18.0},
    'CULTIVATOR': {'min': 7.0, 'idealLo': 10.0, 'idealHi': 15.0, 'max': 18.0},
    'PLOW':       {'min': 6.0, 'idealLo': 8.0,  'idealHi': 12.0, 'max': 14.0},
    'MOWER':      {'min': 8.0, 'idealLo': 11.0, 'idealHi': 16.0, 'max': 20.0},
    'BALER':      {'min': 5.0, 'idealLo': 7.0,  'idealHi': 10.0, 'max': 12.0},
    'SPRAYER':    {'min': 8.0, 'idealLo': 10.0, 'idealHi': 16.0, 'max': 20.0},
    'FERTILIZER': {'min': 8.0, 'idealLo': 10.0, 'idealHi': 16.0, 'max': 20.0},
    'FIELDWORK':  {'min': 5.0, 'idealLo': 8.0,  'idealHi': 14.0, 'max': 18.0},
    # Transporte: solo referencia. Manda el límite del juego (remolque/vehículo) y, sobre todo, tu historial por velocidad
    # separado en vacío y cargado.
    'TRANSPORT':  {'min': 10.0, 'idealLo': 20.0, 'idealHi': 45.0, 'max': 50.0},
}
DEFAULT_PROFILE = {'min': 5.0, 'idealLo': 8.0, 'idealHi': 14.0, 'max': 18.0}

# Velocidades por herramienta según Docs/GUIA_RENDIMIENTO_COSECHA.md (pasos 2 y 3).
# Se prueban en orden: la primera coincidencia sobre el nombre del implemento gana.
IMPLEMENT_HINTS = [
    (re.compile(r'espadador|spader', re.I),                       {'min': 4.0, 'idealLo': 5.0,  'idealHi': 8.0,  'max': 9.0}),
    (re.compile(r'subsuel|subsoil|ripper', re.I),                 {'min': 8.0, 'idealLo': 12.0, 'idealHi': 15.0, 'max': 17.0}),
    (re.compile(r'arado|plow|plough', re.I),                      {'min': 6.0, 'idealLo': 8.0,  'idealHi': 12.0, 'max': 14.0}),
    (re.compile(r'disc ?harrow|rastra de discos|grada de discos', re.I),
                                                                  {'min': 10.0, 'idealLo': 14.0, 'idealHi': 18.0, 'max': 21.0}),
    (re.compile(r'power ?harrow|rotary ?harrow|rastra de clavijas|grada rotativa', re.I),
                                                                  {'min': 7.0, 'idealLo': 9.0,  'idealHi': 12.0, 'max': 14.0}),
    (re.compile(r'cultivador|cultivator|grubber', re.I),          {'min': 9.0, 'idealLo': 12.0, 'idealHi': 15.0, 'max': 18.0}),
]

# Tipos de trabajo que cuentan como "trabajo en campo" (los mismos que graba telemetry_source.SessionRecorder).
WORKING_TYPES = {'HARVESTER', 'HARVESTING', 'SOWER', 'CULTIVATOR', 'PLOW', 'MOWER',
                 'BALER', 'SPRAYER', 'FERTILIZER', 'FIELDWORK'}

# Carga de motor objetivo (%) y umbrales de protección.
LOAD_OPT_LO, LOAD_OPT_HI = 65.0, 85.0
LOAD_TARGET = 75.0
LOAD_WARN, LOAD_CRIT = 92.0, 100.0
SLIP_OK, SLIP_WARN, SLIP_CRIT = 12.0, 15.0, 25.0
TEMP_WARN, TEMP_CRIT = 95.0, 105.0          # °C (aproximado)
WEAR_WARN, WEAR_CRIT = 0.60, 0.85           # vehicleWearAmount 0-1
DAMAGE_WARN, DAMAGE_CRIT = 10.0, 30.0       # tractorDamage %
SLOPE_WARN, SLOPE_CRIT = 10.0, 18.0         # grados
FUEL_WARN, FUEL_CRIT = 15.0, 8.0            # % de depósito
MIN_WORK_SPEED = 0.3                        # km/h; el grabador usa histéresis 0,5 / 0,2 (N17)

WEIGHTS = {'load': 0.30, 'speed': 0.25, 'slip': 0.20, 'rpm': 0.15, 'fuel': 0.10}

STATUS_ORDER = {'na': 0, 'ok': 1, 'warn': 2, 'crit': 3}


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _num(v, default=0.0):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else default


# ── Perfil de velocidad de la herramienta ────────────────────────────────────

def resolve_speed_profile(work_type, implement_name='', max_override=None, override_source='límite manual'):
    """Devuelve {'min','idealLo','idealHi','max','source'} para el tipo de trabajo y herramienta."""
    base = None
    source = 'tipo de trabajo'
    for pattern, prof in IMPLEMENT_HINTS:
        if implement_name and pattern.search(implement_name):
            base, source = prof, 'herramienta'
            break
    if base is None:
        base = SPEED_PROFILES.get((work_type or '').upper())
        if base is None:
            base, source = DEFAULT_PROFILE, 'genérico'
    prof = dict(base)

    if max_override and max_override > 0:
        # El usuario fija el límite real del apero: se baja la zona ideal si no cabe.
        prof['max'] = float(max_override)
        margin = 0.95 if (work_type or '').upper() == 'TRANSPORT' else 0.85   # en carretera se va cerca del límite
        prof['idealHi'] = min(prof['idealHi'], round(prof['max'] * margin, 1))
        prof['idealLo'] = min(prof['idealLo'], max(prof['idealHi'] - 1.0, 0.5))
        prof['min'] = min(prof['min'], prof['idealLo'])
        source = override_source
    prof['source'] = source
    return prof


# ── Puntuaciones parciales (0-100, None = sin datos) ─────────────────────────

def score_load(load):
    if load is None:
        return None
    if LOAD_OPT_LO <= load <= LOAD_OPT_HI:
        return 100.0
    if load < LOAD_OPT_LO:
        return clamp(100.0 * (load - 20.0) / (LOAD_OPT_LO - 20.0), 0.0, 100.0)
    return clamp(100.0 * (1.0 - (load - LOAD_OPT_HI) / 25.0), 0.0, 100.0)


def score_speed(speed, prof):
    if speed is None or speed < MIN_WORK_SPEED:
        return None
    lo, hi, vmin, vmax = prof['idealLo'], prof['idealHi'], prof['min'], prof['max']
    if lo <= speed <= hi:
        return 100.0
    if speed < lo:
        if speed >= vmin and lo > vmin:
            return 50.0 + 50.0 * (speed - vmin) / (lo - vmin)
        return clamp(50.0 * speed / max(vmin, 0.1), 0.0, 50.0)
    if speed <= vmax:
        return 100.0 - 60.0 * (speed - hi) / max(vmax - hi, 0.1)
    return clamp(40.0 - 40.0 * (speed - vmax) / (0.2 * vmax), 0.0, 40.0)


def score_slip(slip_pct):
    if slip_pct is None:
        return None
    if slip_pct <= SLIP_OK:
        return 100.0
    return clamp(100.0 * (1.0 - (slip_pct - SLIP_OK) / (30.0 - SLIP_OK)), 0.0, 100.0)


def rpm_fuel_factor(rpm, peak_rpm):
    """
    Factor de consumo por régimen según MoreRealistic (MR_Motorized.lua, efficiencyFx): 1,00 entre el 75 % del
    régimen de máxima potencia y ese régimen; por debajo +10 % cada 600 rpm; por encima +15 % cada 300 rpm.
    """
    if not rpm or not peak_rpm or peak_rpm <= 0:
        return 1.0
    rot, peak_rot = rpm * math.pi / 30.0, peak_rpm * math.pi / 30.0
    if rot < 0.75 * peak_rot:
        return 1.0 + 0.00159 * (0.75 * peak_rot - rot)
    if rot > peak_rot:
        return 1.0 + 0.004775 * (rot - peak_rot)
    return 1.0


def score_rpm(rpm, band_min, band_max, peak_rpm=0.0):
    """
    Con el régimen de máxima potencia de MR: 100 / factor de consumo (15 % más de combustible = 87).
    Sin él, 100 dentro de la banda de potencia (≥94 % de la potencia máxima); None si tampoco hay banda.
    """
    if rpm and peak_rpm and peak_rpm > 0:
        return clamp(100.0 / rpm_fuel_factor(rpm, peak_rpm), 0.0, 100.0)
    if not rpm or not band_max or band_max <= 0:
        return None
    if band_min <= rpm <= band_max:
        return 100.0
    dist = (band_min - rpm) if rpm < band_min else (rpm - band_max)
    return clamp(100.0 * (1.0 - dist / (0.25 * band_max)), 0.0, 100.0)


def score_fuel(liters_per_ha, best_liters_per_ha):
    if not liters_per_ha or not best_liters_per_ha or liters_per_ha <= 0 or best_liters_per_ha <= 0:
        return None
    return clamp(100.0 * best_liters_per_ha / liters_per_ha, 0.0, 100.0)


def efficiency_score(parts):
    """Media ponderada de las puntuaciones disponibles. Devuelve (total|None, parts)."""
    num = den = 0.0
    for key, weight in WEIGHTS.items():
        v = parts.get(key)
        if v is not None:
            num += weight * v
            den += weight
    return (round(num / den) if den else None), parts


def grade(score):
    if score is None:
        return 'Sin datos'
    if score >= 85:
        return 'Excelente'
    if score >= 70:
        return 'Buena'
    if score >= 50:
        return 'Mejorable'
    return 'Mala'


# ── Superficie, combustible y coste ──────────────────────────────────────────

def area_rate(speed_kmh, width_m):
    """ha/h = km/h × m / 10."""
    if not speed_kmh or not width_m or speed_kmh <= 0 or width_m <= 0:
        return 0.0
    return speed_kmh * width_m / 10.0


def fuel_per_ha(liters_per_hour, ha_per_hour):
    if not liters_per_hour or not ha_per_hour or ha_per_hour <= 0:
        return None
    return liters_per_hour / ha_per_hour


SLIP_MIN_SPEED_KMH = 1.0   # por debajo, el patinaje de MR es ruido (parado da 0,2–0,3; N18)


def slip_percent(d):
    """
    Patinaje de las ruedas motrices en % (0-100). ÚNICA definición (D5): la usan la vista en vivo, el grabador
    (campo `slip` de cada muestra) y el historial.
    Prioridad: mrAvgDrivenWheelsSlip de MoreRealistic (0-1, media de las ruedas motrices); si no llega, la media de
    |longSlip| de las ruedas traseras (0-1; con la rueda bloqueada pasa de 1 y se acota al 100 %).
    Con el vehículo casi parado devuelve 0 (si la muestra trae `speed`, N18).
    """
    if 'speed' in d and abs(_num(d.get('speed'))) < SLIP_MIN_SPEED_KMH:
        return 0.0
    mr = _num(d.get('mrAvgDrivenWheelsSlip'))
    if mr > 0:
        return min(100.0, mr * 100.0)
    wt = d.get('wheelTraction')
    if isinstance(wt, list) and len(wt) >= 4:
        vals = [min(100.0, abs(_num(w.get('longSlip'))) * 100.0) for w in wt[2:4] if isinstance(w, dict)]
        if vals:
            return sum(vals) / len(vals)
    return 0.0


def sample_slip(s):
    """Patinaje (%) de una muestra grabada: el campo `slip` (slip_percent al grabar) o, en las antiguas, la media de
    las traseras (wheelSlipRL/RR)."""
    if isinstance(s.get('slip'), (int, float)):
        return float(s['slip'])
    return (abs(_num(s.get('wheelSlipRL'))) + abs(_num(s.get('wheelSlipRR')))) / 2.0


GAME_LIMIT_MAX = 40.0   # por encima es la velocidad del propio vehículo, no el límite de una herramienta
GAME_LIMIT_SOURCE = 'límite del juego (MR)'


def game_speed_limit(d, transport=False):
    """
    Límite de velocidad efectivo que manda el mod (VehicleMotor.getSpeedLimit, km/h) o None si no hay.
    En campo, por encima de GAME_LIMIT_MAX es la velocidad del propio vehículo y no se usa; en transporte el límite
    del remolque (40, 50 km/h…) es justo lo que importa.
    """
    lim = _num(d.get('speedLimit'))
    return lim if 0 < lim < (99.0 if transport else GAME_LIMIT_MAX) else None


def tool_wear_index(speed_kmh, limit_kmh):
    """
    Parte del desgaste del apero que depende de la velocidad: MR_Plow.lua / MR_Cultivator.lua suman
    getWorkWearMultiplier() · (velocidad / speedLimit)^1.5 al desgaste de trabajo. 1,0 = yendo al límite.
    """
    if not limit_kmh or limit_kmh <= 0:
        return 0.0
    return (max(speed_kmh, 0.0) / limit_kmh) ** 1.5


def speed_cap(d, prof, slip_pct=None):
    """
    Velocidad a partir de la cual se considera que te pasas del límite. Con el límite real del juego y una transmisión CVT,
    MR fija la velocidad objetivo en `límite × (1 + patinaje)` (MR_WheelsUtil.lua, mrUpdateWheelsPhysicsCVT): con patinaje
    la velocidad sobre el suelo puede superar el límite sin que sea un exceso. En el resto de casos, el límite tal cual.
    """
    cap = prof['max']
    if prof.get('source') == GAME_LIMIT_SOURCE and (d.get('transmissionType') or '').lower() == 'cvt':
        slip = slip_percent(d) if slip_pct is None else slip_pct
        cap *= 1.0 + max(slip, 0.0) / 100.0
    return cap


def slope_degrees(d):
    return max(abs(_num(d.get('pitch'))), abs(_num(d.get('roll'))))


GRAVITY = 9.81
CLIMB_DEG = 3.0       # a partir de aquí se considera subida / bajada (el cabeceo del mod es + subiendo)


def slope_power_kw(mass_t, pitch_deg, speed_kmh):
    """
    Potencia (kW) que cuesta vencer la pendiente: m·g·sen(θ)·v. Positiva subiendo (gasta potencia),
    negativa bajando (la aporta la gravedad). No incluye la resistencia a la rodadura ni la fuerza del apero.
    """
    if not mass_t or not speed_kmh:
        return 0.0
    return mass_t * 1000.0 * GRAVITY * math.sin(math.radians(pitch_deg)) * (abs(speed_kmh) / 3.6) / 1000.0


def slope_share(slope_kw, power_kw):
    """Parte de la potencia que está dando el motor que se va en la pendiente (-1..1). None si no hay potencia."""
    if not power_kw or power_kw < 10.0:
        return None
    return clamp(slope_kw / power_kw, -1.0, 1.0)


PEDAL_MIN_CORR = 0.8


def _pearson(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(sxx * syy)


def pedal_for_speed(bins, speed, min_samples=5):
    """
    Pedal (%) con el que, según el historial, se va a `speed` km/h: interpolación entre los intervalos
    de velocidad grabados. None si hay pocos datos o la velocidad queda fuera de lo grabado.
    """
    pts = sorted((b['avgSpeed'], b['avgAccel']) for b in (bins or [])
                 if b.get('avgAccel') is not None and b.get('n', 0) >= min_samples and b.get('avgSpeed', 0) >= 0.5)
    if len(pts) < 3 or speed < pts[0][0] - 0.5 or speed > pts[-1][0] + 0.5:
        return None
    # Solo si más velocidad ⇒ más pedal. En MR eso ocurre con transmisión hidrostática o CVT (pedal = demanda
    # de velocidad); con marchas el pedal controla el régimen y la curva no sirve para recomendar.
    if _pearson([p[0] for p in pts], [p[1] for p in pts]) < PEDAL_MIN_CORR:
        return None
    speed = clamp(speed, pts[0][0], pts[-1][0])
    for (s0, a0), (s1, a1) in zip(pts, pts[1:]):
        if s0 <= speed <= s1:
            return a0 if s1 == s0 else a0 + (a1 - a0) * (speed - s0) / (s1 - s0)
    return pts[-1][1]


# Carga transportada: por encima de este % de la capacidad (o de estas toneladas) se considera "cargado"
CARGO_LOADED_PCT = 10.0
CARGO_LOADED_T = 1.0
TRANSPORT_MIN_SPEED = 3.0      # km/h; mismo mínimo que el grabador (maniobras y paradas no cuentan)


def cargo_state(cargo_pct, cargo_mass_t):
    """'loaded' o 'empty' según lo que lleva el vehículo y sus remolques (sin contar combustible)."""
    return 'loaded' if (_num(cargo_pct) >= CARGO_LOADED_PCT or _num(cargo_mass_t) >= CARGO_LOADED_T) else 'empty'


def is_transporting(d):
    """Desplazamiento sin trabajar (apero subido, remolque o vehículo solo) por encima del mínimo; igual que el grabador."""
    if d.get('isInVehicle') is False:
        return False
    return (not d.get('implementLowered')) and abs(_num(d.get('speed'))) >= TRANSPORT_MIN_SPEED


def work_mode(d):
    """'work' (trabajo en campo), 'transport' o 'idle'."""
    return 'work' if is_working(d) else 'transport' if is_transporting(d) else 'idle'


def is_working(d):
    """Criterio del grabador (SessionRecorder): apero bajado + moviéndose + trabajo en campo."""
    if d.get('isInVehicle') is False:
        return False
    if (d.get('workType') or '').upper() not in WORKING_TYPES:
        return False
    if d.get('isThreshing') is False:     # cosechadora con el cabezal bajado pero sin trillar
        return False
    return bool(d.get('implementLowered')) and abs(_num(d.get('speed'))) >= MIN_WORK_SPEED


# ── Velocidad recomendada ────────────────────────────────────────────────────

def recommend_speed(speed, load, slip_pct, slope_deg, prof, hist_speed=None, pitch_deg=0.0):
    """
    Velocidad objetivo (km/h) y por qué.
    Base: la mejor velocidad del historial si existe; si no, escalar la actual hasta una carga
    de ~75 % (la carga sube casi lineal con la velocidad). Después se limita por herramienta,
    carga alta, patinaje y pendiente.
    """
    speed = abs(speed or 0.0)
    limited_by = None

    if hist_speed:
        target, origin = float(hist_speed), 'historial'
    elif speed >= MIN_WORK_SPEED and load and load > 0:
        factor = clamp(LOAD_TARGET / max(load, 15.0), 0.6, 1.4)
        target, origin = speed * factor, 'carga'
    else:
        target, origin = (prof['idealLo'] + prof['idealHi']) / 2.0, 'referencia'

    if speed >= MIN_WORK_SPEED:
        if load and load > LOAD_WARN:
            cap = speed * LOAD_OPT_HI / load
            if cap < target:
                target, limited_by = cap, 'carga'
        if slip_pct > SLIP_WARN:
            cap = speed * 0.9
            if cap < target:
                target, limited_by = cap, 'patinaje'
        # En bajada la gravedad ya empuja (la carga sale baja sin que sobre potencia) y la masa se
        # suma al frenado: nunca se recomienda acelerar.
        if pitch_deg <= -CLIMB_DEG and target > speed:
            target, limited_by = speed, 'bajada'

    ceiling = prof['idealHi']
    if slope_deg >= SLOPE_CRIT:
        ceiling = min(ceiling, prof['idealHi'] * 0.55)
        slope_limit = True
    elif slope_deg >= 8.0:
        ceiling = min(ceiling, prof['idealHi'] * 0.75)
        slope_limit = True
    else:
        slope_limit = False
    if target > ceiling:
        target = ceiling
        limited_by = 'pendiente' if slope_limit and ceiling < prof['idealHi'] else 'herramienta'

    target = round(max(target, 0.5), 1)
    return {'speed': target, 'delta': round(target - speed, 1) if speed >= MIN_WORK_SPEED else None,
            'origin': origin, 'limited_by': limited_by}


# ── Historial: mejor velocidad a partir de las sesiones grabadas ─────────────

def best_bin(bins, max_speed=None, max_load=88.0, max_slip=SLIP_WARN, min_samples=15):
    """
    Intervalo de velocidad con menor consumo por distancia (L/km ∝ L/ha) que cumpla los
    límites de carga y patinaje y no pase de la velocidad máxima del apero.
    """
    best = None
    best_cost = None
    for b in bins or []:
        if b.get('n', 0) < min_samples or b.get('avgSpeed', 0) < 1.0:
            continue
        if b['avgLoad'] > max_load or b['avgSlip'] > max_slip:
            continue
        if max_speed and b['avgSpeed'] > max_speed:
            continue
        cost = b['avgFuelLh'] / b['avgSpeed']
        if best_cost is None or cost < best_cost:
            best, best_cost = b, cost
    return best


# ── Protección de maquinaria ─────────────────────────────────────────────────

def _level(value, warn, crit, higher_is_worse=True):
    if higher_is_worse:
        return 'crit' if value >= crit else 'warn' if value >= warn else 'ok'
    return 'crit' if value <= crit else 'warn' if value <= warn else 'ok'


def fuel_percent(d):
    """% de depósito, o None si no se conoce o el vehículo no tiene diésel (el mod manda hasFuel=false)."""
    if d.get('hasFuel') is False:
        return None
    return d.get('fuelPercentage')


def protection_checks(d, prof):
    """Lista de comprobaciones: [{'id','label','value','limit','status'}]."""
    load = _num(d.get('motorLoad'))
    rpm = _num(d.get('rpm'))
    speed = abs(_num(d.get('speed')))
    temp = _num(d.get('motorTemperature'))
    slip = slip_percent(d)
    slope = slope_degrees(d)
    wear = _num(d.get('vehicleWearAmount'))
    damage = _num(d.get('tractorDamage'))
    fuel_pct = fuel_percent(d)
    working = speed >= MIN_WORK_SPEED

    checks = []

    st = 'crit' if load > LOAD_CRIT else 'warn' if load > LOAD_WARN else 'ok'
    checks.append({'id': 'load', 'label': 'Carga del motor', 'value': '%.0f %%' % load,
                   'limit': 'máx. %.0f %%' % LOAD_CRIT, 'status': st})

    if temp > 0:
        checks.append({'id': 'temp', 'label': 'Temperatura', 'value': '%.0f °C' % temp,
                       'limit': 'aviso %.0f °C' % TEMP_WARN, 'status': _level(temp, TEMP_WARN, TEMP_CRIT)})
    else:
        checks.append({'id': 'temp', 'label': 'Temperatura', 'value': '—', 'limit': '', 'status': 'na'})

    # Régimen: motor ahogado (RPM bajas con carga) o pasado de vueltas
    eco = _num(d.get('mrMinEcoRpm'))
    max_rpm = _num(d.get('maxRpm'))
    if rpm > 0:
        if eco > 0 and load > 60 and rpm < eco:
            st, txt = 'warn', 'ahogado (< %.0f)' % eco
        elif max_rpm > 0 and rpm > 0.98 * max_rpm:
            st, txt = 'warn', 'al límite (%.0f)' % max_rpm
        else:
            extra = rpm_fuel_factor(rpm, _num(d.get('mrPeakPowerRpm'))) - 1.0
            st, txt = 'ok', ('correcto' if extra < 0.02 else '+%.0f %% combustible' % (extra * 100))
        checks.append({'id': 'rpm', 'label': 'Régimen RPM', 'value': '%.0f' % rpm, 'limit': txt, 'status': st})
    else:
        checks.append({'id': 'rpm', 'label': 'Régimen RPM', 'value': '—', 'limit': '', 'status': 'na'})

    checks.append({'id': 'slip', 'label': 'Patinaje', 'value': '%.0f %%' % slip,
                   'limit': 'aviso %.0f %%' % SLIP_WARN, 'status': _level(slip, SLIP_WARN, SLIP_CRIT)})

    if working:
        if speed > speed_cap(d, prof, slip):
            st = 'crit'
        elif speed > prof['idealHi']:
            st = 'warn'
        else:
            st = 'ok'
        lim_txt = 'máx. %g km/h' % round(prof['max'], 1)
        if prof['source'] == GAME_LIMIT_SOURCE and (d.get('workType') or '').upper() in ('PLOW', 'CULTIVATOR'):
            lim_txt += ' · desgaste %.0f %%' % (100 * tool_wear_index(speed, prof['max']))
        checks.append({'id': 'speed', 'label': 'Velocidad vs herramienta', 'value': '%.1f km/h' % speed,
                       'limit': lim_txt, 'status': st})
    else:
        checks.append({'id': 'speed', 'label': 'Velocidad vs herramienta', 'value': '—',
                       'limit': 'máx. %g km/h' % round(prof['max'], 1), 'status': 'na'})

    st = max(_level(wear, WEAR_WARN, WEAR_CRIT), _level(damage, DAMAGE_WARN, DAMAGE_CRIT),
             key=lambda s: STATUS_ORDER[s])
    checks.append({'id': 'wear', 'label': 'Desgaste / daño', 'value': '%.0f %% · %.0f %%' % (wear * 100, damage),
                   'limit': 'desgaste · daño', 'status': st})

    # Pendiente: ↗ subiendo / ↘ bajando (cabeceo) y ↔ inclinación lateral; con el peso, lo que cuesta en kW
    pitch, roll, mass = _num(d.get('pitch')), _num(d.get('roll')), _num(d.get('totalMassT'))
    val = ('↗%.1f°' % pitch if pitch >= 0.5 else '↘%.1f°' % -pitch if pitch <= -0.5 else '%.1f°' % abs(pitch))
    if abs(roll) >= 0.5:
        val += '  ↔%.1f°' % abs(roll)
    lim = 'aviso %.0f°' % SLOPE_WARN
    if mass > 0:
        lim = '%.1f t' % mass
        if working and abs(pitch) >= 0.5:
            lim += ' · %+.0f kW' % slope_power_kw(mass, pitch, speed)
    checks.append({'id': 'slope', 'label': 'Pendiente y peso', 'value': val,
                   'limit': lim, 'status': _level(slope, SLOPE_WARN, SLOPE_CRIT)})

    if isinstance(fuel_pct, (int, float)):
        checks.append({'id': 'fuel', 'label': 'Depósito', 'value': '%.0f %%' % fuel_pct, 'limit': 'aviso %.0f %%' % FUEL_WARN,
                       'status': _level(fuel_pct, FUEL_WARN, FUEL_CRIT, higher_is_worse=False)})
    return checks


# ── Consejos ─────────────────────────────────────────────────────────────────

def build_advice(d, prof, rec, checks, limit=6):
    """Frases accionables ordenadas por gravedad: [{'severity': 'crit'|'warn'|'info'|'ok', 'text'}]."""
    out = []
    speed = abs(_num(d.get('speed')))
    load = _num(d.get('motorLoad'))
    slip = slip_percent(d)
    slope = slope_degrees(d)
    rpm = _num(d.get('rpm'))
    by_id = {c['id']: c for c in checks}

    if speed >= MIN_WORK_SPEED:
        transport = rec.get('mode') == 'transport'
        # Solo con cambio manual se puede elegir marcha. La automática de MR sube antes con el pedal medio
        # por debajo del 90 % (MR_VehicleMotor.lua, mrGearboxAvgAbsAccPedal); en CVT e hidrostática no hay marchas.
        tx = (d.get('transmissionType') or 'manual').lower()
        manual = tx == 'manual'
        if speed > speed_cap(d, prof, slip):
            out.append(('crit', 'Pasas del límite %s (%.0f km/h): baja a %.1f km/h.'
                        % ('del vehículo o remolque' if transport else 'de la herramienta', prof['max'], rec['speed'])))
        if load > LOAD_CRIT:
            out.append(('crit', 'Motor sobrecargado (%.0f %%): baja a %.1f km/h%s.'
                        % (load, rec['speed'], ' o cambia a una marcha más corta' if manual else '')))
        elif load > LOAD_WARN:
            out.append(('warn', 'Carga muy alta (%.0f %%): reduce a %.1f km/h para no forzar el motor.' % (load, rec['speed'])))
        if slip > SLIP_CRIT:
            out.append(('crit', 'Patinaje %.0f %%: pierdes tracción y gastas neumático. Baja velocidad o revisa lastre/presión.' % slip))
        elif slip > SLIP_WARN:
            out.append(('warn', 'Patinaje %.0f %%: reduce velocidad o profundidad de trabajo.' % slip))
        if by_id.get('slope', {}).get('status') in ('warn', 'crit'):
            out.append(('crit' if by_id['slope']['status'] == 'crit' else 'warn',
                        'Pendiente de %.0f°: limita la velocidad a %.1f km/h y evita giros bruscos.' % (slope, rec['speed'])))
        pitch, mass = _num(d.get('pitch')), _num(d.get('totalMassT'))
        kw = slope_power_kw(mass, pitch, speed)
        share = slope_share(kw, _num(d.get('powerKW')))
        if pitch >= CLIMB_DEG and share is not None and share >= 0.10:
            flat = max(load * (1.0 - share), 0.0)
            out.append(('info', 'Subida de %.0f° con %.1f t: la pendiente se lleva ~%.0f kW (%.0f %% de la potencia). '
                                'En llano la carga bajará a ~%.0f %%; no subas el pedal solo por la cuesta.'
                        % (pitch, mass, kw, share * 100, flat)))
        elif pitch <= -CLIMB_DEG:
            out.append(('warn' if pitch <= -8.0 else 'info',
                        'Bajada de %.0f° con %.1f t: no aceleres, la inercia crece con el peso. %s'
                        % (-pitch, mass, 'Usa marcha corta y freno motor.' if manual
                           else 'Suelta el pedal y deja que frene el motor.')))
        if rec.get('rec_pedal') is not None and rec.get('pedal') is not None and abs(rec['rec_pedal'] - rec['pedal']) >= 3.0:
            out.append(('info', 'Pedal: ajusta de %.0f %% a ~%.0f %% para ir a %.1f km/h.'
                        % (rec['pedal'], rec['rec_pedal'], rec['speed'])))
        if by_id.get('rpm', {}).get('status') == 'warn':
            if _num(d.get('mrMinEcoRpm')) > 0 and rpm < _num(d.get('mrMinEcoRpm')):
                out.append(('warn', 'Motor ahogado (%.0f RPM): %s.' % (rpm, 'baja una marcha o reduce velocidad' if manual
                                                                         else 'reduce velocidad')))
            elif manual:
                out.append(('warn', 'Motor al límite de vueltas: sube de marcha y baja RPM.'))
            elif tx == 'automatic':
                out.append(('warn', 'Motor al límite de vueltas: levanta un poco el pedal (menos del 90 %) para que la caja suba de marcha.'))
            else:
                out.append(('warn', 'Motor al límite de vueltas: levanta un poco el pedal.'))
        if load and load < LOAD_OPT_LO and speed < prof['idealHi'] and slip <= SLIP_WARN and not out:
            out.append(('info', 'Carga baja (%.0f %%): puedes subir a %.1f km/h y %s.'
                        % (load, rec['speed'], 'gastar menos por kilómetro' if transport else 'acabar antes gastando menos por hectárea')))
        if load and load < 50:
            band_max = _num(d.get('mrPowerBandMaxRpm'))
            if band_max > 0 and rpm > band_max and manual:
                out.append(('info', 'Con tan poca carga sobran vueltas: sube de marcha y baja RPM para ahorrar combustible.'))
            elif band_max > 0 and rpm > band_max and tx == 'automatic':
                out.append(('info', 'Con tan poca carga sobran vueltas: levanta un poco el pedal para que la caja suba de marcha '
                                    'y ahorres combustible.'))
        if speed < prof['min'] and not transport:
            out.append(('info', 'Velocidad por debajo de %.0f km/h: la herramienta rinde poco a este paso.' % prof['min']))
        if transport:
            mass_cargo, pct_cargo = _num(d.get('cargoMassT')), _num(d.get('cargoPct'))
            now_txt = ('cargado (%.1f t, %.0f %%)' % (mass_cargo, pct_cargo)) if rec.get('cargo') == 'loaded' else 'vacío'
            alt = rec.get('alt')
            if rec.get('best_l100'):
                txt = 'Transporte %s: lo más económico en tu historial es ~%.0f km/h (%.1f L/100 km).' % (
                    now_txt, rec['best_speed'], rec['best_l100'])
                if alt:
                    txt += ' %s: ~%.0f km/h (%.1f L/100 km).' % ('Vacío' if alt['cargo'] == 'empty' else 'Cargado',
                                                                  alt['speed'], alt['l_per_100km'])
                out.append(('info', txt))
            else:
                out.append(('info', 'Transporte %s: aún no hay historial para recomendar velocidad; se está grabando.' % now_txt))

    for cid in ('temp', 'wear', 'fuel'):
        c = by_id.get(cid)
        if c and c['status'] in ('warn', 'crit'):
            msgs = {'temp': 'Temperatura del motor alta (%s): afloja el ritmo y deja ventilar.' % c['value'],
                    'wear': 'Desgaste/daño elevado (%s): programa mantenimiento.' % c['value'],
                    'fuel': 'Depósito al %s: repostar pronto.' % c['value']}
            out.append((c['status'], msgs[cid]))

    if not out:
        out.append(('ok', 'Todo en orden: mantén el ritmo.' if speed >= MIN_WORK_SPEED
                    else 'Sin trabajo ni transporte en curso. Avanza para ver recomendaciones.'))

    order = {'crit': 0, 'warn': 1, 'info': 2, 'ok': 3}
    out.sort(key=lambda t: order[t[0]])
    return [{'severity': s, 'text': t} for s, t in out[:limit]]


# ── Análisis completo de una muestra en vivo ─────────────────────────────────

def analyze_live(d, width_m=0.0, max_speed=None, price=0.0, hist=None, hist_alt=None):
    """
    Todo lo que la GUI muestra para una muestra de telemetría `d` (payload de telemetry_source.Normalizer).
    `hist` es el grupo de historial aplicable (ver select_history) o None. En transporte, `hist_alt` es el del otro
    estado de carga (vacío frente a cargado) para comparar.
    """
    mode = work_mode(d)
    working, transport = mode == 'work', mode == 'transport'
    moving = working or transport
    # En transporte el apero (si lo hay) va subido: no manda su velocidad de trabajo sino la de carretera
    work_type = 'TRANSPORT' if transport else (d.get('workType') or '').upper()
    impl_name = '' if transport else (d.get('implementName') or '')

    # El límite real del juego manda; si el usuario puso uno más bajo (por protección), manda el suyo.
    game_lim = game_speed_limit(d, transport)
    if game_lim and (not max_speed or game_lim <= max_speed):
        prof = resolve_speed_profile(work_type, impl_name, game_lim, GAME_LIMIT_SOURCE)
    else:
        prof = resolve_speed_profile(work_type, impl_name, max_speed)

    speed = abs(_num(d.get('speed')))
    load = _num(d.get('motorLoad'))
    rpm = _num(d.get('rpm'))
    lph = _num(d.get('fuelUsage'))
    slip = slip_percent(d)
    slope = slope_degrees(d)
    pitch_now = _num(d.get('pitch'))

    best = best_bin(hist['bins'], max_speed=prof['max']) if hist else None
    haph = area_rate(speed, width_m)
    lpha = fuel_per_ha(lph, haph) if working else None
    best_lpha = None
    if best and width_m > 0:
        best_lpha = fuel_per_ha(best['avgFuelLh'], area_rate(best['avgSpeed'], width_m))

    # Transporte: el consumo se mide por distancia (L/100 km) y el estado de carga decide qué historial vale
    cargo = cargo_state(d.get('cargoPct'), d.get('cargoMassT')) if transport else None
    l100 = lph / speed * 100.0 if (transport and speed > 0) else None
    best_l100 = best['avgFuelLh'] / best['avgSpeed'] * 100.0 if (transport and best) else None

    if moving:
        parts = {
            # En bajada la carga baja la pone la gravedad, no es falta de aprovechamiento: no puntúa
            'load': None if pitch_now <= -CLIMB_DEG else score_load(load),
            'speed': score_speed(speed, prof),
            'slip': score_slip(slip),
            'rpm': score_rpm(rpm, _num(d.get('mrPowerBandMinRpm')), _num(d.get('mrPowerBandMaxRpm')),
                             _num(d.get('mrPeakPowerRpm'))),
            'fuel': score_fuel(l100, best_l100) if transport else score_fuel(lpha, best_lpha),
        }
    else:
        parts = {k: None for k in WEIGHTS}
    total, parts = efficiency_score(parts)

    pitch, roll, mass = _num(d.get('pitch')), _num(d.get('roll')), _num(d.get('totalMassT'))
    rec = recommend_speed(speed, load, slip, slope, prof, best['avgSpeed'] if best else None, pitch)

    # Pedal: se recomienda el CAMBIO de pedal que la curva del historial asocia al cambio de velocidad, partiendo del
    # pedal real: así la pendiente (que ayuda o frena y desplaza toda la curva) no falsea la recomendación.
    pedal = clamp(_num(d.get('accelerator')), 0.0, 100.0)
    rec_pedal = None
    if hist and moving:
        f_now, f_rec = pedal_for_speed(hist['bins'], speed), pedal_for_speed(hist['bins'], rec['speed'])
        if f_now is not None and f_rec is not None:
            rec_pedal = clamp(pedal + (f_rec - f_now), 0.0, 100.0)
    rec['pedal'] = pedal if moving else None
    rec['rec_pedal'] = round(rec_pedal, 1) if rec_pedal is not None else None

    # Vacío frente a cargado: lo más económico en el otro estado de carga
    alt = None
    if transport and hist_alt:
        alt_best = best_bin(hist_alt['bins'], max_speed=prof['max'])
        if alt_best:
            alt = {'cargo': hist_alt.get('cargo'), 'speed': alt_best['avgSpeed'],
                   'l_per_100km': round(alt_best['avgFuelLh'] / alt_best['avgSpeed'] * 100.0, 1)}
    rec.update({'mode': mode, 'cargo': cargo, 'alt': alt, 'best_l100': round(best_l100, 1) if best_l100 else None,
                'best_speed': best['avgSpeed'] if best else None})

    # Peso e inclinación: lo que cuesta la pendiente y qué carga habría en llano
    slope_kw = slope_power_kw(mass, pitch, speed) if moving else 0.0
    share = slope_share(slope_kw, _num(d.get('powerKW'))) if moving else None
    load_flat = max(load * (1.0 - share), 0.0) if share is not None else None

    checks = protection_checks(d, prof)
    advice = build_advice(d, prof, rec, checks)

    fuel_l = _num(d.get('fuelLevel'))           # el mod manda los litros del depósito en fuelLevel
    return {
        'mode': mode, 'working': working, 'transport': transport, 'moving': moving, 'profile': prof,
        'cargo': cargo, 'cargo_pct': _num(d.get('cargoPct')), 'cargo_mass_t': _num(d.get('cargoMassT')),
        'l_per_100km': l100, 'cost_per_100km': l100 * price if (l100 and price) else None,
        'best_l_per_100km': best_l100, 'alt': alt,
        'autonomy_km': (fuel_l / (lph / speed)) if (transport and lph > 0 and speed > 0 and fuel_l > 0) else None,
        'pedal': pedal, 'rec_pedal': rec['rec_pedal'],
        'mass_t': mass, 'pitch': pitch, 'roll': roll, 'slope_kw': slope_kw, 'slope_share': share, 'load_flat': load_flat,
        'speed': speed, 'load': load, 'rpm': rpm, 'lph': lph, 'slip': slip, 'slope': slope,
        'ha_per_h': haph, 'l_per_ha': lpha, 'cost_per_ha': lpha * price if (lpha and price) else None,
        'best_l_per_ha': best_lpha, 'best_bin': best,
        'autonomy_h': fuel_l / lph if lph > 0 and fuel_l > 0 else None,
        'fuel_liters': fuel_l, 'fuel_pct': fuel_percent(d),
        'parts': parts, 'score': total, 'grade': grade(total),
        'rec': rec, 'checks': checks, 'advice': advice,
    }


# ── Acumulador de la sesión en vivo ──────────────────────────────────────────

class SessionAccumulator:
    """Integra por tiempo: litros, hectáreas, tiempo en sobrecarga/patinaje, puntuación media."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.work_s = 0.0
        self.liters = 0.0
        self.hectares = 0.0
        self.km = 0.0
        self.score_sum = 0.0
        self.score_s = 0.0
        self.overload_s = 0.0
        self.high_slip_s = 0.0
        self.max_load = 0.0
        self.max_slip = 0.0
        self.max_temp = 0.0
        self.speed_sum = 0.0

    def update(self, d, dt, width_m=0.0, score=None, transport=False):
        """dt en segundos desde la muestra anterior (se limita a 2 s). `transport`: cuenta transporte en vez de trabajo."""
        dt = clamp(dt, 0.0, 2.0)
        if dt <= 0 or not (is_transporting(d) if transport else is_working(d)):
            return
        speed = abs(_num(d.get('speed')))
        load = _num(d.get('motorLoad'))
        lph = _num(d.get('fuelUsage'))
        slip = slip_percent(d)

        self.work_s += dt
        self.liters += lph * dt / 3600.0
        self.hectares += area_rate(speed, width_m) * dt / 3600.0
        self.km += speed * dt / 3600.0
        self.speed_sum += speed * dt
        if load > LOAD_CRIT:
            self.overload_s += dt
        if slip > SLIP_WARN:
            self.high_slip_s += dt
        self.max_load = max(self.max_load, load)
        self.max_slip = max(self.max_slip, slip)
        self.max_temp = max(self.max_temp, _num(d.get('motorTemperature')))
        if score is not None:
            self.score_sum += score * dt
            self.score_s += dt

    @property
    def avg_speed(self):
        return self.speed_sum / self.work_s if self.work_s else 0.0

    @property
    def avg_lph(self):
        return self.liters * 3600.0 / self.work_s if self.work_s else 0.0

    @property
    def liters_per_100km(self):
        return self.liters / self.km * 100.0 if self.km > 0.05 else None

    @property
    def liters_per_ha(self):
        return self.liters / self.hectares if self.hectares > 0 else None

    @property
    def avg_score(self):
        return round(self.score_sum / self.score_s) if self.score_s else None

    @property
    def overload_pct(self):
        return 100.0 * self.overload_s / self.work_s if self.work_s else 0.0

    @property
    def high_slip_pct(self):
        return 100.0 * self.high_slip_s / self.work_s if self.work_s else 0.0


# ── Historial grabado (Data/sessions/<campo_N|sin_campo>/*.jsonl) ────────────

BIN_KMH = 1.0
_SESSION_DIR_RE = re.compile(r'^(campo_\d{1,2}|sin_campo)$')
_file_cache = {}   # ruta → (mtime, size, grupos)


def _new_bin():
    return {'n': 0, 'speed': 0.0, 'load': 0.0, 'fuel': 0.0, 'slip': 0.0, 'rpm': 0.0, 'accel': 0.0}


def _new_group(vehicle, implement, work_type, campo, cargo=''):
    return {'vehicle': vehicle, 'implement': implement, 'workType': work_type, 'campo': campo, 'cargo': cargo,
            'sessions': 0, 'samples': 0, 'speed': 0.0, 'load': 0.0, 'fuel': 0.0, 'slip': 0.0, 'rpm': 0.0,
            'peakLoad': 0.0, 'overload': 0, 'highSlip': 0, 'lastDate': '', 'bins': {}}


def _add_bin(dst, src):
    for k in ('n', 'speed', 'load', 'fuel', 'slip', 'rpm', 'accel'):
        dst[k] += src[k]


def aggregate_samples(samples, campo=None, date=''):
    """Agrega las muestras de UN archivo → {clave: grupo} con sumas (no medias) para poder fusionar."""
    groups = {}
    for s in samples:
        load, fuel = s.get('motorLoad'), s.get('fuelUsage')
        if not isinstance(load, (int, float)) or not isinstance(fuel, (int, float)):
            continue
        speed = abs(_num(s.get('speed')))
        work = s.get('workType') or 'UNKNOWN'
        cargo = cargo_state(s.get('cargoPct'), s.get('cargoMassT')) if work == 'TRANSPORT' else ''
        key = (s.get('tractorId') or '', s.get('implementName') or '', work, campo, cargo)
        g = groups.get(key)
        if g is None:
            g = _new_group(*key)
            g['sessions'] = 1
            g['lastDate'] = date
            groups[key] = g
        slip = sample_slip(s)
        rpm = _num(s.get('rpm'))
        g['samples'] += 1
        g['speed'] += speed
        g['load'] += load
        g['fuel'] += fuel
        g['slip'] += slip
        g['rpm'] += rpm
        g['peakLoad'] = max(g['peakLoad'], load)
        if load > LOAD_CRIT:
            g['overload'] += 1
        if slip > SLIP_WARN:
            g['highSlip'] += 1
        b = g['bins'].setdefault(int(speed // BIN_KMH), _new_bin())
        b['n'] += 1
        b['speed'] += speed
        b['load'] += load
        b['fuel'] += fuel
        b['slip'] += slip
        b['rpm'] += rpm
        b['accel'] += _num(s.get('accelerator'))
    return groups


def _merge_group(dst, src):
    for k in ('sessions', 'samples', 'speed', 'load', 'fuel', 'slip', 'rpm', 'overload', 'highSlip'):
        dst[k] += src[k]
    dst['peakLoad'] = max(dst['peakLoad'], src['peakLoad'])
    dst['lastDate'] = max(dst['lastDate'], src['lastDate'])
    for k, sb in src['bins'].items():
        _add_bin(dst['bins'].setdefault(k, _new_bin()), sb)


def _finalize(g):
    n = g['samples']
    r1 = lambda v: round(v, 1)
    return {
        'vehicle': g['vehicle'], 'implement': g['implement'], 'workType': g['workType'], 'campo': g['campo'],
        'cargo': g.get('cargo', ''), 'sessions': g['sessions'], 'samples': n, 'hours': round(n / 3600.0, 2),
        'avgSpeed': r1(g['speed'] / n), 'avgLoad': r1(g['load'] / n), 'avgFuelLh': r1(g['fuel'] / n),
        'avgSlip': r1(g['slip'] / n), 'avgRpm': round(g['rpm'] / n), 'peakLoad': r1(g['peakLoad']),
        'overloadPct': r1(100.0 * g['overload'] / n), 'highSlipPct': r1(100.0 * g['highSlip'] / n),
        'lastDate': g['lastDate'],
        'bins': [{'v': k * BIN_KMH, 'n': b['n'], 'avgSpeed': r1(b['speed'] / b['n']),
                  'avgLoad': r1(b['load'] / b['n']), 'avgFuelLh': r1(b['fuel'] / b['n']),
                  'avgSlip': r1(b['slip'] / b['n']), 'avgRpm': round(b['rpm'] / b['n']),
                  'avgAccel': r1(b['accel'] / b['n'])}
                 for k, b in sorted(g['bins'].items())],
    }


def load_history(sessions_dir):
    """
    Lee todas las sesiones y devuelve grupos por vehículo+herramienta+trabajo+campo, ordenados
    por nº de muestras. Cada archivo se agrega una sola vez (caché por mtime y tamaño).
    """
    if not os.path.isdir(sessions_dir):
        return []
    merged = {}
    seen = set()
    for dname in sorted(os.listdir(sessions_dir)):
        dpath = os.path.join(sessions_dir, dname)
        if not _SESSION_DIR_RE.match(dname) or not os.path.isdir(dpath):
            continue
        campo = None if dname == 'sin_campo' else int(dname[6:])
        for fname in sorted(os.listdir(dpath)):
            if not fname.endswith('.jsonl'):
                continue
            fpath = os.path.join(dpath, fname)
            seen.add(fpath)
            try:
                st = os.stat(fpath)
            except OSError:
                continue
            cached = _file_cache.get(fpath)
            if cached is None or cached[0] != st.st_mtime or cached[1] != st.st_size:
                samples = []
                try:
                    with open(fpath, 'r', encoding='utf-8') as f:
                        for line in f:
                            line = line.strip()
                            if line:
                                try:
                                    samples.append(json.loads(line))
                                except json.JSONDecodeError:
                                    pass   # línea parcial al final de un archivo que se está grabando
                except OSError:
                    continue
                m = re.match(r'(\d{4}-\d{2}-\d{2})', fname)
                cached = (st.st_mtime, st.st_size, aggregate_samples(samples, campo, m.group(1) if m else ''))
                _file_cache[fpath] = cached
            for key, g in cached[2].items():
                dst = merged.get(key)
                if dst is None:
                    dst = merged[key] = _new_group(*key)
                _merge_group(dst, g)
    for p in [p for p in _file_cache if p not in seen]:
        del _file_cache[p]
    out = [_finalize(g) for g in merged.values() if g['samples']]
    out.sort(key=lambda g: g['samples'], reverse=True)
    return out


def merge_final_groups(groups):
    """Fusiona grupos ya finalizados (p. ej. todos los campos) con medias ponderadas por muestras."""
    if not groups:
        return None
    if len(groups) == 1:
        return groups[0]
    n = sum(g['samples'] for g in groups)
    w = lambda key: sum(g[key] * g['samples'] for g in groups) / n
    bins = {}
    for g in groups:
        for b in g['bins']:
            acc = bins.setdefault(b['v'], _new_bin())
            acc['n'] += b['n']
            acc['speed'] += b['avgSpeed'] * b['n']
            acc['load'] += b['avgLoad'] * b['n']
            acc['fuel'] += b['avgFuelLh'] * b['n']
            acc['slip'] += b['avgSlip'] * b['n']
            acc['rpm'] += b['avgRpm'] * b['n']
            acc['accel'] += b.get('avgAccel', 0.0) * b['n']
    first = groups[0]
    return {
        'vehicle': first['vehicle'], 'implement': first['implement'], 'workType': first['workType'], 'campo': None,
        'cargo': first.get('cargo', ''),
        'sessions': sum(g['sessions'] for g in groups), 'samples': n, 'hours': round(n / 3600.0, 2),
        'avgSpeed': round(w('avgSpeed'), 1), 'avgLoad': round(w('avgLoad'), 1), 'avgFuelLh': round(w('avgFuelLh'), 1),
        'avgSlip': round(w('avgSlip'), 1), 'avgRpm': round(w('avgRpm')),
        'peakLoad': max(g['peakLoad'] for g in groups),
        'overloadPct': round(w('overloadPct'), 1), 'highSlipPct': round(w('highSlipPct'), 1),
        'lastDate': max(g['lastDate'] for g in groups),
        'bins': [{'v': v, 'n': b['n'], 'avgSpeed': round(b['speed'] / b['n'], 1), 'avgLoad': round(b['load'] / b['n'], 1),
                  'avgFuelLh': round(b['fuel'] / b['n'], 1), 'avgSlip': round(b['slip'] / b['n'], 1),
                  'avgRpm': round(b['rpm'] / b['n']), 'avgAccel': round(b['accel'] / b['n'], 1)}
                 for v, b in sorted(bins.items())],
    }


def select_history(groups, vehicle, implement, work_type, campo, min_samples=60, cargo='', any_implement=False):
    """
    Historial aplicable al contexto actual. Devuelve (grupo|None, ámbito) con ámbito
    'campo' (mismo vehículo+herramienta+trabajo+campo), 'todos' (todos los campos) o 'vehiculo' (transporte: cualquier
    remolque de ese vehículo cuando no hay datos con el actual). `cargo` separa vacío y cargado en el transporte.
    """
    same_cargo = [g for g in groups if g['vehicle'] == vehicle and g['workType'] == work_type and g.get('cargo', '') == cargo]
    same = [g for g in same_cargo if g['implement'] == implement]
    if campo is not None:
        exact = [g for g in same if g['campo'] == campo]
        if exact and exact[0]['samples'] >= min_samples:
            return exact[0], 'campo'
    merged = merge_final_groups(same)
    if merged and merged['samples'] >= min_samples:
        return merged, 'todos'
    if any_implement:
        merged = merge_final_groups(same_cargo)
        if merged and merged['samples'] >= min_samples:
            return merged, 'vehiculo'
    return None, None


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
        return (d.get('workType') or '').upper() in ('HARVESTER', 'HARVESTING') and _num(d.get('tankCapacityL')) > 0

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


def _load_work_stats(sessions_dir, suffix, aggregate, cache):
    """
    Recorre Data/sessions/<campo_N|sin_campo>/*<suffix> y fusiona lo que devuelve `aggregate(samples, campo, fecha)`
    para cada archivo ({clave: {magnitud: suma, ..., 'lastDate'}}). Cada archivo se agrega una sola vez (caché por
    mtime y tamaño). Devuelve {clave: sumas + 'sessions' (archivos) + 'lastDate'}.
    """
    if not os.path.isdir(sessions_dir):
        return {}
    merged, seen = {}, set()
    for dname in sorted(os.listdir(sessions_dir)):
        dpath = os.path.join(sessions_dir, dname)
        if not _SESSION_DIR_RE.match(dname) or not os.path.isdir(dpath):
            continue
        campo = None if dname == 'sin_campo' else int(dname[6:])
        for fname in sorted(os.listdir(dpath)):
            if not fname.endswith(suffix):
                continue
            fpath = os.path.join(dpath, fname)
            seen.add(fpath)
            try:
                st = os.stat(fpath)
            except OSError:
                continue
            cached = cache.get(fpath)
            if cached is None or cached[0] != st.st_mtime or cached[1] != st.st_size:
                samples = []
                try:
                    with open(fpath, 'r', encoding='utf-8') as f:
                        for line in f:
                            try:
                                samples.append(json.loads(line))
                            except json.JSONDecodeError:
                                pass
                except OSError:
                    continue
                m = re.match(r'(\d{4}-\d{2}-\d{2})', fname)
                cached = (st.st_mtime, st.st_size, aggregate(samples, campo, m.group(1) if m else ''))
                cache[fpath] = cached
            for key, a in cached[2].items():
                dst = merged.setdefault(key, {'sessions': 0, 'lastDate': ''})
                for k, v in a.items():
                    if k != 'lastDate':
                        dst[k] = dst.get(k, 0.0) + v
                dst['sessions'] += 1
                dst['lastDate'] = max(dst['lastDate'], a['lastDate'])
    for p in [p for p in cache if p not in seen]:
        del cache[p]
    return merged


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
