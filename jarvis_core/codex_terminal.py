"""Explicit Codex launch requests; task text is data, never shell code."""

import re
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time

from .text import normalize_text


_OPEN = r"(?:mở|mo|mwor|bật|bat|chạy|chay)"
_PREFIX = re.compile(
    rf"^(?:(?:jarvis(?: ơi| oi)?[,!:]?|hãy|hay|vui lòng|vui long|"
    rf"bạn có thể|ban co the|bạn hãy|ban hay|bạn|ban|làm ơn|lam on|"
    rf"(?:giúp|giup|cho) (?:mình|minh|tôi|toi)|"
    rf"(?:tôi|toi|mình|minh) (?:muốn|muon|cần|can))\s+)*"
    rf"(?:{_OPEN}\s+(?:(?:cửa sổ|cua so)\s+)?terminal\s+"
    rf"(?:(?:rồi|roi|và|va)\s+)?{_OPEN}|{_OPEN})\s+codex\b",
    re.IGNORECASE,
)


def parse_codex_request(command):
    """Return the untouched task, empty for a bare launch, or None otherwise."""
    text = str(command).strip()
    match = _PREFIX.match(text)
    if not match:
        return None
    tail = text[match.end():]
    if not tail.strip():
        return ""
    separator = re.match(
        r"(?:\s*:\s*|\s+(?:để|de|đề|rồi nhập|roi nhap|với yêu cầu|voi yeu cau|với nội dung|voi noi dung)\s+)",
        tail, re.IGNORECASE,
    )
    if separator is None:
        return None
    return tail[separator.end():].strip()


def codex_argv(executable, directory, prompt):
    argv = [str(executable), "--cd", str(directory),
            "--sandbox", "workspace-write", "--ask-for-approval", "never"]
    if prompt:
        argv.extend(["--", prompt])
    return argv


def parse_codex_control(command):
    text = str(command).strip()
    plain = normalize_text(text)
    if plain in {'xem codex', 'doc codex', 'ket qua codex', 'trang thai codex'}:
        return 'read', ''
    if plain in {'tat codex', 'dong codex', 'thoat codex'}:
        return 'close', ''
    if plain in {'dung codex', 'ngat codex'}:
        return 'key', 'Escape'
    match = re.fullmatch(r'codex (?:nhan|bam) (enter|escape|esc|len|xuong|ctrl\+c)', plain)
    if match:
        return 'key', match[1]
    match = re.match(
        r'^(?:nhập(?: vào)? codex|nhap(?: vao)? codex|gửi codex|gui codex|'
        r'codex nhập|codex nhap|codex)\s*:\s*', text, re.I)
    if match:
        return 'send', text[match.end():].strip()
    return None


class CodexSession:
    """One private tmux pane running Codex directly, with no fallback shell."""

    def __init__(self, socket_dir=None):
        self.socket_dir = Path(socket_dir or
            Path(os.getenv('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')) / 'jarvis-codex')
        self.socket = self.socket_dir / 'tmux.sock'
        self.lock = threading.RLock()

    def _binary(self):
        binary = shutil.which('tmux')
        fallback = Path.home() / '.local/lib/jarvis-tmux/usr/bin/tmux'
        if not binary and os.access(fallback, os.X_OK):
            binary = str(fallback)
        if not binary:
            raise OSError('Chưa cài tmux để điều khiển phiên Codex.')
        return binary

    def _run(self, *args, check=True):
        self.socket_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.socket_dir.stat().st_uid != os.getuid():
            raise OSError('Thư mục phiên Codex không thuộc người dùng hiện tại.')
        self.socket_dir.chmod(0o700)
        result = subprocess.run([self._binary(), '-u', '-S', str(self.socket), *args],
                                capture_output=True, text=True, timeout=8)
        if check and result.returncode:
            raise OSError('Không thao tác được với phiên Codex; hãy mở lại Codex.')
        return result

    def _session(self):
        result = self._run('list-panes', '-t', 'jarvis-codex:0.0',
                           '-F', '#{pane_pid} #{pane_dead}', check=False)
        if result.returncode:
            return None
        try:
            pid, dead = result.stdout.strip().split()
            if dead == '0' and (Path('/proc') / pid / 'exe').resolve().name == 'codex':
                return 'jarvis-codex:0.0'
        except (ValueError, OSError):
            pass
        return None

    def _require(self):
        session = self._session()
        if not session:
            raise OSError('Chưa có phiên Codex do Jarvis quản lý. Hãy gửi: mở codex.')
        return session

    def start(self, executable, directory, prompt):
        with self.lock:
            if self._session():
                if prompt:
                    self.send(prompt)
                return False
            # Multiple argv entries make tmux exec Codex directly, without a shell.
            self._run('-f', '/dev/null', 'new-session', '-d', '-s', 'jarvis-codex',
                      '-x', '120', '-y', '40', '-c', str(directory),
                      *codex_argv(executable, directory, prompt))
            self._run('set-option', '-t', 'jarvis-codex', 'remain-on-exit', 'off')
            for _ in range(30):
                if self._session():
                    return True
                time.sleep(0.1)
            raise OSError('Codex chưa khởi động được; hãy kiểm tra đăng nhập Codex.')

    def attach_argv(self):
        with self.lock:
            self._require()
            return [self._binary(), '-u', '-S', str(self.socket),
                    'attach-session', '-t', 'jarvis-codex']

    def send(self, text):
        if not text or len(text) > 12000 or any(
                ord(char) < 32 and char not in '\n\t' for char in text):
            raise ValueError('Yêu cầu Codex cần 1–12000 ký tự và không chứa phím điều khiển.')
        with self.lock:
            session = self._require()
            if '\n' not in text and '\t' not in text:
                # Literal typing also activates native slash-command menus.
                self._run('send-keys', '-t', session, '-l', '--', text)
            else:
                with tempfile.NamedTemporaryFile(dir=self.socket_dir, delete=False) as buffer:
                    path = Path(buffer.name)
                    buffer.write(text.encode())
                try:
                    self._run('load-buffer', '-b', 'jarvis-input', str(path))
                    self._run('paste-buffer', '-d', '-p', '-b', 'jarvis-input', '-t', session)
                finally:
                    path.unlink(missing_ok=True)
            time.sleep(0.2)
            self._require()
            self._run('send-keys', '-t', session, 'Enter')

    def key(self, key):
        key_names = {'enter': 'Enter', 'escape': 'Escape', 'esc': 'Escape',
                     'Escape': 'Escape', 'len': 'Up', 'xuong': 'Down', 'ctrl+c': 'C-c'}
        with self.lock:
            self._run('send-keys', '-t', self._require(), key_names[key])

    def close(self):
        with self.lock:
            self._require()
            self._run('kill-session', '-t', 'jarvis-codex')

    def read(self):
        with self.lock:
            text = self._run('capture-pane', '-p', '-t', self._require(), '-S', '-100').stdout.strip()
            return '\n'.join(text.splitlines()[-65:])[-5500:] or '(Codex chưa có nội dung.)'


def cleanup_codex_screenshots(directory, *, now=None, max_age=1800):
    """Delete only feature-owned screenshots older than thirty minutes."""
    now = time.time() if now is None else now
    count = 0
    for path in Path(directory).glob('codex-screen-*.png'):
        try:
            if not path.is_symlink() and path.is_file() and now - path.stat().st_mtime >= max_age:
                path.unlink()
                count += 1
        except OSError:
            continue
    return count
