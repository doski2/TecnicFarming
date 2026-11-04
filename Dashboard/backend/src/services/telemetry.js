import net from 'net';
import { appendFileSync, mkdirSync, existsSync } from 'fs';
import { join, dirname } from 'path';
import { fileURLToPath } from 'url';

const __dirname = dirname(fileURLToPath(import.meta.url));
// __dirname = Dashboard/backend/src/services/  → 4 niveles arriba = raíz del proyecto
const DATA_DIR = join(__dirname, '..', '..', '..', '..', 'Data', 'sessions');

/** Tipos de implemento cuyo trabajo en campo se graba (con el apero bajado). El transporte se graba aparte: ver recordKind. */
export const RECORDABLE_WORK_TYPES = new Set([
  'HARVESTER', 'SOWER', 'CULTIVATOR', 'PLOW', 'MOWER', 'BALER', 'SPRAYER', 'FERTILIZER', 'FIELDWORK'
]);

/** Transporte (vacío o cargado): se graba por encima de esta velocidad; maniobras y paradas no aportan. */
export const TRANSPORT_MIN_SPEED_KMH = 3;

/**
 * Histéresis del trabajo en campo (N17): empieza a grabar a >= WORK_START_SPEED_KMH y solo para por debajo
 * de WORK_STOP_SPEED_KMH. Con un único umbral, una máquina casi parada (v = ±0,2–0,4 km/h) cortaba y creaba
 * tramos varias veces por segundo.
 */
export const WORK_START_SPEED_KMH = 0.5;
export const WORK_STOP_SPEED_KMH = 0.2;

/**
 * Qué se graba ahora (única fuente de verdad): 'work' = trabajo en campo (apero bajado y en movimiento),
 * 'transport' = desplazamiento sin trabajar (cualquier vehículo con el apero subido o remolque), o null.
 * `prev` es lo que se grababa en la muestra anterior ('work' activa la histéresis); sin él se aplica el umbral de inicio.
 */
export function recordKind(data, prev = null) {
  if (data.isInVehicle === false) return null;
  const speed = Math.abs(data.speed || 0);
  if (RECORDABLE_WORK_TYPES.has(data.workType) && data.implementLowered && speed >= (prev === 'work' ? WORK_STOP_SPEED_KMH : WORK_START_SPEED_KMH)) return 'work';
  if (!data.implementLowered && speed >= TRANSPORT_MIN_SPEED_KMH) return 'transport';
  return null;
}

