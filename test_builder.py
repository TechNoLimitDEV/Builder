import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import unittest
from PySide6.QtTest import QTest
from builder import QApplication, Editor, Qt, aspect, generate


class Test(unittest.TestCase):
    def test_reverse(self):
        r = generate('demo.osm',(55.01,37.11),(55,37))
        self.assertEqual(r['points'][0][:2],[55.01,37.11])
        self.assertEqual(r['signals_m'][-1],r['points'][-1][-1])
        self.assertEqual(len(r['signals_m']),10)

    def test_invalid(self):
        for b in [(55,37),(0,0)]:
            with self.assertRaises(ValueError):
                generate('demo.osm',(55,37),b)

    def test_blocks(self):
        app = QApplication.instance() or QApplication([])
        w = Editor()
        w.show()
        app.processEvents()
        def lights():
            return [aspect(i,w.map.busy,9) for i in range(10)]
        self.assertEqual(lights(),['green']*8+['yellow','red'])
        pos = w.map.targets[2].toPoint()
        QTest.mouseClick(w.map,Qt.LeftButton,pos=pos)
        self.assertEqual(lights()[:3],['green','yellow','red'])
        QTest.mouseClick(w.map,Qt.LeftButton,pos=pos)
        self.assertEqual(lights()[1],'green')
        w.close()
