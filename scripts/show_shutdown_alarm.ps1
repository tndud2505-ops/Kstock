param(
    [string]$Message = "Shutdown reminder. Please check any running KIWOM tasks before the PC turns off."
)

$ErrorActionPreference = "Continue"

try {
    [System.Media.SystemSounds]::Exclamation.Play()
} catch {
}

try {
    Add-Type -AssemblyName PresentationFramework
    [System.Windows.MessageBox]::Show($Message, "KIWOM Shutdown Reminder", "OK", "Warning") | Out-Null
} catch {
    try {
        msg * $Message
    } catch {
    }
}
