import { test, describe } from 'node:test';
import assert from 'node:assert';
import { readFileSync, unlinkSync, existsSync, rmdirSync } from 'fs';
import { dirname } from 'path';
import TelemetryService, { resolvePipeName, recordKind } from '../src/services/telemetry.js';

const { computeMrAvgDrivenWheelsSlip } = TelemetryService;

const mockLogger = {
  info: () => {},
  error: () => {},
  warn: () => {}
};

function near(a, b, delta = 0.01) {
  assert.ok(Math.abs(a - b) <= delta, `${a} ≈ ${b} (delta ${delta})`);
}

function wheel(pos) {
  return {
    position: pos,
    motorized: true,
    torquePercent: 50,
    slip: 0.02,
    speedMs: 3,
    contact: true,
    tireLoadKN: 25,
    longSlip: 0.05,
    latSlip: 0.01,
    groundType: 'soil',
    rrFx: 0.1,
    pressureFx: 1.0
  };
}

function validLogSample() {
  return {
    implementLowered: true,
    speed: 5.0,
    vehicleName: 'MF_8570',
    workType: 'HARVESTER',
    cropType: 'WHEAT',
    engineLoad: 75,
    accelerator: 80,
    consumption: 14.0,
    gear: '6F',
    pitch: 0.5,
    roll: 1.0,
    totalMassT: 12.5,
    transmissionType: 'cvt',
    wheelTraction: ['FL', 'FR', 'RL', 'RR'].map(wheel)
  };
}

describe('TelemetryService', () => {
  test('debe inicializarse con valores por defecto', () => {
    const service = new TelemetryService(mockLogger);
    assert.strictEqual(service.isConnected, false);
    assert.strictEqual(service.currentData.rpm, 0);
    assert.strictEqual(service.currentData.driveType, '4WD');
  });

  test('parseData debe mapear correctamente campos básicos', () => {
    const service = new TelemetryService(mockLogger);
    service.parseData({
      rpm: 1500,
      fuelUsage: 25.5,
      speed: 30,
      vehicleName: 'Fendt 724'
    });

    assert.strictEqual(service.currentData.rpm, 1500);
    assert.strictEqual(service.currentData.consumption, 25.5);
    assert.strictEqual(service.currentData.speed, 30);
    assert.strictEqual(service.currentData.vehicleName, 'Fendt 724');
  });

  test('parseData debe manejar campos específicos de MoreRealistic', () => {
    const service = new TelemetryService(mockLogger);
    service.parseData({
      mrPowerBandMinRpm: 1200,
      mrPowerBandMaxRpm: 1800,
      mrPeakPowerRpm: 1700,
      motorLoad: 85.5
    });

    assert.strictEqual(service.currentData.mrPowerBandMinRpm, 1200);
    assert.strictEqual(service.currentData.mrPowerBandMaxRpm, 1800);
    assert.strictEqual(service.currentData.mrPeakPowerRpm, 1700);
    assert.strictEqual(service.currentData.engineLoad, 85.5);
  });

  test('EMA para totalMassT debe suavizar cambios', () => {
    const service = new TelemetryService(mockLogger);
    service.parseData({ totalMassT: 10 });
    assert.strictEqual(service.currentData.totalMassT, 10);
    service.parseData({ totalMassT: 20 });
    assert.strictEqual(service.currentData.totalMassT, 10.4);
    service.parseData({ totalMassT: 20 });
    assert.strictEqual(service.currentData.totalMassT, 10.78);
  });

  test('handleData debe procesar chunks divididos por saltos de línea', () => {
    const service = new TelemetryService(mockLogger);
    let parsedCount = 0;
    service.parseData = () => { parsedCount++; };
    service.handleData('{"rpm":1000}\n{"rpm":1100}\n');
    assert.strictEqual(parsedCount, 2);
    assert.strictEqual(service.buffer, '');
  });

  test('handleData debe manejar JSON parcial en el buffer', () => {
    const service = new TelemetryService(mockLogger);
    let parsedCount = 0;
    service.parseData = () => { parsedCount++; };
    service.handleData('{"rpm":1000');
    assert.strictEqual(parsedCount, 0);
    assert.strictEqual(service.buffer, '{"rpm":1000');
    service.handleData('}\n');
    assert.strictEqual(parsedCount, 1);
    assert.strictEqual(service.buffer, '');
  });

  test('mapeo de tracción de ruedas debe ser robusto', () => {
    const service = new TelemetryService(mockLogger);
    service.parseData({
      driveType: 'AWD',
      wheelTraction: {
        '1': { position: 'FL', motorized: true, torquePercent: 25 },
        '2': { position: 'FR', motorized: true, torquePercent: 25 },
        '3': { position: 'RL', motorized: true, torquePercent: 25 },
        '4': { position: 'RR', motorized: true, torquePercent: 25 }
      }
    });

    assert.strictEqual(service.currentData.driveType, 'AWD');
    assert.strictEqual(service.currentData.wheelTraction.length, 4);
    assert.strictEqual(service.currentData.wheelTraction[0].position, 'FL');
    assert.strictEqual(service.currentData.wheelTraction[0].torquePercent, 25);
  });
});

