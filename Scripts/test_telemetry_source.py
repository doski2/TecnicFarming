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
    def test_payload_con_los_nombres_del_mod(self):
        n = ts.Normalizer()
        n.real_data = True
        p = n.feed(raw())
        self.assertEqual(p['rpm'], 2000)
        self.assertEqual(p['fuelUsage'], 25.0)
        self.assertEqual(p['fuelLevel'], 200.0)
        self.assertEqual(p['fuelPercentage'], 40.0)
        self.assertEqual(p['gearName'], 'D')
        self.assertEqual(p['telemetrySource'], 'fs25')
        self.assertTrue(p['isRealData'])
        for alias in ('engineSpeed', 'fuelUsagePerHour', 'fuelLiters', 'currentGear', 'motorTorque', 'powerHP'):
            self.assertNotIn(alias, p)                                # D7: sin alias
        self.assertNotIn('mrAvgDrivenWheelsSlip', p)                  # D5: no se inventa; slip_percent usa las ruedas

    def test_el_limite_de_velocidad_del_mod_pasa_al_payload(self):
        self.assertEqual(ts.Normalizer().feed(raw(speedLimit=12.0))['speedLimit'], 12.0)

    def test_un_null_del_mod_conserva_el_ultimo_valor_valido(self):
        # El mod envía null cuando un valor es NaN/inf; no debe pisar el dato anterior ni romper los alias
        n = ts.Normalizer()
        n.feed(raw(rpm=1800, motorTemperature=85.0))
        p = n.feed({'rpm': None, 'motorTemperature': None, 'fuelPercentage': None, 'gearName': None, 'speedLimit': None})
        self.assertEqual(p['rpm'], 1800)
        self.assertEqual(p['motorTemperature'], 85.0)
        self.assertEqual(p['fuelPercentage'], 40.0)
        self.assertEqual(p['gearName'], 'D')

    def test_null_sin_dato_previo_no_inventa_valores(self):
        # Antes se rellenaba con 20 °C y 100 %; ahora falta y la GUI lo muestra como «sin dato»
        p = ts.Normalizer().feed({'motorTemperature': None, 'fuelPercentage': None, 'gearName': None})
        for k in ('motorTemperature', 'fuelPercentage', 'gearName'):
            self.assertNotIn(k, p)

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
        self.assertEqual(p['rpm'], 1500)
        self.assertEqual(p['vehicleName'], 'MF 8570')        # se conserva

    def test_bajarse_del_vehiculo_limpia_el_estado(self):
        n = ts.Normalizer()
        n.feed(raw())
        p = n.feed({'isInVehicle': False})
        self.assertFalse(p['isInVehicle'])
        self.assertEqual((p['rpm'], p['speed'], p['fuelUsage']), (0, 0, 0))
        self.assertFalse(p['implementLowered'])
        self.assertEqual(p['vehicleName'], 'MF 8570')

    def test_dano_y_desgaste(self):
        p = ts.Normalizer().feed(raw(vehicleDamageAmount=0.25, vehicleWearAmount=1.7))
        self.assertEqual(p['tractorDamage'], 25.0)
        self.assertEqual(p['vehicleWearAmount'], 1.0)
        p = ts.Normalizer().feed(raw(vehicleDamageAmount=1))          # N24: 1 = roto, no 1 %
        self.assertEqual(p['tractorDamage'], 100.0)
        self.assertTrue(p['isVehicleBroken'])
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

    def test_formato_de_la_muestra(self):
        self.rec.set_campo(13)
        self.assertTrue(self.rec.log(self.p, now=1793403229))
        folder = os.path.join(self.dir, 'campo_13')
        files = os.listdir(folder)
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].endswith('_MF_8570_HARVESTER.jsonl'))
        s = self.lines('campo_13/' + files[0])[0]
        self.assertEqual(list(s.keys()), [
            'ts', 'campo', 'tractorId', 'workType', 'cropType', 'implementName', 'rpm', 'torque', 'motorLoad',
            'accelerator', 'fuelUsage', 'speed', 'gear', 'wheelSlipRL', 'wheelSlipRR', 'slip', 'pitch', 'roll', 'totalMassT',
            'frontAxleLoad', 'frontAxleRatio', 'transmissionType', 'cargoMassT', 'cargoPct', 'speedLimit'])
        self.assertEqual((s['ts'], s['campo'], s['tractorId']), (1793403229, 13, 'MF 8570'))
        self.assertEqual((s['wheelSlipRL'], s['wheelSlipRR']), (10.0, 20.0))
        self.assertEqual(s['slip'], 15.0)               # slip_percent: media de traseras sin el dato de MR
        self.assertEqual(s['accelerator'], 55.5)        # 55.55 se guarda con 1 decimal
        self.assertEqual((s['pitch'], s['roll']), (1.23, -0.5))
        self.assertEqual(s['totalMassT'], 10.19)        # 100 kN / 9.81
        self.assertEqual((s['frontAxleLoad'], s['frontAxleRatio']), (50.0, 0.5))
        self.assertEqual(s['gear'], 'D')

    def test_patinaje_acotado_a_0_100(self):
        n = ts.Normalizer()
        n.real_data = True
        p = n.feed(raw(wheelTraction=wheels(rl=1.8, rr=-0.25)))
        s = ts.SessionRecorder.build_sample(p, 0, 100)
        self.assertEqual((s['wheelSlipRL'], s['wheelSlipRR']), (100.0, 25.0))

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

    def test_histeresis_del_trabajo_n17(self):
        k = ts.SessionRecorder.record_kind
        self.assertIsNone(k(raw(speed=0.4)))                                        # no empieza por debajo de 0,5
        self.assertEqual(k(raw(speed=0.5)), 'work')
        for v in (0.4, -0.3, 0.2, -0.2, 0.3):                                       # ya grabando: aguanta el vaivén
            self.assertEqual(k(raw(speed=v), 'work'), 'work', v)
        self.assertIsNone(k(raw(speed=0.1), 'work'))
        self.assertIsNone(k(raw(speed=0.3), 'transport'))                           # solo se hereda del trabajo

    def test_sin_parpadeo_con_la_maquina_casi_parada_n17(self):
        n = ts.Normalizer()
        n.real_data = True
        kinds = []
        for v in (0.6, 0.4, -0.3, 0.3, -0.4, 0.25, -0.2, 0.1, 0.3):
            self.rec.log(n.feed(raw(speed=v)), now=len(kinds) * 2.0)
            kinds.append(self.rec.kind)
        self.assertEqual(kinds, ['work'] * 7 + [None, None])
        self.rec.kind = None                                                        # reconexión: vuelve al umbral de inicio
        self.assertIsNone(ts.SessionRecorder.record_kind(raw(speed=0.3), self.rec.kind))

    def test_muestra_guarda_mr_power_ratio_solo_si_recorta(self):
        self.assertEqual(ts.SessionRecorder.build_sample(raw(mrPowerRatio=0.8), 0, 1000.0, 'transport')['mrPowerRatio'], 0.8)
        for v in (1, None):
            self.assertNotIn('mrPowerRatio', ts.SessionRecorder.build_sample(raw(mrPowerRatio=v), 0, 1000.0, 'transport'))

    def test_muestra_de_cosechadora_guarda_deposito_y_ancho(self):
        s = ts.SessionRecorder.build_sample(raw(tankCapacityL=4700.0, tankMassT=1.6789, workWidth=6.04), 15, 1000.0)
        self.assertEqual((s['tankMassT'], s['workWidth']), (1.679, 6.0))
        s = ts.SessionRecorder.build_sample(raw(), 15, 1000.0)                      # sin deposito propio: no se añaden
        self.assertNotIn('tankMassT', s)
        self.assertNotIn('workWidth', s)

    def test_muestra_de_sembradora_guarda_semilla_abono_y_cultivo(self):
        sow = dict(workType='SOWER', implementName='Cirrus', cropType='', seedFruitType='WHEAT', seedCapacityL=3000.0,
                   seedLiters=1234.56, seedRateLHa=187.54, workWidth=6.04)
        s = ts.SessionRecorder.build_sample(raw(**sow), 7, 1000.0)
        self.assertEqual((s['seedLiters'], s['seedRateLHa'], s['workWidth'], s['cropType']), (1234.6, 187.5, 6.0, 'WHEAT'))
        self.assertNotIn('fertLiters', s)                                           # sin abonadora
        s = ts.SessionRecorder.build_sample(raw(fertCapacityL=1000.0, fertLiters=500.04, **sow), 7, 1000.0)
        self.assertEqual(s['fertLiters'], 500.0)

    def test_log_de_validacion_incluye_la_sembradora(self):
        p = raw(seedCapacityL=3000.0, seedLiters=1500.0, seedPct=50.0, seedFruitType='WHEAT', fertCapacityL=1000.0)
        txt = ts.ValidationLog._sowing_text(p)
        self.assertIn('semilla=WHEAT 1500L/3000L (50%)', txt)
        self.assertIn('abono=', txt)
        self.assertEqual(ts.ValidationLog._sowing_text(raw()), '')

    def test_histeresis_del_transporte(self):
        k = ts.SessionRecorder.record_kind
        t = dict(implementLowered=False)
        self.assertIsNone(k(raw(speed=2.9, **t)))                                   # no empieza por debajo de 3,0
        self.assertEqual(k(raw(speed=3.0, **t)), 'transport')
        for v in (2.8, 3.1, 2.2, 2.0):                                              # ya grabando: aguanta el vaivén
            self.assertEqual(k(raw(speed=v, **t), 'transport'), 'transport', v)
        self.assertIsNone(k(raw(speed=1.9, **t), 'transport'))

    def test_cosechadora_sin_trillar_no_es_trabajo(self):
        k = ts.SessionRecorder.record_kind
        self.assertEqual(k(raw(isThreshing=True)), 'work')
        self.assertEqual(k(raw()), 'work')                                          # Lua antiguo: sin el campo, como antes
        self.assertIsNone(k(raw(isThreshing=False)))                                # cabezal bajado, sin trillar
        self.assertIsNone(k(raw(isThreshing=False), 'work'))
        self.assertEqual(k(raw(isThreshing=False, implementLowered=False, speed=12.0)), 'transport')

    def test_isthreshing_no_pasa_a_otro_vehiculo(self):
        n = ts.Normalizer()
        n.real_data = True
        self.assertIs(n.feed(raw(vehicleName='MF 8570', isThreshing=False))['isThreshing'], False)
        self.assertNotIn('isThreshing', n.feed(raw(vehicleName='John Deere 8R')))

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
            self.assertEqual(p['rpm'], 2000)
        self.assertTrue(self.wait(lambda: src.payload.get('isRealData') is False))
        self.assertIn('desconectado', src.error)
        self.assertTrue(os.path.isdir(os.path.join(d, 'campo_7')))


