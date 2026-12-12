import difflib
import json
import os
import platform
import subprocess
import threading
import time
import urllib.request
import uuid
from pathlib import Path

import numpy as np
import psutil

APP_DIR = Path(__file__).resolve().parent
CHATS_DIR = APP_DIR / "chats"
SERVER_LOG = APP_DIR / "polystrata_server.log"
POLY_DIR = Path(r"C:\PolyStrata\terminal")
VENV_PY = POLY_DIR / ".venv" / "Scripts" / "python.exe"
SERVER_PY = POLY_DIR / "serve" / "server.py"
MODEL_CFG = POLY_DIR / "strata-qwen4-ud-q4_k_xl.json"

API_PORT = 8081
API_BASE = f"http://127.0.0.1:{API_PORT}"
DEFAULT_WORKSPACE = str(Path.home())
MAX_TOOL_STEPS = 20
SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", "dist", "build", ".next", "$RECYCLE.BIN", "System Volume Information"}
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class ModelManager:
    def __init__(self):
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._state = "stopped"

    def _health_ok(self) -> dict | None:
        try:
            with urllib.request.urlopen(f"{API_BASE}/health", timeout=1.5) as r:
                d = json.loads(r.read().decode("utf-8"))
                if d.get("status") == "ok":
                    return d
        except Exception:
            pass
        return None

    def status(self) -> dict:
        h = self._health_ok()
        if h:
            self._state = "running"
            return {"state": "running", "health": h}
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return {"state": "starting", "health": None}
            self._proc = None
            if self._state != "stopping":
                self._state = "stopped"
            return {"state": self._state, "health": None}

    def start(self) -> dict:
        if self._health_ok():
            self._state = "running"
            return {"ok": True, "state": "running"}
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return {"ok": True, "state": "starting"}
            env = os.environ.copy()
            env["PYTHONUTF8"] = "1"
            self._state = "starting"
            log_fh = None
            try:
                log_fh = open(SERVER_LOG, "wb")
            except Exception:
                log_fh = None
            try:
                self._proc = subprocess.Popen(
                    [str(VENV_PY), str(SERVER_PY), "--engine", "strata", "--config", str(MODEL_CFG), "--port", str(API_PORT)],
                    cwd=str(POLY_DIR),
                    env=env,
                    stdout=log_fh if log_fh is not None else subprocess.DEVNULL,
                    stderr=subprocess.STDOUT if log_fh is not None else subprocess.DEVNULL,
                    creationflags=CREATE_NO_WINDOW,
                )
            finally:
                if log_fh is not None:
                    try:
                        log_fh.close()
                    except Exception:
                        pass
            return {"ok": True, "state": "starting"}

    def stop(self) -> dict:
        with self._lock:
            self._state = "stopping"
            if self._proc is not None:
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=3)
                except Exception:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
                self._proc = None
        for p in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                nm = (p.info.get("name") or "").lower()
                cmd = " ".join(p.info.get("cmdline") or []).lower()
                if "strata-poly" in nm or "strata-vision" in nm or ("server.py" in cmd and str(API_PORT) in cmd):
                    p.terminate()
            except Exception:
                pass
        time.sleep(0.4)
        for p in psutil.process_iter(["pid", "name"]):
            try:
                nm = (p.info.get("name") or "").lower()
                if "strata-poly" in nm or "strata-vision" in nm:
                    p.kill()
            except Exception:
                pass
        self._state = "stopped"
        return {"ok": True, "state": "stopped"}


