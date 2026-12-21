"""Bowline runs: start a program and leave it running, with no window.

A program started here is a normal process of yours: no service, no admin
rights, nothing installed. Its output goes to a log file beside the record of
it, both in the folder Bowline runs in:

    .bowline-runs/<name>.json    what was started, its process id, its log
    .bowline-runs/<name>.log     everything it printed

It stops when you stop it, or when the computer restarts. Nothing brings it
back after a reboot, and nothing here pretends otherwise.

Standard library only, on Windows and on Linux and macOS.
"""

import json
import os
import signal
import subprocess
import sys
import time

RUNS_FOLDER = '.bowline-runs'


def runs_folder(folder):
    return os.path.join(folder, RUNS_FOLDER)


def record_path(folder, name):
    return os.path.join(runs_folder(folder), name + '.json')


def log_path(folder, name):
    return os.path.join(runs_folder(folder), name + '.log')


def clean_name(program, name=None):
    # A name from the file it runs, so ":stop bot" is the whole conversation.
    base = name or os.path.splitext(os.path.basename(program))[0]
    kept = ''.join(ch for ch in base if ch.isalnum() or ch in '-_')
    return kept or 'run'


def alive(pid):
    # Is that process still there? Nothing is asked of the program itself.
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == 'nt':
        return _alive_windows(pid)
    # A process that has ended but has not been reaped yet still answers
    # os.kill(pid, 0), so the state is read first where the system says it.
    try:
        with open('/proc/' + str(pid) + '/stat', 'r', encoding='utf-8', errors='replace') as handle:
            fields = handle.read().split()
        if len(fields) > 2 and fields[2] == 'Z':
            return False
    except OSError:
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _alive_windows(pid):
    try:
        import ctypes
    except Exception:
        return False
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def read_record(folder, name):
    try:
        with open(record_path(folder, name), 'r', encoding='utf-8') as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def write_record(folder, name, record):
    where = runs_folder(folder)
    os.makedirs(where, exist_ok=True)
    with open(record_path(folder, name), 'w', encoding='utf-8') as handle:
        json.dump(record, handle, indent=2)


def all_records(folder):
    where = runs_folder(folder)
    found = []
    try:
        names = sorted(os.listdir(where))
    except OSError:
        return found
    for entry in names:
        if not entry.endswith('.json'):
            continue
        name = entry[:-5]
        record = read_record(folder, name)
        if record is None:
            continue
        record['name'] = name
        record['alive'] = alive(record.get('pid'))
        found.append(record)
    return found


def start(interpreter, program, folder, name=None, extra_args=None):
    # Start the program detached from this window, so closing the window does
    # not close it. Its output goes to the log, not to nowhere.
    program_path = program if os.path.isabs(program) else os.path.join(folder, program)
    if not os.path.isfile(program_path):
        raise FileNotFoundError('there is no file called "' + program + '" here')
    chosen = clean_name(program, name)
    earlier = read_record(folder, chosen)
    if earlier is not None and alive(earlier.get('pid')):
        raise RuntimeError('"' + chosen + '" is already running (process ' + str(earlier.get('pid')) + ')')

    where = runs_folder(folder)
    os.makedirs(where, exist_ok=True)
    log = log_path(folder, chosen)
    command = [sys.executable, interpreter] + list(extra_args or []) + [program_path]

    flags = 0
    started_new_session = False
    if os.name == 'nt':
        flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        started_new_session = True

    with open(log, 'ab') as output:
        output.write(('\n--- started ' + time.strftime('%Y-%m-%d %H:%M:%S') + ' ---\n').encode('utf-8'))
        output.flush()
        child = subprocess.Popen(
            command,
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=started_new_session,
            creationflags=flags if os.name == 'nt' else 0,
            close_fds=True,
        )

    record = {
        'name': chosen,
        'program': program_path,
        'pid': child.pid,
        'started': time.strftime('%Y-%m-%d %H:%M:%S'),
        'log': log,
        'folder': folder,
        'stopped': None,
    }
    write_record(folder, chosen, record)
    return record


def stop(folder, name):
    record = read_record(folder, name)
    if record is None:
        raise LookupError('there is no run called "' + name + '"')
    pid = record.get('pid')
    if not alive(pid):
        record['stopped'] = record.get('stopped') or time.strftime('%Y-%m-%d %H:%M:%S')
        write_record(folder, name, record)
        return record, False
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(pid), '/F'], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
    else:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    for _ in range(50):
        if not alive(pid):
            break
        time.sleep(0.1)
    record['stopped'] = time.strftime('%Y-%m-%d %H:%M:%S')
    write_record(folder, name, record)
    return record, True


def tail(folder, name, lines=20):
    path = log_path(folder, name)
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as handle:
            text = handle.read()
    except OSError:
        return ''
    rows = text.splitlines()
    return '\n'.join(rows[-lines:])
