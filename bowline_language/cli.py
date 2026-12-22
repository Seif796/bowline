"""The `bowline` command.

  bowline                    open the prompt (bowline_shell.py)
  bowline --ask              the same, stopping to ask before it does things
  bowline file.bow           run a file and come back
  bowline --ask file.bow     run it, asking first
  bowline --background f.bow start it with no window and leave it running
  bowline --runs             what is running in the background, and if it is alive
  bowline --stop name        stop one of them
  bowline --log name         the last lines one of them printed
  bowline --laptop inbox F   send @laptop blocks through the app's inbox at F
  bowline --icon             give .bow files their icon and a double click (Windows)
  bowline --icon --undo      take that back off again
  bowline --version          print the version
  bowline help               the language help

An @laptop block runs its lines on the laptop, and the Bowline app is what runs
them: bowline hands each line to the app's inbox and the app runs it. If the app
is closed, bowline opens it. If the app is not installed, the run stops and says
how to get it, and nothing touches the laptop.
"""

import os
import subprocess
import sys

from . import bowline_icon
from . import bowline_runs

HERE = os.path.dirname(os.path.abspath(__file__))
INTERPRETER = os.path.join(HERE, 'bowline.py')
SHELL = os.path.join(HERE, 'bowline_shell.py')

USAGE = (
    'bowline                        open the prompt\n'
    'bowline --ask                  open the prompt, stopping to ask\n'
    'bowline file.bow               run a file\n'
    'bowline --ask file.bow         run it, stopping to ask\n'
    'bowline --background file.bow  start it with no window and leave it running\n'
    'bowline --runs                 what is running in the background\n'
    'bowline --stop name            stop one of them\n'
    'bowline --log name             the last lines one of them printed\n'
    'bowline --laptop inbox F file  send @laptop blocks through the app inbox at F\n'
    'bowline --icon                 give .bow files their icon and a double click (Windows)\n'
    'bowline --icon --undo          take that back off again\n'
    'bowline --version              print the version\n'
    'The language help is:          bowline help\n'
)


def runs_folder():
    # The same folder the shell uses, so a run started here shows up there.
    home = os.path.expanduser('~')
    documents = os.path.join(home, 'Documents')
    base = documents if os.path.isdir(documents) else home
    return os.path.join(base, 'Bowline')


def version_text():
    try:
        from bowline_language import __version__
        return __version__
    except Exception:
        try:
            with open(os.path.join(HERE, 'VERSION'), 'r', encoding='utf-8') as handle:
                return handle.read().strip()
        except OSError:
            return '4.9.2'


def child_env():
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    env['PYTHONUTF8'] = '1'
    return env


def open_shell(ask=False):
    command = [sys.executable, SHELL]
    if ask:
        command.append('--ask')
    try:
        return subprocess.call(command, env=child_env())
    except KeyboardInterrupt:
        return 0


def laptop_arguments(laptop):
    # Which inbox the app is watching. There is no "run it here": the app is the
    # only thing that runs a line on the laptop.
    if not laptop or not laptop.get('folder'):
        return []
    return ['--laptop', 'inbox', laptop.get('folder')]


def run_file(path, ask, laptop=None):
    command = [sys.executable, INTERPRETER]
    if ask:
        command.append('--ask')
    command.extend(laptop_arguments(laptop))
    command.append(path)
    try:
        return subprocess.call(command, env=child_env())
    except KeyboardInterrupt:
        return 130


def take_laptop(args):
    # --laptop here  or  --laptop inbox FOLDER, wherever it appears on the line.
    # Everything else is left for the rest of main() to read.
    rest = []
    laptop = None
    position = 0
    while position < len(args):
        argument = args[position]
        position += 1
        if argument != '--laptop':
            rest.append(argument)
            continue
        if position >= len(args):
            sys.stdout.write('Bowline: --laptop takes "inbox FOLDER".\n')
            return None, None
        what = args[position].lower()
        position += 1
        if what == 'here':
            sys.stdout.write('Bowline: --laptop here is gone. An @laptop block always runs through the '
                             'Bowline app, which is the only thing that runs a command on the laptop.\n')
            return None, None
        if what == 'inbox':
            if position >= len(args):
                sys.stdout.write('Bowline: --laptop inbox needs the folder the Bowline app watches, '
                                 'the one with a done folder inside it.\n')
                return None, None
            laptop = {'folder': os.path.abspath(os.path.expanduser(args[position]))}
            position += 1
        else:
            sys.stdout.write('Bowline: --laptop takes "inbox FOLDER", and "' + what + '" is not it.\n')
            return None, None
    return laptop, rest


