param([switch]$PoolOnly, [switch]$SkipPool, [switch]$OutagesOnly)
$ErrorActionPreference='Stop'
$project='poseintelphase5p7'+[guid]::NewGuid().ToString('N').Substring(0,12)
$env:POOL_TEST_PROJECT=$project
$env:POSTGRES_PASSWORD=[guid]::NewGuid().ToString('N')
$env:REDIS_PASSWORD=[guid]::NewGuid().ToString('N')
$env:PG_PORT='56473'
$env:REDIS_PORT='56474'
$env:POSEINTEL_TEST_REDIS='1'
$env:DATABASE_URL="postgresql://pose:$($env:POSTGRES_PASSWORD)@127.0.0.1:56473/pose?schema=phase2_test"
$env:REDIS_URL="redis://:$($env:REDIS_PASSWORD)@127.0.0.1:56474/0"
foreach($name in 'REDIS_URL_FILE','DATABASE_URL_FILE','JWT_SECRET_FILE','INFERENCE_KEY_FILE','POSEINTEL_BINDINGS','POSEINTEL_SOURCES','WORKER_SOURCES','WORKER_VIDEO_DIR'){
 [Environment]::SetEnvironmentVariable($name,$null,'Process')
}
$failures=@()
Set-Location $PSScriptRoot
try{
 docker compose -p $project up -d --wait postgres redis
 if($LASTEXITCODE){throw 'Test services failed'}
 Set-Location backend
 npm.cmd run migrate
 if($LASTEXITCODE){throw 'Migration failed'}
 if(!$PoolOnly){
   if(!$OutagesOnly){
     Push-Location '..\Posture Detection'
     try{
       python -B -m pytest -q --disable-warnings
       if($LASTEXITCODE){$failures+='pytest'}
     }finally{Pop-Location}
     npm.cmd test -- --silent
     if($LASTEXITCODE){$failures+='jest'}
   }
   node test/outages.js
   if($LASTEXITCODE){$failures+='outages'}
 }
 if(!$SkipPool -and !$OutagesOnly){
   node test/pool-smoke.js
   if($LASTEXITCODE){
     $failures+='worker'
     docker compose -p $project --profile pool logs --tail 12 worker
   }
 }
}finally{
 Set-Location $PSScriptRoot
 docker compose -p $project --profile pool down --volumes
 if($LASTEXITCODE){throw "Check cleanup of $project"}
}
if($failures.Count){throw ($failures -join ', ')}
