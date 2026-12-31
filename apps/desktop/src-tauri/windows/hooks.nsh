; Runs after the uninstaller. The app itself creates the Start Menu and
; Startup shortcuts (integration.rs), so the stock uninstaller does not know
; about them. Skipped during an update so the user's choices stay.
!macro NSIS_HOOK_POSTUNINSTALL
  ${If} $UpdateMode <> 1
    Delete "$APPDATA\Microsoft\Windows\Start Menu\Programs\VectorForge.lnk"
    Delete "$APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\VectorForge.lnk"
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder" "VectorForge.lnk"
    DeleteRegKey HKCU "Software\VectorForge\VectorForge"
    DeleteRegKey /ifempty HKCU "Software\VectorForge"
  ${EndIf}
!macroend
