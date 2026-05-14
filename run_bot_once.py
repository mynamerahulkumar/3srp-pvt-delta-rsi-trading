"""Start the RSI bot like start.py in the background, then tail CLI output briefly.

The detached child runs start.py → main.main() → run_bot (same path as running start.py).
Strategy and orders are logged to logging.log_file (default logs/bot.log); this script only
tails logs/cli.log (tee output from start.py).

(1) Starts start.py detached if no matching process exists, (2) prints new lines from
logs/cli.log for a configurable duration, (3) exits without stopping the bot.

Run from the repository root (e.g. ``uv run run_bot_once.py``) so imports resolve.
"""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

import yaml

from utils.config_loader import resolve_config_path


REPO_ROOT = Path(__file__).resolve().parent
ENTRYPOINTS = ("start.py", "main.py")
SCRIPT_NAME = Path(__file__).name
LOG_DIR = REPO_ROOT / "logs"
CLI_LOG_PATH = LOG_DIR / "cli.log"
DEFAULT_FOLLOW_SECONDS = 30.0
POLL_INTERVAL_SECONDS = 0.25


def process_rows() -> list[tuple[int, str]]:
    result = subprocess.run(
        ["ps", "-axo", "pid=,command="],
        check=True,
        capture_output=True,
        text=True,
    )

    rows: list[tuple[int, str]] = []
    for line in result.stdout.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        pid_text, _, command = stripped.partition(" ")
        if not command:
            continue
        try:
            rows.append((int(pid_text), command.strip()))
        except ValueError:
            continue
    return rows


def process_cwd(pid: int) -> Path | None:
    proc_cwd = Path(f"/proc/{pid}/cwd")
    if proc_cwd.exists():
        try:
            return proc_cwd.resolve()
        except OSError:
            return None

    try:
        result = subprocess.run(
            ["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"],
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        return None

    for line in result.stdout.splitlines():
        if line.startswith("n"):
            return Path(line[1:]).resolve()
    return None


def command_tokens(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def references_this_bot(pid: int, command: str) -> bool:
    tokens = command_tokens(command)
    token_names = {Path(token).name for token in tokens}
    ignored_scripts = {SCRIPT_NAME, "status.py", "stop.py"}
    if token_names & ignored_scripts:
        return False

    script_paths = {str((REPO_ROOT / entrypoint).resolve()) for entrypoint in ENTRYPOINTS}
    if any(script_path in command for script_path in script_paths):
        return True

    if not any(token_name in ENTRYPOINTS for token_name in token_names):
        return False

    cwd = process_cwd(pid)
    if cwd is None:
        return False

    return cwd == REPO_ROOT


def find_bot_processes() -> list[tuple[int, str]]:
    current_pid = os.getpid()
    return [
        (pid, command)
        for pid, command in process_rows()
        if pid != current_pid and references_this_bot(pid, command)
    ]


def start_bot_detached(config_str: str) -> int:
    LOG_DIR.mkdir(exist_ok=True)

    cmd = [sys.executable, "-u", str(REPO_ROOT / "start.py")]
    resolved = resolve_config_path(config_str)
    if resolved is not None:
        cmd.extend(["--config", str(resolved)])
    else:
        cmd.extend(["--config", config_str])

    with Path(os.devnull).open("r") as stdin, Path(os.devnull).open("a") as devnull:
        process = subprocess.Popen(
            cmd,
            cwd=REPO_ROOT,
            stdin=stdin,
            stdout=devnull,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )

    return process.pid


def print_bot_processes(matches: list[tuple[int, str]]) -> None:
    for pid, command in matches:
        print(f"PID: {pid}")
        print(f"Command: {command}")


def follow_cli_log(seconds: float) -> None:
    LOG_DIR.mkdir(exist_ok=True)
    CLI_LOG_PATH.touch(exist_ok=True)

    deadline = time.monotonic() + seconds
    position = CLI_LOG_PATH.stat().st_size
    print(f"\n=== CLI LOG ({CLI_LOG_PATH.relative_to(REPO_ROOT)}) ===")
    print(f"Printing new CLI log output for {seconds:g} seconds.")

    while time.monotonic() < deadline:
        with CLI_LOG_PATH.open("r", encoding="utf-8", errors="replace") as handle:
            handle.seek(position)
            chunk = handle.read()
            position = handle.tell()

        if chunk:
            print(chunk, end="" if chunk.endswith("\n") else "\n")

        remaining = deadline - time.monotonic()
        time.sleep(min(POLL_INTERVAL_SECONDS, max(remaining, 0)))

    print("\nStopped printing CLI logs (this script exits; the trading bot was not stopped).")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Start the same bot as start.py if needed, tail logs/cli.log briefly, then exit "
            "(bot keeps running). Orders and RSI signals are logged under logging.log_file "
            "(default logs/bot.log)."
        ),
    )
    parser.add_argument(
        "--config",
        default="config.yaml",
        help="Config YAML path (for optional system.run_bot_once_cli_follow_seconds and for start.py).",
    )
    parser.add_argument(
        "--seconds",
        type=float,
        default=None,
        help=(
            "Seconds to tail logs/cli.log (overrides system.run_bot_once_cli_follow_seconds "
            "in config when set)."
        ),
    )
    return parser.parse_args()


def _follow_seconds(cli_seconds: float | None, config_path: Path | None) -> float:
    if cli_seconds is not None:
        return float(cli_seconds)
    if config_path is None or not config_path.is_file():
        return DEFAULT_FOLLOW_SECONDS
    try:
        with config_path.open(encoding="utf-8") as handle:
            raw = yaml.safe_load(handle)
    except (OSError, yaml.YAMLError):
        return DEFAULT_FOLLOW_SECONDS
    if not isinstance(raw, dict):
        return DEFAULT_FOLLOW_SECONDS
    system = raw.get("system")
    if not isinstance(system, dict):
        return DEFAULT_FOLLOW_SECONDS
    raw_sec = system.get("run_bot_once_cli_follow_seconds")
    if raw_sec is None:
        return DEFAULT_FOLLOW_SECONDS
    return float(raw_sec)


def main() -> int:
    args = parse_args()
    config_file = resolve_config_path(args.config)
    follow_seconds = _follow_seconds(args.seconds, config_file)
    if follow_seconds < 0:
        print("--seconds / config follow duration must be zero or greater", file=sys.stderr)
        return 2

    matches = find_bot_processes()
    started_pid: int | None = None
    if matches:
        print("Bot is already running. Reusing existing process.")
        print_bot_processes(matches)
    else:
        started_pid = start_bot_detached(args.config)
        print(f"No bot was running. Started detached bot process with PID: {started_pid}")

    follow_cli_log(follow_seconds)

    if matches:
        print("CLI follow finished. Trading bot continues in the background (existing process, see PID above).")
    else:
        print(f"CLI follow finished. Trading bot continues in the background (PID {started_pid}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
