"""Open the configured document in the signed-in Windows user's browser."""
import base64
import os
import re
import subprocess

from .text import normalize_text

COMMANDS = {
    "mo tai lieu pc": "open",
    "mo tai lieu tren windows": "open",
    "lich mo tai lieu pc": "status",
    "bat lich mo tai lieu pc": "enable",
    "tat lich mo tai lieu pc": "disable",
}


def parse_command(text):
    return COMMANDS.get(normalize_text(text).rstrip(".!?"))


_BASE = r"""
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$svc=New-Object -ComObject Schedule.Service
$svc.Connect()
$root=$svc.GetFolder('\')
$name='Jarvis-DailyDoc'
$marker=Join-Path $env:LOCALAPPDATA 'Jarvis\DailyDoc\last.txt'
"""
# Store the date only after Windows accepts the HTTPS launch. Both tasks run
# with a normal interactive token, never in the SSH service desktop.
_PLAYER = r"""
$ErrorActionPreference='Stop'
$dir=Join-Path $env:LOCALAPPDATA 'Jarvis\DailyDoc'
[void][IO.Directory]::CreateDirectory($dir)
$file=Join-Path $dir 'last.txt'
$day=(Get-Date).ToString('yyyy-MM-dd')
if($auto -and [IO.File]::Exists($file) -and [IO.File]::ReadAllText($file) -eq $day){return}
Start-Process -FilePath '__URL__'
[IO.File]::WriteAllText($file,$day)
"""
_INSTALL_TEMPLATE = r"""
$user=[Security.Principal.WindowsIdentity]::GetCurrent().Name
$player=@'
__PLAYER__
'@
foreach($auto in @($false,$true)){
 $id=if($auto){$name}else{$name+'-Open'}
 $t=$svc.NewTask(0)
 $t.RegistrationInfo.Description='Jarvis Google Docs launcher for the current Windows user'
 $t.Principal.UserId=$user
 $t.Principal.LogonType=3
 $t.Principal.RunLevel=0
 $t.Settings.DisallowStartIfOnBatteries=$false
 $t.Settings.StopIfGoingOnBatteries=$false
 $t.Settings.ExecutionTimeLimit='PT2M'
 $t.Settings.MultipleInstances=2
 if($auto){
  $tr=$t.Triggers.Create(9)
  $tr.UserId=$user
  $tr.Delay='PT8S'
 }
 $a=$t.Actions.Create(0)
 $a.Path=$env:SystemRoot+'\System32\WindowsPowerShell\v1.0\powershell.exe'
 $code='$auto=$'+$auto.ToString()+';'+($player.Trim() -replace '[\r\n]+',';')
 $a.Arguments='-NoProfile -NonInteractive -WindowStyle Hidden -Command "'+$code+'"'
 [void]$root.RegisterTaskDefinition($id,$t,2,$user,$null,3)
}
""".replace("__PLAYER__", _PLAYER.strip())
_STATUS = r"""
$job=$root.GetTask($name)
if($job.Enabled){'enabled'}else{'disabled'}
if(Test-Path -LiteralPath $marker){[IO.File]::ReadAllText($marker)}
"""
_OPEN = r"""
$job=$root.GetTask($name+'-Open')
$run=$job.Run($null)
for($i=0;$i -lt 40;$i++){
 Start-Sleep -Milliseconds 250
 $job=$root.GetTask($name+'-Open')
 if($job.State -eq 3 -and $job.LastTaskResult -eq 0){'opened';return}
}
throw 'No interactive browser launch'
"""


def installation_script():
    url = os.environ.get("JARVIS_DAILY_DOC_URL", "").strip()
    if not re.fullmatch(r"https://docs\.google\.com/document/d/[\w-]+/edit(?:\?[\w.=&%-]+)?", url):
        raise ValueError("Set JARVIS_DAILY_DOC_URL to a Google Docs edit URL")
    script = _INSTALL_TEMPLATE.replace("__URL__", url)
    dots = os.environ.get("JARVIS_DAILY_DOTS_URL", "").strip()
    if dots:
        if not re.fullmatch(r"https://chatgpt\.com/dots/[a-f0-9]{64}~[a-f0-9]{32}", dots):
            raise ValueError("Invalid JARVIS_DAILY_DOTS_URL")
        # Only the automatic task opens the additional page.
        launch = f"Start-Process -FilePath '{url}'"
        script = script.replace(launch, launch + "\nif($auto){Start-Process -FilePath '" + dots + "'}")
    return script


def remote(script, user, host):
    if not re.fullmatch(r"[\w.-]+", user) or not re.fullmatch(r"[\w.-]+", host):
        raise ValueError("Invalid Windows host")
    payload = base64.b64encode((_BASE + script).encode("utf-16-le")).decode()
    result = subprocess.run(
        ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
         "-o", "StrictHostKeyChecking=yes", "-l", user, "--", host,
         "powershell.exe -NoProfile -NonInteractive -EncodedCommand " + payload],
        capture_output=True, text=True, errors="replace", timeout=22, check=True,
    )
    return result.stdout.strip().splitlines()


def control(action, user, host):
    script = {
        "open": _OPEN,
        "enable": "$root.GetTask($name).Enabled=$true\n" + _STATUS,
        "disable": "$root.GetTask($name).Enabled=$false\n" + _STATUS,
        "status": _STATUS,
    }[action]
    lines = remote(script, user, host)
    if lines == ["opened"]:
        return "Windows đã nhận lệnh mở tài liệu."
    if not lines or lines[0] not in ("enabled", "disabled"):
        raise OSError("Unexpected task status")
    state = "đang bật" if lines[0] == "enabled" else "đang tắt"
    last = f" Lần mở gần nhất qua Jarvis là {lines[1]}." if len(lines) > 1 else ""
    return f"Lịch mở tài liệu khi đăng nhập Windows lần đầu mỗi ngày {state}.{last}"
