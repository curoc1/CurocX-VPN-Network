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
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "CurocX Network kurulumu"
!define MUI_WELCOMEPAGE_TEXT "Uygulama yalnızca bu Windows hesabına kurulacak. Masaüstüne ve Başlat menüsüne kısayollar eklenecek.$\r$\n$\r$\nDevam etmeden önce açıksa CurocX Network'ü kapat."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_FUNCTION Launch
!define MUI_FINISHPAGE_RUN_TEXT "CurocX Network'ü aç"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Turkish"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_OK|MB_ICONSTOP "64 bit Windows gerekiyor."
    Abort
  ${EndIf}
FunctionEnd

Function Launch
  SetOutPath "$INSTDIR"
  Exec '"$INSTDIR\bin\curocx-network.exe" open'
FunctionEnd

Section
  SetOutPath "$INSTDIR"
  File /r "payload\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/ExtractOnly" $1
  IfErrors register
  Return
register:
  SetOutPath "$INSTDIR"
  CreateDirectory "$SMPROGRAMS\CurocX Network"
  CreateShortcut "$SMPROGRAMS\CurocX Network\CurocX Network.lnk" "$INSTDIR\bin\curocx-network.exe" "open"
  CreateShortcut "$SMPROGRAMS\CurocX Network\CurocX Tüm Araçlar.lnk" "$INSTDIR\bin\curocx-network.exe" "desktop"
  CreateShortcut "$DESKTOP\CurocX Network.lnk" "$INSTDIR\bin\curocx-network.exe" "open"
  WriteRegStr HKCU "${KEY}" "DisplayName" "CurocX Network"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "Publisher" "CurocX"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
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