describe('parseData — mapeo extendido', () => {
  test('mapea torque, cropType, workType, transmissionType e implementLowered', () => {
    const svc = new TelemetryService(mockLogger);
    svc.parseData({
      torqueNm: 450,
      cropType: 'WHEAT',
      workType: 'HARVESTER',
      implementLowered: 1,
      transmissionType: 'cvt'
    });
    assert.strictEqual(svc.currentData.torque, 450);
    assert.strictEqual(svc.currentData.cropType, 'WHEAT');
    assert.strictEqual(svc.currentData.workType, 'HARVESTER');
    assert.strictEqual(svc.currentData.transmissionType, 'cvt');
    assert.strictEqual(svc.currentData.implementLowered, true);
    svc.parseData({ implementLowered: 0 });
    assert.strictEqual(svc.currentData.implementLowered, false);
  });

  test('null del mod (NaN/inf) se ignora y conserva el último valor válido', () => {
    const svc = new TelemetryService(mockLogger);
    svc.parseData({ rpm: 1800, speed: 12, motorTemperature: 85, fuelPercentage: 40, gearName: 'D' });
    svc.parseData({ rpm: null, speed: null, motorTemperature: null, fuelPercentage: null, gearName: null, motorLoad: null });
    const p = svc.getCurrentData();
    assert.strictEqual(p.engineSpeed, 1800);
    assert.strictEqual(p.speed, 12);
    assert.strictEqual(p.motorTemperature, 85);
    assert.strictEqual(p.fuelPercentage, 40);
    assert.strictEqual(p.currentGear, 'D');
    assert.strictEqual(p.motorLoad, 0);
  });

  test('speedLimit (límite efectivo de velocidad del mod) llega al payload', () => {
    const svc = new TelemetryService(mockLogger);
    assert.strictEqual(svc.getCurrentData().speedLimit, 0);   // sin dato = sin límite
    svc.parseData({ speedLimit: 12.5 });
    assert.strictEqual(svc.getCurrentData().speedLimit, 12.5);
  });

  test('contexto detectado por el mod (campo, ancho, precio del gasoil) llega al payload', () => {
    const svc = new TelemetryService(mockLogger);
    const d0 = svc.getCurrentData();
    assert.deepStrictEqual([d0.fieldId, d0.workWidth, d0.fuelPricePerLiter], [0, 0, 0]);
    svc.parseData({ farmlandId: 7, fieldId: 13, workWidth: 9.1, fuelPricePerLiter: 1.5, fuelUsageSetting: 2 });
    const d = svc.getCurrentData();
    assert.deepStrictEqual([d.farmlandId, d.fieldId, d.workWidth, d.fuelPricePerLiter, d.fuelUsageSetting], [7, 13, 9.1, 1.5, 2]);
  });

  test('vehicleWearAmount clamped entre 0-1', () => {
    const svc = new TelemetryService(mockLogger);
    svc.parseData({ vehicleWearAmount: 1.5 });
    assert.strictEqual(svc.currentData.vehicleWearAmount, 1);
    svc.parseData({ vehicleWearAmount: -0.5 });
    assert.strictEqual(svc.currentData.vehicleWearAmount, 0);
  });

  test('vehicleDamageAmount y isVehicleBroken', () => {
    const svc = new TelemetryService(mockLogger);
    svc.parseData({ vehicleDamageAmount: 0.15 });
    near(svc.currentData.tractorDamage, 15.0);
    svc.parseData({ vehicleDamageAmount: 50 });
    near(svc.currentData.tractorDamage, 50);
    svc.parseData({ vehicleDamageAmount: 100, isVehicleBroken: false });
    assert.strictEqual(svc.currentData.isVehicleBroken, true);
  });

  test('campo no reconocido no rompe parseData', () => {
    const svc = new TelemetryService(mockLogger);
    assert.doesNotThrow(() => svc.parseData({ campoDesconocido: 'xyz' }));
  });
});

