#!/usr/bin/env python3
# Bowline shell - type Bowline lines in a terminal and run them on this
# computer, the way Python's own prompt works.
#
# Standard library only. It sits beside bowline.py and runs it for real: the
# lines you typed go into one .bow file, the real interpreter runs that file,
# and what it prints comes back here as it arrives.
#
# Two other ways in, for an editor that sends work to this window:
#   bowline_shell.py somefile.bow    run that file at startup, then the prompt
#   the inbox folder beside this file: a .bow file that appears there is run,
#   then moved to inbox/done.
#
# The same inbox carries @laptop blocks from a Bowline that is running somewhere
# else: a .job file holds one command for this laptop, this window runs it, and
# the answer goes back into inbox/done as a .out file. See bowline_laptop.py.

import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time

try:
    from . import bowline_laptop
    from . import bowline_icon
except (ImportError, ValueError):
    import bowline_laptop
    import bowline_icon
import bowline_runs

HERE = os.path.dirname(os.path.abspath(__file__))
INTERPRETER = os.path.join(HERE, 'bowline.py')
EXAMPLES = os.path.join(HERE, 'examples')
# The inbox the app watches when nothing else says where. It is worked out the
# same way the interpreter works it out, so both always name the same folder,
# even on an install the account cannot write to.
INBOX = bowline_laptop.default_inbox()
RUN_FILE_NAME = '.bowline-run.bow'
VERSION_FALLBACK = '4.9.2'
SHELL_BUILD = '6'

# The two things bowline.py prints right before it waits for the keyboard.
ASK_PROMPTS = (
    ('Type y to do it, anything else to skip: ', 'yes'),
    ('This code has a password on it. Type it and press Enter:', 'password'),
)

RESET = '\x1b[0m'
MINT = '\x1b[38;2;92;242;163m'
DIM = '\x1b[38;2;109;116;125m'
SOFT = '\x1b[38;2;168;175;184m'
CORAL = '\x1b[38;2;242;114;92m'


# ---------------------------------------------------------------------------
# The terminal itself: colours when it can, UTF-8 always, so Arabic in the
# output never stops anything.
# ---------------------------------------------------------------------------

class Paint(object):
    def __init__(self):
        self.on = False
        if os.environ.get('NO_COLOR'):
            return
        try:
            if not sys.stdout.isatty():
                return
        except (AttributeError, ValueError):
            return
        if os.name == 'nt':
            try:
                import ctypes
                handle = ctypes.windll.kernel32.GetStdHandle(-11)
                mode = ctypes.c_uint32()
                if not ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                    return
                # ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
                if not ctypes.windll.kernel32.SetConsoleMode(handle, mode.value | 0x0004):
                    return
            except Exception:
                return
        self.on = True

    def __call__(self, colour, text):
        if not self.on:
            return text
        return colour + text + RESET


def setup_console():
    # Windows cmd starts in a code page of its own choosing. Bowline says what
    # it means in UTF-8, so ask the console to read and write UTF-8 too, and
    # never let one unprintable character stop a program.
    if os.name == 'nt':
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
        except Exception:
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    try:
        sys.stdin.reconfigure(encoding='utf-8', errors='replace')
    except (AttributeError, ValueError):
        pass


def interpreter_version():
    manifest = os.path.join(HERE, 'package.json')
    try:
        with open(manifest, 'r', encoding='utf-8') as handle:
            version = json.load(handle).get('version')
        if isinstance(version, str) and version.strip():
            return version.strip()
    except (OSError, ValueError, AttributeError):
        pass
    return VERSION_FALLBACK


def default_folder():
    home = os.path.expanduser('~')
    documents = os.path.join(home, 'Documents')
    base = documents if os.path.isdir(documents) else home
    return os.path.join(base, 'Bowline')


def prepare_folder():
    # Bowline resolves every path from the folder it runs in, so the shell
    # starts him in one of his own, with the examples already there.
    folder = default_folder()
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        folder = HERE
    try:
        if os.path.isdir(EXAMPLES):
            for name in os.listdir(EXAMPLES):
                if not name.endswith('.bow'):
                    continue
                target = os.path.join(folder, name)
                if not os.path.exists(target):
                    shutil.copyfile(os.path.join(EXAMPLES, name), target)
    except OSError:
        pass
    return folder


# ---------------------------------------------------------------------------
# Reading the keyboard in one thread, so the prompt and a job from the inbox
# can both be waited for at the same time. Only one thread ever reads stdin.
# ---------------------------------------------------------------------------

class Inputs(object):
    def __init__(self):
        self.lines = queue.Queue()

    def start(self):
        threading.Thread(target=self.read_forever, daemon=True).start()

    def read_forever(self):
        while True:
            try:
                line = input()
            except EOFError:
                self.lines.put(('eof', ''))
                return
            except KeyboardInterrupt:
                self.lines.put(('cancel', ''))
                continue
            except (OSError, ValueError):
                self.lines.put(('eof', ''))
                return
            self.lines.put(('line', line))

    def get(self, timeout=None):
        return self.lines.get(timeout=timeout)


