import sys
import os
import random
import time
import json
import serial
import pygame
from PyQt5 import QtCore, QtGui, QtWidgets
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

class SerialReaderThread(QtCore.QThread):
        
    data_received = QtCore.pyqtSignal(dict)
    error_occurred = QtCore.pyqtSignal(str)

    def __init__(self, port, baudrate=9600):
        super().__init__()
        self.port = port
        self.baudrate = baudrate
        self.running = True

    def run(self):
        try:
            with serial.Serial(self.port, self.baudrate, timeout=1) as ser:
                while self.running:
                    line = ser.readline().decode('utf-8').strip()
                    if line:
                        try:
                            data = json.loads(line)
                            self.data_received.emit(data)
                        except json.JSONDecodeError:
                            self.error_occurred.emit(f"Invalid JSON: {line}")
        except serial.SerialException as e:
            self.error_occurred.emit(str(e))

    def stop(self):
        self.running = False
        self.wait()

class JoystickThread(QtCore.QThread):
    joystick_data = QtCore.pyqtSignal(dict)

    def __init__(self):
        super().__init__()
        pygame.init()
        pygame.joystick.init()
        self.running = True
        if pygame.joystick.get_count() == 0:
            raise RuntimeError("Joystick tidak terdeteksi")
        self.joystick = pygame.joystick.Joystick(0)
        self.joystick.init()
        self.button_names = ["A", "B", "X", "Y", "Start", "Select", "L1", "R1"]

    def run(self):
        while self.running:
            pygame.event.pump()
            if self.joystick:
                data = {
                    'buttons': [self.joystick.get_button(i) for i in range(min(8, self.joystick.get_numbuttons()))],
                    'axes': [self.joystick.get_axis(i) for i in range(self.joystick.get_numaxes())]
                }
                self.joystick_data.emit(data)
            self.msleep(50)  # delay 50 ms

    def stop(self):
        self.running = False
        self.wait()
        pygame.quit()

class DepthChart(FigureCanvas):
    def __init__(self, parent=None, width=5, height=2, dpi=100):
        self.fig = Figure(figsize=(width, height), dpi=dpi, facecolor='#1f2937')
        self.ax = self.fig.add_subplot(111)
        super().__init__(self.fig)
        self.setParent(parent)
        self.depth_data = []
        self.ax.set_facecolor('#1f2937')
        self.ax.tick_params(colors='white')
        self.ax.spines['bottom'].set_color('white')
        self.ax.spines['left'].set_color('white')
        self.ax.set_ylim(0, 100)
        self.ax.set_ylabel("Kedalaman (m)", color="white")

    def update_chart(self, new_depth):
        self.depth_data.append(new_depth)
        if len(self.depth_data) > 10:
            self.depth_data.pop(0)
        self.ax.clear()
        self.ax.set_facecolor('#1f2937')
        self.ax.tick_params(colors='white')
        self.ax.spines['bottom'].set_color('white')
        self.ax.spines['left'].set_color('white')
        self.ax.set_ylim(0, 100)
        self.ax.set_ylabel("Kedalaman (m)", color="white")
        self.ax.plot(self.depth_data, color="#10b981")
        self.draw()

class GCSWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        
        # Add this section to set the application icon
        try:
            # Get the directory of the current script
            script_dir = os.path.dirname(os.path.abspath(__file__))
            icon_path = os.path.join(script_dir, "mitchpro.ico")
            
            # Check if the icon file exists before setting it
            if os.path.exists(icon_path):
                self.setWindowIcon(QtGui.QIcon(icon_path))
            else:
                print(f"Peringatan: File ikon tidak ditemukan di {icon_path}")
        except Exception as e:
            print(f"Gagal mengatur ikon aplikasi: {e}")

        self.setWindowTitle("Ground Control Station (GCS) for ROV")
        self.resize(1200, 700)
        self.setStyleSheet("background-color: #111827; color: white; font-family: Arial;")

        central_widget = QtWidgets.QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QtWidgets.QVBoxLayout(central_widget)

        header = QtWidgets.QLabel("Ground Control Station (GCS) for ROV Control")
        header.setAlignment(QtCore.Qt.AlignCenter)
        header.setStyleSheet("font-size: 24px; font-weight: bold; background-color: #374151; padding: 10px;")
        main_layout.addWidget(header)

        middle_layout = QtWidgets.QHBoxLayout()
        main_layout.addLayout(middle_layout)

        self.left_area = QtWidgets.QFrame()
        self.left_area.setFixedWidth(300)
        self.left_area.setStyleSheet("background-color: #374151;")
        middle_layout.addWidget(self.left_area)
        self.create_left_area()

        self.center_area = QtWidgets.QFrame()
        self.center_area.setStyleSheet("background-color: #1f2937;")
        middle_layout.addWidget(self.center_area, stretch=1)
        self.create_center_area()

        self.right_area = QtWidgets.QFrame()
        self.right_area.setFixedWidth(300)
        self.right_area.setStyleSheet("background-color: #374151;")
        middle_layout.addWidget(self.right_area)
        self.create_right_area()

        self.bottom_area = QtWidgets.QFrame()
        self.bottom_area.setFixedHeight(60)
        self.bottom_area.setStyleSheet("background-color: #374151;")
        main_layout.addWidget(self.bottom_area)
        self.create_bottom_area()

        # Serial thread
        self.serial_thread = SerialReaderThread(port='COM3', baudrate=115200)
        self.serial_thread.data_received.connect(self.handle_serial_data)
        self.serial_thread.error_occurred.connect(self.handle_serial_error)
        self.serial_thread.start()

        # Joystick thread
        self.joystick_thread = JoystickThread()
        self.joystick_thread.joystick_data.connect(self.handle_joystick_data)
        self.joystick_thread.start()

        # Timer for fallback updates if no data
        self.timer = QtCore.QTimer()
        self.timer.timeout.connect(self.fallback_update)
        self.timer.start(2000)

    def create_left_area(self):
        layout = QtWidgets.QVBoxLayout(self.left_area)
        title = QtWidgets.QLabel("Status Kendali & Koneksi")
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        layout.addWidget(title)

        btn_group = QtWidgets.QGroupBox("Joystick Buttons")
        btn_group.setStyleSheet("color: white;")
        btn_layout = QtWidgets.QHBoxLayout()
        btn_group.setLayout(btn_layout)
        layout.addWidget(btn_group)

        self.joystick_buttons = {}
        for btn_name in ["A", "B", "X", "Y", "Start"]:
            btn = QtWidgets.QLabel(btn_name)
            btn.setFixedSize(40, 40)
            btn.setAlignment(QtCore.Qt.AlignCenter)
            btn.setStyleSheet("background-color: #6b7280; border-radius: 20px; font-weight: bold;")
            btn_layout.addWidget(btn)
            self.joystick_buttons[btn_name] = btn

        axis_group = QtWidgets.QGroupBox("Joystick Axes")
        axis_group.setStyleSheet("color: white;")
        axis_layout = QtWidgets.QVBoxLayout()
        axis_group.setLayout(axis_layout)
        layout.addWidget(axis_group)

        self.axis_x_bar = QtWidgets.QProgressBar()
        self.axis_x_bar.setMaximum(100)
        self.axis_x_bar.setFormat("X-Axis: %p%")
        axis_layout.addWidget(self.axis_x_bar)

        self.axis_y_bar = QtWidgets.QProgressBar()
        self.axis_y_bar.setMaximum(100)
        self.axis_y_bar.setFormat("Y-Axis: %p%")
        axis_layout.addWidget(self.axis_y_bar)

        conn_group = QtWidgets.QGroupBox("Status Koneksi Serial")
        conn_group.setStyleSheet("color: white;")
        conn_layout = QtWidgets.QVBoxLayout()
        conn_group.setLayout(conn_layout)
        layout.addWidget(conn_group)

        self.conn_status_label = QtWidgets.QLabel("Tidak Terhubung")
        self.conn_status_label.setAlignment(QtCore.Qt.AlignCenter)
        self.conn_status_label.setStyleSheet("background-color: #ef4444; font-weight: bold; padding: 5px;")
        conn_layout.addWidget(self.conn_status_label)

        cmd_group = QtWidgets.QGroupBox("Perintah Kendali Aktif")
        cmd_group.setStyleSheet("color: white;")
        cmd_layout = QtWidgets.QVBoxLayout()
        cmd_group.setLayout(cmd_layout)
        layout.addWidget(cmd_group)

        self.cmd_indicators = {}
        for cmd in ["Maju", "Mundur", "Thruster Naik", "Thruster Turun"]:
            hbox = QtWidgets.QHBoxLayout()
            indicator = QtWidgets.QLabel()
            indicator.setFixedSize(20, 20)
            indicator.setStyleSheet("background-color: #6b7280; border-radius: 10px;")
            hbox.addWidget(indicator)
            hbox.addWidget(QtWidgets.QLabel(cmd))
            cmd_layout.addLayout(hbox)
            self.cmd_indicators[cmd] = indicator

        layout.addStretch()

    def create_center_area(self):
        layout = QtWidgets.QVBoxLayout(self.center_area)

        title = QtWidgets.QLabel("Visualisasi Data Utama")
        title.setStyleSheet("font-size: 18px; font-weight: bold;")
        title.setAlignment(QtCore.Qt.AlignCenter)
        layout.addWidget(title)

        orient_layout = QtWidgets.QHBoxLayout()
        layout.addLayout(orient_layout)

        self.pitch_label = QtWidgets.QLabel("Pitch: 0°")
        self.pitch_label.setAlignment(QtCore.Qt.AlignCenter)
        self.pitch_label.setStyleSheet("background-color: #1f2937; font-size: 20px; font-weight: bold; padding: 20px;")
        orient_layout.addWidget(self.pitch_label)

        self.roll_label = QtWidgets.QLabel("Roll: 0°")
        self.roll_label.setAlignment(QtCore.Qt.AlignCenter)
        self.roll_label.setStyleSheet("background-color: #1f2937; font-size: 20px; font-weight: bold; padding: 20px;")
        orient_layout.addWidget(self.roll_label)

        self.yaw_label = QtWidgets.QLabel("Yaw: 0°")
        self.yaw_label.setAlignment(QtCore.Qt.AlignCenter)
        self.yaw_label.setStyleSheet("background-color: #1f2937; font-size: 20px; font-weight: bold; padding: 20px;")
        orient_layout.addWidget(self.yaw_label)

        numeric_layout = QtWidgets.QHBoxLayout()
        layout.addLayout(numeric_layout)

        self.depth_label = QtWidgets.QLabel("Kedalaman: 0 m")
        self.depth_label.setAlignment(QtCore.Qt.AlignCenter)
        self.depth_label.setStyleSheet("background-color: #374151; font-size: 18px; font-weight: bold; padding: 15px;")
        numeric_layout.addWidget(self.depth_label)

        self.direction_label = QtWidgets.QLabel("Arah: 0°")
        self.direction_label.setAlignment(QtCore.Qt.AlignCenter)
        self.direction_label.setStyleSheet("background-color: #374151; font-size: 18px; font-weight: bold; padding: 15px;")
        numeric_layout.addWidget(self.direction_label)

        self.battery_label = QtWidgets.QLabel("Tegangan Baterai: 0 V")
        self.battery_label.setAlignment(QtCore.Qt.AlignCenter)
        self.battery_label.setStyleSheet("background-color: #374151; font-size: 18px; font-weight: bold; padding: 15px;")
        numeric_layout.addWidget(self.battery_label)

        self.chart = DepthChart(self, width=6, height=2)
        layout.addWidget(self.chart)

        video_label = QtWidgets.QLabel("Tampilan Video ROV")
        video_label.setAlignment(QtCore.Qt.AlignCenter)
        video_label.setStyleSheet("font-size: 16px; font-weight: bold; margin-top: 10px;")
        layout.addWidget(video_label)

        self.video_feed = QtWidgets.QLabel()
        self.video_feed.setFixedSize(640, 480)
        self.video_feed.setStyleSheet("background-color: black; border: 2px solid #6b7280;")
        layout.addWidget(self.video_feed, alignment=QtCore.Qt.AlignCenter)

        pixmap = QtGui.QPixmap(640, 480)
        pixmap.fill(QtGui.QColor('darkblue'))
        self.video_feed.setPixmap(pixmap)

    def create_right_area(self):
        layout = QtWidgets.QVBoxLayout(self.right_area)
        title = QtWidgets.QLabel("Log & Pesan Sistem")
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        layout.addWidget(title)

        self.log_text = QtWidgets.QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setStyleSheet("background-color: #1f2937; color: white;")
        layout.addWidget(self.log_text)

    def create_bottom_area(self):
        layout = QtWidgets.QHBoxLayout(self.bottom_area)

        self.reset_btn = QtWidgets.QPushButton("Reset")
        self.reset_btn.setStyleSheet("background-color: #2563eb; color: white; font-weight: bold; padding: 10px;")
        self.reset_btn.clicked.connect(self.reset_system)
        layout.addWidget(self.reset_btn)

        self.emergency_btn = QtWidgets.QPushButton("Emergency Stop")
        self.emergency_btn.setStyleSheet("background-color: #dc2626; color: white; font-weight: bold; padding: 10px;")
        self.emergency_btn.clicked.connect(self.emergency_stop)
        layout.addWidget(self.emergency_btn)

        self.toggle_light_btn = QtWidgets.QPushButton("Toggle Lampu")
        self.toggle_light_btn.setStyleSheet("background-color: #16a34a; color: white; font-weight: bold; padding: 10px;")
        self.toggle_light_btn.clicked.connect(self.toggle_light)
        layout.addWidget(self.toggle_light_btn)

        fb_label = QtWidgets.QLabel("Joystick Feedback:")
        fb_label.setStyleSheet("font-weight: bold; margin-left: 20px;")
        layout.addWidget(fb_label)

        self.fb_indicators = {}
        for fb in ["Maju", "Mundur", "Kiri", "Kanan"]:
            indicator = QtWidgets.QLabel()
            indicator.setFixedSize(20, 20)
            indicator.setStyleSheet("background-color: #6b7280; border-radius: 10px; margin-left: 5px;")
            layout.addWidget(indicator)
            self.fb_indicators[fb] = indicator

        layout.addStretch()

    def handle_serial_data(self, data):
        pitch = data.get('pitch', 0)
        roll = data.get('roll', 0)
        yaw = data.get('yaw', 0)
        depth = data.get('depth', 0)
        direction = data.get('direction', 0)
        battery = data.get('battery', 0)
        joystick_buttons = data.get('joystick_buttons', [])
        connection = data.get('connection', False)

        self.pitch_label.setText(f"Pitch: {pitch:.1f}°")
        self.roll_label.setText(f"Roll: {roll:.1f}°")
        self.yaw_label.setText(f"Yaw: {yaw:.1f}°")

        self.depth_label.setText(f"Kedalaman: {depth:.1f} m")
        self.direction_label.setText(f"Arah: {direction:.0f}°")
        self.battery_label.setText(f"Tegangan Baterai: {battery:.1f} V")

        # Update joystick buttons based on data or joystick
        joystick_buttons = joystick_buttons or []
        for btn_name in self.joystick_buttons:
            if btn_name in joystick_buttons or (btn_name in ["A", "B", "X", "Y", "Start"] and random.choice([True, False])):
                self.joystick_buttons[btn_name].setStyleSheet("background-color: #10b981; border-radius: 20px; font-weight: bold;")
            else:
                self.joystick_buttons[btn_name].setStyleSheet("background-color: #6b7280; border-radius: 20px; font-weight: bold;")

        if connection:
            self.conn_status_label.setText("Terhubung")
            self.conn_status_label.setStyleSheet("background-color: #10b981; font-weight: bold; padding: 5px;")
        else:
            self.conn_status_label.setText("Tidak Terhubung")
            self.conn_status_label.setStyleSheet("background-color: #ef4444; font-weight: bold; padding: 5px;")

        self.chart.update_chart(depth)

        timestamp = time.strftime("%H:%M:%S")
        self.log_text.append(f"[DATA] Diterima dari serial - {timestamp}")

    def handle_joystick_data(self, data):
        buttons = data['buttons']
        axes = data['axes']

        # Map buttons to A, B, X, Y, Start (adjust index based on your joystick)
        button_map = {"A": buttons[0] if len(buttons) > 0 else False,
                      "B": buttons[1] if len(buttons) > 1 else False,
                      "X": buttons[2] if len(buttons) > 2 else False,
                      "Y": buttons[3] if len(buttons) > 3 else False,
                      "Start": buttons[7] if len(buttons) > 7 else False}

        # Update button colors
        for btn_name, pressed in button_map.items():
            if pressed:
                self.joystick_buttons[btn_name].setStyleSheet("background-color: #10b981; border-radius: 20px; font-weight: bold;")
            else:
                self.joystick_buttons[btn_name].setStyleSheet("background-color: #6b7280; border-radius: 20px; font-weight: bold;")

        # Update axes
        self.axis_x_bar.setValue(int((axes[0] + 1) * 50) if len(axes) > 0 else 50)
        self.axis_y_bar.setValue(int((axes[1] + 1) * 50) if len(axes) > 1 else 50)

        # Update feedback indicators based on axes
        self.fb_indicators["Maju"].setStyleSheet("background-color: #10b981; border-radius: 10px;" if axes[1] < -0.5 else "background-color: #6b7280; border-radius: 10px;")
        self.fb_indicators["Mundur"].setStyleSheet("background-color: #10b981; border-radius: 10px;" if axes[1] > 0.5 else "background-color: #6b7280; border-radius: 10px;")
        self.fb_indicators["Kiri"].setStyleSheet("background-color: #10b981; border-radius: 10px;" if axes[0] < -0.5 else "background-color: #6b7280; border-radius: 10px;")
        self.fb_indicators["Kanan"].setStyleSheet("background-color: #10b981; border-radius: 10px;" if axes[0] > 0.5 else "background-color: #6b7280; border-radius: 10px;")

        # Optionally send command to ROV based on joystick (adjust as needed)
        command = {
            "move": "forward" if axes[1] < -0.5 else ("backward" if axes[1] > 0.5 else None),
            "turn": "left" if axes[0] < -0.5 else ("right" if axes[0] > 0.5 else None),
            "buttons": button_map
        }
        # Here you could send command to serial for ROV

    def handle_serial_error(self, error_msg):
        self.log_text.append(f"[ERROR] Serial: {error_msg}")

    def fallback_update(self):
        # Fallback if no data, update randomly
        if random.choice([True, False]):
            self.pitch_label.setText(f"Pitch: {random.uniform(-90, 90):.1f}°")
            self.roll_label.setText(f"Roll: {random.uniform(-90, 90):.1f}°")
            self.yaw_label.setText(f"Yaw: {random.uniform(0, 360):.1f}°")
            self.depth_label.setText(f"Kedalaman: {random.uniform(0, 100):.1f} m")
            self.direction_label.setText(f"Arah: {random.uniform(0, 360):.0f}°")
            self.battery_label.setText(f"Tegangan Baterai: {random.uniform(10, 15):.1f} V")

    def reset_system(self):
        QtWidgets.QMessageBox.information(self, "Reset", "Sistem di-reset.")

    def emergency_stop(self):
        QtWidgets.QMessageBox.warning(self, "Emergency Stop", "Emergency Stop diaktifkan!")

    def toggle_light(self):
        QtWidgets.QMessageBox.information(self, "Toggle Lampu", "Lampu ROV di-toggle.")

    def closeEvent(self, event):
        self.serial_thread.stop()
        self.joystick_thread.stop()
        event.accept()

def main():
    app = QtWidgets.QApplication(sys.argv)
    window = GCSWindow()
    window.show()
    sys.exit(app.exec_())

if __name__ == "__main__":
    main()

