Unicode true
RequestExecutionLevel user
!include "MUI2.nsh"
!include "x64.nsh"
!include "FileFunc.nsh"
!define APP "CurocX Network"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\CurocXNetwork"
Name "CurocX Network"
OutFile "CurocX-Network-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\CurocX Network"
SetCompressor zlib
BrandingText "CurocX Network  ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "CurocX Network"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "FileDescription" "CurocX Network Windows Kurulumu"
VIAddVersionKey "LegalCopyright" "CurocX"
SilentInstall silent
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Turkish"

Section
  SetOutPath "$INSTDIR"
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/KeepEngine" $1
  IfErrors engine
  IfFileExists "$INSTDIR\bin\curocx-network.exe" resources
engine:
  SetOutPath "$INSTDIR\bin"
  File "payload\bin\curocx-network.exe"
resources:
  ClearErrors
  SetOutPath "$INSTDIR"
  File /r /x curocx-network.exe "payload\*"
  IfErrors failed

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/ExtractOnly" $1
  IfErrors register
  Return
register:
  SetOutPath "$INSTDIR"
  CreateDirectory "$SMPROGRAMS\CurocX Network"
  CreateShortcut "$SMPROGRAMS\CurocX Network\CurocX Network.lnk" "$INSTDIR\CurocX Network.exe"
  CreateShortcut "$SMPROGRAMS\CurocX Network\CurocX Tüm Araçlar.lnk" "$INSTDIR\bin\curocx-network.exe" "desktop"
  ClearErrors
  ${GetOptions} $0 "/NoDesktop" $1
  IfErrors desktop
  Delete "$DESKTOP\CurocX Network.lnk"
  Goto registry
desktop:
  CreateShortcut "$DESKTOP\CurocX Network.lnk" "$INSTDIR\CurocX Network.exe"
registry:
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\CurocX Network.exe"
  WriteRegStr HKCU "${KEY}" "DisplayName" "CurocX Network"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "Publisher" "CurocX"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
  Return
failed:
  SetErrorLevel 2
SectionEnd

Section "Uninstall"
  ReadRegStr $0 HKCU "${KEY}" "InstallLocation"
  StrCmp $0 "$INSTDIR" 0 files
  Delete "$SMPROGRAMS\CurocX Network\CurocX Network.lnk"
  Delete "$SMPROGRAMS\CurocX Network\CurocX Tüm Araçlar.lnk"
  RMDir "$SMPROGRAMS\CurocX Network"
  Delete "$DESKTOP\CurocX Network.lnk"
  DeleteRegKey HKCU "${KEY}"
files:
  !include "remove.nsh"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
