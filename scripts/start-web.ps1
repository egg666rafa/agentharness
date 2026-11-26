param([ValidateRange(1024,65535)][int]$Port = 8765, [string]$ExecutionImage, [ValidateRange(1,4)][int]$MaxConcurrentTasks = 2, [string]$Config, [string]$Storage, [switch]$LearningResources)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Project .venv is missing. See README.' }
Set-Location -LiteralPath $root
$arguments = @('-m','agentharness','web','--port',[string]$Port,'--max-concurrent-tasks',[string]$MaxConcurrentTasks)
if ($Config) { $arguments += @('--config',$Config) }
if ($Storage) { $arguments += @('--storage',$Storage) }
if ($LearningResources) { $arguments += '--learning-resources' }
if ($ExecutionImage) { $arguments += @('--execution-image',$ExecutionImage) }
& $python @arguments
exit $LASTEXITCODE
