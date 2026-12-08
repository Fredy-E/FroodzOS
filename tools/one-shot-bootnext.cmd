@echo off
rem One-Shot BootNext launcher for the FroodzOS 0.4 test stick (Windows side).
rem Double-click it with the test stick plugged in and the charger connected. It asks for Administrator rights once,
rem shows what it will do, waits for your key press, then runs: fz-stick-test.ps1 OneShot -Yes -Then windows -Restart
rem The laptop restarts into the stick ONCE, runs the whole test by itself and comes back to Windows.
rem The firmware boot order is never changed. Details: docs/DIAGNOSTICS-0.4.md
setlocal
set "HERE=%~dp0"
net session >nul 2>&1
if errorlevel 1 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
if not exist "%HERE%fz-stick-test.ps1" (
    echo fz-stick-test.ps1 is not next to this file.
    pause
    exit /b 1
)
echo.
echo  One-Shot BootNext - FroodzOS 0.4 test
echo  ======================================
echo  This will:
echo    1. check the test stick (label KESTREL_A64, Kingston DataTraveler 3.0, USB),
echo    2. create ONE firmware boot entry for the stick if it does not exist yet,
echo       (it is not added to the normal boot order),
echo    3. leave a request on the stick and arm a ONE-TIME start of the stick,
echo    4. restart this computer in 60 seconds. The test takes about 15 minutes by itself
echo       and the computer comes back to Windows at the end.
echo  Keep the charger plugged in. Cancel after this window closes with:  shutdown /a
echo.
echo  Press any key to go ahead, or close this window to stop.
pause >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%HERE%fz-stick-test.ps1" OneShot -Yes -Then windows -Restart -Delay 60
echo.
echo  Done. If anything above says an error, nothing was restarted. To undo: fz-stick-test.ps1 Cancel
pause
