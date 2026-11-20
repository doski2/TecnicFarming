"""
telemetry_source.py — Telemetría local sin backend: la GUI hace de servidor de la Named Pipe.

El mod SHTelemetry (Lua) abre `\\\\.\\pipe\\SHTelemetry` como cliente y escribe una línea JSON por
muestra. Hasta ahora quien escuchaba era el backend Node; aquí lo hace Python (ctypes, solo Windows)
sin tocar el mod. Incluye lo que el backend aporta a la GUI:

  · Normalizer      — fusiona las muestras y añade los alias del payload (engineSpeed, fuelLiters…).
  · PipeServer      — servidor de la pipe en un hilo.
  · SessionRecorder — graba Data/sessions/<campo_N|sin_campo>/*.jsonl con el MISMO formato y
                      condiciones que el backend (1 muestra/s, solo trabajo en campo).

Solo debe haber UN servidor por pipe: si el backend ya la tiene, PipeServer.open() devuelve False.
"""
import ctypes
import json
import os
import re
import sys
import threading
import time

DEFAULT_PIPE = 'SHTelemetry'

# Igual que RECORDABLE_WORK_TYPES del backend (telemetry.js): TRANSPORT y UNKNOWN no se graban.
RECORDABLE_WORK_TYPES = {'HARVESTER', 'SOWER', 'CULTIVATOR', 'PLOW', 'MOWER', 'BALER',
                         'SPRAYER', 'FERTILIZER', 'FIELDWORK'}
RECORD_EVERY_S = 1.0
# Histéresis del trabajo en campo (N17): empieza a >= START y solo para por debajo de STOP.
WORK_START_SPEED = 0.5
WORK_STOP_SPEED = 0.2
TRANSPORT_MIN_SPEED = 3.0     # transporte (vacío o cargado): maniobras y paradas no aportan
TRANSPORT_STOP_SPEED = 2.0    # ya grabando transporte: solo se corta por debajo de esto (sin parpadeo a 3,0 km/h)

# Campos que dependen de estar dentro del vehículo (se limpian al bajarse)
_VEHICLE_FIELDS = {'rpm': 0, 'speed': 0, 'torqueNm': 0, 'powerKW': 0, 'motorLoad': 0, 'accelerator': 0,
                   'fuelUsage': 0, 'isMotorStarted': False, 'implementLowered': False, 'implementWorking': False}


def resolve_pipe_name(raw=None):
    """Acepta 'SHTelemetry', '\\\\.\\pipe\\SHTelemetry' o con comillas (como el .env del backend)."""
    raw = (raw if raw is not None else os.environ.get('NAMED_PIPE_NAME', '')).strip().strip('"\'')
    base = re.sub(r'^.*\\pipe[\\/]*', '', raw, flags=re.I)
    base = re.sub(r'^\.\\+', '', base)
    base = base.lstrip('\\') or DEFAULT_PIPE
    return '\\\\.\\pipe\\' + base


def _num(v, default=0.0):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else default


# ── Normalización ────────────────────────────────────────────────────────────

