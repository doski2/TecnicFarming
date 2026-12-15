"""
test_efficiency_core.py — Tests para efficiency_core.py
Ejecutar: python Scripts/test_efficiency_core.py
"""
import codecs
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import efficiency_core as ec


def payload(**kw):
    d = {'speed': 8.0, 'motorLoad': 75.0, 'rpm': 1800, 'fuelUsage': 20.0,
         'workType': 'SOWER', 'implementLowered': True, 'implementName': 'Sembradora',
         'mrAvgDrivenWheelsSlip': 0.08, 'motorTemperature': 80, 'pitch': 0, 'roll': 0,
         'fuelPercentage': 70, 'vehicleWearAmount': 0.1, 'tractorDamage': 0}
    d.update(kw)
    return d


class TestSpeedProfile(unittest.TestCase):
    def test_por_tipo_de_trabajo(self):
        p = ec.resolve_speed_profile('SOWER', '')
        self.assertEqual(p['source'], 'tipo de trabajo')
        self.assertEqual(p['idealHi'], 14.0)

    def test_herramienta_gana_al_tipo(self):
        p = ec.resolve_speed_profile('CULTIVATOR', 'Espadador 5m')
        self.assertEqual(p['source'], 'herramienta')
        self.assertEqual(p['max'], 9.0)   # la guía dice 5–8 km/h

    def test_subsuelador_no_se_confunde_con_arado(self):
        p = ec.resolve_speed_profile('PLOW', 'Subsoiler X')
        self.assertEqual(p['idealLo'], 12.0)

    def test_tipo_desconocido_usa_generico(self):
        self.assertEqual(ec.resolve_speed_profile('XYZ', '')['source'], 'genérico')

    def test_limite_manual_baja_la_zona_ideal(self):
        p = ec.resolve_speed_profile('SOWER', '', max_override=10)
        self.assertEqual(p['max'], 10.0)
        self.assertLessEqual(p['idealHi'], 8.5)
        self.assertLess(p['idealLo'], p['idealHi'])
        self.assertEqual(p['source'], 'límite manual')


class TestScores(unittest.TestCase):
    def setUp(self):
        self.prof = ec.resolve_speed_profile('SOWER', '')

    def test_carga(self):
        self.assertEqual(ec.score_load(75), 100.0)
        self.assertEqual(ec.score_load(20), 0.0)
        self.assertEqual(ec.score_load(110), 0.0)
        self.assertGreater(ec.score_load(50), ec.score_load(40))
        self.assertGreater(ec.score_load(90), ec.score_load(100))
        self.assertIsNone(ec.score_load(None))

    def test_velocidad(self):
        self.assertEqual(ec.score_speed(10, self.prof), 100.0)
        self.assertIsNone(ec.score_speed(0.1, self.prof))
        self.assertAlmostEqual(ec.score_speed(self.prof['max'], self.prof), 40.0)
        self.assertEqual(ec.score_speed(self.prof['max'] * 1.3, self.prof), 0.0)
        self.assertLess(ec.score_speed(3, self.prof), 50.0)
        # continuo en los límites de la zona ideal
        self.assertAlmostEqual(ec.score_speed(self.prof['idealLo'] - 0.001, self.prof), 100.0, places=1)

    def test_patinaje(self):
        self.assertEqual(ec.score_slip(5), 100.0)
        self.assertEqual(ec.score_slip(30), 0.0)
        self.assertAlmostEqual(ec.score_slip(21), 50.0)

    def test_rpm(self):
        self.assertIsNone(ec.score_rpm(1800, 0, 0))
        self.assertEqual(ec.score_rpm(1800, 1500, 2000), 100.0)
        self.assertLess(ec.score_rpm(1200, 1500, 2000), 100.0)
        self.assertEqual(ec.score_rpm(3000, 1500, 2000), 0.0)

    def test_combustible(self):
        self.assertEqual(ec.score_fuel(10, 10), 100.0)
        self.assertEqual(ec.score_fuel(20, 10), 50.0)
        self.assertEqual(ec.score_fuel(5, 10), 100.0)
        self.assertIsNone(ec.score_fuel(None, 10))

    def test_total_ignora_partes_sin_datos(self):
        total, _ = ec.efficiency_score({'load': 100.0, 'speed': None, 'slip': 100.0, 'rpm': None, 'fuel': None})
        self.assertEqual(total, 100)
        total, _ = ec.efficiency_score({'load': 100.0, 'slip': 0.0})
        self.assertEqual(total, 60)   # 0.30·100 / (0.30+0.20)
        self.assertIsNone(ec.efficiency_score({})[0])

    def test_grade(self):
        self.assertEqual(ec.grade(90), 'Excelente')
        self.assertEqual(ec.grade(49), 'Mala')
        self.assertEqual(ec.grade(None), 'Sin datos')


class TestFuelAndArea(unittest.TestCase):
    def test_area(self):
        self.assertAlmostEqual(ec.area_rate(10, 6), 6.0)       # 10 km/h × 6 m = 6 ha/h
        self.assertEqual(ec.area_rate(10, 0), 0.0)
        self.assertEqual(ec.area_rate(0, 6), 0.0)

    def test_litros_por_ha(self):
        self.assertAlmostEqual(ec.fuel_per_ha(30, 6), 5.0)
        self.assertIsNone(ec.fuel_per_ha(30, 0))

    def test_slip_percent(self):
        self.assertEqual(ec.slip_percent({'mrAvgDrivenWheelsSlip': 0.12}), 12.0)
        wt = [{}, {}, {'longSlip': 0.10}, {'longSlip': 0.20}]
        self.assertAlmostEqual(ec.slip_percent({'wheelTraction': wt}), 15.0)
        self.assertEqual(ec.slip_percent({}), 0.0)

    def test_slip_percent_ignora_el_ruido_con_el_vehiculo_parado(self):       # N18
        self.assertEqual(ec.slip_percent({'mrAvgDrivenWheelsSlip': 0.25, 'speed': 0.0}), 0.0)
        self.assertEqual(ec.slip_percent({'mrAvgDrivenWheelsSlip': 0.25, 'speed': -0.9}), 0.0)
        self.assertEqual(ec.slip_percent({'mrAvgDrivenWheelsSlip': 0.25, 'speed': 1.0}), 25.0)
        self.assertEqual(ec.slip_percent({'mrAvgDrivenWheelsSlip': 0.25, 'speed': -2.0}), 25.0)

    def test_is_working(self):
        self.assertTrue(ec.is_working(payload()))
        self.assertFalse(ec.is_working(payload(implementLowered=False)))
        self.assertFalse(ec.is_working(payload(speed=0.1)))
        self.assertFalse(ec.is_working(payload(workType='TRANSPORT')))
        self.assertFalse(ec.is_working(payload(isInVehicle=False)))
        self.assertFalse(ec.is_working(payload(workType='HARVESTER', isThreshing=False)))   # cabezal bajado sin trillar
        self.assertTrue(ec.is_working(payload(workType='HARVESTER', isThreshing=True)))


class TestRecommendSpeed(unittest.TestCase):
    def setUp(self):
        self.prof = ec.resolve_speed_profile('SOWER', '')

    def rec(self, **kw):
        a = dict(speed=8.0, load=75.0, slip_pct=5.0, slope_deg=0.0, prof=self.prof)
        a.update(kw)
        return ec.recommend_speed(**a)

    def test_carga_optima_mantiene(self):
        self.assertAlmostEqual(self.rec()['speed'], 8.0, places=1)

    def test_carga_baja_sube(self):
        r = self.rec(load=50.0)
        self.assertGreater(r['speed'], 8.0)
        self.assertGreater(r['delta'], 0)

    def test_nunca_pasa_del_techo_de_la_herramienta(self):
        r = self.rec(speed=13.0, load=30.0)
        self.assertEqual(r['speed'], self.prof['idealHi'])
        self.assertEqual(r['limited_by'], 'herramienta')

    def test_sobrecarga_baja(self):
        r = self.rec(speed=10.0, load=110.0)
        self.assertAlmostEqual(r['speed'], 6.8, places=1)      # 10 × 75/110
        # con una velocidad histórica alta, el tope por carga alta es lo que manda
        r = self.rec(speed=10.0, load=110.0, hist_speed=12.0)
        self.assertEqual(r['limited_by'], 'carga')
        self.assertAlmostEqual(r['speed'], 7.7, places=1)      # 10 × 85/110

    def test_patinaje_baja(self):
        r = self.rec(load=60.0, slip_pct=22.0)
        self.assertLessEqual(r['speed'], 7.2)
        self.assertEqual(r['limited_by'], 'patinaje')

    def test_pendiente_limita(self):
        r = self.rec(speed=12.0, load=40.0, slope_deg=12.0)
        self.assertLessEqual(r['speed'], self.prof['idealHi'] * 0.75 + 0.05)
        self.assertEqual(r['limited_by'], 'pendiente')

    def test_historial_es_la_base(self):
        r = self.rec(hist_speed=11.0)
        self.assertEqual(r['speed'], 11.0)
        self.assertEqual(r['origin'], 'historial')

    def test_parado_usa_referencia(self):
        r = self.rec(speed=0.0, load=0.0)
        self.assertEqual(r['origin'], 'referencia')
        self.assertIsNone(r['delta'])


class TestBestBin(unittest.TestCase):
    BINS = [
        {'v': 6, 'n': 100, 'avgSpeed': 6.5, 'avgLoad': 55, 'avgFuelLh': 20, 'avgSlip': 4, 'avgRpm': 1800},
        {'v': 9, 'n': 100, 'avgSpeed': 9.5, 'avgLoad': 78, 'avgFuelLh': 24, 'avgSlip': 8, 'avgRpm': 1850},
        {'v': 12, 'n': 100, 'avgSpeed': 12.5, 'avgLoad': 95, 'avgFuelLh': 28, 'avgSlip': 9, 'avgRpm': 1900},
        {'v': 14, 'n': 100, 'avgSpeed': 14.5, 'avgLoad': 80, 'avgFuelLh': 25, 'avgSlip': 22, 'avgRpm': 1900},
        {'v': 3, 'n': 5, 'avgSpeed': 3.5, 'avgLoad': 40, 'avgFuelLh': 5, 'avgSlip': 1, 'avgRpm': 1500},
    ]

    def test_elige_menor_consumo_por_distancia_dentro_de_limites(self):
        b = ec.best_bin(self.BINS)
        self.assertEqual(b['v'], 9)    # 12 sobrecargado, 14 patina, 3 con pocas muestras

    def test_respeta_velocidad_maxima(self):
        b = ec.best_bin(self.BINS, max_speed=8.0)
        self.assertEqual(b['v'], 6)

    def test_sin_candidatos(self):
        self.assertIsNone(ec.best_bin([]))
        self.assertIsNone(ec.best_bin(self.BINS[2:4]))


