
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QLabel, QGridLayout, QGroupBox,
    QGraphicsRectItem
)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QFont
import pyqtgraph as pg
import numpy as np
from models.state import latest_result, selected_row

BOX_STYLE = """
    QGroupBox {
        font-size: 12pt;
        font-weight: bold;
        border: 1px solid #aaa;
        border-radius: 6px;
        margin-top: 10px;
    }
    QGroupBox::title {
        subcontrol-origin: margin;
        left: 8px;
        padding: 0 6px;
    }
    QGroupBox::indicator {
        width: 14px;
        height: 14px;
    }
    """

class ClickableImage(pg.ImageItem):
    def __init__(self, click_callback):
        super().__init__()
        self.click_callback = click_callback

    def mouseClickEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            pos = ev.pos()
            self.click_callback(pos)
            ev.accept()
        else:
            ev.ignore()

class LiveWindow(QMainWindow):
    def __init__(self, update_interval):
        super().__init__()
        self.setWindowTitle("TimeTagger Live GUI")

        central = QWidget()
        self.setCentralWidget(central)
        layout = QGridLayout(central)

        self.hist_plot = pg.PlotWidget(title="Histogram")
        self.hist_plot.addLegend()
        layout.addWidget(self.hist_plot, 0, 0)

        self.hist_curve_hd = self.hist_plot.plot(
            stepMode="center",
            pen=pg.mkPen('b', width=2),
            name="Detector 1"
        )

        self.hist_curve_vd = self.hist_plot.plot(
            stepMode="center",
            pen=pg.mkPen('r', width=2),
            name="Detector 2"
        )

        self.hist_markers = []

        marker_colors = {
            "D1": (0, 150, 255, 180),
            "D2": (255, 100, 100, 180)
        }

        for name, color in [
            ("D1_L", marker_colors["D1"]),
            ("D1_R", marker_colors["D1"]),
            ("D2_L", marker_colors["D2"]),
            ("D2_R", marker_colors["D2"]),
        ]:
            line = pg.InfiniteLine(
                angle=90,
                movable=False,
                pen=pg.mkPen(color, width=1, style=Qt.DashLine)
            )

            label = pg.TextItem(
                color=color,
                anchor=(0.5, 1.0)
            )
            label.setZValue(10)

            self.hist_plot.addItem(line)
            self.hist_plot.addItem(label)

            self.hist_markers.append((line, label))

        self.matrix_plot = pg.PlotWidget(title="Tomography Matrix")
        self.matrix_plot.setAspectLocked(True)
        self.matrix_plot.setXRange(0, 4)
        self.matrix_plot.setYRange(0, 4)
        self.matrix_plot.showGrid(False, False)
        self.matrix_plot.hideAxis('top')
        self.matrix_plot.hideAxis('right')

        layout.addWidget(self.matrix_plot, 0, 1)

        self.matrix_img = ClickableImage(self.on_matrix_clicked)
        self.matrix_img.setOpts(axisOrder='row-major')
        self.matrix_plot.addItem(self.matrix_img)

        cmap = pg.colormap.get('CET-D1')
        self.matrix_img.setLookupTable(cmap.getLookupTable(0.0, 1.0, 256))
        self.matrix_img.setLevels([0.0, 1.0])

        labels = ["|H⟩", "|V⟩", "|D⟩", "|A⟩"]
        ax = self.matrix_plot.getAxis('bottom')
        ay = self.matrix_plot.getAxis('left')

        ax.setTicks([[(i + 0.5, labels[i]) for i in range(4)]])
        ay.setTicks([[(i + 0.5, labels[3 - i]) for i in range(4)]])
        ax.setStyle(tickLength=0)
        ay.setStyle(tickLength=0)

        tick_font = QFont()
        tick_font.setPointSize(14)
        ax.setTickFont(tick_font)
        ay.setTickFont(tick_font)

        self.tomography = np.zeros((4, 4))
        self.selected_row = 0

        self.row_indicator = QGraphicsRectItem()
        self.row_indicator.setPen(pg.mkPen((255, 215, 0), width=1))
        self.row_indicator.setBrush(pg.mkBrush(255, 215, 0, 15))
        self.matrix_plot.addItem(self.row_indicator)
        self.update_row_highlight()

        self.tomography_labels = []

        for col in range(4):
            txt = pg.TextItem(
                text="",
                anchor=(0.5, 0.5),
                color=(255, 255, 255)
            )
            txt.setZValue(20)
            txt.setFont(QFont("Arial", 12, QFont.Bold))
            self.matrix_plot.addItem(txt)
            self.tomography_labels.append(txt)
            txt.hide()

        stats_container = QWidget()
        stats_layout = QGridLayout(stats_container)
        layout.addWidget(stats_container, 1, 0, 1, 2)

        self.stat_fields = {}

        def make_box(title, col, row):
            box = QGroupBox(title)
            box.setStyleSheet(BOX_STYLE)
            box.setCheckable(True)
            box.setChecked(True)
            self.make_collapsible(box)
            grid = QGridLayout(box)
            stats_layout.addWidget(box, row, col)
            return grid

        system  = make_box("System", 0, 0)
        channel = make_box("Channel", 1, 0)
        qkd     = make_box("QKD", 2, 0)
        d1      = make_box("Detector 1", 0, 1)
        d2      = make_box("Detector 2", 1, 1)
        pol     = make_box("Polarization", 2, 1)

        self.add_stat(system, 0, "Elapsed Time [s]")
        self.add_stat(system, 1, "Repetition Rate [Hz]")
        self.add_stat(system, 2, "Count Rate [Hz]")
        self.add_stat(system, 3, "Noise Rate [Hz]")
        self.add_stat(system, 4, "SNR [dB]")

        self.add_stat(channel, 0, "MPN")
        self.add_stat(channel, 1, "System Delay [s]")
        self.add_stat(channel, 2, "Loss [dB]")
        self.add_stat(channel, 3, "Channel Length [km]")

        self.add_stat(qkd, 0, "Fidelity [%]")
        self.add_stat(qkd, 1, "QBER [%]")
        self.add_stat(qkd, 2, "SKR [Hz]")

        self.add_stat(d1, 0, "D1 Count Rate [Hz]")
        self.add_stat(d1, 1, "D1 Dark Count [Hz]")
        self.add_stat(d1, 2, "D1 Afterpulse Prob")

        self.add_stat(d2, 0, "D2 Count Rate [Hz]")
        self.add_stat(d2, 1, "D2 Dark Count [Hz]")
        self.add_stat(d2, 2, "D2 Afterpulse Prob")

        self.add_stat(pol, 0, "Bob Z Probability")
        self.add_stat(pol, 1, "PER Z [dB]")
        self.add_stat(pol, 2, "PER X [dB]")

        self.timer = QTimer()
        self.timer.timeout.connect(self.update_gui)
        self.timer.start(update_interval)

    def on_matrix_clicked(self, pos):
        row = int(pos.y())
        if 0 <= row < 4:
            self.selected_row = 3 - row
            selected_row["value"] = self.selected_row
            self.update_row_highlight()
            self.update_tomography_labels()

    def update_row_highlight(self):
        display_row = 3 - self.selected_row
        self.row_indicator.setRect(0, display_row, 4, 1)

    def update_tomography_labels(self):
        row = self.selected_row

        display_row = 3 - row

        for col, txt in enumerate(self.tomography_labels):
            value = self.tomography[row, col]

            txt.setText(f"{value:.2f}")
            txt.setPos(col + 0.5, display_row + 0.5)
            txt.show()

    def make_collapsible(self, box):
        for child in box.findChildren(QWidget):
            if child is not box:
                child.setVisible(box.isChecked())

        box.toggled.connect(
            lambda checked: [
                child.setVisible(checked)
                for child in box.findChildren(QWidget)
                if child is not box
            ]
        )

    def add_stat(self, grid, row, label):
        key = QLabel(label)
        key.setStyleSheet("font-size: 11pt; font-weight: bold; color: #555;")
        val = QLabel("—")
        val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        val.setStyleSheet("font-size: 14pt; font-weight: bold;")
        grid.addWidget(key, row, 0)
        grid.addWidget(val, row, 1)
        self.stat_fields[label] = val

    def set_stat(self, label, value, fmt="{:.3f}", color=None):
        text = fmt.format(value)
        lbl = self.stat_fields[label]
        lbl.setText(text)

        if color is not None:
            lbl.setStyleSheet(lbl.styleSheet() + f"; color: {color};")

    def select_stat_color(self, stats):

        treshold = stats['repetition_rate']*1e-6
        color    = "black" if stats['count_rate'] > treshold else "red"
        self.set_stat("Count Rate [Hz]", stats['count_rate'], color=color)

        treshold = 5e3
        color    = "black" if stats['noise_rate'] < treshold else "red"
        self.set_stat("Noise Rate [Hz]", stats['noise_rate'], color=color)

        treshold = 1
        color    = "black" if stats['SNR'] > treshold else "red"
        self.set_stat("SNR [dB]", stats['SNR'], color=color)

        treshold = 0
        color    = "black" if stats['mpn'] > treshold else "red"
        self.set_stat("MPN", stats['mpn'], color=color)

        treshold = stats['repetition_rate']*1e-6
        color    = "black" if stats['D1_count_rate'] > treshold else "red"
        self.set_stat("D1 Count Rate [Hz]", stats['D1_count_rate'], color=color)

        treshold = stats['repetition_rate']*1e-6
        color    = "black" if stats['D1_dark_count'] > treshold else "red"
        self.set_stat("D1 Dark Count [Hz]", stats['D1_dark_count'], color=color)

        treshold = stats['repetition_rate']*1e-6
        color    = "black" if stats['D2_count_rate'] > treshold else "red"
        self.set_stat("D2 Count Rate [Hz]", stats['D2_count_rate'], color=color)

        treshold = stats['repetition_rate']*1e-6
        color    = "black" if stats['D2_dark_count'] > treshold else "red"
        self.set_stat("D2 Dark Count [Hz]", stats['D2_dark_count'], color=color)

        value  = np.abs(stats['PER Z'])
        treshold = 1
        color    = "black" if value > treshold else "red"
        treshold = 20
        color    = "green" if value > treshold else color
        self.set_stat("PER Z [dB]", value, color=color)

        value    = np.abs(stats['PER X'])
        treshold = 1
        color    = "black" if value > treshold else "red"
        treshold = 20
        color    = "green" if value > treshold else color
        self.set_stat("PER X [dB]", value, color=color)

        value  = stats['QBER']
        treshold = 12
        color    = "black" if value < treshold else "red"
        self.set_stat("QBER [%]", value, color=color)

    def update_gui(self):
        result = latest_result["value"]
        if result is None:
            return

        hist = result["histograms"]
        self.hist_curve_hd.setData(hist["bins"], hist["HD"], stepMode="center")
        self.hist_curve_vd.setData(hist["bins"], hist["VA"], stepMode="center")

        stats = result['stats']
        if stats is None:
            return
        
        tvals = [
            stats['D1_timebins'][0],
            stats['D1_timebins'][1],
            stats['D2_timebins'][0],
            stats['D2_timebins'][1],
        ]

        y_top = max(
            np.max(hist['HD']),
            np.max(hist['VA'])
        ) * 1.05

        y_offsets = [1.05, 1.05, 1.12, 1.12]

        for (line, label), x, yoff in zip(self.hist_markers, tvals, y_offsets):
            if not np.isfinite(x):
                line.hide()
                label.hide()
            else:
                line.show()
                label.show()

            line.setPos(x)
            label.setText(f"{x*1e9:.2f} ns")
            label.setPos(x, y_top * yoff)

        self.tomography = stats["tomography"]
        self.matrix_img.setImage(
            np.flipud(self.tomography),
            pos=(0, 0),
            scale=(1, 1),
            autoLevels=False
        )

        self.update_tomography_labels()

        sf = self.stat_fields
        sf["Elapsed Time [s]"].setText(f"{result['time']:.3f}")
        sf["Repetition Rate [Hz]"].setText(f"{stats['repetition_rate']:.3f}")
        sf["System Delay [s]"].setText(f"{stats['delay']:.3e}")
        sf["Loss [dB]"].setText(f"{stats['loss']:.3f}")
        sf["Channel Length [km]"].setText(f"{stats['ch_length']:.3f}")
        sf["D1 Afterpulse Prob"].setText(f"{stats['D1_apulse_prob']:.3f}")
        sf["D2 Afterpulse Prob"].setText(f"{stats['D2_apulse_prob']:.3f}")
        sf["Bob Z Probability"].setText(f"{stats['bob_zprob']:.3f}")
        sf["Fidelity [%]"].setText(f"{stats['fidelity']:.3f}")
        self.select_stat_color(stats)
    