class Normalizer:
    """Estado fusionado de la telemetría. Cada línea del mod actualiza solo lo que trae."""

    def __init__(self):
        self.state = {'workType': 'TRANSPORT', 'isInVehicle': True, 'vehicleName': '', 'implementName': '',
                      'tractorDamage': 0.0, 'vehicleWearAmount': 0.0, 'telemetrySource': ''}
        self._mass_ema = None
        self.real_data = False

    def reset_connection(self):
        """El cliente (juego) se desconectó: puede volver con otro vehículo."""
        self.real_data = False
        self.state['telemetrySource'] = ''
        self._mass_ema = None

    def feed(self, obj):
        """Incorpora una muestra del mod y devuelve el payload completo (dict nuevo)."""
        s = self.state
        # El mod envía null cuando un valor es NaN/inf (ver encode_number): se ignora y se conserva el último valor válido
        obj = {k: v for k, v in obj.items() if v is not None}
        if obj.get('vehicleName') is not None and obj['vehicleName'] != s.get('vehicleName'):
            s.pop('isThreshing', None)       # solo lo envían las cosechadoras: no arrastrarlo a otro vehículo
        if obj.get('isInVehicle') is False:
            s.pop('isThreshing', None)
            s.update(_VEHICLE_FIELDS)
            s['isInVehicle'] = False
            self._mass_ema = None
            s['timestamp'] = time.time() * 1000
            return self.payload()
        s['isInVehicle'] = True

        for k, v in obj.items():
            if k in ('wheelTraction', 'vehicleDamageAmount', 'vehicleWearAmount', 'totalMassT',
                     'isVehicleBroken', 'workType', 'telemetrySource', 'isInVehicle'):
                continue
            s[k] = v

        if obj.get('telemetrySource') in ('mock', 'fs25'):
            s['telemetrySource'] = obj['telemetrySource']
        elif '(Simulado)' in str(obj.get('vehicleName') or ''):
            s['telemetrySource'] = 'mock'
        elif self.real_data and not s['telemetrySource']:
            s['telemetrySource'] = 'fs25'

        if 'workType' in obj:
            s['workType'] = obj['workType'] or 'TRANSPORT'
        if 'vehicleDamageAmount' in obj:
            v = _num(obj['vehicleDamageAmount'])
            s['tractorDamage'] = min(100.0, v * 100.0 if 0 < v < 1 else v)
        if 'vehicleWearAmount' in obj:
            s['vehicleWearAmount'] = max(0.0, min(1.0, _num(obj['vehicleWearAmount'])))
        if 'isVehicleBroken' in obj:
            s['isVehicleBroken'] = bool(obj['isVehicleBroken'])
        if not s.get('isVehicleBroken') and s['tractorDamage'] >= 100:
            s['isVehicleBroken'] = True

        # Masa total: EMA (α=0.04, ~1,5 s) para filtrar las oscilaciones de carga dinámica de rueda
        raw_mass = _num(obj.get('totalMassT'))
        if raw_mass > 0:
            self._mass_ema = raw_mass if self._mass_ema is None else self._mass_ema + 0.04 * (raw_mass - self._mass_ema)
            s['totalMassT'] = round(self._mass_ema, 2)

        if 'wheelTraction' in obj:
            wt = obj['wheelTraction']
            arr = wt if isinstance(wt, list) else [wt.get(str(i)) for i in (1, 2, 3, 4)] if isinstance(wt, dict) else None
            if arr and len(arr) >= 4:
                s['wheelTraction'] = [self._wheel(w) for w in arr[:4]]

        s['timestamp'] = time.time() * 1000
        return self.payload()

    @staticmethod
    def _wheel(w):
        w = w if isinstance(w, dict) else {}
        keep = lambda k: w[k] if w.get(k) is not None else None
        return {'position': w.get('position') or '?', 'motorized': bool(w.get('motorized')),
                'torquePercent': w.get('torquePercent') or 0, 'slip': w.get('slip') or 0,
                'speedMs': w.get('speedMs') or 0, 'contact': bool(w.get('contact')),
                'tireLoadKN': keep('tireLoadKN'), 'longSlip': keep('longSlip'),
                'longSlipSigned': keep('longSlipSigned'), 'latSlip': keep('latSlip'),
                'groundType': w.get('groundType') or None, 'rrFx': keep('rrFx'), 'pressureFx': keep('pressureFx')}

    def payload(self):
        """Mismos alias que toClientPayload del backend, para que el resto del código no cambie."""
        p = dict(self.state)
        wt = p.get('wheelTraction')
        p['wheelTraction'] = wt if isinstance(wt, list) and len(wt) >= 4 else [self._wheel({'position': pos}) for pos in ('FL', 'FR', 'RL', 'RR')]
        p['engineSpeed'] = _num(p.get('rpm'))
        p['motorTorque'] = _num(p.get('torqueNm'))
        p['fuelUsagePerHour'] = _num(p.get('fuelUsage'))
        p['fuelLiters'] = _num(p.get('fuelLevel'))          # el mod manda los litros en fuelLevel
        p['fuelPercentage'] = p.get('fuelPercentage', 100.0)
        p['motorTemperature'] = p.get('motorTemperature', 20.0)
        p['currentGear'] = p.get('gearName', 'N')
        p['powerHP'] = _num(p.get('powerKW')) * 1.35962
        if p.get('mrAvgDrivenWheelsSlip') is None:
            slips = []
            for w in p['wheelTraction'][2:4]:
                raw = abs(_num(w['longSlip'] if w['longSlip'] is not None else w['slip']))
                if raw > 0:
                    slips.append(raw)
            p['mrAvgDrivenWheelsSlip'] = sum(slips) / len(slips) if slips else 0.0
        p['isRealData'] = self.real_data
        p['isConnected'] = self.real_data
        return p


