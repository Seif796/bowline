#!/usr/bin/env python3
# bowline_laptop.py - the laptop side of @laptop.
#
# A block that starts with @laptop is not Bowline: every line under it is a
# command for the laptop, written exactly the way it would be typed there, and
# @laptopstop gives the run back to Bowline. This module carries those lines to
# the one thing allowed to run them: the Bowline app.
#
# The rule, since 4.8.1: nothing runs on the laptop unless the app is what runs
# it. Bowline the interpreter never starts a command itself, not even when it is
# the very machine the laptop is. It puts the line in the app's inbox, the app
# runs it, and the answer comes back the same way. If the app is closed it is
# opened. If there is no app at all, the run stops with a sentence that says how
# to get one, and nothing touches the laptop.
#
# The three files, all plain text, all written to a temporary name and renamed
# into place so neither side ever reads half of one:
#
#   inbox/app.txt          the app's heartbeat: it keeps this file fresh while it
#                          is running, so anyone can tell "the app is open" from
#                          "the app is closed" without asking the system.
#
#   inbox/<id>.job         one command, exactly as it was written:
#                              bowline-laptop 1
#                              folder C:\Users\janaf\notes
#                              mkdir today
#
#   inbox/done/<id>.out    the answer:
#                              exit 0
#                              <everything the command printed>
#
# The app renames a .job to .busy the moment it takes it, so the side that is
# waiting can tell "the app has it" from "the app is not answering".

import os
import secrets
import subprocess
import sys
import time

# The first line of a job file. Bump it only if the shape of the file changes.
JOB_MARK = 'bowline-laptop 1'

# The app's token: one random value per install, kept in the inbox. A job file
# has to carry it, so a file dropped into the folder by something that is not
# Bowline is refused instead of run.
TOKEN_FILE = '.token'

# Every job the app looks at, run or refused, with the time in front of it.
JOB_LOG = 'jobs.log'

# The file the app keeps fresh while it is running.
APP_MARK = 'app.txt'

# The app itself, beside this module in the package.
APP_SHELL = 'bowline_shell.py'

# How long Bowline waits for the app to pick a job up before it decides the app
# is not answering. The app renames a job the moment it takes it.
CLAIM_SECONDS = 20

# How long a job the app has picked up may take before Bowline stops waiting.
ANSWER_SECONDS = 600

# How long a freshly opened app has to come up and start its heartbeat.
APP_START_SECONDS = 25

# How often the waiting side looks.
POLL_SECONDS = 0.1

# A heartbeat older than this means the app is not running any more.
HEARTBEAT_SECONDS = 5


class LaptopProblem(Exception):
    """Something stopped the laptop block. bowline.py turns it into a sentence."""

    pass


# ---------------------------------------------------------------------------
# The app: is it open, and opening it when it is not.
# ---------------------------------------------------------------------------

def ensure_folder(folder):
    # The inbox belongs to the account that runs Bowline and to nobody else:
    # 0700 on Linux and macOS. On Windows the mode is not a permission and the
    # folder inherits the account's, which is the same idea by another route.
    for path in (folder, os.path.join(folder, 'done')):
        try:
            os.makedirs(path, mode=0o700, exist_ok=True)
        except OSError:
            pass
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass


def token_path(folder):
    return os.path.join(folder, TOKEN_FILE)


def ensure_token(folder):
    # The token is made once, by whoever gets here first, and read from then on.
    # It is never printed, never logged and never sent anywhere.
    path = token_path(folder)
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            found = handle.read().strip()
        if found:
            return found
    except OSError:
        pass
    token = secrets.token_hex(16)
    temporary = path + '.tmp'
    try:
        with open(temporary, 'w', encoding='utf-8') as handle:
            handle.write(token + '\n')
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        os.replace(temporary, path)
    except OSError as error:
        raise LaptopProblem('I can\'t make the app\'s token in "' + folder + '": ' + str(error))
    return token


def log_job(folder, name, decision, code, command):
    # One line per job, so there is a record of what the inbox was asked to do.
    try:
        with open(os.path.join(folder, JOB_LOG), 'a', encoding='utf-8') as handle:
            when = time.strftime('%Y-%m-%d %H:%M:%S')
            line = when + ' ' + name + ' ' + decision
            if code is not None:
                line += ' exit ' + str(code)
            if command:
                line += ' ' + command.replace('\n', ' ')
            handle.write(line + '\n')
    except OSError:
        pass


