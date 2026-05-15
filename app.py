import csv
import os
import socket
import struct
import threading
from collections import deque
from datetime import datetime

from flask import Flask, jsonify, render_template

# PLC connects TO us on this port (we are the TCP server)
SLMP_PORT    = 1025
HISTORY_SIZE = 20
CSV_PATH     = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "readings.csv")

app = Flask(__name__)

# Live device values written by the PLC: {'D47': int, 'M12': int, 'M13': int, ...}
_devices  = {}
_dev_lock = threading.Lock()

state = {
    "connected": False,
    "lh": {"value": None, "raw": None, "status": None, "ts": None},
    "rh": {"value": None, "raw": None, "status": None, "ts": None},
    "history": deque(maxlen=HISTORY_SIZE),
}
state_lock = threading.Lock()

# ── SLMP 3E binary helpers ────────────────────────────────────────────────────

_DEVICE_NAME = {0x90: 'M', 0x91: 'SM', 0xA8: 'D', 0xA9: 'SD', 0xB4: 'W'}


def _recv_exact(sock, n):
    buf = b''
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("PLC closed connection")
        buf += chunk
    return buf


def _recv_frame(sock):
    """Read one complete SLMP 3E binary request frame from the PLC."""
    hdr = _recv_exact(sock, 9)
    if hdr[:2] != b'\x50\x00':
        # Not a 3E binary frame — log raw bytes to help diagnose protocol issues
        print(f"[slmp] unexpected header: {hdr.hex()} — skipping byte and resync", flush=True)
        raise ValueError(f"bad subheader 0x{hdr[:2].hex()}")
    data_len = struct.unpack_from('<H', hdr, 7)[0]
    body = _recv_exact(sock, data_len)
    return hdr + body


def _make_response(end_code=0, data=b''):
    """Build SLMP 3E binary response frame."""
    payload = struct.pack('<H', end_code) + data
    return (b'\xD0\x00'                    # response subheader
            b'\x00'                         # network no
            b'\xFF'                         # PC no
            b'\xFF\x03'                     # unit I/O
            b'\x00'                         # unit station
            + struct.pack('<H', len(payload))
            + payload)


def _device_spec(payload, offset=0):
    """Parse 4-byte device spec → (prefix_str, device_number)."""
    num  = struct.unpack_from('<I', bytes(payload[offset:offset+3]) + b'\x00')[0]
    code = payload[offset + 3]
    return _DEVICE_NAME.get(code, f'X{code:02X}'), num


