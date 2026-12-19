Add-Type -AssemblyName PresentationFramework
Set-Location $PSScriptRoot
$window = [Windows.Markup.XamlReader]::Parse((Get-Content ./Start.xaml -Raw -Encoding UTF8))
$window.FindName('Launch').Add_Click({
    Start-Process -FilePath python -ArgumentList 'builder.py' -WorkingDirectory $PSScriptRoot -ErrorAction Stop
    $window.Close()
})
$window.FindName('Docs').Add_Click({ Start-Process notepad.exe -ArgumentList 'README.md' })
$window.ShowDialog() | Out-Null