class UndoStore:
    """Stores pre-edit snapshots for one-click file rollback + unified diff generation."""
    def __init__(self):
        self._lock = threading.Lock()
        self._snaps: dict[str, dict] = {}

    def record(self, path: Path, existed: bool, old_content: str, new_content: str | None) -> tuple[str, str]:
        uid = uuid.uuid4().hex[:10]
        diff_lines = list(difflib.unified_diff(
            (old_content or "").splitlines(),
            (new_content or "").splitlines(),
            fromfile=f"a/{path.name}",
            tofile=f"b/{path.name}",
            lineterm="",
            n=2,
        ))
        diff_text = "\n".join(diff_lines[:40])
        if len(diff_lines) > 40:
            diff_text += f"\n... (+ ещё {len(diff_lines) - 40} строк)"
        with self._lock:
            self._snaps[uid] = {
                "path": str(path),
                "existed": existed,
                "old_content": old_content,
                "reverted": False,
            }
        return uid, diff_text

    def revert(self, uid: str) -> tuple[bool, str, str | None]:
        with self._lock:
            snap = self._snaps.get(uid)
            if not snap:
                return False, "Снимок для отката не найден (доступен только в текущей сессии).", None
            if snap["reverted"]:
                return False, "Эта правка уже была отменена.", None
            p = Path(snap["path"])
            try:
                if snap["existed"]:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(snap["old_content"], encoding="utf-8")
                    snap["reverted"] = True
                    return True, f"Откачено: восстановлен {p.name}", str(p)
                else:
                    if p.exists():
                        p.unlink()
                    snap["reverted"] = True
                    return True, f"Откачено: удалён созданный файл {p.name}", f"__DELETED__:{p}"
            except Exception as e:
                return False, f"Ошибка отката: {e}", None


UNDO_STORE = UndoStore()


class ChatStore:
    """Persists multiple chat sessions under desktop_app/chats/*.json."""
    def __init__(self, directory: Path = CHATS_DIR):
        self.dir = directory
        self.dir.mkdir(parents=True, exist_ok=True)

    def _path(self, cid: str) -> Path:
        safe = "".join(c for c in cid if c.isalnum() or c in ("-", "_"))
        return self.dir / f"{safe}.json"

    def list_chats(self) -> list[dict]:
        items = []
        for f in self.dir.glob("*.json"):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                items.append({
                    "id": d.get("id", f.stem),
                    "title": d.get("title", "Новый чат"),
                    "updated_at": d.get("updated_at", 0),
                })
            except Exception:
                pass
        items.sort(key=lambda x: x["updated_at"], reverse=True)
        return items

    def create(self, title: str = "Новый чат") -> dict:
        cid = uuid.uuid4().hex[:10]
        chat = {
            "id": cid,
            "title": title,
            "updated_at": time.time(),
            "history": [],
            "html_blocks": [],
            "code_snippets": [],
        }
        self.save(chat)
        return chat

    def load(self, cid: str) -> dict | None:
        p = self._path(cid)
        if not p.is_file():
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None

    def save(self, chat: dict):
        chat["updated_at"] = time.time()
        # Strip base64 images from saved history to keep chat files light and fast
        clean_hist = []
        for m in chat.get("history", []):
            if isinstance(m.get("content"), list):
                text_only = " ".join(part.get("text", "") for part in m["content"] if part.get("type") == "text")
                clean_hist.append({**m, "content": (text_only + " [изображение]").strip()})
            else:
                clean_hist.append(m)
        payload = {**chat, "history": clean_hist}
        self._path(chat["id"]).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def delete(self, cid: str):
        p = self._path(cid)
        if p.exists():
            p.unlink()