# ── Servidor de la Named Pipe (Windows, ctypes) ──────────────────────────────

_PIPE_ACCESS_INBOUND = 0x00000001
_FILE_FLAG_FIRST_PIPE_INSTANCE = 0x00080000
_PIPE_TYPE_BYTE_WAIT = 0x00000000          # PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT
_ERROR_PIPE_CONNECTED = 535
_ERROR_ACCESS_DENIED = 5
_ERROR_PIPE_BUSY = 231
_INVALID_HANDLE = ctypes.c_void_p(-1).value


def _kernel32():
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateNamedPipeW.restype = ctypes.c_void_p
    k.CreateNamedPipeW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                                   ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    k.ConnectNamedPipe.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    k.DisconnectNamedPipe.argtypes = [ctypes.c_void_p]
    k.ReadFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    return k


class PipeServer(threading.Thread):
    """
    Escucha en la pipe y llama a `on_message(dict)` por cada línea JSON y a
    `on_connection(bool)` cuando el juego se conecta o desconecta.
    """

    def __init__(self, pipe_name, on_message, on_connection=None):
        super().__init__(daemon=True)
        self.pipe_name = pipe_name
        self.on_message = on_message
        self.on_connection = on_connection or (lambda connected: None)
        self.error = ''
        self._k = None
        self._handle = None
        self._halt = threading.Event()   # no usar `_stop`: lo emplea threading.Thread internamente

    def open(self):
        """Crea la pipe. False si no se puede (otro programa —p. ej. el backend— ya la tiene)."""
        if sys.platform != 'win32':
            self.error = 'La Named Pipe solo existe en Windows'
            return False
        self._k = _kernel32()
        h = self._k.CreateNamedPipeW(self.pipe_name, _PIPE_ACCESS_INBOUND | _FILE_FLAG_FIRST_PIPE_INSTANCE,
                                     _PIPE_TYPE_BYTE_WAIT, 1, 0, 65536, 0, None)
        if h is None or h == _INVALID_HANDLE:
            code = ctypes.get_last_error()
            self.error = ('La pipe %s ya está en uso (¿backend en marcha?)' % self.pipe_name
                          if code in (_ERROR_ACCESS_DENIED, _ERROR_PIPE_BUSY) else 'No se pudo crear la pipe (error %d)' % code)
            return False
        self._handle = h
        return True

    def stop(self):
        self._halt.set()

    def run(self):
        k, h = self._k, self._handle
        buf = ctypes.create_string_buffer(65536)
        n = ctypes.c_uint32(0)
        while not self._halt.is_set():
            ok = k.ConnectNamedPipe(h, None)
            if not ok and ctypes.get_last_error() != _ERROR_PIPE_CONNECTED:
                time.sleep(0.2)
                continue
            self.on_connection(True)
            pending = b''
            while not self._halt.is_set():
                if not k.ReadFile(h, buf, len(buf), ctypes.byref(n), None) or n.value == 0:
                    break   # el juego cerró la pipe
                pending += buf.raw[:n.value]
                *lines, pending = pending.split(b'\n')
                if len(pending) > 1_000_000:      # sin saltos de línea: basura, no acumular sin fin
                    pending = b''
                for line in lines:
                    line = line.strip()
                    if line[:1] != b'{':
                        continue
                    try:
                        obj = json.loads(line.decode('utf-8'))
                    except (ValueError, UnicodeDecodeError):
                        continue    # línea parcial/corrupta
                    if isinstance(obj, dict):
                        self.on_message(obj)
            k.DisconnectNamedPipe(h)
            self.on_connection(False)
        k.CloseHandle(h)


# ── Grabación de sesiones ────────────────────────────────────────────────────

