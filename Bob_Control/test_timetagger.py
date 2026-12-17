
import threading
import sys
import time as t

import numpy as np
from scipy.signal import find_peaks

from PyQt5.QtWidgets import QApplication, QMainWindow, QWidget, QGridLayout, QLabel
from PyQt5.QtCore    import QTimer, Qt
from PyQt5.QtGui     import QFont
import pyqtgraph as pg

from models.acquisition import acquisition_loop
from models.state       import data_buffer, buffer_lock, stop_event, latest_result
from models.config      import (
    N_POINTS, ANALYSIS_INTERVAL, GUI_UPDATE_INTERVAL,
    RF_CHANNEL, D1_CHANNEL, D2_CHANNEL
)

HIST_BINS = np.arange(0, 100e-9, 1e-10)


def timebin_2D_peaks(ch_data, stmp_data):
    deltas_hd = []
    deltas_va = []

    data_size = len(ch_data)

    index = 0
    while index < data_size and ch_data[index] != RF_CHANNEL:
        index += 1

    if index >= data_size:
        empty = np.zeros(len(HIST_BINS) - 1, dtype=np.int64)
        return np.array([]), np.array([]), {"HD": empty, "VA": empty, "bins": HIST_BINS}

    time_ref = stmp_data[index]

    for i in range(index + 1, data_size):
        ch = ch_data[i]
        if ch == RF_CHANNEL:
            time_ref = stmp_data[i]
        elif ch == D1_CHANNEL:
            deltas_hd.append(stmp_data[i] - time_ref)
        elif ch == D2_CHANNEL:
            deltas_va.append(stmp_data[i] - time_ref)

    histograms = {"bins": HIST_BINS}
    ch_peaks   = {}

    for key, deltas in (("HD", deltas_hd), ("VA", deltas_va)):
        arr = np.asarray(deltas)
        if arr.size == 0:
            histograms[key] = np.zeros(len(HIST_BINS) - 1, dtype=np.int64)
            ch_peaks[key]   = np.array([])
            continue

        counts, _ = np.histogram(arr, bins=HIST_BINS)
        histograms[key] = counts

        peaks, _ = find_peaks(counts, distance=100)
        if len(peaks) >= 2:
            top2 = np.argsort(counts[peaks])[-2:][::-1]
            ch_peaks[key] = np.sort(HIST_BINS[peaks[top2]])
        elif len(peaks) == 1:
            ch_peaks[key] = HIST_BINS[peaks]
        else:
            ch_peaks[key] = np.array([])

    return ch_peaks["HD"], ch_peaks["VA"], histograms


def analyze_data(stmp_data, ch_data):

    hd_peaks, va_peaks, histograms = timebin_2D_peaks(ch_data, stmp_data)

    return {
        "time"      : stmp_data[-1],
        "histograms": histograms,
        "hd_peaks"  : hd_peaks,
        "va_peaks"  : va_peaks,
    }


def analysis_loop():
    last_run = 0.0

    while not stop_event.is_set():
        now = t.time()
        if now - last_run < ANALYSIS_INTERVAL:
            t.sleep(0.005)
            continue

        with buffer_lock:
            if len(data_buffer) < N_POINTS:
                t.sleep(0.01)
                continue
            snapshot = list(data_buffer)

        stmp_data, ch_data = zip(*snapshot)
        stmp_data = np.array(stmp_data, dtype=np.float64) * 1e-12
        ch_data   = np.array(ch_data,   dtype=np.int32)

        result = analyze_data(stmp_data, ch_data)
        latest_result["value"] = result
        last_run = now


COLOR_D1 = (100, 180, 255)
COLOR_D2 = (255, 110, 110)


