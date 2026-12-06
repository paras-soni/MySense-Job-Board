@echo off
rem Run once as administrator. Opens port 8000 to the local subnet only.
netsh advfirewall firewall delete rule name="Job Sheets 8000" >nul 2>&1
netsh advfirewall firewall add rule name="Job Sheets 8000" dir=in action=allow protocol=TCP localport=8000 remoteip=localsubnet profile=any
pause