describe('parseData — EMA de totalMassT', () => {
  test('EMA converge y ignora valores <= 0', () => {
    const svc = new TelemetryService(mockLogger);
    svc.parseData({ totalMassT: 10.0 });
    for (let i = 0; i < 100; i++) svc.parseData({ totalMassT: 20.0 });
    assert.ok(svc.currentData.totalMassT > 19.0);

    const svc2 = new TelemetryService(mockLogger);
    svc2.parseData({ totalMassT: 15.0 });
    const before = svc2.currentData.totalMassT;
    svc2.parseData({ totalMassT: 0 });
    assert.strictEqual(svc2.currentData.totalMassT, before);
  });
});

describe('parseData — wheelTraction', () => {
  test('array y objeto Lua 1-indexed', () => {
    const svc = new TelemetryService(mockLogger);
    svc.parseData({ wheelTraction: ['FL', 'FR', 'RL', 'RR'].map(wheel) });
    assert.strictEqual(svc.currentData.wheelTraction[0].position, 'FL');
    near(svc.currentData.wheelTraction[2].tireLoadKN, 25);

    const luaObj = { '1': wheel('FL'), '2': wheel('FR'), '3': wheel('RL'), '4': wheel('RR') };
    svc.parseData({ wheelTraction: luaObj });
    assert.strictEqual(svc.currentData.wheelTraction[1].position, 'FR');
  });
});

describe('tryParseTelemetryJson', () => {
  test('JSON válido, incompleto o inválido', () => {
    const svc = new TelemetryService(mockLogger);
    assert.strictEqual(svc.tryParseTelemetryJson('{"rpm":2000}'), true);
    assert.strictEqual(svc.currentData.rpm, 2000);
    assert.strictEqual(svc.tryParseTelemetryJson('{"rpm":200'), false);
    assert.strictEqual(svc.tryParseTelemetryJson('hola mundo'), false);
    assert.strictEqual(svc.tryParseTelemetryJson(''), false);
  });
});

describe('emisión al dashboard', () => {
  test('callback emite aunque isRealData sea false', async () => {
    const svc = new TelemetryService(mockLogger);
    let count = 0;
    svc.startCollecting(() => { count += 1; });
    await new Promise((resolve) => setTimeout(resolve, 40));
    assert.ok(count > 0, 'debe emitir estado inicial sin esperar al juego');
    svc.stop();
  });
});

describe('toClientPayload', () => {
  test('expone aliases para el dashboard', () => {
    const svc = new TelemetryService(mockLogger);
    svc.parseData({ rpm: 1800, motorLoad: 70, fuelUsage: 12.5, torqueNm: 400 });
    const payload = svc.getCurrentData();
    assert.strictEqual(payload.engineSpeed, 1800);
    assert.strictEqual(payload.motorLoad, 70);
    assert.strictEqual(payload.fuelUsagePerHour, 12.5);
    assert.strictEqual(payload.motorTorque, 400);
    assert.strictEqual(payload.wheelTraction.length, 4);
  });
});

