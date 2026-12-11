$ErrorActionPreference = 'Stop'
$linuxProjectPath = (& wsl -d Ubuntu-24.04 -- wslpath -a -u $PSScriptRoot).Trim()
if ($LASTEXITCODE -ne 0) { throw 'WSL Ubuntu-24.04 경로 변환에 실패했습니다.' }
Write-Host 'Photo3D: http://127.0.0.1:8765  (종료: Ctrl+C)'
& wsl -d Ubuntu-24.04 --cd $linuxProjectPath -- bash -lc 'exec "$HOME/.venvs/photo3d-cpu/bin/python" -u -m photo3d.server --port 8765'
exit $LASTEXITCODE
