"""
test_telemetry_source.py — Tests para telemetry_source.py (pipe local, normalización y grabación)
Ejecutar: python Scripts/test_telemetry_source.py
"""
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import telemetry_source as ts

WIN = sys.platform == 'win32'


def wheels(rl=0.1, rr=0.2, kn=25.0):
    return [{'position': p, 'motorized': True, 'longSlip': s, 'tireLoadKN': kn, 'contact': True}
            for p, s in (('FL', 0.0), ('FR', 0.0), ('RL', rl), ('RR', rr))]


def raw(**kw):
    d = {'vehicleName': 'MF 8570', 'implementName': 'Cabezal', 'workType': 'HARVESTER', 'implementLowered': True,
         'rpm': 2000, 'speed': 4.0, 'motorLoad': 70.0, 'fuelUsage': 25.0, 'fuelLevel': 200.0, 'fuelPercentage': 40.0,
         'torqueNm': 600, 'accelerator': 55.55, 'gearName': 'D', 'pitch': 1.234, 'roll': -0.5,
         'wheelTraction': wheels(), 'totalMassT': 13.0, 'transmissionType': 'automatic', 'cropType': 'CANOLA'}
    d.update(kw)
    return d


class TestPipeName(unittest.TestCase):
    def test_variantes(self):
        for v in ('SHTelemetry', '\\\\.\\pipe\\SHTelemetry', '"SHTelemetry"', '\\\\\\\\.\\\\pipe\\\\SHTelemetry'):
            self.assertEqual(ts.resolve_pipe_name(v), '\\\\.\\pipe\\SHTelemetry', v)
        self.assertEqual(ts.resolve_pipe_name(''), '\\\\.\\pipe\\SHTelemetry')
        self.assertEqual(ts.resolve_pipe_name('Otra'), '\\\\.\\pipe\\Otra')