describe('_logSample', () => {
  test('no graba trabajo sin implemento bajado o con speed baja (ni transporte a poca velocidad)', () => {
    const svc = new TelemetryService(mockLogger);
    svc._activeCampo = 1;
    const data = validLogSample();
    data.implementLowered = false;
    data.speed = 1.5;                       // maniobra: por debajo del mínimo de transporte
    svc._logSample(data);
    assert.strictEqual(svc._sessionFile, null);

    data.implementLowered = true;
    data.speed = 0.1;
    svc._logSample(data);
    assert.strictEqual(svc._sessionFile, null);
  });

  test('graba JSONL con campos requeridos', () => {
    const svc = new TelemetryService(mockLogger);
    svc._activeCampo = 42;
    svc._lastLogMs = 0;
    svc._logSample(validLogSample());
    const filePath = svc._sessionFile;
    assert.ok(filePath);
    assert.ok(filePath.includes('campo_42'));
    assert.ok(filePath.endsWith('.jsonl'));

    const sample = JSON.parse(readFileSync(filePath, 'utf8').trim());
    const required = ['ts', 'campo', 'tractorId', 'workType', 'cropType', 'rpm', 'motorLoad',
      'accelerator', 'fuelUsage', 'speed', 'gear', 'wheelSlipRL', 'wheelSlipRR', 'pitch', 'roll',
      'totalMassT', 'frontAxleLoad', 'frontAxleRatio', 'transmissionType'];
    for (const field of required) {
      assert.ok(field in sample, `Falta campo "${field}"`);
    }
    assert.strictEqual(sample.campo, 42);
    assert.strictEqual(sample.workType, 'HARVESTER');

    if (existsSync(filePath)) unlinkSync(filePath);
  });
});

describe('computeMrAvgDrivenWheelsSlip', () => {
  test('media de longSlip trasero', () => {
    const slip = computeMrAvgDrivenWheelsSlip([
      { slip: 0.1 },
      { slip: 0.1 },
      { longSlip: 0.12 },
      { longSlip: 0.08 }
    ]);
    assert.ok(Math.abs(slip - 0.1) < 0.001);
  });

  test('sin datos traseros devuelve 0', () => {
    assert.strictEqual(computeMrAvgDrivenWheelsSlip([]), 0);
  });
});

describe('resolvePipeName', () => {
  const expected = '\\\\.\\pipe\\SHTelemetry';

  test('nombre simple desde .env', () => {
    process.env.NAMED_PIPE_NAME = 'SHTelemetry';
    assert.strictEqual(resolvePipeName(), expected);
  });

  test('ruta completa con escapes duplicados (bug .env antiguo)', () => {
    process.env.NAMED_PIPE_NAME = '\\\\.\\pipe\\SHTelemetry';
    assert.strictEqual(resolvePipeName(), expected);
  });

  test('sin variable de entorno', () => {
    delete process.env.NAMED_PIPE_NAME;
    assert.strictEqual(resolvePipeName(), expected);
  });
});

