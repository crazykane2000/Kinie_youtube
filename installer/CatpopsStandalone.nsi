Unicode true
!include "MUI2.nsh"
!include "x64.nsh"
!define APP_NAME "Catpops Media Studio Pro"
!define APP_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\CatpopsMediaStudio"
!define MUI_ABORTWARNING
!define MUI_ICON "..\assets\kinie-yt.ico"
!define MUI_UNICON "..\assets\kinie-yt.ico"
!define MUI_FINISHPAGE_RUN "$INSTDIR\CatpopsMediaStudio.exe"
!define MUI_FINISHPAGE_RUN_NOTCHECKED

Name "${APP_NAME}"
OutFile "${SETUP_EXE}"
InstallDir "$LOCALAPPDATA\Programs\Catpops Media Studio Pro"
RequestExecutionLevel user
SetCompressor /SOLID lzma
VIProductVersion "0.2.1.0"
VIAddVersionKey "ProductName" "${APP_NAME}"
VIAddVersionKey "FileDescription" "Catpops Media Studio Pro Installer"
VIAddVersionKey "FileVersion" "0.2.1"
VIAddVersionKey "ProductVersion" "0.2.1"
VIAddVersionKey "LegalCopyright" "Catpops contributors (GPL-3.0-or-later)"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "INSTALLATION_AGREEMENT.txt"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
    ${IfNot} ${RunningX64}
        MessageBox MB_ICONSTOP "${APP_NAME} requires 64-bit Windows."
        Abort
    ${EndIf}
    SetRegView 64
FunctionEnd

Section "Catpops Media Studio Pro"
    SetOverwrite on
    SetOutPath "$INSTDIR"
    File /r "${APP_BUILD_DIR}\*"
    WriteUninstaller "$INSTDIR\Uninstall.exe"

    CreateDirectory "$SMPROGRAMS\${APP_NAME}"
    CreateShortcut "$SMPROGRAMS\${APP_NAME}\Catpops Media Studio Pro.lnk" "$INSTDIR\CatpopsMediaStudio.exe"
    CreateShortcut "$SMPROGRAMS\${APP_NAME}\Uninstall.lnk" "$INSTDIR\Uninstall.exe"
    WriteRegStr HKCU "${APP_KEY}" "DisplayName" "${APP_NAME}"
    WriteRegStr HKCU "${APP_KEY}" "DisplayVersion" "0.2.1"
    WriteRegStr HKCU "${APP_KEY}" "Publisher" "Catpops"
    WriteRegStr HKCU "${APP_KEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${APP_KEY}" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
    WriteRegDWORD HKCU "${APP_KEY}" "NoModify" 1
    WriteRegDWORD HKCU "${APP_KEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
    SetRegView 64
    Delete "$SMPROGRAMS\${APP_NAME}\Catpops Media Studio Pro.lnk"
    Delete "$SMPROGRAMS\${APP_NAME}\Uninstall.lnk"
    RMDir "$SMPROGRAMS\${APP_NAME}"
    Delete "$INSTDIR\CatpopsMediaStudio.exe"
    Delete "$INSTDIR\LICENSE"
    Delete "$INSTDIR\INSTALLATION_AGREEMENT.txt"
    Delete "$INSTDIR\THIRD_PARTY_NOTICES.txt"
    Delete "$INSTDIR\BUNDLED_COMPONENTS.txt"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir /r "$INSTDIR\_internal"
    RMDir /r "$INSTDIR\engines"
    RMDir /r "$INSTDIR\third-party-licenses"
    DeleteRegKey HKCU "${APP_KEY}"
    RMDir "$INSTDIR"
SectionEnd