def background(path, ask):
    # The current folder first, the way "bowline file.bow" finds a file, and the
    # Bowline folder after that.
    folder = runs_folder()
    here = os.path.abspath(path)
    if not os.path.isabs(path) and os.path.isfile(here):
        path = here
    elif not os.path.isabs(path) and not os.path.isfile(os.path.join(folder, path)):
        sys.stdout.write('Bowline: I looked for "' + path + '" in ' + os.getcwd() + ' and in ' + folder +
                         ', and it is in neither.\n')
        return 2
    try:
        record = bowline_runs.start(INTERPRETER, path, folder, extra_args=['--ask'] if ask else [])
    except (RuntimeError, OSError) as problem:
        sys.stdout.write('Bowline: ' + str(problem) + '\n')
        return 2
    sys.stdout.write('Started ' + record['name'] + ', process ' + str(record['pid']) + '.\n')
    sys.stdout.write('Its output goes to ' + record['log'] + '\n')
    sys.stdout.write('It stops when you stop it (bowline --stop ' + record['name'] +
                     ') or when the computer restarts.\n')
    return 0


def list_runs():
    records = bowline_runs.all_records(runs_folder())
    if not records:
        sys.stdout.write('Nothing has been started in the background here.\n')
        return 0
    for record in records:
        state = 'running' if record.get('alive') else 'not running'
        sys.stdout.write('  ' + record['name'] + '  ' + state + '  process ' + str(record.get('pid')) +
                         '  started ' + str(record.get('started')) + '\n')
    return 0


def stop_run(name):
    try:
        record, was_running = bowline_runs.stop(runs_folder(), name)
    except LookupError as problem:
        sys.stdout.write('Bowline: ' + str(problem) + '\n')
        return 2
    sys.stdout.write(('Stopped ' if was_running else 'Already stopped: ') + record['name'] + '\n')
    return 0


def show_log(name):
    text = bowline_runs.tail(runs_folder(), name, 20)
    if not text:
        sys.stdout.write('Nothing printed yet, or no run called "' + name + '".\n')
        return 0
    sys.stdout.write(text + '\n')
    return 0


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    laptop, rest = take_laptop(args)
    if laptop is None and rest is None:
        return 2
    if laptop is not None:
        args = rest
    if not args:
        return open_shell(False)

    first = args[0]
    if first in ('--version', '-V', 'version'):
        print('Bowline ' + version_text())
        return 0
    if first in ('--help', '-h'):
        sys.stdout.write(USAGE)
        return 0
    if first == '--ask':
        if len(args) < 2:
            return open_shell(True)
        return run_file(args[1], True, laptop)
    if first == '--background':
        if len(args) < 2:
            sys.stdout.write('Bowline: --background needs a .bow file.\n')
            return 2
        return background(args[1], '--ask' in args[2:])
    if first == '--runs':
        return list_runs()
    if first == '--stop':
        if len(args) < 2:
            sys.stdout.write('Bowline: --stop needs the name of a run. --runs lists them.\n')
            return 2
        return stop_run(args[1])
    if first == '--log':
        if len(args) < 2:
            sys.stdout.write('Bowline: --log needs the name of a run. --runs lists them.\n')
            return 2
        return show_log(args[1])
    if first == '--icon':
        if any(one in ('--undo', 'undo') for one in args[1:]):
            return bowline_icon.take_down()
        return bowline_icon.set_up()
    if first == '--trust':
        sys.stdout.write('Bowline: --trust is gone. Bowline does not ask unless you pass --ask.\n')
        return 2
    return run_file(first, False, laptop)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