class SessionRecorder:
    """Equivale a _logSample del backend: mismas condiciones, mismo archivo y mismo formato."""

    def __init__(self, sessions_dir):
        self.sessions_dir = sessions_dir
        self.campo = -1          # -1 = sin campo
        self.path = None
        self.samples = 0
        self._last = 0.0
        self.error = ''
        self.kind = None         # lo que se grababa en la muestra anterior (histéresis de record_kind)

    def set_campo(self, campo):
        """Un campo nuevo abre archivo nuevo en la siguiente muestra."""
        self.campo = campo if campo is not None else -1
        self.path = None
        self.samples = 0

    @staticmethod
    def record_kind(d, prev=None):
        """'work' (apero bajado y en movimiento), 'transport' (desplazamiento sin trabajar) o None.
        `prev` = lo grabado en la muestra anterior: con 'work' se aplica el umbral de parada (histéresis)."""
        if d.get('isInVehicle') is False:
            return None
        speed = abs(_num(d.get('speed')))
        # Cosechadora con el cabezal bajado pero sin trillar (isThreshing explícitamente False): consume mucho menos,
        # no es trabajo. Si el mod no envía isThreshing (Lua antiguo), se mantiene el criterio anterior.
        if d.get('workType') in RECORDABLE_WORK_TYPES and d.get('implementLowered') \
                and d.get('isThreshing') is not False \
                and speed >= (WORK_STOP_SPEED if prev == 'work' else WORK_START_SPEED):
            return 'work'
        if not d.get('implementLowered') and speed >= (TRANSPORT_STOP_SPEED if prev == 'transport' else TRANSPORT_MIN_SPEED):
            return 'transport'
        return None

    @staticmethod
    def is_recording(d, prev=None):
        return bool(d.get('isRealData') and d.get('telemetrySource') != 'mock' and SessionRecorder.record_kind(d, prev))

    @staticmethod
    def build_sample(d, campo, now, kind='work'):
        wt = d.get('wheelTraction') or []
        kn = lambda i: _num((wt[i] or {}).get('tireLoadKN')) if i < len(wt) else 0.0
        # Porcentaje acotado a 0–100 (con la rueda bloqueada MR da |longSlip| > 1).
        slip = lambda i: (round(min(abs(_num((wt[i] or {}).get('longSlip'))) * 100, 100.0), 1)
                          if i < len(wt) else 0.0)
        front, total = kn(0) + kn(1), kn(0) + kn(1) + kn(2) + kn(3)
        sample = {
            'ts': int(now),
            'campo': campo if (campo > 0 and kind != 'transport') else None,
            'tractorId': d.get('vehicleName') or '',
            'workType': 'TRANSPORT' if kind == 'transport' else (d.get('workType') or 'TRANSPORT'),
            'cropType': d.get('cropType') or d.get('seedFruitType') or '',   # en siembra, la semilla elegida
            'implementName': d.get('implementName') or '',
            'rpm': d.get('rpm') or 0,
            'torque': d.get('torqueNm') or 0,
            'motorLoad': round(_num(d.get('motorLoad')), 2),
            'accelerator': round(_num(d.get('accelerator')), 1),
            'fuelUsage': round(_num(d.get('fuelUsage')), 2),
            'speed': round(abs(_num(d.get('speed'))), 2),
            'gear': d.get('gearName') or 'N',
            'wheelSlipRL': slip(2),
            'wheelSlipRR': slip(3),
            'pitch': round(_num(d.get('pitch')), 2),
            'roll': round(_num(d.get('roll')), 2),
            'totalMassT': round(total / 9.81, 2) if total > 0 else d.get('totalMassT') or 0,
            'frontAxleLoad': round(front, 2),
            'frontAxleRatio': round(front / total, 3) if total > 0 else 0.5,
            'transmissionType': d.get('transmissionType') or 'manual',
            'cargoMassT': round(_num(d.get('cargoMassT')), 2),     # t transportadas (0 = vacío)
            'cargoPct': round(_num(d.get('cargoPct')), 1),         # % de la capacidad de carga
            'speedLimit': round(_num(d.get('speedLimit')), 1),     # límite efectivo del juego (0 = sin límite)
        }
        if _num(d.get('tankCapacityL')) > 0:                       # cosechadora: rendimiento (t/ha) y L/t del histórico
            sample['tankMassT'] = round(_num(d.get('tankMassT')), 3)
            sample['workWidth'] = round(_num(d.get('workWidth')), 1)
        if _num(d.get('seedCapacityL')) > 0:                       # sembradora: dosis real de semilla y abono (L/ha)
            sample['seedLiters'] = round(_num(d.get('seedLiters')), 1)
            sample['seedRateLHa'] = round(_num(d.get('seedRateLHa')), 1)
            sample['workWidth'] = round(_num(d.get('workWidth')), 1)
            if _num(d.get('fertCapacityL')) > 0:
                sample['fertLiters'] = round(_num(d.get('fertLiters')), 1)
        return sample

    def log(self, d, now=None):
        """Graba la muestra si procede. Devuelve True si escribió."""
        now = time.time() if now is None else now
        kind = self.record_kind(d, self.kind) if (d.get('isRealData') and d.get('telemetrySource') != 'mock') else None
        self.kind = kind
        if not kind or now - self._last < RECORD_EVERY_S:
            return False
        self._last = now

        safe = re.sub(r'[^a-zA-Z0-9_\-]', '_', d.get('vehicleName') or 'unknown')
        work_type = 'TRANSPORT' if kind == 'transport' else d.get('workType')
        campo = -1 if kind == 'transport' else self.campo        # el transporte no pertenece a ningún campo
        campo_dir = 'campo_%d' % campo if campo > 0 else 'sin_campo'
        folder = os.path.join(self.sessions_dir, campo_dir)
        path = os.path.join(folder, '%s_%s_%s.jsonl' % (time.strftime('%Y-%m-%d', time.gmtime(now)), safe, work_type))
        try:
            if path != self.path:
                os.makedirs(folder, exist_ok=True)
                self.path = path
                self.samples = 0
            with open(path, 'a', encoding='utf-8') as f:
                f.write(json.dumps(self.build_sample(d, campo, now, kind), separators=(',', ':')) + '\n')
            self.samples += 1
            self.error = ''
            return True
        except OSError as e:
            self.error = 'No se pudo grabar: %s' % e
            return False


