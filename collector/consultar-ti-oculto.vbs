' Somente a consulta fixa do agente TI, sem criar janela de console.
Option Explicit
Dim arquivos, shell, pasta, powershell, coletor, comando
Set arquivos = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
pasta = arquivos.GetParentFolderName(WScript.ScriptFullName)
powershell = shell.ExpandEnvironmentStrings("%SystemRoot%") & "\System32\WindowsPowerShell\v1.0\powershell.exe"
coletor = arquivos.BuildPath(pasta, "escutar-agente.ps1")
comando = """" & powershell & """ -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File """ & coletor & """"
' Aguarda para preservar o resultado e a protecao contra instancias simultaneas.
WScript.Quit shell.Run(comando, 0, True)
