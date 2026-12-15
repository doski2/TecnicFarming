"""Tests de fix_markdownlint.py: el código de los .md no se toca (N21)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fix_markdownlint as fm  # noqa: E402


def fix(text):
    return fm.fix_markdown(text)[0]


class TestBloquesDeCodigo(unittest.TestCase):
    def test_contenido_intacto(self):
        # Cada línea del bloque dispararía una regla fuera de él: MD009, MD034, MD036, MD060, MD012, MD013, MD022
        body = ('x = 1  \n**negrita**\n# comentario\nhttps://example.com\n|a|b|\n|-|-|\n\n\n\n* uno\n- dos\n'
                + 'palabra ' * 20 + 'fin\n')
        for fence, info in (('```', 'lua'), ('```', 'c++'), ('```', 'lua title="x"'), ('````', 'md'), ('~~~', 'bat')):
            with self.subTest(fence=fence, info=info):
                text = '# T\n\n%s%s\n%s%s\n\nFin.\n' % (fence, info, body, fence)
                self.assertEqual(fix(text), text)

    def test_valla_corta_dentro_de_una_larga(self):
        text = '# T\n\n````md\n```lua\nx = 1\n```\n````\n\nFin.\n'
        self.assertEqual(fix(text), text)

    def test_en_lista_en_cita_y_sin_cerrar(self):
        for text in ('1. Uno\n\n   ```bat\n   run.bat\n   ```\n\n2. Dos\n',
                     '> ```lua\n> x = 1\n> ```\n',
                     '# T\n\n```lua\nx = 1\n'):
            with self.subTest(text=text):
                self.assertEqual(fix(text), text)

    def test_sin_idioma_lo_pone_y_conserva_sangria_y_contenido(self):
        self.assertEqual(fix('1. Uno\n\n   ```\n   git status\n   ```\n'),
                         '1. Uno\n\n   ```bash\n   git status\n   ```\n')

    def test_fuera_del_codigo_sigue_corrigiendo(self):
        self.assertEqual(fix('# T\ntexto  \n```lua\nx = 1\n```\nfin'),
                         '# T\n\ntexto\n\n```lua\nx = 1\n```\n\nfin\n')


if __name__ == '__main__':
    unittest.main()