class TestValidationLog(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.t = 1793460000.0
        self.vl = ts.ValidationLog(self.dir, 'SHTelemetry', clock=lambda: self.t)
        self.n = ts.Normalizer()
        self.n.real_data = True

    def feed(self, **kw):
        o = raw(**kw)
        p = self.n.feed(o)
        self.vl.message(o, p, ts.SessionRecorder.record_kind(p), False)
        return o

    def text(self):
        self.vl._f.flush()
        with open(self.vl.path, encoding='utf-8') as f:
            return f.read()

    @staticmethod
    def signed(rl=0.1, rr=0.2):
        w = wheels(rl, rr)
        for x in w:
            x['longSlipSigned'] = x['longSlip']
            x['speedMs'] = 1.1
        return w

    def test_crea_el_archivo_con_cabecera(self):
        self.assertTrue(os.path.basename(self.vl.path).startswith('validacion_'))
        self.assertIn('INICIO', self.text())
        self.assertIn('Qué mirar', self.text())

    def test_frenada_registra_signo_negativo(self):
        w = self.signed()
        w[2]['longSlipSigned'], w[2]['longSlip'] = -0.4, 0.4
        w[3]['longSlipSigned'], w[3]['longSlip'] = -0.3, 0.3
        self.feed(wheelTraction=w)
        t = self.text()
        self.assertIn('FRENADA', t)
        self.assertEqual([l for l in t.splitlines() if not l.startswith('#') and 'INCOHER' in l], [])
        self.assertEqual(self.vl.neg_count, 2)

    def test_incoherencia_si_falta_el_signo_o_no_coincide(self):
        self.feed(wheelTraction=wheels())                         # mod antiguo: sin longSlipSigned
        self.assertTrue([l for l in self.text().splitlines() if not l.startswith('#') and 'INCOHER' in l])
        self.assertGreaterEqual(self.vl.no_signed, 1)
        w = self.signed()
        w[2]['longSlip'] = 0.9                                    # |signed| = 0.1
        self.feed(wheelTraction=w)
        self.assertGreaterEqual(self.vl.mismatch, 1)

    def test_null_se_registra_una_vez_por_campo(self):
        self.feed(rpm=None)
        self.feed(rpm=None)
        self.assertEqual(self.vl.nulls, {'rpm': 2})
        self.assertEqual(self.text().count('rpm llegó como null'), 1)

    def test_anomalia_speedms_cero_en_marcha(self):
        w = self.signed()
        for x in w:
            x['speedMs'] = 0
        self.feed(speed=12.0, wheelTraction=w)
        self.assertTrue([l for l in self.text().splitlines() if not l.startswith('#') and 'ANOMALIA' in l])

    def test_cambio_de_grabacion_y_muestra_cada_2s(self):
        self.feed(implementLowered=False, speed=0.0)
        self.t += 2.5
        self.feed(implementLowered=True, speed=4.0, fieldId=15)
        t = self.text()
        self.assertIn('CAMBIO', t)
        self.assertIn('grabando: None → work', t)
        self.assertGreaterEqual(t.count('MUESTRA'), 2)

    def test_resumen_lista_campos_nunca_vistos_y_cierra(self):
        self.feed(speedLimit=12.0, wheelTraction=self.signed())
        self.vl.close()
        with open(self.vl.path, encoding='utf-8') as f:
            t = f.read()
        self.assertIn('RESUMEN', t)
        self.assertIn('NUNCA vistos', t)
        self.assertIn('FIN', t)
        self.vl.message(raw(), self.n.payload(), None, False)      # tras cerrar no escribe ni falla

    def test_conserva_solo_los_ultimos_archivos(self):
        for i in range(ts.ValidationLog.KEEP_FILES + 5):
            open(os.path.join(self.dir, 'validacion_2020-01-%02d_00-00-00.log' % (i + 1)), 'w').close()
        ts.ValidationLog(self.dir, clock=lambda: self.t).close()
        n = len([f for f in os.listdir(self.dir) if f.startswith('validacion_')])
        self.assertLessEqual(n, ts.ValidationLog.KEEP_FILES + 1)

    def test_local_source_sin_log_dir_no_crea_log(self):
        self.assertIsNone(ts.LocalSource('x', tempfile.mkdtemp()).vlog)


if __name__ == '__main__':
    unittest.main(verbosity=1)
