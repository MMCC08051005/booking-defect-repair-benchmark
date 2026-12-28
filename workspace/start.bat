@echo off
setlocal
set ROOT=%~dp0
set BOOKING_DB=%ROOT%backend\booking.sqlite3
echo Starting backend on http://127.0.0.1:8000 (DB=%BOOKING_DB%)
start "booking-backend" cmd /c "cd /d %ROOT%backend && python -m uvicorn app:app --host 127.0.0.1 --port 8000"
echo Starting frontend on http://127.0.0.1:5173
cd /d %ROOT%frontend
call npm run dev
