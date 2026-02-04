from vpython import *
import serial
import warnings

# Mengabaikan peringatan pkg_resources
warnings.filterwarnings("ignore", category=UserWarning)

# --- SETUP SCENE ---
scene = canvas(title='GCS ROV mitchpro - 3D Dashboard', width=900, height=600, background=color.black)
scene.forward = vector(-1, -0.6, -1) # Sudut pandang 3D agar terlihat bervolume
scene.range = 5

# --- MEMBUAT OBJEK KAPAL (ROV) ---
# Menggunakan gabungan beberapa bentuk (compound)
hull = cylinder(pos=vector(-1.5,0,0), axis=vector(3,0,0), radius=0.8, color=color.blue)
front = sphere(pos=vector(1.5,0,0), radius=0.8, color=color.cyan, opacity=0.5)
wing_l = box(pos=vector(0,0,1.1), length=1.2, height=0.1, width=0.8, color=color.yellow)
wing_r = box(pos=vector(0,0,-1.1), length=1.2, height=0.1, width=0.8, color=color.yellow)
motor = cylinder(pos=vector(-1.8,0,0), axis=vector(0.3,0,0), radius=0.4, color=color.gray(0.5))

rov = compound([hull, front, wing_l, wing_r, motor])

# Menampilkan Sumbu Navigasi
arrow(axis=vector(3,0,0), color=color.red, shaftwidth=0.05)   # Sumbu X (Roll)
arrow(axis=vector(0,3,0), color=color.green, shaftwidth=0.05) # Sumbu Y (Yaw/Biru)
arrow(axis=vector(0,0,3), color=color.blue, shaftwidth=0.05)  # Sumbu Z (Pitch)

# --- KONEKSI SERIAL ---
try:
    # Ganti COM5 sesuai dengan port yang terdeteksi di Device Manager
    ser = serial.Serial('COM5', 115200, timeout=1)
    print("Koneksi mitchpro ROV Berhasil!")
except:
    print("Error: Port COM5 tidak ditemukan atau sedang digunakan.")
    exit()

while True:
    rate(1000)
    if ser.in_waiting > 0:
        try:
            line = ser.readline().decode('utf-8').strip()
            data = line.split(',')
            
            if len(data) == 3:
                # Mengambil data derajat dan konversi ke radian
                r = float(data[0]) * (pi/180)
                p = float(data[1]) * (pi/180)
                y = float(data[2]) * (pi/180)

                # Reset posisi orientasi kapal ke kondisi awal sebelum diputar
                rov.axis = vector(1, 0, 0)
                rov.up = vector(0, 1, 0)
                
                # Melakukan rotasi pada 3 sumbu sekaligus
                # Urutan rotasi sangat berpengaruh pada hasil visual
                rov.rotate(angle=y, axis=vector(0, 1, 0)) # Rotasi Yaw (Sumbu Biru)
                rov.rotate(angle=p, axis=vector(0, 0, 1)) # Rotasi Pitch
                rov.rotate(angle=r, axis=vector(1, 0, 0)) # Rotasi Roll
                
        except Exception as e:
            continue