/** Ruta Windows \\.\pipe\NAME — tolera .env con escapes duplicados (\\\\.\\pipe\\...) */
export function resolvePipeName() {
  const raw = (process.env.NAMED_PIPE_NAME || 'SHTelemetry').trim().replace(/^["']|["']$/g, '');
  const base = raw
    .replace(/^.*\\pipe[\\/]*/i, '')
    .replace(/^\.\\+/, '')
    .replace(/^\\+/, '')
    || 'SHTelemetry';
  return `\\\\.\\pipe\\${base}`;
}

/**
 * Servicio de Telemetría — Named Pipe (Windows)
 *
 * Arquitectura:
 * SHTelemetry (Lua mod) --> \\.\pipe\SHTelemetry --> TelemetryService
 *
 * El mod envía datos JSON línea por línea
 */
export default class TelemetryService {
  constructor(logger) {
    this.logger = logger;
    this.server = null;
    this.currentClient = null;
    this.updateCallback = null;
    this.isConnected = false;
    this.isRealData = false;
    this.updateInterval = parseInt(process.env.UPDATE_FREQUENCY_MS) || 33;
    this.clientCount = 0;
    this.buffer = '';
    this.pendingObject = '';
    this._lastLogMs = 0;   // throttle logger a 1 muestra/s
    this._sessionFile = null; // ruta del .jsonl activo
    this._activeCampo = -1;   // campo forzado a mano (-1 = automático: el detectado por el mod por la posición)
    this._sessionSamples = 0; // muestras grabadas en el archivo de sesión activo
    this._massEma = null;     // EMA de totalMassT — filtra oscilaciones dinámicas de carga de rueda
    this._recKind = null;     // lo que se grababa en la muestra anterior (histéresis de recordKind)
    this._emitInterval = null;
    this._pipeListening = false;
    this._pipeRetryCount = 0;
    
    // Datos actuales
    this.currentData = {
      rpm: 0,
      consumption: 0,
      torque: 0,
      maxTorqueNm: 0,
      powerKW: 0,
      engineLoad: 0,
      accelerator: 0,
      speed: 0,
      gear: 0,
      gearGroupName: '',
      temperature: 0,
      fuelLevel: 0,
      fuelLiters: 0,
      fuelCapacity: 0,
      vehicleName: '',
      pitch: 0,
      roll: 0,
      driveType: '4WD',
      wheelTraction: [
        { position: 'FL', motorized: true,  torquePercent: 0, slip: 0, speedMs: 0, contact: false, tireLoadKN: null, longSlip: null, latSlip: null, groundType: null },
        { position: 'FR', motorized: true,  torquePercent: 0, slip: 0, speedMs: 0, contact: false, tireLoadKN: null, longSlip: null, latSlip: null, groundType: null },
        { position: 'RL', motorized: true,  torquePercent: 0, slip: 0, speedMs: 0, contact: false, tireLoadKN: null, longSlip: null, latSlip: null, groundType: null },
        { position: 'RR', motorized: true,  torquePercent: 0, slip: 0, speedMs: 0, contact: false, tireLoadKN: null, longSlip: null, latSlip: null, groundType: null }
      ],

      mrPowerBandMinRpm: 0,
      mrPowerBandMaxRpm: 0,
      mrPeakPowerRpm: 0,
      mrMinEcoRpm: 0,
      minRpm: 0,
      maxRpm: 0,
      vehicleMassT: 0,
      implementMassT: 0,
      totalMassT: 0,
      tractorDamage: 0,
      vehicleWearAmount: 0,
      isVehicleBroken: false,
      implementsAttached: 0,
      implementName: '',
      implementLowered: false,
      implementWorking: false,
      speedLimit: 0,
      farmlandId: 0,
      fieldId: 0,
      workWidth: 0,
      fuelPricePerLiter: 0,
      fuelUsageSetting: 0,
      cargoMassT: 0,
      cargoPct: 0,
      cargoLiters: 0,
      cargoCapacityL: 0,
      workType: 'TRANSPORT',
      cropType: '',
      isMotorStarted: false,
      isInVehicle: true,
      transmissionType: 'manual',
      telemetrySource: '',
      timestamp: Date.now()
    };
  }

  /**
   * Iniciar servidor de Named Pipe
   */
  startCollecting(callback) {
    this.updateCallback = callback;
    this.isConnected = false;
    this.isRealData = false;

    if (this._emitInterval) {
      clearInterval(this._emitInterval);
      this._emitInterval = null;
    }

    if (this.server) {
      try {
        this.server.close();
      } catch (_) {
        // ignore
      }
      this.server = null;
    }

    try {
      const pipeName = resolvePipeName();
      
      this.server = net.createServer((socket) => {
        this.clientCount++;
        const clientId = this.clientCount;

        this.logger.info(`✓ SHTelemetry conectado a Named Pipe (cliente #${clientId})`);
        this.currentClient = socket;
        this.isConnected = true;
        this.isRealData = true;
        this.buffer = '';
        this.pendingObject = '';

        // Recibir datos línea por línea
        socket.on('data', (chunk) => {
          try {
            this.handleData(chunk.toString());
          } catch (err) {
            this.logger.error(`Error procesando datos: ${err.message}`);
          }
        });

        socket.on('end', () => {
          this.logger.warn(`✗ SHTelemetry desconectado (cliente #${clientId})`);
          if (this.currentClient === socket) {
            this.currentClient = null;
          }
          this.isConnected = false;
          this.isRealData = false;
          this.currentData.telemetrySource = '';
          this._massEma = null; // resetear EMA al desconectar (puede ser otro vehículo)
          this._recKind = null;
        });

        socket.on('error', (err) => {
          this.logger.error(`Error socket: ${err.message}`);
          if (this.currentClient === socket) {
            this.currentClient = null;
          }
          this.isConnected = false;
          this.isRealData = false;
          this.currentData.telemetrySource = '';
        });
      });

      // Manejar errores del servidor
      this.server.on('error', (err) => {
        this._pipeListening = false;
        this.isConnected = false;
        this.isRealData = false;

        if (err.code === 'EADDRINUSE' || err.code === 'ENOENT') {
          this.logger.error(
            `Named Pipe no disponible (${err.code}): otra instancia del backend ya usa ${pipeName}. ` +
            'Cierra la ventana anterior o ejecuta stop_dashboard.bat desde la raíz del proyecto.'
          );
          return;
        }

        this.logger.error(`Error servidor Named Pipe: ${err.message}`);
        if (this._pipeRetryCount >= 5) {
          this.logger.error('Demasiados reintentos de Named Pipe — reinicia el backend.');
          return;
        }

        if (!this.connectionRetryTimeout) {
          this._pipeRetryCount++;
          this.connectionRetryTimeout = setTimeout(() => {
            this.connectionRetryTimeout = null;
            if (!this._pipeListening) {
              this.logger.info(`Reintentando Named Pipe (${this._pipeRetryCount}/5)...`);
              this.startCollecting(this.updateCallback);
            }
          }, 2000);
        }
      });

      // Escuchar en Named Pipe
      this.server.listen(pipeName, () => {
        this._pipeListening = true;
        this._pipeRetryCount = 0;
        this.logger.info(`✓ Servidor escuchando en Named Pipe: ${pipeName}`);
      });

      // Emitir estado al dashboard siempre; grabar JSONL solo con datos reales del juego
      this._emitInterval = setInterval(() => {
        if (!this.updateCallback) return;
        const d = this.getCurrentData();
        this.updateCallback(d);
        if (this.isRealData && d.telemetrySource !== 'mock') {
          this._logSample(d);
        }
      }, this.updateInterval);

      this.logger.info(`✓ Recolección de datos iniciada (${Math.round(1000 / this.updateInterval)} FPS) - Esperando SHTelemetry en Named Pipe...`);

    } catch (err) {
      this.logger.error(`Error iniciando servidor: ${err.message}`);
    }
  }

  /**
   * Procesar datos JSON del mod
   */
  handleData(chunk) {
    this.buffer += chunk;

    // Primero intentar parseo por líneas
    const lines = this.buffer.split('\n');
    this.buffer = lines.pop() || '';

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line) continue;
      if (this.tryParseTelemetryJson(line)) {
        continue;
      }
    }

    // Fallback: si el emisor no manda saltos de línea, extraer el objeto JSON raíz completo.
    // Usar indexOf (primer '{') para obtener el objeto raíz, no un sub-objeto interior.
    if (this.buffer.includes('{') && this.buffer.includes('}')) {
      const candidate = this.buffer;
      const firstOpen  = candidate.indexOf('{');
      const lastClose  = candidate.lastIndexOf('}');

      if (firstOpen !== -1 && lastClose > firstOpen) {
        const jsonText = candidate.slice(firstOpen, lastClose + 1).trim();
        if (this.tryParseTelemetryJson(jsonText)) {
          this.buffer = candidate.slice(lastClose + 1);
        }
      }
    }
  }

  tryParseTelemetryJson(text) {
    if (!text || text[0] !== '{') {
      return false;
    }

    try {
      const obj = JSON.parse(text);
      this.parseData(obj);
      return true;
    } catch (err) {
      // JSON incompleto (chunk parcial): ignorar silenciosamente, se completará en el siguiente chunk
      return false;
    }
  }

  /**
   * Parsear datos del JSON de SHTelemetry
   */
  parseData(obj) {
    // El mod envía null cuando un valor es NaN/inf (ver encode_number): se ignora y se conserva el último valor válido
    for (const k of Object.keys(obj)) {
      if (obj[k] === null) delete obj[k];
    }
    // Fuera del vehículo el mod solo envía isInVehicle=false: limpiar el estado
    // dependiente del vehículo para no grabar ni mostrar datos obsoletos.
    if (obj.isInVehicle === false) {
      Object.assign(this.currentData, {
        isInVehicle: false,
        rpm: 0, speed: 0, torque: 0, powerKW: 0, engineLoad: 0, accelerator: 0,
        consumption: 0, isMotorStarted: false,
        implementLowered: false, implementWorking: false
      });
      this._massEma = null;
      this.currentData.timestamp = Date.now();
      return;
    }
    this.currentData.isInVehicle = true;

    // Mapeo directo
    if (obj.rpm !== undefined) this.currentData.rpm = obj.rpm;
    if (obj.fuelUsage !== undefined) this.currentData.consumption = obj.fuelUsage;
    if (obj.torqueNm !== undefined) this.currentData.torque = obj.torqueNm;
    if (obj.maxTorqueNm !== undefined) this.currentData.maxTorqueNm = obj.maxTorqueNm;
    if (obj.powerKW !== undefined) this.currentData.powerKW = obj.powerKW;
    if (obj.vehicleName !== undefined) this.currentData.vehicleName = obj.vehicleName;
    if (obj.telemetrySource === 'mock' || obj.telemetrySource === 'fs25') {
      this.currentData.telemetrySource = obj.telemetrySource;
    } else if (obj.vehicleName && String(obj.vehicleName).includes('(Simulado)')) {
      this.currentData.telemetrySource = 'mock';
    } else if (this.isRealData && !this.currentData.telemetrySource) {
      this.currentData.telemetrySource = 'fs25';
    }
    if (obj.motorLoad !== undefined) this.currentData.engineLoad = obj.motorLoad;
    // Patinaje medio de ruedas motrices calculado por MoreRealistic (0-1); si no llega, se calcula en toClientPayload
    if (obj.mrAvgDrivenWheelsSlip !== undefined) this.currentData.mrAvgDrivenWheelsSlip = obj.mrAvgDrivenWheelsSlip;
    if (obj.cropType !== undefined) this.currentData.cropType = obj.cropType;
    if (obj.accelerator !== undefined) this.currentData.accelerator = obj.accelerator;
    if (obj.speedLimit !== undefined) this.currentData.speedLimit = obj.speedLimit;
    // Contexto detectado por el mod: campo (por posición), ancho de la herramienta y precio del gasoil
    for (const k of ['farmlandId', 'fieldId', 'workWidth', 'fuelPricePerLiter', 'fuelUsageSetting',
                     'cargoMassT', 'cargoPct', 'cargoLiters', 'cargoCapacityL']) {
      if (obj[k] !== undefined) this.currentData[k] = obj[k];
    }
    if (obj.speed !== undefined) this.currentData.speed = obj.speed;
    if (obj.gearName !== undefined) this.currentData.gear = obj.gearName;
    if (obj.gearGroupName !== undefined) this.currentData.gearGroupName = obj.gearGroupName || '';
    if (obj.motorTemperature !== undefined) this.currentData.temperature = obj.motorTemperature;
    if (obj.fuelPercentage !== undefined) this.currentData.fuelLevel = obj.fuelPercentage;
    if (obj.fuelLevel    !== undefined) this.currentData.fuelLiters   = obj.fuelLevel;
    if (obj.fuelCapacity !== undefined) this.currentData.fuelCapacity = obj.fuelCapacity;
    // tractorDamage = daño físico por accidente (vehicleDamageAmount, casi siempre 0)
    // vehicleWearAmount = desgaste de uso normal (0.0-1.0); es lo que cambia con el uso
    if (obj.vehicleDamageAmount !== undefined) this.currentData.tractorDamage = Math.min(100, (obj.vehicleDamageAmount > 0 && obj.vehicleDamageAmount < 1 ? obj.vehicleDamageAmount * 100 : obj.vehicleDamageAmount));
    if (obj.vehicleWearAmount !== undefined) this.currentData.vehicleWearAmount = Math.max(0, Math.min(1, obj.vehicleWearAmount));
    if (obj.isVehicleBroken !== undefined) this.currentData.isVehicleBroken = !!obj.isVehicleBroken;
    if (!this.currentData.isVehicleBroken && this.currentData.tractorDamage >= 100) this.currentData.isVehicleBroken = true;
    if (obj.isMotorStarted  !== undefined) this.currentData.isMotorStarted  = !!obj.isMotorStarted;
    // pitch/roll: captureVehiclePositionAndRotation siempre los calcula vía localDirectionToWorld
    if (obj.pitch !== undefined) this.currentData.pitch = obj.pitch;
    if (obj.roll  !== undefined) this.currentData.roll  = obj.roll;
    if (obj.mrPowerBandMinRpm !== undefined) this.currentData.mrPowerBandMinRpm = obj.mrPowerBandMinRpm;
    if (obj.mrPowerBandMaxRpm !== undefined) this.currentData.mrPowerBandMaxRpm = obj.mrPowerBandMaxRpm;
    if (obj.mrPeakPowerRpm    !== undefined) this.currentData.mrPeakPowerRpm    = obj.mrPeakPowerRpm;
    if (obj.mrMinEcoRpm       !== undefined) this.currentData.mrMinEcoRpm       = obj.mrMinEcoRpm;
    if (obj.minRpm            !== undefined) this.currentData.minRpm            = obj.minRpm;
    if (obj.maxRpm            !== undefined) this.currentData.maxRpm            = obj.maxRpm;
    // Masa real del vehículo (en toneladas, enviada por SHTelemetry.lua via getTotalMass)
    if (obj.vehicleMassT   !== undefined) this.currentData.vehicleMassT   = obj.vehicleMassT;
    if (obj.implementMassT !== undefined) this.currentData.implementMassT = obj.implementMassT;
    if (obj.totalMassT !== undefined) {
      const raw = obj.totalMassT;
      if (raw > 0) {
        // EMA α=0.04: ventana efectiva ~25 muestras (~1.5s a 60fps)
        // Estabiliza oscilaciones de carga dinámica de rueda sin retrasar demasiado
        if (this._massEma === null) {
          this._massEma = raw;  // primera muestra: inicializar sin filtrar
        } else {
          this._massEma = this._massEma + 0.04 * (raw - this._massEma);
        }
        this.currentData.totalMassT = +this._massEma.toFixed(2);
      }
    }
    // Wheel traction (from captureWheelData in SHTelemetry_Extensions)
    if (obj.driveType !== undefined) this.currentData.driveType = obj.driveType;
    // Lua sends wheelTraction as a 1-indexed table → JSON may be array or {"1":{},"2":{}...}
    if (obj.wheelTraction !== undefined) {
      var wt = obj.wheelTraction;
      var arr = Array.isArray(wt) ? wt : [wt['1'], wt['2'], wt['3'], wt['4']];
      if (arr && arr.length >= 4) {
        this.currentData.wheelTraction = arr.map(function(w) {
          return {
            position:     (w && w.position)     || '?',
            motorized:    !!(w && w.motorized),
            torquePercent:(w && w.torquePercent) || 0,
            slip:         (w && w.slip)          || 0,
            speedMs:      (w && w.speedMs)       || 0,
            contact:      !!(w && w.contact),
            tireLoadKN:   (w && w.tireLoadKN  != null) ? w.tireLoadKN  : null,
            longSlip:     (w && w.longSlip    != null) ? w.longSlip    : null,
            longSlipSigned: (w && w.longSlipSigned != null) ? w.longSlipSigned : null,
            latSlip:      (w && w.latSlip     != null) ? w.latSlip     : null,
            groundType:   (w && w.groundType)  || null,
            rrFx:         (w && w.rrFx       != null) ? w.rrFx        : null,
            pressureFx:   (w && w.pressureFx  != null) ? w.pressureFx  : null
          };
        });
      }
    }
    for (var wi = 1; wi <= 4; wi++) {
      if (obj['wheel_' + wi + '_pressure'] !== undefined) this.currentData['wheel_' + wi + '_pressure'] = obj['wheel_' + wi + '_pressure'];
      if (obj['wheel_' + wi + '_wear']     !== undefined) this.currentData['wheel_' + wi + '_wear']     = obj['wheel_' + wi + '_wear'];
    }

    // Implement fields (captureWorkData en SHTelemetry_Extensions.lua)
    if (obj.implementsAttached !== undefined) this.currentData.implementsAttached = obj.implementsAttached;
    if (obj.implementName      !== undefined) this.currentData.implementName      = obj.implementName  || '';
    if (obj.implementLowered   !== undefined) this.currentData.implementLowered   = !!obj.implementLowered;
    if (obj.implementWorking   !== undefined) this.currentData.implementWorking   = !!obj.implementWorking;
    if (obj.workType           !== undefined) this.currentData.workType           = obj.workType      || 'TRANSPORT';
    if (obj.transmissionType   !== undefined) this.currentData.transmissionType   = obj.transmissionType;

    this.currentData.timestamp = Date.now();
  }

  /**
   * Logger JSONL — graba 1 muestra/s cuando la herramienta está trabajando
   */
  /** Única fuente de verdad de "grabando": misma condición que _logSample + datos reales. */
  _isRecording(data) {
    return !!(this.isRealData && data.telemetrySource !== 'mock' && recordKind(data, this._recKind));
  }

  _logSample(data) {
    // Trabajo: implemento bajado Y vehículo en movimiento (histéresis 0,5 / 0,2 km/h, ver recordKind). No filtramos por implementWorking:
    // la detección Lua puede ser conservadora (spec_cutter.isWorking es false en cabeceras o al inicio del pase).
    // Transporte: sin trabajar y a más de TRANSPORT_MIN_SPEED_KMH; se guarda aparte del campo (sin_campo).
    const kind = recordKind(data, this._recKind);
    this._recKind = kind;
    if (!kind) return;

    const now = Date.now();
    if (now - this._lastLogMs < 1000) return;
    this._lastLogMs = now;

    // Construir ruta: Data/sessions/campo_3/YYYY-MM-DD_Vehiculo_WorkType.jsonl
    const today     = new Date().toISOString().slice(0, 10);
    const safeName  = (data.vehicleName || 'unknown').replace(/[^a-zA-Z0-9_\-]/g, '_');
    const workType  = kind === 'transport' ? 'TRANSPORT' : (data.workType || 'TRANSPORT');
    // Campo elegido a mano; si no hay, el detectado por posición (el selector manual manda siempre).
    // El transporte no pertenece a ningún campo.
    const campo     = kind === 'transport' ? -1
      : (this._activeCampo > 0 ? this._activeCampo : (data.fieldId > 0 ? data.fieldId : -1));
    const campoDir  = campo > 0 ? `campo_${campo}` : 'sin_campo';
    const sessionDir = join(DATA_DIR, campoDir);
    const fileName  = `${today}_${safeName}_${workType}.jsonl`;
    const filePath  = join(sessionDir, fileName);

    if (this._sessionFile !== filePath) {
      this._sessionFile = filePath;
      this._sessionSamples = 0;
      try {
        if (!existsSync(sessionDir)) mkdirSync(sessionDir, { recursive: true });
      } catch (err) {
        this.logger.error(`Logger: no se pudo crear directorio ${sessionDir}: ${err.message}`);
        return;
      }
      this.logger.info(`Logger: grabando en ${campoDir}/${fileName}`);
    }

    // Campos derivados de carga de ejes
    const wt = data.wheelTraction || [];
    const flKN = (wt[0]?.tireLoadKN) || 0;
    const frKN = (wt[1]?.tireLoadKN) || 0;
    const rlKN = (wt[2]?.tireLoadKN) || 0;
    const rrKN = (wt[3]?.tireLoadKN) || 0;
    const totalKN = flKN + frKN + rlKN + rrKN;
    const frontKN = flKN + frKN;

    const sample = {
      ts:             Math.floor(now / 1000),
      campo:          campo > 0 ? campo : null,
      tractorId:      data.vehicleName   || '',
      workType,
      cropType:       data.cropType       || '',
      implementName:  data.implementName || '',
      rpm:            data.rpm           || 0,
      torque:         data.torque        || 0,
      motorLoad:      +((data.engineLoad  || 0).toFixed(2)),  // engineLoad ya es 0-100
      accelerator:    +((data.accelerator || 0).toFixed(1)),  // 0-100%
      fuelUsage:      +(data.consumption || 0).toFixed(2),
      speed:          +(Math.abs(data.speed || 0)).toFixed(2),
      gear:           data.gear          || 'N',
      wheelSlipRL:    TelemetryService.slipPercent(wt[2]?.longSlip),
      wheelSlipRR:    TelemetryService.slipPercent(wt[3]?.longSlip),
      pitch:          +(data.pitch        || 0).toFixed(2),
      roll:           +(data.roll         || 0).toFixed(2),
      totalMassT:     totalKN > 0 ? +(totalKN / 9.81).toFixed(2) : (data.totalMassT || 0),
      frontAxleLoad:  +frontKN.toFixed(2),
      frontAxleRatio: totalKN > 0 ? +(frontKN / totalKN).toFixed(3) : 0.5,
      transmissionType: data.transmissionType || 'manual',
      cargoMassT:     +(data.cargoMassT || 0).toFixed(2),   // t transportadas (0 = vacío)
      cargoPct:       +(data.cargoPct   || 0).toFixed(1),   // % de la capacidad de carga
      speedLimit:     +(data.speedLimit || 0).toFixed(1)    // límite efectivo del juego (0 = sin límite)
    };

    try {
      appendFileSync(filePath, JSON.stringify(sample) + '\n', 'utf8');
      this._sessionSamples++;
    } catch (err) {
      this.logger.error(`Logger: error escribiendo muestra: ${err.message}`);
    }
  }

  /**
   * Garantiza 4 ruedas con defaults (usado en payload cliente y tests).
   */
  static ensureWheelTraction(wt) {
    const positions = ['FL', 'FR', 'RL', 'RR'];
    const empty = (pos) => ({
      position: pos,
      motorized: true,
      torquePercent: 0,
      slip: 0,
      speedMs: 0,
      contact: false,
      tireLoadKN: null,
      longSlip: null,
      latSlip: null,
      groundType: null,
      rrFx: null,
      pressureFx: null
    });
    const source = Array.isArray(wt) ? wt : [];
    return positions.map((pos, idx) => {
      const w = source[idx] || {};
      return {
        position: w.position ?? pos,
        motorized: w.motorized ?? true,
        torquePercent: w.torquePercent ?? 0,
        slip: w.slip ?? 0,
        speedMs: w.speedMs ?? 0,
        contact: w.contact ?? false,
        tireLoadKN: w.tireLoadKN ?? null,
        longSlip: w.longSlip ?? null,
        latSlip: w.latSlip ?? null,
        groundType: w.groundType ?? null,
        rrFx: w.rrFx ?? null,
        pressureFx: w.pressureFx ?? null
      };
    });
  }

  /** longSlip (fracción, puede superar 1 con la rueda bloqueada) → porcentaje acotado a 0–100. */
  static slipPercent(longSlip) {
    const v = Math.abs(Number(longSlip));
    if (!Number.isFinite(v)) return 0;
    return +Math.min(v * 100, 100).toFixed(1);
  }

  /** Media de longSlip en ruedas motrices traseras (0–1). */
  static computeMrAvgDrivenWheelsSlip(wheelTraction) {
    const wt = TelemetryService.ensureWheelTraction(wheelTraction);
    const rear = [wt[2], wt[3]];
    const slips = rear
      .map((w) => {
        const raw = w.longSlip != null ? w.longSlip : (w.slip || 0);
        return Math.abs(raw);
      })
      .filter((v) => v > 0);
    if (!slips.length) return 0;
    return slips.reduce((a, b) => a + b, 0) / slips.length;
  }

  /**
   * Payload unificado (GET /api/telemetry/current) con los alias que usa la GUI.
   */
  toClientPayload(data) {
    const wheelTraction = TelemetryService.ensureWheelTraction(data.wheelTraction);
    const powerKW = data.powerKW || 0;
    return {
      ...data,
      wheelTraction,
      engineSpeed: data.rpm ?? 0,
      motorTorque: data.torque ?? 0,
      motorLoad: data.engineLoad ?? 0,
      fuelUsagePerHour: data.consumption ?? 0,
      motorTemperature: data.temperature ?? 20,
      fuelPercentage: data.fuelLevel ?? 100,
      currentGear: data.gear ?? 'N',
      powerHP: powerKW * 1.35962,
      mrAvgDrivenWheelsSlip: data.mrAvgDrivenWheelsSlip
        ?? TelemetryService.computeMrAvgDrivenWheelsSlip(wheelTraction),
      isRecording: this._isRecording(data),
      sessionSamples: this._sessionSamples,
      isRealData: this.isRealData,
      isConnected: this.isConnected,
      timestamp: data.timestamp || Date.now()
    };
  }

  /**
   * Obtener datos actuales (formato listo para el dashboard)
   */
  getCurrentData() {
    return this.toClientPayload(this.currentData);
  }

  /**
   * Detener servidor
   */
  stop() {
    if (this._emitInterval) {
      clearInterval(this._emitInterval);
      this._emitInterval = null;
    }
    if (this.connectionRetryTimeout) {
      clearTimeout(this.connectionRetryTimeout);
      this.connectionRetryTimeout = null;
    }

    if (this.currentClient) {
      try {
        this.currentClient.destroy();
      } catch (err) {
        // ignore
      }
      this.currentClient = null;
    }

    if (this.server) {
      try {
        this.server.close();
      } catch (err) {
        // ignore
      }
      this.server = null;
    }

    this.isConnected = false;
    this.isRealData = false;
    this._pipeListening = false;
  }
}
