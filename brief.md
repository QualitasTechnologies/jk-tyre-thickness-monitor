You are building a complete industrial thickness monitoring web application for Qualitas Technologies. 

PROJECT: JK Tyre 4-Roll Calander Thickness Monitoring System
LOCATION: C:\QUALITAS

SYSTEM CONTEXT:
- A Mitsubishi FX5U-32MR/ES PLC is on the local network
- It stores rubber sheet thickness in register D47 (refreshed every 5 seconds)
- The value is in microns * 10 (e.g. 15000 = 1.500 mm) — we will confirm with a live read
- Acceptance range: 0.5mm to 2.5mm, tolerance ±30 microns
- Two measurement points (both currently mapped to D47 for this phase; D48 will be the second point later)

WHAT TO BUILD — a simple live web dashboard:
- Python Flask backend that polls D47 from the PLC every 2 seconds using pymcprotocol
- REST API endpoint /api/readings that returns current thickness value, timestamp, status (OK/ALARM)
- Single HTML page dashboard that auto-refreshes every 2 seconds showing:
  - Large live thickness value in mm (green if OK, red if out of tolerance)
  - Set point and tolerance band shown clearly
  - Last 20 readings in a simple table
  - Connection status indicator (Connected/Disconnected)
  - Simple alarm banner when out of tolerance
- All data logged to a CSV file with timestamp, value, status

IMPORTANT FIRST STEP — before writing any application code:
1. Ask me for the PLC IP address and SLMP port number
2. Write and run a minimal 10-line Python connectivity test (install pymcprotocol if needed)
3. Print the raw value from D47 to confirm we can read it and confirm the scale factor
4. Only after a successful read — build the full application

CONSTRAINTS:
- Keep the stack minimal: Flask + pymcprotocol + plain HTML/JS (no React, no npm)
- Single requirements.txt
- Single start.bat that installs requirements and launches the server
- The webpage should work on any browser on the same network — so the office PC just opens a browser to http://[laptop-ip]:5000
- Handle PLC disconnection gracefully — show last known value with a "DISCONNECTED" warning

Start by asking me for the PLC IP and port. Then run the connectivity test. Go.