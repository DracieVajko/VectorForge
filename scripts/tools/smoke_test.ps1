# VectorForge sidecar end-to-end smoke test.
# Starts the FastAPI sidecar, exercises every endpoint group and prints
# INPUT/OUTPUT for each call, then stops the server.
#
# Usage: powershell -File scripts/tools/smoke_test.ps1

$ErrorActionPreference = "Stop"
$backend = Join-Path $PSScriptRoot "..\backend"
$port = 8766
$token = "smoke-test-token-0123456789"
$base = "http://127.0.0.1:$port"
$headers = @{ Authorization = "Bearer $token" }

Remove-Item (Join-Path $env:TEMP "vf-smoke-projects") -Recurse -Force -ErrorAction SilentlyContinue
$env:VECTORFORGE_SESSION_TOKEN = $token
$env:VECTORFORGE_PROJECTS_DIR = Join-Path $env:TEMP "vf-smoke-projects"
$env:VECTORFORGE_MODELS_DIR = Join-Path $env:TEMP "vf-smoke-models"

$server = Start-Process -FilePath (Join-Path $backend ".venv\Scripts\python.exe") `
    -ArgumentList "-m", "uvicorn", "--factory", "app.main:create_app", "--port", "$port", "--host", "127.0.0.1" `
    -WorkingDirectory $backend -PassThru -WindowStyle Hidden
Start-Sleep -Seconds 3

function Show($label, $inputText, $outputText) {
    Write-Host "---------------------------------------------"
    Write-Host ">>> $label"
    if ($null -ne $inputText) { Write-Host "INPUT : $inputText" }
    Write-Host "OUTPUT: $outputText"
}

try {
    Show "GET /health" $null ((Invoke-RestMethod "$base/health") | ConvertTo-Json -Compress)

    Show "GET /api/v1/engines" $null ((Invoke-RestMethod "$base/api/v1/engines" -Headers $headers) | ConvertTo-Json -Compress)

    $hw = Invoke-RestMethod "$base/api/v1/hardware" -Headers $headers
    Show "GET /api/v1/hardware" $null "cores=$($hw.cores) ram=$($hw.ram_gb)GB vram=$($hw.max_vram_gb)GB gpus=$($hw.gpus.Count)"

    Show "GET /api/v1/models" $null ((Invoke-RestMethod "$base/api/v1/models" -Headers $headers) | ConvertTo-Json -Compress -Depth 3)

    Show "GET /api/v1/providers" $null ((Invoke-RestMethod "$base/api/v1/providers" -Headers $headers) | ConvertTo-Json -Compress -Depth 3)

    $workflow = '{"id":"smoke","nodes":[{"id":"a","engine":"vision.analysis"},{"id":"b","engine":"geometry.reconstruct","inputs":["a"]}]}'
    Show "POST /api/v1/workflows/validate" $workflow ((Invoke-RestMethod "$base/api/v1/workflows/validate" -Headers $headers -Method Post -ContentType "application/json" -Body $workflow) | ConvertTo-Json -Compress)

    $created = Invoke-RestMethod "$base/api/v1/projects" -Headers $headers -Method Post -ContentType "application/json" -Body '{"name":"Smoke Demo"}'
    Show "POST /api/v1/projects" '{"name":"Smoke Demo"}' ($created | ConvertTo-Json -Compress)
    $projectId = $created.project_id

    $document = Invoke-RestMethod "$base/api/v1/projects/$projectId" -Headers $headers
    $document.objects = @(
        @{ object_id = "g1"; type = "group"; geometry = @{}; style = @{} },
        @{ object_id = "c1"; type = "primitive"; parent_id = "g1"; geometry = @{ type = "circle"; cx = 100; cy = 100; r = 40 }; style = @{ fill = "#5b8cff" } },
        @{ object_id = "t1"; type = "text"; geometry = @{ type = "text"; x = 100; y = 180; content = "VectorForge" }; style = @{ "font-size" = 18 } }
    )
    $payload = $document | ConvertTo-Json -Depth 8
    Show "PUT /api/v1/projects/$projectId" "document with 3 objects (group + circle + text)" ((Invoke-RestMethod "$base/api/v1/projects/$projectId" -Headers $headers -Method Put -ContentType "application/json" -Body $payload) | ConvertTo-Json -Compress)

    $svg = Invoke-WebRequest -UseBasicParsing "$base/api/v1/projects/$projectId/export/svg" -Headers $headers
    Show "GET /api/v1/projects/$projectId/export/svg" $null $svg.Content

    $manual = Invoke-WebRequest -UseBasicParsing "$base/api/v1/projects/$projectId/manual" -Headers $headers -Method Post -ContentType "application/json" -Body '{"tagline":"Intelligent vector reconstruction"}'
    $manualText = $manual.Content
    $hasBrand = $manualText.Contains("Smoke Demo")
    $hasTagline = $manualText.Contains("Intelligent vector reconstruction")
    $hasGaps = $manualText.Contains("not provided")
    Show "POST /api/v1/projects/$projectId/manual" '{"tagline":"Intelligent vector reconstruction"}' "HTML $($manualText.Length) chars | brand=$hasBrand | tagline=$hasTagline | honest gaps=$hasGaps"

    Invoke-RestMethod "$base/api/v1/projects/$projectId" -Headers $headers -Method Delete
    $remaining = (Invoke-RestMethod "$base/api/v1/projects" -Headers $headers).projects.Count
    Show "DELETE /api/v1/projects/$projectId" $null "deleted | remaining projects: $remaining"

    $unauthorized = try { Invoke-RestMethod "$base/api/v1/engines"; "ALLOWED (BUG)" } catch { "HTTP $([int]$_.Exception.Response.StatusCode)" }
    Show "GET /api/v1/engines without token" "(no Authorization header)" $unauthorized
}
finally {
    Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue
    Remove-Item Env:\VECTORFORGE_SESSION_TOKEN, Env:\VECTORFORGE_PROJECTS_DIR, Env:\VECTORFORGE_MODELS_DIR -ErrorAction SilentlyContinue
}