class TestNormalizer(unittest.TestCase):
    def test_alias_del_payload(self):
        n = ts.Normalizer()
        n.real_data = True
        p = n.feed(raw())
        self.assertEqual(p['engineSpeed'], 2000)
        self.assertEqual(p['fuelUsagePerHour'], 25.0)
        self.assertEqual(p['fuelLiters'], 200.0)
        self.assertEqual(p['fuelPercentage'], 40.0)
        self.assertEqual(p['currentGear'], 'D')
        self.assertEqual(p['telemetrySource'], 'fs25')
        self.assertTrue(p['isRealData'])
        self.assertAlmostEqual(p['mrAvgDrivenWheelsSlip'], 0.15)   # media de RL y RR

    def test_el_limite_de_velocidad_del_mod_pasa_al_payload(self):
        self.assertEqual(ts.Normalizer().feed(raw(speedLimit=12.0))['speedLimit'], 12.0)

    def test_un_null_del_mod_conserva_el_ultimo_valor_valido(self):
        # El mod envía null cuando un valor es NaN/inf; no debe pisar el dato anterior ni romper los alias
        n = ts.Normalizer()
        n.feed(raw(rpm=1800, motorTemperature=85.0))
        p = n.feed({'rpm': None, 'motorTemperature': None, 'fuelPercentage': None, 'gearName': None, 'speedLimit': None})
        self.assertEqual(p['engineSpeed'], 1800)
        self.assertEqual(p['motorTemperature'], 85.0)
        self.assertEqual(p['fuelPercentage'], 40.0)
        self.assertEqual(p['currentGear'], 'D')

    def test_null_sin_dato_previo_usa_el_valor_por_defecto(self):
        p = ts.Normalizer().feed({'motorTemperature': None, 'fuelPercentage': None, 'gearName': None})
        self.assertEqual(p['motorTemperature'], 20.0)
        self.assertEqual(p['fuelPercentage'], 100.0)
        self.assertEqual(p['currentGear'], 'N')

    def test_slip_de_mr_manda_si_llega(self):
        p = ts.Normalizer().feed(raw(mrAvgDrivenWheelsSlip=0.07))
        self.assertEqual(p['mrAvgDrivenWheelsSlip'], 0.07)

    def test_simulado_se_detecta_por_el_nombre(self):
        n = ts.Normalizer()
        n.real_data = True
        self.assertEqual(n.feed(raw(vehicleName='Fendt (Simulado)'))['telemetrySource'], 'mock')

    def test_las_muestras_parciales_se_fusionan(self):
        n = ts.Normalizer()
        n.feed(raw())
        p = n.feed({'rpm': 1500})
        self.assertEqual(p['engineSpeed'], 1500)
        self.assertEqual(p['vehicleName'], 'MF 8570')        # se conserva

    def test_bajarse_del_vehiculo_limpia_el_estado(self):
        n = ts.Normalizer()
        n.feed(raw())
        p = n.feed({'isInVehicle': False})
        self.assertFalse(p['isInVehicle'])
        self.assertEqual((p['engineSpeed'], p['speed'], p['fuelUsagePerHour']), (0, 0, 0))
        self.assertFalse(p['implementLowered'])
        self.assertEqual(p['vehicleName'], 'MF 8570')

    def test_dano_y_desgaste(self):
        p = ts.Normalizer().feed(raw(vehicleDamageAmount=0.25, vehicleWearAmount=1.7))
        self.assertEqual(p['tractorDamage'], 25.0)
        self.assertEqual(p['vehicleWearAmount'], 1.0)
        p = ts.Normalizer().feed(raw(vehicleDamageAmount=100))
        self.assertTrue(p['isVehicleBroken'])

    def test_masa_se_suaviza(self):
        n = ts.Normalizer()
        n.feed(raw(totalMassT=10.0))
        p = n.feed(raw(totalMassT=20.0))
        self.assertAlmostEqual(p['totalMassT'], 10.4)         # 10 + 0.04·(20−10)

    def test_ruedas_como_tabla_indexada_de_lua(self):
        wt = {str(i + 1): w for i, w in enumerate(wheels())}
        p = ts.Normalizer().feed(raw(wheelTraction=wt))
        self.assertEqual([w['position'] for w in p['wheelTraction']], ['FL', 'FR', 'RL', 'RR'])

    def test_sin_ruedas_hay_cuatro_por_defecto(self):
        p = ts.Normalizer().payload()
        self.assertEqual(len(p['wheelTraction']), 4)
        self.assertEqual(p['mrAvgDrivenWheelsSlip'], 0.0)

    def test_workType_vacio_es_transporte(self):
        self.assertEqual(ts.Normalizer().feed(raw(workType=''))['workType'], 'TRANSPORT')

    def test_desconexion(self):
        n = ts.Normalizer()
        n.real_data = True
        n.feed(raw())
        n.reset_connection()
        p = n.payload()
        self.assertFalse(p['isRealData'])
        self.assertEqual(p['telemetrySource'], '')


