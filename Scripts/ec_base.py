"""
ec_base.py — Base: perfiles de velocidad, puntuaciones, patinaje, límites, pendiente, pedal, modo de trabajo
y velocidad recomendada.

Parte de efficiency_core (ver allí); se importa a través de él.
"""
import math
import re


# ── Referencias de velocidad por tipo de trabajo (km/h) ──────────────────────
# min = por debajo se pierde rendimiento · idealLo..idealHi = zona recomendada ·
# max = límite del apero (por encima: desgaste, calidad de trabajo, riesgo).
# Son valores de referencia: cuando hay historial grabado manda el historial,
# y la velocidad máxima de cada herramienta se puede corregir en la GUI.
SPEED_PROFILES = {
    # Cosechadora: MR fija maxFieldThreshingSpeed en el XML de cada máquina (MF 8570 = 12, por defecto 15) y
    # además la recorta con el caudal de grano (mrCombineSpeedLimit): el límite real llega del mod (speedLimit).
    'HARVESTER':  {'min': 3.0, 'idealLo': 4.0,  'idealHi': 8.0,  'max': 12.0},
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
WORKING_TYPES = {'HARVESTER', 'SOWER', 'CULTIVATOR', 'PLOW', 'MOWER',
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
