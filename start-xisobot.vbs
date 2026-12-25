' Starts Xisobot without a window and opens the admin site when it is ready.
' If it already runs, only opens the admin site. Problems are written to xisobot.log.
Option Explicit
Const ADMIN = "http://127.0.0.1:8766/"
Dim shell, folder, i
Set shell = CreateObject("WScript.Shell")
folder = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = folder

If Not Ready() Then
  shell.Run """" & folder & "\run-xisobot.cmd""", 0, False
  For i = 1 To 90
    WScript.Sleep 1000
    If Ready() Then Exit For
  Next
End If
If Ready() Then
  If WScript.Arguments.Count = 0 Then shell.Run ADMIN
ElseIf WScript.Arguments.Count = 0 Then  ' at sign-in (with an argument) the start may just be slow, and run-xisobot.cmd keeps trying
  MsgBox "Bot ishga tushmadi. Sababi xisobot.log faylida.", 48, "Xisobot"
End If

Function Ready()
  Dim http
  Ready = False
  On Error Resume Next
  Set http = CreateObject("MSXML2.ServerXMLHTTP.6.0")
  http.setTimeouts 1000, 1000, 3000, 3000
  http.open "GET", ADMIN & "login/", False
  http.send
  If Err.Number = 0 Then Ready = (http.status = 200)
End Function
