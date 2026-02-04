import sys
import os
import random
import time
import json
import serial
import pygame
import cv2  # Diimpor untuk video
import numpy as np # Diimpor untuk video
from PyQt5 import QtCore, QtGui, QtWidgets
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from serial.tools import list_ports # Diimpor untuk mendeteksi port

# === THREAD UNTUK MEMBACA DATA SERIAL ===
class SerialReaderThread(QtCore.QThread):
    data_received = QtCore.pyqtSignal(dict)
    error_occurred = QtCore.pyqtSignal(str)

    def __init__(self, serial_instance):
        super().__init__()
        self.ser = serial_instance
        self.running = True

    def run(self):
        while self.running and self.ser.is_open:
            try:
                line = self.ser.readline().decode('utf-8').strip()
                if line:
                    try:
                        data = json.loads(line)
                        self.data_received.emit(data)
                    except json.JSONDecodeError:
                        self.error_occurred.emit(f"Invalid JSON: {line}")
            except serial.SerialException as e:
                self.error_occurred.emit(str(e))
                break # Keluar dari loop jika ada error serial

    def stop(self):
        self.running = False
        self.wait()

# === THREAD UNTUK MEMBACA JOYSTICK ===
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

# === THREAD UNTUK STREAMING VIDEO ===
class VideoThread(QtCore.QThread):
    change_pixmap_signal = QtCore.pyqtSignal(np.ndarray)

    def __init__(self):
        super().__init__()
        self.running = True

    def run(self):
        # Ganti 0 dengan alamat stream video RTSP jika perlu
        cap = cv2.VideoCapture(0)
        while self.running:
            ret, cv_img = cap.read()
            if ret:
                self.change_pixmap_signal.emit(cv_img)
            self.msleep(30) # Sekitar 30 FPS
        cap.release()

    def stop(self):
        self.running = False
        self.wait()

# === WIDGET GRAFIK KEDALAMAN ===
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