class VoiceRecorder:
    """Offline Russian/English microphone dictation using sounddevice + faster-whisper (base int8)."""
    def __init__(self):
        self._frames: list[np.ndarray] = []
        self._stream = None
        self._model = None
        self._model_lock = threading.Lock()
        self.target_rate = 16000
        self.record_rate = 16000
        self.recording = False

    def start(self):
        import sounddevice as sd
        self._frames = []
        self.recording = False

        rates = [16000]
        try:
            dev_info = sd.query_devices(kind="input")
            nat = int(round(float(dev_info.get("default_samplerate") or 44100)))
            if nat not in rates:
                rates.append(nat)
        except Exception:
            pass
        for fallback in (44100, 48000):
            if fallback not in rates:
                rates.append(fallback)

        def cb(indata, _frames, _time, _status):
            if self.recording:
                self._frames.append(indata.copy())

        last_err = None
        stream = None
        for sr in rates:
            try:
                stream = sd.InputStream(samplerate=sr, channels=1, dtype="float32", callback=cb)
                self.record_rate = sr
                self.recording = True
                stream.start()
                self._stream = stream
                return
            except Exception as e:
                last_err = e
                self.recording = False
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
                    stream = None
        raise RuntimeError(f"Не удалось открыть микрофон: {last_err}")

    def cancel(self):
        self.recording = False
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        self._frames = []

    def transcribe_array(self, audio: np.ndarray, sample_rate: int = 16000) -> str:
        arr = np.asarray(audio, dtype=np.float32).flatten()
        if arr.size < int(sample_rate * 0.2):
            return ""
        if sample_rate != self.target_rate:
            n_out = max(1, int(round(arr.size * self.target_rate / sample_rate)))
            arr = np.interp(
                np.linspace(0, arr.size - 1, n_out),
                np.arange(arr.size),
                arr,
            ).astype(np.float32)
        arr = np.clip(arr, -1.0, 1.0)
        with self._model_lock:
            if self._model is None:
                from faster_whisper import WhisperModel
                self._model = WhisperModel("base", device="cpu", compute_type="int8")
            segments, _info = self._model.transcribe(arr, vad_filter=True)
            return " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()

    def stop_and_transcribe(self) -> str:
        self.recording = False
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        if not self._frames:
            return ""
        audio = np.concatenate(self._frames, axis=0).flatten()
        self._frames = []
        return self.transcribe_array(audio, self.record_rate)