# ── Log de validación ────────────────────────────────────────────────────────

# Campos añadidos al mod; algunos faltan legítimamente (fieldId fuera de un campo, cargo* sin remolque),
# por eso se informa de cuáles NO han llegado nunca, no de cuáles faltan en una muestra.
NEW_FIELDS = ('speedLimit', 'fieldId', 'farmlandId', 'workWidth', 'fuelPricePerLiter', 'fuelUsageSetting',
              'cargoMassT', 'cargoPct', 'cargoLiters', 'cargoCapacityL', 'mrAvgDrivenWheelsSlip',
              'tankMassT', 'tankPct', 'tankLiters', 'tankCapacityL',
              'fieldAreaHa', 'seedLiters', 'seedCapacityL', 'seedPct', 'seedRateLHa', 'seedFruitType',
              'seedPricePerLiter', 'fertLiters', 'fertCapacityL', 'fertPct', 'fertPricePerLiter')
_CHANGE_FIELDS = ('isInVehicle', 'vehicleName', 'implementName', 'workType', 'implementLowered', 'isThreshing',
                  'fieldId', 'farmlandId')

LOG_HEADER = """\
# Log de validación de TecnicFarming (lo escribe la GUI mientras escucha la pipe)
# Qué mirar:
#   NULL      el mod envió NaN/inf como null (N2). Lo esperado es que el valor anterior se conserve y la GUI no se congele.
#   FRENADA   longSlipSigned negativo = bloqueo de freno (N8). Si nunca sale negativo, el signo no está llegando.
#   INCOHER   longSlip no es |longSlipSigned|, o falta longSlipSigned (el .lua instalado en mods\\ es antiguo).
#   ANOMALIA  rueda sin velocidad con el vehículo en marcha (speedMs, V2).
#   CAMBIO    transiciones de vehículo/apero/campo/grabación (V1: con el apero subido y parado no debe grabar).
#   MUESTRA   una línea cada 2 s con lo principal; RESUMEN cada 60 s con contadores y campos nuevos vistos/no vistos.
"""


def _f(v, nd=2):
    return '-' if not isinstance(v, (int, float)) or isinstance(v, bool) else ('%.*f' % (nd, v))


def _fl(vals, nd=2):
    return '[' + ' '.join(_f(v, nd) for v in vals) + ']'


