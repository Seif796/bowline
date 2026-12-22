#!/usr/bin/env python3
# bowline_icon.py - the .bow icon and the double click, on Windows.
#
# Windows takes a file's icon and what happens on a double click from the
# registry, and only two places can say it: the machine (HKLM, which needs an
# administrator) and the account (HKCU, which does not). This sets the account's
# own, so any person who installs Bowline can have it without asking anybody.
#
#     bowline --icon           set it up
#     bowline --icon --undo    put it back the way it was
#
# Three things are written, and nothing else:
#   %LOCALAPPDATA%\Bowline\bowline_icon.ico    the icon, copied from the package
#   %LOCALAPPDATA%\Bowline\bowline-open.bat    what a double click runs
#   HKCU\Software\Classes\.bow                 the extension, and its program id
#   HKCU\Software\Classes\Bowline.File         the icon, and the open command
#
# Every value is written with a list of arguments and no shell, so a quote or a
# space in the path can never turn into an escape sequence on the way. After
# writing, each value is read back out of the registry and compared: if it is
# not what was meant, that is said plainly instead of being called a success.

import os
import subprocess
import sys

ICON_NAME = 'bowline_icon.ico'
OPENER_NAME = 'bowline-open.bat'
FOLDER_NAME = 'Bowline'

EXTENSION_KEY = r'HKCU\Software\Classes\.bow'
PROGRAM_KEY = r'HKCU\Software\Classes\Bowline.File'
ICON_KEY = PROGRAM_KEY + r'\DefaultIcon'
OPEN_KEY = PROGRAM_KEY + r'\shell\open\command'

ONLY_WINDOWS = ('The .bow icon and the double click are a Windows thing, and this is not Windows. '
                'Nothing was changed.')


def icon_source():
    # The icon ships inside the package, next to this file, so the command works
    # from any folder: it never looks at the folder it was run in.
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ICON_NAME)
    return path if os.path.isfile(path) else None


def install_folder():
    base = os.environ.get('LOCALAPPDATA')
    if not base:
        base = os.path.join(os.path.expanduser('~'), 'AppData', 'Local')
    return os.path.join(base, FOLDER_NAME)


def opener_text():
    # What a double click runs: the Bowline app with the file, so the file runs
    # and the prompt stays open. A missing package is said out loud, not left as
    # a window that vanishes.
    return ('@echo off\r\n'
            'rem Opens a .bow file in the Bowline app: the file runs, then the prompt stays.\r\n'
            'setlocal\r\n'
            'set "PY=python"\r\n'
            'where py >nul 2>nul\r\n'
            'if not errorlevel 1 set "PY=py"\r\n'
            '%PY% -c "import bowline_language" >nul 2>nul\r\n'
            'if errorlevel 1 (\r\n'
            '  echo Bowline is not installed yet.\r\n'
            '  echo Run this once, then try again:\r\n'
            '  echo     %PY% -m pip install --upgrade bowline-language\r\n'
            '  pause\r\n'
            '  exit /b 1\r\n'
            ')\r\n'
            '%PY% -c "import os,bowline_language,sys; p=os.path.join(os.path.dirname('
            'bowline_language.__file__),\x27bowline_shell.py\x27); os.execv(sys.executable,'
            '[sys.executable,p]+sys.argv[1:])" "%~f1"\r\n')


def plan():
    """Everything the setup writes, as plain data, so it can be checked anywhere."""
    folder = install_folder()
    icon = os.path.join(folder, ICON_NAME)
    opener = os.path.join(folder, OPENER_NAME)
    return {
        'source': icon_source(),
        'folder': folder,
        'icon': icon,
        'opener': opener,
        'files': [('icon', icon_source(), icon), ('opener', None, opener)],
        'values': [
            (EXTENSION_KEY, None, 'Bowline.File'),
            (EXTENSION_KEY, 'Content Type', 'text/plain'),
            (PROGRAM_KEY, None, 'Bowline program'),
            (ICON_KEY, None, '"' + icon + '",0'),
            (OPEN_KEY, None, '"' + opener + '" "%1"'),
        ],
    }


def _run(arguments):
    return subprocess.run(arguments, capture_output=True, text=True)


