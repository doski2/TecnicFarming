"""
mock_telemetry.py — Simulador del mod SHTelemetry para probar la GUI sin FS25.

Se conecta a la Named Pipe como cliente (igual que el mod) y escribe una línea JSON cada 100 ms. Las muestras llevan
telemetrySource='mock' y '(Simulado)' en el nombre: la GUI las muestra pero NO las graba en Data/sessions.

Uso:   python Scripts/mock_telemetry.py [--escenario trabajo|siembra|cosecha|transporte|ciclo] [--pipe NOMBRE]
       (start_with_mock.bat abre la GUI y este simulador)
'ciclo' (por defecto) va pasando por siembra → trabajo → cosecha → transporte cada 2 minutos.
"""
import argparse
import json
import math
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import telemetry_source as ts   # noqa: E402

STEP_S = 0.1
SCENARIOS = ('siembra', 'trabajo', 'cosecha', 'transporte')


def wheels(slip):
    return [{'position': p, 'motorized': True, 'torquePercent': 60, 'slip': 0, 'speedMs': 2.5, 'contact': True,
             'tireLoadKN': kn, 'longSlip': s, 'longSlipSigned': s, 'latSlip': 0.01, 'groundType': 'FIELD'}
            for p, kn, s in (('FL', 30.0, slip * 0.8), ('FR', 30.0, slip * 0.8), ('RL', 45.0, slip), ('RR', 45.0, slip))]