class ValidationLog:
    """
    Escribe Data/logs/validacion_<fecha>.log con eventos y resúmenes para validar el mod en juego
    sin tener que mirar el payload a mano. Nunca debe romper la telemetría: cualquier fallo lo desactiva.
    """

    SAMPLE_EVERY_S = 2.0
    SUMMARY_EVERY_S = 60.0
    KEEP_FILES = 20
    RATE_LIMIT_S = 2.0

    def __init__(self, log_dir, pipe_name='', clock=time.time):
        self.clock = clock
        self._lock = threading.Lock()
        self._f = None
        self.path = None
        self._prev = {}
        self._last_evt = {}
        self._last_sample = 0.0
        self._last_summary = clock()
        self._reset_stats()
        self.seen = set()
        self.wheel_seen = set()
        self.wheels_n = 0
        try:
            os.makedirs(log_dir, exist_ok=True)
            self._prune(log_dir)
            self.path = os.path.join(log_dir, 'validacion_%s.log' % time.strftime('%Y-%m-%d_%H-%M-%S',
                                                                                time.localtime(clock())))
            self._f = open(self.path, 'a', encoding='utf-8')
            self._f.write(LOG_HEADER)
            self._w('INICIO', 'pipe=%s python=%s' % (pipe_name, sys.version.split()[0]))
        except OSError:
            self._f = None

    # -- utilidades --
    @classmethod
    def _prune(cls, log_dir):
        files = sorted(f for f in os.listdir(log_dir) if f.startswith('validacion_') and f.endswith('.log'))
        for old in files[:max(0, len(files) - (cls.KEEP_FILES - 1))]:
            try:
                os.remove(os.path.join(log_dir, old))
            except OSError:
                pass

    def _reset_stats(self):
        self.msgs = 0
        self.nulls = {}
        self.signed_min = [None] * 4
        self.signed_max = [None] * 4
        self.abs_max = [0.0] * 4
        self.neg_count = 0
        self.mismatch = 0
        self.no_signed = 0
        self.speed_anom = 0
        self.recorded = 0
        self.t0 = self.clock()

    def _w(self, kind, text, now=None):
        if self._f is None:
            return
        now = self.clock() if now is None else now
        ms = int((now % 1) * 1000)
        self._f.write('%s.%03d  %-9s %s\n' % (time.strftime('%H:%M:%S', time.localtime(now)), ms, kind, text))
        self._f.flush()

    def _limited(self, key, now, every=None):
        """True si ya pasó el intervalo mínimo desde el último evento de esa clase."""
        if now - self._last_evt.get(key, -1e9) < (self.RATE_LIMIT_S if every is None else every):
            return False
        self._last_evt[key] = now
        return True

    @staticmethod
    def _wheels(obj):
        wt = obj.get('wheelTraction')
        if isinstance(wt, dict):
            wt = [wt.get(str(i)) for i in (1, 2, 3, 4)]
        if not isinstance(wt, list):
            return None
        return [w if isinstance(w, dict) else {} for w in wt[:4]]

    # -- eventos --
    def connection(self, connected):
        with self._lock:
            self._w('CONEXION' if connected else 'DESCONEX', 'FS25 conectado' if connected else 'FS25 desconectado')
            if not connected:
                self._summary(self.clock())

    def message(self, raw, payload, kind, recorded):
        """raw = línea del mod tal cual; payload = estado fusionado; kind = work/transport/None."""
        with self._lock:
            if self._f is None:
                return
            now = self.clock()
            self.msgs += 1
            self.recorded += 1 if recorded else 0

            for k, v in raw.items():
                if v is None:
                    self._count_null(k, now)
                elif k in NEW_FIELDS:
                    self.seen.add(k)
            wheels = self._wheels(raw)
            if wheels:
                self._check_wheels(wheels, payload, now)

            cur = dict((k, payload.get(k)) for k in _CHANGE_FIELDS)
            cur['grabando'] = kind
            for k, v in cur.items():
                if k in self._prev and self._prev[k] != v:
                    self._w('CAMBIO', '%s: %s → %s | v=%s km/h pedal=%s' % (
                        k, self._prev[k], v, _f(payload.get('speed'), 1), _f(payload.get('accelerator'), 0)), now)
                self._prev[k] = v

            if now - self._last_sample >= self.SAMPLE_EVERY_S and payload.get('isInVehicle') is not False:
                self._last_sample = now
                self._sample(payload, kind, now)
            if now - self._last_summary >= self.SUMMARY_EVERY_S:
                self._summary(now)

    def _count_null(self, key, now):
        first = key not in self.nulls
        self.nulls[key] = self.nulls.get(key, 0) + 1
        if first:
            self._w('NULL', '%s llegó como null (NaN/inf en el mod); se conserva el último valor válido' % key, now)

    def _check_wheels(self, wheels, payload, now):
        for i, w in enumerate(wheels):
            for k, v in w.items():
                if v is None:
                    self._count_null('wheelTraction[%d].%s' % (i, k), now)
            ls, sg = w.get('longSlip'), w.get('longSlipSigned')
            if isinstance(sg, (int, float)) and not isinstance(sg, bool):
                self.wheel_seen.add('longSlipSigned')
                self.signed_min[i] = sg if self.signed_min[i] is None else min(self.signed_min[i], sg)
                self.signed_max[i] = sg if self.signed_max[i] is None else max(self.signed_max[i], sg)
                if isinstance(ls, (int, float)) and abs(abs(sg) - ls) > 1e-6:
                    self.mismatch += 1
                    if self._limited('mismatch', now, 10):
                        self._w('INCOHER', 'rueda %d: longSlip=%s no es |longSlipSigned|=%s' % (i, _f(ls, 4), _f(abs(sg), 4)), now)
                if sg < -0.05:
                    self.neg_count += 1
                    if self._limited('frenada', now):
                        self._w('FRENADA', 'longSlipSigned negativo: %s | longSlip=%s | v=%s km/h' % (
                            _fl([x.get('longSlipSigned') for x in wheels], 3),
                            _fl([x.get('longSlip') for x in wheels], 3), _f(payload.get('speed'), 1)), now)
            elif isinstance(ls, (int, float)) and not isinstance(ls, bool):
                self.no_signed += 1
                if self._limited('nosigned', now, 30):
                    self._w('INCOHER', 'rueda %d trae longSlip pero no longSlipSigned (¿mods\\SHTelemetry.zip antiguo?)' % i, now)
            if isinstance(ls, (int, float)) and not isinstance(ls, bool):
                self.abs_max[i] = max(self.abs_max[i], ls)
                if ls > 1 and self._limited('slip>1', now, 10):
                    self._w('FRENADA', 'longSlip=%s > 1 en la rueda %d (rueda bloqueada; el .jsonl lo acota a 100 %%)' % (_f(ls, 3), i), now)
        speed = abs(payload.get('speed') or 0)
        spd = [w.get('speedMs') for w in wheels]
        if speed > 5 and all(isinstance(s, (int, float)) and abs(s) < 0.01 for s in spd):
            self.speed_anom += 1
            if self._limited('speedms', now, 10):
                self._w('ANOMALIA', 'speedMs=0 en las 4 ruedas con v=%s km/h' % _f(speed, 1), now)

    def _sample(self, p, kind, now):
        wt = p.get('wheelTraction') or []
        absl = [(w or {}).get('longSlip') for w in wt]
        sgn = [(w or {}).get('longSlipSigned') for w in wt]
        spd = [(w or {}).get('speedMs') for w in wt]
        self._w('MUESTRA', '%s | %s | v=%s km/h lim=%s pedal=%s%% carga=%s%% | graba=%s | campo=%s/%s ancho=%s | '
                '|slip|=%s firmado=%s mr=%s | speedMs=%s | carga=%st (%s%%) tolva=%st (%s%%) trilla=%s gasoil=%s%s' % (
                    p.get('vehicleName') or '?', p.get('workType'), _f(p.get('speed'), 1), _f(p.get('speedLimit'), 0),
                    _f(p.get('accelerator'), 0), _f(p.get('motorLoad'), 0), kind or '-',
                    p.get('fieldId'), p.get('farmlandId'), _f(p.get('workWidth'), 1),
                    _fl(absl, 3), _fl(sgn, 3), _f(p.get('mrAvgDrivenWheelsSlip'), 3), _fl(spd, 1),
                    _f(p.get('cargoMassT'), 1), _f(p.get('cargoPct'), 0), _f(p.get('tankMassT'), 2), _f(p.get('tankPct'), 0),
                    p.get('isThreshing', '-'), _f(p.get('fuelPricePerLiter'), 2), self._sowing_text(p)), now)

    @staticmethod
    def _sowing_text(p):
        """Parte de la línea MUESTRA para la sembradora (vacía si no hay)."""
        if _num(p.get('seedCapacityL')) <= 0:
            return ''
        txt = ' | semilla=%s %sL/%sL (%s%%) nominal=%sL/ha precio=%s campo=%sha' % (
            p.get('seedFruitType') or '?', _f(p.get('seedLiters'), 0), _f(p.get('seedCapacityL'), 0),
            _f(p.get('seedPct'), 0), _f(p.get('seedRateLHa'), 1), _f(p.get('seedPricePerLiter'), 2),
            _f(p.get('fieldAreaHa'), 2))
        if _num(p.get('fertCapacityL')) > 0:
            txt += ' abono=%sL/%sL (%s%%) precio=%s' % (_f(p.get('fertLiters'), 0), _f(p.get('fertCapacityL'), 0),
                                                       _f(p.get('fertPct'), 0), _f(p.get('fertPricePerLiter'), 2))
        return txt

    def _summary(self, now):
        dt = max(now - self.t0, 1e-6)
        self._w('RESUMEN', 'mensajes=%d (%.1f/s) grabadas=%d | nulls=%s' % (
            self.msgs, self.msgs / dt, self.recorded, self.nulls or 'ninguno'), now)
        self._w('RESUMEN', 'longSlipSigned min=%s max=%s | |longSlip| max=%s | negativos=%d incoherencias=%d sin_signed=%d '
                'speedMs_0=%d' % (_fl(self.signed_min, 3), _fl(self.signed_max, 3), _fl(self.abs_max, 3), self.neg_count,
                                 self.mismatch, self.no_signed, self.speed_anom), now)
        self._w('RESUMEN', 'campos nuevos vistos=%s | NUNCA vistos=%s' % (
            sorted(self.seen | self.wheel_seen) or '-',
            sorted((set(NEW_FIELDS) | {'longSlipSigned'}) - self.seen - self.wheel_seen) or '-'), now)
        self._last_summary = now
        self._reset_stats()

    def close(self):
        with self._lock:
            if self._f is None:
                return
            if self.msgs:
                self._summary(self.clock())
            self._w('FIN', 'GUI cerrada')
            self._f.close()
            self._f = None