def echo_off():
    # Turn the terminal's echo off around a password, then put it back.
    if os.name == 'nt':
        try:
            import ctypes
            handle = ctypes.windll.kernel32.GetStdHandle(-10)
            mode = ctypes.c_uint32()
            if not ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                return None
            # ENABLE_ECHO_INPUT = 0x0004
            if not ctypes.windll.kernel32.SetConsoleMode(handle, mode.value & ~0x0004):
                return None
            return ('nt', handle, mode.value)
        except Exception:
            return None
    try:
        import termios
        handle = sys.stdin.fileno()
        saved = termios.tcgetattr(handle)
        quiet = termios.tcgetattr(handle)
        quiet[3] = quiet[3] & ~termios.ECHO
        termios.tcsetattr(handle, termios.TCSADRAIN, quiet)
        return ('posix', handle, saved)
    except (ImportError, OSError, ValueError, AttributeError):
        return None


def echo_back(saved):
    if not saved:
        return
    try:
        if saved[0] == 'nt':
            import ctypes
            ctypes.windll.kernel32.SetConsoleMode(saved[1], saved[2])
        else:
            import termios
            termios.tcsetattr(saved[1], termios.TCSADRAIN, saved[2])
    except Exception:
        pass


# ---------------------------------------------------------------------------
# The output diff: a run prints what it printed last time, then what is new.
# ---------------------------------------------------------------------------

class NewOutput(object):
    def __init__(self, previous, write):
        self.previous = previous
        self.write = write
        self.buffer = ''
        self.printing = False

    def feed(self, text):
        start = len(self.buffer)
        self.buffer += text
        if self.printing:
            self.write(text)
            return
        shared = len(self.previous)
        index = 0
        while start + index < len(self.buffer) and start + index < shared:
            if self.buffer[start + index] != self.previous[start + index]:
                self.printing = True
                self.write(self.buffer[start + index:])
                return
            index += 1
        if len(self.buffer) > shared:
            self.printing = True
            self.write(self.buffer[shared:])


def is_asking(buffer):
    # The question bowline.py last said, whole or still arriving, and which
    # kind it is. Both questions are only said right before it reads a line.
    tail = buffer[-400:]
    for prompt, kind in ASK_PROMPTS:
        piece = tail[-len(prompt):]
        if len(piece) >= 20 and prompt.startswith(piece):
            return prompt, kind
    return None


# ---------------------------------------------------------------------------
# The inbox: a .bow file that lands in inbox/ runs, then moves to inbox/done.
# ---------------------------------------------------------------------------

class Inbox(object):
    def __init__(self, folder):
        self.folder = folder
        self.done = os.path.join(folder, 'done')
        self.jobs = queue.Queue()
        self.lock = threading.Lock()
        self.seen = {}
        self.queued = set()
        self.problem = None
        try:
            os.makedirs(self.done, exist_ok=True)
        except OSError:
            pass

    def start(self):
        # Before anything is watched: say the app is here, and keep saying it.
        # bowline_laptop reads this heartbeat to tell "the app is open" from
        # "the app is closed", so a program in a terminal knows whether to hand
        # its lines over or open the app first.
        try:
            bowline_laptop.ensure_folder(self.folder)
            bowline_laptop.ensure_token(self.folder)
            bowline_laptop.touch_app(self.folder)
        except bowline_laptop.LaptopProblem as problem:
            # The folder cannot be used, so nothing can be handed over. The app
            # still opens: the lines typed here run, it just has no inbox.
            self.problem = str(problem)
            return
        threading.Thread(target=self.watch, daemon=True).start()

    def stop(self):
        bowline_laptop.clear_app(self.folder)

    def watch(self):
        while True:
            try:
                self.scan()
            except Exception:
                pass
            bowline_laptop.touch_app(self.folder)
            time.sleep(0.4)

    def scan(self):
        try:
            names = sorted(os.listdir(self.folder))
        except OSError:
            return
        now = time.time()
        present = {}
        ready = []
        with self.lock:
            for name in names:
                lower = name.lower()
                if not (lower.endswith('.bow') or lower.endswith('.job')):
                    continue
                path = os.path.join(self.folder, name)
                try:
                    if not os.path.isfile(path):
                        continue
                    stat = os.stat(path)
                except OSError:
                    continue
                key = (stat.st_size, stat.st_mtime)
                present[name] = key
                if name in self.queued:
                    continue
                # A file is ready only when it is not being written right now:
                # the same size and time on two scans, and old enough to have
                # been closed. A half-written program never runs.
                if self.seen.get(name) == key and stat.st_size > 0 and (now - stat.st_mtime) >= 0.4:
                    self.queued.add(name)
                    if lower.endswith('.job'):
                        # A laptop job is taken by renaming it, so the side that
                        # is waiting can tell "the app has it" from "the app is
                        # not open". The answer goes to done/ under the same name.
                        taken = os.path.join(self.folder, name[:-4] + '.busy')
                        try:
                            os.replace(path, taken)
                        except OSError:
                            continue
                        ready.append({'kind': 'laptop', 'path': taken,
                                      'answer': os.path.join(self.done, name[:-4] + '.out')})
                    else:
                        ready.append({'kind': 'program', 'path': path})
            self.seen = present
        for path in ready:
            self.jobs.put(path)

    def take(self):
        try:
            return self.jobs.get_nowait()
        except queue.Empty:
            return None

    def finish(self, path):
        name = os.path.basename(path)
        target = os.path.join(self.done, name)
        if os.path.exists(target):
            stem, extension = os.path.splitext(name)
            target = os.path.join(self.done, stem + '-' + time.strftime('%H%M%S') + extension)
        try:
            shutil.move(path, target)
        except OSError:
            pass
        with self.lock:
            self.queued.discard(name)
            self.seen.pop(name, None)


