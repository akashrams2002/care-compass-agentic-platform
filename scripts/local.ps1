param([ValidateSet('Start','Stop','Check')][string]$Mode='Start')
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'env.ps1')
$cfg=Read-RootEnv $root
Import-RootEnv $cfg
$localRoot=Join-Path $root '.local\services'
$statePath=Join-Path $localRoot 'managed.json'
$pgBin=Require-RootValue $cfg 'POSTGRES_BIN'
$dbHost=Require-RootValue $cfg 'DB_HOST';$dbPort=[int](Require-RootValue $cfg 'DB_PORT')
$dbName=Require-RootValue $cfg 'DB_NAME';$dbUser=Require-RootValue $cfg 'DB_USER';$dbPassword=Require-RootValue $cfg 'DB_PASSWORD'
$null=Require-RootValue $cfg 'CARECOMPASS_SESSION_SECRET'
$apiPort=[int](Require-RootValue $cfg 'BACKEND_PORT');$webPort=[int](Require-RootValue $cfg 'FRONTEND_PORT')
$backendHost=Require-RootValue $cfg 'BACKEND_HOST';$frontendHost=Require-RootValue $cfg 'FRONTEND_HOST'
$apiBase=Get-LocalBackendCheckBaseUrl -BackendHost $backendHost -BackendPort $apiPort -LocalCheckHost $cfg.LOCAL_CHECK_HOST -ConfiguredApiUrl $cfg.VITE_API_URL
$webHost=if($frontendHost -in @('0.0.0.0','::')){Require-RootValue $cfg 'LOCAL_CHECK_HOST'}else{$frontendHost}
New-Item -ItemType Directory -Force -Path $localRoot | Out-Null
function Get-PortPid([int]$Port){$line=netstat -ano -p tcp | Select-String (':'+$Port+'\s+.*LISTENING\s+(\d+)$') | Select-Object -First 1;if($line -and $line.Line -match '\s(\d+)$'){return [int]$Matches[1]};return 0}
function Get-State {if(Test-Path $statePath){return Get-Content -Raw $statePath | ConvertFrom-Json};return $null}
function Save-State($State){$State | ConvertTo-Json | Set-Content -LiteralPath $statePath -Encoding UTF8}
function Test-Http([string]$Url){try{$r=Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 3;return $r.StatusCode -ge 200 -and $r.StatusCode -lt 400}catch{return $false}}
function Test-Database {
 & (Join-Path $pgBin 'pg_isready.exe') -h $dbHost -p $dbPort *> $null;if($LASTEXITCODE -ne 0){return $false}
 $env:PGPASSWORD=$dbPassword;$env:PGSSLMODE=$cfg.PGSSLMODE
 try{$identity=& (Join-Path $pgBin 'psql.exe') -X -w -h $dbHost -p $dbPort -U $dbUser -d $dbName -Atqc 'SELECT current_database()';return $LASTEXITCODE -eq 0 -and $identity -eq $dbName}finally{Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue}
}
function Stop-Managed($State){if(!$State){Write-Output 'No Care Compass managed services are recorded.';return};foreach($entry in @(@{Name='frontend';Port=$webPort;Pid=[int]$State.frontendPid},@{Name='backend';Port=$apiPort;Pid=[int]$State.backendPid})){$owner=Get-PortPid $entry.Port;if($owner -and $owner -eq $entry.Pid){Stop-Process -Id $owner -Force -ErrorAction SilentlyContinue;Write-Output "$($entry.Name): stopped managed process $owner"}elseif($owner){Write-Output "$($entry.Name): left alone; port belongs to unmanaged process $owner"}else{Write-Output "$($entry.Name): already stopped"}};Remove-Item -LiteralPath $statePath -Force -ErrorAction SilentlyContinue}
function Test-Services {$db=Test-Database;$api=Test-Http "$apiBase/api/health";$web=Test-Http "http://${webHost}:$webPort/patient";$sim=$false;if($api){try{$r=Invoke-RestMethod "$apiBase/api/iot/config?simulator=true" -TimeoutSec 8;$sim=$r.patients.Count -gt 0 -and $r.assignments.Count -gt 0}catch{}};return [pscustomobject]@{Database=$db;Backend=$api;Frontend=$web;Simulator=$sim}}
if($Mode -eq 'Stop'){Stop-Managed (Get-State);Write-Output 'PostgreSQL remains running; its isolated data is preserved.';exit 0}
if($Mode -eq 'Check'){$status=Test-Services;Write-Output "Database: $(if($status.Database){'CONNECTED'}else{'UNAVAILABLE'})";Write-Output "Backend: $(if($status.Backend){'RUNNING'}else{'STOPPED'})";Write-Output "Frontend: $(if($status.Frontend){'RUNNING'}else{'STOPPED'})";Write-Output "Patient simulator: $(if($status.Simulator){'READY'}else{'NOT READY'})";if(!$status.Database -or !$status.Backend -or !$status.Frontend -or !$status.Simulator){exit 1};exit 0}
if($cfg.CARECOMPASS_LOCAL_DATABASE_ONLY -ne 'true'){throw 'Local startup requires CARECOMPASS_LOCAL_DATABASE_ONLY=true.'}
if(!$env:DATABASE_URL){$env:DATABASE_URL=New-ConfiguredDatabaseUrl -DatabaseHost $dbHost -DatabasePort $dbPort -DatabaseName $dbName -DatabaseUser $dbUser -DatabasePassword $dbPassword}
if($null -eq $cfg.CARECOMPASS_ENABLE_AUTOMATION_SCHEDULER){$env:CARECOMPASS_ENABLE_AUTOMATION_SCHEDULER='false'}
$existing=Get-State
if($existing){
 $status=Test-Services
 $failedChecks=@(Get-FailedLocalServiceChecks -Status $status)
 if($failedChecks.Count -eq 0){Write-Output 'Care Compass services are already running.';exit 0}
 Write-Output ("Existing services failed checks: "+($failedChecks -join ', ')+'. Restarting only managed backend/frontend processes.')
 Stop-Managed $existing
}
$pgPid=Get-PortPid $dbPort
if(!$pgPid){& (Join-Path $root 'scripts\setup-local-postgres.ps1');if($LASTEXITCODE -ne 0){throw 'Isolated PostgreSQL startup failed.'}}
else{Write-Output 'PostgreSQL is already listening; verifying the configured database without changing cluster data.'}
if(!(Test-Database)){throw "Configured database $dbName could not be verified; backend will not start."}
foreach($port in @($apiPort,$webPort)){if(Get-PortPid $port){throw "Configured port $port is occupied by an unmanaged process. Stop it explicitly before local startup."}}
$python=Join-Path $root 'backend\.venv\Scripts\python.exe';if(!(Test-Path $python)){$python='python'}
$backend=Start-Process -FilePath $python -ArgumentList @('-m','uvicorn','app.main:app','--host',$backendHost,'--port',[string]$apiPort) -WorkingDirectory (Join-Path $root 'backend') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $localRoot 'backend.log') -RedirectStandardError (Join-Path $localRoot 'backend-error.log')
# Secrets stay in the backend process and are removed from Vite's environment.
$frontendSecrets=@{};foreach($name in @('DATABASE_URL','DB_PASSWORD','CARECOMPASS_SESSION_SECRET','OPENAI_API_KEY','GEMINI_API_KEY','PGPASSWORD')){if(Test-Path "Env:$name"){$frontendSecrets[$name]=[Environment]::GetEnvironmentVariable($name,'Process');Remove-Item "Env:$name" -ErrorAction SilentlyContinue}}
$env:CARECOMPASS_ENABLE_GEMINI='false'
$frontend=Start-Process -FilePath 'node.exe' -ArgumentList @('scripts/local-vite.mjs') -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $localRoot 'frontend.log') -RedirectStandardError (Join-Path $localRoot 'frontend-error.log')
foreach($name in $frontendSecrets.Keys){[Environment]::SetEnvironmentVariable($name,[string]$frontendSecrets[$name],'Process')};$env:CARECOMPASS_ENABLE_GEMINI=$cfg.CARECOMPASS_ENABLE_GEMINI
Save-State ([pscustomobject]@{backendPid=$backend.Id;frontendPid=$frontend.Id;started=(Get-Date).ToString('o')})
try{
 $apiUrl="$apiBase/api/health";$webUrl="http://${webHost}:$webPort/patient";$apiReady=$false;$webReady=$false
 for($i=0;$i -lt 40;$i++){if(!$apiReady){$apiReady=Test-Http $apiUrl};if(!$webReady){$webReady=Test-Http $webUrl};if($apiReady -and $webReady){break};Start-Sleep -Milliseconds 500}
 if(!$apiReady -or !$webReady){throw 'Service startup timed out; inspect logs under .local\services.'}
 $simulator=Invoke-RestMethod "$apiBase/api/iot/config?simulator=true" -TimeoutSec 10;if(!$simulator.patients.Count -or !$simulator.assignments.Count){throw 'Patient simulator returned no patients or active assignments.'}
 $listenerPid=Get-PortPid $apiPort;Save-State ([pscustomobject]@{backendPid=$listenerPid;frontendPid=(Get-PortPid $webPort);started=(Get-Date).ToString('o')})
 Write-Output "Website: http://${webHost}:$webPort/";Write-Output "Backend health: $apiUrl";Write-Output 'Patient simulator: READY';Write-Output 'Care Compass is running. Use npm run local:stop to stop managed services.'
 try{Start-Process "http://${webHost}:$webPort/";Start-Process "http://${webHost}:$webPort/patient"}catch{}
 while($true){Start-Sleep 5;if(!(Test-Http $apiUrl) -or !(Test-Http $webUrl)){Write-Error 'A managed service stopped responding. Check .local\services logs.';break}}
}catch{$failure=$_;Stop-Managed (Get-State);Write-Output ('STARTUP FAILED: '+$failure.Exception.Message);exit 1}
