"""Tests de las partes de la GUI que no necesitan ventana (python Scripts/test_efficiency_gui.py)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import efficiency_gui as gui  # noqa: E402

# (x, y, ancho, alto, principal)
PRINCIPAL = (0, 0, 1920, 1080, True)
DERECHA = (1920, 0, 2560, 1440, False)
IZQUIERDA = (-1280, 0, 1280, 1024, False)


class TestPickMonitor(unittest.TestCase):
    def test_sin_lista(self):
        self.assertIsNone(gui.pick_monitor([], 2))
        self.assertIsNone(gui.pick_monitor(None, 1))

    def test_uno_es_el_principal(self):
        self.assertEqual(gui.pick_monitor([DERECHA, PRINCIPAL], 1), PRINCIPAL[:4])

    def test_dos_es_el_otro(self):
        self.assertEqual(gui.pick_monitor([PRINCIPAL, DERECHA], 2), DERECHA[:4])

    def test_los_demas_de_izquierda_a_derecha(self):
        mons = [DERECHA, PRINCIPAL, IZQUIERDA]
        self.assertEqual(gui.pick_monitor(mons, 2), IZQUIERDA[:4])
        self.assertEqual(gui.pick_monitor(mons, 3), DERECHA[:4])

    def test_numero_que_no_existe_da_el_principal(self):
        for n in (0, 3, -1):
            self.assertEqual(gui.pick_monitor([PRINCIPAL, DERECHA], n), PRINCIPAL[:4])

    def test_sin_principal_marcado_vale_el_primero(self):
        a, b = (0, 0, 1920, 1080, False), (1920, 0, 1920, 1080, False)
        self.assertEqual(gui.pick_monitor([a, b], 1), a[:4])
        self.assertEqual(gui.pick_monitor([a, b], 2), b[:4])


if __name__ == '__main__':
    unittest.main()