class TestProtection(unittest.TestCase):
    def setUp(self):
        self.prof = ec.resolve_speed_profile('SOWER', '')

    def status(self, d):
        return {c['id']: c['status'] for c in ec.protection_checks(d, self.prof)}

    def test_todo_ok(self):
        s = self.status(payload())
        self.assertTrue(all(v in ('ok', 'na') for v in s.values()), s)

    def test_sobrecarga(self):
        self.assertEqual(self.status(payload(motorLoad=104))['load'], 'crit')
        self.assertEqual(self.status(payload(motorLoad=95))['load'], 'warn')

    def test_velocidad_sobre_el_limite_del_apero(self):
        self.assertEqual(self.status(payload(speed=19))['speed'], 'crit')
        self.assertEqual(self.status(payload(speed=16))['speed'], 'warn')

    def test_motor_ahogado(self):
        s = self.status(payload(motorLoad=80, rpm=900, mrMinEcoRpm=1200))
        self.assertEqual(s['rpm'], 'warn')

    def test_temperatura_pendiente_y_deposito(self):
        s = self.status(payload(motorTemperature=108, pitch=20, fuelPercentage=5))
        self.assertEqual((s['temp'], s['slope'], s['fuel']), ('crit', 'crit', 'crit'))

    def test_vehiculo_sin_diesel_no_avisa_de_combustible(self):
        # L2: el mod manda hasFuel=false y fuelPercentage=0; no es un depósito vacío
        s = self.status(payload(fuelPercentage=0, hasFuel=False))
        self.assertNotIn('fuel', s)
        self.assertEqual(self.status(payload(fuelPercentage=0, hasFuel=True))['fuel'], 'crit')

    def test_desgaste(self):
        self.assertEqual(self.status(payload(vehicleWearAmount=0.9))['wear'], 'crit')

    def test_sin_trabajo_velocidad_na(self):
        self.assertEqual(self.status(payload(speed=0))['speed'], 'na')


class TestAdvice(unittest.TestCase):
    def advise(self, **kw):
        d = payload(**kw)
        prof = ec.resolve_speed_profile(d['workType'], '')
        checks = ec.protection_checks(d, prof)
        rec = ec.recommend_speed(abs(d['speed']), d['motorLoad'], ec.slip_percent(d), ec.slope_degrees(d), prof)
        return ec.build_advice(d, prof, rec, checks)

    def test_graves_primero(self):
        a = self.advise(motorLoad=108, mrAvgDrivenWheelsSlip=0.18, fuelPercentage=5)
        self.assertEqual(a[0]['severity'], 'crit')
        self.assertIn('sobrecargado', a[0]['text'])

    def test_carga_baja_sugiere_subir(self):
        a = self.advise(motorLoad=40, speed=6.0)
        self.assertEqual(a[0]['severity'], 'info')
        self.assertIn('subir', a[0]['text'])

    def test_todo_bien(self):
        a = self.advise()
        self.assertEqual([x['severity'] for x in a], ['ok'])

    def test_sin_trabajo_no_da_consejos_de_velocidad(self):
        a = self.advise(speed=0.0, motorLoad=0)
        self.assertEqual(a[0]['severity'], 'ok')

    def textos(self, **kw):
        return ' | '.join(x['text'] for x in self.advise(**kw))

    def test_marchas_solo_con_cambio_manual(self):
        # Sobrecarga, ahogado y pasado de vueltas: con cambio manual se habla de marchas; sin él, no.
        for tx in ('manual', 'automatic', 'cvt', 'hydrostatic'):
            sobre = self.textos(transmissionType=tx, motorLoad=108)
            ahogado = self.textos(transmissionType=tx, motorLoad=70, rpm=1100, mrMinEcoRpm=1300)
            vueltas = self.textos(transmissionType=tx, motorLoad=70, rpm=2190, maxRpm=2200)
            for t in (sobre, ahogado, vueltas):
                (self.assertIn if tx == 'manual' else self.assertNotIn)('marcha', t.replace('caja suba de marcha', ''), (tx, t))
        self.assertIn('menos del 90 %', self.textos(transmissionType='automatic', motorLoad=70, rpm=2190, maxRpm=2200))
        self.assertIn('levanta un poco el pedal', self.textos(transmissionType='hydrostatic', motorLoad=70, rpm=2190, maxRpm=2200))

    def test_bajada_sin_marchas(self):
        self.assertIn('marcha corta', self.textos(transmissionType='manual', pitch=-6, totalMassT=12))
        self.assertIn('Suelta el pedal', self.textos(transmissionType='hydrostatic', pitch=-6, totalMassT=12))

    def test_sobran_vueltas_con_poca_carga(self):
        kw = dict(motorLoad=40, rpm=2100, mrPowerBandMaxRpm=1900)
        self.assertIn('sube de marcha', self.textos(transmissionType='manual', **kw))
        self.assertIn('caja suba de marcha', self.textos(transmissionType='automatic', **kw))
        self.assertNotIn('sobran vueltas', self.textos(transmissionType='cvt', **kw))


class TestAnalyzeLive(unittest.TestCase):
    HIST = {'bins': [
        {'v': 8, 'n': 100, 'avgSpeed': 8.5, 'avgLoad': 70, 'avgFuelLh': 20.0, 'avgSlip': 5, 'avgRpm': 1800},
        {'v': 11, 'n': 100, 'avgSpeed': 11.5, 'avgLoad': 82, 'avgFuelLh': 24.0, 'avgSlip': 6, 'avgRpm': 1850},
    ]}

    def test_trabajo_normal(self):
        r = ec.analyze_live(payload(speed=10.0, fuelUsage=30.0), width_m=6.0, price=1.5)
        self.assertTrue(r['working'])
        self.assertAlmostEqual(r['ha_per_h'], 6.0)
        self.assertAlmostEqual(r['l_per_ha'], 5.0)
        self.assertAlmostEqual(r['cost_per_ha'], 7.5)
        self.assertGreaterEqual(r['score'], 90)
        self.assertEqual(r['grade'], 'Excelente')

    def test_sin_ancho_no_hay_litros_por_ha(self):
        r = ec.analyze_live(payload())
        self.assertIsNone(r['l_per_ha'])
        self.assertIsNone(r['cost_per_ha'])
        self.assertIsNotNone(r['score'])

    def test_sin_trabajo_no_puntua(self):
        r = ec.analyze_live(payload(implementLowered=False, speed=1.0))      # maniobra: ni trabajo ni transporte
        self.assertFalse(r['working'])
        self.assertIsNone(r['score'])
        self.assertEqual(r['grade'], 'Sin datos')

    def test_historial_marca_la_velocidad_recomendada(self):
        r = ec.analyze_live(payload(speed=8.0, motorLoad=60.0), width_m=6.0, hist=self.HIST)
        self.assertEqual(r['rec']['origin'], 'historial')
        self.assertEqual(r['rec']['speed'], 11.5)        # menor L/km: 24/11.5 < 20/8.5
        self.assertAlmostEqual(r['best_l_per_ha'], 24.0 / (11.5 * 6 / 10))

    def test_historial_se_acota_por_el_limite_del_apero(self):
        r = ec.analyze_live(payload(speed=8.0, motorLoad=60.0), hist=self.HIST, max_speed=10.0)
        self.assertEqual(r['best_bin']['v'], 8)

    def test_autonomia(self):
        r = ec.analyze_live(payload(fuelUsage=20.0, fuelLevel=100.0))
        self.assertAlmostEqual(r['autonomy_h'], 5.0)
        self.assertIsNone(ec.analyze_live(payload(fuelUsage=0.0, fuelLevel=100.0))['autonomy_h'])

    def test_carga_vacia_no_rompe(self):
        r = ec.analyze_live({})
        self.assertFalse(r['working'])
        self.assertTrue(r['advice'])


