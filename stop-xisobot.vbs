' Stops Xisobot. It finishes what it is doing and closes within a few seconds.
Option Explicit
Dim files, folder, request, i
Set files = CreateObject("Scripting.FileSystemObject")
folder = files.GetParentFolderName(WScript.ScriptFullName)
request = folder & "\stop-request"
files.CreateTextFile(request, True).Close
For i = 1 To 180
  WScript.Sleep 500
  If Not files.FileExists(request) Then
    If WScript.Arguments.Count = 0 Then MsgBox "Bot to'xtatildi.", 64, "Xisobot"
    WScript.Quit
  End If
Next
files.DeleteFile request
MsgBox "Bot javob bermadi. U ishlamayotgan bo'lishi mumkin.", 48, "Xisobot"
