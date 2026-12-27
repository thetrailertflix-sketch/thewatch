Set-Location C:\miniapp
while ($true) {
  & "C:\miniapp\venv\Scripts\python.exe" -m uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1 --no-server-header *>> C:\miniapp\data\app.log
  Start-Sleep -Seconds 3
}