# === JENDELA UTAMA GCS ===
class GCSWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        
        # Pengaturan ikon aplikasi
        try:
            script_dir = os.path.dirname(os.path.abspath(__file__))
            icon_path = os.path.join(script_dir, "icon.ico")
            if os.path.exists(icon_path):
                self.setWindowIcon(QtGui.QIcon(icon_path))
            else:
                print(f"Peringatan: File ikon tidak ditemukan di {icon_path}")
        except Exception as e:
            print(f"Gagal mengatur ikon aplikasi: {e}")

        self.setWindowTitle("GCS for ROV")
        self.resize(1200, 800) # Ukuran diperbesar untuk video
        self.setStyleSheet("background-color: #111827; color: white; font-family: Arial;")

        central_widget = QtWidgets.QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QtWidgets.QVBoxLayout(central_widget)

        # Header
        header = QtWidgets.QLabel("Ground Control Station for ROV Control")
        header.setAlignment(QtCore.Qt.AlignCenter)
        header.setStyleSheet("font-size: 24px; font-weight: bold; background-color: #374151; padding: 10px;")
        main_layout.addWidget(header)

        middle_layout = QtWidgets.QHBoxLayout()
        main_layout.addLayout(middle_layout)

        # Area Kiri (Kontrol)
        self.left_area = QtWidgets.QFrame()
        self.left_area.setFixedWidth(300)
        self.left_area.setStyleSheet("background-color: #374151;")
        middle_layout.addWidget(self.left_area)
        self.create_left_area()

        # Area Tengah (Visualisasi)
        self.center_area = QtWidgets.QFrame()
        self.center_area.setStyleSheet("background-color: #1f2937;")
        middle_layout.addWidget(self.center_area, stretch=1)
        self.create_center_area()

        # Area Kanan (Log)
        self.right_area = QtWidgets.QFrame()
        self.right_area.setFixedWidth(300)
        self.right_area.setStyleSheet("background-color: #374151;")
        middle_layout.addWidget(self.right_area)
        self.create_right_area()

        # Area Bawah (Tombol Aksi)
        self.bottom_area = QtWidgets.QFrame()
        self.bottom_area.setFixedHeight(60)
        self.bottom_area.setStyleSheet("background-color: #374151;")
        main_layout.addWidget(self.bottom_area)
        self.create_bottom_area()
        
        # Inisialisasi thread dan koneksi
        self.serial_thread = None
        self.serial_connection = None
        self.populate_serial_ports()

        # Joystick thread
        try:
            self.joystick_thread = JoystickThread()
            self.joystick_thread.joystick_data.connect(self.handle_joystick_data)
            self.joystick_thread.start()
        except RuntimeError as e:
            self.log_text.append(f"[ERROR] Joystick: {e}")
            self.joystick_thread = None

        # Video thread
        self.video_thread = VideoThread()
        self.video_thread.change_pixmap_signal.connect(self.update_image)
        self.video_thread.start()

        # Timer untuk fallback jika tidak ada data
        self.timer = QtCore.QTimer()
        self.timer.timeout.connect(self.fallback_update)
        self.timer.start(2000)

    def create_left_area(self):
        layout = QtWidgets.QVBoxLayout(self.left_area)
        # ... (kode groupbox joystick sama seperti sebelumnya) ...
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
        
        # --- PEMBARUAN: KONEKSI SERIAL DINAMIS ---
        conn_group = QtWidgets.QGroupBox("Status Koneksi Serial")
        conn_group.setStyleSheet("color: white;")
        conn_layout = QtWidgets.QVBoxLayout()
        conn_group.setLayout(conn_layout)
        layout.addWidget(conn_group)

        self.port_combobox = QtWidgets.QComboBox()
        conn_layout.addWidget(self.port_combobox)
        
        conn_btn_layout = QtWidgets.QHBoxLayout()
        self.connect_btn = QtWidgets.QPushButton("Hubungkan")
        self.connect_btn.clicked.connect(self.toggle_serial_connection)
        self.refresh_ports_btn = QtWidgets.QPushButton("Refresh")
        self.refresh_ports_btn.clicked.connect(self.populate_serial_ports)
        conn_btn_layout.addWidget(self.connect_btn)
        conn_btn_layout.addWidget(self.refresh_ports_btn)
        conn_layout.addLayout(conn_btn_layout)

        self.conn_status_label = QtWidgets.QLabel("Tidak Terhubung")
        self.conn_status_label.setAlignment(QtCore.Qt.AlignCenter)
        self.conn_status_label.setStyleSheet("background-color: #ef4444; font-weight: bold; padding: 5px;")
        conn_layout.addWidget(self.conn_status_label)
        # --- AKHIR PEMBARUAN ---

        layout.addStretch()

    def create_center_area(self):
        layout = QtWidgets.QVBoxLayout(self.center_area)

        title = QtWidgets.QLabel("Visualisasi Data Utama")
        title.setStyleSheet("font-size: 18px; font-weight: bold;")
        title.setAlignment(QtCore.Qt.AlignCenter)
        layout.addWidget(title)

        orient_layout = QtWidgets.QHBoxLayout()
        layout.addLayout(orient_layout)
        self.pitch_label = QtWidgets.QLabel("Pitch: 0°"); orient_layout.addWidget(self.pitch_label)
        self.roll_label = QtWidgets.QLabel("Roll: 0°"); orient_layout.addWidget(self.roll_label)
        self.yaw_label = QtWidgets.QLabel("Yaw: 0°"); orient_layout.addWidget(self.yaw_label)

        numeric_layout = QtWidgets.QHBoxLayout()
        layout.addLayout(numeric_layout)
        self.depth_label = QtWidgets.QLabel("Kedalaman: 0 m"); numeric_layout.addWidget(self.depth_label)
        self.direction_label = QtWidgets.QLabel("Arah: 0°"); numeric_layout.addWidget(self.direction_label)
        self.battery_label = QtWidgets.QLabel("Baterai: 0 V"); numeric_layout.addWidget(self.battery_label)

        self.chart = DepthChart(self, width=6, height=2)
        layout.addWidget(self.chart)

        # --- PEMBARUAN: WIDGET VIDEO ---
        self.video_feed = QtWidgets.QLabel("Menunggu sinyal video...")
        self.video_feed.setMinimumSize(640, 480)
        self.video_feed.setAlignment(QtCore.Qt.AlignCenter)
        self.video_feed.setStyleSheet("background-color: black; border: 2px solid #6b7280; color: white;")
        layout.addWidget(self.video_feed, alignment=QtCore.Qt.AlignCenter)

    def create_right_area(self):
        # ... (sama seperti sebelumnya) ...
        layout = QtWidgets.QVBoxLayout(self.right_area)
        title = QtWidgets.QLabel("Log & Pesan Sistem")
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        layout.addWidget(title)

        self.log_text = QtWidgets.QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setStyleSheet("background-color: #1f2937; color: white;")
        layout.addWidget(self.log_text)
        
    def create_bottom_area(self):
        # ... (sama seperti sebelumnya) ...
        layout = QtWidgets.QHBoxLayout(self.bottom_area)

        self.reset_btn = QtWidgets.QPushButton("Reset"); layout.addWidget(self.reset_btn)
        self.emergency_btn = QtWidgets.QPushButton("Emergency Stop"); layout.addWidget(self.emergency_btn)
        self.toggle_light_btn = QtWidgets.QPushButton("Toggle Lampu"); layout.addWidget(self.toggle_light_btn)
        
        layout.addStretch()

    # --- FUNGSI BARU UNTUK KONEKSI ---
    def populate_serial_ports(self):
        self.port_combobox.clear()
        ports = list_ports.comports()
        for port in ports:
            self.port_combobox.addItem(port.device)
        self.log_text.append("[INFO] Daftar port serial diperbarui.")
    
    def toggle_serial_connection(self):
        if self.serial_connection is None: # Jika tidak terhubung, coba hubungkan
            port = self.port_combobox.currentText()
            if not port:
                QtWidgets.QMessageBox.warning(self, "Error", "Tidak ada port serial yang dipilih.")
                return
            try:
                self.serial_connection = serial.Serial(port, baudrate=115200, timeout=1)
                self.serial_thread = SerialReaderThread(self.serial_connection)
                self.serial_thread.data_received.connect(self.handle_serial_data)
                self.serial_thread.error_occurred.connect(self.handle_serial_error)
                self.serial_thread.start()

                self.connect_btn.setText("Putuskan")
                self.port_combobox.setEnabled(False)
                self.refresh_ports_btn.setEnabled(False)
                self.conn_status_label.setText(f"Terhubung ke {port}")
                self.conn_status_label.setStyleSheet("background-color: #10b981; font-weight: bold; padding: 5px;")
                self.log_text.append(f"[INFO] Berhasil terhubung ke {port}.")
            except serial.SerialException as e:
                self.handle_serial_error(str(e))
                self.serial_connection = None
        else: # Jika terhubung, putuskan
            if self.serial_thread:
                self.serial_thread.stop()
            if self.serial_connection:
                self.serial_connection.close()
            
            self.serial_connection = None
            self.serial_thread = None

            self.connect_btn.setText("Hubungkan")
            self.port_combobox.setEnabled(True)
            self.refresh_ports_btn.setEnabled(True)
            self.conn_status_label.setText("Tidak Terhubung")
            self.conn_status_label.setStyleSheet("background-color: #ef4444; font-weight: bold; padding: 5px;")
            self.log_text.append("[INFO] Koneksi serial diputuskan.")

    # --- FUNGSI BARU UNTUK MENGIRIM PERINTAH ---
    def send_serial_command(self, command_dict):
        if self.serial_connection and self.serial_connection.is_open:
            try:
                # Tambahkan karakter newline agar mudah dibaca oleh ROV
                json_command = json.dumps(command_dict) + '\n'
                self.serial_connection.write(json_command.encode('utf-8'))
            except serial.SerialException as e:
                self.handle_serial_error(f"Gagal mengirim data: {e}")

    @QtCore.pyqtSlot(np.ndarray)
    def update_image(self, cv_img):
        """Mengubah frame OpenCV menjadi QPixmap dan menampilkannya."""
        h, w, ch = cv_img.shape
        bytes_per_line = ch * w
        convert_to_Qt_format = QtGui.QImage(cv_img.data, w, h, bytes_per_line, QtGui.QImage.Format_RGB888).rgbSwapped()
        p = QtGui.QPixmap.fromImage(convert_to_Qt_format)
        self.video_feed.setPixmap(p.scaled(self.video_feed.size(), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))

    def handle_serial_data(self, data):
        # ... (sama seperti sebelumnya, namun tidak lagi mengurus status koneksi) ...
        self.pitch_label.setText(f"Pitch: {data.get('pitch', 0):.1f}°")
        self.roll_label.setText(f"Roll: {data.get('roll', 0):.1f}°")
        self.yaw_label.setText(f"Yaw: {data.get('yaw', 0):.1f}°")
        self.depth_label.setText(f"Kedalaman: {data.get('depth', 0):.1f} m")
        self.direction_label.setText(f"Arah: {data.get('direction', 0):.0f}°")
        self.battery_label.setText(f"Baterai: {data.get('battery', 0):.1f} V")
        self.chart.update_chart(data.get('depth', 0))

    def handle_joystick_data(self, data):
        buttons = data['buttons']
        axes = data['axes']

        # Map buttons
        button_map = {
            "A": buttons[0] if len(buttons) > 0 else 0,
            "B": buttons[1] if len(buttons) > 1 else 0,
            "X": buttons[2] if len(buttons) > 2 else 0,
            "Y": buttons[3] if len(buttons) > 3 else 0,
            "Start": buttons[7] if len(buttons) > 7 else 0,
        }

        # Update button colors
        for btn_name, pressed in button_map.items():
            if pressed:
                self.joystick_buttons[btn_name].setStyleSheet("background-color: #10b981; border-radius: 20px; font-weight: bold;")
            else:
                self.joystick_buttons[btn_name].setStyleSheet("background-color: #6b7280; border-radius: 20px; font-weight: bold;")

        # Update axes
        axis_x = axes[0] if len(axes) > 0 else 0.0
        axis_y = axes[1] if len(axes) > 1 else 0.0
        self.axis_x_bar.setValue(int((axis_x + 1) * 50))
        self.axis_y_bar.setValue(int((axis_y + 1) * 50))
        
        # --- PEMBARUAN: KIRIM PERINTAH JOYSTICK ---
        command_to_send = {
            "axes": [axis_x, axis_y],
            "buttons": button_map
        }
        self.send_serial_command(command_to_send)
        # --- AKHIR PEMBARUAN ---
        
    def handle_serial_error(self, error_msg):
        self.log_text.append(f"[ERROR] Serial: {error_msg}")
        if self.serial_connection: # Jika error terjadi saat terhubung, coba putuskan
            self.toggle_serial_connection()

    def fallback_update(self):
        # ... (sama seperti sebelumnya) ...
        pass # Nonaktifkan update acak agar tidak membingungkan

    def closeEvent(self, event):
        """Fungsi yang dijalankan saat aplikasi ditutup."""
        self.log_text.append("[INFO] Menutup aplikasi...")
        self.video_thread.stop()
        if self.joystick_thread:
            self.joystick_thread.stop()
        if self.serial_thread:
            self.serial_thread.stop()
        if self.serial_connection:
            self.serial_connection.close()
        event.accept()

def main():
    app = QtWidgets.QApplication(sys.argv)
    window = GCSWindow()
    window.show()
    sys.exit(app.exec_())

if __name__ == "__main__":
    main()