# ---------------------------------------------------------------------------
# The shell.
# ---------------------------------------------------------------------------

class Shell(object):
    def __init__(self, folder, ask, colour, inbox=None):
        self.folder = folder
        self.ask = ask
        self.lines = []
        self.last_output = ''
        self.paint = colour
        self.stopped = False
        self.inputs = Inputs()
        self.inbox = Inbox(inbox or INBOX)
        self.laptop = None

    # -- writing -----------------------------------------------------------

    def say(self, text=''):
        sys.stdout.write(text + '\n')
        sys.stdout.flush()

    def write(self, text):
        sys.stdout.write(text)
        sys.stdout.flush()

    def note(self, text):
        self.say(self.paint(DIM, text))

    # -- the loop ----------------------------------------------------------

    def start(self):
        # Before anything can run: a program started at the command line can
        # ask a question before the prompt appears.
        self.inputs.start()
        self.inbox.start()
        # On Windows the icon and the double click are one command away, and a
        # new install should hear about it once rather than never.
        if os.name == 'nt' and not bowline_icon.is_set():
            self.note('run "bowline --icon" once to give .bow files their icon and a double click')
        if self.inbox.problem:
            self.note('the inbox at ' + self.inbox.folder + ' cannot be used, so no @laptop line '
                      'can be handed over: ' + self.inbox.problem)

    def run_loop(self):
        while True:
            status, line = self.next_line()
            if status == 'eof':
                self.say()
                return
            if status == 'cancel':
                continue
            if line.startswith(':'):
                if not self.command(line.strip()):
                    return
                continue
            if line.strip() == '':
                self.run_buffer()
                continue
            self.lines.append(line)

    def prompt_text(self):
        label = 'bowline'
        if self.lines:
            label += ' ' + str(len(self.lines))
        return self.paint(MINT, label + '> ')

    def next_line(self):
        # Wait for a line, and take a job from the inbox if one arrives first.
        self.write(self.prompt_text())
        while True:
            try:
                status, line = self.inputs.get(timeout=0.3)
            except queue.Empty:
                job = self.inbox.take()
                if job:
                    self.say()
                    self.run_job(job)
                    self.write(self.prompt_text())
                continue
            if status == 'cancel':
                # Ctrl+C at the prompt throws nothing away.
                self.say()
                self.note('(nothing was running; the lines you typed are still here)')
            return status, line

    # -- commands ----------------------------------------------------------

    def command(self, text):
        parts = text.split(None, 1)
        name = parts[0].lower()
        rest = parts[1].strip() if len(parts) > 1 else ''
        if name in (':quit', ':q', ':exit'):
            return False
        if name in (':help', ':h', ':?'):
            self.help()
        elif name == ':run':
            self.run_buffer()
        elif name == ':list':
            self.show_lines()
        elif name == ':clear':
            self.lines = []
            self.last_output = ''
            self.note('(cleared)')
        elif name == ':drop':
            if self.lines:
                gone = self.lines.pop()
                self.note('(dropped: ' + gone + ')')
            else:
                self.note('(nothing to drop)')
        elif name == ':file':
            self.load_file(rest)
        elif name == ':save':
            self.save_file(rest)
        elif name == ':ask':
            self.set_ask(rest)
        elif name == ':trust':
            self.note('the switch is ":ask" now: ":ask on" makes Bowline stop and ask, ":ask off" is the default.')
        elif name == ':background':
            self.start_background(rest)
        elif name == ':runs':
            self.show_runs()
        elif name == ':stop':
            self.stop_run(rest)
        elif name == ':log':
            self.show_log(rest)
        elif name == ':cd':
            self.change_folder(rest)
        elif name == ':inbox':
            self.say(INBOX)
            self.note('a .bow file put there runs, then moves to ' + self.inbox.done)
            self.note('a .job file put there is one command for this laptop: it runs, and the '
                      'answer goes to ' + self.inbox.done)
        elif name == ':laptop':
            self.set_laptop(rest)
        elif name == ':version':
            self.say('Bowline ' + interpreter_version() + ', shell build ' + SHELL_BUILD)
        else:
            self.note('I don\'t know "' + name + '". :help lists the commands.')
        return True

    def help(self):
        rows = [
            (':run', 'run the lines you have typed so far'),
            ('', 'an empty line does the same as :run'),
            (':list', 'show the lines you have typed, with their numbers'),
            (':drop', 'take back the last line'),
            (':clear', 'throw the lines away and start over'),
            (':file name.bow', 'load a .bow file into the lines (":file" alone lists them)'),
            (':save name.bow', 'write the lines to a file'),
            (':ask', 'show whether Bowline asks first; ":ask on" or ":ask off" changes it'),
            (':background name.bow', 'start it and leave it running with no window'),
            (':runs', 'show what is running in the background, and whether it is alive'),
            (':stop name', 'stop one of them'),
            (':log name', 'show the last lines one of them printed'),
            (':cd', 'show the folder Bowline runs in; ":cd path" changes it'),
            (':inbox', 'show the folder an editor can drop a .bow file into'),
            (':laptop', 'where @laptop blocks run: here, or through the app inbox'),
            (':quit', 'leave'),
        ]
        self.say()
        for name, what in rows:
            self.say('  ' + self.paint(MINT, name.ljust(16)) + what)
        self.say()

    def set_laptop(self, value):
        parts = value.split(None, 1)
        what = parts[0].lower() if parts else ''
        if not what:
            if self.laptop and self.laptop.get('folder'):
                self.say('@laptop lines are handed to the app at ' + self.laptop.get('folder'))
            else:
                self.say('@laptop lines are handed to this app, which runs them: ' + self.inbox.folder)
            self.note('":laptop inbox <folder>" hands them to an app watching another folder; '
                      '":laptop inbox" alone uses ' + self.inbox.folder)
            return
        if what == 'here':
            self.note('"here" is gone: @laptop always runs through the app, and this window is the '
                      'app. Nothing runs on the laptop without it.')
            return
        if what == 'inbox':
            folder = self.resolve(parts[1].strip() if len(parts) > 1 else INBOX)
            self.laptop = {'folder': folder}
            self.say('@laptop goes to the laptop through the app inbox at ' + folder)
            self.note('the Bowline app has to be open on the laptop: it is what runs the lines.')
            return
        self.note('say ":laptop" to see where the lines go, or ":laptop inbox <folder>"')

    def show_lines(self):
        if not self.lines:
            self.note('(nothing typed yet)')
            return
        self.say()
        width = len(str(len(self.lines)))
        for number, line in enumerate(self.lines, 1):
            self.say('  ' + self.paint(DIM, str(number).rjust(width)) + ' ' + line)
        self.say()

    # -- files -------------------------------------------------------------

    def resolve(self, name):
        name = os.path.expanduser(name)
        if os.path.isabs(name):
            return name
        return os.path.normpath(os.path.join(self.folder, name))

    def read_lines(self, path):
        with open(path, 'r', encoding='utf-8', newline='') as handle:
            text = handle.read()
        lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
        while lines and lines[-1] == '':
            lines.pop()
        return lines

    def load_file(self, name):
        if not name:
            found = []
            try:
                for entry in sorted(os.listdir(self.folder)):
                    if entry.endswith('.bow'):
                        found.append(entry)
            except OSError as error:
                self.note('I can\'t look in that folder (' + str(error) + ')')
                return
            if not found:
                self.note('(no .bow files in ' + self.folder + ')')
            else:
                self.note('.bow files in ' + self.folder + ':')
                for entry in found:
                    self.say('  ' + entry)
            return
        path = self.resolve(name)
        try:
            self.lines = self.read_lines(path)
        except FileNotFoundError:
            self.note('there is no file "' + name + '" in ' + self.folder)
            return
        except OSError as error:
            self.note('I can\'t read that file (' + str(error) + ')')
            return
        self.last_output = ''
        self.note('(loaded ' + os.path.basename(path) + ', ' + str(len(self.lines)) + ' lines)')

    def save_file(self, name):
        if not name:
            self.note('say it like: :save notes.bow')
            return
        if not name.endswith('.bow'):
            name += '.bow'
        path = self.resolve(name)
        if os.path.exists(path):
            answer = self.ask_line('that file is already there. Write over it? (y/n) ')
            if answer.strip().lower() not in ('y', 'yes'):
                self.note('(not saved)')
                return
        try:
            with open(path, 'w', encoding='utf-8', newline='') as handle:
                handle.write('\n'.join(self.lines))
                if self.lines:
                    handle.write('\n')
        except OSError as error:
            self.note('I can\'t write that file (' + str(error) + ')')
            return
        self.note('(saved ' + path + ')')

    def change_folder(self, name):
        if not name:
            self.say(self.folder)
            return
        path = self.resolve(name)
        if not os.path.isdir(path):
            self.note('there is no folder "' + name + '" here')
            return
        self.folder = path
        self.note('(Bowline runs in ' + path + ')')

    # -- running in the background -----------------------------------------

    def start_background(self, rest):
        if not rest:
            self.note('say ":background name.bow"')
            return
        path = self.resolve(rest)
        try:
            record = bowline_runs.start(INTERPRETER, path, self.folder,
                                        extra_args=['--ask'] if self.ask else [])
        except FileNotFoundError:
            self.note('there is no file called "' + rest + '" in ' + self.folder)
            return
        except RuntimeError as problem:
            self.note(str(problem))
            return
        except OSError as problem:
            self.note('I could not start it: ' + str(problem))
            return
        self.say(self.paint(MINT, 'Started ' + record['name'] + ', process ' + str(record['pid']) + '.'))
        self.note('its output goes to ' + record['log'])
        self.note('":runs" shows it, ":log ' + record['name'] + '" shows what it printed, ":stop ' +
                  record['name'] + '" stops it. It stops when the computer restarts.')

    def show_runs(self):
        records = bowline_runs.all_records(self.folder)
        if not records:
            self.note('(nothing has been started in the background here)')
            return
        for record in records:
            state = 'running' if record.get('alive') else 'not running'
            self.say('  ' + record['name'] + '  ' + state + '  process ' + str(record.get('pid')) +
                     '  started ' + str(record.get('started')))
        self.note('":log name" shows what one printed, ":stop name" stops it.')

    def stop_run(self, rest):
        if not rest:
            self.note('say ":stop name", and ":runs" lists the names')
            return
        try:
            record, was_running = bowline_runs.stop(self.folder, rest.strip())
        except LookupError as problem:
            self.note(str(problem))
            return
        if was_running:
            self.say(self.paint(CORAL, 'Stopped ' + record['name'] + '.'))
        else:
            self.note(record['name'] + ' was not running any more.')

    def show_log(self, rest):
        if not rest:
            self.note('say ":log name", and ":runs" lists the names')
            return
        name = rest.strip()
        text = bowline_runs.tail(self.folder, name, 20)
        if not text:
            self.note('(nothing printed yet, or no run called "' + name + '")')
            return
        self.say(text)

    # -- asking ------------------------------------------------------------

    def set_ask(self, value):
        value = value.strip().lower()
        if value in ('on', 'yes', '1', 'true'):
            self.ask = True
        elif value in ('off', 'no', '0', 'false'):
            self.ask = False
        elif value:
            self.note('say ":ask on" or ":ask off"')
            return
        if self.ask:
            self.say(self.paint(MINT, 'Asking is on.'))
            self.note('Bowline will show what it is about to do and wait for a y.')
        else:
            self.say(self.paint(CORAL, 'Asking is off.'))
            self.note('Bowline does what the program says: @run, @write, @canvas, @open, @get, @post, '
                      '@use, @listen, @answer and @watch happen without stopping to ask.')

    # -- reading a line for an answer --------------------------------------

    def read_answer(self, hidden=False):
        if hidden:
            saved = echo_off()
            try:
                status, line = self.inputs.get()
            finally:
                echo_back(saved)
            return '' if status == 'eof' else line
        try:
            status, line = self.inputs.get()
        except KeyboardInterrupt:
            return ''
        if status == 'eof':
            return ''
        return line

    def ask_line(self, prompt):
        self.write(self.paint(MINT, prompt))
        return self.read_answer()

    # -- running -----------------------------------------------------------

    def run_buffer(self):
        if not self.lines:
            self.note('(nothing typed yet)')
            return
        self.say()
        self.last_output = self.run_lines(self.lines, self.last_output)

    def run_job(self, job):
        if job.get('kind') == 'laptop':
            self.run_laptop_job(job)
            return
        path = job['path']
        name = os.path.basename(path)
        try:
            lines = self.read_lines(path)
        except OSError as error:
            self.note('(I can\'t read ' + name + ': ' + str(error) + ')')
            self.inbox.finish(path)
            return
        bowline_laptop.log_job(self.inbox.folder, name, 'program', None, '')
        self.note('(from the inbox: ' + name + ')')
        self.say()
        # A job runs on its own, without touching the lines being typed here,
        # and shows all of its output because it has not been seen before.
        self.run_lines(lines, '')
        self.note('(done: ' + name + ')')
        self.inbox.finish(path)

    def run_laptop_job(self, job):
        # One command for this laptop, sent by a Bowline that is running
        # somewhere else. It runs in its own folder, its output shows here, and
        # the answer goes back beside the job so the other side can read it.
        path = job['path']
        name = os.path.basename(path)
        self.note('(from the inbox: ' + name + ')')
        self.say()
        token = bowline_laptop.ensure_token(self.inbox.folder)
        try:
            command, folder, code, output = bowline_laptop.run_job(path, self.folder, token)
        except bowline_laptop.LaptopProblem as problem:
            command, folder, code = '', self.folder, 126
            output = 'the app did not run that job: ' + str(problem) + '\n'
            bowline_laptop.log_job(self.inbox.folder, name, 'refused', None, '')
        else:
            bowline_laptop.log_job(self.inbox.folder, name, 'ran', code, command)
        self.say(self.paint(MINT, 'laptop> ') + command)
        if output:
            self.write(output)
            if not output.endswith('\n'):
                self.say()
        try:
            bowline_laptop.write_answer(job['answer'], code, output)
        except OSError as problem:
            self.note('(I can\'t write the answer: ' + str(problem) + ')')
        if code != 0:
            self.note('(that command failed with exit code ' + str(code) + ')')
        else:
            self.note('(done: ' + name + ')')
        try:
            os.remove(path)
        except OSError:
            pass

    def run_lines(self, lines, previous):
        code = '\n'.join(lines) + '\n'
        path = os.path.join(self.folder, RUN_FILE_NAME)
        try:
            with open(path, 'w', encoding='utf-8', newline='') as handle:
                handle.write(code)
        except OSError:
            spare = tempfile.mkdtemp(prefix='bowline-shell-')
            path = os.path.join(spare, RUN_FILE_NAME)
            try:
                with open(path, 'w', encoding='utf-8', newline='') as handle:
                    handle.write(code)
            except OSError as second:
                self.note('I can\'t write the program to run: ' + str(second))
                return previous
            self.note('(this folder can\'t be written in, so the program ran from a temporary one)')

        command = [sys.executable, '-u', INTERPRETER]
        if self.ask:
            command.append('--ask')
        command.extend(laptop_arguments(self.laptop))
        command.append(path)

        environment = dict(os.environ)
        environment['PYTHONIOENCODING'] = 'utf-8'
        environment['PYTHONUNBUFFERED'] = '1'

        flags = 0
        if os.name == 'nt':
            flags = 0x08000000  # CREATE_NO_WINDOW, so a command inside gets no console

        try:
            process = subprocess.Popen(
                command,
                cwd=self.folder,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=environment,
                creationflags=flags,
                start_new_session=(os.name != 'nt'),
            )
        except OSError as error:
            self.note('I can\'t start the interpreter: ' + str(error))
            self.remove_run_file(path)
            return previous

        output = NewOutput(previous, self.write)
        chunks = queue.Queue()
        reader = threading.Thread(target=read_pipe, args=(process.stdout, chunks), daemon=True)
        reader.start()

        answered = True
        quiet = 0.0
        code_value = None
        try:
            while True:
                try:
                    chunk = chunks.get(timeout=0.1)
                except queue.Empty:
                    job = self.inbox.take()
                    if job is not None:
                        # The program running in this window is waiting for this
                        # command: the app is the executor, and this window is
                        # the app, so it runs it here and now.
                        if job.get('kind') == 'laptop':
                            self.run_laptop_job(job)
                        else:
                            self.inbox.jobs.put(job)
                        continue
                    if not answered:
                        asking = is_asking(output.buffer)
                        if asking:
                            self.answer(process, asking, output)
                            answered = True
                    elif process.poll() is None:
                        quiet += 0.1
                        if quiet > 8:
                            quiet = -1000000.0
                            self.note('(still running; Ctrl+C stops it)')
                    continue
                if chunk is None:
                    break
                quiet = 0.0
                text = chunk.decode('utf-8', 'replace')
                output.feed(text)
                if text.strip():
                    answered = False
                if not answered:
                    asking = is_asking(output.buffer)
                    if asking:
                        self.answer(process, asking, output)
                        answered = True
        except KeyboardInterrupt:
            self.stopped = True
            self.say()
            stop_process(process)
        finally:
            try:
                code_value = process.wait()
            except KeyboardInterrupt:
                stop_process(process)
                code_value = process.wait()
            try:
                if process.stdin:
                    process.stdin.close()
            except (OSError, ValueError):
                pass
            try:
                process.stdout.close()
            except (OSError, ValueError):
                pass
            self.remove_run_file(path)

        if output.buffer and not output.buffer.endswith('\n'):
            self.say()
        if self.stopped:
            self.note('(stopped)')
            self.stopped = False
        elif code_value == 2:
            self.note('(the file or the options were wrong, exit code 2)')
        return output.buffer

    def answer(self, process, asking, output):
        # bowline.py is waiting on its own question. Say the question again if
        # it landed in the part of the output that was already shown, then
        # read one line here and hand it over.
        prompt, kind = asking
        if not output.printing:
            start = output.buffer.rfind('Bowline wants to ')
            if start == -1:
                start = output.buffer.rfind('This code has a password')
            if start > 0:
                start = output.buffer.rfind('\n', 0, start) + 1
            else:
                start = output.buffer.rfind('\n') + 1
            self.say()
            self.write(output.buffer[start:])
        answer = self.read_answer(hidden=(kind == 'password'))
        try:
            process.stdin.write((answer + '\n').encode('utf-8'))
            process.stdin.flush()
        except (OSError, ValueError):
            pass

    def remove_run_file(self, path):
        if os.path.basename(path) != RUN_FILE_NAME:
            return
        try:
            os.remove(path)
        except OSError:
            pass


