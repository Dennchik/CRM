"""Совместный локальный запуск с независимыми консолями сервисов Windows."""

import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def app_snapshot() -> dict[Path, int]:
    result = {}
    for directory, subdirectories, files in os.walk(ROOT / "backend" / "app"):
        subdirectories[:] = [name for name in subdirectories if name != "__pycache__"]
        for name in files:
            if name.endswith(".py"):
                path = Path(directory) / name
                try:
                    result[path] = path.stat().st_mtime_ns
                except FileNotFoundError:
                    continue
    return result


def stop_process(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        # В Windows typing-stubs нет POSIX-функции killpg.
        getattr(os, "killpg")(process.pid, signal.SIGTERM)  # noqa: B009
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def main() -> int:
    # Windows допускает несколько reloader-сокетов с SO_REUSEADDR на одном порту.
    # Проверка соединения обнаруживает и осиротевший дочерний API-процесс.
    try:
        with socket.create_connection(("127.0.0.1", 8001), timeout=0.5):
            raise RuntimeError("Порт 8001 уже занят. Сначала остановите предыдущий API проекта.")
    except (ConnectionRefusedError, TimeoutError):
        pass
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if npm is None:
        raise RuntimeError("Для запуска интерфейса необходим npm.")
    commands = {
        "api": (
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8001",
                "--app-dir",
                str(ROOT / "backend"),
            ],
            ROOT / "backend",
        ),
        "tdm": (
            [sys.executable, "-m", "app.platform_core.database_registry.worker_main", "--local"],
            ROOT / "backend",
        ),
        "web": ([npm, "run", "dev:web"], ROOT),
    }
    processes: dict[str, subprocess.Popen[bytes]] = {}
    stopping = False

    def request_stop(*_: object) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    exit_code = 0

    def start_process(name: str) -> subprocess.Popen[bytes]:
        command, directory = commands[name]
        options: dict[str, Any] = {}
        if os.name == "nt":
            # Uvicorn отправляет CTRL_C всей своей консоли при reload.
            # Отдельная скрытая консоль сохраняет остальные сервисы.
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = subprocess.SW_HIDE
            options = {"creationflags": subprocess.CREATE_NEW_CONSOLE, "startupinfo": startup}
            if name == "web":
                command = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", *command]
        else:
            options = {"start_new_session": True}
        process = subprocess.Popen(
            command,
            cwd=directory,
            stdin=subprocess.DEVNULL,
            stdout=sys.stdout,
            stderr=sys.stderr,
            env={**os.environ, "PYTHONPATH": str(ROOT / "backend"), "PYTHONUTF8": "1"},
            **options,
        )
        print(f"[dev] {name}: PID {process.pid}", flush=True)
        return process

    snapshot = app_snapshot()
    try:
        for name in commands:
            processes[name] = start_process(name)
        while not stopping:
            current = app_snapshot()
            if current != snapshot:
                # Управляемый перезапуск не зависит от CTRL_C_EVENT Windows/reloader.
                print("[dev] Изменены исходники API: перезапуск API", flush=True)
                stop_process(processes["api"])
                processes["api"] = start_process("api")
                snapshot = current
            for name, process in processes.items():
                result = process.poll()
                if result is not None:
                    print(f"[dev] {name} завершился: {result}", flush=True)
                    exit_code = result or 1
                    stopping = True
                    break
            time.sleep(0.5)
    finally:
        for process in reversed(list(processes.values())):
            stop_process(process)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