describe('isInVehicle (B1)', () => {
  test('al salir del vehículo se limpia el estado y no se graba', () => {
    const svc = new TelemetryService(mockLogger);
    svc.parseData({ rpm: 1800, speed: 8, implementLowered: true, implementWorking: true, workType: 'HARVESTER' });
    assert.strictEqual(svc.currentData.implementLowered, true);

    svc.parseData({ isInVehicle: false });
    assert.strictEqual(svc.currentData.isInVehicle, false);
    assert.strictEqual(svc.currentData.rpm, 0);
    assert.strictEqual(svc.currentData.speed, 0);
    assert.strictEqual(svc.currentData.implementLowered, false);
    assert.strictEqual(svc.currentData.implementWorking, false);
  });

  test('sin campo elegido a mano graba en el campo detectado por posición', () => {
    const svc = new TelemetryService(mockLogger);
    svc._activeCampo = -1;
    svc._lastLogMs = 0;
    svc._logSample({ ...validLogSample(), fieldId: 43 });
    const filePath = svc._sessionFile;
    assert.ok(filePath && filePath.includes('campo_43'), String(filePath));
    try {
      assert.strictEqual(JSON.parse(readFileSync(filePath, 'utf8').trim()).campo, 43);
    } finally {
      unlinkSync(filePath);
      try { rmdirSync(dirname(filePath)); } catch { /* no vacío */ }
    }
  });

  test('el campo elegido a mano manda sobre el detectado', () => {
    const svc = new TelemetryService(mockLogger);
    svc._activeCampo = 44;
    svc._lastLogMs = 0;
    svc._logSample({ ...validLogSample(), fieldId: 43 });
    const filePath = svc._sessionFile;
    assert.ok(filePath && filePath.includes('campo_44'), String(filePath));
    try {
      assert.strictEqual(JSON.parse(readFileSync(filePath, 'utf8').trim()).campo, 44);
    } finally {
      unlinkSync(filePath);
      try { rmdirSync(dirname(filePath)); } catch { /* no vacío */ }
    }
  });

  test('recordKind: trabajo, transporte o nada', () => {
    const base = { isInVehicle: true, workType: 'SOWER', implementLowered: true, speed: 5 };
    assert.strictEqual(recordKind(base), 'work');
    assert.strictEqual(recordKind({ ...base, speed: 0.1 }), null);
    assert.strictEqual(recordKind({ ...base, implementLowered: false, speed: 2.9 }), null);
    assert.strictEqual(recordKind({ ...base, implementLowered: false, speed: 3 }), 'transport');
    // el apero subido de camino al campo es transporte aunque el implemento sea de trabajo
    assert.strictEqual(recordKind({ ...base, workType: 'HARVESTER', implementLowered: false, speed: 18 }), 'transport');
    // remolque y vehículo sin implemento (el mod los clasifica como TRANSPORT / UNKNOWN)
    assert.strictEqual(recordKind({ ...base, workType: 'TRANSPORT', implementLowered: false, speed: 30 }), 'transport');
    assert.strictEqual(recordKind({ ...base, workType: 'UNKNOWN', implementLowered: false, speed: 30 }), 'transport');
    // marcha atrás cuenta por valor absoluto; fuera del vehículo no se graba
    assert.strictEqual(recordKind({ ...base, implementLowered: false, speed: -8 }), 'transport');
    assert.strictEqual(recordKind({ ...base, isInVehicle: false }), null);
    // tipo desconocido con el apero "bajado" no es trabajo
    assert.strictEqual(recordKind({ ...base, workType: 'UNKNOWN' }), null);
  });

  test('recordKind: histéresis del trabajo (N17) — empieza a 0,5 km/h y para por debajo de 0,2', () => {
    const base = { isInVehicle: true, workType: 'HARVESTER', implementLowered: true };
    // parado/casi parado: no empieza hasta 0,5 km/h
    assert.strictEqual(recordKind({ ...base, speed: 0.4 }), null);
    assert.strictEqual(recordKind({ ...base, speed: 0.5 }), 'work');
    // ya grabando: aguanta las oscilaciones de ±0,2–0,4 km/h (también en marcha atrás)
    for (const v of [0.4, -0.3, 0.2, -0.2, 0.3]) assert.strictEqual(recordKind({ ...base, speed: v }, 'work'), 'work', `v=${v}`);
    assert.strictEqual(recordKind({ ...base, speed: 0.1 }, 'work'), null);
    // la histéresis solo se hereda del trabajo, no del transporte
    assert.strictEqual(recordKind({ ...base, speed: 0.3 }, 'transport'), null);
  });

  test('N17: una máquina casi parada no parpadea entre grabar y no grabar', () => {
    const svc = new TelemetryService(mockLogger);
    svc.isRealData = true;
    const base = { ...validLogSample(), speed: 0.6 };
    assert.strictEqual(svc._isRecording(base), true);
    svc._logSample(base);                               // empieza a grabar
    const seq = [0.4, -0.3, 0.3, -0.4, 0.25, -0.2].map(v => {
      svc._logSample({ ...base, speed: v });
      return svc._isRecording({ ...base, speed: v });
    });
    assert.deepStrictEqual(seq, [true, true, true, true, true, true]);
    svc._logSample({ ...base, speed: 0.1 });            // se para de verdad
    assert.strictEqual(svc._isRecording({ ...base, speed: 0.3 }), false);
  });

  test('graba el transporte en sin_campo con workType TRANSPORT y la carga', () => {
    const svc = new TelemetryService(mockLogger);
    svc._activeCampo = 7;                   // aunque haya un campo elegido: el transporte no es de ningún campo
    svc._lastLogMs = 0;
    svc._logSample({ ...validLogSample(), workType: 'CULTIVATOR', implementLowered: false, speed: 22,
      fieldId: 43, cargoMassT: 18.5, cargoPct: 82.3, speedLimit: 40 });
    const filePath = svc._sessionFile;
    assert.ok(filePath && filePath.includes('sin_campo') && filePath.endsWith('_TRANSPORT.jsonl'), String(filePath));
    try {
      const s = JSON.parse(readFileSync(filePath, 'utf8').trim().split('\n').pop());
      assert.strictEqual(s.workType, 'TRANSPORT');
      assert.strictEqual(s.campo, null);
      assert.deepStrictEqual([s.cargoMassT, s.cargoPct, s.speedLimit], [18.5, 82.3, 40]);
      assert.strictEqual(s.speed, 22);
    } finally {
      unlinkSync(filePath);                 // el vehículo del test ('MF_8570') no existe en partidas reales
    }
  });

  test('_logSample no graba si isInVehicle es false', () => {
    const svc = new TelemetryService(mockLogger);
    svc._logSample({ ...validLogSample(), isInVehicle: false });
    assert.strictEqual(svc._sessionFile, null);
  });

  test('al volver a un vehículo se restablece isInVehicle', () => {
    const svc = new TelemetryService(mockLogger);
    svc.parseData({ isInVehicle: false });
    svc.parseData({ isInVehicle: true, rpm: 1200 });
    assert.strictEqual(svc.currentData.isInVehicle, true);
    assert.strictEqual(svc.currentData.rpm, 1200);
  });
});

