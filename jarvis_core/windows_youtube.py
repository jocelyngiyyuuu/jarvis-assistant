"""Verified YouTube playback in an existing Windows Chrome debugging session.

Never restart Chrome or send a global media key: those may affect another app.
"""

import base64
import gzip
import json
import re
import subprocess

from .text import normalize_text


def parse_pc_youtube_command(command):
    plain = normalize_text(command).strip().rstrip('.!?')
    match = re.fullmatch(
        r'(tam dung|dung|tat|pause|phat tiep|tiep tuc|resume|play) '
        r'(?:video(?: (?:youtube|ytb))?|youtube|ytb)(?: (?:tren|o))? (?:pc|windows)', plain,
    )
    if not match:
        return None
    return match[1] in {'phat tiep', 'tiep tuc', 'resume', 'play'}


_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
function Assert-Owner {
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort 9222 -ErrorAction Stop)
    $owners = @($listeners | Select-Object -ExpandProperty OwningProcess -Unique)
    if ($owners.Count -ne 1) { throw 'Cannot identify Chrome debugging process' }
    $proc = Get-CimInstance Win32_Process -Filter ('ProcessId=' + $owners[0])
    $owner = Invoke-CimMethod -InputObject $proc -MethodName GetOwner
    if ($proc.Name -ne 'chrome.exe' -or $owner.ReturnValue -ne 0 -or
        $owner.User -ne $env:USERNAME -or $owner.Domain -ne $env:USERDOMAIN -or
        $proc.CommandLine -notmatch '--remote-debugging-port(?:=|\s+)9222\b' -or
        $proc.CommandLine -notmatch '--user-data-dir(?:=|\s+)') {
        throw 'Cannot verify Chrome process and debugging profile ownership'
    }
}
function Evaluate-Page($page, $expression) {
    $uri = [Uri]$page.webSocketDebuggerUrl
    if ($uri.Scheme -ne 'ws' -or $uri.Host -notin @('localhost','127.0.0.1','[::1]') -or
        $uri.Port -ne 9222 -or $uri.AbsolutePath -ne ('/devtools/page/' + $page.id)) {
        throw 'Invalid Chrome debugging target'
    }
    $socket = [Net.WebSockets.ClientWebSocket]::new()
    $cancel = [Threading.CancellationTokenSource]::new(6000)
    try {
        $socket.ConnectAsync($uri, $cancel.Token).GetAwaiter().GetResult() | Out-Null
        $request = @{id=1; method='Runtime.evaluate'; params=@{
            expression=$expression; returnByValue=$true; awaitPromise=$true
        }} | ConvertTo-Json -Depth 8 -Compress
        $bytes = [Text.Encoding]::UTF8.GetBytes($request)
        $segment = [ArraySegment[byte]]::new($bytes)
        $socket.SendAsync($segment, [Net.WebSockets.WebSocketMessageType]::Text,
            $true, $cancel.Token).GetAwaiter().GetResult() | Out-Null
        do {
            $stream = [IO.MemoryStream]::new()
            try {
                do {
                    $buffer = [byte[]]::new(16384)
                    $received = $socket.ReceiveAsync([ArraySegment[byte]]::new($buffer),
                        $cancel.Token).GetAwaiter().GetResult()
                    if ($received.MessageType -eq [Net.WebSockets.WebSocketMessageType]::Close) {
                        throw 'Chrome debugging socket closed'
                    }
                    $stream.Write($buffer, 0, $received.Count)
                } until ($received.EndOfMessage)
                $reply = [Text.Encoding]::UTF8.GetString($stream.ToArray()) | ConvertFrom-Json
            } finally { $stream.Dispose() }
        } until ($reply.id -eq 1)
        if ($reply.error -or $reply.result.exceptionDetails) { throw 'YouTube evaluation failed' }
        return $reply.result.result.value
    } finally { $socket.Dispose(); $cancel.Dispose() }
}
try {
    Assert-Owner
    $pages = @((Invoke-RestMethod 'http://127.0.0.1:9222/json/list' -TimeoutSec 3) |
        Where-Object { $_.type -eq 'page' -and
            $_.url -match '^https://(?:www\.|m\.)?youtube\.com/' })
    if ($pages.Count -eq 0) { throw 'No YouTube tab in controllable Chrome profile' }
    $candidates = @()
    foreach ($page in $pages) {
        $state = Evaluate-Page $page @'
(() => {
 const v = document.querySelector('video.html5-main-video, video');
 return {url: location.href, hasVideo: !!v, paused: v ? v.paused : null};
})()
'@
        if ($state.hasVideo -and $state.url -ceq $page.url) {
            $candidates += $page
        }
    }
    if ($candidates.Count -ne 1) { throw 'Cannot identify a unique YouTube player' }
    $page = $candidates[0]
    Assert-Owner
    $expected = ConvertTo-Json -InputObject ([string]$page.url) -Compress
    $expression = @'
(async () => {
 const expected = __EXPECTED__;
 if (location.href !== expected || !/^(www\.|m\.)?youtube\.com$/.test(location.hostname))
   return {ok:false, error:'YouTube tab changed before playback control'};
 const v = document.querySelector('video.html5-main-video, video');
 if (!v) return {ok:false, error:'No YouTube player'};
 const shouldPlay = __PLAY__;
 if (shouldPlay) await v.play(); else v.pause();
 await new Promise(resolve => setTimeout(resolve, 350));
 const ok = location.href === expected && v.isConnected && v.paused === !shouldPlay;
 return {ok, paused:v.paused, url:location.href};
})()
'@
    $expression = $expression.Replace('__EXPECTED__', $expected).Replace('__PLAY__', '__ACTION__')
    $result = Evaluate-Page $page $expression
    if ($result.ok -ne $true) { throw 'Could not verify requested YouTube playback state' }
    $result | ConvertTo-Json -Compress
} catch {
    @{ok=$false; error=[string]$_.Exception.Message} | ConvertTo-Json -Compress
    exit 1
}
"""


def build_pc_youtube_command(should_play):
    if type(should_play) is not bool:
        raise ValueError('trạng thái phát video không hợp lệ')
    script = _SCRIPT.replace('__ACTION__', 'true' if should_play else 'false')
    payload = base64.b64encode(gzip.compress(script.encode(), mtime=0)).decode('ascii')
    bootstrap = (
        f"$b=[Convert]::FromBase64String('{payload}');"
        "$m=[IO.MemoryStream]::new($b,0,$b.Length);"
        "$g=[IO.Compression.GzipStream]::new($m,[IO.Compression.CompressionMode]::Decompress);"
        "$r=[IO.StreamReader]::new($g);"
        "& ([ScriptBlock]::Create($r.ReadToEnd()))"
    )
    return ['powershell.exe', '-NoLogo', '-NoProfile', '-NonInteractive',
            '-ExecutionPolicy', 'Bypass', '-Command', f'"{bootstrap}"']


def control_pc_youtube(should_play, user, host):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', user or '') or not re.fullmatch(
        r'[A-Za-z0-9.-]+', host or ''
    ):
        raise ValueError('chưa cấu hình SSH tới PC hợp lệ')
    try:
        result = subprocess.run(
            ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=5',
             '-o', 'ConnectionAttempts=1', f'{user}@{host}',
             *build_pc_youtube_command(should_play)],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=40, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise OSError('không kết nối được SSH tới PC') from error
    if result.returncode != 0:
        raise OSError('SSH hoặc trình phát YouTube trên PC chưa sẵn sàng; '
                      'cần Chrome có cổng điều khiển 9222 và profile riêng')
    try:
        state = json.loads(result.stdout.strip())
    except (ValueError, TypeError) as error:
        raise OSError('PC không trả về trạng thái video hợp lệ') from error
    if (not isinstance(state, dict) or state.get('ok') is not True
            or state.get('paused') is not (not should_play)
            or not re.match(r'^https://(?:www\.|m\.)?youtube\.com/', str(state.get('url', '')))):
        raise OSError('chưa xác minh được trạng thái video YouTube trên PC')
    return state
