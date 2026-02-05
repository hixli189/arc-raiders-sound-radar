' CMD açılmadan giriş penceresini açar. Bu dosyaya çift tıkla.
Set fso = CreateObject("Scripting.FileSystemObject")
Set WshShell = CreateObject("WScript.Shell")
Klasor = fso.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = Klasor

pythonwExe = Klasor & "\.venv\Scripts\pythonw.exe"
pythonExe = Klasor & "\.venv\Scripts\python.exe"
launcherPy = Klasor & "\launcher.py"

' 0 = pencere gizli (CMD görünmez), launcher kendi GUI penceresini açar
If fso.FileExists(pythonwExe) Then
  WshShell.Run """" & pythonwExe & """ """ & launcherPy & """", 0, False
ElseIf fso.FileExists(pythonExe) Then
  WshShell.Run """" & pythonExe & """ """ & launcherPy & """", 0, False
Else
  WshShell.Run "pythonw """ & launcherPy & """", 0, False
End If