TOOLS = [
    {"type": "function", "function": {"name": "get_system_info", "description": "Inspect the user's PC: OS, CPU, RAM, NVIDIA GPU/VRAM/temp, disks.", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "list_processes", "description": "List top running processes sorted by RAM.", "parameters": {"type": "object", "properties": {"filter": {"type": "string"}}}}},
    {"type": "function", "function": {"name": "list_files", "description": "List files and directories inside a folder.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "find_files", "description": "Find files matching a glob pattern (e.g. '*.py').", "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}}, "required": ["pattern"]}}},
    {"type": "function", "function": {"name": "search_files", "description": "Case-insensitive text search across code/text files.", "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "path": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {"name": "read_file", "description": "Read a UTF-8 text file with line numbers.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "write_file", "description": "Create or overwrite a UTF-8 text file.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "edit_file", "description": "Replace exact old_text with new_text in a file.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"}}, "required": ["path", "old_text", "new_text"]}}},
    {"type": "function", "function": {"name": "delete_file", "description": "Delete a file (asks user confirmation).", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
]

RUN_CMD_TOOL = {
    "type": "function",
    "function": {
        "name": "run_command",
        "description": "Run a PowerShell command in the workspace (asks user confirmation).",
        "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
    },
}


def get_gpu_info() -> dict | None:
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=2.5, creationflags=CREATE_NO_WINDOW,
        )
        if r.returncode == 0 and r.stdout.strip():
            parts = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
            if len(parts) >= 5:
                return {
                    "name": parts[0],
                    "util_pct": int(float(parts[1])),
                    "vram_used_mb": int(float(parts[2])),
                    "vram_total_mb": int(float(parts[3])),
                    "temp_c": int(float(parts[4])),
                }
    except Exception:
        pass
    return None


def collect_sysinfo(workspace: str = DEFAULT_WORKSPACE) -> dict:
    vm = psutil.virtual_memory()
    disks = []
    for part in psutil.disk_partitions(all=False):
        try:
            u = psutil.disk_usage(part.mountpoint)
            disks.append({"mount": part.mountpoint, "free_gb": round(u.free / (1024 ** 3), 1), "total_gb": round(u.total / (1024 ** 3), 1)})
        except Exception:
            pass
    return {
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "hostname": platform.node(),
        "user": os.environ.get("USERNAME", ""),
        "cpu_pct": psutil.cpu_percent(interval=None),
        "cpu_cores": psutil.cpu_count(logical=False),
        "cpu_threads": psutil.cpu_count(logical=True),
        "ram_used_gb": round(vm.used / (1024 ** 3), 1),
        "ram_total_gb": round(vm.total / (1024 ** 3), 1),
        "gpu": get_gpu_info(),
        "disks": disks,
        "workspace": workspace,
    }


def is_binary_file(fp: Path) -> bool:
    try:
        with open(fp, "rb") as f:
            chunk = f.read(4096)
        return b"\x00" in chunk
    except Exception:
        return True


def global_search(workspace: str, query: str, max_hits: int = 120) -> list[dict]:
    q = (query or "").strip().lower()
    if not q:
        return []
    root = Path(workspace).resolve()
    if not root.is_dir():
        return []
    results = []
    for fp in root.rglob("*"):
        if any(part in SKIP_DIRS for part in fp.parts) or not fp.is_file():
            continue
        try:
            if fp.stat().st_size > 1_500_000 or is_binary_file(fp):
                continue
            lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            continue
        rel = str(fp.relative_to(root))
        for idx, line in enumerate(lines, 1):
            if q in line.lower():
                results.append({"path": str(fp), "rel": rel, "line": idx, "text": line.strip()[:160]})
                if len(results) >= max_hits:
                    return results
    return results


def is_inside_workspace(p: Path, workspace: str) -> bool:
    try:
        p.resolve().relative_to(Path(workspace).resolve())
        return True
    except ValueError:
        return False


def resolve_path(workspace: str, rel_path: str, full_pc: bool) -> Path:
    root = Path(workspace).resolve()
    raw = (rel_path or ".").strip()
    candidate = Path(raw).resolve() if Path(raw).is_absolute() else (root / raw).resolve()
    if not full_pc and not is_inside_workspace(candidate, workspace):
        raise ValueError(f"Путь '{rel_path}' вне папки проекта. Включите «Полный доступ к ПК».")
    return candidate


def display_rel(p: Path, workspace: str) -> str:
    try:
        return str(p.relative_to(Path(workspace).resolve()))
    except Exception:
        return str(p)


def needs_approval(name: str, args: dict, workspace: str, full_pc: bool) -> tuple[bool, str]:
    if name == "run_command":
        return True, f"Выполнить команду PowerShell:\n{args.get('command', '')}"
    if name == "delete_file":
        return True, f"Удалить файл:\n{args.get('path', '')}"
    if name in ("write_file", "edit_file") and full_pc:
        try:
            p = resolve_path(workspace, args.get("path", ""), full_pc=True)
            if not is_inside_workspace(p, workspace):
                return True, f"Изменить файл ВНЕ папки проекта ({name}):\n{p}"
        except Exception:
            pass
    return False, ""


def execute_tool(name: str, args: dict, workspace: str, allow_shell: bool, full_pc: bool) -> tuple[str, str | None, dict | None]:
    """Returns (result_text, touched_file_path_or_None, diff_info_or_None)."""
    try:
        if name == "get_system_info":
            return json.dumps(collect_sysinfo(workspace), ensure_ascii=False, indent=2), None, None
        if name == "list_processes":
            flt = (args.get("filter") or "").strip().lower()
            procs = []
            for p in psutil.process_iter(["pid", "name", "memory_info"]):
                try:
                    nm = p.info["name"] or ""
                    if flt and flt not in nm.lower():
                        continue
                    mb = round((p.info["memory_info"].rss if p.info["memory_info"] else 0) / (1024 ** 2), 1)
                    procs.append((mb, p.info["pid"], nm))
                except Exception:
                    pass
            procs.sort(reverse=True)
            return ("\n".join(f"{nm} (PID {pid}) — {mb} MB" for mb, pid, nm in procs[:30]) or "Процессы не найдены."), None, None
        if name == "list_files":
            p = resolve_path(workspace, args.get("path", "."), full_pc)
            if not p.is_dir():
                return f"Ошибка: папка не найдена: {p}", None, None
            items = [f"{e.name} ({'[DIR]' if e.is_dir() else str(e.stat().st_size) + ' B'})"
                     for e in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:200]]
            return ("\n".join(items) or "(папка пуста)"), None, None
        if name == "find_files":
            pattern = (args.get("pattern") or "*").strip()
            base = resolve_path(workspace, args.get("path", "."), full_pc)
            found = []
            for fp in sorted(base.rglob(pattern)):
                if any(part in SKIP_DIRS for part in fp.parts) or not fp.is_file():
                    continue
                found.append(f"{display_rel(fp, workspace)} ({fp.stat().st_size} B)")
                if len(found) >= 150:
                    break
            return ("\n".join(found) or f"Файлы по маске '{pattern}' не найдены."), None, None
        if name == "search_files":
            q = (args.get("query") or "").strip().lower()
            base = resolve_path(workspace, args.get("path", "."), full_pc)
            hits = []
            for fp in base.rglob("*"):
                if any(part in SKIP_DIRS for part in fp.parts) or not fp.is_file() or fp.stat().st_size > 2_000_000 or is_binary_file(fp):
                    continue
                try:
                    for idx, line in enumerate(fp.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                        if q in line.lower():
                            hits.append(f"{display_rel(fp, workspace)}:{idx}: {line.strip()[:160]}")
                            if len(hits) >= 60:
                                return "\n".join(hits) + "\n...[первые 60]", None, None
                except Exception:
                    pass
            return ("\n".join(hits) or "Совпадений не найдено."), None, None
        if name == "read_file":
            p = resolve_path(workspace, args.get("path", ""), full_pc)
            if not p.is_file():
                return f"Ошибка: файл не найден: {p}", None, None
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
            total = len(lines)
            s = max(1, int(args.get("start_line") or 1))
            e = min(total, int(args.get("end_line") or min(total, s + 349)))
            out = f"[{display_rel(p, workspace)}: строки {s}-{e} из {total}]\n" + "\n".join(f"{i}: {lines[i-1]}" for i in range(s, e + 1))
            return (out[:28000] + "\n...[обрезано]" if len(out) > 28000 else out), None, None
        if name == "write_file":
            p = resolve_path(workspace, args.get("path", ""), full_pc)
            content = args.get("content", "")
            existed = p.is_file()
            old_content = p.read_text(encoding="utf-8", errors="replace") if existed else ""
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
            uid, diff_text = UNDO_STORE.record(p, existed, old_content, content)
            return f"OK: записано {display_rel(p, workspace)} ({len(content)} симв.)", str(p), {"undo_id": uid, "diff": diff_text, "file": p.name}
        if name == "edit_file":
            p = resolve_path(workspace, args.get("path", ""), full_pc)
            if not p.is_file():
                return f"Ошибка: файл не найден: {p}", None, None
            old_t, new_t = args.get("old_text", ""), args.get("new_text", "")
            if not old_t:
                return "Ошибка: old_text не может быть пустым.", None, None
            text = p.read_text(encoding="utf-8", errors="replace")
            if old_t not in text:
                return "Ошибка: old_text не найден. Прочитайте файл через read_file.", None, None
            updated = text.replace(old_t, new_t, 1)
            p.write_text(updated, encoding="utf-8")
            uid, diff_text = UNDO_STORE.record(p, True, text, updated)
            return f"OK: отредактирован {display_rel(p, workspace)}", str(p), {"undo_id": uid, "diff": diff_text, "file": p.name}
        if name == "delete_file":
            p = resolve_path(workspace, args.get("path", ""), full_pc)
            if not p.is_file():
                return f"Ошибка: файл не найден: {p}", None, None
            old_content = p.read_text(encoding="utf-8", errors="replace")
            p.unlink()
            uid, diff_text = UNDO_STORE.record(p, True, old_content, "")
            return f"OK: удалён {display_rel(p, workspace)}", f"__DELETED__:{p}", {"undo_id": uid, "diff": diff_text, "file": p.name}
        if name == "run_command":
            if not allow_shell:
                return "Ошибка: PowerShell отключён.", None, None
            ps_cmd = (
                "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
                "$OutputEncoding = [System.Text.Encoding]::UTF8; "
                + (args.get("command", "") or "")
            )
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                cwd=workspace if Path(workspace).is_dir() else None,
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=60, creationflags=CREATE_NO_WINDOW,
            )
            out = (proc.stdout or "") + (("\n[stderr]\n" + proc.stderr) if proc.stderr else "")
            return f"exit_code={proc.returncode}\n{out[:12000].strip()}", None, None
        return f"Неизвестный инструмент: {name}", None, None
    except Exception as e:
        return f"Ошибка {name}: {e}", None, None


def build_system_prompt(profile: str, workspace: str, agent_mode: bool, allow_shell: bool, full_pc: bool) -> str | None:
    if profile == "chat" and not agent_mode:
        return None
    tool_names = "get_system_info, list_processes, list_files, find_files, search_files, read_file, write_file, edit_file, delete_file" + (
        ", run_command" if allow_shell else ""
    )
    scope = (
        "Включён ПОЛНЫЙ ДОСТУП К ПК: можешь работать с любыми путями Windows."
        if full_pc
        else f"Рабочая папка: {workspace}. Указывай пути относительно неё."
    )
    if profile == "kali":
        return (
            f"Ты эксперт по Kali Linux, Linux-администрированию, сетям и практической ИБ (CTF, стенды, аудит). {scope}\n"
            + (f"Инструменты: {tool_names}.\n" if agent_mode else "")
            + "Мысли структурно (recon -> enumeration -> анализ -> проверка -> защита). Давай точные команды с разбором флагов."
        )
    if profile == "system":
        return (
            f"Ты автономный системный агент на ПК Windows (как Antigravity). {scope}\n"
            + (f"Инструменты: {tool_names}.\n" if agent_mode else "")
            + "Всегда проверяй реальное состояние ПК инструментами (get_system_info, list_processes, list_files)."
        )
    return (
        f"Ты автономный senior-разработчик и кодинг-агент (как Antigravity). {scope}\n"
        + (f"Инструменты: {tool_names}.\n" if agent_mode else "")
        + "1. Перед правкой изучи файлы (find_files / read_file).\n"
        "2. Пиши чистый законченный код без заглушек.\n"
        "3. Точечные правки делай через edit_file, новые файлы — через write_file.\n"
        "4. Проверяй код через run_command. Если пользователь прикрепил скриншот или картинку — внимательно анализируй её содержимое. Отвечай кратко и на языке пользователя."
    )


def stream_llm(messages: list, tools: list | None, temperature: float, max_tokens: int, reasoning_effort: str, on_event, stop_flag: threading.Event, active_resp_holder: list | None = None):
    is_non_thinking = reasoning_effort in ("none", "off")
    payload = {
        "model": "qwen4-35b-a3b-abliterated-ud-q4_k_xl",
        "messages": messages,
        "temperature": temperature,
        "top_p": 0.80 if is_non_thinking else 0.95,
        "top_k": 20,
        "presence_penalty": 1.5 if is_non_thinking else 0.0,
        "max_tokens": max_tokens,
        "reasoning_effort": reasoning_effort,
        "stream": True,
    }
    if tools:
        payload["tools"] = tools

    req = urllib.request.Request(
        f"{API_BASE}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    content_parts = []
    tool_calls_map = {}

    r = urllib.request.urlopen(req, timeout=600)
    if active_resp_holder is not None:
        active_resp_holder.clear()
        active_resp_holder.append(r)
    try:
        for raw_line in r:
            if stop_flag.is_set():
                break
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data_str = line[5:].strip()
            if not data_str or data_str == "[DONE]":
                continue
            try:
                chunk = json.loads(data_str)
            except Exception:
                continue
            delta = (chunk.get("choices") or [{}])[0].get("delta") or {}
            rc = delta.get("reasoning_content")
            if rc:
                on_event("reasoning", rc)
            ct = delta.get("content")
            if ct:
                content_parts.append(ct)
                on_event("content", ct)
            for tc in delta.get("tool_calls") or []:
                idx = tc.get("index", 0)
                entry = tool_calls_map.setdefault(
                    idx, {"id": tc.get("id") or f"call_{idx}", "type": "function", "function": {"name": "", "arguments": ""}}
                )
                if tc.get("id"):
                    entry["id"] = tc["id"]
                fn = tc.get("function") or {}
                if fn.get("name"):
                    entry["function"]["name"] += fn["name"]
                if fn.get("arguments"):
                    entry["function"]["arguments"] += fn["arguments"]
    except Exception:
        if not stop_flag.is_set():
            raise
    finally:
        if active_resp_holder is not None:
            active_resp_holder.clear()
        try:
            r.close()
        except Exception:
            pass

    tool_calls = [tool_calls_map[k] for k in sorted(tool_calls_map.keys())]
    msg = {"role": "assistant", "content": "".join(content_parts) or None}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    return msg, tool_calls