def default_inbox():
    # The folder the app watches when it is started with nothing to say: beside
    # the app itself, in the package. An install the account cannot write to
    # (a package folder owned by another account, a read-only drive) gets one in
    # the account's home instead, so the app still has somewhere to be. The app
    # and the program asking it both work this out the same way, on the same
    # machine, so they always name the same folder.
    beside = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'inbox')
    if _writable(beside):
        return beside
    return os.path.join(os.path.expanduser('~'), '.bowline', 'inbox')


def _writable(folder):
    if os.path.isdir(folder):
        return os.access(folder, os.W_OK | os.X_OK)
    parent = os.path.dirname(folder) or '.'
    return os.access(parent, os.W_OK | os.X_OK)


def app_shell():
    # The app is the bowline_shell.py that ships beside this module. When there
    # is no such file, Bowline was copied somewhere on its own, and there is no
    # app to run anything.
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), APP_SHELL)
    return path if os.path.isfile(path) else None


def app_is_running(folder):
    # The app says "I am here" by keeping app.txt fresh. A file that has not
    # been touched for a few seconds belongs to an app that is gone.
    try:
        age = time.time() - os.stat(os.path.join(folder, APP_MARK)).st_mtime
    except OSError:
        return False
    return age <= HEARTBEAT_SECONDS


def touch_app(folder):
    # Called by the app, over and over, while it is running.
    path = os.path.join(folder, APP_MARK)
    try:
        with open(path, 'a', encoding='utf-8'):
            pass
        os.utime(path, None)
    except OSError:
        pass


def clear_app(folder):
    try:
        os.remove(os.path.join(folder, APP_MARK))
    except OSError:
        pass


# The app started for a run on a system without windows. Its input pipe is kept
# open here: an app that reads end of input at once would quit before it could
# run a single line.
STARTED = []


def start_app(folder):
    # Open the app. On Windows it gets its own window, so the lines and their
    # output are visible there; everywhere else it runs without a window and the
    # person reads the output in the terminal that started the program.
    shell = app_shell()
    if shell is None:
        return False
    command = [sys.executable, shell, '--inbox', folder]
    if os.name == 'nt':
        subprocess.Popen(command, creationflags=0x00000010, close_fds=True)
    else:
        child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
        STARTED.append(child)
    return True


def no_app_sentence():
    return ('@laptop needs the Bowline app, and the app is not beside this interpreter. Install it '
            'with: pip install bowline-language  (or from https://bowline.pages.dev/#install), then run '
            'this file again. Nothing ran on the laptop.')


def ensure_app(folder, state):
    # The app is the executor, so it has to be there and awake before a single
    # line is handed over.
    if app_is_running(folder):
        return
    if app_shell() is None:
        raise LaptopProblem(no_app_sentence())
    state['io'].write_err('Bowline: the Bowline app is not open, so I am opening it to run the '
                          '@laptop lines.\n')
    try:
        start_app(folder)
    except OSError as error:
        raise LaptopProblem('I can\'t open the Bowline app: ' + str(error))
    started = time.time()
    while (time.time() - started) <= APP_START_SECONDS:
        if app_is_running(folder):
            return
        time.sleep(POLL_SECONDS)
    raise LaptopProblem('I opened the Bowline app and it did not come up, so nothing ran on the laptop. '
                        'Open it yourself with: python -m bowline_language, then run this file again.')


# ---------------------------------------------------------------------------
# The interpreter side: hand a line over, and bring the answer back.
# ---------------------------------------------------------------------------

def where_to_run(state):
    # Relative paths in a laptop block start where the .bow file is, the same
    # folder @run uses, so a program and the commands under @laptop agree.
    return state.get('base_dir') or os.getcwd()


def run(command, state, line, number):
    """Run one laptop line through the app. Its output goes out as it arrives."""
    folder = (state.get('laptop') or {}).get('folder') or default_inbox()
    ensure_app(folder, state)
    return run_in_inbox(command, folder, state, number)


def job_body(command, where, token):
    return JOB_MARK + '\ntoken ' + token + '\nfolder ' + where + '\n' + command + '\n'


def write_job(folder, command, where, number):
    # Put one command in the inbox. A temporary name first, then a rename, so
    # the app never sees a half-written job.
    ensure_folder(folder)
    token = ensure_token(folder)
    stem = 'laptop-' + str(os.getpid()) + '-' + str(number) + '-' + time.strftime('%H%M%S')
    path = os.path.join(folder, stem + '.job')
    temporary = path + '.tmp'
    try:
        with open(temporary, 'w', encoding='utf-8', newline='') as handle:
            handle.write(job_body(command, where, token))
        os.replace(temporary, path)
    except OSError as error:
        raise LaptopProblem('I can\'t put the command in "' + folder + '": ' + str(error))
    return path, stem


