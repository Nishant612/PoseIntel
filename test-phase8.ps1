$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$env:COMPOSE_PROJECT_NAME='sqobs'+[guid]::NewGuid().ToString('N').Substring(0,12)
$env:COMPOSE_FILE='compose.yaml;compose.observability.yaml'
$env:COMPOSE_PATH_SEPARATOR=';'
foreach($key in 'REDIS_URL_FILE','DATABASE_URL_FILE','JWT_SECRET_FILE','INFERENCE_KEY_FILE','POSEINTEL_BINDINGS','POSEINTEL_SOURCES','WORKER_SOURCES','WORKER_VIDEO_DIR'){
 [Environment]::SetEnvironmentVariable($key,$null,'Process')
}
$env:POSTGRES_PASSWORD=[guid]::NewGuid().ToString('N')
$env:REDIS_PASSWORD=[guid]::NewGuid().ToString('N')
$env:GRAFANA_PASSWORD=[guid]::NewGuid().ToString('N')
$env:JWT_SECRET=[guid]::NewGuid().ToString('N')
$env:INFERENCE_KEY=[guid]::NewGuid().ToString('N')
$env:PG_PORT='56573'
$env:REDIS_PORT='56574'
$env:DATABASE_URL="postgresql://pose:$($env:POSTGRES_PASSWORD)@127.0.0.1:56573/pose?schema=phase8_test"
$env:REDIS_URL="redis://:$($env:REDIS_PASSWORD)@127.0.0.1:56574/0"
$env:POSEINTEL_OBSERVE='1'
$env:POSEINTEL_METRICS_BIND='127.0.0.1'
$env:OTEL_EXPORTER_OTLP_TRACES_ENDPOINT='http://127.0.0.1:4318/v1/traces'
$env:EVENT_STREAM='pose:test'
$env:CLAIM_MS='1500'
try {
 docker compose up -d --wait postgres redis prometheus grafana jaeger
 if($LASTEXITCODE){throw "Stack startup failed"}
 docker compose exec -T prometheus promtool check config /etc/prometheus/prometheus.yml
 if($LASTEXITCODE){throw "Invalid Prometheus configuration"}
 Set-Location backend
 npm.cmd run migrate
 if($LASTEXITCODE){throw "Migration failed"}
 node test/observe.js
 if($LASTEXITCODE){throw "Observability check failed"}
}finally{
 Set-Location $PSScriptRoot
 docker compose --profile pool down --volumes
 if($LASTEXITCODE){throw "Check test project cleanup"}
}
