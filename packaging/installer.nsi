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
; What Windows knows a project file, .suav, by.
!define PROJECT_TYPE "Setuav.Project"
!define REG_CLASSES "Software\Classes"
!define REG_UNINSTALL "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}"

!include "FileFunc.nsh"
!include "MUI2.nsh"

; 1 when Studio updates itself, which starts the installer with /UPDATE: it asks
; nothing, waits for Studio to close and starts the new one.
Var Updating

!if /FileExists "..\src\setuav_studio\assets\application\studio.ico"
  !define MUI_ICON "..\src\setuav_studio\assets\application\studio.ico"
  !define MUI_UNICON "..\src\setuav_studio\assets\application\studio.ico"
!endif

!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_FUNCTION StartStudio
!define MUI_FINISHPAGE_RUN_TEXT "Launch ${APP_NAME}"

!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipWhenUpdating
!insertmacro MUI_PAGE_WELCOME
!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipWhenUpdating
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipWhenUpdating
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

Function .onInit
  StrCpy $Updating 0
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/UPDATE" $1
  IfErrors +2 0
  StrCpy $Updating 1
FunctionEnd

Function SkipWhenUpdating
  StrCmp $Updating 1 0 +2
  Abort
FunctionEnd

; Explorer starts Studio as the user, not as the administrator that installs it.
Function StartStudio
  Exec '"$WINDIR\explorer.exe" "$INSTDIR\${APP_EXE}"'
FunctionEnd

Function .onInstSuccess
  StrCmp $Updating 1 0 +2
  Call StartStudio
FunctionEnd

; Explorer shows the icons, and what opens a file, as they are now.
!macro RefreshFileTypes
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
!macroend

; Remove the files of the version installed before: one that the new version no
; longer has would stay beside its files and be loaded. Windows refuses to write
; to a program that runs, so a running Studio is noticed before anything is removed.
Function RemoveInstalledVersion
  IfFileExists "$INSTDIR\uninstall.exe" 0 done
  ; An update gives Studio 30 seconds to close.
  StrCpy $1 0
  check:
  ClearErrors
  IfFileExists "$INSTDIR\${APP_EXE}" 0 +3
  FileOpen $0 "$INSTDIR\${APP_EXE}" a
  FileClose $0
  IfFileExists "$INSTDIR\setuav-studio.exe" 0 +3
  FileOpen $0 "$INSTDIR\setuav-studio.exe" a
  FileClose $0
  IfErrors 0 remove
  StrCmp $Updating 1 0 ask
  IntCmp $1 60 ask 0 ask
  IntOp $1 $1 + 1
  Sleep 500
  Goto check
  ask:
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
  StrCmp $Updating 1 0 +4
  SetAutoClose true
  ; Listing every file takes far longer than installing them.
  SetDetailsView hide
  SetDetailsPrint none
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

  WriteRegStr HKLM "${REG_CLASSES}\${PROJECT_TYPE}" "" "Setuav Project"
  WriteRegStr HKLM "${REG_CLASSES}\${PROJECT_TYPE}\DefaultIcon" "" '"$INSTDIR\${APP_EXE}",0'
  WriteRegStr HKLM "${REG_CLASSES}\${PROJECT_TYPE}\shell\open\command" "" '"$INSTDIR\${APP_EXE}" "%1"'
  WriteRegStr HKLM "${REG_CLASSES}\.suav" "" "${PROJECT_TYPE}"
  !insertmacro RefreshFileTypes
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
  DeleteRegKey HKLM "${REG_CLASSES}\${PROJECT_TYPE}"
  DeleteRegKey HKLM "${REG_CLASSES}\.suav"
  !insertmacro RefreshFileTypes
SectionEnd