def _process_frame(frame):
    """Dispatch SLMP command, update _devices, return response bytes."""
    cmd    = struct.unpack_from('<H', frame, 11)[0]
    subcmd = struct.unpack_from('<H', frame, 13)[0]
    data   = frame[15:]

    # ── Batch Write Word (PLC pushes D-register values to us) ──
    if cmd == 0x1401 and subcmd == 0x0000:
        prefix, dev_no = _device_spec(data, 0)
        n = struct.unpack_from('<H', data, 4)[0]
        with _dev_lock:
            for i in range(n):
                val = struct.unpack_from('<H', data, 6 + i * 2)[0]
                _devices[f'{prefix}{dev_no + i}'] = val
                print(f"[slmp] WRITE {prefix}{dev_no + i} = {val}", flush=True)
        return _make_response()

    # ── Batch Write Bit (PLC pushes M-relay values to us) ──
    elif cmd == 0x1401 and subcmd == 0x0001:
        prefix, dev_no = _device_spec(data, 0)
        n = struct.unpack_from('<H', data, 4)[0]
        with _dev_lock:
            for i in range(n):
                byte_val = data[6 + i // 2]
                bit = (byte_val >> 4) & 0xF if i % 2 == 0 else byte_val & 0xF
                _devices[f'{prefix}{dev_no + i}'] = bit
                print(f"[slmp] WRITE {prefix}{dev_no + i} = {bit}", flush=True)
        return _make_response()

    # ── Batch Read Word (PLC queries our virtual device space) ──
    elif cmd == 0x0401 and subcmd == 0x0000:
        prefix, dev_no = _device_spec(data, 0)
        n = struct.unpack_from('<H', data, 4)[0]
        resp = b''
        with _dev_lock:
            for i in range(n):
                resp += struct.pack('<H', _devices.get(f'{prefix}{dev_no + i}', 0))
        return _make_response(data=resp)

    # ── Batch Read Bit ──
    elif cmd == 0x0401 and subcmd == 0x0001:
        prefix, dev_no = _device_spec(data, 0)
        n = struct.unpack_from('<H', data, 4)[0]
        resp = b''
        with _dev_lock:
            for i in range(0, n, 2):
                b1 = _devices.get(f'{prefix}{dev_no + i}', 0) & 0xF
                b2 = _devices.get(f'{prefix}{dev_no + i + 1}', 0) & 0xF if (i + 1) < n else 0
                resp += bytes([(b1 << 4) | b2])
        return _make_response(data=resp)

    else:
        print(f"[slmp] unhandled cmd=0x{cmd:04X} sub=0x{subcmd:04X} data={data.hex()}", flush=True)
        return _make_response(0x4040)


# ── State snapshot ────────────────────────────────────────────────────────────

def _ensure_csv():
    os.makedirs(os.path.dirname(CSV_PATH), exist_ok=True)
    if not os.path.exists(CSV_PATH):
        with open(CSV_PATH, 'w', newline='') as f:
            csv.writer(f).writerow(
                ['timestamp', 'lh_raw', 'lh_mm', 'lh_status', 'rh_raw', 'rh_mm', 'rh_status']
            )


def _push_reading():
    """Snapshot current PLC device values into the Flask state + CSV."""
    with _dev_lock:
        raw   = _devices.get('D47')
        lh_ng = _devices.get('M12', 0)
        rh_ng = _devices.get('M13', 0)

    if raw is None:
        return

    mm        = round(raw / 10000, 3)
    lh_status = 'NG' if lh_ng else 'OK'
    rh_status = 'NG' if rh_ng else 'OK'
    ts        = datetime.now().isoformat(timespec='seconds')

    reading = {
        'ts': ts,
        'lh_mm': mm, 'lh_raw': raw, 'lh_status': lh_status,
        'rh_mm': mm, 'rh_raw': raw, 'rh_status': rh_status,
    }

    with state_lock:
        state['connected'] = True
        state['lh'] = {'value': mm, 'raw': raw, 'status': lh_status, 'ts': ts}
        state['rh'] = {'value': mm, 'raw': raw, 'status': rh_status, 'ts': ts}
        state['history'].appendleft(reading)

    try:
        with open(CSV_PATH, 'a', newline='') as f:
            csv.writer(f).writerow([ts, raw, mm, lh_status, raw, mm, rh_status])
    except Exception as e:
        print(f"[csv] write error: {e}", flush=True)


# ── SLMP TCP server ───────────────────────────────────────────────────────────

def _handle_conn(conn, addr):
    print(f"[server] PLC connected from {addr}", flush=True)
    try:
        conn.settimeout(30.0)
        while True:
            frame = _recv_frame(conn)
            resp  = _process_frame(frame)
            conn.sendall(resp)
            _push_reading()
    except Exception as e:
        print(f"[server] {addr} disconnected — {type(e).__name__}: {e}", flush=True)
    finally:
        with state_lock:
            state['connected'] = False
        conn.close()


def _slmp_server():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('0.0.0.0', SLMP_PORT))
    srv.listen(5)
    print(f"[server] SLMP server listening on 0.0.0.0:{SLMP_PORT} — waiting for PLC", flush=True)
    while True:
        conn, addr = srv.accept()
        threading.Thread(target=_handle_conn, args=(conn, addr), daemon=True).start()


# ── Flask ─────────────────────────────────────────────────────────────────────

@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/readings')
def api_readings():
    with state_lock:
        return jsonify({
            'connected': state['connected'],
            'lh':        state['lh'],
            'rh':        state['rh'],
            'history':   list(state['history']),
        })


if __name__ == '__main__':
    _ensure_csv()
    threading.Thread(target=_slmp_server, daemon=True).start()
    app.run(host='0.0.0.0', port=5000, debug=False)