describe('isRecording y sessionSamples (B4/B8)', () => {
  test('grabando solo con datos reales (no mock) y dentro del vehículo', () => {
    const svc = new TelemetryService(mockLogger);
    svc.isRealData = true;
    svc.parseData({ speed: 5, implementLowered: true, workType: 'SOWER', telemetrySource: 'fs25' });
    assert.strictEqual(svc.getCurrentData().isRecording, true);

    svc.parseData({ telemetrySource: 'mock' });
    assert.strictEqual(svc.getCurrentData().isRecording, false);
  });

  test('con el apero bajado, TRANSPORT y UNKNOWN no son trabajo en campo', () => {
    const svc = new TelemetryService(mockLogger);
    svc.isRealData = true;
    svc._activeCampo = 1;
    svc.parseData({ speed: 5, implementLowered: true, telemetrySource: 'fs25' });
    ['TRANSPORT', 'UNKNOWN', ''].forEach((workType) => {
      svc.parseData({ workType });
      assert.strictEqual(svc.getCurrentData().isRecording, false, workType);
      svc._logSample({ ...validLogSample(), workType });
      assert.strictEqual(svc._sessionFile, null, workType);
    });
    ['HARVESTER', 'SOWER', 'CULTIVATOR', 'PLOW', 'MOWER', 'BALER', 'SPRAYER', 'FERTILIZER', 'FIELDWORK'].forEach((workType) => {
      svc.parseData({ workType });
      assert.strictEqual(svc.getCurrentData().isRecording, true, workType);
    });
  });

  test('usa el patinaje de MoreRealistic si llega y calcula el propio si no', () => {
    const svc = new TelemetryService(mockLogger);
    svc.parseData({ mrAvgDrivenWheelsSlip: 0.12 });
    assert.strictEqual(svc.getCurrentData().mrAvgDrivenWheelsSlip, 0.12);
    const svc2 = new TelemetryService(mockLogger);
    svc2.parseData({ wheelTraction: [{}, {}, { longSlip: 0.2 }, { longSlip: 0.4 }] });
    assert.ok(Math.abs(svc2.getCurrentData().mrAvgDrivenWheelsSlip - 0.3) < 1e-9);
  });

  test('slipPercent acota el patinaje a 0–100 y usa el valor absoluto', () => {
    assert.strictEqual(TelemetryService.slipPercent(0.123), 12.3);
    assert.strictEqual(TelemetryService.slipPercent(1.8), 100);   // rueda bloqueada con MR
    assert.strictEqual(TelemetryService.slipPercent(-0.25), 25);
    assert.strictEqual(TelemetryService.slipPercent(null), 0);
    assert.strictEqual(TelemetryService.slipPercent(undefined), 0);
    assert.strictEqual(TelemetryService.slipPercent(NaN), 0);
  });

  test('isRecording también es verdadero en transporte (vacío o cargado)', () => {
    const svc = new TelemetryService(mockLogger);
    svc.isRealData = true;
    svc.parseData({ speed: 25, implementLowered: false, workType: 'TRANSPORT', telemetrySource: 'fs25' });
    assert.strictEqual(svc.getCurrentData().isRecording, true);
    svc.parseData({ speed: 1 });
    assert.strictEqual(svc.getCurrentData().isRecording, false);
  });

  test('payload incluye sessionSamples', () => {
    const svc = new TelemetryService(mockLogger);
    svc._sessionSamples = 7;
    assert.strictEqual(svc.getCurrentData().sessionSamples, 7);
  });
});
