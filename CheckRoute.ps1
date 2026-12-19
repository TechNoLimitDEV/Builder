param([Parameter(Mandatory)][string]$OpenRails, [Parameter(Mandatory)][string]$Content)
$ErrorActionPreference = 'Stop'
$lib = Get-ChildItem -Path $OpenRails -Recurse -Filter Orts.Formats.Msts.dll | Select-Object -First 1
if (!$lib) { throw "Missing Orts.Formats.Msts.dll in $OpenRails" }
[void][Reflection.Assembly]::LoadFrom($lib.FullName)
$r = (Resolve-Path "$Content/ROUTES/RailBuilder").Path
$log = [Diagnostics.TextWriterTraceListener]::new([Console]::Out)
[void][Diagnostics.Trace]::Listeners.Add($log)
[Diagnostics.Trace]::AutoFlush = $true
$trk = [Orts.Formats.Msts.RouteFile]::new("$r\RailBuilder.trk")
$db = [Orts.Formats.Msts.TrackDatabaseFile]::new("$r\RailBuilder.tdb")
$sections = [Orts.Formats.Msts.TrackSectionsFile]::new("$r\OpenRails\tsection.dat")
$sig = [Orts.Formats.Msts.SignalConfigurationFile]::new("$r\sigcfg.dat",$false)
$path = [Orts.Formats.Msts.PathFile]::new("$r\PATHS\Main.pat")
$expected = (Get-Content "$Content/project.json" -Raw -Encoding UTF8 | ConvertFrom-Json).export
if (($db.TrackDB.TrackNodes.Length -ne ($expected.nodes+1)) -or
    ($db.TrackDB.TrItemTable.Length -ne $expected.items) -or
    ($sig.SignalTypes.Count -ne 1)) { throw 'Parsed topology or signal types differ' }
Get-ChildItem "$r\WORLD" -Filter *.w | ForEach-Object { [void][Orts.Formats.Msts.WorldFile]::new($_.FullName) }
Get-ChildItem "$r\TILES" -Filter *.t | ForEach-Object { [void][Orts.Formats.Msts.TerrainFile]::new($_.FullName) }
Get-ChildItem $Content -Recurse -Filter *.s | ForEach-Object { [void][Orts.Formats.Msts.ShapeFile]::new($_.FullName,$false) }
Write-Host "Open Rails parser check completed: $($expected.nodes) nodes and $($expected.items) items"