class TestSlopeAndWeight(unittest.TestCase):
    def test_potencia_de_la_pendiente(self):
        # 14 t subiendo 5° a 10 km/h: 14000·9,81·sen5°·(10/3,6) = 33,25 kW
        self.assertAlmostEqual(ec.slope_power_kw(14.0, 5.0, 10.0), 33.25, places=1)
        self.assertLess(ec.slope_power_kw(14.0, -5.0, 10.0), 0)          # bajando la aporta la gravedad
        self.assertEqual(ec.slope_power_kw(14.0, 0.0, 10.0), 0.0)
        self.assertEqual(ec.slope_power_kw(0.0, 5.0, 10.0), 0.0)         # sin masa conocida no se inventa nada
        self.assertGreater(ec.slope_power_kw(20.0, 5.0, 10.0), ec.slope_power_kw(10.0, 5.0, 10.0))

    def test_parte_de_la_potencia(self):
        self.assertAlmostEqual(ec.slope_share(33.25, 100.0), 0.3325)
        self.assertEqual(ec.slope_share(500.0, 100.0), 1.0)
        self.assertIsNone(ec.slope_share(5.0, 0.0))
        self.assertIsNone(ec.slope_share(5.0, 4.0))                      # potencia demasiado baja para fiarse

    def test_en_bajada_nunca_se_recomienda_acelerar(self):
        prof = ec.resolve_speed_profile('SOWER', '')
        llano = ec.recommend_speed(8.0, 40.0, 3.0, 0.0, prof)
        self.assertGreater(llano['speed'], 8.0)
        bajada = ec.recommend_speed(8.0, 40.0, 3.0, 5.0, prof, pitch_deg=-5.0)
        self.assertEqual((bajada['speed'], bajada['limited_by']), (8.0, 'bajada'))
        subida = ec.recommend_speed(8.0, 40.0, 3.0, 5.0, prof, pitch_deg=5.0)
        self.assertGreater(subida['speed'], 8.0)

    def test_pendiente_se_muestra_con_peso_y_potencia(self):
        d = payload(pitch=5.0, roll=-2.0, totalMassT=14.0, speed=10.0)
        row = {c['id']: c for c in ec.protection_checks(d, ec.resolve_speed_profile('SOWER', ''))}['slope']
        self.assertIn('↗5.0°', row['value'])
        self.assertIn('↔2.0°', row['value'])
        self.assertIn('14.0 t', row['limit'])
        self.assertIn('+33 kW', row['limit'])
        d = payload(pitch=-4.0, totalMassT=14.0, speed=10.0)
        row = {c['id']: c for c in ec.protection_checks(d, ec.resolve_speed_profile('SOWER', ''))}['slope']
        self.assertIn('↘4.0°', row['value'])
        self.assertIn('-', row['limit'].split('·')[-1])

    def test_analyze_live_separa_la_carga_de_la_pendiente(self):
        d = payload(pitch=5.0, totalMassT=14.0, speed=10.0, powerKW=100.0, motorLoad=80.0)
        r = ec.analyze_live(d)
        self.assertAlmostEqual(r['slope_kw'], 33.25, places=1)
        self.assertAlmostEqual(r['slope_share'], 0.3325, places=3)
        self.assertAlmostEqual(r['load_flat'], 80.0 * (1 - 0.3325), places=1)
        self.assertTrue(any('Subida de 5°' in a['text'] for a in r['advice']))

    def test_consejo_de_bajada_pesada(self):
        r = ec.analyze_live(payload(pitch=-9.0, totalMassT=16.0, speed=6.0))
        txt = [a for a in r['advice'] if 'Bajada' in a['text']]
        self.assertEqual(len(txt), 1)
        self.assertEqual(txt[0]['severity'], 'warn')
        self.assertIn('16.0 t', txt[0]['text'])

    def test_en_bajada_la_carga_baja_no_penaliza(self):
        llano = ec.analyze_live(payload(motorLoad=18.0, speed=6.0))
        bajada = ec.analyze_live(payload(motorLoad=18.0, speed=6.0, pitch=-6.0))
        self.assertEqual(llano['parts']['load'], 0.0)
        self.assertIsNone(bajada['parts']['load'])
        self.assertGreater(bajada['score'], llano['score'])

    def test_sin_trabajo_no_hay_pendiente_calculada(self):
        r = ec.analyze_live(payload(pitch=5.0, totalMassT=14.0, implementLowered=False, speed=1.0, powerKW=100.0))
        self.assertEqual(r['slope_kw'], 0.0)
        self.assertIsNone(r['load_flat'])


class TestPedal(unittest.TestCase):
    BINS = [
        {'v': 2, 'n': 100, 'avgSpeed': 2.5, 'avgLoad': 40, 'avgFuelLh': 20, 'avgSlip': 2, 'avgRpm': 2000, 'avgAccel': 20.0},
        {'v': 4, 'n': 100, 'avgSpeed': 4.5, 'avgLoad': 60, 'avgFuelLh': 25, 'avgSlip': 3, 'avgRpm': 2000, 'avgAccel': 30.0},
        {'v': 6, 'n': 100, 'avgSpeed': 6.5, 'avgLoad': 75, 'avgFuelLh': 30, 'avgSlip': 4, 'avgRpm': 2000, 'avgAccel': 40.0},
        {'v': 8, 'n': 2, 'avgSpeed': 8.5, 'avgLoad': 80, 'avgFuelLh': 31, 'avgSlip': 4, 'avgRpm': 2000, 'avgAccel': 99.0},
    ]

    def test_interpola_entre_intervalos(self):
        self.assertAlmostEqual(ec.pedal_for_speed(self.BINS, 3.5), 25.0)
        self.assertAlmostEqual(ec.pedal_for_speed(self.BINS, 4.5), 30.0)
        self.assertAlmostEqual(ec.pedal_for_speed(self.BINS, 5.5), 35.0)

    def test_ignora_intervalos_con_pocas_muestras(self):
        self.assertIsNone(ec.pedal_for_speed(self.BINS, 8.5))            # el bin de 8 km/h tiene solo 2 muestras

    def test_no_extrapola_fuera_de_lo_grabado(self):
        self.assertIsNone(ec.pedal_for_speed(self.BINS, 12.0))
        self.assertIsNone(ec.pedal_for_speed(self.BINS, 0.5))

    def test_sin_datos(self):
        self.assertIsNone(ec.pedal_for_speed([], 5.0))
        self.assertIsNone(ec.pedal_for_speed(self.BINS[:1], 2.5))        # con un solo punto no hay curva
        self.assertIsNone(ec.pedal_for_speed([{'n': 50, 'avgSpeed': 3, 'avgAccel': None}] * 3, 3.0))

    def test_analyze_live_da_pedal_actual_y_recomendado(self):
        hist = {'bins': self.BINS}
        r = ec.analyze_live(payload(speed=3.5, motorLoad=60.0, accelerator=22.0, workType='HARVESTER'), hist=hist)
        self.assertEqual(r['pedal'], 22.0)
        f = lambda v: ec.pedal_for_speed(self.BINS, v)
        # cambio de pedal que la curva asocia al cambio de velocidad, sumado al pedal real
        self.assertAlmostEqual(r['rec_pedal'], 22.0 + f(r['rec']['speed']) - f(3.5), places=1)
        self.assertGreater(r['rec_pedal'], 22.0)
        self.assertTrue(any(a['text'].startswith('Pedal:') for a in r['advice']), r['advice'])

    def test_si_no_hay_que_cambiar_de_velocidad_no_se_toca_el_pedal(self):
        # Bajando: la gravedad ya empuja (pedal 12 % a 4,5 km/h cuando el historial dice 30 %); no se debe mandar pisar
        hist = {'bins': self.BINS}
        r = ec.analyze_live(payload(speed=4.5, motorLoad=18.0, accelerator=12.0, workType='HARVESTER', pitch=-6.0), hist=hist)
        self.assertEqual(r['rec']['speed'], 4.5)
        self.assertEqual(r['rec_pedal'], 12.0)
        self.assertFalse(any(a['text'].startswith('Pedal:') for a in r['advice']))

    def test_el_pedal_recomendado_se_queda_en_0_100(self):
        hist = {'bins': self.BINS}
        r = ec.analyze_live(payload(speed=3.5, motorLoad=40.0, accelerator=95.0, workType='HARVESTER'), hist=hist)
        self.assertLessEqual(r['rec_pedal'], 100.0)

    def test_sin_historial_no_inventa_el_pedal(self):
        r = ec.analyze_live(payload(accelerator=40.0))
        self.assertEqual(r['pedal'], 40.0)
        self.assertIsNone(r['rec_pedal'])
        self.assertFalse(any(a['text'].startswith('Pedal:') for a in r['advice']))

    def test_el_pedal_se_limita_a_0_100(self):
        self.assertEqual(ec.analyze_live(payload(accelerator=250.0))['pedal'], 100.0)

    def test_el_historial_guarda_el_pedal_medio_por_intervalo(self):
        import tempfile as _t
        d = _t.mkdtemp()
        os.makedirs(os.path.join(d, 'campo_1'))
        with open(os.path.join(d, 'campo_1', '2026-10-31_x.jsonl'), 'w') as f:
            for acc in (20, 30):
                for _ in range(10):
                    s = _sample(4.5, 60, 30, campo=1)
                    s['accelerator'] = acc
                    f.write(json.dumps(s) + '\n')
        ec._file_cache.clear()
        g = ec.load_history(d)[0]
        self.assertEqual(g['bins'][0]['avgAccel'], 25.0)
        # y se conserva al fusionar campos
        m = ec.merge_final_groups([g, dict(g, campo=2)])
        self.assertEqual(m['bins'][0]['avgAccel'], 25.0)