def read_pipe(stream, chunks):
    try:
        while True:
            try:
                chunk = stream.read1(4096)
            except (ValueError, OSError):
                break
            if not chunk:
                break
            chunks.put(chunk)
    finally:
        chunks.put(None)


def laptop_arguments(laptop):
    # Which inbox the app is watching: this window's own, unless he pointed
    # somewhere else. There is no "run it here": the app is the only thing that
    # runs a line on the laptop, and this window is the app.
    if laptop and laptop.get('folder'):
        return ['--laptop', 'inbox', laptop.get('folder')]
    return ['--laptop', 'inbox', INBOX]


def stop_process(process):
    if process.poll() is not None:
        return
    try:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(process.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=0x08000000)
        else:
            import signal
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except Exception:
        try:
            process.kill()
        except Exception:
            pass


def banner(shell, version):
    paint = shell.paint
    shell.say()
    shell.say('  ' + paint(MINT, 'Bowline') + ' ' + paint(SOFT, version) +
              paint(DIM, '   a small language that wants you to be careful'))
    shell.say(paint(DIM, '  Type lines; an empty line runs them.  :help  :quit'))
    if shell.ask:
        shell.say(paint(DIM, '  Asking is on: Bowline shows what it is about to do and waits for a y.'))
    else:
        shell.say(paint(DIM, '  Asking is off: Bowline does what you ask without stopping.'))
    shell.say(paint(DIM, '  folder: ' + shell.folder))
    shell.say(paint(DIM, '  inbox:  ' + shell.inbox.folder))
    if shell.laptop and shell.laptop.get('folder'):
        shell.say(paint(DIM, '  @laptop goes through the app inbox at ' + str(shell.laptop.get('folder'))))
    shell.say()