class TestRecorder(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.rec = ts.SessionRecorder(self.dir)
        n = ts.Normalizer()
        n.real_data = True
        self.p = n.feed(raw())

    def lines(self, rel):
        with open(os.path.join(self.dir, rel), encoding='utf-8') as f:
            return [json.loads(l) for l in f if l.strip()]

    def test_formato_igual_al_del_backend(self):
        self.rec.set_campo(13)
        self.assertTrue(self.rec.log(self.p, now=1793403229))
        folder = os.path.join(self.dir, 'campo_13')
        files = os.listdir(folder)
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].endswith('_MF_8570_HARVESTER.jsonl'))
        s = self.lines('campo_13/' + files[0])[0]
        self.assertEqual(list(s.keys()), [
            'ts', 'campo', 'tractorId', 'workType', 'cropType', 'implementName', 'rpm', 'torque', 'motorLoad',
            'accelerator', 'fuelUsage', 'speed', 'gear', 'wheelSlipRL', 'wheelSlipRR', 'pitch', 'roll', 'totalMassT',
            'frontAxleLoad', 'frontAxleRatio', 'transmissionType', 'cargoMassT', 'cargoPct', 'speedLimit'])
        self.assertEqual((s['ts'], s['campo'], s['tractorId']), (1793403229, 13, 'MF 8570'))
        self.assertEqual((s['wheelSlipRL'], s['wheelSlipRR']), (10.0, 20.0))
        self.assertEqual(s['accelerator'], 55.5)        # 55.55 se guarda con 1 decimal
        self.assertEqual((s['pitch'], s['roll']), (1.23, -0.5))
        self.assertEqual(s['totalMassT'], 10.19)        # 100 kN / 9.81
        self.assertEqual((s['frontAxleLoad'], s['frontAxleRatio']), (50.0, 0.5))
        self.assertEqual(s['gear'], 'D')

    def test_sin_campo_va_a_sin_campo_con_campo_null(self):
        self.assertTrue(self.rec.log(self.p, now=100))
        self.assertIsNone(self.lines('sin_campo/' + os.listdir(os.path.join(self.dir, 'sin_campo'))[0])[0]['campo'])

    def test_una_muestra_por_segundo(self):
        self.assertTrue(self.rec.log(self.p, now=100.0))
        self.assertFalse(self.rec.log(self.p, now=100.5))
        self.assertTrue(self.rec.log(self.p, now=101.0))
        self.assertEqual(self.rec.samples, 2)

    def test_condiciones(self):
        n = ts.Normalizer()
        n.real_data = True
        cases = {
            'transporte': raw(workType='TRANSPORT'),
            'parado': raw(speed=0.1),
            'desconocido': raw(workType='UNKNOWN'),
            'simulado': raw(vehicleName='X (Simulado)'),
        }
        for name, r in cases.items():
            self.assertFalse(ts.SessionRecorder.is_recording(n.feed(r)), name)
        n2 = ts.Normalizer()                      # sin juego conectado
        self.assertFalse(ts.SessionRecorder.is_recording(n2.feed(raw())))
        self.assertFalse(ts.SessionRecorder.is_recording(dict(self.p, isInVehicle=False)))

    def test_transporte_vacio_y_cargado_se_graba_aparte_del_campo(self):
        self.rec.set_campo(13)
        n = ts.Normalizer()
        n.real_data = True
        # camino al campo con el apero subido: es transporte, no trabajo
        p = n.feed(raw(implementLowered=False, speed=22.0, cargoMassT=18.5, cargoPct=82.34, speedLimit=40.0))
        self.assertEqual(ts.SessionRecorder.record_kind(p), 'transport')
        self.assertTrue(ts.SessionRecorder.is_recording(p))
        self.assertTrue(self.rec.log(p, now=100))
        files = os.listdir(os.path.join(self.dir, 'sin_campo'))
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].endswith('_MF_8570_TRANSPORT.jsonl'))
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'campo_13')))      # el campo elegido no se usa
        s = self.lines('sin_campo/' + files[0])[0]
        self.assertEqual((s['workType'], s['campo'], s['speed']), ('TRANSPORT', None, 22.0))
        self.assertEqual((s['cargoMassT'], s['cargoPct'], s['speedLimit']), (18.5, 82.3, 40.0))

    def test_tipos_de_muestra(self):
        k = ts.SessionRecorder.record_kind
        self.assertEqual(k(raw()), 'work')
        self.assertIsNone(k(raw(speed=0.1)))                                        # parado con el apero bajado
        self.assertIsNone(k(raw(implementLowered=False, speed=2.0)))                # maniobra
        self.assertEqual(k(raw(implementLowered=False, speed=3.0)), 'transport')
        self.assertEqual(k(raw(workType='UNKNOWN', implementLowered=False, speed=30.0)), 'transport')
        self.assertEqual(k(raw(workType='TRANSPORT', implementLowered=False, speed=-12.0)), 'transport')
        self.assertIsNone(k(raw(workType='UNKNOWN', implementLowered=True)))        # "bajado" sin ser un apero de trabajo
        self.assertIsNone(k(raw(isInVehicle=False)))

    def test_cambiar_de_campo_abre_archivo_nuevo(self):
        self.rec.set_campo(3)
        self.rec.log(self.p, now=100)
        self.rec.set_campo(4)
        self.rec.log(self.p, now=102)
        self.assertEqual(sorted(os.listdir(self.dir)), ['campo_3', 'campo_4'])
        self.assertEqual(self.rec.samples, 1)

    def test_el_historial_lee_lo_grabado(self):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import efficiency_core as ec
        ec._file_cache.clear()
        self.rec.set_campo(13)
        for i in range(5):
            self.rec.log(self.p, now=100 + i)
        g = ec.load_history(self.dir)
        self.assertEqual((len(g), g[0]['samples'], g[0]['campo'], g[0]['vehicle']), (1, 5, 13, 'MF 8570'))

    def test_error_de_escritura_no_lanza(self):
        blocker = os.path.join(self.dir, 'bloqueo')
        open(blocker, 'w').close()
        rec = ts.SessionRecorder(blocker)           # un archivo donde debería haber carpeta
        self.assertFalse(rec.log(self.p, now=100))
        self.assertIn('No se pudo grabar', rec.error)