class TestMoreRealisticRules(unittest.TestCase):
    """Reglas copiadas de MoreRealistic (MR_Motorized.lua, MR_Plow.lua, MR_Cultivator.lua, MR_VehicleMotor.lua)."""

    def test_consumo_por_regimen(self):
        # régimen de máxima potencia 2000 rpm → ventana económica 1500-2000 rpm
        self.assertEqual(ec.rpm_fuel_factor(1800, 2000), 1.0)
        self.assertEqual(ec.rpm_fuel_factor(1500, 2000), 1.0)
        self.assertEqual(ec.rpm_fuel_factor(2000, 2000), 1.0)
        self.assertAlmostEqual(ec.rpm_fuel_factor(900, 2000), 1.10, places=2)     # 600 rpm por debajo de 1500: +10 %
        self.assertAlmostEqual(ec.rpm_fuel_factor(2300, 2000), 1.15, places=2)    # 300 rpm por encima: +15 %
        self.assertEqual(ec.rpm_fuel_factor(1800, 0), 1.0)                        # sin dato no se penaliza

    def test_puntuacion_rpm_usa_el_consumo_si_hay_regimen_pico(self):
        self.assertEqual(ec.score_rpm(1800, 1700, 2300, peak_rpm=2000), 100.0)
        self.assertAlmostEqual(ec.score_rpm(2300, 1700, 2300, peak_rpm=2000), 100 / 1.15, places=1)
        # aunque esté dentro de la banda de potencia, pasarse del pico cuesta combustible
        self.assertLess(ec.score_rpm(2250, 1700, 2300, peak_rpm=2000), 90)
        # sin régimen pico se mantiene el criterio de la banda
        self.assertEqual(ec.score_rpm(2250, 1700, 2300), 100.0)

    def test_fila_de_regimen_dice_cuanto_combustible_cuesta(self):
        prof = ec.resolve_speed_profile('SOWER', '')
        rows = {c['id']: c for c in ec.protection_checks(payload(rpm=2300, mrPeakPowerRpm=2000, maxRpm=2600), prof)}
        self.assertEqual(rows['rpm']['status'], 'ok')
        self.assertIn('+15 % combustible', rows['rpm']['limit'])

    def test_desgaste_del_apero(self):
        self.assertAlmostEqual(ec.tool_wear_index(12, 12), 1.0)
        self.assertAlmostEqual(ec.tool_wear_index(6, 12), 0.5 ** 1.5)             # a mitad de límite, 35 %
        self.assertLess(ec.tool_wear_index(8, 12), ec.tool_wear_index(10, 12))
        self.assertEqual(ec.tool_wear_index(5, 0), 0.0)

    def test_limite_de_velocidad_del_juego(self):
        self.assertEqual(ec.game_speed_limit({'speedLimit': 12.0}), 12.0)
        self.assertIsNone(ec.game_speed_limit({'speedLimit': 0}))                 # el mod manda 0 si no hay límite
        self.assertIsNone(ec.game_speed_limit({'speedLimit': 45.0}))              # velocidad del vehículo, no de una herramienta
        self.assertIsNone(ec.game_speed_limit({}))

    def test_el_limite_del_juego_manda_en_el_perfil(self):
        r = ec.analyze_live(payload(workType='SOWER', speed=10.0, speedLimit=12.0))
        self.assertEqual(r['profile']['max'], 12.0)
        self.assertEqual(r['profile']['source'], ec.GAME_LIMIT_SOURCE)
        self.assertLessEqual(r['profile']['idealHi'], 10.2)                       # 85 % del límite

    def test_el_limite_manual_mas_bajo_gana(self):
        r = ec.analyze_live(payload(workType='SOWER', speedLimit=12.0), max_speed=9.0)
        self.assertEqual((r['profile']['max'], r['profile']['source']), (9.0, 'límite manual'))
        r = ec.analyze_live(payload(workType='SOWER', speedLimit=12.0), max_speed=15.0)
        self.assertEqual(r['profile']['max'], 12.0)

    def test_sin_limite_del_juego_se_usa_la_referencia(self):
        r = ec.analyze_live(payload(workType='SOWER', speedLimit=0))
        self.assertEqual(r['profile']['source'], 'tipo de trabajo')

    def test_cosechadora_segun_mr(self):
        p = ec.resolve_speed_profile('HARVESTER', 'MR Massey Ferguson MF 8570 Cabezal')
        self.assertEqual(p['max'], 12.0)         # maxFieldThreshingSpeed del mf8570.xml

    def test_desgaste_solo_en_arado_y_cultivador_con_limite_real(self):
        def row(work, **kw):
            d = payload(workType=work, speed=6.0, **kw)
            prof = ec.analyze_live(d)['profile']
            return {c['id']: c for c in ec.protection_checks(d, prof)}['speed']['limit']
        self.assertIn('desgaste 35 %', row('PLOW', speedLimit=12.0))
        self.assertIn('desgaste 35 %', row('CULTIVATOR', speedLimit=12.0))
        self.assertNotIn('desgaste', row('SOWER', speedLimit=12.0))
        self.assertNotIn('desgaste', row('PLOW'))                                 # con límite estimado no se afirma nada

    def test_cvt_deja_pasar_el_limite_por_el_patinaje(self):
        # MR_WheelsUtil.lua (CVT): velocidad objetivo = límite × (1 + patinaje). Con patinaje 10 %, 13 km/h sobre 12 no es un exceso.
        def estado(**kw):
            d = payload(workType='SOWER', speedLimit=12.0, mrAvgDrivenWheelsSlip=0.10, **kw)
            prof = ec.analyze_live(d)['profile']
            row = {c['id']: c for c in ec.protection_checks(d, prof)}['speed']['status']
            crit = any(a['severity'] == 'crit' and 'Pasas del límite' in a['text'] for a in ec.analyze_live(d)['advice'])
            return row, crit
        self.assertEqual(estado(speed=13.0, transmissionType='cvt'), ('warn', False))      # 13 < 12 × 1,10
        self.assertEqual(estado(speed=13.5, transmissionType='cvt'), ('crit', True))        # 13,5 > 13,2
        self.assertEqual(estado(speed=13.0, transmissionType='manual'), ('crit', True))     # con marchas no hay tolerancia
        self.assertEqual(estado(speed=13.0), ('crit', True))

    def test_la_tolerancia_cvt_solo_aplica_al_limite_real_del_juego(self):
        d = payload(workType='SOWER', transmissionType='cvt', mrAvgDrivenWheelsSlip=0.10)
        prof_ref = ec.resolve_speed_profile('SOWER', '')                                    # límite estimado
        self.assertEqual(ec.speed_cap(d, prof_ref), prof_ref['max'])
        prof_juego = ec.resolve_speed_profile('SOWER', '', 12.0, ec.GAME_LIMIT_SOURCE)
        self.assertAlmostEqual(ec.speed_cap(d, prof_juego), 13.2)

    def test_la_curva_del_pedal_debe_ser_creciente(self):
        # Con marchas el pedal manda el régimen, no la velocidad: la curva no sirve y no se recomienda nada
        caos = [{'v': i, 'n': 50, 'avgSpeed': 2.5 + 2 * i, 'avgLoad': 50, 'avgFuelLh': 20, 'avgSlip': 2, 'avgRpm': 1900,
                 'avgAccel': a} for i, a in enumerate((60.0, 30.0, 75.0, 40.0))]
        self.assertIsNone(ec.pedal_for_speed(caos, 4.5))
        creciente = [dict(b, avgAccel=a) for b, a in zip(caos, (20.0, 30.0, 41.0, 52.0))]
        self.assertIsNotNone(ec.pedal_for_speed(creciente, 4.5))

    def test_con_dos_puntos_no_hay_curva(self):
        dos = [{'v': 1, 'n': 50, 'avgSpeed': 2.5, 'avgAccel': 20.0}, {'v': 2, 'n': 50, 'avgSpeed': 4.5, 'avgAccel': 30.0}]
        self.assertIsNone(ec.pedal_for_speed(dos, 3.5))


class TestAutoContext(unittest.TestCase):
    def test_ancho_manual_gana_al_del_juego(self):
        self.assertEqual(ec.effective_width({'workWidth': 9.04}, {}), (9.0, 'juego'))
        self.assertEqual(ec.effective_width({'workWidth': 9.04}, {'width': 12.0}), (12.0, 'manual'))
        self.assertEqual(ec.effective_width({}, {}), (0.0, None))
        self.assertEqual(ec.effective_width({'workWidth': 0}, None), (0.0, None))

    def test_precio_en_orden_de_prioridad(self):
        save = {'diesel_price': 1.5}
        self.assertEqual(ec.effective_price({'fuelPricePerLiter': 1.8}, {'price_manual': 2.0}, save), (2.0, 'manual'))
        self.assertEqual(ec.effective_price({'fuelPricePerLiter': 1.8}, {}, save), (1.8, 'juego'))
        self.assertEqual(ec.effective_price({}, {}, save), (1.5, 'partida'))
        self.assertEqual(ec.effective_price({}, {}, None), (ec.DEFAULT_DIESEL_PRICE, 'base del juego'))

    def test_el_ancho_auto_alimenta_los_calculos(self):
        w, _ = ec.effective_width({'workWidth': 6.0}, {})
        r = ec.analyze_live(payload(speed=10.0, fuelUsage=30.0), width_m=w, price=1.5)
        self.assertAlmostEqual(r['ha_per_h'], 6.0)
        self.assertAlmostEqual(r['cost_per_ha'], 7.5)

    def _save(self, root, name, mtime, difficulty='NORMAL', fuel=2, diesel=(1500, 1500)):
        d = os.path.join(root, name)
        os.makedirs(d)
        with open(os.path.join(d, 'careerSavegame.xml'), 'w', encoding='utf-8') as f:
            f.write('<?xml version="1.0" encoding="utf-8"?><careerSavegame><settings><savegameName>Mi partida</savegameName>'
                    '<mapTitle>Alma, Missouri</mapTitle><economicDifficulty>%s</economicDifficulty><fuelUsage>%d</fuelUsage>'
                    '</settings></careerSavegame>' % (difficulty, fuel))
        periods = ''.join('<period period="P%d">%d</period>' % (i, v) for i, v in enumerate(diesel))
        with open(os.path.join(d, 'economy.xml'), 'wb') as f:
            f.write(codecs.BOM_UTF8 + ('<?xml version="1.0" encoding="utf-8"?><economy><fillTypes>'
                    '<fillType fillType="WHEAT"><history><period period="P0">337</period></history></fillType>'
                    '<fillType fillType="DIESEL"><history>%s</history></fillType></fillTypes></economy>' % periods).encode())
        os.utime(os.path.join(d, 'careerSavegame.xml'), (mtime, mtime))
        return d

    def test_lee_la_ultima_partida_guardada(self):
        root = tempfile.mkdtemp()
        self._save(root, 'savegame1', 2000, difficulty='NORMAL', fuel=2)
        self._save(root, 'savegame2', 1000, difficulty='HARD', fuel=3, diesel=(3000, 3000))
        os.makedirs(os.path.join(root, 'savegameBackup'))                    # no es una partida
        info = ec.read_savegame_info(root)
        self.assertEqual((info['name'], info['map'], info['difficulty'], info['fuel_usage']), ('Mi partida', 'Alma, Missouri', 'NORMAL', 2))
        self.assertEqual(info['diesel_price'], 1.5)                           # 1500 por 1000 L (con BOM en el XML)
        self.assertTrue(info['dir'].endswith('savegame1'))

    def test_precio_medio_si_cambia_por_epoca(self):
        root = tempfile.mkdtemp()
        self._save(root, 'savegame1', 1000, diesel=(1400, 1600))
        self.assertEqual(ec.read_savegame_info(root)['diesel_price'], 1.5)

    def test_sin_partidas_o_xml_roto(self):
        self.assertIsNone(ec.read_savegame_info(os.path.join(tempfile.mkdtemp(), 'nada')))
        self.assertIsNone(ec.read_savegame_info(tempfile.mkdtemp()))
        root = tempfile.mkdtemp()
        d = os.path.join(root, 'savegame1')
        os.makedirs(d)
        with open(os.path.join(d, 'careerSavegame.xml'), 'w') as f:
            f.write('<careerSavegame><settings>')                              # truncado
        info = ec.read_savegame_info(root)
        self.assertIsNone(info['diesel_price'])                                # no lanza, devuelve lo que pudo

    def test_seguimiento_del_campo(self):
        t = ec.FieldTracker(hold_s=15)
        self.assertIsNone(t.update(0, 0.0))
        self.assertEqual(t.update(13, 1.0), 13)
        self.assertEqual(t.update(0, 5.0), 13)          # sale un momento del campo: se mantiene
        self.assertEqual(t.update(0, 15.5), 13)
        self.assertIsNone(t.update(0, 17.0))            # pasados 15 s sin campo: ya no hay
        self.assertEqual(t.update(14, 18.0), 14)
        self.assertEqual(t.update(13, 19.0), 13)        # cambia de campo al instante


