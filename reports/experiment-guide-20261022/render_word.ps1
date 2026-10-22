param(
  [string]$DocumentPath = 'C:\pim_gemv\reports\experiment-guide-20261022\地址翻译实验结果与代码导读.docx',
  [string]$PdfPath = 'C:\pim_gemv\.tmp\experiment-guide-20261022\guide-qa.pdf'
)
$ErrorActionPreference = 'Stop'
$wordApp = $null
$wordDoc = $null
try {
  $wordApp = New-Object -ComObject Word.Application
  $wordApp.Visible = $false
  $wordApp.DisplayAlerts = 0
  $wordDoc = $wordApp.Documents.Open($DocumentPath, $false, $true)
  $wordDoc.Repaginate()
  $pages = $wordDoc.ComputeStatistics(2)
  $wordDoc.ExportAsFixedFormat($PdfPath, 17)
  [pscustomobject]@{pages=$pages;pdf=$PdfPath} | ConvertTo-Json -Compress
} finally {
  if ($null -ne $wordDoc) { $wordDoc.Close(0); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($wordDoc) }
  if ($null -ne $wordApp) { $wordApp.Quit(); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($wordApp) }
}
