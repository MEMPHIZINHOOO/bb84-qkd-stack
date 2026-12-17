import threading
import sys
from PyQt5.QtWidgets import QApplication

from models.acquisition import acquisition_loop
from models.analysis    import analysis_loop
from models.gui         import LiveWindow
from models.state       import stop_event
from models.config      import GUI_UPDATE_INTERVAL

def main():
    acq_thread = threading.Thread(
        target=acquisition_loop, daemon=True
    )
    ana_thread = threading.Thread(
        target=analysis_loop, daemon=True
    )

    acq_thread.start()
    ana_thread.start()

    app = QApplication(sys.argv)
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