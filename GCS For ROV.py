import sys
import os
import ctypes
import math
import json
import serial
import pygame
import cv2
import trimesh
import numpy as np
import pyqtgraph.opengl as gl
from PyQt5.QtGui import QVector3D
from PyQt5 import QtCore, QtGui, QtWidgets
from serial.tools import list_ports

try:
    myappid = 'mitchpro.rov.gcs.v1' 
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
except Exception as e:
    print(f"Gagal memuat AppID: {e}")
# =============================================================================
# === WIDGET KUSTOM (Tidak ada perubahan) ===
# =============================================================================
class CompassGauge(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(150, 150)
        self.angle = 0
        
    def setValue(self, angle):
        self.angle = angle % 360
        self.update()
    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        side = min(self.width(), self.height())
        painter.setViewport((self.width() - side) // 2, (self.height() - side) // 2, side, side)
        painter.setWindow(-50, -50, 100, 100)
        painter.setPen(QtGui.QPen(QtCore.Qt.black, 2))
        painter.setBrush(QtGui.QBrush(QtGui.QColor(50, 50, 50)))
        painter.drawEllipse(-48, -48, 96, 96)
        font = painter.font(); font.setPixelSize(12); font.setBold(True); painter.setFont(font)
        painter.setPen(QtCore.Qt.white)
        painter.drawText(-5, -40, 10, 10, QtCore.Qt.AlignCenter, "N")
        painter.drawText(-5, 38, 10, 10, QtCore.Qt.AlignCenter, "S")
        painter.drawText(-45, -5, 10, 10, QtCore.Qt.AlignCenter, "W")
        painter.drawText(38, -5, 10, 10, QtCore.Qt.AlignCenter, "E")
        painter.setPen(QtGui.QPen(QtCore.Qt.white, 1))
        for i in range(0, 360, 10):
            painter.save(); painter.rotate(i)
            painter.drawLine(0, -48, 0, -44 if i % 30 != 0 else -40)
            painter.restore()
        painter.save(); painter.rotate(self.angle)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtGui.QColor(255, 0, 0)); painter.drawPolygon(QtCore.QPoint(0, -40), QtCore.QPoint(-5, -20), QtCore.QPoint(5, -20))
        painter.setBrush(QtGui.QColor(255, 255, 255)); painter.drawPolygon(QtCore.QPoint(0, 40), QtCore.QPoint(-5, 20), QtCore.QPoint(5, 20))
        painter.restore()
        painter.setBrush(QtGui.QColor(100, 100, 100)); painter.drawEllipse(-5, -5, 10, 10)

class HorizonGauge(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(150, 100)
        self.pitch = 0; self.roll = 0
    def setPitch(self, pitch): self.pitch = np.clip(pitch, -45, 45); self.update()
    def setRoll(self, roll): self.roll = np.clip(roll, -45, 45); self.update()
    def paintEvent(self, event):
        painter = QtGui.QPainter(self); painter.setRenderHint(QtGui.QPainter.Antialiasing)
        aspect_ratio = self.width() / self.height()
        painter.setViewport(0, 0, self.width(), self.height())
        painter.setWindow(int(-50 * aspect_ratio), -50, int(100 * aspect_ratio), 100)
        painter.save()
        path = QtGui.QPainterPath(); path.addRoundedRect(int(-50 * aspect_ratio), -50, int(100 * aspect_ratio), 100, 5, 5)
        painter.setClipPath(path)
        painter.rotate(self.roll)
        pitch_scaled = self.pitch * 1.5; sky_y = -100 - pitch_scaled; ground_y = 0 - pitch_scaled
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtGui.QColor(70, 130, 180)); painter.drawRect(int(-100 * aspect_ratio), int(sky_y), int(200 * aspect_ratio), 100)
        painter.setBrush(QtGui.QColor(139, 69, 19)); painter.drawRect(int(-100 * aspect_ratio), int(ground_y), int(200 * aspect_ratio), 100)
        painter.setPen(QtGui.QPen(QtCore.Qt.white, 2)); painter.drawLine(int(-100 * aspect_ratio), int(ground_y), int(100 * aspect_ratio), int(ground_y))
        painter.setPen(QtGui.QPen(QtCore.Qt.white, 1)); font = painter.font(); font.setPixelSize(8); painter.setFont(font)
        for i in range(-40, 41, 10):
            if i == 0: continue
            y_pos = -i * 1.5; painter.drawLine(-5, int(y_pos), 5, int(y_pos))
            painter.drawText(8, int(y_pos) - 5, 20, 10, QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, str(i))
            painter.drawText(-28, int(y_pos) - 5, 20, 10, QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, str(i))
        painter.restore()
        painter.setPen(QtGui.QPen(QtGui.QColor(255, 200, 0), 3)); painter.drawLine(-20, 0, -10, 0); painter.drawLine(10, 0, 20, 0); painter.drawLine(0, 0, 0, -10)
        painter.setPen(QtGui.QPen(QtGui.QColor(100, 100, 100), 2)); painter.setBrush(QtCore.Qt.NoBrush)
        painter.drawRoundedRect(int(-50 * aspect_ratio), -50, int(100 * aspect_ratio), 100, 5, 5)

class ROVIndicator(gl.GLViewWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(250, 220)
        self.setCameraPosition(distance=15, elevation=25, azimuth=45)
        self.setBackgroundColor(31, 41, 55) 
        
        grid = gl.GLGridItem()
        grid.scale(2, 2, 2)
        self.addItem(grid)

        try:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            file_name = "rov_3d.STL"
            stl_path = os.path.join(base_dir, file_name)

            if not os.path.exists(stl_path):
                print(f"[ERROR] File tidak ditemukan di: {stl_path}")
                return

            mesh_data = trimesh.load(stl_path)
            
            # 1. Centering: Pastikan titik putar ada di tengah ROV
            mesh_data.apply_translation(-mesh_data.centroid)
            
            # 2. Orientasi Statis: Atur agar moncong depan dan rata di atas
            # Putar X 90 derajat agar mendatar
            rot_x = trimesh.transformations.rotation_matrix(np.radians(0), [1, 0, 0])
            mesh_data.apply_transform(rot_x)
            
            # Putar Z 180 derajat agar menghadap ke depan grid
            rot_z = trimesh.transformations.rotation_matrix(np.radians(180), [0, 0, 1])
            mesh_data.apply_transform(rot_z)

            # 3. Skala Besar dan Mencolok (Kuning)
            max_size = np.max(mesh_data.extents)
            scale_factor = 12.0 / max_size 
            mesh_data.apply_scale(scale_factor)

            self.m_data = gl.MeshData(vertexes=mesh_data.vertices, faces=mesh_data.faces)
            self.rov_mesh = gl.GLMeshItem(
                meshdata=self.m_data, 
                smooth=True, 
                color=(1.0, 1.0, 0.0, 1.0), # Kuning cerah mitchpro
                shader='shaded'
            )
            
            self.addItem(self.rov_mesh)

        except Exception as e:
            print(f"[CRITICAL ERROR]: {e}")

    def update_orientation(self, roll, pitch, yaw):
        """Update rotasi dengan pemetaan sumbu tetap"""
        if hasattr(self, 'rov_mesh'):
            self.rov_mesh.resetTransform()
            
            # Rotasi Yaw (Kanan-Kiri Horizontal) - Sumbu Z
            self.rov_mesh.rotate(yaw, 0, 0, 1)   
            
            # Rotasi Pitch (Maju-Mundur / Angguk) - Sumbu Y
            # Jika gerakannya masih tertukar ke samping, ubah [0, 1, 0] menjadi [1, 0, 0]
            self.rov_mesh.rotate(pitch, 0, 1, 0) 
            
            # Rotasi Roll (Miring Samping) - Sumbu X
            # Jika gerakannya masih tertukar ke depan, ubah [1, 0, 0] menjadi [0, 1, 0]
            self.rov_mesh.rotate(roll, 1, 0, 0)
# =============================================================================
# === THREADS (JoystickThread diperbarui total) ===
# =============================================================================
class SerialReaderThread(QtCore.QThread):
    data_received = QtCore.pyqtSignal(dict); error_occurred = QtCore.pyqtSignal(str)
    def __init__(self, serial_instance): super().__init__(); self.ser = serial_instance; self.running = True
    def run(self):
        while self.running and self.ser.is_open:
            try:
                line = self.ser.readline().decode('utf-8').strip()
                if line:
                    try: 
                        # Coba mengurai sebagai JSON (untuk data sensor)
                        data = json.loads(line)
                        self.data_received.emit(data) # Kirim sebagai data terstruktur
                    except json.JSONDecodeError: 
                        # Jika gagal, anggap itu sebagai pesan teks/log dari ESP32
                        # Kirim ke log error untuk ditampilkan (atau bisa buat sinyal baru)
                        self.error_occurred.emit(f"Log Serial: {line}") # <--- PERUBAHAN DI SINI
            except (serial.SerialException, TypeError, ValueError) as e: 
                self.error_occurred.emit(str(e))
                break
    def stop(self): self.running = False; self.wait()

class JoystickThread(QtCore.QThread):
    joystick_data = QtCore.pyqtSignal(dict)
    joystick_connected = QtCore.pyqtSignal(bool)

    def __init__(self):
        super().__init__()
        self.running = True
        self.joystick = None
        self.buttons = []
        self.axes = []

    def run(self):
        # PERBAIKAN: Pindahkan semua inisialisasi Pygame ke dalam thread
        os.environ['SDL_VIDEODRIVER'] = 'dummy'
        pygame.init()
        pygame.display.init() # Diperlukan untuk event loop
        
        while self.running:
            # Penanganan Koneksi
            if self.joystick is None or pygame.joystick.get_count() == 0:
                if self.joystick is not None:
                    self.joystick_connected.emit(False)
                pygame.joystick.quit()
                pygame.joystick.init()
                if pygame.joystick.get_count() > 0:
                    try:
                        self.joystick = pygame.joystick.Joystick(0)
                        self.joystick.init()
                        # Inisialisasi state tombol dan sumbu
                        self.buttons = [0] * self.joystick.get_numbuttons()
                        self.axes = [0.0] * self.joystick.get_numaxes()
                        self.joystick_connected.emit(True)
                        print("DEBUG: Joystick terhubung.")
                    except pygame.error:
                        self.joystick = None
                        self.joystick_connected.emit(False)
                else:
                    self.joystick_connected.emit(False)
                self.msleep(1000)
                continue

            # Proses event loop Pygame
            for event in pygame.event.get():
                if event.type == pygame.JOYAXISMOTION:
                    if event.axis < len(self.axes):
                        self.axes[event.axis] = event.value
                elif event.type == pygame.JOYBUTTONDOWN:
                    if event.button < len(self.buttons):
                        self.buttons[event.button] = 1
                elif event.type == pygame.JOYBUTTONUP:
                    if event.button < len(self.buttons):
                        self.buttons[event.button] = 0
                elif event.type == pygame.JOYDEVICEREMOVED:
                    print("DEBUG: Joystick terputus.")
                    self.joystick = None
                    self.joystick_connected.emit(False)
            
            # Kirim data state saat ini
            data = {
                'buttons': list(self.buttons), # Kirim salinan list
                'axes': list(self.axes)
            }
            self.joystick_data.emit(data)
            self.msleep(20)

    def stop(self):
        self.running = False
        self.wait()
        pygame.quit()

class VideoThread(QtCore.QThread):
    change_pixmap_signal = QtCore.pyqtSignal(np.ndarray)
    def __init__(self, video_source=0): super().__init__(); self.running = True; self.video_source = video_source
    def run(self):
        cap = cv2.VideoCapture(self.video_source)
        if not cap.isOpened(): print(f"Error: Tidak dapat membuka sumber video {self.video_source}"); return
        while self.running:
            ret, cv_img = cap.read()
            if ret: self.change_pixmap_signal.emit(cv_img)
            self.msleep(30)
        cap.release()
    def stop(self): self.running = False; self.wait()

# =============================================================================
# === JENDELA UTAMA GCS (handle_joystick_data diperbarui) ===
# =============================================================================
class GCSWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        
        self.init_icon()
        
    def init_icon(self):
        script_dir = os.path.dirname(os.path.abspath(__file__))
        icon_path = os.path.join(script_dir, "icon.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QtGui.QIcon(icon_path))
        
        self.setWindowTitle("GCS for ROV"); self.resize(1200, 800)
        self.setStyleSheet("""
            QWidget#CentralWidget { background-color: #111827; }
            QLabel { color: white; font-family: Arial; }
            QGroupBox { color: white; font-weight: bold; border: 1px solid #4b5563; margin-top: 20px; border-radius: 5px;}
            QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; padding: 0 10px; left: 10px;}
            QPushButton { 
                background-color: #374151; border: 1px solid #4b5563; border-radius: 5px; 
                padding: 5px; font-weight: bold; color: white;
            }
            QPushButton:hover { background-color: #4b5563; }
            QComboBox { 
                background-color: #374151; color: white; border: 1px solid #4b5563; border-radius: 5px; padding: 2px;
            }
            QComboBox::drop-down { border: 0px; }
            QTextEdit { 
                background-color: #1f2937; color: white; border: 1px solid #4b5563; border-radius: 5px; 
            }
            QFrame { background-color: #374151; border-radius: 10px; }
            QProgressBar {
                border: 1px solid #4b5563; border-radius: 5px; text-align: center; color: white; background-color: #1f2937;
            }
            QProgressBar::chunk { background-color: #10b981; }
        """)

        central_widget = QtWidgets.QWidget(); central_widget.setObjectName("CentralWidget"); self.setCentralWidget(central_widget)
        main_layout = QtWidgets.QVBoxLayout(central_widget)

        header = QtWidgets.QLabel("Ground Control Station for ROV Control"); header.setAlignment(QtCore.Qt.AlignCenter); header.setStyleSheet("font-size: 24px; font-weight: bold; background-color: #374151; padding: 10px;")
        main_layout.addWidget(header)

        middle_layout = QtWidgets.QHBoxLayout(); main_layout.addLayout(middle_layout)

        self.left_area = QtWidgets.QFrame(); self.left_area.setFixedWidth(300); middle_layout.addWidget(self.left_area); self.create_left_area()
        self.center_area = QtWidgets.QFrame(); self.center_area.setStyleSheet("background-color: #1f2937;"); middle_layout.addWidget(self.center_area, stretch=1); self.create_center_area()
        self.right_area = QtWidgets.QFrame(); self.right_area.setFixedWidth(300); middle_layout.addWidget(self.right_area); self.create_right_area()

        self.bottom_area = QtWidgets.QFrame(); self.bottom_area.setFixedHeight(60); main_layout.addWidget(self.bottom_area); self.create_bottom_area()
        
        self.serial_thread = None; self.serial_connection = None; self.populate_serial_ports()
        
        self.joystick_thread = JoystickThread()
        self.joystick_thread.joystick_connected.connect(self.update_joystick_status)
        self.joystick_thread.joystick_data.connect(self.handle_joystick_data)
        self.joystick_thread.start()
        
        # --- BARIS PERBAIKAN: TAMBAHKAN INI ---
        # Menginisialisasi status relay terakhir (4 Relay, dimulai dari OFF/0)
        self.last_relay_states = [0, 0, 0, 0] 
        # -------------------------------------
        
        self.last_json_sent = {}
        
        self.video_thread = VideoThread(video_source=0); self.video_thread.change_pixmap_signal.connect(self.update_image); self.video_thread.start()

    def create_left_area(self):
        layout = QtWidgets.QVBoxLayout(self.left_area); title = QtWidgets.QLabel("Status Kendali & Koneksi"); title.setStyleSheet("font-size: 16px; font-weight: bold;"); layout.addWidget(title)
        btn_group = QtWidgets.QGroupBox("Joystick Buttons"); btn_layout = QtWidgets.QHBoxLayout(); btn_group.setLayout(btn_layout); layout.addWidget(btn_group)
        self.joystick_buttons = {}
        for btn_name in ["A", "B", "X", "Y", "Start"]:
            btn = QtWidgets.QLabel(btn_name); btn.setFixedSize(40, 40); btn.setAlignment(QtCore.Qt.AlignCenter); btn.setStyleSheet("background-color: #6b7280; border-radius: 20px; font-weight: bold;"); btn_layout.addWidget(btn); self.joystick_buttons[btn_name] = btn
        axis_group = QtWidgets.QGroupBox("Joystick Axes"); axis_layout = QtWidgets.QVBoxLayout(); axis_group.setLayout(axis_layout); layout.addWidget(axis_group)
        self.axis_x_bar = QtWidgets.QProgressBar(); self.axis_x_bar.setMaximum(100); self.axis_x_bar.setFormat("X-Axis: %p%"); axis_layout.addWidget(self.axis_x_bar)
        self.axis_y_bar = QtWidgets.QProgressBar(); self.axis_y_bar.setMaximum(100); self.axis_y_bar.setFormat("Y-Axis: %p%"); axis_layout.addWidget(self.axis_y_bar)
        conn_group = QtWidgets.QGroupBox("Status Koneksi Serial"); conn_layout = QtWidgets.QVBoxLayout(); conn_group.setLayout(conn_layout); layout.addWidget(conn_group)
        self.port_combobox = QtWidgets.QComboBox(); conn_layout.addWidget(self.port_combobox)
        conn_btn_layout = QtWidgets.QHBoxLayout(); self.connect_btn = QtWidgets.QPushButton("Hubungkan"); self.connect_btn.clicked.connect(self.toggle_serial_connection); conn_btn_layout.addWidget(self.connect_btn)
        self.refresh_ports_btn = QtWidgets.QPushButton("Refresh"); self.refresh_ports_btn.clicked.connect(self.populate_serial_ports); conn_btn_layout.addWidget(self.refresh_ports_btn)
        conn_layout.addLayout(conn_btn_layout)
        self.conn_status_label = QtWidgets.QLabel("Tidak Terhubung"); self.conn_status_label.setAlignment(QtCore.Qt.AlignCenter); self.conn_status_label.setStyleSheet("background-color: #ef4444; font-weight: bold; padding: 5px; border-radius: 5px;")
        conn_layout.addWidget(self.conn_status_label); layout.addSpacing(20)
        self.viz_3d_title = QtWidgets.QLabel("3D Orientation View")
        self.viz_3d_title.setStyleSheet("font-weight: bold; color: #10b981;")
        layout.addWidget(self.viz_3d_title)
        
        self.rov_3d = ROVIndicator()
        layout.addWidget(self.rov_3d)
        
        layout.addStretch()

    def create_center_area(self):
        layout = QtWidgets.QVBoxLayout(self.center_area)
        title = QtWidgets.QLabel("Main Data Visualization"); title.setStyleSheet("font-size: 18px; font-weight: bold;"); title.setAlignment(QtCore.Qt.AlignCenter); layout.addWidget(title)
        main_viz_grid = QtWidgets.QGridLayout(); layout.addLayout(main_viz_grid)
        yaw_frame = self.create_viz_frame(); yaw_layout = QtWidgets.QVBoxLayout(yaw_frame); self.compass_gauge = CompassGauge(); yaw_layout.addWidget(self.compass_gauge, alignment=QtCore.Qt.AlignCenter); self.yaw_label = QtWidgets.QLabel("0"); self.yaw_label.setAlignment(QtCore.Qt.AlignCenter); self.yaw_label.setStyleSheet("font-size: 24px; font-weight: bold;"); yaw_layout.addWidget(self.yaw_label); main_viz_grid.addWidget(yaw_frame, 0, 0)
        video_frame = self.create_viz_frame(); video_layout = QtWidgets.QVBoxLayout(video_frame); self.video_feed = QtWidgets.QLabel("Waiting for video..."); self.video_feed.setAlignment(QtCore.Qt.AlignCenter); self.video_feed.setStyleSheet("background-color: black; color: white; border: 2px solid #6b7280; border-radius: 10px;"); self.video_feed.setScaledContents(True); self.video_feed.setFixedSize(640, 360); video_layout.addWidget(self.video_feed, alignment=QtCore.Qt.AlignCenter); main_viz_grid.addWidget(video_frame, 0, 1)
        pitch_frame = self.create_viz_frame(); pitch_layout = QtWidgets.QVBoxLayout(pitch_frame); self.horizon_gauge = HorizonGauge(); pitch_layout.addWidget(self.horizon_gauge, alignment=QtCore.Qt.AlignCenter); self.pitch_label = QtWidgets.QLabel("0"); self.pitch_label.setAlignment(QtCore.Qt.AlignCenter); self.pitch_label.setStyleSheet("font-size: 24px; font-weight: bold;"); pitch_layout.addWidget(self.pitch_label); main_viz_grid.addWidget(pitch_frame, 0, 2)
        temp_frame = self.create_viz_frame(); temp_layout = QtWidgets.QVBoxLayout(temp_frame); temp_title = QtWidgets.QLabel("Temperature"); temp_title.setAlignment(QtCore.Qt.AlignCenter); temp_title.setStyleSheet("font-size: 14px; font-weight: bold;"); temp_layout.addWidget(temp_title); self.temp_label = QtWidgets.QLabel("0"); self.temp_label.setAlignment(QtCore.Qt.AlignCenter); self.temp_label.setStyleSheet("font-size: 24px; font-weight: bold;"); temp_layout.addWidget(self.temp_label); main_viz_grid.addWidget(temp_frame, 1, 0)
        serial_monitor_frame = self.create_viz_frame(); serial_monitor_layout = QtWidgets.QVBoxLayout(serial_monitor_frame); serial_monitor_title = QtWidgets.QLabel("Serial Port Monitor"); serial_monitor_title.setStyleSheet("font-size: 14px; font-weight: bold;"); serial_monitor_layout.addWidget(serial_monitor_title); self.serial_monitor_text = QtWidgets.QTextEdit(); self.serial_monitor_text.setReadOnly(True); self.serial_monitor_text.setStyleSheet("background-color: #111827; color: #10b981; border: none; font-family: 'Consolas', 'Monospace'; font-size: 12px;"); serial_monitor_layout.addWidget(self.serial_monitor_text); main_viz_grid.addWidget(serial_monitor_frame, 1, 1)
        roll_frame = self.create_viz_frame(); roll_layout = QtWidgets.QVBoxLayout(roll_frame); roll_title = QtWidgets.QLabel("Roll"); roll_title.setAlignment(QtCore.Qt.AlignCenter); roll_title.setStyleSheet("font-size: 14px; font-weight: bold;"); roll_layout.addWidget(roll_title); self.roll_label = QtWidgets.QLabel("0"); self.roll_label.setAlignment(QtCore.Qt.AlignCenter); self.roll_label.setStyleSheet("font-size: 24px; font-weight: bold;"); roll_layout.addWidget(self.roll_label); main_viz_grid.addWidget(roll_frame, 1, 2)
        main_viz_grid.setColumnStretch(1, 2); main_viz_grid.setColumnStretch(0, 1); main_viz_grid.setColumnStretch(2, 1); main_viz_grid.setRowStretch(0, 3); main_viz_grid.setRowStretch(1, 1)
    
    def create_viz_frame(self):
        frame = QtWidgets.QFrame(); frame.setStyleSheet("background-color: #1f2937; border: 1px solid #4b5563; border-radius: 10px;"); return frame

    def create_right_area(self):
        layout = QtWidgets.QVBoxLayout(self.right_area); title = QtWidgets.QLabel("Log & Pesan Sistem"); title.setStyleSheet("font-size: 16px; font-weight: bold;"); layout.addWidget(title)
        self.log_text = QtWidgets.QTextEdit(); self.log_text.setReadOnly(True); layout.addWidget(self.log_text)

    def create_bottom_area(self):
        layout = QtWidgets.QHBoxLayout(self.bottom_area); self.reset_btn = QtWidgets.QPushButton("Reset"); layout.addWidget(self.reset_btn)
        self.emergency_btn = QtWidgets.QPushButton("Emergency Stop"); layout.addWidget(self.emergency_btn); self.toggle_light_btn = QtWidgets.QPushButton("Toggle Lampu"); layout.addWidget(self.toggle_light_btn)
        layout.addStretch()

    def populate_serial_ports(self):
        self.port_combobox.clear(); ports = list_ports.comports()
        for port in ports: self.port_combobox.addItem(port.device)
        self.log_text.append("[INFO] Daftar port serial diperbarui.")

    def toggle_serial_connection(self):
        if self.serial_connection is None:
            port = self.port_combobox.currentText()
            if not port: QtWidgets.QMessageBox.warning(self, "Error", "Tidak ada port serial yang dipilih."); return
            try:
                self.serial_connection = serial.Serial(port, baudrate=115200, timeout=1); self.serial_thread = SerialReaderThread(self.serial_connection)
                self.serial_thread.data_received.connect(self.handle_serial_data); self.serial_thread.error_occurred.connect(self.handle_serial_error); self.serial_thread.start()
                self.connect_btn.setText("Putuskan"); self.port_combobox.setEnabled(False); self.refresh_ports_btn.setEnabled(False)
                self.conn_status_label.setText(f"Terhubung ke {port}"); self.conn_status_label.setStyleSheet("background-color: #10b981; font-weight: bold; padding: 5px; border-radius: 5px;")
                self.log_text.append(f"[INFO] Berhasil terhubung ke {port}.")
                self.serial_monitor_text.append(f"Connected to {port} at 115200 baud.")
            except serial.SerialException as e: self.handle_serial_error(str(e)); self.serial_connection = None
        else:
            if self.serial_thread: self.serial_thread.stop()
            if self.serial_connection: self.serial_connection.close()
            self.serial_connection = None; self.serial_thread = None
            self.connect_btn.setText("Hubungkan"); self.port_combobox.setEnabled(True); self.refresh_ports_btn.setEnabled(True)
            self.conn_status_label.setText("Tidak Terhubung"); self.conn_status_label.setStyleSheet("background-color: #ef4444; font-weight: bold; padding: 5px; border-radius: 5px;")
            self.log_text.append("[INFO] Koneksi serial diputuskan.")
            self.serial_monitor_text.append("Serial connection disconnected.")

    def send_serial_command(self, command, is_json=True): # <--- PERUBAHAN DI SINI
        if self.serial_connection and self.serial_connection.is_open:
            try:
                if is_json:
                    # Logika pengiriman JSON (untuk data axis/sensor)
                    json_command = json.dumps(command) + '\n'
                    self.serial_connection.write(json_command.encode('utf-8'))
                else:
                    # Logika pengiriman String Mentah (untuk perintah Relay)
                    # 'command' sudah harus berupa string terformat seperti "R11\n"
                    self.serial_connection.write(command.encode('utf-8'))
                    self.serial_monitor_text.append(f"SENT: {command.strip()}") # Tambahkan log kirim Relay
            except serial.SerialException as e: 
                self.handle_serial_error(f"Gagal mengirim data: {e}")
                
    @QtCore.pyqtSlot(np.ndarray)
    def update_image(self, cv_img):
        rgb_image = cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB); h, w, ch = rgb_image.shape; bytes_per_line = ch * w
        qt_image = QtGui.QImage(rgb_image.data, w, h, bytes_per_line, QtGui.QImage.Format_RGB888)
        self.video_feed.setPixmap(QtGui.QPixmap.fromImage(qt_image))

    def handle_serial_data(self, data):
        # 1. Ambil data dari Dictionary JSON
        pitch = data.get('pitch', 0)
        roll = data.get('roll', 0)
        yaw = data.get('yaw', 0)
        temp = data.get('temperature', 0)
        
        self.rov_3d.update_orientation(roll, pitch, yaw)
        # 2. Update Label Angka
        self.pitch_label.setText(f"{pitch:.0f}")
        self.roll_label.setText(f"{roll:.0f}")
        self.yaw_label.setText(f"{yaw:.0f}")
        self.temp_label.setText(f"{temp:.0f}°C")
        
        # 3. Update Visualisasi Gauge Kustom
        # HorizonGauge menggunakan Pitch dan Roll
        self.horizon_gauge.setPitch(pitch)
        self.horizon_gauge.setRoll(roll)
        
        # CompassGauge menggunakan Yaw
        self.compass_gauge.setValue(yaw) 
        
        # 4. Tampilkan di Serial Monitor
        self.serial_monitor_text.append(f"RCVD: {json.dumps(data)}")
        self.serial_monitor_text.verticalScrollBar().setValue(self.serial_monitor_text.verticalScrollBar().maximum())

    @QtCore.pyqtSlot(bool)
    def update_joystick_status(self, is_connected):
        status_text = "Joystick terdeteksi." if is_connected else "Joystick terputus."
        self.log_text.append(f"[INFO] {status_text}")
        if not is_connected:
            self.axis_x_bar.setValue(50)
            self.axis_y_bar.setValue(50)
            for btn_name in self.joystick_buttons:
                self.joystick_buttons[btn_name].setStyleSheet("background-color: #6b7280; border-radius: 20px; font-weight: bold;")

    # --- FUNGSI INI SEKARANG BERISI LOGIKA UI YANG LENGKAP ---
    def handle_joystick_data(self, data):
        # 1. AMBIL DATA DARI THREAD DI AWAL FUNGSI
        buttons = data.get('buttons', [])
        axes = data.get('axes', [])

        # 2. DEFINISIKAN MAPPING UI DAN NILAI AXIS
        button_map = {
            "A": buttons[0] if len(buttons) > 0 else 0, 
            "B": buttons[1] if len(buttons) > 1 else 0,
            "X": buttons[2] if len(buttons) > 2 else 0, 
            "Y": buttons[3] if len(buttons) > 3 else 0,
            "Start": buttons[7] if len(buttons) > 7 else 0,
        }
        
        axis_x = axes[0] if len(axes) > 0 else 0.0
        axis_y = axes[1] if len(axes) > 1 else 0.0

        # --- UPDATE UI (Visulisasi Tombol dan Axis) ---
        
        for btn_name, pressed in button_map.items():
            if btn_name in self.joystick_buttons:
                if pressed: 
                    self.joystick_buttons[btn_name].setStyleSheet("background-color: #10b981; border-radius: 20px; font-weight: bold;")
                else: 
                    self.joystick_buttons[btn_name].setStyleSheet("background-color: #6b7280; border-radius: 20px; font-weight: bold;")
        
        self.axis_x_bar.setValue(int((axis_x + 1) * 50))
        self.axis_y_bar.setValue(int((axis_y + 1) * 50))
        
        # --- LOGIKA KENDALI RELAY DENGAN DETEKSI PERUBAHAN ---
        
        new_relay_states = [
            button_map["A"],  
            button_map["B"],  
            button_map["X"],  
            button_map["Y"]   
        ]
        
        for i in range(len(new_relay_states)):
            relay_channel = i + 1  
            new_state = new_relay_states[i]
            
            if len(self.last_relay_states) <= i: continue 
            
            last_state = self.last_relay_states[i]
            
            if new_state != last_state:
                command_state = 1 if new_state == 1 else 0 
                relay_command = f"R{relay_channel}{command_state}\n"
                
                self.send_serial_command(relay_command, is_json=False)
                
                self.last_relay_states[i] = new_state
        
        # --- PENGIRIMAN DATA AXIS (Mode JSON) ---
        
        # Kirim data axes/button_map LENGKAP sebagai JSON
        command_to_send = {"axes": [axis_x, axis_y], "buttons": button_map}
        
        # ⚠️ Implementasi Deteksi Perubahan JSON:
        # Kirim HANYA jika data Axis atau Button Map berubah.
        if command_to_send != self.last_json_sent:
            
            # Kirim data JSON
            self.send_serial_command(command_to_send, is_json=True)
            
            # Perbarui status terakhir yang dikirim
            self.last_json_sent = command_to_send
        
    def handle_serial_error(self, error_msg):
        if error_msg.startswith("Log Serial:"):
            # Tampilkan di Serial Port Monitor sebagai log biasa
            log_content = error_msg.replace("Log Serial: ", "")
            self.serial_monitor_text.append(f"RCVD LOG: {log_content}")
            self.log_text.append(f"[DEBUG] {log_content}")
        else:
            # Ini adalah error serial yang sebenarnya (koneksi terputus, dll.)
            self.log_text.append(f"[ERROR] Serial: {error_msg}")
            self.serial_monitor_text.append(f"[ERROR] {error_msg}")
            if self.serial_connection: 
                self.toggle_serial_connection()

    def closeEvent(self, event):
        self.log_text.append("[INFO] Menutup aplikasi...")
        if self.video_thread.isRunning(): self.video_thread.stop()
        if self.joystick_thread and self.joystick_thread.isRunning(): self.joystick_thread.stop()
        if self.serial_thread and self.serial_thread.isRunning(): self.serial_thread.stop()
        if self.serial_connection and self.serial_connection.is_open: self.serial_connection.close()
        event.accept()

def main():
    app = QtWidgets.QApplication(sys.argv)
    
    # 2. Atur Ikon untuk seluruh Level Aplikasi
    script_dir = os.path.dirname(os.path.abspath(__file__))
    icon_path = os.path.join(script_dir, "icon.ico")
    
    if os.path.exists(icon_path):
        app_icon = QtGui.QIcon(icon_path)
        app.setWindowIcon(app_icon) # Ini yang akan muncul di taskbar
    else:
        print(f"[DEBUG] File ikon tidak ditemukan di: {icon_path}")

    window = GCSWindow()
    window.show()
    sys.exit(app.exec_())

if __name__ == "__main__":
    main()