def _write_value(key, name, value):
    arguments = ['reg', 'add', key, '/f']
    if name is None:
        arguments += ['/ve']
    else:
        arguments += ['/v', name]
    arguments += ['/t', 'REG_SZ', '/d', value]
    finished = _run(arguments)
    if finished.returncode != 0:
        return (finished.stderr or finished.stdout or 'reg add failed').strip()
    return None


def _read_value(key, name):
    arguments = ['reg', 'query', key]
    if name is not None:
        arguments += ['/v', name]
    else:
        arguments += ['/ve']
    finished = _run(arguments)
    if finished.returncode != 0:
        return None
    for line in finished.stdout.splitlines():
        line = line.strip()
        if not line or line.startswith('HKEY') or line.startswith('('):
            continue
        pieces = [one for one in line.split('  ') if one]
        if len(pieces) >= 3:
            return pieces[-1].strip()
    return None


def is_set():
    # Whether this account already has the icon and the double click.
    if os.name != 'nt':
        return False
    icon = _read_value(ICON_KEY, None)
    opener = _read_value(OPEN_KEY, None)
    return bool(icon) and bool(opener)


def _refresh():
    try:
        root = os.environ.get('SystemRoot', r'C:\Windows')
        _run([os.path.join(root, 'System32', 'ie4uinit.exe'), '-show'])
    except OSError:
        pass


def set_up(write=None):
    # write: where lines go, so this can be checked without a Windows machine.
    write = write or (lambda text: sys.stdout.write(text))
    if os.name != 'nt':
        write(ONLY_WINDOWS + '\n')
        return 2
    everything = plan()
    if everything['source'] is None:
        write('I can\'t find the icon inside the package (' + ICON_NAME + '), so nothing was changed.\n'
              'Reinstall Bowline: pip install --upgrade bowline-language\n')
        return 1
    folder = everything['folder']
    try:
        if not os.path.isdir(folder):
            os.makedirs(folder)
    except OSError as error:
        write('I can\'t make "' + folder + '": ' + str(error) + '\nNothing was changed.\n')
        return 1
    try:
        import shutil
        shutil.copyfile(everything['source'], everything['icon'])
        with open(everything['opener'], 'w', encoding='utf-8', newline='') as handle:
            handle.write(opener_text())
    except OSError as error:
        write('I can\'t put the icon and the opener in "' + folder + '": ' + str(error) + '\n'
              'Nothing in the registry was changed.\n')
        return 1
    for path in (everything['icon'], everything['opener']):
        if not os.path.isfile(path):
            write('"' + path + '" did not arrive, so nothing in the registry was changed.\n')
            return 1
    for key, name, value in everything['values']:
        problem = _write_value(key, name, value)
        if problem is not None:
            write('I can\'t write ' + key + ': ' + problem + '\n')
            return 1
    # Read them back: what is printed is what is stored, not what was meant.
    for key, name, value in everything['values']:
        stored = _read_value(key, name)
        if stored != value:
            write('The value in ' + key + ' did not come back the way it went in.\n'
                  '  wanted  ' + value + '\n'
                  '  stored  ' + str(stored) + '\n')
            return 1
    _refresh()
    write('Done. Every .bow file now has the Bowline icon and opens in the Bowline app.\n\n'
          'What changed, for your Windows account only:\n'
          '  icon      ' + everything['icon'] + '\n'
          '  opener    ' + everything['opener'] + '\n'
          '  registry  ' + EXTENSION_KEY + '\n'
          '            ' + PROGRAM_KEY + '\n\n'
          'Nothing else on the computer was touched, and no admin rights were used.\n'
          'To undo it: bowline --icon --undo\n')
    return 0


def take_down(write=None):
    write = write or (lambda text: sys.stdout.write(text))
    if os.name != 'nt':
        write(ONLY_WINDOWS + '\n')
        return 2
    for key in (EXTENSION_KEY, PROGRAM_KEY):
        _run(['reg', 'delete', key, '/f'])
    folder = install_folder()
    if os.path.isdir(folder):
        try:
            import shutil
            shutil.rmtree(folder)
        except OSError as error:
            write('I can\'t remove "' + folder + '": ' + str(error) + '\n')
    _refresh()
    write('Undone. .bow files have no icon and no association again.\n'
          'Your files, Python and Bowline itself were not touched.\n')
    return 0
