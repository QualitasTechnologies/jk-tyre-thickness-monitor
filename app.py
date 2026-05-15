import csv
import logging
import os
import sys
import threading
from collections import deque
from datetime import datetime

import pymcprotocol
from flask import Flask, jsonify, render_template

POLL_INTERVAL = 2.0
HISTORY_SIZE  = 20
PLC_IP        = "192.168.1.20"
PLC_PORT      = 1025
_BASE         = os.path.dirname(os.path.abspath(__file__))
CSV_PATH      = os.path.join(_BASE, "data", "readings.csv")
LOG_PATH      = os.path.join(_BASE, "app.log")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(message)s",
    handlers=[
        logging.FileHandler(LOG_PATH, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ]
)

def _log(msg):
    logging.info(msg)

app = Flask(__name__)

state = {
    "connected": False,
    "lh": {"value": None, "raw": None, "status": None, "ts": None},
    "rh": {"value": None, "raw": None, "status": None, "ts": None},
    "history": deque(maxlen=HISTORY_SIZE),
}
state_lock = threading.Lock()


def _ensure_csv():
    os.makedirs(os.path.dirname(CSV_PATH), exist_ok=True)
    if not os.path.exists(CSV_PATH):
        with open(CSV_PATH, 'w', newline='') as f:
            csv.writer(f).writerow(
                ['timestamp', 'lh_raw', 'lh_mm', 'lh_status', 'rh_raw', 'rh_mm', 'rh_status']
            )


def _poll_loop():
    while True:
        try:
            plc = pymcprotocol.Type3E()
            plc.connect(PLC_IP, PLC_PORT)
            try:
                raw  = plc.batchread_wordunits(headdevice="D47", readsize=1)[0]
                try:
                    bits = plc.batchread_bitunits(headdevice="M12", readsize=2)
                    lh_ng, rh_ng = bits[0], bits[1]
                except Exception as be:
                    _log(f"[poll] bit read failed ({be}), defaulting OK")
                    lh_ng, rh_ng = 0, 0
            finally:
                plc.close()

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

            _log(f"[poll] D47={raw}  {mm:.3f}mm  LH={lh_status}  RH={rh_status}")

            try:
                with open(CSV_PATH, 'a', newline='') as f:
                    csv.writer(f).writerow([ts, raw, mm, lh_status, raw, mm, rh_status])
            except Exception as e:
                _log(f"[csv] write error: {e}")

        except Exception as e:
            _log(f"[poll] {type(e).__name__}: {e}")
            with state_lock:
                state['connected'] = False

        threading.Event().wait(POLL_INTERVAL)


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
    threading.Thread(target=_poll_loop, daemon=True).start()
    app.run(host='0.0.0.0', port=5000, debug=False)
