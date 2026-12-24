; Setuav Studio Windows installer.
; Built by the release workflow with NSIS 3.x.

Unicode true
SetCompressor /SOLID lzma

!define APP_NAME "Setuav Studio"
!ifndef APP_VERSION
  !error "Pass the release version: makensis /DAPP_VERSION=<version>"
!endif
; The windowed program; setuav-studio.exe beside it is the console command.
!define APP_EXE "Setuav Studio.exe"
!define SOURCE_DIR "..\dist\setuav-studio"
!define REG_UNINSTALL "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}"

!include "MUI2.nsh"

!if /FileExists "..\src\setuav_studio\assets\application\studio.ico"
  !define MUI_ICON "..\src\setuav_studio\assets\application\studio.ico"
  !define MUI_UNICON "..\src\setuav_studio\assets\application\studio.ico"
!endif

!define MUI_FINISHPAGE_RUN "$INSTDIR\${APP_EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "Launch ${APP_NAME}"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Name "${APP_NAME} ${APP_VERSION}"
OutFile "..\dist\setuav-studio-Setup-${APP_VERSION}.exe"
InstallDir "$PROGRAMFILES64\Setuav Studio"
InstallDirRegKey HKLM "Software\${APP_NAME}" "Install_Dir"
RequestExecutionLevel admin
ShowInstDetails show
ShowUnInstDetails show

; Remove the files of the version installed before: one that the new version no
; longer has would stay beside its files and be loaded. Windows refuses to write
; to a program that runs, so a running Studio is noticed before anything is removed.
Function RemoveInstalledVersion
  IfFileExists "$INSTDIR\uninstall.exe" 0 done
  check:
  ClearErrors
  IfFileExists "$INSTDIR\${APP_EXE}" 0 +3
  FileOpen $0 "$INSTDIR\${APP_EXE}" a
  FileClose $0
  IfFileExists "$INSTDIR\setuav-studio.exe" 0 +3
  FileOpen $0 "$INSTDIR\setuav-studio.exe" a
  FileClose $0
  IfErrors 0 remove
  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION \
    "${APP_NAME} is running. Close it, then choose Retry." /SD IDCANCEL IDRETRY check
  Abort "${APP_NAME} is running; nothing was installed."
  remove:
  RMDir /r "$INSTDIR\_internal"
  Delete "$INSTDIR\${APP_EXE}"
  Delete "$INSTDIR\setuav-studio.exe"
  done:
FunctionEnd

Section "Setuav Studio" SecMain
  SectionIn RO
  Call RemoveInstalledVersion
  SetOutPath "$INSTDIR"
  File /r "${SOURCE_DIR}\*"

  WriteUninstaller "$INSTDIR\uninstall.exe"
  WriteRegStr HKLM "Software\${APP_NAME}" "Install_Dir" "$INSTDIR"
  WriteRegStr HKLM "${REG_UNINSTALL}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKLM "${REG_UNINSTALL}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegStr HKLM "${REG_UNINSTALL}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKLM "${REG_UNINSTALL}" "Publisher" "Setuav"
  WriteRegStr HKLM "${REG_UNINSTALL}" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKLM "${REG_UNINSTALL}" "NoModify" 1
  WriteRegDWORD HKLM "${REG_UNINSTALL}" "NoRepair" 1
SectionEnd

Section "Start Menu shortcuts" SecStartMenu
  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\Uninstall.lnk" "$INSTDIR\uninstall.exe"
SectionEnd

Section "Uninstall"
  Delete "$INSTDIR\uninstall.exe"
  RMDir /r "$INSTDIR"
  Delete "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk"
  Delete "$SMPROGRAMS\${APP_NAME}\Uninstall.lnk"
  RMDir "$SMPROGRAMS\${APP_NAME}"
  DeleteRegKey HKLM "${REG_UNINSTALL}"
  DeleteRegKey HKLM "Software\${APP_NAME}"
SectionEnd