@unittest.skipUnless(WIN, 'La Named Pipe solo existe en Windows')
class TestPipeServer(unittest.TestCase):
    def setUp(self):
        self.name = '\\\\.\\pipe\\SHTelemetryTest%d_%d' % (os.getpid(), int(time.time() * 1000) % 100000)
        self.msgs, self.conn = [], []
        self.srv = ts.PipeServer(self.name, self.msgs.append, self.conn.append)

    def wait(self, cond, timeout=3.0):
        end = time.time() + timeout
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.02)
        return False

    def test_recibe_lineas_como_lo_hace_el_mod(self):
        self.assertTrue(self.srv.open())
        self.srv.start()
        # El mod Lua hace exactamente esto: io.open(pipe, "w"), write(json .. "\n"), flush()
        with open(self.name, 'w', encoding='utf-8') as f:
            f.write(json.dumps({'rpm': 1800, 'speed': 5.5}) + '\n')
            f.write('{"rpm": 19')                                       # línea partida en dos escrituras
            f.flush()
            f.write('00}\nbasura sin json\n' + json.dumps({'rpm': 2000, 'vehicleName': 'ñandú'}) + '\n')
            f.flush()
            self.assertTrue(self.wait(lambda: len(self.msgs) == 3), self.msgs)
        self.assertEqual([m['rpm'] for m in self.msgs], [1800, 1900, 2000])
        self.assertEqual(self.msgs[2]['vehicleName'], 'ñandú')
        self.assertTrue(self.wait(lambda: self.conn == [True, False]), self.conn)

    def test_reconecta_tras_cerrar_el_juego(self):
        self.assertTrue(self.srv.open())
        self.srv.start()
        for rpm in (1000, 2000):
            with open(self.name, 'w') as f:
                f.write(json.dumps({'rpm': rpm}) + '\n')
                f.flush()
                self.assertTrue(self.wait(lambda: any(m['rpm'] == rpm for m in self.msgs)))
            self.assertTrue(self.wait(lambda: self.conn.count(False) >= (1 if rpm == 1000 else 2)), self.conn)
        self.assertEqual(self.conn, [True, False, True, False])

    def test_segunda_instancia_falla_con_mensaje_claro(self):
        self.assertTrue(self.srv.open())
        other = ts.PipeServer(self.name, lambda m: None)
        self.assertFalse(other.open())
        self.assertIn('ya está en uso', other.error)

    def test_local_source_de_punta_a_punta(self):
        d = tempfile.mkdtemp()
        src = ts.LocalSource(self.name, d)
        self.assertTrue(src.open())
        src.start()
        src.recorder.set_campo(7)
        with open(self.name, 'w') as f:
            f.write(json.dumps(raw()) + '\n')
            f.flush()
            self.assertTrue(self.wait(lambda: src.payload is not None and src.payload.get('vehicleName') == 'MF 8570'))
            p = src.payload
            self.assertTrue(p['isRealData'])
            self.assertTrue(p['isRecording'])
            self.assertEqual(p['sessionSamples'], 1)
            self.assertEqual(p['engineSpeed'], 2000)
        self.assertTrue(self.wait(lambda: src.payload.get('isRealData') is False))
        self.assertIn('desconectado', src.error)
        self.assertTrue(os.path.isdir(os.path.join(d, 'campo_7')))


if __name__ == '__main__':
    unittest.main(verbosity=1)
