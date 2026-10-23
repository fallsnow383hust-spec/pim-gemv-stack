param([Parameter(Mandatory=$true)][string]$DocumentPath,
      [Parameter(Mandatory=$true)][string]$PdfPath)
$ErrorActionPreference = 'Stop'
$DocumentPath = [IO.Path]::GetFullPath($DocumentPath).Replace('/', '\')
$PdfPath = [IO.Path]::GetFullPath($PdfPath).Replace('/', '\')
$wordApp = $null
$wordDoc = $null
try {
  $wordApp = New-Object -ComObject Word.Application
  $wordApp.Visible = $false
  $wordApp.DisplayAlerts = 0
  $wordDoc = $wordApp.Documents.Open($DocumentPath, $false, $true)
  [void]$wordDoc.Fields.Update()
  foreach ($story in $wordDoc.StoryRanges) { [void]$story.Fields.Update() }
  $wordDoc.Repaginate()
  $pages = $wordDoc.ComputeStatistics(2)
  $wordDoc.ExportAsFixedFormat($PdfPath, 17)
  [pscustomobject]@{pages=$pages;pdf=$PdfPath;source_saved=$false;fields_refreshed_for_render=$true} | ConvertTo-Json -Compress
} finally {
  if ($null -ne $wordDoc) { $wordDoc.Close(0); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($wordDoc) }
  if ($null -ne $wordApp) { $wordApp.Quit(); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($wordApp) }
}
