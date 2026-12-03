"""
ec_historial.py — Historial grabado (Data/sessions) y cargador común de las estadísticas de cosecha y siembra.

Parte de efficiency_core (ver allí); se importa a través de él.
"""
import json
import os
import re

from ec_base import LOAD_CRIT, SLIP_WARN, _num, cargo_state, sample_slip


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
