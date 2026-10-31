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
MIN_RECORD_SPEED = 0.3
TRANSPORT_MIN_SPEED = 3.0     # transporte (vacío o cargado): maniobras y paradas no aportan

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
        if obj.get('isInVehicle') is False:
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
                'tireLoadKN': keep('tireLoadKN'), 'longSlip': keep('longSlip'), 'latSlip': keep('latSlip'),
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

    def set_campo(self, campo):
        """Un campo nuevo abre archivo nuevo en la siguiente muestra."""
        self.campo = campo if campo is not None else -1
        self.path = None
        self.samples = 0

    @staticmethod
    def record_kind(d):
        """'work' (apero bajado y en movimiento), 'transport' (desplazamiento sin trabajar) o None."""
        if d.get('isInVehicle') is False:
            return None
        speed = abs(_num(d.get('speed')))
        if d.get('workType') in RECORDABLE_WORK_TYPES and d.get('implementLowered') and speed >= MIN_RECORD_SPEED:
            return 'work'
        if not d.get('implementLowered') and speed >= TRANSPORT_MIN_SPEED:
            return 'transport'
        return None

    @staticmethod
    def is_recording(d):
        return bool(d.get('isRealData') and d.get('telemetrySource') != 'mock' and SessionRecorder.record_kind(d))

    @staticmethod
    def build_sample(d, campo, now, kind='work'):
        wt = d.get('wheelTraction') or []
        kn = lambda i: _num((wt[i] or {}).get('tireLoadKN')) if i < len(wt) else 0.0
        slip = lambda i: round(_num((wt[i] or {}).get('longSlip')) * 100, 1) if i < len(wt) else 0.0
        front, total = kn(0) + kn(1), kn(0) + kn(1) + kn(2) + kn(3)
        return {
            'ts': int(now),
            'campo': campo if (campo > 0 and kind != 'transport') else None,
            'tractorId': d.get('vehicleName') or '',
            'workType': 'TRANSPORT' if kind == 'transport' else (d.get('workType') or 'TRANSPORT'),
            'cropType': d.get('cropType') or '',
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

    def log(self, d, now=None):
        """Graba la muestra si procede. Devuelve True si escribió."""
        now = time.time() if now is None else now
        kind = self.record_kind(d) if (d.get('isRealData') and d.get('telemetrySource') != 'mock') else None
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


# ── Fuente local completa: pipe + normalización + grabación ──────────────────

class LocalSource:
    """Lo que la GUI necesita de un 'feed': payload, stamp y error. Sin backend."""

    def __init__(self, pipe_name, sessions_dir):
        self.pipe_name = pipe_name
        self.norm = Normalizer()
        self.recorder = SessionRecorder(sessions_dir)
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

    def _on_connection(self, connected):
        self.norm.real_data = connected
        if not connected:
            self.norm.reset_connection()
            self.error = 'Juego desconectado — esperando a FS25…'
            p = self.norm.payload()
            p['isRealData'] = False
            self.payload, self.stamp = p, time.monotonic()
        else:
            self.error = ''

    def _on_message(self, obj):
        p = self.norm.feed(obj)
        self.recorder.log(p)
        p['sessionSamples'] = self.recorder.samples
        p['isRecording'] = self.recorder.is_recording(p)
        self.payload, self.stamp = p, time.monotonic()
