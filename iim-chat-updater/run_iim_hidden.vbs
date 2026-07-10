' Runs run_iim_scheduled.bat with zero visible window (console or browser).
' This is what Windows Task Scheduler actually invokes.
Set objShell = CreateObject("WScript.Shell")
scriptDir = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
objShell.CurrentDirectory = scriptDir
objShell.Run """" & scriptDir & "\run_iim_scheduled.bat""", 0, True