# ── Fuente local completa: pipe + normalización + grabación ──────────────────

class LocalSource:
    """Lo que la GUI necesita de un 'feed': payload, stamp y error. Sin backend."""

    def __init__(self, pipe_name, sessions_dir, log_dir=None):
        self.pipe_name = pipe_name
        self.norm = Normalizer()
        self.recorder = SessionRecorder(sessions_dir)
        self.vlog = ValidationLog(log_dir, pipe_name) if log_dir else None
        self.payload = None
        self.stamp = 0.0
        self.error = ''
        self.server = PipeServer(pipe_name, self._on_message, self._on_connection)

    def open(self):
        ok = self.server.open()
        self.error = '' if ok else self.server.error
        if ok:
            self.error = 'Esperando a FS25 (pipe %s)…' % self.pipe_name
        return ok

    def start(self):
        self.server.start()

    def stop(self):
        self.server.stop()
        if self.vlog:
            self.vlog.close()

    def _vlog(self, fn, *args):
        """El log de validación nunca debe romper la telemetría."""
        if self.vlog:
            try:
                fn(*args)
            except Exception:       # noqa: BLE001
                self.vlog = None

    def _on_connection(self, connected):
        if self.vlog:
            self._vlog(self.vlog.connection, connected)
        self.norm.real_data = connected
        if not connected:
            self.norm.reset_connection()
            self.recorder.kind = None
            self.error = 'Juego desconectado — esperando a FS25…'
            p = self.norm.payload()
            p['isRealData'] = False
            self.payload, self.stamp = p, time.monotonic()
        else:
            self.error = ''

    def _on_message(self, obj):
        p = self.norm.feed(obj)
        wrote = self.recorder.log(p)
        if self.vlog:
            self._vlog(self.vlog.message, obj, p, self.recorder.kind, wrote)
        p['sessionSamples'] = self.recorder.samples
        p['isRecording'] = self.recorder.is_recording(p, self.recorder.kind)
        self.payload, self.stamp = p, time.monotonic()
