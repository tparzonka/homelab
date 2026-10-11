#!/usr/bin/env python3
"""Parowanie DualShock 4 kablem USB (jak PS4): zapis adresu hosta + klucza do pada,
ten sam klucz do BlueZ. Uruchom jako root z padem podlaczonym przez USB."""
import fcntl, glob, os, secrets, subprocess, sys

def ioc(nr, size): return (3 << 30) | (size << 16) | (ord("H") << 8) | nr
def get_feat(fd, rid, size):
    buf = bytearray([rid] + [0] * (size - 1)); fcntl.ioctl(fd, ioc(0x07, size), buf); return bytes(buf)
def set_feat(fd, data):
    buf = bytearray(data); fcntl.ioctl(fd, ioc(0x06, len(buf)), buf)
def mac(b): return ":".join(f"{x:02X}" for x in reversed(b))

dev = None
for h in glob.glob("/sys/class/hidraw/hidraw*"):
    ue = open(h + "/device/uevent").read()
    if "HID_ID=0003:0000054C:" in ue: dev = "/dev/" + os.path.basename(h); break
if not dev: sys.exit("Brak pada DS4 na USB")
host = subprocess.check_output(["bluetoothctl", "show"], text=True).split()[1]
fd = os.open(dev, os.O_RDWR)
r = get_feat(fd, 0x12, 16)
pad = mac(r[1:7]); print(f"pad {pad}, poprzedni host {mac(r[10:16])}, nowy host {host}")
half = secrets.token_bytes(8); key = half + half[::-1]   # palindrom: kolejnosc bajtow bez znaczenia
set_feat(fd, bytes([0x13]) + bytes(int(x, 16) for x in reversed(host.split(":"))) + key)
r = get_feat(fd, 0x12, 16); os.close(fd)
if mac(r[10:16]) != host.upper(): sys.exit(f"Pad nie przyjal adresu (ma {mac(r[10:16])})")
pid = open(glob.glob(f"/sys/class/hidraw/{os.path.basename(dev)}/device/uevent")[0]).read().split("HID_ID=0003:0000054C:0000")[1][:4]
subprocess.run(["systemctl", "stop", "bluetooth"], check=True)
d = f"/var/lib/bluetooth/{host.upper()}/{pad}"; os.makedirs(d, exist_ok=True)
open(d + "/info", "w").write(f"""[General]
Name=Wireless Controller
Class=0x002508
SupportedTechnologies=BR/EDR;
Trusted=true
Blocked=false
Services=00001124-0000-1000-8000-00805f9b34fb;00001200-0000-1000-8000-00805f9b34fb;

[LinkKey]
Key={key.hex().upper()}
Type=4
PINLength=0

[DeviceID]
Source=2
Vendor=1356
Product={int(pid, 16)}
Version=256
""")
os.chmod(d + "/info", 0o600)
# rekord SDP HID dla DS4 (z pluginu BlueZ sixaxis) - bez niego BlueZ odrzuca polaczenie:
# "Could not parse HID SDP record"
rec = next(x for x in subprocess.check_output(["strings", "-n", "200",
           "/usr/lib/x86_64-linux-gnu/bluetooth/plugins/sixaxis.so"], text=True).split()
           if "576972656C65737320436F6E74726F6C6C6572" in x.upper())
c = f"/var/lib/bluetooth/{host.upper()}/cache"; os.makedirs(c, exist_ok=True)
open(f"{c}/{pad}", "w").write(f"[General]\nName=Wireless Controller\n\n[ServiceRecords]\n0x00010000={rec}\n")
os.chmod(f"{c}/{pad}", 0o600)
subprocess.run(["systemctl", "start", "bluetooth"], check=True)
print(f"OK: pad {pad} sparowany z {host}. Odlacz kabel i wcisnij PS.")
