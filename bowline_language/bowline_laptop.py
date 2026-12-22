#!/usr/bin/env python3
# bowline_laptop.py - the laptop side of @laptop.
#
# A block that starts with @laptop is not Bowline: every line under it is a
# command for the laptop, written exactly the way it would be typed there, and
# @laptopstop gives the run back to Bowline. This module is the one place that
# carries those lines to the machine and brings back what it said.
#
# There are two ways to reach the laptop, and the run says which one it is using:
#
#   here    The machine running Bowline is the laptop. This is the usual case:
#           bowline index.bow in a terminal on the laptop, or the editor running
#           the app it found on the laptop. The line runs in that machine's own
#           shell, in the folder of the .bow file, and its output comes straight
#           back. Nothing is sent anywhere.
#
#   inbox   Bowline is running somewhere else - a phone, another computer, a
#           terminal that is not the laptop - and the Bowline app is open on the
#           laptop. Each line is written into the app's inbox as a .job file, the
#           app runs it and writes the answer beside it, and Bowline reads that
#           answer back. The app is the only thing that touches the laptop, and
#           it is the app the person opened.
#
# The job file (the smallest thing that works, and it is plain text):
#
#   bowline-laptop 1
#   folder C:\Users\janaf\notes
#   mkdir today
#
# The first line says what this is, the second says which folder to run in, and
# everything after it is the command, exactly as it was written. An app that
# does not know the first line still has the command in the rest of the file.
#
# The answer file, written into inbox/done beside the job and named after it:
#
#   exit 0
#   <everything the command printed>
#
# One line of exit code, then the output, so a failure can never look like a
# success. Both files are written to a temporary name and renamed into place, so
# neither side ever reads half a file.

import os
import subprocess
import time

# The first line of a job file. Bump it only if the shape of the file changes.
JOB_MARK = 'bowline-laptop 1'

# How long Bowline waits for the app to pick a job up before it decides nothing
# is watching the folder. The app renames a job the moment it takes it, so this
# is the answer to "is the Bowline app open on the laptop at all?".
CLAIM_SECONDS = 20

# How long a job that the app has picked up may take before Bowline stops
# waiting. A command can be slow; a laptop that never answers is a mistake.
ANSWER_SECONDS = 600

# How often the waiting side looks. Small, because a command like "dir" is
# finished before a person can blink.
POLL_SECONDS = 0.1


class LaptopProblem(Exception):
    """Something stopped the laptop block. bowline.py turns it into a sentence."""

    pass


def where_to_run(state):
    # Relative paths in a laptop block start where the .bow file is, the same
    # folder @run uses, so a program and the commands under @laptop agree.
    return state.get('base_dir') or os.getcwd()


def run(command, state, line, number):
    """Run one laptop line. Its output goes out as it arrives; the exit code comes back."""
    bridge = state.get('laptop') or {'mode': 'here'}
    if bridge.get('mode') == 'inbox':
        return run_in_inbox(command, bridge.get('folder'), state, number)
    return run_here(command, state)


def run_here(command, state):
    # The laptop is this machine: the same shell @run uses, the same folder, and
    # the output shown while the command is still going.
    folder = where_to_run(state)
    try:
        child = subprocess.Popen(command, shell=True, cwd=folder,
                                 stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT)
    except OSError as error:
        raise LaptopProblem('I can\'t run that command on the laptop: ' + str(error))

    while True:
        chunk = child.stdout.read(4096)
        if not chunk:
            break
        state['io'].write(chunk.decode('utf-8', 'replace'))
    child.stdout.close()
    child.wait()
    return child.returncode if child.returncode is not None else -1


def job_body(command, where):
    return JOB_MARK + '\nfolder ' + where + '\n' + command + '\n'


def write_job(folder, command, where, number):
    # Put one command in the inbox. A temporary name first, then a rename, so
    # the app never sees a half-written job.
    if not os.path.isdir(folder):
        raise LaptopProblem('there is no folder "' + folder + '" to put the command in. '
                            'Start the Bowline app once, so its inbox exists, or give the '
                            'folder the app watches.')
    stem = 'laptop-' + str(os.getpid()) + '-' + str(number) + '-' + time.strftime('%H%M%S')
    path = os.path.join(folder, stem + '.job')
    temporary = path + '.tmp'
    try:
        with open(temporary, 'w', encoding='utf-8', newline='') as handle:
            handle.write(job_body(command, where))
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
        raise LaptopProblem('the laptop answered, but I can\'t read the answer: ' + str(error))
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    first, _, rest = text.partition('\n')
    if not first.startswith('exit '):
        raise LaptopProblem('the answer from the laptop is not one I understand: it has no exit code.')
    try:
        code = int(first[len('exit '):].strip())
    except ValueError:
        raise LaptopProblem('the answer from the laptop has an exit code that is not a number.')
    return code, rest


def run_in_inbox(command, folder, state, number):
    # Bowline is not on the laptop, so the app carries the line there. Wait for
    # the app to take the job, then for the answer, and say plainly which of the
    # two never happened.
    if not folder:
        raise LaptopProblem('@laptop is set to go through the Bowline app, and no inbox folder '
                            'was given. Start Bowline with: --laptop inbox <the app\'s inbox>')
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
            raise LaptopProblem('the Bowline app is not open on the laptop, so nothing is watching '
                                '"' + folder + '". Open the app there, then run this again.')
        if (time.time() - started) > ANSWER_SECONDS:
            raise LaptopProblem('the laptop took longer than ' + str(ANSWER_SECONDS) +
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

def read_job(path):
    """Read one job file. Gives back the command and the folder to run it in."""
    try:
        with open(path, 'r', encoding='utf-8', newline='') as handle:
            text = handle.read()
    except OSError as error:
        raise LaptopProblem('I can\'t read that job: ' + str(error))
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    where = None
    if text.startswith(JOB_MARK + '\n'):
        body = text[len(JOB_MARK) + 1:]
        first, _, rest = body.partition('\n')
        if first.startswith('folder '):
            where = first[len('folder '):].strip()
            body = rest
        text = body
    command = text.rstrip('\n')
    return command, where


def run_job(path, fallback_folder):
    """Run one job for the app. Gives back the command, the folder, the code and the output."""
    command, where = read_job(path)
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