def tbin(v, speed, load, fuel, accel=40.0, n=60):
    return {'v': v, 'n': n, 'avgSpeed': speed, 'avgLoad': load, 'avgFuelLh': fuel, 'avgSlip': 3, 'avgRpm': 1900, 'avgAccel': accel}


class TestTransport(unittest.TestCase):
    def tpayload(self, **kw):
        d = dict(workType='TRANSPORT', implementName='Remolque', implementLowered=False, speed=30.0, motorLoad=55.0,
                 fuelUsage=15.0, accelerator=45.0, cargoMassT=0.0, cargoPct=0.0, mrAvgDrivenWheelsSlip=0.03)
        d.update(kw)
        return payload(**d)

    def test_estado_de_carga(self):
        self.assertEqual(ec.cargo_state(0, 0), 'empty')
        self.assertEqual(ec.cargo_state(9.9, 0.5), 'empty')
        self.assertEqual(ec.cargo_state(10, 0), 'loaded')
        self.assertEqual(ec.cargo_state(0, 1.0), 'loaded')
        self.assertEqual(ec.cargo_state(None, None), 'empty')

    def test_modos(self):
        self.assertEqual(ec.work_mode(payload()), 'work')
        self.assertEqual(ec.work_mode(self.tpayload()), 'transport')
        self.assertEqual(ec.work_mode(self.tpayload(speed=2.9)), 'idle')
        self.assertEqual(ec.work_mode(self.tpayload(speed=-12.0)), 'transport')            # marcha atrás
        self.assertEqual(ec.work_mode(self.tpayload(isInVehicle=False)), 'idle')
        # camino al campo con el apero de trabajo subido: transporte
        self.assertEqual(ec.work_mode(payload(workType='CULTIVATOR', implementLowered=False, speed=18.0)), 'transport')

    def test_consumo_por_distancia(self):
        r = ec.analyze_live(self.tpayload(), price=1.5)
        self.assertEqual(r['mode'], 'transport')
        self.assertFalse(r['working'])
        self.assertTrue(r['moving'])
        self.assertAlmostEqual(r['l_per_100km'], 50.0)                     # 15 L/h a 30 km/h
        self.assertAlmostEqual(r['cost_per_100km'], 75.0)
        self.assertIsNone(r['l_per_ha'])
        self.assertIsNotNone(r['score'])
        self.assertEqual(r['cargo'], 'empty')

    def test_autonomia_en_km(self):
        r = ec.analyze_live(self.tpayload(fuelLevel=100.0))
        self.assertAlmostEqual(r['autonomy_km'], 200.0)                    # 100 L a 50 L/100 km

    def test_el_apero_subido_no_impone_su_velocidad_de_trabajo(self):
        arado = ec.analyze_live(payload(workType='PLOW', implementName='Arado', implementLowered=False, speed=25.0))
        self.assertEqual(arado['profile']['max'], ec.SPEED_PROFILES['TRANSPORT']['max'])   # no los 14 km/h del arado
        self.assertEqual(arado['mode'], 'transport')

    def test_limite_del_remolque_en_carretera(self):
        r = ec.analyze_live(self.tpayload(speedLimit=40.0))
        self.assertEqual((r['profile']['max'], r['profile']['source']), (40.0, ec.GAME_LIMIT_SOURCE))
        self.assertEqual(r['profile']['idealHi'], 38.0)                    # 95 % del límite
        # en campo, un límite de 45 sería la velocidad del vehículo y se ignora
        w = ec.analyze_live(payload(workType='SOWER', speedLimit=45.0))
        self.assertEqual(w['profile']['source'], 'tipo de trabajo')

    def test_pasarse_del_limite_es_critico(self):
        r = ec.analyze_live(self.tpayload(speedLimit=40.0, speed=44.0))
        self.assertEqual(r['advice'][0]['severity'], 'crit')
        self.assertIn('del vehículo o remolque', r['advice'][0]['text'])

    def test_no_dice_que_la_herramienta_rinde_poco_en_carretera(self):
        r = ec.analyze_live(self.tpayload(speed=8.0))
        self.assertFalse(any('herramienta rinde poco' in a['text'] for a in r['advice']))

    def test_recomienda_la_velocidad_mas_economica_del_historial_segun_la_carga(self):
        vacio = {'bins': [tbin(20, 20.5, 40, 9.0), tbin(30, 30.5, 55, 11.0), tbin(40, 40.5, 70, 14.0)], 'cargo': 'empty'}
        cargado = {'bins': [tbin(15, 15.5, 55, 12.0), tbin(25, 25.5, 80, 20.0), tbin(35, 35.5, 97, 33.0)], 'cargo': 'loaded'}
        # vacío: 9/20,5 = 0,44; 11/30,5 = 0,36; 14/40,5 = 0,35 L/km → 40 km/h
        r = ec.analyze_live(self.tpayload(speed=30.0, motorLoad=55.0), hist=vacio, hist_alt=cargado)
        self.assertEqual(r['rec']['origin'], 'historial')
        self.assertEqual(r['best_bin']['v'], 40)
        self.assertAlmostEqual(r['best_l_per_100km'], 14.0 / 40.5 * 100, places=1)
        # cargado: a 35 km/h la carga pasa del 88 %, no es válido; 12/15,5 = 0,77 y 20/25,5 = 0,78 → 15 km/h
        self.assertEqual(r['alt']['cargo'], 'loaded')
        self.assertEqual(r['alt']['speed'], 15.5)
        txt = [a['text'] for a in r['advice'] if a['text'].startswith('Transporte vacío')]
        self.assertEqual(len(txt), 1, r['advice'])
        self.assertIn('Cargado: ~16 km/h', txt[0])

    def test_sin_historial_lo_dice(self):
        r = ec.analyze_live(self.tpayload(speed=30.0, cargoPct=60.0, cargoMassT=12.0))
        self.assertEqual(r['cargo'], 'loaded')
        self.assertTrue(any('aún no hay historial' in a['text'] and 'cargado (12.0 t, 60 %)' in a['text'] for a in r['advice']), r['advice'])

    def test_bajada_cargado_no_acelera(self):
        hist = {'bins': [tbin(20, 20.5, 30, 9.0), tbin(30, 30.5, 40, 11.0), tbin(40, 40.5, 50, 14.0)], 'cargo': 'loaded'}
        r = ec.analyze_live(self.tpayload(speed=25.0, pitch=-6.0, cargoPct=80.0, totalMassT=30.0), hist=hist)
        self.assertEqual((r['rec']['speed'], r['rec']['limited_by']), (25.0, 'bajada'))
        self.assertTrue(any('Bajada' in a['text'] and '30.0 t' in a['text'] for a in r['advice']))

    def test_acumulador_de_transporte_separado(self):
        work, trans = ec.SessionAccumulator(), ec.SessionAccumulator()
        d_t = self.tpayload(speed=36.0, fuelUsage=18.0)
        d_w = payload(speed=6.0, fuelUsage=20.0)
        for _ in range(100):
            for acc, flag in ((work, False), (trans, True)):
                acc.update(d_t, 1.0, transport=flag)
                acc.update(d_w, 1.0, width_m=6.0, transport=flag)
        self.assertEqual((work.work_s, trans.work_s), (100.0, 100.0))
        self.assertAlmostEqual(trans.km, 1.0)                              # 36 km/h durante 100 s
        self.assertAlmostEqual(trans.liters_per_100km, (18.0 * 100 / 3600) / 1.0 * 100)
        self.assertAlmostEqual(work.hectares, 6.0 * 6.0 / 10 * 100 / 3600)
        self.assertIsNone(ec.SessionAccumulator().liters_per_100km)


