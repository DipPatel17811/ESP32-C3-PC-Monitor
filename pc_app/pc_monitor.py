"""
PC Monitor - Sends CPU, RAM, GPU stats to ESP32-C3 over Serial.

Usage:
  python pc_monitor.py COM_PORT [--test]

  e.g.  python pc_monitor.py COM8
        python pc_monitor.py COM8 --test

Requires: pip install pyserial psutil
Optional: pip install gputil (NVIDIA GPU stats)
"""

import sys
import time
import serial
import psutil

try:
    import GPUtil
    HAS_GPU = True
except ImportError:
    HAS_GPU = False


def get_gpu_stats():
    if not HAS_GPU:
        return 0.0, 0.0
    try:
        gpus = GPUtil.getGPUs()
        if gpus:
            g = gpus[0]
            return g.load * 100, g.memoryUtil * 100
    except Exception:
        pass
    return 0.0, 0.0


def main():
    test_mode = "--test" in sys.argv
    ports = [a for a in sys.argv[1:] if not a.startswith("--")]

    if not ports:
        print(f"Usage: python {sys.argv[0]} COM_PORT [--test]")
        print(f"  e.g.  python {sys.argv[0]} COM8")
        sys.exit(1)

    port = ports[0]

    ser = serial.Serial(port, 115200, timeout=1)
    ser.dtr = False
    ser.rts = False
    time.sleep(2.5)
    ser.reset_input_buffer()
    ser.reset_output_buffer()

    print(f"Connected to {port}. Sending stats every 500ms. Ctrl+C to stop.\n")

    try:
        while True:
            cpu = psutil.cpu_percent(interval=0)
            ram = psutil.virtual_memory().percent
            gpu, vram = get_gpu_stats()

            line = f"C:{cpu:.0f} R:{ram:.0f} G:{gpu:.0f} M:{vram:.0f}\n"
            ser.write(line.encode())

            if test_mode:
                print(f"Sent: {line.strip()}")

            if test_mode:
                try:
                    rsp = ser.read(ser.in_waiting or 0)
                    if rsp:
                        print(f"  Rx: {rsp.decode(errors='ignore').strip()}")
                except Exception:
                    pass

            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nStopped.")
    except serial.SerialException as e:
        print(f"\nSerial error: {e}")
        print("Try: unplug/replug the device, then check COM port with:")
        print("  [System.IO.Ports.SerialPort]::GetPortNames()  (PowerShell)")
    finally:
        ser.close()


if __name__ == "__main__":
    main()