def read_answer(path):
    # "exit <code>" on the first line, then whatever the command printed.
    try:
        with open(path, 'r', encoding='utf-8', newline='') as handle:
            text = handle.read()
    except OSError as error:
        raise LaptopProblem('the app answered, but I can\'t read the answer: ' + str(error))
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    first, _, rest = text.partition('\n')
    if not first.startswith('exit '):
        raise LaptopProblem('the answer from the app is not one I understand: it has no exit code.')
    try:
        code = int(first[len('exit '):].strip())
    except ValueError:
        raise LaptopProblem('the answer from the app has an exit code that is not a number.')
    return code, rest


def run_in_inbox(command, folder, state, number):
    path, stem = write_job(folder, command, where_to_run(state), number)
    answer = os.path.join(folder, 'done', stem + '.out')
    started = time.time()
    taken = False
    while True:
        if os.path.exists(answer):
            break
        if not taken and not os.path.exists(path):
            taken = True
        if not taken and (time.time() - started) > CLAIM_SECONDS:
            try:
                os.remove(path)
            except OSError:
                pass
            raise LaptopProblem('the Bowline app is open but not answering, so nothing ran on the '
                                'laptop. Close it and run this file again, and Bowline will open a fresh '
                                'one.')
        if (time.time() - started) > ANSWER_SECONDS:
            raise LaptopProblem('the app took longer than ' + str(ANSWER_SECONDS) +
                                ' seconds to answer, so I stopped waiting.')
        time.sleep(POLL_SECONDS)
    code, output = read_answer(answer)
    if output:
        state['io'].write(output)
        if not output.endswith('\n'):
            state['io'].write('\n')
    try:
        os.remove(answer)
    except OSError:
        pass
    return code


# ---------------------------------------------------------------------------
# The app side: what bowline_shell.py does with a .job in its inbox.
# ---------------------------------------------------------------------------

def read_job(path, token):
    """Read one job file, and refuse anything Bowline did not write.

    A job has to start with the mark, and it has to carry this app's token: a
    file that something else dropped into the folder is not a job, and nothing
    in it runs.
    """
    try:
        with open(path, 'r', encoding='utf-8', newline='') as handle:
            text = handle.read()
    except OSError as error:
        raise LaptopProblem('I can\'t read that job: ' + str(error))
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    if not text.startswith(JOB_MARK + '\n'):
        raise LaptopProblem('that file is not a job Bowline wrote: it has no "' + JOB_MARK +
                            '" first line, so nothing in it ran.')
    body = text[len(JOB_MARK) + 1:]
    first, _, rest = body.partition('\n')
    if not first.startswith('token '):
        raise LaptopProblem('that job has no token, so nothing in it ran.')
    if first[len('token '):].strip() != token:
        raise LaptopProblem('that job does not carry this app\'s token, so nothing in it ran.')
    body = rest
    where = None
    first, _, rest = body.partition('\n')
    if first.startswith('folder '):
        where = first[len('folder '):].strip()
        body = rest
    command = body.rstrip('\n')
    if not command.strip():
        raise LaptopProblem('that job has no command in it, so nothing ran.')
    return command, where


def run_job(path, fallback_folder, token):
    """Run one job for the app. Gives back the command, the folder, the code and the output."""
    command, where = read_job(path, token)
    folder = where if (where and os.path.isdir(where)) else fallback_folder
    try:
        child = subprocess.Popen(command, shell=True, cwd=folder,
                                 stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT)
        output = child.communicate()[0]
        code = child.returncode if child.returncode is not None else -1
    except OSError as error:
        return command, folder, 1, 'I can\'t run that command: ' + str(error) + '\n'
    return command, folder, code, output.decode('utf-8', 'replace')


def write_answer(path, code, output):
    body = 'exit ' + str(code) + '\n' + output
    temporary = path + '.tmp'
    with open(temporary, 'w', encoding='utf-8', newline='') as handle:
        handle.write(body)
    os.replace(temporary, path)


def answer_path(job_path):
    # The answer sits in done/ beside the job, named after it, so the two can
    # never be confused with another job's answer.
    folder = os.path.dirname(os.path.abspath(job_path))
    name = os.path.basename(job_path)
    stem, _ = os.path.splitext(name)
    return os.path.join(folder, 'done', stem + '.out')