class TestTransportHistory(unittest.TestCase):
    def setUp(self):
        ec._file_cache.clear()
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, 'sin_campo'))

    def write(self, name, cargo_pct, speed, n, implement='Remolque', fuel=12.0):
        with open(os.path.join(self.dir, 'sin_campo', name), 'a', encoding='utf-8') as f:
            for _ in range(n):
                s = _sample(speed, 55, fuel, campo=None, implement=implement, work='TRANSPORT')
                s.update(cargoPct=cargo_pct, cargoMassT=cargo_pct / 5.0, accelerator=45.0)
                f.write(json.dumps(s) + '\n')

    def test_vacio_y_cargado_son_grupos_distintos(self):
        self.write('2026-10-31_MF_TRANSPORT.jsonl', 0.0, 32.0, 70)
        self.write('2026-10-31_MF_TRANSPORT.jsonl', 80.0, 22.0, 90)
        groups = ec.load_history(self.dir)
        self.assertEqual(sorted(g['cargo'] for g in groups), ['empty', 'loaded'])
        empty = next(g for g in groups if g['cargo'] == 'empty')
        self.assertEqual((empty['workType'], empty['campo'], empty['samples'], empty['avgSpeed']), ('TRANSPORT', None, 70, 32.0))

    def test_el_trabajo_no_tiene_estado_de_carga(self):
        with open(os.path.join(self.dir, 'sin_campo', '2026-10-31_x_HARVESTER.jsonl'), 'w', encoding='utf-8') as f:
            s = _sample(4.0, 60, 25, campo=None)
            s.update(cargoPct=90.0, cargoMassT=9.0)                       # tolva llena: sigue siendo trabajo
            f.write(json.dumps(s) + '\n')
        self.assertEqual(ec.load_history(self.dir)[0]['cargo'], '')

    def test_seleccion_por_estado_de_carga(self):
        self.write('2026-10-31_MF_TRANSPORT.jsonl', 0.0, 32.0, 70)
        self.write('2026-10-31_MF_TRANSPORT.jsonl', 80.0, 22.0, 90)
        groups = ec.load_history(self.dir)
        g, scope = ec.select_history(groups, 'MF 8570', 'Remolque', 'TRANSPORT', None, cargo='loaded')
        self.assertEqual((g['cargo'], g['avgSpeed'], scope), ('loaded', 22.0, 'todos'))   # el transporte no tiene campo
        g, _ = ec.select_history(groups, 'MF 8570', 'Remolque', 'TRANSPORT', None, cargo='empty')
        self.assertEqual(g['avgSpeed'], 32.0)
        # estando en un campo, el transporte (sin campo) se sigue encontrando
        g, scope = ec.select_history(groups, 'MF 8570', 'Remolque', 'TRANSPORT', 13, cargo='empty')
        self.assertEqual((g['avgSpeed'], scope), (32.0, 'todos'))

    def test_con_otro_remolque_se_usa_el_historial_del_vehiculo(self):
        self.write('2026-10-31_MF_TRANSPORT.jsonl', 0.0, 32.0, 70, implement='Remolque A')
        groups = ec.load_history(self.dir)
        self.assertEqual(ec.select_history(groups, 'MF 8570', 'Remolque B', 'TRANSPORT', None, cargo='empty'), (None, None))
        g, scope = ec.select_history(groups, 'MF 8570', 'Remolque B', 'TRANSPORT', None, cargo='empty', any_implement=True)
        self.assertEqual((g['implement'], scope), ('Remolque A', 'vehiculo'))

    def test_el_pedal_medio_tambien_se_guarda_en_transporte(self):
        self.write('2026-10-31_MF_TRANSPORT.jsonl', 0.0, 32.0, 70)
        self.assertEqual(ec.load_history(self.dir)[0]['bins'][0]['avgAccel'], 45.0)


class TestAccumulator(unittest.TestCase):
    def test_integra_litros_y_hectareas(self):
        acc = ec.SessionAccumulator()
        for _ in range(3600):     # 1 hora a 1 s
            acc.update(payload(speed=10.0, fuelUsage=30.0), 1.0, width_m=6.0, score=80)
        self.assertAlmostEqual(acc.liters, 30.0, places=2)
        self.assertAlmostEqual(acc.hectares, 6.0, places=2)
        self.assertAlmostEqual(acc.km, 10.0, places=2)
        self.assertAlmostEqual(acc.liters_per_ha, 5.0, places=2)
        self.assertEqual(acc.avg_score, 80)
        self.assertAlmostEqual(acc.avg_speed, 10.0)

    def test_no_cuenta_fuera_de_trabajo(self):
        acc = ec.SessionAccumulator()
        acc.update(payload(implementLowered=False), 1.0, 6.0)
        acc.update(payload(workType='TRANSPORT'), 1.0, 6.0)
        self.assertEqual(acc.work_s, 0.0)
        self.assertIsNone(acc.liters_per_ha)

    def test_dt_se_limita(self):
        acc = ec.SessionAccumulator()
        acc.update(payload(), 500.0, 6.0)      # corte de conexión largo: no inventa 500 s
        self.assertEqual(acc.work_s, 2.0)

    def test_sobrecarga_y_patinaje(self):
        acc = ec.SessionAccumulator()
        acc.update(payload(motorLoad=105, mrAvgDrivenWheelsSlip=0.2), 1.0)
        acc.update(payload(), 1.0)
        self.assertAlmostEqual(acc.overload_pct, 50.0)
        self.assertAlmostEqual(acc.high_slip_pct, 50.0)
        self.assertEqual(acc.max_load, 105)

    def test_reset(self):
        acc = ec.SessionAccumulator()
        acc.update(payload(), 1.0, 6.0)
        acc.reset()
        self.assertEqual((acc.work_s, acc.liters, acc.hectares), (0.0, 0.0, 0.0))


def _sample(speed, load, fuel, slip=3.0, campo=13, implement='Cabezal', vehicle='MF 8570', work='HARVESTER'):
    return {'tractorId': vehicle, 'implementName': implement, 'workType': work, 'campo': campo,
            'speed': speed, 'motorLoad': load, 'fuelUsage': fuel, 'rpm': 2000,
            'wheelSlipRL': slip, 'wheelSlipRR': slip}


class TestHistory(unittest.TestCase):
    def setUp(self):
        ec._file_cache.clear()
        self.tmp = tempfile.mkdtemp()

    def write(self, dname, fname, samples, raw_tail=''):
        d = os.path.join(self.tmp, dname)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, fname), 'w', encoding='utf-8') as f:
            for s in samples:
                f.write(json.dumps(s) + '\n')
            f.write(raw_tail)

    def test_vacio_o_inexistente(self):
        self.assertEqual(ec.load_history(os.path.join(self.tmp, 'nada')), [])
        self.assertEqual(ec.load_history(self.tmp), [])

    def test_agrega_por_campo_y_bins(self):
        self.write('campo_13', '2026-10-30_x.jsonl',
                   [_sample(3.2, 60, 30)] * 40 + [_sample(5.5, 80, 36)] * 40)
        self.write('campo_27', '2026-10-31_x.jsonl', [_sample(4.0, 70, 33, campo=27)] * 70)
        groups = ec.load_history(self.tmp)
        self.assertEqual(len(groups), 2)
        g13 = next(g for g in groups if g['campo'] == 13)
        self.assertEqual(g13['samples'], 80)
        self.assertEqual(g13['avgLoad'], 70.0)
        self.assertEqual([b['v'] for b in g13['bins']], [3, 5])
        self.assertEqual(g13['lastDate'], '2026-10-30')
        self.assertAlmostEqual(g13['hours'], 0.02, places=2)

    def test_campos_de_tres_cifras(self):
        self.write('campo_100', '2026-12-15_x.jsonl', [_sample(4.0, 70, 33, campo=100)] * 5)      # N23
        self.assertEqual([g['campo'] for g in ec.load_history(self.tmp)], [100])

    def test_sin_campo_es_none_y_se_ignoran_lineas_rotas_y_carpetas_ajenas(self):
        self.write('sin_campo', '2026-10-30_x.jsonl', [_sample(4, 70, 30, campo=None)] * 5, raw_tail='{"speed": 3,')
        self.write('otra_cosa', 'a.jsonl', [_sample(4, 70, 30)] * 5)
        groups = ec.load_history(self.tmp)
        self.assertEqual(len(groups), 1)
        self.assertIsNone(groups[0]['campo'])
        self.assertEqual(groups[0]['samples'], 5)

    def test_muestras_incompletas_se_descartan(self):
        self.write('campo_1', '2026-10-30_x.jsonl', [{'speed': 5, 'workType': 'SOWER'}, _sample(5, 70, 20, campo=1)])
        self.assertEqual(ec.load_history(self.tmp)[0]['samples'], 1)

    def test_cache_detecta_archivo_que_crece(self):
        self.write('campo_13', 'a.jsonl', [_sample(4, 70, 30)] * 10)
        self.assertEqual(ec.load_history(self.tmp)[0]['samples'], 10)
        self.write('campo_13', 'a.jsonl', [_sample(4, 70, 30)] * 25)
        self.assertEqual(ec.load_history(self.tmp)[0]['samples'], 25)

    def test_select_exacto_y_fallback_a_todos(self):
        self.write('campo_13', 'a.jsonl', [_sample(4, 60, 30)] * 100)
        self.write('campo_27', 'a.jsonl', [_sample(4, 80, 30, campo=27)] * 100)
        groups = ec.load_history(self.tmp)

        g, scope = ec.select_history(groups, 'MF 8570', 'Cabezal', 'HARVESTER', 13)
        self.assertEqual((scope, g['campo'], g['avgLoad']), ('campo', 13, 60.0))

        g, scope = ec.select_history(groups, 'MF 8570', 'Cabezal', 'HARVESTER', 99)   # campo sin datos
        self.assertEqual((scope, g['samples'], g['avgLoad']), ('todos', 200, 70.0))

        g, scope = ec.select_history(groups, 'MF 8570', 'Cabezal', 'HARVESTER', None)
        self.assertEqual(scope, 'todos')

        self.assertEqual(ec.select_history(groups, 'Otro', 'Cabezal', 'HARVESTER', 13), (None, None))

    def test_select_exige_muestras_minimas(self):
        self.write('campo_13', 'a.jsonl', [_sample(4, 60, 30)] * 10)
        groups = ec.load_history(self.tmp)
        self.assertEqual(ec.select_history(groups, 'MF 8570', 'Cabezal', 'HARVESTER', 13), (None, None))


class TestConfig(unittest.TestCase):
    def test_precio_por_defecto_es_el_del_juego(self):
        self.assertEqual(ec.DEFAULT_DIESEL_PRICE, 1.5)

    def test_el_precio_antiguo_no_cuenta_como_manual(self):
        # versiones anteriores guardaban 'price' (era solo un valor por defecto): ahora el precio es automático
        p = os.path.join(tempfile.mkdtemp(), 'cfg.json')
        with open(p, 'w') as f:
            json.dump({'price': 1.0, 'implements': {'X': {'width': 6, 'max_speed': 0}}}, f)
        cfg = ec.load_config(p)
        self.assertEqual(cfg['price_manual'], 0.0)
        self.assertEqual(cfg['implements']['X']['width'], 6.0)

    def test_ida_y_vuelta(self):
        path = os.path.join(tempfile.mkdtemp(), 'sub', 'cfg.json')
        cfg = {'price_manual': 1.4, 'implements': {'Sembradora': {'width': 12.0, 'max_speed': 15.0}}}
        ec.save_config(path, cfg)
        self.assertEqual(ec.load_config(path), cfg)

    def test_archivo_inexistente_o_corrupto(self):
        d = tempfile.mkdtemp()
        self.assertEqual(ec.load_config(os.path.join(d, 'no.json')), {'price_manual': 0.0, 'implements': {}})
        bad = os.path.join(d, 'bad.json')
        with open(bad, 'w') as f:
            f.write('{no es json')
        self.assertEqual(ec.load_config(bad), {'price_manual': 0.0, 'implements': {}})


