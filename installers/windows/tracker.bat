@echo off
rem Admin commands, for example:  tracker.bat reset-password admin
"%~dp0runtime\python.exe" "%~dp0manage.py" --data "%ProgramData%\AuditTracker" %*
