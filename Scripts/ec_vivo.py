"""
ec_vivo.py — En vivo: protección de la maquinaria, consejos, análisis de una muestra y acumulador de la sesión.

Parte de efficiency_core (ver allí); se importa a través de él.
"""
from ec_base import (
    CLIMB_DEG, DAMAGE_CRIT, DAMAGE_WARN, FUEL_CRIT, FUEL_WARN, GAME_LIMIT_SOURCE, LOAD_CRIT, LOAD_OPT_LO,
    LOAD_WARN, MIN_WORK_SPEED, SLIP_CRIT, SLIP_WARN, SLOPE_CRIT, SLOPE_WARN, STATUS_ORDER, TEMP_CRIT,
    TEMP_WARN, WEAR_CRIT, WEAR_WARN, WEIGHTS, _num, area_rate, best_bin, cargo_state, clamp,
    efficiency_score, fuel_per_ha, game_speed_limit, grade, is_transporting, is_working, pedal_for_speed,
    recommend_speed, resolve_speed_profile, rpm_fuel_factor, score_fuel, score_load, score_rpm,
    score_slip, score_speed, slip_percent, slope_degrees, slope_power_kw, slope_share, speed_cap,
    tool_wear_index, work_mode,
)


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