def harvest(**kw):
    d = payload(workType='HARVESTER', vehicleName='MF 8570', implementLowered=True, isThreshing=True, speed=5.0,
                workWidth=6.0, fuelUsage=24.0, tankCapacityL=4000.0, tankLiters=0.0, tankMassT=0.0, tankPct=0.0)
    d.update(kw)
    return d


class TestHarvestTracker(unittest.TestCase):
    def run_secs(self, tr, secs, kg_per_s=0.0, **kw):
        """Simula `secs` muestras a 1 Hz; el depósito sube kg_per_s kg (y kg_per_s/0,8 L) por segundo."""
        out = None
        for _ in range(secs):
            tr.sim_kg = getattr(tr, 'sim_kg', 0.0) + kg_per_s
            tr.sim_t = getattr(tr, 'sim_t', 0.0) + 1.0
            out = tr.update(harvest(tankMassT=tr.sim_kg / 1000.0, tankLiters=tr.sim_kg / 0.8, **kw), now=tr.sim_t)
        return out

    def test_no_aplica_a_otros_vehiculos(self):
        tr = ec.HarvestTracker()
        self.assertIsNone(tr.update(payload(), now=0.0))
        self.assertIsNone(tr.update(harvest(tankCapacityL=0), now=1.0))      # sin deposito propio detectado

    def test_caudal_y_rendimiento(self):
        tr = ec.HarvestTracker()
        r = self.run_secs(tr, 30, kg_per_s=2.0)                 # 2 kg/s = 7,2 t/h
        self.assertEqual(r['state'], 'harvesting')
        self.assertAlmostEqual(r['flow_t_h'], 7.2, places=1)
        self.assertAlmostEqual(r['area_ha_h'], 3.0)             # 5 km/h x 6 m
        self.assertAlmostEqual(r['yield_t_ha'], 2.4, places=1)
        self.assertAlmostEqual(r['l_per_ha'], 8.0)
        self.assertAlmostEqual(r['l_per_t'], 3.3, places=1)

    def test_sin_caudal_hasta_tener_ventana(self):
        tr = ec.HarvestTracker()
        self.assertIsNone(self.run_secs(tr, 3, kg_per_s=2.0)['flow_t_h'])

    def test_descarga_no_da_caudal_negativo_ni_cuenta_como_cosecha(self):
        tr = ec.HarvestTracker()
        self.run_secs(tr, 40, kg_per_s=2.0)                     # 80 kg en el deposito
        grain = tr.grain_t
        tr.sim_kg = 0.0                                         # descarga completa en el remolque
        r = self.run_secs(tr, 1)
        self.assertIsNone(r['flow_t_h'])                        # ventana reiniciada
        self.assertAlmostEqual(tr.grain_t, grain)
        self.assertAlmostEqual(self.run_secs(tr, 10, kg_per_s=2.0)['flow_t_h'], 7.2, places=1)

    def test_cabezal_bajado_sin_trillar_no_es_cosecha(self):
        tr = ec.HarvestTracker()
        r = self.run_secs(tr, 10, isThreshing=False)
        self.assertEqual(r['state'], 'header_idle')
        self.assertEqual(r['area_ha_h'], 0.0)
        self.assertIsNone(r['l_per_ha'])
        self.assertAlmostEqual(r['session']['idle_min'], 9 / 60.0, places=1)
        self.assertEqual(r['session']['area_ha'], 0.0)

    def test_acumulados_de_sesion(self):
        tr = ec.HarvestTracker()
        r = self.run_secs(tr, 61, kg_per_s=2.0)                 # 60 s integrados (la primera muestra no tiene dt)
        self.assertAlmostEqual(r['session']['area_ha'], 3.0 / 60.0, places=2)
        self.assertAlmostEqual(r['session']['fuel_l'], 24.0 / 60.0, places=1)
        self.assertAlmostEqual(r['session']['grain_t'], 0.12, places=2)

    def test_porcentaje_de_tiempo_trillando(self):
        tr = ec.HarvestTracker()
        self.run_secs(tr, 20, isThreshing=False)
        self.assertIsNone(self.run_secs(tr, 5, isThreshing=False)['session']['work_pct'])      # < 30 s: aun no
        r = self.run_secs(tr, 50, kg_per_s=2.0)
        self.assertAlmostEqual(r['session']['work_pct'], 100.0 * 50 / 75, delta=2.0)

    def test_tiempo_hasta_llenar(self):
        tr = ec.HarvestTracker()
        r = self.run_secs(tr, 30, kg_per_s=2.0)                 # 2,5 L/s sobre 4000 L libres: ~26 min
        self.assertAlmostEqual(r['full_in_min'], (4000 - 30 * 2.0 / 0.8) / (2.0 / 0.8) / 60.0, places=0)

    def test_cambio_de_vehiculo_reinicia(self):
        tr = ec.HarvestTracker()
        self.run_secs(tr, 20, kg_per_s=2.0)
        r = tr.update(harvest(vehicleName='Otra cosechadora'), now=100.0)
        self.assertEqual(r['session']['grain_t'], 0.0)


def hsample(ts, mass, **kw):
    d = {'ts': ts, 'workType': 'HARVESTER', 'cropType': 'WHEAT', 'tractorId': 'MF 8570', 'speed': 5.0, 'workWidth': 6.0,
         'fuelUsage': 24.0, 'tankMassT': mass}
    d.update(kw)
    return d


class TestHarvestStats(unittest.TestCase):
    def test_rendimiento_de_un_archivo(self):
        samples = [hsample(1000 + i, i * 0.002) for i in range(61)]          # 60 s, +2 kg/s, 3 ha/h
        a = ec.aggregate_harvest(samples, campo=15, date='2026-11-07')[(15, 'WHEAT', 'MF 8570')]
        self.assertAlmostEqual(a['grain_t'], 0.12, places=3)
        self.assertAlmostEqual(a['area_ha'], 3.0 / 60.0, places=3)
        self.assertAlmostEqual(a['fuel_l'], 24.0 / 60.0, places=2)

    def test_descarga_y_huecos_no_cuentan(self):
        samples = [hsample(1000, 1.0), hsample(1001, 1.002), hsample(1002, 0.0),        # descarga
                   hsample(1003, 0.002), hsample(1100, 1.5), hsample(1101, 1.502)]      # hueco de 97 s
        a = ec.aggregate_harvest(samples, 15)[(15, 'WHEAT', 'MF 8570')]
        self.assertAlmostEqual(a['grain_t'], 0.002 + 0.002 + 0.002, places=3)

    def test_muestras_antiguas_o_de_transporte_no_suman(self):
        old = [{'ts': 1000 + i, 'workType': 'HARVESTER', 'speed': 5.0, 'fuelUsage': 24.0} for i in range(10)]
        self.assertEqual(ec.aggregate_harvest(old, 15), {})
        tr = [hsample(1000 + i, 0.0, workType='TRANSPORT') for i in range(10)]
        self.assertEqual(ec.aggregate_harvest(tr, None), {})

    def test_seleccion_campo_y_cultivo(self):
        stats = [{'campo': 15, 'crop': 'WHEAT', 'vehicle': 'a', 'sessions': 2, 'grain_t': 4.0, 'area_ha': 2.0, 'fuel_l': 20.0},
                 {'campo': 12, 'crop': 'WHEAT', 'vehicle': 'a', 'sessions': 1, 'grain_t': 3.0, 'area_ha': 1.0, 'fuel_l': 12.0},
                 {'campo': 15, 'crop': 'BARLEY', 'vehicle': 'a', 'sessions': 1, 'grain_t': 9.0, 'area_ha': 1.0, 'fuel_l': 9.0}]
        r = ec.select_harvest_stats(stats, 15, 'WHEAT')
        self.assertEqual((r['scope'], r['yield_t_ha'], r['l_per_t']), ('campo', 2.0, 5.0))
        r = ec.select_harvest_stats(stats, 99, 'WHEAT')                                  # campo sin datos: cualquier campo
        self.assertEqual((r['scope'], r['yield_t_ha']), ('cultivo', 2.33))
        self.assertIsNone(ec.select_harvest_stats(stats, 15, ''))
        self.assertIsNone(ec.select_harvest_stats(stats, 15, 'MAIZE'))
        self.assertIsNone(ec.select_harvest_stats([dict(stats[0], area_ha=0.1)], 15, 'WHEAT'))   # muy poca superficie

    def test_load_desde_disco(self):
        import tempfile, shutil
        d = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(d, 'campo_15'))
            with open(os.path.join(d, 'campo_15', '2026-11-07_MF_8570_HARVESTER.jsonl'), 'w', encoding='utf-8') as f:
                for i in range(61):
                    f.write(json.dumps(hsample(1000 + i, i * 0.002)) + '\n')
            rows = ec.load_harvest_stats(d)
            self.assertEqual(len(rows), 1)
            self.assertEqual((rows[0]['campo'], rows[0]['crop']), (15, 'WHEAT'))
            self.assertAlmostEqual(rows[0]['yield_t_ha'], 2.4, places=1)
            self.assertAlmostEqual(rows[0]['l_per_t'], 3.3, places=1)
        finally:
            shutil.rmtree(d)


class TestSlipUnico(unittest.TestCase):
    """D5: una sola definición de patinaje para la vista en vivo, el grabador y el historial."""

    def test_rueda_bloqueada_acotada_al_100(self):
        wt = [{}, {}, {'longSlip': 1.8}, {'longSlip': -0.2}]
        self.assertAlmostEqual(ec.slip_percent({'speed': 5.0, 'wheelTraction': wt}), 60.0)   # (100 + 20) / 2

    def test_mr_manda(self):
        self.assertAlmostEqual(ec.slip_percent({'speed': 5.0, 'mrAvgDrivenWheelsSlip': 0.07,
                                                'wheelTraction': [{}, {}, {'longSlip': 0.5}, {'longSlip': 0.5}]}), 7.0)

    def test_muestra_grabada_nueva_y_antigua(self):
        self.assertEqual(ec.sample_slip({'slip': 7.5, 'wheelSlipRL': 50, 'wheelSlipRR': 50}), 7.5)
        self.assertEqual(ec.sample_slip({'wheelSlipRL': 10, 'wheelSlipRR': 20}), 15.0)