class LiveWindow(QMainWindow):
    def __init__(self, update_interval):
        super().__init__()
        self.setWindowTitle("TimeTagger — Histogramas Live")
        self.resize(1100, 680)

        central = QWidget()
        self.setCentralWidget(central)
        layout  = QGridLayout(central)
        layout.setSpacing(6)

        self.d1_plot  = self._make_plot("Detector 1 (D1) — Histograma")
        self.d1_curve = self.d1_plot.plot(
            stepMode="center",
            pen=pg.mkPen(COLOR_D1, width=2),
            fillLevel=0,
            brush=pg.mkBrush(*COLOR_D1, 40),
        )
        self.d1_markers = self._add_markers(self.d1_plot, COLOR_D1)
        layout.addWidget(self.d1_plot, 0, 0)

        self.d2_plot  = self._make_plot("Detector 2 (D2) — Histograma")
        self.d2_curve = self.d2_plot.plot(
            stepMode="center",
            pen=pg.mkPen(COLOR_D2, width=2),
            fillLevel=0,
            brush=pg.mkBrush(*COLOR_D2, 40),
        )
        self.d2_markers = self._add_markers(self.d2_plot, COLOR_D2)
        layout.addWidget(self.d2_plot, 0, 1)

        self.comb_plot = self._make_plot("D1 + D2 — Combinado")
        self.comb_plot.addLegend(offset=(10, 10))
        self.comb_d1 = self.comb_plot.plot(
            stepMode="center", pen=pg.mkPen(COLOR_D1, width=2), name="D1"
        )
        self.comb_d2 = self.comb_plot.plot(
            stepMode="center", pen=pg.mkPen(COLOR_D2, width=2), name="D2"
        )
        layout.addWidget(self.comb_plot, 1, 0, 1, 2)

        self.status = QLabel("A aguardar dados do TimeTagger…")
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setFont(QFont("Monospace", 10))
        self.status.setStyleSheet("padding: 4px; background:#f5f5f5; border-radius:4px;")
        layout.addWidget(self.status, 2, 0, 1, 2)

        self.timer = QTimer()
        self.timer.timeout.connect(self.update_gui)
        self.timer.start(update_interval)

    def _make_plot(self, title):
        p = pg.PlotWidget(title=f"<b>{title}</b>")
        p.setLabel("bottom", "Tempo após RF", units="s")
        p.setLabel("left",   "Contagens")
        p.showGrid(x=True, y=True, alpha=0.2)
        p.getAxis("bottom").enableAutoSIPrefix(True)
        return p

    def _add_markers(self, plot, color, n=2):
        markers = []
        for _ in range(n):
            line = pg.InfiniteLine(
                angle=90, movable=False,
                pen=pg.mkPen(color, width=1, style=Qt.DashLine)
            )
            label = pg.TextItem(color=color, anchor=(0.5, 1.0))
            label.setZValue(10)
            plot.addItem(line)
            plot.addItem(label)
            markers.append((line, label))
        return markers

    def _update_markers(self, markers, peaks, counts):
        y_top = float(counts.max()) * 1.12 if counts is not None and counts.size else 1.0
        for i, (line, label) in enumerate(markers):
            if i < len(peaks) and np.isfinite(peaks[i]):
                x = float(peaks[i])
                line.setPos(x);  line.show()
                label.setText(f"{x * 1e9:.2f} ns")
                label.setPos(x, y_top);  label.show()
            else:
                line.hide();  label.hide()

    def update_gui(self):
        with buffer_lock:
            buf = len(data_buffer)

        result = latest_result["value"]

        if result is None:
            pct = int(100 * buf / N_POINTS)
            self.status.setText(
                f"A preencher buffer…  {buf:,} / {N_POINTS:,}  ({pct} %)"
            )
            return

        hist = result["histograms"]
        bins = hist["bins"]
        hd   = hist["HD"]
        va   = hist["VA"]

        self.d1_curve.setData(bins, hd)
        self.d2_curve.setData(bins, va)
        self.comb_d1.setData(bins, hd)
        self.comb_d2.setData(bins, va)

        self._update_markers(self.d1_markers, result["hd_peaks"], hd)
        self._update_markers(self.d2_markers, result["va_peaks"], va)

        hd_str = ", ".join(f"{p*1e9:.2f} ns" for p in result["hd_peaks"]) or "—"
        va_str = ", ".join(f"{p*1e9:.2f} ns" for p in result["va_peaks"]) or "—"
        self.status.setText(
            f"t = {result['time']:.4f} s  │  "
            f"D1 picos: [{hd_str}]  │  "
            f"D2 picos: [{va_str}]  │  "
            f"Buffer: {buf:,} amostras"
        )


def main():
    acq_thread = threading.Thread(target=acquisition_loop, daemon=True)
    ana_thread = threading.Thread(target=analysis_loop,    daemon=True)

    acq_thread.start()
    ana_thread.start()

    app    = QApplication(sys.argv)
    window = LiveWindow(GUI_UPDATE_INTERVAL)
    window.show()

    try:
        sys.exit(app.exec_())
    finally:
        stop_event.set()
        acq_thread.join(timeout=1)
        ana_thread.join(timeout=1)


if __name__ == "__main__":
    main()