def main(argv):
    setup_console()
    ask = False
    laptop = None
    inbox = None
    startup = None
    background = None
    stop_name = None
    log_name = None
    list_runs = False
    arguments = list(argv[1:])
    position = 0
    while position < len(arguments):
        argument = arguments[position]
        position += 1
        if argument in ('--ask', '-a'):
            ask = True
        elif argument in ('--trust', '-t'):
            sys.stdout.write('Bowline: --trust is gone. Bowline does not ask unless you pass --ask.\n')
            return 2
        elif argument == '--background':
            if position >= len(arguments):
                sys.stdout.write('Bowline: --background needs a .bow file.\n')
                return 2
            background = arguments[position]
            position += 1
        elif argument == '--stop':
            if position >= len(arguments):
                sys.stdout.write('Bowline: --stop needs the name of a run. --runs lists them.\n')
                return 2
            stop_name = arguments[position]
            position += 1
        elif argument == '--log':
            if position >= len(arguments):
                sys.stdout.write('Bowline: --log needs the name of a run. --runs lists them.\n')
                return 2
            log_name = arguments[position]
            position += 1
        elif argument == '--runs':
            list_runs = True
        elif argument == '--inbox':
            if position >= len(arguments):
                sys.stdout.write('Bowline: --inbox needs the folder to watch.\n')
                return 2
            inbox = os.path.abspath(os.path.expanduser(arguments[position]))
            position += 1
        elif argument == '--laptop':
            if position >= len(arguments):
                sys.stdout.write('Bowline: --laptop takes "here" or "inbox FOLDER".\n')
                return 2
            what = arguments[position].lower()
            position += 1
            if what == 'here':
                sys.stdout.write('Bowline: --laptop here is gone. The app is the only thing that runs '
                                 'a command on the laptop.\n')
                return 2
            elif what == 'inbox':
                if position >= len(arguments):
                    sys.stdout.write('Bowline: --laptop inbox needs the folder the app watches.\n')
                    return 2
                laptop = {'folder': os.path.abspath(os.path.expanduser(arguments[position]))}
                position += 1
            else:
                sys.stdout.write('Bowline: --laptop takes "here" or "inbox FOLDER".\n')
                return 2
        elif argument in ('-h', '--help'):
            sys.stdout.write('Bowline shell: type Bowline lines in a terminal and run them.\n\n'
                             '  bowline                        start the shell; it does what you ask\n'
                             '  bowline --ask                  start it stopping to ask before @run and the rest\n'
                             '  bowline somefile.bow           run that file first, then the prompt\n'
                             '  bowline --background name.bow  start it with no window and leave it running\n'
                             '  bowline --runs                 what is running in the background\n'
                             '  bowline --stop name            stop one of them\n'
                             '  bowline --log name             the last lines one of them printed\n'
                             '  bowline --laptop inbox F       send @laptop blocks through the app inbox at F\n'
                             '  bowline --inbox F              watch the folder F instead of the one beside this file\n\n'
                             'Inside: :help lists the commands, :quit leaves. A .bow file put in the\n'
                             'inbox folder beside this file runs, then moves to inbox/done.\n')
            return 0
        elif argument.startswith('-'):
            sys.stdout.write('Bowline: I don\'t know the option "' + argument + '".\n')
            return 2
        elif startup is None:
            startup = argument
        else:
            sys.stdout.write('Bowline: one file at a time, please.\n')
            return 2

    if not os.path.isfile(INTERPRETER):
        sys.stdout.write('Bowline: bowline.py is missing from ' + HERE + '\n')
        return 2

    if background or list_runs or stop_name or log_name:
        # No window: do the one thing asked for and leave.
        folder = prepare_folder()
        if background:
            # The current folder first, the way "bowline file.bow" finds a file,
            # and the Bowline folder after that.
            here = os.path.abspath(background)
            if os.path.isabs(background):
                path = background
            elif os.path.isfile(here):
                path = here
            else:
                path = os.path.join(folder, background)
            if not os.path.isfile(path):
                sys.stdout.write('Bowline: I looked for "' + background + '" in ' + os.getcwd() +
                                 ' and in ' + folder + ', and it is in neither.\n')
                return 2
            try:
                record = bowline_runs.start(INTERPRETER, path, folder,
                                            extra_args=(['--ask'] if ask else []) +
                                            laptop_arguments(laptop))
            except (RuntimeError, OSError) as problem:
                sys.stdout.write('Bowline: ' + str(problem) + '\n')
                return 2
            sys.stdout.write('Started ' + record['name'] + ', process ' + str(record['pid']) + '.\n')
            sys.stdout.write('Its output goes to ' + record['log'] + '\n')
            sys.stdout.write('It stops when you stop it (--stop ' + record['name'] + ') or when the '
                             'computer restarts.\n')
            return 0
        if list_runs:
            records = bowline_runs.all_records(folder)
            if not records:
                sys.stdout.write('Nothing has been started in the background here.\n')
                return 0
            for record in records:
                state = 'running' if record.get('alive') else 'not running'
                sys.stdout.write('  ' + record['name'] + '  ' + state + '  process ' +
                                 str(record.get('pid')) + '  started ' + str(record.get('started')) + '\n')
            return 0
        if stop_name:
            try:
                record, was_running = bowline_runs.stop(folder, stop_name)
            except LookupError as problem:
                sys.stdout.write('Bowline: ' + str(problem) + '\n')
                return 2
            sys.stdout.write(('Stopped ' if was_running else 'Already stopped: ') + record['name'] + '\n')
            return 0
        text = bowline_runs.tail(folder, log_name, 20)
        if not text:
            sys.stdout.write('Nothing printed yet, or no run called "' + log_name + '".\n')
            return 0
        sys.stdout.write(text + '\n')
        return 0

    colour = Paint()
    shell = Shell(prepare_folder(), ask, colour, inbox=inbox)
    shell.laptop = laptop
    shell.start()
    banner(shell, interpreter_version())

    if startup:
        path = shell.resolve(startup)
        if os.path.isfile(path):
            try:
                shell.lines = shell.read_lines(path)
            except OSError as error:
                shell.note('(I can\'t read ' + startup + ': ' + str(error) + ')')
                shell.lines = []
            if shell.lines:
                shell.note('(loaded ' + os.path.basename(path) + ', ' + str(len(shell.lines)) + ' lines)')
                shell.say()
                shell.last_output = shell.run_lines(shell.lines, '')
        else:
            shell.note('(there is no file "' + startup + '")')

    shell.run_loop()
    shell.inbox.stop()
    shell.say(shell.paint(DIM, '  bye'))
    return 0


if __name__ == '__main__':
    try:
        status = main(sys.argv)
    except (KeyboardInterrupt, EOFError):
        status = 0
    # The keyboard is read in a thread that is still waiting on it here. A
    # normal exit would shut Python down around that thread and print a
    # complaint, so flush and leave cleanly instead.
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except (OSError, ValueError):
        pass
    os._exit(status)