def sowing(**kw):
    d = payload(workType='SOWER', implementName='Amazone Cirrus', vehicleName='Fendt 724', speed=10.0, workWidth=6.0,
                fuelUsage=24.0, seedCapacityL=3000.0, seedLiters=3000.0, seedPct=100.0, seedRateLHa=200.0,
                seedFruitType='WHEAT', seedPricePerLiter=0.5, fieldId=7, fieldAreaHa=10.0)
    d.update(kw)
    return d


class TestSowingTracker(unittest.TestCase):
    def run_sowing(self, tr, seconds, rate_l_ha=150.0, fert_rate=0.0, t0=0.0, seed0=3000.0, fert0=1000.0, **kw):
        """Simula `seconds` s a 4 Hz sembrando a 10 km/h × 6 m (6 ha/h) con la dosis indicada."""
        out, t, seed, fert = None, t0, seed0, fert0
        for _ in range(int(seconds * 4)):
            t += 0.25
            ha = 6.0 * 0.25 / 3600.0
            seed -= rate_l_ha * ha
            fert -= fert_rate * ha
            out = tr.update(sowing(seedLiters=seed, seedPct=seed / 30.0, fertLiters=fert, **kw), now=t, campo=7,
                            diesel_price=1.5)
        return out, t, seed, fert

    def test_solo_con_sembradora(self):
        tr = ec.SowingTracker()
        self.assertIsNone(tr.update(sowing(seedCapacityL=0), now=1.0))
        self.assertIsNone(tr.update(sowing(workType='CULTIVATOR'), now=1.0))

    def test_dosis_medida_y_autonomia(self):
        tr = ec.SowingTracker()
        r, _, seed, _ = self.run_sowing(tr, 120)          # 0,2 ha
        self.assertEqual(r['state'], 'sowing')
        self.assertAlmostEqual(r['seed_rate_l_ha'], 150.0, delta=1.0)   # la medida, no la nominal (200)
        self.assertEqual(r['seed_rate_nominal'], 200.0)
        self.assertAlmostEqual(r['seed_ha_left'], seed / 150.0, delta=0.1)
        self.assertAlmostEqual(r['seed_min_left'], seed / 150.0 / 6.0 * 60, delta=2)
        self.assertAlmostEqual(r['area_ha_h'], 6.0)
        self.assertAlmostEqual(r['l_per_ha'], 4.0)
        self.assertAlmostEqual(r['cost_per_ha'], 150 * 0.5 + 4.0 * 1.5, delta=1.0)
        self.assertAlmostEqual(r['session']['area_ha'], 0.2, places=2)
        self.assertAlmostEqual(r['session']['seed_l_ha'], 150.0, delta=1.0)

    def test_sin_medida_usa_la_nominal(self):
        tr = ec.SowingTracker()
        r = tr.update(sowing(), now=1.0, campo=7)
        self.assertIsNone(r['seed_rate_l_ha'])
        self.assertAlmostEqual(r['seed_ha_left'], 3000.0 / 200.0)

    def test_llenado_no_cuenta_como_gasto(self):
        tr = ec.SowingTracker()
        _, t, seed, _ = self.run_sowing(tr, 60)
        tr.update(sowing(seedLiters=3000.0, implementLowered=False, speed=0.0), now=t + 0.25, campo=7)  # llenado parado
        r, _, _, _ = self.run_sowing(tr, 60, t0=t + 0.5, seed0=3000.0)
        self.assertAlmostEqual(r['session']['seed_l_ha'], 150.0, delta=1.5)
        self.assertAlmostEqual(r['seed_rate_l_ha'], 150.0, delta=1.5)

    def test_dosis_variable_ventana_por_superficie(self):
        tr = ec.SowingTracker()
        _, t, seed, _ = self.run_sowing(tr, 120, rate_l_ha=150.0)
        r, _, _, _ = self.run_sowing(tr, 60, rate_l_ha=250.0, t0=t, seed0=seed)   # 0,1 ha a otra dosis (zona de PF)
        self.assertAlmostEqual(r['seed_rate_l_ha'], 250.0, delta=5.0)              # en vivo: la nueva
        self.assertTrue(150.0 < r['session']['seed_l_ha'] < 250.0)                 # sesión: la media

    def test_abono_y_campo(self):
        tr = ec.SowingTracker()
        r, _, _, _ = self.run_sowing(tr, 120, fert_rate=100.0, fertCapacityL=1000.0, fertPct=50.0,
                                     fertPricePerLiter=1.0, seed0=40.0, fert0=1500.0)
        self.assertAlmostEqual(r['fert']['rate_l_ha'], 100.0, delta=1.0)
        self.assertAlmostEqual(r['field']['sown_ha'], 0.2, places=2)
        self.assertAlmostEqual(r['field']['left_ha'], 9.8, places=1)
        self.assertFalse(r['field']['seed_enough'])        # 40 L - 30 L gastados: no llega a 9,8 ha
        self.assertTrue(r['field']['fert_enough'])
        self.assertAlmostEqual(r['cost_per_ha'], 150 * 0.5 + 4.0 * 1.5 + 100 * 1.0, delta=2.0)

    def test_sin_campo_detectado_no_hay_resto(self):
        tr = ec.SowingTracker()
        r = tr.update(sowing(fieldId=0), now=1.0, campo=None)
        self.assertIsNone(r['field'])

    def test_cambio_de_sembradora_reinicia(self):
        tr = ec.SowingTracker()
        self.run_sowing(tr, 60)
        r = tr.update(sowing(implementName='Otra'), now=100.0, campo=7)
        self.assertEqual(r['session']['area_ha'], 0.0)

    def test_parado_no_acumula_puntos(self):
        tr = ec.SowingTracker()
        _, t, seed, _ = self.run_sowing(tr, 30)
        n = len(tr._win)
        for i in range(400):
            tr.update(sowing(seedLiters=seed, speed=0.0), now=t + i * 0.25, campo=7)
        self.assertLessEqual(len(tr._win), n + 1)


def ssample(ts, seed, fert=None, **kw):
    s = {'ts': ts, 'workType': 'SOWER', 'cropType': 'WHEAT', 'implementName': 'Cirrus', 'speed': 10.0,
         'workWidth': 6.0, 'fuelUsage': 24.0, 'seedLiters': seed}
    if fert is not None:
        s['fertLiters'] = fert
    s.update(kw)
    return s


class TestSowingStats(unittest.TestCase):
    def test_aggregate(self):
        # 61 muestras a 1/s: 60 s a 6 ha/h = 0,1 ha; 15 L de semilla → 150 L/ha; abono 10 L → 100 L/ha
        samples = [ssample(1000 + i, 3000 - i * 0.25, 500 - i / 6.0) for i in range(61)]
        a = ec.aggregate_sowing(samples, campo=7, date='2026-11-20')[(7, 'WHEAT', 'Cirrus')]
        self.assertAlmostEqual(a['area_ha'], 0.1, places=3)
        self.assertAlmostEqual(a['seed_l'], 15.0, places=3)
        self.assertAlmostEqual(a['fert_l'], 10.0, places=3)
        self.assertAlmostEqual(a['fuel_l'], 0.4, places=3)

    def test_llenados_huecos_y_muestras_viejas(self):
        samples = [ssample(1000, 100), ssample(1001, 99), ssample(1002, 3000), ssample(1003, 2999),
                   ssample(1100, 2990)]                                     # llenado y hueco de 97 s
        a = ec.aggregate_sowing(samples, 7)[(7, 'WHEAT', 'Cirrus')]
        self.assertAlmostEqual(a['seed_l'], 2.0)
        self.assertEqual(ec.aggregate_sowing([{'ts': 1, 'workType': 'SOWER', 'speed': 9}], 7), {})
        self.assertEqual(ec.aggregate_sowing([ssample(1, 5, workType='TRANSPORT')], 7), {})

    def test_select(self):
        stats = [{'campo': 7, 'crop': 'WHEAT', 'implement': 'Cirrus', 'sessions': 2, 'area_ha': 2.0, 'seed_l': 300.0,
                  'fert_l': 0.0, 'fuel_l': 8.0, 'hours': 0.4},
                 {'campo': 3, 'crop': 'WHEAT', 'implement': 'Cirrus', 'sessions': 1, 'area_ha': 2.0, 'seed_l': 340.0,
                  'fert_l': 0.0, 'fuel_l': 10.0, 'hours': 0.4}]
        r = ec.select_sowing_stats(stats, 7, 'WHEAT', 'Cirrus')
        self.assertEqual((r['scope'], r['seed_l_ha'], r['fuel_l_ha'], r['ha_h']), ('campo', 150.0, 4.0, 5.0))
        r = ec.select_sowing_stats(stats, 99, 'WHEAT', 'Cirrus')
        self.assertEqual((r['scope'], r['seed_l_ha']), ('cultivo', 160.0))
        self.assertIsNone(ec.select_sowing_stats(stats, 7, 'WHEAT', 'Otra sembradora'))
        self.assertIsNone(ec.select_sowing_stats(stats, 7, '', 'Cirrus'))

    def test_load_desde_disco_y_harvest_no_se_mezcla(self):
        import shutil
        d = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(d, 'campo_7'))
            with open(os.path.join(d, 'campo_7', '2026-11-20_Fendt_724_SOWER.jsonl'), 'w', encoding='utf-8') as f:
                for i in range(241):
                    f.write(json.dumps(ssample(1000 + i, 3000 - i * 0.25)) + '\n')
            rows = ec.load_sowing_stats(d)
            self.assertEqual(len(rows), 1)
            self.assertEqual((rows[0]['campo'], rows[0]['crop'], rows[0]['implement']), (7, 'WHEAT', 'Cirrus'))
            self.assertAlmostEqual(rows[0]['seed_l_ha'], 150.0, places=0)
            self.assertAlmostEqual(rows[0]['ha_h'], 6.0, places=1)
            self.assertEqual(ec.load_harvest_stats(d), [])
        finally:
            shutil.rmtree(d)


if __name__ == '__main__':
    unittest.main(verbosity=1)
