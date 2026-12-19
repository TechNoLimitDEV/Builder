import json
import math
from pathlib import Path
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                               QLabel, QPushButton, QLineEdit, QFileDialog)
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtCore import QPointF, Qt
from engine import generate, aspect


class Map(QWidget):
    route = None

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#101f30'))
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor('#1b3043'))
        for x in range(0, self.width(), 32):
            p.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), 32):
            p.drawLine(0, y, self.width(), y)
        if not self.route:
            return
        points = self.route['points']
        scale = math.cos(math.radians(points[0][0]))
        xy = [QPointF(lon*scale, -lat) for lat, lon, _ in points]
        xs, ys = [v.x() for v in xy], [v.y() for v in xy]
        center = QPointF((max(xs)+min(xs))/2, (max(ys)+min(ys))/2)
        zoom = min((self.width()-110)/max(1e-10,max(xs)-min(xs)),
                   (self.height()-100)/max(1e-10,max(ys)-min(ys)))
        line = [(v-center)*zoom + QPointF(self.rect().center()) for v in xy]
        for color, width in [('#52708b', 10), ('#0b1422', 6), ('#95b5d6', 2)]:
            p.setPen(QPen(QColor(color), width))
            p.drawPolyline(line)
        self.targets = []
        j = 1
        stops = self.route['signals_m']
        for i, s in enumerate(stops):
            while j < len(points)-1 and points[j][2] < s:
                j += 1
            a, b = points[j-1][2], points[j][2]
            pos = line[j-1]+(line[j]-line[j-1])*((s-a)/(b-a) if b>a else 0)
            lamp = aspect(i, self.busy, len(stops)-1)
            p.setBrush(QColor(dict(red='#ff596f',yellow='#ffcf56',green='#38e7ad')[lamp]))
            p.setPen(QPen(QColor('#06111b'), 3))
            p.drawEllipse(pos, 10, 10)
            p.setPen(QColor('#dbeafe'))
            p.drawText(pos+QPointF(-9,-17), 'К' if i==len(stops)-1 else f'С{i+1}')
            if i < len(stops)-1:
                self.targets.append(pos)
            if i in self.busy:
                p.drawText(pos+QPointF(-20,30), 'ЗАНЯТ')

    def mousePressEvent(self, event):
        if self.route and self.targets:
            i = min(range(len(self.targets)), key=lambda k: (event.position()-self.targets[k]).manhattanLength())
            if (event.position()-self.targets[i]).manhattanLength() < 18:
                self.busy.symmetric_difference_update({i})
                self.update()


class Editor(QWidget):
    def __init__(self):
        super().__init__()
        self.resize(1080,650)
        self.setWindowTitle('RailBuilder   /   TechNoLimitDEV')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26,24,26,24)
        layout.setSpacing(16)
        layout.addWidget(QLabel('<b style="font-size:25px">RailBuilder</b>　 /　 Мастер маршрутов　 •　 0.1'))
        row = QHBoxLayout()
        layout.addLayout(row)
        self.file = Path(__file__).with_name('demo.osm')
        self.open = QPushButton('demo.osm')
        self.open.clicked.connect(self.choose)
        row.addWidget(self.open)
        self.fields = []
        for label, value in [('От','55, 37'),('До','55.01, 37.11'),('Блок, м','1000')]:
            row.addWidget(QLabel(label))
            edit = QLineEdit(value)
            row.addWidget(edit)
            self.fields.append(edit)
            edit.textChanged.connect(self.reset)
        for label, fn in [('Построить',self.build),('Экспорт JSON',self.save)]:
            btn = QPushButton(label)
            btn.clicked.connect(fn)
            row.addWidget(btn)
        self.map = Map()
        self.map.setMinimumSize(600,320)
        layout.addWidget(self.map,1)
        self.status = QLabel()
        layout.addWidget(self.status)
        layout.addWidget(QLabel('Нажмите на сигнал, чтобы занять или освободить блок за ним.   К — конец пути.　 © OpenStreetMap contributors'))
        self.build()

    def reset(self):
        self.map.route = None
        self.map.targets = []
        self.map.busy = set()
        self.status.setText('Укажите широту и долготу через запятую и нажмите «Построить».')
        self.map.update()

    def choose(self):
        name, _ = QFileDialog.getOpenFileName(self,'Импорт OSM XML','','OSM (*.osm *.xml)')
        if name:
            self.file = Path(name)
            self.open.setText(self.file.name)
            self.reset()

    def build(self):
        self.reset()
        try:
            a,b,s = [e.text() for e in self.fields]
            def pair(t):
                x,y = map(float,t.split(','))
                if not (-90<=x<=90 and -180<=y<=180):
                    raise ValueError('Проверьте координаты')
                return x,y
            r = generate(self.file,pair(a),pair(b),int(s))
            if self.file == Path(__file__).with_name('demo.osm'):
                r['source'] = 'Synthetic demo'
            self.map.route = r
            self.status.setText(f"{r['source']}    /    {r['signals_m'][-1]/1000:.2f} км    /    Блоков   {len(r['signals_m'])-1}")
        except Exception as err:
            self.status.setText(str(err))

    def save(self):
        if not self.map.route:
            return
        name,_ = QFileDialog.getSaveFileName(self,'Проект','route.json','JSON (*.json)')
        if name:
            try:
                Path(name).write_text(json.dumps(self.map.route,indent=2,ensure_ascii=False),encoding='utf8')
                self.status.setText('Сохранено   '+name)
            except OSError as err:
                self.status.setText(str(err))


if __name__ == '__main__':
    app = QApplication([])
    app.setStyleSheet("""
    QWidget {background:#091422;color:#e2edff;font:14px 'Segoe UI'}
    QLineEdit,QPushButton {padding:10px;background:#172c42;border:1px solid #294663;border-radius:7px}
    QPushButton {color:#54ebc1;font-weight:bold}
    QPushButton:hover {background:#21445a}
    """)
    editor = Editor()
    editor.show()
    app.exec()