class Sim:
    """Estado que evoluciona con el tiempo (depósitos que bajan, tolva que se llena…)."""

    def __init__(self):
        self.t = 0.0
        self.fuel = 300.0
        self.seed = 2800.0
        self.fert = 1400.0
        self.tank = 0.0

    def sample(self, scenario):
        self.t += STEP_S
        wave = math.sin(self.t / 7.0)
        d = {'telemetrySource': 'mock', 'pluginVersion': 'mock', 'isInVehicle': True, 'isMoreRealistic': True,
             'isMotorStarted': True, 'hasFuel': True, 'fuelCapacity': 400.0, 'transmissionType': 'cvt',
             'mrPowerBandMinRpm': 1500, 'mrPowerBandMaxRpm': 1900, 'mrPeakPowerRpm': 1900, 'mrMinEcoRpm': 1100,
             'maxRpm': 2100, 'minRpm': 800, 'motorTemperature': 84.0 + wave, 'pitch': 1.5 * wave, 'roll': 0.4,
             'vehicleDamageAmount': 0.03, 'vehicleWearAmount': 0.12, 'fuelPricePerLiter': 1.62,
             'fieldId': 7, 'farmlandId': 7, 'fieldAreaHa': 12.4, 'gearName': 'D', 'isThreshing': None,
             'seedCapacityL': 0, 'tankCapacityL': 0, 'cargoMassT': 0, 'cargoPct': 0, 'workWidth': 0}
        if scenario == 'siembra':
            speed = 11.0 + 0.8 * wave
            d.update(vehicleName='Fendt 724 Vario (Simulado)', implementName='Amazone Cirrus 6003 (Simulado)',
                     workType='SOWER', implementLowered=True, implementWorking=True, workWidth=6.0, speedLimit=15.0,
                     motorLoad=68 + 6 * wave, fuelUsage=24 + 3 * wave, rpm=1650 + 60 * wave, accelerator=62 + 4 * wave)
            ha = speed * 6.0 / 10.0 * STEP_S / 3600.0
            self.seed = max(0.0, self.seed - (185.0 + 25.0 * wave) * ha)      # dosis variable (zonas de PF)
            self.fert = max(0.0, self.fert - 120.0 * ha)
            if self.seed <= 0:
                self.seed = 2800.0                                            # llenado
            d.update(seedLiters=self.seed, seedCapacityL=3000.0, seedPct=self.seed / 30.0, seedRateLHa=187.5,
                     seedFruitType='WHEAT', seedPricePerLiter=0.9, fertLiters=self.fert, fertCapacityL=1500.0,
                     fertPct=self.fert / 15.0, fertPricePerLiter=1.4, cargoMassT=self.seed * 0.00075,
                     cargoPct=self.seed / 30.0)
        elif scenario == 'trabajo':
            speed = 12.0 + wave
            d.update(vehicleName='Fendt 724 Vario (Simulado)', implementName='Horsch Terrano 6 FX (Simulado)',
                     workType='CULTIVATOR', implementLowered=True, implementWorking=True, workWidth=6.0, speedLimit=15.0,
                     motorLoad=82 + 10 * wave, fuelUsage=32 + 5 * wave, rpm=1750 + 80 * wave, accelerator=75 + 5 * wave)
        elif scenario == 'cosecha':
            speed = 5.5 + 0.5 * wave
            self.tank = self.tank + (14.0 + 4 * wave) / 3600.0 * STEP_S       # t/h de grano
            if self.tank > 9.0:
                self.tank = 0.0                                               # descarga
            d.update(vehicleName='MF 8570 (Simulado)', implementName='MF 8570 Cabezal (Simulado)', workType='HARVESTER',
                     implementLowered=True, implementWorking=True, isThreshing=True, workWidth=6.1, speedLimit=7.0,
                     cropType='WHEAT', motorLoad=78 + 8 * wave, fuelUsage=38 + 4 * wave, rpm=2000, accelerator=80,
                     tankMassT=self.tank, tankLiters=self.tank / 0.00078, tankCapacityL=9500.0,
                     tankPct=self.tank / 0.00078 / 95.0)
        else:
            speed = 38.0 + 4 * wave
            d.update(vehicleName='Fendt 724 Vario (Simulado)', implementName='Krampe Bandit 750 (Simulado)',
                     workType='TRANSPORT', implementLowered=False, implementWorking=False, speedLimit=40.0, fieldId=0,
                     fieldAreaHa=0, motorLoad=55 + 15 * wave, fuelUsage=21 + 4 * wave, rpm=1500 + 100 * wave,
                     accelerator=70 + 10 * wave, cargoMassT=14.5, cargoPct=85.0)
        self.fuel = max(5.0, self.fuel - d['fuelUsage'] * STEP_S / 3600.0)
        slip = 0.06 + 0.03 * (wave + 1) if scenario != 'transporte' else 0.02
        d.update(speed=speed, fuelLevel=self.fuel, fuelPercentage=self.fuel / 4.0, mrAvgDrivenWheelsSlip=slip,
                 wheelTraction=wheels(slip), totalMassT=14.0 + d['cargoMassT'], torqueNm=900 * d['motorLoad'] / 100,
                 maxTorqueNm=1100, powerKW=170 * d['motorLoad'] / 100, speedKmh=speed)
        d['motorLoad'] += random.uniform(-1.5, 1.5)
        return {k: v for k, v in d.items() if v is not None}


def main():
    ap = argparse.ArgumentParser(description='Simulador de la telemetría del mod (sin FS25)')
    ap.add_argument('--escenario', choices=SCENARIOS + ('ciclo',), default='ciclo')
    ap.add_argument('--pipe', default='', help='nombre de la Named Pipe (por defecto SHTelemetry)')
    ap.add_argument('--ciclo-s', type=float, default=120.0, help='segundos por escenario en modo ciclo')
    args = ap.parse_args()
    pipe = ts.resolve_pipe_name(args.pipe)
    sim = Sim()
    start = time.monotonic()
    print('Simulador: escenario %s -> %s (Ctrl+C para salir)' % (args.escenario, pipe))
    while True:
        try:
            with open(pipe, 'w', encoding='utf-8') as f:
                print('Conectado a la GUI')
                last = None
                while True:
                    scen = args.escenario
                    if scen == 'ciclo':
                        scen = SCENARIOS[int((time.monotonic() - start) // args.ciclo_s) % len(SCENARIOS)]
                    if scen != last:
                        print('  escenario: %s' % scen)
                        last = scen
                    f.write(json.dumps(sim.sample(scen), separators=(',', ':')) + '\n')
                    f.flush()
                    time.sleep(STEP_S)
        except OSError:
            # La GUI no está abierta (o se cerró): se reintenta, como hace el mod
            time.sleep(2.0)
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
