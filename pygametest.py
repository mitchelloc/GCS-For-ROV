import pygame

pygame.init()
pygame.joystick.init()

if pygame.joystick.get_count() == 0:
    print("Joystick tidak terdeteksi")
    exit()

joystick = pygame.joystick.Joystick(0)
joystick.init()

print(f"Joystick terdeteksi: {joystick.get_name()}")

try:
    while True:
        pygame.event.pump()  # proses event pygame

        # Baca jumlah tombol dan axis
        buttons = joystick.get_numbuttons()
        axes = joystick.get_numaxes()


        # Baca status tombol
        for i in range(buttons):
            pressed = joystick.get_button(i)
            print(f"Tombol {i}: {'Pressed' if pressed else 'Released'}")

        # Baca posisi axis
        for i in range(axes):
            axis_val = joystick.get_axis(i)
            print(f"Axis {i}: {axis_val:.2f}")

        pygame.time.wait(100)  # delay 100 ms

except KeyboardInterrupt:
    print("Program dihentikan")
finally:
    pygame.quit()
